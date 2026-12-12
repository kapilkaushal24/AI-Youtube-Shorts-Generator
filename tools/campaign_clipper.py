#!/usr/bin/env python3
"""Campaign clipper: turn gameplay footage into rule-compliant 9:16 Shorts.

Built for clipping campaigns (Content Rewards, etc.) where the brief gives
you raw gameplay and asks for short POV-style clips with on-screen hook text.
Only needs ffmpeg/ffprobe on PATH; no API keys.

Subcommands
-----------
scan    Contact sheet + scene-change list, to find moments in long footage.
            python tools/campaign_clipper.py scan footage.mp4 --every 5 --out scan/
clip    Cut one or more segments, reframe to 1080x1920 and render two files:
          <name>_clean.mp4  vertical clip with no text (add the hook in the
                            platform editor if the brief requires its font)
          <name>_text.mp4   same clip with the hook burned in
            python tools/campaign_clipper.py clip footage.mp4 \\
                --seg 12.0-17.5 --seg 40-44 \\
                --hook "POV: you just found the game" --name found_the_game
batch   Run many clips from a JSON recipe (list of objects with the same
        keys as the clip flags: source, segs, hook, name, fit, crop_x, gamma, ...).
        A seg can also be {"src": path, "t": "a-b", "fit": ..., "crop_x": ...}
        to build a montage from several files.
            python tools/campaign_clipper.py batch recipe.json --out output/

Reframing modes (--fit)
  blur   full 16:9 frame centred over a blurred, zoomed copy (keeps the whole
         shot readable; good for wide shots of giant trolls)
  crop   fill the frame with a 9:16 window; --crop-x 0..1 picks where
         (0.5 = centre). Best when the action sits in one spot.
  zoom   middle ground: 4:5-ish crop centred over a blurred background.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap

W, H = 1080, 1920
FPS = 30
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_FONT = os.path.join(HERE, "..", "assets", "fonts", "Montserrat-SemiBold.ttf")
MIN_LEN, MAX_LEN = 8.0, 60.0


def _run(cmd):
    subprocess.run(cmd, check=True)


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
        check=True, capture_output=True, text=True,
    ).stdout
    info = json.loads(out)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    has_audio = any(s["codec_type"] == "audio" for s in info["streams"])
    return {
        "duration": float(info["format"]["duration"]),
        "width": int(v["width"]),
        "height": int(v["height"]),
        "has_audio": has_audio,
    }


def parse_ts(s):
    """'75', '1:15', '1:02:03.5' -> seconds."""
    parts = [float(p) for p in str(s).split(":")]
    sec = 0.0
    for p in parts:
        sec = sec * 60 + p
    return sec


def parse_seg(s):
    a, b = s.split("-", 1) if not isinstance(s, (list, tuple)) else s
    start, end = parse_ts(a), parse_ts(b)
    if end <= start:
        raise ValueError(f"segment end must be after start: {s}")
    return start, end


def reframe_filter(fit, crop_x, tag=""):
    """Filter chain (one input, one output) that turns a 16:9 shot into 1080x1920."""
    if fit == "crop":
        # Scale so height fills 1920, then crop a 1080-wide window.
        return (
            f"scale=-2:{H},"
            f"crop={W}:{H}:'max(0,min(iw-{W},(iw-{W})*{crop_x}))':0,setsar=1"
        )
    fg_w = W if fit == "blur" else int(W * 1.35)
    fg = f"scale={fg_w}:-2"
    if fit == "zoom":
        fg += f",crop={W}:ih:'(iw-{W})*{crop_x}':0"
    return (
        f"split=2[bgsrc{tag}][fgsrc{tag}];"
        f"[bgsrc{tag}]scale=-2:{H},crop={W}:{H},boxblur=28:2,eq=brightness=-0.08[bg{tag}];"
        f"[fgsrc{tag}]{fg}[fg{tag}];"
        f"[bg{tag}][fg{tag}]overlay=(W-w)/2:(H-h)/2,setsar=1"
    )


def text_filters(hook, font, size, y_frac, wrap):
    """One drawtext per line so every line is centred (TikTok style)."""
    lines = textwrap.wrap(hook, width=wrap) or [hook]
    # Balance the lines (no one-word orphan on the last line).
    for w in range(wrap - 1, 8, -1):
        cand = textwrap.wrap(hook, width=w)
        if len(cand) != len(lines):
            break
        lines = cand
    tmpdir = tempfile.mkdtemp(prefix="hook_")
    line_h = int(size * 1.28)
    top = int(H * y_frac) - (len(lines) * line_h) // 2
    filters = []
    for i, line in enumerate(lines):
        tf = os.path.join(tmpdir, f"l{i}.txt")
        with open(tf, "w", encoding="utf-8") as fh:
            fh.write(line)
        filters.append(
            "drawtext="
            f"fontfile='{font}':textfile='{tf}':fontsize={size}:fontcolor=white:"
            f"borderw={max(2, size // 22)}:bordercolor=black@0.85:"
            f"shadowx=0:shadowy={max(1, size // 30)}:shadowcolor=black@0.5:"
            f"x=(w-text_w)/2:y={top + i * line_h}"
        )
    return ",".join(filters), tmpdir


def _norm_seg(seg, source, fit, crop_x):
    """A segment is 'a-b' (uses the clip's source/fit) or a dict
    {"src": path, "t": "a-b", "fit": ..., "crop_x": ..., "precrop": "w:h:x:y"} for
    multi-source montages. precrop trims baked-in bars/watermarks before reframing."""
    if isinstance(seg, dict):
        s, e = parse_seg(seg["t"])
        return {"src": seg.get("src", source), "s": s, "e": e,
                "fit": seg.get("fit", fit), "crop_x": seg.get("crop_x", crop_x),
                "precrop": seg.get("precrop")}
    s, e = parse_seg(seg)
    return {"src": source, "s": s, "e": e, "fit": fit, "crop_x": crop_x, "precrop": None}


def build_clip(source, segs, name, out_dir, hook=None, fit="blur", crop_x=0.5,
               keep_audio=True, font=DEFAULT_FONT, size=64, text_y=0.27, wrap=24,
               speed=1.0, gamma=1.0):
    segs = [_norm_seg(x, source, fit, crop_x) for x in segs]
    inputs = []
    for sg in segs:
        if sg["src"] not in inputs:
            inputs.append(sg["src"])
    infos = {src: probe(src) for src in inputs}
    total = sum(sg["e"] - sg["s"] for sg in segs) / speed
    if not (MIN_LEN <= total <= MAX_LEN):
        raise SystemExit(f"[{name}] total length {total:.1f}s is outside {MIN_LEN:.0f}-{MAX_LEN:.0f}s")
    for sg in segs:
        if sg["e"] > infos[sg["src"]]["duration"] + 0.05:
            raise SystemExit(f"[{name}] segment {sg['s']}-{sg['e']} runs past end of {sg['src']}")
    os.makedirs(out_dir, exist_ok=True)
    audio = keep_audio and all(infos[src]["has_audio"] for src in inputs)

    parts = []
    grade = f",eq=gamma={gamma}" if gamma != 1.0 else ""
    for i, sg in enumerate(segs):
        k = inputs.index(sg["src"])
        parts.append(
            f"[{k}:v]trim={sg['s']}:{sg['e']},setpts=(PTS-STARTPTS)/{speed},fps={FPS}{grade},"
            + (f"crop={sg['precrop']}," if sg.get("precrop") else "") +
            f"{reframe_filter(sg['fit'], sg['crop_x'], tag=str(i))}[v{i}]"
        )
        if audio:
            atempo = f",atempo={speed}" if speed != 1.0 else ""
            parts.append(f"[{k}:a]atrim={sg['s']}:{sg['e']},asetpts=PTS-STARTPTS,"
                         f"aformat=sample_rates=48000:channel_layouts=stereo{atempo}[a{i}]")
    n = len(segs)
    if audio:
        parts.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[vert][ca]")
    else:
        parts.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[vert]")
    base_graph = ";".join(parts)
    in_args = [a for src in inputs for a in ("-i", src)]

    enc = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
           "-r", str(FPS), "-movflags", "+faststart"]
    aenc = ["-map", "[ca]", "-c:a", "aac", "-b:a", "160k"] if audio else ["-an"]

    clean = os.path.join(out_dir, f"{name}_clean.mp4")
    _run(["ffmpeg", "-y", "-loglevel", "error", *in_args,
          "-filter_complex", base_graph, "-map", "[vert]", *aenc, *enc, clean])
    outputs = {"clean": clean, "seconds": round(total, 2)}

    if hook:
        tf, tmpdir = text_filters(hook, os.path.abspath(font), size, text_y, wrap)
        texted = os.path.join(out_dir, f"{name}_text.mp4")
        try:
            # Burn text onto the clean render (cheap, keeps both files identical underneath).
            _run(["ffmpeg", "-y", "-loglevel", "error", "-i", clean, "-vf", tf,
                  *(["-c:a", "copy"] if audio else ["-an"]), *enc, texted])
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
        outputs["text"] = texted
        thumb = os.path.join(out_dir, f"{name}_preview.jpg")
        _run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(min(1.5, total / 2)), "-i", texted,
              "-frames:v", "1", "-q:v", "3", "-vf", "scale=540:-2", thumb])
        outputs["preview"] = thumb
    print(json.dumps({name: outputs}))
    return outputs


def scan(source, out_dir, every=5.0, cols=6, threshold=0.35):
    info = probe(source)
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(source))[0]
    sheet = os.path.join(out_dir, f"{stem}_sheet_%03d.jpg")
    rows = 5
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", source, "-vf",
          f"fps=1/{every},scale=320:-2,"
          "drawtext=fontfile='" + os.path.abspath(DEFAULT_FONT) + "':"
          "text='%{pts\\:hms}':x=6:y=6:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.6:"
          f"enable=1,setpts=N/FRAME_RATE/TB,tile={cols}x{rows}",
          "-vsync", "vfr", "-q:v", "4", sheet])
    scenes = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", source, "-vf",
         f"scale=320:-2,select='gt(scene,{threshold})',showinfo", "-an", "-f", "null", "-"],
        capture_output=True, text=True,
    ).stderr
    cuts = []
    for line in scenes.splitlines():
        if "pts_time:" in line:
            try:
                cuts.append(round(float(line.split("pts_time:")[1].split()[0]), 2))
            except ValueError:
                pass
    idx = {"source": source, "duration": info["duration"], "every": every,
           "tiles_per_sheet": cols * rows, "scene_changes": cuts}
    with open(os.path.join(out_dir, f"{stem}_scan.json"), "w") as fh:
        json.dump(idx, fh, indent=2)
    print(json.dumps({"sheets": sheet, "scene_changes": len(cuts), "duration": info["duration"]}))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("scan")
    sp.add_argument("source")
    sp.add_argument("--out", default="output/scan")
    sp.add_argument("--every", type=float, default=5.0, help="seconds between tiles")
    sp.add_argument("--threshold", type=float, default=0.35, help="scene-change sensitivity")

    cp = sub.add_parser("clip")
    cp.add_argument("source")
    cp.add_argument("--seg", action="append", required=True, help="start-end, e.g. 1:05-1:12.5")
    cp.add_argument("--name", required=True)
    cp.add_argument("--hook")
    cp.add_argument("--out", default="output/clips")
    cp.add_argument("--fit", choices=["blur", "crop", "zoom"], default="blur")
    cp.add_argument("--crop-x", type=float, default=0.5)
    cp.add_argument("--mute", action="store_true", help="drop source audio (add a trending sound later)")
    cp.add_argument("--font", default=DEFAULT_FONT)
    cp.add_argument("--size", type=int, default=64)
    cp.add_argument("--text-y", type=float, default=0.27, help="vertical centre of the hook, 0..1")
    cp.add_argument("--wrap", type=int, default=24, help="max characters per line")
    cp.add_argument("--speed", type=float, default=1.0)
    cp.add_argument("--gamma", type=float, default=1.0, help=">1 brightens dark footage (e.g. 1.15)")

    bp = sub.add_parser("batch")
    bp.add_argument("recipe")
    bp.add_argument("--out", default="output/clips")

    a = p.parse_args(argv)
    if a.cmd == "scan":
        scan(a.source, a.out, a.every, threshold=a.threshold)
    elif a.cmd == "clip":
        build_clip(a.source, a.seg, a.name, a.out, a.hook, a.fit, a.crop_x, not a.mute,
                   a.font, a.size, a.text_y, a.wrap, a.speed, a.gamma)
    else:
        with open(a.recipe) as fh:
            recipe = json.load(fh)
        for r in recipe:
            build_clip(r["source"], r["segs"], r["name"], r.get("out", a.out), r.get("hook"),
                       r.get("fit", "blur"), r.get("crop_x", 0.5), not r.get("mute", False),
                       r.get("font", DEFAULT_FONT), r.get("size", 64), r.get("text_y", 0.27),
                       r.get("wrap", 24), r.get("speed", 1.0), r.get("gamma", 1.0))


if __name__ == "__main__":
    sys.exit(main())
