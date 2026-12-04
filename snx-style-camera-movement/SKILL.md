---
name: snx-style-camera-movement
description: "Camera movement for Snx style videos (Roblox-look Blender story shorts). The camera never stops: linear dolly-ins with a dutch creep, cuts every 1.4 s on the narration word, crash pushes and whips only on story beats. Use for every shot of an Snx style video."
---

# Snx style camera movement

The camera grammar measured from the 20 most-viewed Roblox "In this town" shorts: about 131,000 frames and 1,448 real shots, every frame measured and 846 shots checked by eye. It's built in Blender with `scripts/mod_cam.py` and checked with `scripts/mod_camqa.py`. These are fast cameras with calm people: the camera moves, the characters act at natural speed.

## Before you start
- This skill uses `bd.py` and `snx_config.py` from the **snx-style** skill. Keep the `snx-style` folder next to this one; the scripts find it on their own.
- Paths come from the person's `snx_config.json` (the snx-style skill asks for it at the start of every video). Never type a fixed folder into a script.
- Needs only Blender 4.2 or newer. Nothing else to download.

## The 7 rules
1. **The camera never stops.** There are 0 locked-off shots; even "still" shots creep 1–2%.
2. **The default move is a slow, straight dolly-in** (a real dolly, not an FOV zoom). 80% of shots push in. The median push is **+16.6% per shot**, about **+12.7% per second**.
3. **No easing.** Speed is the same at the start, middle and end of a shot. Use **LINEAR** keys only (`mod_cam.drift_shot` / `oner(interp='LINEAR')`).
4. **A slow dutch roll rides on the push.** About 1 shot in 3 rolls 2–5°, at about 3.3°/s, clockwise or counter-clockwise at random.
5. **Shots are short.** Median **1.40 s** (most are 0.8–2.0 s, max about 3.4 s), about 40 cuts a minute. Cut on the narration word, while the camera is still moving.
6. **Big moves only on story beats:**
   - crash push-ins of +40% to +290% on a shock face or a key prop, often with a face swap on the same beat
   - whips: about 9% of shots
   - orbits for time passing
   - crane-down reveals from a sign
   - shake only on impacts
7. **Normal lens, eye level, no DOF blur.** Vertical FOV about 70° (Roblox default), 80–90° for wide or ground shots, 45–55° for faces.

## Move mix (what a whole video should look like)
| move | share |
|---|---|
| push-in (> +3%) | 80% |
| tilt (64% tilt UP, so low shots look up as they push) | about 36% |
| pan | about 29% |
| roll ≥ 2° | 37% |
| pull-out | about 12% |
| whip | about 9% |
| lead in front of a walker / side-track | about 10% |
| orbit, crane, POV | 2–4% each |

**Framing mix:**
- **Shot sizes:** MS 25%, WS 15%, CU 10%, FS 9%, MCU 8%, inserts about 10% (props, signs, screens), ECU 3%.
- **Angles:** eye level 58%, low 17%, high 11%.
- **Walkers:** shoot from knee or waist height.

## Recipes (Blender)
- **A normal shot:** `mod_cam.drift_shot(name, CAMS, t0, t1, loc0, target0, loc1, target1, roll0, roll1, fov0, fov1, shake=0.2-0.3)`. That's two keys, linear.
  - Push distance: for a push of z, the camera goes from distance d to d/(1+z). Median: 3 m → 2.57 m over 1.4 s.
  - Let the FOV close 2–4° over the shot as well (for example 66 → 62) for extra push.
- **A oner with holds and whips:** `mod_cam.oner(name, CAMS, [(t, loc, target, roll, vfov), ...], f0, f1, interp='LINEAR')`. Example: hold on a group, whip on the key word, then hold.
- **Crash push:** go from 3 m to 1.9 m in 0.4–0.5 s on the shock word (the only allowed ease-out: fast start, settle).
- **Walker:** put the camera in front at knee or waist height and back away at about 70% of the walker's speed, so the walker grows in frame. Runs can end in the lens; use that as a wipe to the next shot.
- **Shake:** handheld noise about 0.2–0.3° for calm shots (`bd.handheld`). Use about 0.5% of frame width, for 0.2–0.5 s, only on impacts.
- **Transitions:** hard cuts. White flash (2–3 frame ramp, 0.2 s hold) for big turns, never black. In-world wipes (a door, a body passing the lens) hide cuts.

## Camera checks (every build, before any render)
- **The camera check must pass.** Run `mod_camqa.auto_fix_clearance(cam, f0, f1, min_clear=0.3)`, then `mod_camqa.check_camera(cam, f0, f1, step=3)` per shot (or `check_shots()` for all markers). From a terminal: `blender -b scene.blend -P scripts/mod_camqa.py -- [report.md] [f0 f1]`. The log must show **0 errors**: too close, near clip, inside a mesh, foreground blocking. **A FAIL stops the render.** Fix the camera and rebuild; never decide it is "probably fine". (A shot once went out pushing into a picket fence because a FAIL was ignored.)
- **Ray-cast the subject:** a ray from the camera to the subject must hit the subject, not a wall, fence, roof or hill. The subject must sit inside 0.1–0.9 of the frame (`world_to_camera_view`).
- **Placement traps:**
  - Never put the camera behind a fence, railing or wall line.
  - Keep tall props (IV poles, lamps, posts) out of the middle of the frame: move the camera, not the prop.
  - Stair posts across a face look like spikes; shoot from lower on the stairs instead.
  - Don't half-cut heads at the frame edge; frame both faces of a two-shot or cut to inserts.
- **Speed report:** `mod_cam.speed_report(cam, f0, f1)` prints m/s and deg/s per 6 frames. Holds should read near 0.3 m/s, whips 3+ m/s.
- **After you change a camera,** render a test still at that shot's middle frame and look at it before queueing the final.

## Never
- A static locked-off shot, a Bezier ease-in/out move, strong depth-of-field blur, slow motion, speed ramps, freeze frames, dissolves or fades to black.
- A shot longer than about 3.4 s, except a rare orbit.
- Queueing a final render with an open camera-check error.
