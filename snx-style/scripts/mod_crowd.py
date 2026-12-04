# mod_crowd.py — background crowd for the "Birthday Trade" street shots (R6 rigs, textured Roblox clothing).
#
#   make_crowd(coll, n, lanes, f0, f1, seed=0, cam=None, keep_clear=(), theme="birthday", **kw) -> [armature, ...]
#   check_crowd(arms, f0, f1, cam=None, keep_clear=(), ...)                                       -> report dict
#
# Everything is PLANNED first as 2-D footprints per frame (numpy, cheap), then only the accepted people are built:
#   * ~65% walk with their lane, ~15% against it, ~20% stand in talking groups of 2-3 (idle + look-around + laugh/cheer)
#   * ~1 in 8 walking kids jog/run; cadence 9-11 f/step (run 9-10) so the street reads at the reference pace
#   * footprints never overlap, centre spacing >= 1.2 m, nobody inside keep-out cylinders / camera lines of sight
#   * with cam: nobody within 0.7 m of the lens at any frame; exactly 2-3 "lens passers" at 0.8-1.2 m (parallax),
#     everyone else >= 1.2 m; nobody within 0.5 m of the camera->target line during a keep_clear hold
# Motion: mod_mocap.locomote / apply_clip (retargeted UAL/KayKit/Mixamo clips) when at least one mocap file is
# there, else a foot-locked procedural R6 walk/run/idle (zero slide by construction, feet on the ground every frame).
# After building, check_crowd() measures the real rigs (bone OBBs + props) every frame; violators are rebuilt
# elsewhere once and dropped if they still fail.  The last report is in mod_crowd.LAST.
import math, random, time
import numpy as np
import bpy
from mathutils import Vector, Matrix
import bd

FPS = bd.FPS
PRE = 14                     # walkers start this many frames before f0, so they are mid-stride on the first frame
LAST = {}

SKINS = ["#F6D2B0", "#F2C9A0", "#E8B48C", "#E0A878", "#D29A6A", "#C88A5A", "#A86E45", "#8D5A3B", "#6B4430", "#F0B48A"]
HAPPY = ["Friendly Smile.png", "Cheerful Grin.png", "Joyful Smile.png", "Super Happy Joy.png", "Smiling Girl.png",
         "Xtreme Happy.png", "Laughing Fun Face.png", "Whistle.png", "Singing.png"]
ADULT_FACES = ["Friendly Smile.png", "Man Face.png", "Woman Face.png", "Cheerful Grin.png", "Smiling Girl.png", "Joyful Smile.png"]
HAIRS = [("rbx", "Man_238", "Brown_Hair", None), ("rbx", "Woman_239", "Chestnut_Bun", None),
         ("rbx", "Cindy_606", "NeoClassic_Female_v2_Hair", None), ("rbx", "John_126", "John_s_Hair", None),
         ("rbx", "Casey_127", "Casey_s_Hair", None), ("rbx", "Oakley_125", "Oakley_s_Hair", None),
         ("rbx", "Lin_130", "Lin_s_Hair", None), ("rbx", "Man_238", "Brown_Hair", "dark"),
         ("rbx", "John_126", "John_s_Hair", "dark"), ("rbx", "Woman_239", "Chestnut_Bun", "dark")]
GRAY_HAIR = [("rbx", "Man_238", "Brown_Hair", "gray"), ("rbx", "Woman_239", "Chestnut_Bun", "gray")]
BEANIES = ["#D9473F", "#2F6BD8", "#F2C230", "#3FA36B", "#8E5BD0", "#E86A2C", "#2CB5C8", "#D94A8A", "#F2F2F2", "#1F2A44"]
PARTY = [("#E8546B", "#FFFFFF"), ("#3D7BE0", "#F2C230"), ("#F2C230", "#E8546B"), ("#7BE36B", "#FFFFFF"), ("#B36BFF", "#F2C230")]
BALLOONS = ["#FF4D6D", "#4DA3FF", "#FFD23F", "#7BE36B", "#B36BFF", "#FF8A3D", "#FF6FD8"]
GIFTS = [("#D94A3A", "#F2C230"), ("#3A7BD9", "#FFFFFF"), ("#2FA35B", "#D94A3A"), ("#F2C230", "#3A7BD9"), ("#9B4AD9", "#F2C230")]


# =====================================================================================  small helpers
def _mm():
    """mod_mocap if it imports and has mocap files; None -> procedural fallback."""
    try:
        import mod_mocap
        for fn in ("locomote", "apply_clip", "layer", "stride"):
            if not hasattr(mod_mocap, fn):
                raise AttributeError(fn)
        if hasattr(mod_mocap, "has_mocap") and not mod_mocap.has_mocap():
            print("[crowd] no mocap files found -> procedural walk/idle")
            return None
        return mod_mocap
    except Exception as e:
        print("[crowd] mod_mocap not used:", repr(e)[:160])
        return None


def _spec(mm, clip):
    """the clip spec mod_mocap really plays for a short name (after its fallbacks)."""
    if hasattr(mm, "resolve_action"):
        return mm.resolve_action(clip) or {}
    return mm.ACTIONS.get(clip, {}) if hasattr(mm, "ACTIONS") else {}


_MAT = {}


def _mat(key, col, rough=0.5, emit=0.0, emit_col=None):
    m = _MAT.get(key)
    if m is None or m.name not in bpy.data.materials:
        m = bd.flat("Crowd_" + key, col, rough=rough, emit=emit, emit_col=emit_col)
        _MAT[key] = m
    return m


def _fwd(rz):
    return (-math.sin(rz), math.cos(rz))


def _rz(fx, fy):
    return math.atan2(-fx, fy)


# =====================================================================================  camera sampling
def _cam_track(cam, frames):
    """per-frame camera position (F,3), rotation (F,3,3), tan half-FOV (F,2) sampled with frame_set (all frames)."""
    sc = bpy.context.scene
    keep = sc.frame_current
    P, R, T = [], [], []
    rx, ry = sc.render.resolution_x, sc.render.resolution_y
    for f in frames:
        sc.frame_set(int(f))
        m = cam.matrix_world
        P.append(tuple(m.translation)); R.append([list(r) for r in m.to_3x3().normalized()])
        cd = cam.data
        fit = cd.sensor_fit
        if fit == 'AUTO':
            fit = 'HORIZONTAL' if rx >= ry else 'VERTICAL'
        if fit == 'VERTICAL':
            th = (cd.sensor_height / 2) / cd.lens; tw = th * rx / ry
        else:
            tw = (cd.sensor_width / 2) / cd.lens; th = tw * ry / rx
        T.append((tw, th))
    sc.frame_set(keep)
    return np.array(P), np.array(R), np.array(T)


def _visible(pts, CP, CR, CT, max_d=32.0):
    """pts (F,3) -> bool (F,) inside the camera frustum (with a small border) and closer than max_d."""
    d = pts - CP
    loc = np.einsum('fji,fj->fi', CR, d)            # world -> camera (R^T d)
    depth = -loc[:, 2]
    ok = (depth > 0.3) & (depth < max_d)
    with np.errstate(divide='ignore', invalid='ignore'):
        xn = loc[:, 0] / (depth * CT[:, 0]); yn = loc[:, 1] / (depth * CT[:, 1])
    return ok & (np.abs(xn) < 1.05) & (np.abs(yn) < 1.05)


# =====================================================================================  planning model
class _Ag:
    """one planned person: footprint per frame (root px,py; forward fx,fy) + body extents (metres)."""
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def ext(self):
        h = self.h
        if self.role == "stand":
            hw, fr, bk = 0.48 * h, 0.34 * h, 0.27 * h
        elif self.gait == "run":
            hw, fr, bk = 0.44 * h, 0.48 * h, 0.48 * h
        else:
            hw, fr, bk = 0.42 * h, 0.34 * h, 0.34 * h
        if self.prop == "present":
            fr = max(fr, 0.62 * h)
        elif self.prop == "candle":
            fr = max(fr, 0.52 * h)
        top = h * (1.24 if self.hat == "party" else 1.13)
        if self.prop == "balloon":
            top = max(top, 0.43 * h + self.string + 0.4)
        self.hw, self.hd, self.off, self.top = hw, (fr + bk) / 2, (fr - bk) / 2, top


def _walk_arrays(ag, FR):
    t = (FR - ag.fs) / FPS
    s = ag.v * t
    ph = 2 * math.pi * s / ag.lam + ag.ph
    ag.px = ag.xs + ag.d * s
    ag.py = ag.yt + ag.A * np.sin(ph)
    dy = ag.A * 2 * math.pi / ag.lam * np.cos(ph)
    nrm = np.sqrt(1 + dy * dy)
    ag.fx = np.full_like(t, float(ag.d)) / nrm
    ag.fy = dy / nrm


def _stand_arrays(ag, FR):
    n = len(FR)
    ag.px = np.full(n, ag.x); ag.py = np.full(n, ag.y)
    f = _fwd(ag.rz)
    ag.fx = np.full(n, f[0]); ag.fy = np.full(n, f[1])


def _rect(ag):
    """rect centre (F,), forward (F,), right (F,) for SAT."""
    cx = ag.px + ag.fx * ag.off
    cy = ag.py + ag.fy * ag.off
    return cx, cy, ag.fx, ag.fy, ag.fy, -ag.fx


def _overlap(ag, others, margin):
    """bool: does ag's footprint overlap any other footprint (or come closer than 1.25 m centre to centre) at any frame."""
    if not others:
        return False
    cx, cy, fx, fy, rx, ry = _rect(ag)
    O = [_rect(o) for o in others]
    OX = np.stack([o[0] for o in O]); OY = np.stack([o[1] for o in O])
    OFX = np.stack([o[2] for o in O]); OFY = np.stack([o[3] for o in O])
    ORX = np.stack([o[4] for o in O]); ORY = np.stack([o[5] for o in O])
    OHD = np.array([o.hd for o in others])[:, None]; OHW = np.array([o.hw for o in others])[:, None]
    PX = np.stack([o.px for o in others]); PY = np.stack([o.py for o in others])
    c2c = np.hypot(PX - ag.px, PY - ag.py)
    if (c2c < 1.25).any():
        return True
    dx, dy = OX - cx, OY - cy
    sep = np.zeros(OX.shape, bool)
    for nx, ny in ((fx, fy), (rx, ry), (OFX, OFY), (ORX, ORY)):
        dist = np.abs(dx * nx + dy * ny)
        ra = ag.hd * np.abs(fx * nx + fy * ny) + ag.hw * np.abs(rx * nx + ry * ny)
        rb = OHD * np.abs(OFX * nx + OFY * ny) + OHW * np.abs(ORX * nx + ORY * ny)
        sep |= dist > ra + rb + margin
    return bool((~sep).any())


def _box_dist(ag, P, idx=None):
    """3-D distance from points P (F,3) [or (F,N,3)] to ag's body box at the same frames (idx = frame indices)."""
    cx, cy, fx, fy, rx, ry = _rect(ag)
    if idx is not None:
        cx, cy, fx, fy, rx, ry = cx[idx], cy[idx], fx[idx], fy[idx], rx[idx], ry[idx]
    zc = ag.z + ag.top / 2
    if P.ndim == 3:
        cx, cy, fx, fy, rx, ry = [a[:, None] for a in (cx, cy, fx, fy, rx, ry)]
    dx, dy, dz = P[..., 0] - cx, P[..., 1] - cy, P[..., 2] - zc
    a = np.maximum(np.abs(dx * fx + dy * fy) - ag.hd, 0)
    b = np.maximum(np.abs(dx * rx + dy * ry) - ag.hw, 0)
    c = np.maximum(np.abs(dz) - ag.top / 2, 0)
    return np.sqrt(a * a + b * b + c * c)


def _keepout_dist(ag, x, y):
    cx, cy, fx, fy, rx, ry = _rect(ag)
    dx, dy = x - cx, y - cy
    a = np.maximum(np.abs(dx * fx + dy * fy) - ag.hd, 0)
    b = np.maximum(np.abs(dx * rx + dy * ry) - ag.hw, 0)
    return np.hypot(a, b)


class _Ctx:
    """everything a candidate is checked against."""
    def __init__(self, FR, cam, keep_clear, keepout, margin):
        self.FR, self.margin = FR, margin
        self.cam = cam
        self.lines = []          # (frame idx array, segment points (Fk,N,3))
        self.keepout = keepout   # [(x,y,r)]
        self.CP = self.CR = self.CT = None
        if cam is not None:
            self.CP, self.CR, self.CT = _cam_track(cam, FR)
            for k in keep_clear:
                if len(k) < 5:
                    continue
                x, y, z, fa, fb = k[:5]
                idx = np.where((FR >= fa) & (FR <= fb))[0]
                if len(idx) == 0:
                    continue
                T = np.array([x, y, z], float)
                C = self.CP[idx]
                L = np.linalg.norm(T - C, axis=1).max()
                N = max(8, int(L / 0.12) + 2)
                u = np.linspace(0.0, 1.0, N)
                seg = C[:, None, :] + (T - C)[:, None, :] * u[None, :, None]
                self.lines.append((idx, seg, (x, y, z, fa, fb)))

    def cam_min(self, ag):
        if self.CP is None:
            return 99.0, None
        d = _box_dist(ag, self.CP)
        return float(d.min()), d

    def valid(self, ag, others, cam_lo=1.3, cam_hi=None, margin=None):
        """(ok, reason, cam_min)"""
        m = self.margin if margin is None else margin
        for (x, y, r) in self.keepout:
            if (_keepout_dist(ag, x, y) < r + 0.05).any():
                return False, "keepout", None
        cm, _ = self.cam_min(ag)
        if cm < cam_lo or (cam_hi is not None and cm > cam_hi):
            return False, "cam", cm
        for idx, seg, _k in self.lines:
            if (_box_dist(ag, seg, idx) < 0.5 + 0.12).any():
                return False, "line", cm
        if _overlap(ag, others, m):
            return False, "overlap", cm
        return True, "", cm

    def vis_score(self, ag):
        if self.CP is None:
            return 1.0
        P = np.stack([ag.px, ag.py, np.full_like(ag.px, ag.z + 0.62 * ag.h)], 1)
        return float(_visible(P, self.CP, self.CR, self.CT).sum())


# =====================================================================================  locomotion speeds
_STRIDE = {}


def _gait(mm, clip, fstep, h):
    """(speed m/s, playback speed option or None) for a gait at fstep frames/step on a character of height h."""
    if mm is not None:
        key = (clip, fstep)
        if key not in _STRIDE:
            spec = _spec(mm, clip)
            s0 = spec.get("speed", 1.0) or 1.0
            st, v, cyc = mm.stride(clip, 1.0)                  # at the clip's own playback speed, h = 1 m
            cyc_t = 2.0 * fstep / FPS
            sp = s0 * cyc / cyc_t
            _STRIDE[key] = (st / cyc_t, sp)
        vh, sp = _STRIDE[key]
        return vh * h, sp
    leg = 48.0 if clip in ("run", "jog") else 28.0
    return _proc_step(leg) * (h / 5.2) * FPS / fstep, None


def _proc_step(leg_deg):
    """foot-locked distance per step (studs) of the straight R6 leg rocking heel->sole->toe over +-leg."""
    a = math.radians(leg_deg)
    return 2 * 1.99 * math.sin(a) + 1.0 - math.cos(a) * 1.0


# =====================================================================================  building people
def _party_hat(arm, name, c, col, col2):
    s0 = tuple(arm.scale)
    arm.scale = (1, 1, 1)
    bpy.context.view_layer.update()
    head = bpy.data.objects.get(name + "_Head")
    acc = bd.party_hat(name, c, col, col2, h=0.72, r=0.4)
    bpy.context.view_layer.update()
    if head:
        for o in acc:
            o.parent = head; o.matrix_parent_inverse = head.matrix_world.inverted()
    arm.scale = s0
    return acc


def _bone_parent(obj, arm, bone, world):
    obj.parent = arm
    obj.parent_type = 'BONE'
    obj.parent_bone = bone
    obj.matrix_parent_inverse = Matrix.Identity(4)
    bpy.context.view_layer.update()
    obj.matrix_world = world


def _hold_pose(arm, bones):
    for b, r in bones.items():
        arm.pose.bones[b].rotation_euler = tuple(math.radians(v) for v in r)
    bpy.context.view_layer.update()


def _clear_pose(arm, bones):
    for b in bones:
        arm.pose.bones[b].rotation_euler = (0, 0, 0)
    bpy.context.view_layer.update()


def _arm_end(arm, side):
    """world position of the arm's end (fist) and the character axes at the current pose."""
    pb = arm.pose.bones["Upperarm." + side]
    M = arm.matrix_world @ pb.matrix @ pb.bone.matrix_local.inverted()
    x = 1.5 if side == "R" else -1.5
    return M @ Vector((x, 0, 2.0)), M


def _make_balloon(arm, name, c, side, col, string_len):
    """balloon on a string held up from the fist; built in the hold pose so the string is vertical there."""
    hold = {"Upperarm." + side: (30, 0, 0)}
    _hold_pose(arm, hold)
    end, M = _arm_end(arm, side)
    s = arm.scale[0]
    knot = end + Vector((0, 0, 0.02 + string_len))
    r = 0.15 + 0.02 * (hash(name) % 3) / 2
    mb = _mat("balloon_" + col, col, rough=0.18)
    ms = _mat("string", "#EDEDED", rough=0.8)
    ball = bd.sphere(name + "_balloon", c, (knot.x, knot.y, knot.z + r * 1.12), r, mb, scale=(1, 1, 1.16), segs=20)
    tie = bd.cyl(name + "_balloonTie", c, (knot.x, knot.y, knot.z - 0.012), 0.018, 0.03, mb, verts=8, r2=0.006)
    st = bd.cyl(name + "_balloonStr", c, (end.x, end.y, end.z - 0.03 * s), 0.004, string_len + 0.05, ms, verts=6)
    for o in (ball, tie, st):
        _bone_parent(o, arm, "Upperarm." + side, o.matrix_world.copy())
    _clear_pose(arm, hold)
    return [ball, tie, st]


def _make_present(arm, name, c, col, rib):
    """present box carried in front with both arms forward (parented to the chest, between the fists)."""
    hold = {"Upperarm.L": (74, 0, 0), "Upperarm.R": (74, 0, 0)}
    _hold_pose(arm, hold)
    eL, _ = _arm_end(arm, "L"); eR, _ = _arm_end(arm, "R")
    s = arm.scale[0]
    W = arm.matrix_world.to_3x3().normalized()
    fwd, right, up = W @ Vector((0, 1, 0)), W @ Vector((1, 0, 0)), Vector((0, 0, 1))
    cen = (eL + eR) / 2 - fwd * (0.55 * s) + up * (0.35 * s)
    sx, sy, sz = 1.92 * s, 1.35 * s, 1.25 * s
    mb = _mat("gift_" + col, col, rough=0.45); mr = _mat("rib_" + rib, rib, rough=0.3)
    parts = [bd.box(name + "_gift", c, -sx / 2, sx / 2, -sy / 2, sy / 2, -sz / 2, sz / 2, mb, bevel=0.006),
             bd.box(name + "_giftR1", c, -sx / 2 - 0.004, sx / 2 + 0.004, -0.022, 0.022, -sz / 2 - 0.004, sz / 2 + 0.005, mr),
             bd.box(name + "_giftR2", c, -0.022, 0.022, -sy / 2 - 0.004, sy / 2 + 0.004, -sz / 2 - 0.004, sz / 2 + 0.005, mr)]
    bow = bd.sphere(name + "_giftBow", c, (0, 0, sz / 2 + 0.02), 0.045, mr, scale=(1.6, 0.7, 0.6), segs=10)
    parts.append(bow)
    R = Matrix((right, fwd, up)).transposed().to_4x4()
    Mw = Matrix.Translation(cen) @ R
    pb = arm.pose.bones["Uppertorso"]
    for o in parts:
        w = Mw @ o.matrix_world
        o.matrix_world = Matrix.Identity(4)
        _bone_parent(o, arm, "Uppertorso", w)
    _clear_pose(arm, hold)
    return parts


def _make_candle(arm, name, c, side, light=True):
    """a lit candle standing on the fist, arm held forward at chest height; flame flickers (noise), warm point light."""
    hold = {"Upperarm." + side: (68, 0, 0)}
    _hold_pose(arm, hold)
    end, M = _arm_end(arm, side)
    s = arm.scale[0]
    W = arm.matrix_world.to_3x3().normalized()
    fwd = W @ Vector((0, 1, 0))
    base = end + fwd * (0.25 * s) + Vector((0, 0, 0.42 * s))
    mw = _mat("candleWax", "#F4EBDD", rough=0.45)
    mf = _mat("candleFlame", "#FFB347", rough=0.4, emit=40.0, emit_col="#FFB347")
    cup = bd.cyl(name + "_cup", c, (base.x, base.y, base.z - 0.03), 0.05, 0.03, _mat("candleCup", "#C9A15A", rough=0.3), verts=14, r2=0.04)
    wax = bd.cyl(name + "_candle", c, (base.x, base.y, base.z), 0.022, 0.15, mw, verts=12)
    fl = bd.sphere(name + "_flame", c, (base.x, base.y, base.z + 0.175), 0.014, mf, scale=(1, 1, 2.0), segs=10)
    objs = [cup, wax, fl]
    if light:
        L = bpy.data.lights.new(name + "_glow", 'POINT'); L.energy = 1.2; L.color = (1.0, 0.68, 0.36); L.shadow_soft_size = 0.02
        lo = bd.link(bpy.data.objects.new(name + "_glow", L), c); lo.location = base + Vector((0, 0, 0.2))
        objs.append(lo)
    for o in objs:
        _bone_parent(o, arm, "Upperarm." + side, o.matrix_world.copy())
    # flicker: noise on the flame scale (8-12 Hz)
    fl.keyframe_insert("scale", frame=1)
    for fc in bd.FC(fl):
        md = fc.modifiers.new('NOISE'); md.scale = 5.0; md.strength = 0.35 if fc.array_index == 2 else 0.15
        md.phase = (hash(name) % 97) + fc.array_index * 13
    _clear_pose(arm, hold)
    return objs


def _remove_char(arm):
    cc = arm.users_collection[0] if arm.users_collection else None
    objs = set(arm.children_recursive) | {arm}
    if cc is not None and cc.name.startswith(arm.name[:-4]):
        objs |= set(cc.objects)
    for o in objs:
        try:
            bpy.data.objects.remove(o, do_unlink=True)
        except Exception:
            pass
    if cc is not None and cc.name in bpy.data.collections and not cc.objects:
        bpy.data.collections.remove(cc)


# ------------------------------------------------------------------ procedural fallback motion (foot-locked)
def _proc_walk(arm, ag, fs, fe, leg, amp, lean, path_xy):
    """straight-leg R6 walk/run; root advances by the stance foot's contact roll (zero slide), root z keeps the
    lowest sole corner on the ground at every frame. path_xy(s) -> ((x,y),(fx,fy)) along the planned path."""
    s = arm.scale[0]
    period = 2 * ag.fstep
    k = 0.96
    norm = math.asin(k)

    def th(f):
        p = 2 * math.pi * (f - fs + ag.phase_f) / period
        return math.radians(leg) * math.asin(k * math.sin(p)) / norm, p

    def corner_x(t, sg):   # x along forward of the back (sg=+1) or front (sg=-1) sole corner, studs
        return 1.99 * math.sin(t) - sg * 0.5 * math.cos(t)

    def depth(t):          # depth below the hip of the lowest sole corner, studs
        a = abs(t)
        return 1.99 * math.cos(a) + 0.5 * math.sin(a)
    dist = 0.0
    prev = None
    for f in range(fs, fe + 1):
        tL, p = th(f)
        tR = -tL
        dL, dR = depth(tL), depth(tR)
        if prev is not None:
            # stance = the leg whose contact corner moves backwards relative to the hip. Follow the SAME corner
            # as last frame, so the heel -> toe switch when a leg passes vertical does not make the root jump.
            (pL, sL), (pR, sR) = prev
            dxL = corner_x(tL, sL) - corner_x(pL, sL)
            dxR = corner_x(tR, sR) - corner_x(pR, sR)
            dist += -min(dxL, dxR) * s
        prev = ((tL, math.copysign(1.0, tL)), (tR, math.copysign(1.0, tR)))
        (x, y), (fx, fy) = path_xy(dist)
        z = ag.z + (max(dL, dR) - 1.99) * s
        arm.location = (x, y, z)
        arm.rotation_euler = (0, 0, _rz(fx, fy))
        arm.keyframe_insert("location", frame=f); arm.keyframe_insert("rotation_euler", frame=f)
        if (f - fs) % 2 == 0 or f == fe:
            sw = math.sin(p)
            bd.pose(arm, f, {"Upperleg.L": (math.degrees(tL), 0, 0), "Upperleg.R": (math.degrees(tR), 0, 0),
                             "Upperarm.L": (-amp * sw, 0, -2), "Upperarm.R": (amp * sw, 0, 2),
                             "Uppertorso": (-lean, 3 * sw, 0), "Head": (-1.5 + 1.5 * abs(sw), -2 * sw, 0)})
    for fc in bd.FC(arm):
        if fc.data_path in ("location", "rotation_euler"):
            for kp in fc.keyframe_points:
                kp.interpolation = 'LINEAR'
    return dist


def _proc_idle(arm, f0, f1, rnd, base=None):
    base = base or {}
    ph = rnd.uniform(0, 150)
    for f in range(f0, f1 + 1, 10):
        b = math.sin(2 * math.pi * (f + ph) / 150); w = math.sin(2 * math.pi * (f + ph) / 290)
        bl = math.sin(2 * math.pi * (f + ph - 15) / 150)
        P = {}
        for bn in ("Upperarm.L", "Upperarm.R", "Uppertorso", "Head", "Lowertorso", "Upperleg.L", "Upperleg.R"):
            P[bn] = list(base.get(bn, (0, 0, 0)))
        P["Uppertorso"][0] += 1.5 * b
        P["Head"][0] += 1.5 * bl
        P["Upperarm.L"][0] += 2 * b; P["Upperarm.L"][2] -= 2.5 * b
        P["Upperarm.R"][0] += 2 * math.sin(2 * math.pi * (f + ph + 40) / 150); P["Upperarm.R"][2] += 2.5 * b
        P["Lowertorso"][2] += 1.5 * w
        bd.pose(arm, f, {k: tuple(v) for k, v in P.items()})


def _proc_layer(arm, f0, f1, bones, ease=8, osc=None, step=2):
    """add an eased offset (and optional oscillation) on top of existing keys (procedural fallback for mm.layer)."""
    for b in set(bones) | set(osc or {}):
        pb = arm.pose.bones[b]
        for f in range(f0, f1 + 1, step):
            w = 1.0
            if ease > 0:
                w = max(0.0, min(1.0, (f - f0) / ease, (f1 - f) / ease)); w = w * w * (3 - 2 * w)
            bpy.context.scene.frame_set(f)
            cur = [math.degrees(v) for v in pb.rotation_euler]
            off = list(bones.get(b, (0, 0, 0)))
            if osc and b in osc:
                amp, per, phs = osc[b]
                sn = math.sin(2 * math.pi * (f - f0) / per + phs)
                off = [off[i] + amp[i] * sn for i in range(3)]
            bd.pose(arm, f, {b: tuple(cur[i] + w * off[i] for i in range(3))})


# =====================================================================================  part boxes (verification)
_LEG = {"L": (-1.0, 0.0), "R": (0.0, 1.0)}
_ARM = {"L": (-2.0, -1.0), "R": (1.0, 2.0)}
BONE_BOXES = [("TorsoBendy", (-1.0, -0.5, 2.0), (1.0, 0.5, 4.0)),
              ("Upperarm.L", (-2.0, -0.5, 3.0), (-1.0, 0.5, 4.0)), ("Lowerarm.L", (-2.0, -0.5, 2.0), (-1.0, 0.5, 3.0)),
              ("Upperarm.R", (1.0, -0.5, 3.0), (2.0, 0.5, 4.0)), ("Lowerarm.R", (1.0, -0.5, 2.0), (2.0, 0.5, 3.0)),
              ("Upperleg.L", (-1.0, -0.5, 1.0), (0.0, 0.5, 2.0)), ("Lowerleg.L", (-1.0, -0.5, 0.0), (0.0, 0.5, 1.0)),
              ("Upperleg.R", (0.0, -0.5, 1.0), (1.0, 0.5, 2.0)), ("Lowerleg.R", (0.0, -0.5, 0.0), (1.0, 0.5, 1.0))]


def _rigid_parts(arm):
    """visible meshes that move rigidly (bone- or object-parented: head, hair, hats, props) + lights excluded."""
    out = []
    for o in arm.children_recursive:
        if o.type != 'MESH' or o.hide_render:
            continue
        if any(m.type == 'ARMATURE' for m in o.modifiers):
            continue
        out.append(o)
    return out


def _obb(M, mn, mx):
    """matrix + local box -> (centre(3,), half-axes(3,3) rows)"""
    c = M @ Vector(((mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, (mn[2] + mx[2]) / 2))
    m3 = M.to_3x3()
    ax = [m3.col[i] * ((mx[i] - mn[i]) / 2) for i in range(3)]
    return np.array(c), np.array([list(a) for a in ax])


def _sat(c1, a1, c2, a2, eps=0.0):
    """True if two OBBs (centre, half-axes rows) intersect."""
    axes = []
    for a in (a1, a2):
        for v in a:
            n = np.linalg.norm(v)
            if n > 1e-9:
                axes.append(v / n)
    for u in a1:
        for v in a2:
            cr = np.cross(u, v); n = np.linalg.norm(cr)
            if n > 1e-6:
                axes.append(cr / n)
    d = c2 - c1
    for n in axes:
        r1 = np.abs(a1 @ n).sum(); r2 = np.abs(a2 @ n).sum()
        if abs(d @ n) > r1 + r2 + eps:
            return False
    return True


def _pt_obb_dist(P, c, a):
    """distance from points P (N,3) to an OBB."""
    lens = np.linalg.norm(a, axis=1)
    U = a / np.maximum(lens, 1e-9)[:, None]
    loc = (P - c) @ U.T
    e = np.maximum(np.abs(loc) - lens, 0)
    return np.sqrt((e * e).sum(1))


def check_crowd(arms, f0, f1, cam=None, keep_clear=(), keepout=(), ground=None, step=1, quiet=False):
    """Measure the BUILT crowd every `step` frames from bone OBBs (+ rigid parts and props):
    body-body intersections, centre spacing, camera distance, keep_clear line of sight, keep-out cylinders,
    sole height vs ground and stance-foot sliding.  Mesh modifiers are switched off while sampling (fast) and restored.
    ground: {arm.name: z} (default: each rig's location z at f0)."""
    sc = bpy.context.scene
    keep_f = sc.frame_current
    arms = [a for a in arms if a and a.name in bpy.data.objects]
    if not arms:
        return {}
    mods = []
    for a in arms:
        for o in a.children_recursive:
            if o.type == 'MESH':
                for md in o.modifiers:
                    if md.show_viewport:
                        mods.append(md); md.show_viewport = False
    gz = dict(ground or {})
    rigid = {a.name: _rigid_parts(a) for a in arms}
    binv = {a.name: {b: a.data.bones[b].matrix_local.inverted() for b, _, _ in BONE_BOXES} for a in arms}
    lines = []
    if cam is not None:
        for k in keep_clear:
            if len(k) >= 5:
                lines.append((np.array(k[:3], float), k[3], k[4]))
    ko = [k for k in keepout]
    R = {a.name: dict(cam_min=99.0, cam_f=None, line_min=99.0, line_f=None, keepout_min=99.0, sole_hi=-9.0, sole_lo=9.0,
                      slide_max=0.0, slide_sum=0.0, slide_n=0, stance_n=0, frames=0, hits=0, hit_with=set(), c2c_min=99.0)
         for a in arms}
    prev_contact = {}
    t0 = time.time()
    frames = list(range(f0, f1 + 1, step))
    if frames[-1] != f1:
        frames.append(f1)
    for f in frames:
        sc.frame_set(f)
        CP = np.array(cam.matrix_world.translation) if cam is not None else None
        boxes = {}
        roots = {}
        for a in arms:
            nm = a.name
            if nm not in gz:
                sc.frame_set(f0) if False else None
            mw = a.matrix_world
            bl = []
            soles = []
            for bn, mn, mx in BONE_BOXES:
                pb = a.pose.bones[bn]
                M = mw @ pb.matrix @ binv[nm][bn]
                bl.append(_obb(M, mn, mx))
                if bn.startswith("Lowerleg"):
                    soles.append([tuple(M @ Vector((x, y, 0.0))) for x in (mn[0], mx[0]) for y in (mn[1], mx[1])])
            for o in rigid[nm]:
                bb = o.bound_box
                mn = [min(v[i] for v in bb) for i in range(3)]; mx = [max(v[i] for v in bb) for i in range(3)]
                bl.append(_obb(o.matrix_world, mn, mx))
            C = np.array([b[0] for b in bl]); A = np.array([b[1] for b in bl])
            ext = np.abs(A).sum(1)
            boxes[nm] = (C, A, C - ext, C + ext)
            roots[nm] = np.array(mw.translation)
            r = R[nm]; r["frames"] += 1
            g = gz.setdefault(nm, float(mw.translation.z))
            S = np.array(soles)                               # (2 legs, 4, 3)
            low = S[:, :, 2].min()
            r["sole_hi"] = max(r["sole_hi"], low - g); r["sole_lo"] = min(r["sole_lo"], low - g)
            # stance-foot slide: lowest corner of the lower leg, kept between consecutive frames
            li = int(np.argmin(S[:, :, 2].min(1))); ci = int(np.argmin(S[li, :, 2]))
            cpt = S[li, ci]
            on = cpt[2] - g < 0.012
            pc = prev_contact.get(nm)
            if on:
                r["stance_n"] += 1
                if pc is not None and pc[0] == li and pc[1] == ci and pc[3]:
                    sl = float(np.hypot(*(cpt[:2] - pc[2][:2])))
                    r["slide_max"] = max(r["slide_max"], sl); r["slide_sum"] += sl; r["slide_n"] += 1
            prev_contact[nm] = (li, ci, cpt, on)
            if CP is not None:
                d = min(float(_pt_obb_dist(CP[None, :], C[i], A[i])[0]) for i in range(len(C)))
                if d < r["cam_min"]:
                    r["cam_min"], r["cam_f"] = d, f
                for T, fa, fb in lines:
                    if fa <= f <= fb:
                        L = np.linalg.norm(T - CP); N = max(8, int(L / 0.1) + 2)
                        P = CP[None, :] + (T - CP)[None, :] * np.linspace(0, 1, N)[:, None]
                        lo_, hi_ = P.min(0), P.max(0)
                        if (boxes[nm][3] < lo_ - 0.6).any(1).all() or (boxes[nm][2] > hi_ + 0.6).any(1).all():
                            continue
                        d = min(float(_pt_obb_dist(P, C[i], A[i]).min()) for i in range(len(C)))
                        if d < r["line_min"]:
                            r["line_min"], r["line_f"] = d, f
            for kk in ko:
                x, y, rr = kk
                for i in range(len(C)):
                    loc = np.array([x, y, C[i][2]])
                    d = float(_pt_obb_dist(loc[None, :], C[i], A[i])[0])
                    r["keepout_min"] = min(r["keepout_min"], d)
        names = list(boxes)
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                ni, nj = names[i], names[j]
                c2c = float(np.hypot(*(roots[ni][:2] - roots[nj][:2])))
                R[ni]["c2c_min"] = min(R[ni]["c2c_min"], c2c); R[nj]["c2c_min"] = min(R[nj]["c2c_min"], c2c)
                Ci, Ai, lo_i, hi_i = boxes[ni]; Cj, Aj, lo_j, hi_j = boxes[nj]
                if (lo_i.min(0) > hi_j.max(0)).any() or (lo_j.min(0) > hi_i.max(0)).any():
                    continue
                hit = False
                for p in range(len(Ci)):
                    for q in range(len(Cj)):
                        if (lo_i[p] > hi_j[q]).any() or (lo_j[q] > hi_i[p]).any():
                            continue
                        if _sat(Ci[p], Ai[p], Cj[q], Aj[q]):
                            hit = True; break
                    if hit:
                        break
                if hit:
                    R[ni]["hits"] += 1; R[nj]["hits"] += 1
                    R[ni]["hit_with"].add(nj); R[nj]["hit_with"].add(ni)
    for md in mods:
        md.show_viewport = True
    sc.frame_set(keep_f)
    for nm, r in R.items():
        r["slide_mean"] = r["slide_sum"] / max(1, r["slide_n"])
        r["hit_with"] = sorted(r["hit_with"])
    tot = dict(
        n=len(arms), seconds=round(time.time() - t0, 1), frames=len(frames),
        intersect_frames=sum(r["hits"] for r in R.values()) // 2,
        c2c_min=round(min(r["c2c_min"] for r in R.values()), 3),
        cam_min=round(min(r["cam_min"] for r in R.values()), 3),
        lens_passers=sorted(nm for nm, r in R.items() if 0.8 <= r["cam_min"] <= 1.2),
        too_close=sorted(nm for nm, r in R.items() if r["cam_min"] < 0.7),
        line_min=round(min(r["line_min"] for r in R.values()), 3),
        line_block=sorted(nm for nm, r in R.items() if r["line_min"] < 0.5),
        keepout_min=round(min(r["keepout_min"] for r in R.values()), 3),
        sole_above_max_cm=round(100 * max(r["sole_hi"] for r in R.values()), 2),
        sole_below_max_cm=round(-100 * min(r["sole_lo"] for r in R.values()), 2),
        slide_max_mm=round(1000 * max(r["slide_max"] for r in R.values()), 1),
        slide_mean_mm=round(1000 * sum(r["slide_sum"] for r in R.values()) / max(1, sum(r["slide_n"] for r in R.values())), 2),
    )
    if not quiet:
        print("[crowd] check:", tot)
    return dict(total=tot, per=R)


# =====================================================================================  main entry
def make_crowd(coll, n, lanes, f0, f1, seed=0, cam=None, keep_clear=(), theme="birthday", hero_clearance=None,
               verify=True, use_mocap=True, prefix="Crowd", kid_frac=0.55, prop_frac=0.4, n_pass=None, margin=0.10,
               keepout_r=1.2, verbose=True, anim_f1=None):
    """Plan + build a living crowd.  Returns the list of armatures.
    lanes: [{"x0","x1","y","z","dir"(+1/-1)[, "w" half-width 0.6]}]  (z = ground height of that lane: 0 road, 0.15 sidewalk)
    keep_clear: (x,y,z,f_from,f_to) -> nobody within 0.5 m of the camera->target line in that frame range (needs cam)
                (x,y,z) or (x,y,z,r) -> keep-out cylinder (nobody's body within r, default keepout_r, of (x,y))
    hero_clearance: same as keep_clear (old scene_hook keyword).
    cam: camera object (its animation is sampled every frame): no one within 0.7 m of the lens, 2-3 deliberate
         passers at 0.8-1.2 m, everyone else >= 1.2 m."""
    t_start = time.time()
    rnd = random.Random(seed)
    np_rnd = np.random.default_rng(seed)
    FR = np.arange(f0, f1 + 1)
    kc = list(keep_clear) + list(hero_clearance or [])
    keepout = []
    for k in kc:
        if len(k) == 3:
            keepout.append((k[0], k[1], keepout_r))
        elif len(k) == 4:
            keepout.append((k[0], k[1], k[3]))
    ctx = _Ctx(FR, cam, kc, keepout, margin)
    mm = _mm() if use_mocap else None
    if mm is not None:
        try:                                   # measure one gait now: if mocap cannot run, use the procedural crowd
            _gait(mm, "walk", 25, 1.0)
        except Exception as e:
            print("[crowd] mocap gait failed -> procedural:", repr(e)[:160])
            mm = None
    LN = []
    for i, L in enumerate(lanes):
        d = dict(L); d.setdefault("w", 0.6); d["i"] = i
        if d["x1"] < d["x0"]:
            d["x0"], d["x1"] = d["x1"], d["x0"]
        LN.append(d)
    # ---- roles
    n = int(n)
    n_stand = int(round(0.20 * n))
    n_counter = int(round(0.15 * n))
    if n_pass is None:
        n_pass = (2 if n < 20 else 3) if cam is not None else 0
    n_with = max(0, n - n_stand - n_counter)
    sizes = []
    left = n_stand
    while left > 0:
        k = 3 if left >= 5 or left == 3 else 2 if left >= 2 else 1
        if left == 4:
            k = 2
        sizes.append(k); left -= k
    birthday = theme == "birthday"

    def new_person(role):
        kid = rnd.random() < kid_frac
        h = rnd.uniform(1.15, 1.35) if kid else rnd.uniform(1.65, 1.85)
        r = rnd.random()
        if birthday:
            hat = "party" if r < 0.25 else "beanie" if r < 0.62 else "hair"
        else:
            hat = "beanie" if r < 0.5 else "hair"
        prop = None
        if rnd.random() < prop_frac:
            opts = ["balloon", "balloon", "present", "candle"] if birthday else ["balloon"]
            if role == "stand":
                opts = ["balloon", "candle", "balloon"] if birthday else ["balloon"]
            prop = rnd.choice(opts)
        gait = "walk"
        if role in ("walk", "counter") and kid and prop not in ("present", "candle") and rnd.random() < 0.05:
            gait = "run"
        ag = _Ag(role=role, kid=kid, h=h, hat=hat, prop=prop, gait=gait, side=rnd.choice("LR"),
                 string=rnd.uniform(0.62, 0.85), seed=rnd.randrange(1 << 30))
        return ag

    def gait_params(ag):
        if ag.gait == "run":
            clip, fstep = "jog", rnd.choice([17, 18, 19])
        else:
            clip = rnd.choice(["walk", "walk", "walk2"]) if ag.kid else rnd.choice(["walk", "walk_formal", "walk2"])
            fstep = rnd.choice([21, 22, 23, 24, 25]) if ag.kid else rnd.choice([25, 26, 27, 28, 29])   # natural pace (faster looked rushed)
        if mm is None:
            clip = "run" if ag.gait == "run" else "walk"
        v, sp = _gait(mm, clip, fstep, ag.h)
        return clip, fstep, v, sp

    accepted = []
    stats = dict(tries=0, fail={})

    def note(reason):
        stats["fail"][reason] = stats["fail"].get(reason, 0) + 1

    # ---- 1) talking groups (static, planned first)
    for gi, k in enumerate(sizes):
        best = None
        cands = []
        for attempt in range(140):
            L = rnd.choice([l for l in LN if l["z"] > 0.05] or LN) if rnd.random() < 0.6 else rnd.choice(LN)
            sw = L.get("stand_w", L["w"])
            cx = rnd.uniform(L["x0"] + 1.5, L["x1"] - 1.5)
            mem = [new_person("stand") for _ in range(k)]
            rad = rnd.uniform(0.66, 0.95) * (1.0 if k == 2 else 1.12)
            if any(not m.kid for m in mem):
                rad *= 1.12
            th0 = rnd.uniform(0, 2 * math.pi)
            cy = L["y"] + rnd.uniform(-0.25, 0.25) * sw
            ok = True
            for i, m in enumerate(mem):
                a = th0 + 2 * math.pi * i / k + rnd.uniform(-0.2, 0.2)
                m.x, m.y = cx + rad * math.cos(a), cy + rad * math.sin(a)
                if abs(m.y - L["y"]) > sw:
                    ok = False; break
                m.z = L["z"]; m.lane = L["i"]
                m.rz = _rz(cx - m.x, cy - m.y) + math.radians(rnd.uniform(-12, 12))
                m.ext(); _stand_arrays(m, FR)
            if not ok:
                note("group_lane"); continue
            good = True
            for i, m in enumerate(mem):
                v, why, cm = ctx.valid(m, accepted + mem[:i], cam_lo=1.3)
                if not v:
                    note("group_" + why); good = False; break
            if not good:
                continue
            sc_ = sum(ctx.vis_score(m) for m in mem)
            cands.append((sc_, mem))
            if len(cands) >= 10:
                break
        if cands:
            mx = max(c[0] for c in cands)
            pool = [c for c in cands if c[0] >= 0.5 * mx] or cands
            mem = rnd.choice(pool)[1]
            talker = rnd.randrange(len(mem))
            for i, m in enumerate(mem):
                m.group = gi; m.talker = (i == talker); m.gcenter = (sum(q.x for q in mem) / len(mem), sum(q.y for q in mem) / len(mem))
                m.mates = mem
                accepted.append(m)
        else:
            n_with += k        # could not place this group: give the people to the walkers

    # ---- 2) walkers (lens passers first, then counter-flow, then with-flow)
    def plan_walker(role, cam_lo, cam_hi=None, tries=260, keep=10, near_vis=False):
        ag0 = new_person(role if role != "pass" else rnd.choice(["walk", "walk", "counter"]))
        ag0.role = role
        cands = []
        for attempt in range(tries):
            stats["tries"] += 1
            if role == "pass" and ctx.CP is not None:
                # aim the person at ~1 m from the lens at a random frame
                fi = rnd.randrange(12, len(FR) - 12)
                C = ctx.CP[fi]
                Ls = [l for l in LN if abs(l["y"] - C[1]) < 2.6 and l["x0"] - 1 < C[0] < l["x1"] + 1]
                if not Ls:
                    note("pass_nolane"); continue
                L = rnd.choice(Ls)
            else:
                wts = [max(1.0, l["x1"] - l["x0"]) for l in LN]
                L = rnd.choices(LN, weights=wts)[0]
                fi = None
            ag = _Ag(**{k_: v_ for k_, v_ in ag0.__dict__.items()})
            d = L["dir"] if ag.role != "counter" else -L["dir"]
            if ag.role == "pass":
                d = rnd.choice([L["dir"], L["dir"], -L["dir"]])
            ag.clip, ag.fstep, ag.v, ag.speed_opt = gait_params(ag)
            ag.d = d; ag.lane = L["i"]; ag.z = L["z"]
            w = L["w"]
            if ag.role == "counter":
                ag.yt = L["y"] + rnd.choice([-1, 1]) * rnd.uniform(0.45, 0.85) * w
            else:
                ag.yt = L["y"] + rnd.uniform(-0.55, 0.55) * w
            ag.A = rnd.uniform(0.05, 0.13) if ag.gait == "walk" else 0.04
            ag.A = min(ag.A, max(0.0, w - abs(ag.yt - L["y"])))
            ag.lam = ag.v * rnd.uniform(3.0, 5.0)
            ag.ph = rnd.uniform(0, 2 * math.pi)
            ag.fs = f0 - PRE
            span = ag.v * (f1 - ag.fs) / FPS
            if fi is not None:
                C = ctx.CP[fi]
                x_at = C[0] + rnd.uniform(-1.2, 1.2)
                ag.xs = x_at - d * ag.v * (FR[fi] - ag.fs) / FPS
                ag.yt = min(max(C[1] + rnd.choice([-1, 1]) * rnd.uniform(0.75, 1.35), L["y"] - w), L["y"] + w)
                ag.A = min(ag.A, max(0.0, w - abs(ag.yt - L["y"])))
            else:
                lo, hi = (L["x0"], L["x1"] - span) if d > 0 else (L["x0"] + span, L["x1"])
                if hi <= lo:
                    note("lane_short"); continue
                ag.xs = rnd.uniform(lo, hi)
            ag.ext(); _walk_arrays(ag, FR)
            if (ag.px.min() < L["x0"] - 0.01 or ag.px.max() > L["x1"] + 0.01) and role != "pass":
                note("lane_end"); continue
            v, why, cm = ctx.valid(ag, accepted, cam_lo=cam_lo, cam_hi=cam_hi)
            if not v:
                note(role + "_" + why); continue
            if near_vis and ctx.CP is not None:
                dcam = _box_dist(ag, ctx.CP)
                near = dcam < 2.2
                hd = np.stack([ag.px, ag.py, np.full_like(ag.px, ag.z + 0.9 * ag.h)], 1)
                ch = np.stack([ag.px, ag.py, np.full_like(ag.px, ag.z + 0.55 * ag.h)], 1)
                vis = (_visible(hd, ctx.CP, ctx.CR, ctx.CT) | _visible(ch, ctx.CP, ctx.CR, ctx.CT)) & near
                if vis.sum() < 5:
                    note("pass_unseen"); continue
            cands.append((ctx.vis_score(ag), ag))
            if len(cands) >= keep:
                break
        if not cands:
            return None
        mx = max(c[0] for c in cands)
        pool = [c for c in cands if c[0] >= 0.5 * mx] or cands
        return rnd.choice(pool)[1]

    n_passers = 0
    for i in range(n_pass):
        ag = plan_walker("pass", 0.93, 1.07, tries=2500, keep=4, near_vis=True)
        if ag is not None:
            accepted.append(ag); n_passers += 1
    roles = ["counter"] * n_counter + ["walk"] * max(0, n_with - n_passers)
    for role in roles:
        ag = plan_walker(role, 1.32)
        if ag is None and role == "counter":
            ag = plan_walker("walk", 1.32)
        if ag is None:
            ag = plan_walker("walk", 1.32, tries=500)
        if ag is not None:
            accepted.append(ag)
        else:
            note("dropped")
    t_plan = time.time() - t_start
    if verbose:
        print("[crowd] planned %d/%d (stand %d, pass %d) in %.1fs  fails=%s" % (
            len(accepted), n, sum(a.role == "stand" for a in accepted), n_passers, t_plan,
            dict(sorted(stats["fail"].items(), key=lambda kv: -kv[1])[:8])))

    # ---- 3) build
    arms = []
    built = []
    for i, ag in enumerate(accepted):
        ag.name = "%s%02d" % (prefix, i)
        a = _build(ag, coll, f0, anim_f1 or f1, mm, rnd, theme)
        arms.append(a); built.append(ag)
    if verbose:
        print("[crowd] built %d in %.1fs (mocap=%s)" % (len(arms), time.time() - t_start - t_plan, bool(mm)))

    # ---- 4) verify the real rigs; rebuild violators elsewhere once, then drop what still fails
    rep = None
    if verify and arms:
        rounds = 0
        while True:
            ground = {a.name: ag.z for a, ag in zip(arms, built)}
            rep = check_crowd(arms, f0, f1, cam=cam, keep_clear=kc, keepout=keepout, ground=ground, quiet=not verbose)
            per = rep["per"]
            bad = []
            for a, ag in zip(arms, built):
                r = per[a.name]
                cam_bad = (r["cam_min"] < 0.8) or (ag.role != "pass" and r["cam_min"] < 1.2) or (ag.role == "pass" and r["cam_min"] > 1.2)
                if r["hits"] or r["c2c_min"] < 1.2 or r["line_min"] < 0.5 or r["keepout_min"] < 0.02 + 0.0 and keepout or cam_bad:
                    bad.append((a, ag, r))
            if not bad or rounds >= 1:
                for a, ag, r in bad:
                    if r["hits"] or r["c2c_min"] < 1.2 or r["cam_min"] < 0.7 or r["line_min"] < 0.5:
                        if verbose:
                            print("[crowd] drop", a.name, ag.role, "hits", r["hits"], "c2c %.2f cam %.2f line %.2f" % (r["c2c_min"], r["cam_min"], r["line_min"]))
                        i = arms.index(a); arms.pop(i); built.pop(i); _remove_char(a)
                if bad:
                    rep = check_crowd(arms, f0, f1, cam=cam, keep_clear=kc, keepout=keepout,
                                      ground={a.name: ag.z for a, ag in zip(arms, built)}, quiet=not verbose)
                break
            rounds += 1
            # remove the violators (one per hit pair is enough: keep the earlier one), re-plan them with bigger margins
            drop = []
            for a, ag, r in bad:
                if ag.role == "pass" and r["cam_min"] >= 0.7 and not r["hits"] and r["c2c_min"] >= 1.2 and r["line_min"] >= 0.5:
                    continue                                          # passer slightly outside 0.8-1.2: keep, reported
                drop.append((a, ag))
            if verbose:
                print("[crowd] re-planning", [(a.name, ag.role) for a, ag in drop])
            for a, ag in drop:
                i = arms.index(a); arms.pop(i); built.pop(i); accepted.remove(ag); _remove_char(a)
            for a, ag in drop:
                role = ag.role if ag.role != "pass" else "walk"
                if role == "stand":
                    role = "walk"
                ctx.margin = margin + 0.12
                nag = plan_walker(role, 1.45, tries=500)
                ctx.margin = margin
                if nag is None:
                    continue
                accepted.append(nag)
                nag.name = ag.name
                arms.append(_build(nag, coll, f0, anim_f1 or f1, mm, rnd, theme)); built.append(nag)
    LAST.clear()
    LAST.update(dict(report=rep, agents=[dict(name=a.name, role=ag.role, h=round(ag.h, 2), prop=ag.prop, hat=ag.hat,
                                              gait=getattr(ag, "gait", ""), clip=getattr(ag, "clip", ""),
                                              fstep=getattr(ag, "fstep", 0), v=round(getattr(ag, "v", 0.0), 2), z=ag.z)
                                         for a, ag in zip(arms, built)],
                     seconds=round(time.time() - t_start, 1), mocap=bool(mm)))
    for a, ag in zip(arms, built):
        a["crowd_role"] = ag.role
        a["crowd_h"] = ag.h
    if verbose:
        roles = {}
        for ag in built:
            roles[ag.role] = roles.get(ag.role, 0) + 1
        print("[crowd] done: %d people %s in %.1fs" % (len(arms), roles, time.time() - t_start))
    return arms


# =====================================================================================  build one person
def _build(ag, coll, f0, f1, mm, rnd_global, theme):
    r = random.Random(ag.seed)
    name = ag.name
    skin = r.choice(SKINS)
    if ag.role == "stand" and getattr(ag, "group", None) is not None:
        pass
    base_face = r.choice(HAPPY if ag.kid else ADULT_FACES)
    faces = [(base_face, 1)]
    events = []
    if ag.role == "stand":
        # one laugh or cheer beat for some group members (face swap + body)
        if r.random() < 0.55:
            kind = "cheer" if (ag.kid and r.random() < 0.4) else "laugh"
            t0 = r.randint(f0 + 10, max(f0 + 11, f1 - 70))
            dur = r.randint(42, 66)
            events.append((kind, t0, dur))
            faces = [(base_face, 1), ("Laughing Fun Face.png" if kind == "laugh" else "Xtreme Happy.png", t0 + 2), (base_face, t0 + dur)]
    hat = hair = None
    if ag.hat == "beanie":
        hat = r.choice(BEANIES)
    elif ag.hat in ("hair", "party"):
        hair = r.choice(HAIRS if (ag.kid or r.random() < 0.85) else GRAY_HAIR)
    a = bd.spawn_char(name, coll, ag.h, skin=skin, shirt="#2F6BD8", pants="#3A3A48", faces=tuple(faces), hat=hat, hair=hair)
    cc = a.users_collection[0]
    try:
        import mod_clothes
        mod_clothes.dress(a, seed=ag.seed % 100000)
    except Exception as e:
        print("[crowd] dress failed", name, repr(e)[:100])
    if ag.hat == "party":
        pc = r.choice(PARTY)
        _party_hat(a, name, cc, pc[0], pc[1])
    # props (built in their hold pose, before any animation)
    hold = {}
    if ag.prop == "balloon":
        _make_balloon(a, name, cc, ag.side, r.choice(BALLOONS), ag.string)
        hold = {"Upperarm." + ag.side: (30, 0, 0)}
    elif ag.prop == "present":
        g = r.choice(GIFTS)
        _make_present(a, name, cc, g[0], g[1])
        hold = {"Upperarm.L": (74, 0, 0), "Upperarm.R": (74, 0, 0)}
    elif ag.prop == "candle":
        _make_candle(a, name, cc, ag.side, light=True)
        hold = {"Upperarm." + ag.side: (68, 0, 0)}
    if ag.role == "stand":
        _animate_stander(a, ag, f0, f1, mm, r, hold, events)
    else:
        _animate_walker(a, ag, f0, f1, mm, r, hold)
    return a


def _layer(mm, a, f0, f1, bones, ease=8, mode="add", osc=None):
    if mm is not None:
        mm.layer(a, f0, f1, bones, ease=ease, mode=mode, osc=osc)
    else:
        _proc_layer(a, f0, f1, bones if mode == "add" else {}, ease=ease, osc=osc)


def _animate_walker(a, ag, f0, f1, mm, r, hold):
    fs = ag.fs
    T = (f1 + 12 - fs) / FPS
    Ltot = ag.v * T * 1.22 + 1.0

    def path_xy(s):
        ph = 2 * math.pi * s / ag.lam + ag.ph
        x = ag.xs + ag.d * s
        y = ag.yt + ag.A * math.sin(ph)
        dy = ag.A * 2 * math.pi / ag.lam * math.cos(ph)
        nn = math.sqrt(1 + dy * dy)
        return (x, y), (ag.d / nn, dy / nn)
    done = False
    if mm is not None:
        try:
            pts = []
            s = 0.0
            while s <= Ltot:
                (x, y), _ = path_xy(s); pts.append((x, y, ag.z)); s += 0.35
            off = r.uniform(0.0, 2.0)
            info = mm.locomote(a, pts, fs, None, clip=ag.clip, blend_in=0, speed=ag.speed_opt, offset=off)
            ag.info = info
            done = info.get("f_end", 0) >= f1
            if not done:
                print("[crowd] mocap walk too short", a.name, info.get("f_end"), "-> procedural")
                a.animation_data_clear()
        except Exception as e:
            print("[crowd] mocap locomote failed for", a.name, repr(e)[:160])
            a.animation_data_clear()
    if not done:
        ag.phase_f = r.uniform(0, 2 * ag.fstep)
        if ag.gait == "run":
            _proc_walk(a, ag, fs, f1 + 12, 48, 55, 13, path_xy)
        else:
            _proc_walk(a, ag, fs, f1 + 12, 28, 28, 2, path_xy)
    # prop arms: hold pose with a small swing in step with the walk
    if hold:
        per = 2 * ag.fstep
        osc = {b: ((6 if v[0] < 50 else 3, 0, 0), per, r.uniform(0, 6.28)) for b, v in hold.items()}
        if mm is not None and done:
            mm.layer(a, fs, f1 + 12, hold, ease=0, mode="set", osc=osc)
        else:
            for f in range(fs, f1 + 13, 2):
                bd.pose(a, f, {b: (v[0] + osc[b][0][0] * math.sin(2 * math.pi * (f - fs) / per + osc[b][2]), v[1], v[2]) for b, v in hold.items()})
    # extras with nothing in their hands: an occasional look to the side (30-45 deg in 10-12 f)
    if not hold and r.random() < 0.35 and f1 - f0 > 90:
        t0 = r.randint(f0, f1 - 80); d = r.randint(40, 70)
        _layer(mm, a, t0, t0 + d, {"Head": (0, r.choice([-1, 1]) * r.uniform(30, 45), 0)}, ease=11)


def _animate_stander(a, ag, f0, f1, mm, r, hold, events):
    fs, fe = f0 - PRE, f1 + 12
    bd.place(a, fs, (ag.x, ag.y, ag.z), math.degrees(ag.rz))
    done = False
    if mm is not None:
        try:
            clip = "talk" if getattr(ag, "talker", False) else r.choice(["idle", "idle", "idle2", "idle3", "idle_folded"] if not hold else ["idle", "idle2"])
            mm.apply_clip(a, clip, fs, fe, offset=r.uniform(0, 3.0), blend_in=0, loop=True)
            done = True
        except Exception as e:
            print("[crowd] mocap idle failed for", a.name, repr(e)[:160])
            a.animation_data_clear()
            bd.place(a, fs, (ag.x, ag.y, ag.z), math.degrees(ag.rz))
    if not done:
        _proc_idle(a, fs, fe, r, base=hold)
        mm_ = None
    else:
        mm_ = mm
    # breathing (150 f) on top of the clip
    if mm_ is not None:
        mm_.layer(a, fs, fe, {}, ease=0, osc={"Uppertorso": ((1.5, 0, 0), 150, r.uniform(0, 6.28))}, key_step=5)
    if hold:
        if mm_ is not None:
            mm_.layer(a, fs, fe, hold, ease=0, mode="set", osc={b: ((2, 0, 0), 150, r.uniform(0, 6.28)) for b in hold})
    # head: face the talker (listeners), then look-around turns 30-60 deg in 10-12 f
    mates = getattr(ag, "mates", [ag])
    talker = [m for m in mates if getattr(m, "talker", False)]
    base_yaw = 0.0
    if talker and talker[0] is not ag:
        t = talker[0]
        want = math.atan2(-(t.x - ag.x), (t.y - ag.y))
        base_yaw = math.degrees((want - ag.rz + math.pi) % (2 * math.pi) - math.pi)
        base_yaw = max(-40.0, min(40.0, base_yaw))
        _layer(mm_, a, fs, fe, {"Head": (0, base_yaw, 0)}, ease=0)
    f = fs + r.randint(10, 60)
    busy = [(e[1], e[1] + e[2]) for e in events]
    while f < fe - 40:
        turn = r.uniform(30, 60) * r.choice([-1, 1])
        ease = r.randint(10, 12)
        hold_f = r.randint(35, 80)
        if not any(b0 - 10 < f + hold_f + 2 * ease and f < b1 + 10 for b0, b1 in busy):
            _layer(mm_, a, f, min(fe, f + hold_f + 2 * ease), {"Head": (0, turn - 0.5 * base_yaw, 0)}, ease=ease)
        f += hold_f + 2 * ease + r.randint(50, 120)
    for kind, t0, dur in events:
        if kind == "laugh":
            _layer(mm_, a, t0, t0 + dur, {"Head": (12, 0, 0), "Uppertorso": (5, 0, 0)}, ease=7,
                   osc={"Head": ((4, 0, 0), 12, 0.0), "Uppertorso": ((2.5, 0, 0), 12, 0.6)})
        elif mm_ is not None and hasattr(mm_, "cheer_arms") and not hold:
            mm_.cheer_arms(a, t0, t0 + dur)
        else:
            _layer(mm_, a, t0, t0 + dur, {"Head": (8, 0, 0)}, ease=6)
