# mod_cam.py — "camera never stops" grammar: speed-ramped oners, holds that still drift, handheld noise
import math
import os
import sys
import bpy
from mathutils import Vector

try:
    import bd
except ImportError:
    def _snx_scripts():
        """folder with bd.py: this folder, the current folder, or the snx-style skill next to this one."""
        here = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))
        skill = os.path.dirname(here)
        for d in (here, os.getcwd(), os.path.join(skill, "..", "snx-style", "scripts"),
                  os.path.join(skill, "..", "..", "snx-style", "scripts")):
            if os.path.isfile(os.path.join(d, "bd.py")):
                return os.path.normpath(d)
        return None
    _d = _snx_scripts()
    if _d is None:
        print("SNX MISSING: bd.py not found -> put the snx-style skill next to this one (skills/snx-style/scripts/bd.py)")
        raise ImportError("bd.py not found: put the snx-style skill next to snx-style-camera-movement")
    if _d not in sys.path:
        sys.path.insert(0, _d)
    import bd


def _fcurves(idblock):
    """F-curves of an ID's own action slot. In Blender 4.4+ a camera and its data share one action with two
    slots, and the old action.fcurves only shows the first one (the lens keys would be missed)."""
    ad = getattr(idblock, "animation_data", None)
    act = ad.action if ad else None
    if act is None:
        return []
    slot = getattr(ad, "action_slot", None)
    if slot is not None and len(getattr(act, "layers", ())):
        from bpy_extras import anim_utils
        cb = anim_utils.action_get_channelbag_for_slot(act, slot)
        return list(cb.fcurves) if cb is not None else []
    return list(act.fcurves) if hasattr(act, "fcurves") else []


def _cam(name, c, fov):
    cd = bpy.data.cameras.new(name)
    cd.sensor_fit = 'VERTICAL'; cd.lens_unit = 'FOV'; cd.angle = math.radians(fov)
    cd.clip_start = 0.02; cd.clip_end = 900
    return bd.link(bpy.data.objects.new(name, cd), c)


def oner(name, c, keys, f_start, f_end, shake=0.25, interp='BEZIER'):
    """keys: [(t_seconds, loc, target, roll_deg, vfov_deg), ...] — Bezier through all of them.
    Speed comes from key spacing: far apart keys = whip, close keys = near-hold (but never fully static)."""
    cam = _cam(name, c, keys[0][4])
    prev = None
    for (t, loc, tgt, roll, fov) in keys:
        f = bd.F(t)
        e = bd.look_euler(loc, tgt, roll)
        if prev is not None:
            e.make_compatible(prev)
        prev = e
        cam.location = loc; cam.rotation_euler = e
        cam.keyframe_insert("location", frame=f); cam.keyframe_insert("rotation_euler", frame=f)
        cam.data.angle = math.radians(fov); cam.data.keyframe_insert("lens", frame=f)
    for fc in _fcurves(cam) + _fcurves(cam.data):
        for k in fc.keyframe_points:
            k.interpolation = interp
            k.handle_left_type = k.handle_right_type = 'AUTO_CLAMPED'
        fc.update()
    if shake > 0:
        bd.handheld(cam, strength_deg=shake, scale=22.0, loc_cm=0.8)
    m = bpy.context.scene.timeline_markers.new(name, frame=f_start); m.camera = cam
    return cam


def drift_shot(name, c, t0, t1, loc0, tgt0, loc1, tgt1, roll0=0.0, roll1=0.0, fov0=60, fov1=None, shake=0.3):
    """a short cut-in shot that keeps drifting (linear push + roll creep + handheld)."""
    fov1 = fov0 if fov1 is None else fov1
    cam = oner(name, c, [(t0, loc0, tgt0, roll0, fov0), (t1, loc1, tgt1, roll1, fov1)], bd.F(t0), bd.F(t1), shake=shake, interp='LINEAR')
    return cam


def speed_report(cam, f0, f1):
    """camera translation speed (m/s) and angular speed (deg/s) per 6 frames, to spot holds and whips."""
    sc = bpy.context.scene
    fps = sc.render.fps / sc.render.fps_base
    last = None
    rows = []
    for f in range(f0, f1 + 1, 6):
        sc.frame_set(f)
        m = cam.matrix_world.copy()
        if last is not None:
            dp = (m.translation - last.translation).length * fps / 6
            dq = math.degrees(m.to_quaternion().rotation_difference(last.to_quaternion()).angle) * fps / 6
            rows.append((f, round(dp, 2), round(dq, 1)))
        last = m
    return rows
