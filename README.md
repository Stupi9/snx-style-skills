# Snx style: Roblox-look story shorts in Blender, made with Claude

Three free Claude skills that make "In this town..." Roblox-look story shorts in Blender: blocky R6 people with big 2D faces, a game-like world, a camera that never stops, one-word captions, 1080×1920 at 60 fps, rendered on your own computer.

| skill | what it does |
|---|---|
| `snx-style` | the whole video: setup, script, voice, cast, sets, crowds, preview, render, captions, final mp4 |
| `snx-style-camera-movement` | every camera move: linear dolly-ins, dutch creep, cuts on the word, crash pushes and whips on story beats, plus an automatic camera check |
| `snx-style-3d-bugs-check` | catches arms in walls, kids in trees, people walking through cars, cameras behind fences, wrong clocks and wrong faces before you waste a render |

The look and the camera numbers come from measuring the 20 most-viewed Roblox "In this town" shorts frame by frame (`snx-style/reference/style_measurements.json`). The skills copy the method and the look, never anyone's story or characters.

## Install

Keep all three folders next to each other; the camera and bug-check skills use code from `snx-style`.

**Claude Code:** copy the three folders into `~/.claude/skills/` (all your projects) or `.claude/skills/` inside one project.

```
git clone https://github.com/<you>/<this-repo>.git
cp -r <this-repo>/snx-style <this-repo>/snx-style-camera-movement <this-repo>/snx-style-3d-bugs-check ~/.claude/skills/
```

**Claude app:** zip each folder on its own (the zip holds the folder, and the folder name matches the skill name), then go to Customize > Skills, click **+**, choose **Create skill** > **Upload a skill**, and upload each zip. The app can't run Blender on your computer by itself, so for building and rendering use Claude Code (or the desktop app with your computer connected).

## Use

Ask Claude something like: *"Make a Snx style video: In this town, your shadow does what you really want to do."*

Every time, the skill first asks where your project folder and your downloads are, which graphics card you have, and where Blender is. It writes `snx_config.json` in your project folder and runs `setup_check.py`, which lists what it found and what you still need to download, with links. Nothing points at a fixed folder, so it works on Windows, Mac and Linux.

## What you need (all free)

Required: Blender 4.2+ (4.5 LTS recommended), FFmpeg, Python 3 with `pip install pillow numpy`, the Roblox Starter Rigs pack by SoftGB ($0+, includes the HD faces), and a voice (ElevenLabs free tier, or your own recording + faster-whisper).

Recommended: Quaternius Universal Animation Library 1 and 2, KayKit Character Animations, ambientCG textures, Poly Haven models. Optional: two Mixamo clips and Sketchfab models for the town.

The full list with links, exact file names and what each one is for is in [`snx-style/SKILL.md`](snx-style/SKILL.md#what-to-download-all-free). Anything optional you skip gets a simple stand-in and a `SNX MISSING` line telling you what to download.

## The rules the skills follow

- Preview stills first. No final render until you say OK. 1080p, never 4K.
- Same quality across the whole video.
- Characters come from the rig pack and free downloads, never modelled from scratch.
- Asks before spending any paid credits.
- No final render with an open camera error or a 3D intersection.

## Licences

- This repo's code and text: MIT (see `LICENSE`).
- `snx-style/scripts/fonts/DMSans-SemiBold.ttf`: DM Sans, SIL Open Font License (see `scripts/fonts/OFL.txt`).
- The downloads above are not included and keep their own licences. Don't re-share the Roblox Starter Rigs files. Credit CC-BY Sketchfab models in your video description.
- Not affiliated with Roblox Corporation.
