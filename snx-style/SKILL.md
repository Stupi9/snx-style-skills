---
name: snx-style
description: "Make a Snx style video: a Roblox-look \"In this town...\" story short built in Blender, with the same cast in every shot, people who act on the words, a camera that never stops, a 60 fps render on your own computer and one-word captions. Use for any Snx style video."
---

# Snx style video

Snx style is a Roblox-look story short (R6 blocky people, big 2D faces) in a game-realistic Blender world, told by one narrator, at 1080×1920 and 60 fps. The numbers below come from measuring the 20 most-viewed Roblox "In this town" shorts frame by frame (`reference/style_measurements.json`). Copy the **method and look** only, never another video's story, characters, jokes or signs.

Two sister skills go with it. Keep all three folders next to each other:
- **snx-style-camera-movement** for every camera move
- **snx-style-3d-bugs-check**, which must pass before any final render and again before sending

## Step 0: ask first, every time
Every time this skill starts, ask the person these questions before doing anything else. Use pop-up questions (the AskUserQuestion tool) when you have it, otherwise one short numbered message. Never guess a folder and never reuse a path from another person or another chat.

1. **Project folder:** where this video's builds, renders and jobs go. If that folder already has a `snx_config.json`, show its paths and offer "Same as last time" as the first option.
2. **Downloads folder:** where they unzipped the free downloads below. Any layout works, because the scripts search it by file name. Offer "I haven't downloaded anything yet" as an option.
3. **Graphics card:** NVIDIA RTX (OPTIX), NVIDIA GTX (CUDA), AMD (HIP), Apple Silicon Mac (METAL), Intel Arc (ONEAPI), no GPU (CPU), or "not sure" (auto).
4. **Blender:** where Blender is, if typing `blender` in a terminal doesn't start it. Usual places: Windows `C:\Program Files\Blender Foundation\Blender 4.5\blender.exe`, Mac `/Applications/Blender.app/Contents/MacOS/Blender`.
5. **Voice:** ElevenLabs, their own recorded voice, or narration they already have.

Then:
1. Write `snx_config.json` in the project folder. Get a blank one with `python scripts/setup_check.py --template snx_config.json` and fill in `project_dir`, `assets_dir`, `gpu`, `blender` (and `ffmpeg` if it isn't on PATH).
2. Run `python scripts/setup_check.py <project folder>/snx_config.json`.
3. Show the result as a short list: what was found, and for each missing item its name, link and licence.
   - **Required item missing:** stop and wait until they've downloaded it, then run the check again.
   - **Recommended item missing:** say what will look worse (simple stand-ins are used) and ask whether to go on.

Every script reads its paths from that file through `scripts/snx_config.py`. When you run a script from another folder, set the `SNX_CONFIG` environment variable to the config's full path. Anything that can't be found prints a `SNX MISSING:` line with the download link; read those lines and tell the person.

## What to download (all free)
| download | needed | where | what it's for |
|---|---|---|---|
| Blender 4.2 or newer (4.5 LTS recommended) | required | https://www.blender.org/download/ | building and rendering |
| FFmpeg | required | https://ffmpeg.org/download.html | frames + captions + voice → video |
| Python 3, then `pip install pillow numpy` | required | https://www.python.org/downloads/ | captions and assembly |
| Roblox Starter Rigs by SoftGB ($0+, type 0) | required | https://softgb.gumroad.com/l/robloxstarterrigs | the R6 body (`Starter_Blocky_Rig.blend`) and the `Roblox HD Faces` folder |
| Universal Animation Library 1 and 2 (Standard, free) by Quaternius | recommended | https://quaternius.com/packs/universalanimationlibrary.html and https://quaternius.com/packs/universalanimationlibrary2.html | idle, talk, walk, sit and other acting |
| KayKit Character Animations (free) | recommended | https://kaylousberg.itch.io/kaykit-character-animations | walk, jog, jump, cheer |
| Mixamo "Looking Around" and "Terrified" (FBX, free Adobe account) | optional | https://www.mixamo.com/ | look-around and scared reactions |
| CMU Motion Capture Database, BVH version: clips `137_15.bvh` and `91_32.bvh` | optional | http://mocap.cs.cmu.edu/ | a long idle and a real walk |
| ambientCG textures, 2K JPG: WoodFloor041, PaintedPlaster017, Wallpaper001A, Fabric004, Bricks075A, Concrete012, Asphalt015, PavingStones138, Snow006 | recommended | https://ambientcg.com/ | floors, walls, roads, fabric |
| Poly Haven models (glTF 1k) for the house example, plus any HDRI you like | recommended | https://polyhaven.com/models | furniture and props |
| Sketchfab models: a suburban house or two, pine and oak trees, a picket fence, a mailbox, a car pack, a street lamp | optional | https://sketchfab.com/ (filter: downloadable) | the town; boxes stand in for any slot left empty |
| ElevenLabs (free tier works), or your own voice + faster-whisper for word timings | required | https://elevenlabs.io/ / https://github.com/SYSTRAN/faster-whisper | narration and word timings |

Licences: don't re-share the rig pack's files. Quaternius, KayKit, ambientCG and Poly Haven are CC0. A Sketchfab model under CC-BY needs a credit line in the video description.

**Prop slots.** Point a slot at a model in `snx_config.json`, e.g. `"props": {"house_a": "C:/.../suburban_house.glb"}`. A bare file name also works if the file is inside the downloads folder. The full slot list, with what kind of model fits each one, is at the top of `scripts/examples/scene_town.py` and `scene_house.py`.

## Rules (never break these)
- **Preview stills first,** as one contact sheet. A final render only after the person says OK. 1080p only, never 4K.
- **Quality stays the same** across the whole video: same render profile, same cast, same lighting per location. A fix is re-rendered at exactly the same settings.
- **Characters come from the rig pack and free downloads.** Never model characters from scratch.
- **Everything is saved inside the project folder they chose,** and rendered on their own computer.
- **Ask before spending paid credits** of any kind (voice, cloud render, anything).
- **People feel alive.** They act on the words, at natural speed. The camera is fast; the people are not.
- **Give real time estimates, and keep them.** If a time is going to slip, say so before it passes.

## The look (measured; targets for the grade)
| thing | Snx style |
|---|---|
| people | classic R6 (6 blocks), mesh hair, knit and fabric clothes (`mod_clothes`), 2D HD faces swapped on key words (never lip-sync) |
| day, warm (about 66% of the video) | brightness 0.42, contrast 0.22, saturation 0.54, white point 0.85, warm highlights +0.16; high 3/4 sun, soft grey shadows, light haze, soft bloom |
| night, cool (about 34%) | brightness about 0.19, saturation 0.69, blue-violet moon, warm practicals (windows, lamps, string lights), no clipped whites |
| interiors | warm amber top light, cream walls, rugs, frames and clutter, bloom on every emissive |
| colour | AgX (exteriors: Medium High Contrast; interiors: Punchy), compositor fog-glow bloom (threshold 0.85) |
| edit | cut on the narration word, median shot 1.4 s, about 40 cuts a minute, hard cuts, white flash (never black) for big turns |
| captions | ONE word at a time, white, black outline, soft shadow, centred about 69% down, DM Sans SemiBold (bundled in `scripts/fonts/`) |
| never | static shots, eased moves, strong DOF, slow motion, dissolves, multi-word or coloured captions, emoji, UI overlays, R15 |

## Movement (people)
- **Walk:** one step every 21–25 frames for kids, 25–29 for adults, at 60 fps. Jog 17–19 frames per step. Runners are about 5% of a crowd. Never speed clips up 2–4×; it looks like running with no feeling.
- **Crowds** (`mod_crowd.make_crowd`): about 48 walkers with lanes on the road and sidewalks, kids about 60%, props carried about 70%. Plan the paths over the hook section, animate to the end, and keep clear of the camera lines (`keep_clear`).
- **Acting:** the clips in `mod_mocap` (idle, talk, yes, no, look_around, scared, dance, jump, sit, walk, jog, run, wave, cheer_arms, clap) plus head beats on key words (`cast.head_beats`). A clip whose download is missing falls back to a simpler pose and prints `SNX MISSING`.

## Cast: the same people in every shot
Define every character once in `cast.py`: height, skin, hair, clothes and default face. Build them only with `cast.make(name, ...)`. Each character's clothes use a fixed seed, so they look identical in every scene and every .blend. Keep a face chain per character, `((png, frame), ...)`, keyed to the story beats. Look at each face image before using it, because file names lie: "Don't Wake Me Up" is an angry face.

## Script
Write the story before anything is built, and get the person's OK on it before any voice is made.
- The first line states the world's rule: "In this town, ..." The rule has to be something you can see.
- One kid narrator, first person, simple words, like telling a friend what happened.
- Show the rule working early, and plant small details that pay off later.
- One twist. End on a cliffhanger or a punch line.
- 60–90 s for a short, about 4 words a second. Read it out loud and cut anything that sounds written.

## Pipeline (in this order)
1. **Script:** as above. The person approves it.
2. **Voice:** make the narration .mp3 and its word timings (ElevenLabs "with timestamps", or faster-whisper with `word_timestamps=True` on their own recording). Build `timeline_words.json`: a list of `{"word": "town", "start": 0.42, "end": 0.71}` in seconds, one entry per word, each held until the next word starts, max 0.9 s.
3. **Timeline:** one global 60 fps timeline, `F(t) = round(t*60)+1`. Plan the shots from the word timings: about one shot per phrase, cut on the word.
4. **Build scripts:** one rerunnable script per location (`scene_<place>.py`; copy the two in `scripts/examples/` as a starting point), using `bd.py` (boxes, materials, assets, characters, lights), `cast.py`, `mod_town.py`, `mod_tower.py`, `mod_crowd.py`, `mod_mocap.py`, `mod_actors.py` and `mod_clothes.py`.
   - Each script saves one .blend with every shot as a camera on timeline markers.
   - Use versioned file names (`scene_house_v9.py`). Check the md5 before queueing, because a stale copy can get rendered.
   - Build with: `blender -b -P scripts/build_scene.py -- scene_house.py <project>/builds`
5. **Preview:** render a preview contact sheet (profile `preview`, 50%, a still every 60–90 frames). Show the person and wait for their OK.
6. **Check:** run the snx-style-3d-bugs-check skill until the total is 0, and the camera check has 0 errors.
7. **Final render:** profile `final16nb` at 100%:
   - Cycles 16 samples, adaptive threshold 0.045
   - GPU denoise (OptiX on NVIDIA RTX, OpenImageDenoise elsewhere), RGB + albedo + normal
   - bounces 6/3/2
   - compositor vector motion blur instead of 3D motion blur
   - persistent data, texture limit 2048
   - JPEG q93, frames `f_%04d.jpg`

   Rough speed on a 12 GB RTX card: 4–5 s a frame for interiors, about 7 s for big exteriors.
   `blender -b scene.blend -P scripts/render_frames.py -- <start> <end> 1 <outdir> final16nb 100`
8. **Assemble:** `python scripts/assemble_seg.py seg.mp4 <f_first> <f_last> timeline_words.json <dir1> [dir2 ...]` makes video-only segments with burned one-word captions (later frame folders override earlier ones). Then `python scripts/assemble_seg.py --join out.mp4 voice.mp3 <f_first> seg1.mp4 seg2.mp4 ...` adds the narration (AAC 192k). Keep the master (crf 16) in `<project>/renders/` and send a crf 22 copy.
9. **Check before sending:** first, middle and last frame of every shot. Then send. If something is known to be bad, name the shot and its time.

## The render queue (optional, for long renders)
- `runner.py` runs inside the Blender window. Paste the one line from its header into Blender's Python console (Scripting tab), with their real config path. It runs `<project>/_jobs/queue/*.job` one at a time, in name order, and writes `heartbeat.txt`.
- Job format: `{"blend": optional, "script": path, "args": [...]}`. `build_scene.py` builds a scene; `render_frames.py start end step outdir profile pct` renders. Existing frames are skipped, so a stopped render resumes.
- **Stop a render:** create a file named `_stop` in its output folder, then move it away once the next job starts.
- **Two streams at once** (about 35% more frames per hour on a 12 GB card): queue `spawn_chain.py` with a chain JSON of jobs. It starts a second Blender next to the runner. Give each stream its own output folder. `wait_for.py` starts a stream after another one finishes.
- **Hold jobs** by moving them into `_jobs/hold/`. Never delete a job; move it.

## Lessons from real builds
- **Deliver on time.** Assemble and send the moment a part is done; nothing happens while the chat is idle.
- A camera-check failure in the log must stop the render. A shot once went out pushing into a fence because a FAIL was ignored.
- Climbing trees, sitting at tables and beds, sofas and stairs are where bodies go into things. Check those first.
- Colour a sky dome by view direction. Read every clock against the script.
- When you fix one shot, change only that shot's frame range, so the other rendered shots stay identical.
