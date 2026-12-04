---
name: snx-style-3d-bugs-check
description: Check a Blender video scene for 3D problems before any final render, and again before sending, so nothing passes through anything and no shot goes out broken. Use for every Snx style (Roblox-look Blender story) video and any Blender video render.
---

# Snx style 3D bugs check

Run this on every built `.blend` before any final render, and again on the rendered frames before you send a clip. A final render is blocked until every step passes. Nothing counts as passed until you have checked it.

Every rule here comes from a real build that went wrong:
- a kid inside a tree trunk
- stair posts poking an arm
- an IV pole in the middle of a window shot
- a man walking through a parked car
- a camera pushing into a picket fence
- a flat brown sunrise sky with ring seams
- a clock showing 7:00 instead of 6:00
- an angry face used as a sleeping face

## Before you start
- Needs Blender 4.2 or newer, and Python 3 with Pillow (`pip install pillow`) for the contact sheet. Nothing else to download.
- The scripts use `bd.py` and `snx_config.py` from the **snx-style** skill. Keep the `snx-style` folder next to this one; the scripts find it on their own.
- Ask the person which `.blend` to check and where their project folder is, if you don't already know from this chat. Reports go next to the .blend (or into `<project>/checks/`), never into a fixed folder.

## Tools (in `scripts/`)
| file | what it does |
|---|---|
| `mod_intersect.py` | the 3D intersection checker (world-space BVH triangle overlap + depth test), per shot, on-screen hits only |
| `check_intersect.py` | runs it on a whole .blend: `blender -b -P check_intersect.py -- scene.blend 6 report.json [shot filter...]` → prints `INTERSECT ...` lines and `INTERSECT TOTAL n` |
| `hit_sheet.py` + `hit_sheet_compose.py` | renders each hit's frame from the shot's camera and circles the spot in red: `blender -b -P hit_sheet.py -- scene.blend report.json hits/` then `python hit_sheet_compose.py hits/ hits.jpg` |
| `mod_clip.py` | crowd vs parked cars: `fix_clips_in_shot(rigs, cars, f0, f1)` hides a walker that goes through a car, for that shot only |

Shots are read from the scene's camera markers. A shot fails when its camera marker is missing.

## Steps (in this order)
1. **Camera check.** Search the build log for camera-check `FAIL` / `ERR`: too close, near clip, inside a mesh, foreground blocking (see the snx-style-camera-movement skill). Any error means you fix the camera and rebuild. Never decide an error is "probably fine".
2. **3D intersection check.** Run `check_intersect.py` with step 6 (step 4 for short shots).
   - **What it tests:**
     - every character part (arms, legs, head, hair, hats) against every other mesh and every other character
     - props against props and against architecture (walls, sills, stairs)
   - **What counts as an error:** something more than 3.5 cm inside something else, on screen, or a thin object crossing another from side to side.
   - **Look at the hits:** render `hit_sheet` and look at every red circle.
   - **Fix and repeat:** move the person or prop, change the pose, or reframe, then rebuild and re-run until `INTERSECT TOTAL 0`.
3. **Allow list: contact that is meant to be there, and nothing else.** Every entry must be justified by a picture from the hit sheet:
   - legs under a blanket
   - a head on a pillow
   - a held candle or cup
   - an IV line or monitor lead into the body
   - a piggyback
   - a driver inside his car
   - licking or touching snow
   - Pass it as `allow=[(regexA, regexB), ...]`.
4. **Crowd scan.** For crowds, run `mod_clip` for walkers vs parked cars on every shot. Hide offenders for that shot only, so shots already rendered stay identical.
5. **Look at every shot yourself.** Check the first, middle and last frame of every shot at full size, rendered from the exact .blend the final will use. Things to catch:
   - a camera behind a fence or wall
   - a missing or half-cut subject
   - a tall prop in the middle of the frame
   - floating or sinking objects
   - a wrong face
6. **Sky.** Colour a sky dome by the view direction (Geometry > Incoming, flipped), or use the World shader. Never use the dome's own normal: from inside it flips and gives a flat, muddy sky with ring seams. On a still, check for bands, seams, box or dome edges, and colour casts.
7. **Readable props.** Read every clock, sign, calendar and screen against the script. A clock helper given `(6, 60)` shows 7:00; use `(5, 60)` for 6:00.
8. **Faces.** Check each face by looking at the image, never by its file name. "Don't Wake Me Up" is an angry face; for sleep use a closed-eye face ("Singing").
9. **Textures.** Big visible surfaces must fit the object. A blanket must be soft and matte, not a dark glossy checker. Check the colour map's brightness and roughness first.
10. **Stand-ins.** Search the build log for `SNX MISSING`. A grey box where a house or a sofa should be is a bug in a final render. Tell the person what's missing and its download link, or get their OK to ship with the stand-in.
11. **After the final render, before sending.** Open the first, middle and last rendered frame of every shot. If one is wrong, fix it and re-render only that shot's frames, then assemble. If a clip must go out with a known bad shot, name the shot and its time.

## Fix recipes that worked
- **Climbing or hugging a tree:** run an overlap grid over side (N/E/S/W), height and distance from the trunk. Keep the placement with no crossings beyond the palms. Gnarly trunks have root flares low and forks high, and one side is usually clean.
- **Seated person next to a table, cake or bed rail:** move the prop 8 cm away and 6 cm lower, or move the person 10–14 cm back. Then re-check the reach pose: the hand should end at the object, not inside it.
- **Sofa:** sit people toward the middle, not on the armrest edge.
- **Stairs:** sit people 8 cm forward so their back clears the next step. Stair posts with no handrail look like spikes, so frame around them (shoot from lower on the stairs) or build a real sloped rail.
- **A tall prop in the middle of the frame (IV pole, lamp):** move the camera so the prop is out of frame. Don't move the prop: that changes every other shot.
- **Re-rendering:** keep every shot's earlier frames identical. Change things only inside the shot's frame range (keyed hide, stage keys at the shot start), and re-render only those frames at the same settings.

## Never
- Render or send with an open camera error, an intersection hit that is not on the allow list, a crowd-scan hit, or a shot nobody looked at.
- Grow the allow list to make the total 0. Fix the scene instead.
