# mod_actors.py — character helpers shared by all scenes (candle grip solver, sitting height, teleport holds)
import math
import bpy
import numpy as np
from mathutils import Vector, Euler
import bd

HIP = 1.99 / 5.2      # hip height / total height (blocky rig)


def sit_z(height, seat_top):
    s = height / 5.2
    return seat_top + 0.5 * s - HIP * height     # legs horizontal, leg underside on the seat


def hand_pos(arm, side, rot_deg):
    """hand-tip world position for an upper-arm rotation (parents at rest); exact, no depsgraph eval."""
    up = arm.data.bones["Upperarm." + side]
    hand = arm.data.bones["Hand." + side]
    M = up.matrix_local
    R = M.to_3x3()
    E = Euler(tuple(math.radians(v) for v in rot_deg), 'XYZ').to_matrix()
    head = M.translation
    return arm.matrix_world @ (head + R @ E @ R.inverted() @ (hand.tail_local - head))


def shoulder(arm, side):
    return arm.matrix_world @ arm.data.bones["Upperarm." + side].head_local


ANG = [(x, 0, z) for x in range(0, 157, 4) for z in range(-80, 81, 4)]
RC = 0.05      # candle radius (Roblox hands are ~0.25 m blocks, a thin birthday candle would vanish)


def candle_pair(a, b, cam_pt, tag, f_hide_before, f_blow, f_hide_after, mat, PROPS, flame_mat=None, slide_frame=1):
    """both characters grip ONE candle: hand end-faces touch the candle from opposite sides (no clipping, no float)."""
    bpy.context.view_layer.update()
    cam_pt = Vector(cam_pt)
    m0 = (Vector(a.location) + Vector(b.location)) / 2
    m0 = m0 + (cam_pt - m0).normalized() * 0.35
    sa = min(("L", "R"), key=lambda sd: (shoulder(a, sd) - m0).length)     # the two INNER arms meet in front
    sb = min(("L", "R"), key=lambda sd: (shoulder(b, sd) - m0).length)
    za = np.array([abs(q[2]) for q in ANG]); xa = np.array([q[0] for q in ANG])
    for it in range(3):
        bpy.context.view_layer.update()
        pa = np.array([tuple(hand_pos(a, sa, q)) for q in ANG]); pb = np.array([tuple(hand_pos(b, sb, q)) for q in ANG])
        u = Vector(b.location) - Vector(a.location); u.z = 0; u.normalize()
        tgt = np.array(tuple(u * (2 * RC)))
        d = pb[None, :, :] - pa[:, None, :] - tgt[None, None, :]
        cost = np.linalg.norm(d, axis=2) + 0.0005 * (za[:, None] + za[None, :]) + 0.0002 * np.abs(xa[:, None] - 90) + 0.0002 * np.abs(xa[None, :] - 90)
        i, j = np.unravel_index(np.argmin(cost), cost.shape)
        r = d[i, j]
        if np.hypot(r[0], r[1]) < 0.02:
            break
        sh = Vector((-r[0], -r[1], 0))
        if sh.length > 0.15:
            sh = sh.normalized() * 0.15
        b.location += sh        # small slide so the grips meet (max 15 cm, keeps bodies apart)
        b.keyframe_insert("location", frame=slide_frame)
    print("  spacing %.2f m" % (Vector(b.location) - Vector(a.location)).length)
    P = Vector(tuple((pa[i] + pb[j]) / 2))
    print("CANDLE %s err %.3f  %s%s %s | %s%s %s" % (tag, np.linalg.norm(d[i, j]), a.name, sa, ANG[i], b.name, sb, ANG[j]))
    cnd = bd.cyl(tag + "_Candle", PROPS, (P.x, P.y, P.z - 0.10), RC, 0.50, mat, verts=24)
    M_FLAME = flame_mat or bpy.data.materials.get("Flame") or bd.flat("Flame", "#FFB347", emit=25.0, emit_col="#FFB347")
    fl = bd.sphere(tag + "_Flame", PROPS, (P.x, P.y, P.z + 0.44), 0.034, M_FLAME, scale=(1, 1, 1.9))
    lt = bpy.data.lights.new(tag + "_Glow", 'POINT'); lt.energy = 12; lt.color = (1, 0.72, 0.4); lt.shadow_soft_size = 0.05
    lo = bd.link(bpy.data.objects.new(tag + "_Glow", lt), PROPS); lo.location = (P.x, P.y, P.z + 0.49)
    fl.scale = (1, 1, 1.9); fl.keyframe_insert("scale", frame=f_blow - 6)
    fl.scale = (0, 0, 0); fl.keyframe_insert("scale", frame=f_blow + 3)
    lt.energy = 12; lt.keyframe_insert("energy", frame=f_blow - 6); lt.energy = 0; lt.keyframe_insert("energy", frame=f_blow + 3)
    for o in (cnd, fl, lo):
        for f, h in ((1, f_hide_before > 1), (f_hide_before, False), (f_hide_after, True)):
            o.hide_render = h; o.keyframe_insert("hide_render", frame=f)
    return P, {"Upperarm." + sa: ANG[i]}, {"Upperarm." + sb: ANG[j]}


def tele_hold(arm, frames):
    """hold the previous key right up to each teleport frame (stops linear sliding between set-ups)."""
    for F0 in frames:
        for fc in bd.FC(arm):
            prev = [k for k in fc.keyframe_points if k.co.x < F0 - 0.5]
            nxt = [k for k in fc.keyframe_points if k.co.x >= F0 - 0.5]
            if prev and nxt:
                p = max(prev, key=lambda k: k.co.x)
                if p.co.x < F0 - 1.5:
                    fc.keyframe_points.insert(F0 - 1, p.co.y)
            fc.update()


