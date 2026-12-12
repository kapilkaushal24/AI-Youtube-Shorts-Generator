---
name: campaign-clipping
description: Make rule-compliant vertical gameplay clips for paid clipping campaigns (Content Rewards, Whop, ClipUp). Use when the user shares a campaign page, a clipping guidelines doc, or Drive footage and asks for Shorts/TikToks/Reels.
---

# Campaign clipping

Paid clipping campaigns reject clips that break the brief, so the brief comes first and creativity second.

## 1. Read the brief before touching footage
- Campaign page: payout per 1k views per platform, minimum payout, eligible countries.
- Guidelines doc: allowed length, required on-screen font, text placement, language,
  "video types" with example hooks, required/forbidden hashtags, sounds, rejection reasons.
- Hook docs next to the footage often list timestamps of the best moments. Use them first.
- Write the rules into `campaigns/<campaign>.md` so later clips follow the same rules.

## 2. Get the footage
- Drive connector only downloads files up to 10 MB. Larger videos must be downloaded by
  the user to a local folder, then read through device folder access.
- Prefer the smallest files that contain the moment you need.

## 3. Find moments
    python tools/campaign_clipper.py scan footage.mp4 --every 3 --out output/scan
Look at the contact sheets (timestamp in each tile) and `*_scan.json` scene changes.

## 4. Cut
    python tools/campaign_clipper.py clip footage.mp4 --seg 1:05-1:12 \
        --hook "POV: you just found the game" --name found_game --fit blur
- `--fit blur` keeps the whole 16:9 shot (wide shots, giants); `crop --crop-x 0..1` for
  close action; `zoom` in between. `--mute` if a trending sound will be added in-app.
- Every clip renders `_clean.mp4` (no text) and `_text.mp4` (hook burned in, Montserrat
  SemiBold as a stand-in) plus `_preview.jpg`. Check the preview image before delivering.
- The tool refuses clips outside 8-60 s.

## 5. Text, font and sound rules
If the brief requires a platform font (e.g. TikTok "Classic"), the burned-in text is a
placement preview only: upload `_clean.mp4` into the TikTok/CapCut editor and type the hook
there in that font. Text must describe exactly what is on screen.

## 6. Deliver per clip
Video files, hook text, caption, title, description, hashtags (only co-op tags if the clip
shows co-op), and which campaign "type" it is. Never upload for the user, never buy views.
