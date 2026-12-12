# TROLLHEIM: GNOMES (Content Rewards / ClipUp) - Dec 2026

- Length 8-60 s (8-10 s best for types 1-5). Real gameplay only. One idea per clip.
- All on-screen text in TikTok **Classic 2** font, placed like the example videos. English only.
- Text must match what happens on screen.
- Pay: $2 per 1k valid views ($1 on YouTube). Min payout $4 at 2,000 views ($2 on YouTube). Max $600 per clip.
- Engagement rate >= 0.8% ((likes + comments) / views). No bought, botted or boosted views.
- Hashtags: #indiegames #fantasygame #trolls #gnomes #game, plus #games #steamgames #trollheim #indiegame.
  Co-op tags (#coopgame #coopgames #coop) only when the clip shows co-op.

Video types: 1 The Chase (best), 2 Found The Game, 3 One Cool Thing, 4 Dream Life, 5 "In this game...", 7 Day 1.

## Batch 1 (Dec 12 2026)
`trollheim-gnomes-batch1.json` is the recipe for the first 4 clips (put the B-roll files in `footage/`):
`python tools/campaign_clipper.py batch campaigns/trollheim-gnomes-batch1.json`
Notes: `B-roll_3 min.mp4` has a white bar at the bottom (y >= 892), so its segments use `"precrop": "1920:892:0:0"`.
That file is soft, so prefer `zoom` over `crop` for it.
