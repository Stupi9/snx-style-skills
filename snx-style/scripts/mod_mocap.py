# mod_mocap.py — real mocap on the R6 "Starter Blocky" rig (bd.spawn_char)
#
# Free sources (found by file name in your assets folder, or set per source key in snx_config.json "mocap"):
#   UAL1 / UAL2      Quaternius Universal Animation Library 1 + 2, Standard (CC0): UAL1_Standard.glb, UAL2_Standard.glb
#   KK_*             KayKit Character Animations 1.1 (CC0): Rig_Medium_General / _MovementBasic / _MovementAdvanced / _Special.glb
#   MX_*             Mixamo (free account): "Looking Around idle stand.fbx", "Terrified.fbx"
#   CMU_*            CMU Graphics Lab Motion Capture Database, BVH version (free): 137_15.bvh, 91_32.bvh
# A missing file is never fatal: a short name (ACTIONS) falls back to an equivalent clip from another source
# (FALLBACK), else to a simple procedural clip (PROC) in the same format, so every function keeps working.
# Each source skeleton is read with its own FK (no scene evaluation), turned into rig-independent "R6 targets"
# (torso/chest/head rotations relative to rest, and shoulder->wrist / hip->ankle directions, all in R6 character
# space: +Y forward, -X left, +Z up) and cached as JSON in <project>/cache/mocap/. apply_clip() / locomote() then
# solve the R6 pose per frame, keep the lowest body point on the ground, lock the stance foot (no sliding) and bake
# plain F-curve keys.
#
# Public API
#   list_clips()                         -> {clip_id: seconds}   (all raw clips, e.g. "UAL1/Walk_Loop")
#   ACTIONS                              -> short story names -> clip specs (see bottom)
#   resolve_action(name)                 -> the spec really used for a short name (after fallbacks)
#   has_mocap()                          -> True if at least one mocap file (or its cache) is there
#   apply_clip(arm, clip, f_start, f_end=None, speed=1.0, loop=None, root_motion="inplace", blend_in=6,
#              mirror=False, offset=0.0, key_step=2, **opts) -> info dict
#   locomote(arm, path_points, f0, speed_mps, clip="walk", ...) -> info dict (f_end, ...)
#   stride(clip, height_m) -> (stride_m_per_cycle, natural_speed_mps, cycle_s)
#   layer(arm, f0, f1, bones={bone:(x,y,z)deg}, ease=8, mode="add"|"set")  procedural overlay on baked keys
#   wave(arm, f0, f1, side="R"), clap(arm, f0, f1), blow_candle(arm, f0, f1)  ready-made overlays
import bpy, math, os, sys, json, re
import numpy as np
from mathutils import Vector, Matrix, Quaternion, Euler
import bd

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import snx_config as cfg

FPS = bd.FPS
DEFAULT_BEND = 0.0             # 0 = rigid R6 limbs (hip->ankle, shoulder->wrist); 1 = the rig's bendy knees/elbows follow the mocap
CACHE_DIR = cfg.project("cache", "mocap")
CACHE_VER = 5
SR = 30.0                      # cache sample rate (Hz); slerped to 60 fps at bake time
# source key -> (file name searched in the assets folder, skeleton kind)
SOURCES = {
    "UAL1": ("UAL1_Standard.glb", "ual"),
    "UAL2": ("UAL2_Standard.glb", "ual"),
    "KK_General": ("Rig_Medium_General.glb", "kaykit"),
    "KK_MoveBasic": ("Rig_Medium_MovementBasic.glb", "kaykit"),
    "KK_MoveAdv": ("Rig_Medium_MovementAdvanced.glb", "kaykit"),
    "KK_Special": ("Rig_Medium_Special.glb", "kaykit"),
    "MX_LookAround": ("Looking Around idle stand.fbx", "mixamo"),
    "MX_Terrified": ("Terrified.fbx", "mixamo"),
    "CMU_137_15": ("137_15.bvh", "cmu"),
    "CMU_91_32": ("91_32.bvh", "cmu"),
}
_CMU_HINT = "CMU Graphics Lab Motion Capture Database, BVH version, free (http://mocap.cs.cmu.edu/)"


def _download_hint(key):
    kind = SOURCES[key][1]
    if kind == "ual":
        return cfg.download_for("ual1" if key == "UAL1" else "ual2")
    if kind == "cmu":
        return _CMU_HINT
    return cfg.download_for(kind)          # "kaykit" / "mixamo"


def _all_hits(name):
    """every file called `name` in the assets folder (shortest path first)."""
    idx = getattr(cfg, "_index", None)
    hits = []
    if callable(idx):
        try:
            hits = list(idx().get(name.lower(), []))
        except Exception:
            hits = []
    if not hits:
        h = cfg.find(name)
        hits = [h] if h else []
    return sorted(hits, key=len)


_BAD_CFG = set()


def _source_path(key):
    """file for a source key: snx_config.json "mocap" entry if set, else found by file name. None if missing."""
    fname, kind = SOURCES[key]
    user = (cfg.load().get("mocap") or {}).get(key)
    if user:
        p = cfg.resolve(user)
        if p and os.path.isfile(p):
            return p
        if key not in _BAD_CFG:
            _BAD_CFG.add(key)
            print("[mocap] snx_config mocap[%s] not found (%s), searching for %s" % (key, user, fname))
    hits = [h for h in _all_hits(fname) if os.path.isfile(h)]
    if kind == "ual":              # the Unreal-Godot copy has the bone names this module reads
        pref = [h for h in hits if "unreal" in h.lower() or "godot" in h.lower()]
        hits = pref or hits
    return hits[0] if hits else None


def _sk(hips, chest, head, arm, leg, ground):
    return dict(hips=hips, chest=chest, head=head, ground=ground,
                arm={s: tuple(n.format(**s_) for n in arm) for s, s_ in (("L", dict(s="l", S="Left", d=".l")), ("R", dict(s="r", S="Right", d=".r")))},
                leg={s: tuple(n.format(**s_) for n in leg) for s, s_ in (("L", dict(s="l", S="Left", d=".l")), ("R", dict(s="r", S="Right", d=".r")))})


SKEL = {   # (upper arm, forearm, hand) and (thigh, calf, foot, toe); ground: 'root' = z 0 of the source file, 'pct' = robust floor
    "ual": _sk("pelvis", "spine_03", "Head", ("upperarm_{s}", "lowerarm_{s}", "hand_{s}"), ("thigh_{s}", "calf_{s}", "foot_{s}", "ball_{s}"), "root"),
    "kaykit": _sk("hips", "chest", "head", ("upperarm{d}", "lowerarm{d}", "wrist{d}"), ("upperleg{d}", "lowerleg{d}", "foot{d}", "toes{d}"), "root"),
    "mixamo": _sk("mixamorig:Hips", "mixamorig:Spine2", "mixamorig:Head", ("mixamorig:{S}Arm", "mixamorig:{S}ForeArm", "mixamorig:{S}Hand"),
                  ("mixamorig:{S}UpLeg", "mixamorig:{S}Leg", "mixamorig:{S}Foot", "mixamorig:{S}ToeBase"), "pct"),
    "cmu": _sk("Hips", "Spine1", "Head", ("{S}Arm", "{S}ForeArm", "{S}Hand"), ("{S}UpLeg", "{S}Leg", "{S}Foot", "{S}ToeBase"), "pct"),
}
# per-sample record layout in the cache (all in R6 character space)
REC = [("lt", 4), ("ut", 4), ("hd", 4), ("aL", 3), ("aR", 3), ("eL", 3), ("eR", 3), ("lL", 3), ("lR", 3), ("kL", 3), ("kR", 3),
       ("clr", 1), ("ph", 1), ("yaw", 1), ("fL", 1), ("fR", 1), ("nL", 1), ("nR", 1), ("wL", 1), ("wR", 1)]
_OFS = {}
_o = 0
for _k, _n in REC:
    _OFS[_k] = (_o, _o + _n); _o += _n
REC_LEN = _o
_CLIPS = {}          # clip_id -> dict(dur, sr, loop_ok, S=np.array (n, REC_LEN))
_SRC_DONE = set()
_SRC_OK = set()      # source keys whose clips were loaded (file or cache)


# =====================================================================================  source extraction
def _channelbag(act):
    if hasattr(act, "fcurves"):
        return list(act.fcurves)
    from bpy_extras import anim_utils
    for sl in act.slots:
        cb = anim_utils.action_get_channelbag_for_slot(act, sl)
        if cb and len(cb.fcurves):
            return list(cb.fcurves)
    return []


class _SrcFK:
    """FK evaluation of an imported source armature straight from an action's F-curves."""

    def __init__(self, ob, bones):
        self.ob = ob
        self.OW = ob.matrix_world.copy()
        self.R_OW = self.OW.to_3x3().normalized()
        need = set()
        for b in bones:
            bb = ob.data.bones.get(b)
            while bb:
                need.add(bb.name); bb = bb.parent
        self.order = [b.name for b in ob.data.bones if b.name in need]       # parents come first in bones[]
        self.rel = {}
        self.par = {}
        for n in self.order:
            b = ob.data.bones[n]
            self.par[n] = b.parent.name if b.parent else None
            self.rel[n] = (b.parent.matrix_local.inverted() @ b.matrix_local) if b.parent else b.matrix_local.copy()
        self.rest_w = {n: self.OW @ ob.data.bones[n].matrix_local for n in self.order}
        self.mode = {n: ob.pose.bones[n].rotation_mode for n in self.order}

    def bind(self, act):
        self.ch = {}
        for fc in _channelbag(act):
            mt = re.match(r'pose\.bones\["(.+)"\]\.(\w+)', fc.data_path)
            if mt and mt.group(1) in self.rel:
                self.ch[(mt.group(1), mt.group(2), fc.array_index)] = fc

    def _v(self, n, prop, i, fr, dflt):
        fc = self.ch.get((n, prop, i))
        return fc.evaluate(fr) if fc else dflt

    def pose(self, fr):
        Mw = {}
        for n in self.order:
            loc = Vector([self._v(n, "location", i, fr, 0.0) for i in range(3)])
            if (n, "rotation_quaternion", 0) in self.ch:
                q = Quaternion([self._v(n, "rotation_quaternion", i, fr, (1, 0, 0, 0)[i]) for i in range(4)]).normalized()
            elif (n, "rotation_euler", 0) in self.ch:
                md = self.mode[n] if self.mode[n] not in ("QUATERNION", "AXIS_ANGLE") else "XYZ"
                q = Euler([self._v(n, "rotation_euler", i, fr, 0.0) for i in range(3)], md).to_quaternion()
            elif (n, "rotation_axis_angle", 0) in self.ch:
                aa = [self._v(n, "rotation_axis_angle", i, fr, (0, 0, 1, 0)[i]) for i in range(4)]
                q = Quaternion(Vector(aa[1:]).normalized() if Vector(aa[1:]).length > 1e-9 else Vector((0, 0, 1)), aa[0])
            else:
                q = Quaternion()
            sc = Vector([self._v(n, "scale", i, fr, 1.0) for i in range(3)])
            B = Matrix.LocRotScale(loc, q, sc)
            p = self.par[n]
            Mw[n] = (Mw[p] if p else self.OW) @ self.rel[n] @ B
        return Mw


def _rot3(m):
    return m.to_3x3().normalized()


def _yaw_of(hipL, hipR):
    left = hipL - hipR
    left.z = 0
    f = left.cross(Vector((0, 0, 1)))
    return math.atan2(f.y, f.x)


def _import_source(key):
    fname, kind = SOURCES[key]
    path = _source_path(key)
    if not path:
        cfg.missing("mocap clips %s (%s)" % (key, fname), _download_hint(key))
        return None
    sc = bpy.context.scene
    keep = (sc.render.fps, sc.render.fps_base, sc.frame_start, sc.frame_end, sc.frame_current)
    sc.render.fps, sc.render.fps_base = FPS, 1.0
    cols = ("objects", "meshes", "materials", "images", "actions", "armatures", "collections", "textures", "node_groups",
            "cameras", "lights", "curves")
    before = {c: set(getattr(bpy.data, c)) for c in cols}
    frame_time = None
    try:
        if path.lower().endswith(".glb") or path.lower().endswith(".gltf"):
            bpy.ops.import_scene.gltf(filepath=path)
        elif path.lower().endswith(".fbx"):
            bpy.ops.import_scene.fbx(filepath=path)
        elif path.lower().endswith(".bvh"):
            bpy.ops.import_anim.bvh(filepath=path)
            with open(path, "r", errors="ignore") as fh:
                for line in fh:
                    if line.strip().lower().startswith("frame time"):
                        frame_time = float(line.split(":")[1]); break
    finally:
        sc.render.fps, sc.render.fps_base, sc.frame_start, sc.frame_end = keep[:4]
        sc.frame_current = keep[4]
    new = {c: [d for d in getattr(bpy.data, c) if d not in before[c]] for c in cols}
    return dict(kind=kind, new=new, frame_time=frame_time)


def _cleanup(new):
    for c in ("objects", "meshes", "armatures", "materials", "images", "textures", "node_groups", "actions", "cameras",
              "lights", "curves", "collections"):
        coll = getattr(bpy.data, c)
        for d in new.get(c, []):
            try:
                coll.remove(d)
            except Exception:
                pass


def _extract_source(key):
    imp = _import_source(key)
    if imp is None:
        return {}
    kind = imp["kind"]
    sk = SKEL[kind]
    arms = [o for o in imp["new"]["objects"] if o.type == 'ARMATURE']
    out = {}
    try:
        ob = None
        for o in arms:
            if o.data.bones.get(sk["hips"]):
                ob = o; break
        if ob is None:             # another version of the pack (other bone names): treat as missing
            cfg.missing("mocap clips %s: no '%s' bone in %s" % (key, sk["hips"], SOURCES[key][0]), _download_hint(key))
            return {}
        want = [sk["hips"], sk["chest"], sk["head"]] + list(sk["arm"]["L"]) + list(sk["arm"]["R"]) + list(sk["leg"]["L"]) + list(sk["leg"]["R"])
        fk = _SrcFK(ob, want)
        RW = fk.rest_w
        P = lambda Mw, n: Mw[n].translation.copy()
        # ---- rest measurements
        rest_hip = (RW[sk["leg"]["L"][0]].translation + RW[sk["leg"]["R"][0]].translation) / 2
        foot_rest_z = min(RW[sk["leg"][s][j]].translation.z for s in "LR" for j in (2, 3))
        toe_h = {s: RW[sk["leg"][s][3]].translation.z for s in "LR"}
        ank_h = {s: RW[sk["leg"][s][2]].translation.z for s in "LR"}
        yaw_rest = _yaw_of(RW[sk["leg"]["L"][0]].translation, RW[sk["leg"]["R"][0]].translation)
        if sk["ground"] == "root":
            g_rest = 0.0
        else:
            g_rest = foot_rest_z - 0.02
        toe_h = {s: toe_h[s] - g_rest for s in "LR"}
        ank_h = {s: ank_h[s] - g_rest for s in "LR"}
        L_src = rest_hip.z - g_rest
        Mrest = Matrix.Rotation(math.pi / 2 - yaw_rest, 3, 'Z')
        Rr = {n: _rot3(RW[n]) for n in (sk["hips"], sk["chest"], sk["head"])}
        Rr_inv = {n: r.inverted() for n, r in Rr.items()}
        Mrest_inv = Mrest.inverted()
        acts = [a for a in imp["new"]["actions"]]
        for act in acts:
            nm = re.sub(r"\.\d\d\d$", "", act.name)
            if nm.lower().startswith(("a_tpose", "t-pose")) or nm.endswith("_Pose"):
                continue
            if kind in ("mixamo", "cmu"):
                nm = key
            fk.bind(act)
            if not fk.ch:
                continue
            a0, a1 = act.frame_range
            fps_src = (1.0 / imp["frame_time"]) if imp["frame_time"] else FPS
            dur = (a1 - a0) / fps_src
            n = max(2, int(round(dur * SR)) + 1)
            raw = []
            for i in range(n):
                t = min(dur, i / SR)
                Mw = fk.pose(a0 + t * fps_src)
                raw.append(Mw)
            # ---- heading (yaw) per sample, smoothed
            yaws = np.unwrap(np.array([_yaw_of(P(Mw, sk["leg"]["L"][0]), P(Mw, sk["leg"]["R"][0])) for Mw in raw]))
            win = max(1, int(SR * 1.0))
            if len(yaws) > 3:
                ker = np.ones(min(win, len(yaws))) / min(win, len(yaws))
                pad = len(ker) // 2
                yp = np.concatenate([np.full(pad, yaws[0]), yaws, np.full(len(ker) - pad - 1, yaws[-1])])
                ys = np.convolve(yp, ker, mode="valid")[:len(yaws)]
            else:
                ys = yaws.copy()
            if np.max(np.abs(ys - ys.mean())) < math.radians(4):
                ys[:] = ys.mean()
            # ---- ground for 'pct' sources: robust floor of this clip
            def foot_h(Mw, s):
                return min(P(Mw, sk["leg"][s][2]).z - ank_h[s], P(Mw, sk["leg"][s][3]).z - toe_h[s])

            def foot_low(Mw):
                return min(foot_h(Mw, "L"), foot_h(Mw, "R"))

            def body_low(Mw):
                r = 0.09 * L_src
                pts = [sk["hips"], sk["chest"], sk["head"], sk["arm"]["L"][2], sk["arm"]["R"][2], sk["arm"]["L"][1], sk["arm"]["R"][1],
                       sk["leg"]["L"][1], sk["leg"]["R"][1]]
                return min(P(Mw, b).z for b in pts) - r
            lows = np.array([min(foot_low(Mw), body_low(Mw)) for Mw in raw])
            g = 0.0 if sk["ground"] == "root" else float(np.percentile(lows, 3))
            S = np.zeros((n, REC_LEN), dtype=np.float32)
            for i, Mw in enumerate(raw):
                Mt = Matrix.Rotation(math.pi / 2 - ys[i], 3, 'Z')
                rec = {}
                for k, b in (("lt", sk["hips"]), ("ut", sk["chest"]), ("hd", sk["head"])):
                    D = Mt @ _rot3(Mw[b]) @ Rr_inv[b] @ Mrest_inv
                    rec[k] = tuple(D.to_quaternion())
                for s in "LR":
                    sh, el, wr = (P(Mw, b) for b in sk["arm"][s])
                    hp, kn, an = (P(Mw, b) for b in sk["leg"][s][:3])
                    rec["a" + s] = tuple((Mt @ (wr - sh)).normalized())
                    rec["e" + s] = tuple((Mt @ (el - sh)).normalized())
                    rec["l" + s] = tuple((Mt @ (an - hp)).normalized())
                    rec["k" + s] = tuple((Mt @ (kn - hp)).normalized())
                    rec["n" + s] = (kn - hp).angle(an - kn, 0.0)          # knee flexion (rad)
                    rec["w" + s] = (el - sh).angle(wr - el, 0.0)          # elbow flexion (rad)
                rec["clr"] = (max(0.0, lows[i] - g)) / L_src
                hp2 = (P(Mw, sk["leg"]["L"][0]) + P(Mw, sk["leg"]["R"][0])) / 2
                rec["ph"] = (hp2.z - g) / L_src
                rec["yaw"] = float(ys[i] - ys[0])
                rec["fL"] = (foot_h(Mw, "L") - g) / L_src
                rec["fR"] = (foot_h(Mw, "R") - g) / L_src
                row = []
                for k, m in REC:
                    v = rec[k]
                    row += list(v) if m > 1 else [v]
                S[i] = row
            # loop-ability: compare first/last sample directions
            dd = max(math.degrees(Vector(S[0, a:b]).angle(Vector(S[-1, a:b]), 0)) for k, (a, b) in _OFS.items() if k[0] in "al" and b - a == 3)
            out[key + "/" + nm] = dict(dur=dur, sr=SR, loop_ok=bool(dd < 12.0), L_src=L_src, S=S)
    finally:
        _cleanup(imp["new"])
    return out


def _cache_path(key):
    return os.path.join(CACHE_DIR, key + ".json")


def _load_key(key, force=False):
    if key in _SRC_DONE and not force:
        return
    if key not in SOURCES:
        raise KeyError("unknown mocap source: " + key)
    p = _cache_path(key)
    src = _source_path(key)
    size = os.path.getsize(src) if src else None
    data = None
    if os.path.exists(p) and not force:
        try:
            with open(p) as fh:
                data = json.load(fh)
            if data.get("ver") != CACHE_VER or (size is not None and data.get("size") not in (None, size)):
                data = None        # old format, or the source file was replaced
        except Exception:
            data = None
    if data is None:
        try:
            clips = _extract_source(key)
        except Exception as e:     # unreadable file: same as missing (fallback clips are used)
            cfg.missing("mocap clips %s (could not read %s: %s)" % (key, SOURCES[key][0], repr(e)[:80]), _download_hint(key))
            clips = {}
        if not clips:
            _SRC_DONE.add(key)
            return
        data = dict(ver=CACHE_VER, size=size,
                    clips={k: dict(dur=v["dur"], sr=v["sr"], loop_ok=v["loop_ok"], L_src=v["L_src"],
                                   S=[[round(float(x), 5) for x in r] for r in v["S"]]) for k, v in clips.items()})
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            with open(p, "w") as fh:
                json.dump(data, fh, separators=(",", ":"))
        except Exception as e:
            print("[mocap] cache write failed", e)
    for k, v in data["clips"].items():
        _CLIPS[k] = dict(dur=v["dur"], sr=v["sr"], loop_ok=v["loop_ok"], S=np.array(v["S"], dtype=np.float64))
    _SRC_DONE.add(key)
    _SRC_OK.add(key)


def has_mocap():
    """True if at least one mocap source file (or its cache) can be used."""
    return any(_source_path(k) or os.path.exists(_cache_path(k)) for k in SOURCES)


def _clip(cid):
    if cid not in _CLIPS:
        src = cid.split("/")[0]
        if src == "PROC":
            _proc_clip(cid.split("/", 1)[1])
        else:
            _load_key(src)
    if cid not in _CLIPS:
        raise KeyError("mocap clip not found: " + cid)
    return _CLIPS[cid]


def _have(cid):
    """True if this clip id can be played (its source file is there and has the clip)."""
    src = cid.split("/")[0]
    if src == "PROC":
        return cid.split("/", 1)[1] in PROC_CLIPS
    if src not in SOURCES:
        return False
    _load_key(src)
    return cid in _CLIPS


def list_clips(sources=None):
    """{clip_id: duration_s} for every raw clip (imports + caches sources on first call)."""
    for k in (sources or SOURCES):
        _load_key(k)
    return {k: round(v["dur"], 3) for k, v in sorted(_CLIPS.items())}


# =====================================================================================  procedural stand-in clips
# Used when no mocap file has a clip: simple R6 motions written in the same per-sample record as real mocap, so
# apply_clip / locomote / stride / layers all work unchanged.  kind -> (seconds, loops)
PROC_CLIPS = {"idle": (4.0, True), "talk": (4.0, True), "nod": (1.6, True), "shake": (1.6, True), "look": (6.0, True),
              "scared": (2.0, True), "dance": (1.0, True), "reach": (1.6, False), "bow": (2.0, False), "jump": (1.0, True),
              "sit": (4.0, True), "walk": (1.0, True), "run": (0.66, True), "fall": (1.6, False), "hit": (1.0, False),
              "getup": (1.6, False)}


def _pdir(side, pitch, out):
    """unit limb direction (R6 character space) hanging down, swung forward by pitch and outward by out (deg)."""
    sg = -1.0 if side == "L" else 1.0
    p, o = math.radians(pitch), math.radians(out)
    return Vector((sg * math.sin(o), math.cos(o) * math.sin(p), -math.cos(o) * math.cos(p)))


def _qx(d):
    return Quaternion((1.0, 0.0, 0.0), math.radians(d))


def _qz(d):
    return Quaternion((0.0, 0.0, 1.0), math.radians(d))


def _smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _proc_rec(kind, t):
    """one record of a procedural clip at time t (s). Angles in degrees; X- lean = forward, limb pitch + = forward."""
    dur = PROC_CLIPS[kind][0]
    if kind == "getup":
        return _proc_rec("fall", PROC_CLIPS["fall"][0] - t)
    p = 2 * math.pi * t / dur
    env = math.sin(math.pi * min(1.0, max(0.0, t / dur))) ** 2        # 0 -> 1 -> 0 over a one-shot
    b = math.sin(p)                                                   # one slow breath per idle loop
    lt, ut, hd = _qz(1.5 * math.sin(p + 1.3)), _qx(1.2 * b), _qx(-0.8 * b)
    ap = {"L": 1 + 2 * b, "R": 1 + 2 * math.sin(p + 0.8)}             # arm pitch (shoulder->wrist)
    ep = {}                                                           # shoulder->elbow pitch (default = ap)
    ao = {"L": 4.0, "R": 4.0}                                         # arm outward
    lp = {"L": 0.0, "R": 0.0}                                         # leg pitch (hip->ankle)
    kp = {}                                                           # hip->knee pitch (default = lp)
    kn = {"L": 0.0, "R": 0.0}                                         # knee flexion
    lo = 2.0
    foot = {"L": 0.0, "R": 0.0}
    clr, ph = 0.0, 1.0
    if kind == "talk":
        g, g2 = math.sin(2 * p), math.sin(2 * p + 1.0)
        ap.update(R=34 + 14 * g, L=12 + 8 * g2); ep.update(R=16 + 6 * g, L=6 + 4 * g2); ao["R"] = 10.0
        hd = _qz(6 * math.sin(p)) @ _qx(3 * math.sin(3 * p))
    elif kind == "nod":
        hd = _qx(-12 * (0.5 - 0.5 * math.cos(2 * p)))
    elif kind == "shake":
        hd = _qz(20 * math.sin(2 * p))
    elif kind == "look":
        hd = _qz(45 * math.sin(p)); ut = _qz(10 * math.sin(p)) @ ut
    elif kind == "scared":
        tr = 1.5 * math.sin(10 * p)
        lt, ut, hd = _qx(4), _qx(7 + tr), _qx(-4 + tr)
        ap.update(L=128 + 3 * tr, R=132 - 3 * tr); ep.update(L=102, R=104); ao.update(L=18, R=18); lo = 7.0
    elif kind == "dance":
        s = math.sin(p)
        lt, ut = _qz(8 * s), _qz(-6 * s) @ _qx(-3 * abs(math.sin(2 * p)))
        ap.update(L=50 + 40 * s, R=50 - 40 * s); ep.update(L=25 + 20 * s, R=25 - 20 * s); ao.update(L=25, R=25)
        hd = _qx(-6 * abs(math.sin(2 * p)))
    elif kind == "reach":
        ap["R"], ep["R"] = 80 * env, 70 * env
        ut, hd = _qx(-8 * env), _qx(-5 * env)
    elif kind == "bow":
        lt, ut, hd = _qx(-30 * env), _qx(-45 * env), _qx(-35 * env)
        ap.update(L=10 * env, R=10 * env)
    elif kind == "jump":
        u = (t - 0.3) / 0.5
        air = math.sin(math.pi * u) if 0.0 < u < 1.0 else 0.0
        crouch = math.sin(math.pi * t / 0.3) if t < 0.3 else (math.sin(math.pi * (t - 0.8) / 0.2) if t > 0.8 else 0.0)
        clr = 0.45 * air
        foot = {"L": clr, "R": clr}
        lt = _qx(-8 * crouch)
        ap.update(L=-15 + 85 * air, R=-15 + 85 * air); ao.update(L=10, R=10)
        ph = 1.0 - 0.1 * crouch
    elif kind == "sit":
        lp.update(L=45, R=45); kp.update(L=88, R=88); kn.update(L=90, R=90); lo = 5.0
        ap.update(L=35, R=35); ep.update(L=20, R=20); ph = 0.5
    elif kind in ("walk", "run"):
        s, c = math.sin(p), math.cos(p)
        A, B = (24.0, 20.0) if kind == "walk" else (36.0, 42.0)
        sw = {"L": max(0.0, c), "R": max(0.0, -c)}                    # swing phase of each leg (foot lifted)
        lp.update(L=A * s, R=-A * s)
        for sd in "LR":
            kp[sd] = lp[sd] + (25 if kind == "walk" else 40) * sw[sd]
            kn[sd] = (50 if kind == "walk" else 90) * sw[sd]
            foot[sd] = (0.12 if kind == "walk" else 0.2) * sw[sd] ** 1.5
        if kind == "walk":
            ep.update(L=-B * s, R=B * s); ap.update(L=-B * s + 6, R=B * s + 6)
            lt, ut, hd = _qz(4 * s), _qz(-2 * s), Quaternion()
        else:
            ep.update(L=-B * s, R=B * s); ap.update(L=-B * s + 40, R=B * s + 40)
            lt, ut, hd = _qx(-8) @ _qz(5 * s), _qx(-4) @ _qz(-3 * s), _qx(4)
        ph = math.cos(math.radians(A * s))
    elif kind == "fall":
        u = _smooth(t / 0.9)
        tilt = 82 * u
        lt, ut, hd = _qx(tilt), _qx(tilt + 5 * u), _qx(tilt + 10 * u)
        lp.update(L=tilt + 8 * u, R=tilt + 6 * u)
        ap.update(L=tilt + 60 * u, R=tilt + 55 * u); ao.update(L=4 + 35 * u, R=4 + 35 * u)
        if t > 0.35:
            foot = {"L": 0.15 * u, "R": 0.15 * u}
        ph = math.cos(math.radians(tilt))
    elif kind == "hit":
        lt, ut, hd = _qx(12 * env), _qx(18 * env), _qx(15 * env)
        ap.update(L=30 * env, R=30 * env); ao.update(L=4 + 20 * env, R=4 + 20 * env)
    rec = dict(lt=lt, ut=ut, hd=hd, clr=clr, ph=ph, yaw=0.0, fL=foot["L"], fR=foot["R"])
    for sd in "LR":
        rec["a" + sd] = _pdir(sd, ap[sd], ao[sd])
        rec["e" + sd] = _pdir(sd, ep.get(sd, ap[sd]), ao[sd])
        rec["l" + sd] = _pdir(sd, lp[sd], lo)
        rec["k" + sd] = _pdir(sd, kp.get(sd, lp[sd]), lo)
        rec["n" + sd] = math.radians(kn[sd])
        rec["w" + sd] = math.radians(max(0.0, ap[sd] - ep.get(sd, ap[sd])) * 2.0)
    return rec


def _proc_clip(kind):
    """build the procedural clip PROC/<kind> into _CLIPS."""
    if kind not in PROC_CLIPS:
        return
    dur, loop = PROC_CLIPS[kind]
    n = max(2, int(round(dur * SR)) + 1)
    S = np.zeros((n, REC_LEN), dtype=np.float64)
    for i in range(n):
        rec = _proc_rec(kind, min(dur, i / SR))
        row = []
        for k, m in REC:
            v = rec[k]
            row += list(v) if m > 1 else [v]
        S[i] = row
    _CLIPS["PROC/" + kind] = dict(dur=dur, sr=SR, loop_ok=loop, S=S)


def _guess_kind(name):
    """procedural stand-in kind for any clip / action name."""
    n = name.lower().split("/")[-1]
    for keys, kind in ((("laytoidle", "getup", "get_up"), "getup"), (("sit",), "sit"), (("jump",), "jump"),
                       (("death", "fall"), "fall"), (("hit", "knock"), "hit"), (("run", "jog", "sprint"), "run"),
                       (("walk", "sneak"), "walk"), (("dance",), "dance"), (("talk", "call"), "talk"),
                       (("terrified", "scared"), "scared"), (("look",), "look"), (("yes",), "nod"),
                       (("pickup", "pick_up"), "bow"), (("interact", "use_item", "throw"), "reach")):
        if any(k in n for k in keys):
            return kind
    if n in ("no", "idle_no_loop"):
        return "shake"
    return "idle"


# =====================================================================================  R6 rig model
_R6 = {}
BONES = ["Lowertorso", "Uppertorso", "Head", "Upperarm.L", "Upperarm.R", "Upperleg.L", "Upperleg.R"]
LIMBS2 = ["Lowerleg.L", "Lowerleg.R", "Lowerarm.L", "Lowerarm.R"]     # keyed too (0 in rigid mode)


def _r6(arm):
    if _R6:
        return _R6
    B = arm.data.bones
    RL = {n: B[n].matrix_local.copy() for n in ("Master", "FlipBone", "Lowertorso", "Hips", "Uppertorso", "Head",
                                                "Upperarm.L", "Upperarm.R", "Upperleg.L", "Upperleg.R",
                                                "Lowerarm.L", "Lowerarm.R", "Lowerleg.L", "Lowerleg.R")}
    R = {n: _rot3(m) for n, m in RL.items()}
    # body sample points from the subdivided meshes at REST (armature space, studs)
    pp = arm.data.pose_position
    arm.data.pose_position = 'REST'
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    Ainv = arm.matrix_world.inverted()
    parts = {}
    for o in arm.children_recursive:
        if o.type != 'MESH' or o.hide_render or o.parent not in (arm,) and o.parent_type != 'BONE':
            continue
        nm = o.name.split(".")[0]
        base = bone = None
        for kk, bb in (("Left Leg", "Upperleg.L"), ("Right Leg", "Upperleg.R"), ("Left Arm", "Upperarm.L"),
                       ("Right Arm", "Upperarm.R"), ("Torso", "Torso"), ("Head", "Head")):
            if nm.endswith("_" + kk) and not nm.endswith(("Man Head", "Woman Head")):
                base, bone = kk, bb
        if bone is None:
            continue
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        mw = Ainv @ o.matrix_world
        pts = np.array([tuple(mw @ v.co) for v in me.vertices])
        ev.to_mesh_clear()
        if bone == "Torso":
            parts["TorsoLo"] = ("Lowertorso", pts[pts[:, 2] < 3.0])
            parts["TorsoHi"] = ("Uppertorso", pts[pts[:, 2] >= 3.0])
        elif base.endswith(("Leg", "Arm")):
            lo_b = bone.replace("Upper", "Lower")
            zc = B[lo_b].head_local.z                              # knee / elbow height
            parts[base] = (bone, pts[pts[:, 2] >= zc])
            parts[base + " Lo"] = (lo_b, pts[pts[:, 2] < zc])
            parts[base + " All"] = (bone, pts)
        else:
            parts[base] = (bone, pts)
    arm.data.pose_position = pp
    dg.update()
    P = {}
    for k, (bone, pts) in parts.items():
        if k.endswith(" All"):
            continue
        inv = np.array(RL[bone].inverted())
        h = np.hstack([pts, np.ones((len(pts), 1))])
        P[k] = (bone, (inv @ h.T))          # 4xN in bone rest space
    feet = {}
    for s, k in (("L", "Left Leg"), ("R", "Right Leg")):
        pts = parts[k + " All"][1]
        c = Vector((float(pts[:, 0].mean()), float(pts[:, 1].mean()), float(pts[:, 2].min())))
        feet[s] = RL["Lowerleg." + s].inverted() @ c
    # torso boxes for arm clearance (rest coords, studs)
    tor = np.vstack([parts["TorsoLo"][1], parts["TorsoHi"][1]])
    tbox = (tor.min(axis=0), tor.max(axis=0))
    arm_pts = {s: parts[k + " All"][1] for s, k in (("L", "Left Arm"), ("R", "Right Arm"))}
    hip_h = RL["Upperleg.L"].translation.z
    _R6.update(RL=RL, R=R, Ri={n: r.inverted() for n, r in R.items()}, P=P, feet=feet, tbox=tbox, arm_pts=arm_pts, hip_h=hip_h,
               shoulder={s: RL["Upperarm." + s].translation.copy() for s in "LR"},
               hip={s: RL["Upperleg." + s].translation.copy() for s in "LR"})
    # arm corner points (rest, studs) used for torso clearance tests
    _R6["arm_probe"] = {}
    for s in "LR":
        a = arm_pts[s]
        x0, x1 = a[:, 0].min(), a[:, 0].max()
        inner = x1 if s == "L" else x0         # face toward the body
        ys = (a[:, 1].min() + 0.08, 0.0, a[:, 1].max() - 0.08)
        piv = RL["Upperarm." + s].translation.z         # parts above the pivot always tuck in on abduction (R6 trait)
        zs = np.linspace(a[:, 2].min() + 0.08, piv - 0.3, 6)
        zs_up = np.linspace(RL["Lowerarm." + s].translation.z + 0.05, piv - 0.3, 3)
        _R6["arm_probe"][s] = [Vector((inner, y, z)) for y in ys for z in zs]
        _R6.setdefault("arm_probe_up", {})[s] = [Vector((inner, y, z)) for y in ys for z in zs_up]
    return _R6


def _swing_angles(d, side):
    """direction (parent char frame) -> (psi outward abduction, theta pitch), arm/leg rest = straight down.
    d = (-sgn*sin psi, cos psi sin theta, -cos psi cos theta) with sgn=-1 for L (outward = -X), +1 for R."""
    sgn = -1.0 if side == "L" else 1.0
    x = max(-1.0, min(1.0, d[0] * sgn))
    psi = math.asin(x)
    th = math.atan2(d[1], -d[2])
    return psi, th


def _swing_rot(psi, th, side):
    sgn = -1.0 if side == "L" else 1.0
    # Ry(a) maps -Z to (-sin a, 0, -cos a): outward for R needs +X -> a = -psi; for L outward -X -> a = +psi
    return Matrix.Rotation(th, 3, 'X') @ Matrix.Rotation(-sgn * psi, 3, 'Y')


def _arm_clear(Rloc, side, r6, upper_only=False):
    """True if the arm block (rotated by Rloc about the shoulder, torso rest frame) stays out of the torso box."""
    sh = r6["shoulder"][side]
    lo, hi = r6["tbox"]
    m = 0.03
    for p in r6["arm_probe_up" if upper_only else "arm_probe"][side]:
        q = sh + Rloc @ (p - sh)
        if lo[0] + m < q.x < hi[0] - m and lo[1] + m < q.y < hi[1] - m and lo[2] < q.z < hi[2]:
            return False
    return True


# =====================================================================================  per-frame solve
def _qn(v):
    return Quaternion(v).normalized()


def _sample(clip, t, loop):
    S = clip["S"]
    n = len(S)
    dur = clip["dur"]
    if loop and dur > 0:
        t = t % dur
    t = min(max(t, 0.0), dur)
    x = t * clip["sr"]
    i0 = min(int(math.floor(x)), n - 1)
    i1 = min(i0 + 1, n - 1)
    a = x - i0
    r0, r1 = S[i0], S[i1]
    out = {}
    for k, m in REC:
        o0, o1 = _OFS[k]
        if m == 4:
            q0, q1 = _qn(r0[o0:o1]), _qn(r1[o0:o1])
            out[k] = q0.slerp(q1, a)
        elif m == 3:
            out[k] = (Vector(r0[o0:o1]) * (1 - a) + Vector(r1[o0:o1]) * a).normalized()
        else:
            out[k] = float(r0[o0] * (1 - a) + r1[o0] * a)
    return out


def _mirror_rec(r):
    o = dict(r)
    for k in ("lt", "ut", "hd"):
        q = r[k]
        o[k] = Quaternion((q.w, q.x, -q.y, -q.z))
    for a, b in (("aL", "aR"), ("eL", "eR"), ("lL", "lR"), ("kL", "kR")):
        va, vb = r[a], r[b]
        o[a] = Vector((-vb.x, vb.y, vb.z)); o[b] = Vector((-va.x, va.y, va.z))
    o["yaw"] = -r["yaw"]
    return o


def _limb_dir(rec, kind, s, mix):
    """arm: shoulder->wrist mixed toward shoulder->elbow; leg: hip->ankle mixed toward hip->knee."""
    a, e = (rec["a" + s], rec["e" + s]) if kind == "arm" else (rec["l" + s], rec["k" + s])
    if mix <= 0:
        return a
    if mix >= 1:
        return e
    return (a * (1 - mix) + e * mix).normalized()


def _unwrap(th, pth):
    while th - pth > math.pi:
        th -= 2 * math.pi
    while th - pth < -math.pi:
        th += 2 * math.pi
    return th


def _solve_frame(rec, r6, opt, prev, bias=None):
    """rec -> local basis quaternions for BONES + 4x4 posed matrices (armature space, root at 0)."""
    R, Ri, RL = r6["R"], r6["Ri"], r6["RL"]
    bias = bias or {}
    Dlt = rec["lt"].to_matrix()
    Dut = rec["ut"].to_matrix()
    Dhd = rec["hd"].to_matrix()
    k = opt.get("torso", 0.85)                     # fraction of chest-vs-hips bend kept (blocky torso)
    if k != 1.0:
        rel = (Dlt.inverted() @ Dut).to_quaternion()
        Dut = Dlt @ Quaternion().slerp(rel, k).to_matrix()
    hk = opt.get("head", 1.0)
    if hk != 1.0:
        rel = (Dut.inverted() @ Dhd).to_quaternion()
        Dhd = Dut @ Quaternion().slerp(rel, hk).to_matrix()
    lean = opt.get("lean", 0.0)                    # extra forward lean (deg) of the whole upper body
    if lean:
        Lm = Matrix.Rotation(math.radians(-lean), 3, 'X')
        Dlt, Dut, Dhd = Lm @ Dlt, Lm @ Dut, Lm @ Dhd
    W = {"Lowertorso": Dlt @ R["Lowertorso"], "Uppertorso": Dut @ R["Uppertorso"], "Head": Dhd @ R["Head"]}
    sw = {}
    ag = opt.get("arm_gain", 1.0)
    asp = opt.get("arm_spread", 1.0)
    bend = opt.get("bend", DEFAULT_BEND)           # 0 = rigid R6 limbs, 1 = rig's bendy knees/elbows follow the mocap
    em = max(opt.get("elbow_mix", 0.0), bend)
    for s in "LR":
        d = Dut.inverted() @ _limb_dir(rec, "arm", s, em)
        psi, th = _swing_angles(d, s)
        if prev is not None:
            th = _unwrap(th, prev["arm" + s][1])
        sw["arm" + s] = (psi, th)
        th = th * ag + math.radians(opt.get("arm_pitch", 0.0))
        psi = psi * asp + math.radians(opt.get("arm_out", 2.0))
        Rl = _swing_rot(psi, th, s)
        it = 0
        while not _arm_clear(Rl, s, r6, bend > 0.5) and it < 40:
            psi += math.radians(1.5); it += 1
            Rl = _swing_rot(psi, th, s)
        W["Upperarm." + s] = Dut @ Rl @ R["Upperarm." + s]
    # legs: hip->ankle (mixed toward hip->knee) in the hips frame; never inward (the blocks touch at rest)
    lg = opt.get("leg_gain", 1.0)
    km = 1.0 if opt.get("legs") == "knee" else max(opt.get("knee_mix", 0.0), bend)
    for s in "LR":
        d = Dlt.inverted() @ _limb_dir(rec, "leg", s, km)
        psi, th = _swing_angles(d, s)
        if prev is not None:
            th = _unwrap(th, prev["leg" + s][1])
        sw["leg" + s] = (psi, th)
        th = (th - bias.get("leg" + s, 0.0)) * lg
        psi = max(math.radians(0.5), psi * opt.get("leg_spread", 1.0))
        W["Upperleg." + s] = Dlt @ _swing_rot(psi, th, s) @ R["Upperleg." + s]
    # local basis: b = R_B^-1 R_P W_P^-1 W_B ; parents: LT<-FlipBone(rest), UT<-LT, Head<-UT, arms<-UT, legs<-Hips(<-LT)
    Whips = Dlt @ R["Hips"]
    loc = {"Lowertorso": Ri["Lowertorso"] @ W["Lowertorso"]}
    for b, pn, Wp in (("Uppertorso", "Lowertorso", W["Lowertorso"]), ("Head", "Uppertorso", W["Uppertorso"]),
                      ("Upperarm.L", "Uppertorso", W["Uppertorso"]), ("Upperarm.R", "Uppertorso", W["Uppertorso"]),
                      ("Upperleg.L", "Hips", Whips), ("Upperleg.R", "Hips", Whips)):
        loc[b] = Ri[b] @ R[pn] @ Wp.inverted() @ W[b]
    # knees / elbows (bend mode): rotate about the lower bone's local X (knee: X- = foot back, elbow: X+ = hand forward)
    for s in "LR":
        kn = -bend * rec["n" + s] * opt.get("knee_gain", 1.0) if bend else 0.0
        loc["Lowerleg." + s] = Matrix.Rotation(max(math.radians(-124), kn), 3, 'X')    # rig limit -125..0
        el = bend * rec["w" + s] if bend else 0.0
        loc["Lowerarm." + s] = Matrix.Rotation(min(math.radians(124), el), 3, 'X')     # rig limit 0..125
    Mx = {"Lowertorso": RL["Lowertorso"] @ loc["Lowertorso"].to_4x4()}
    Mx["Hips"] = Mx["Lowertorso"] @ (RL["Lowertorso"].inverted() @ RL["Hips"])
    for b, pn in (("Uppertorso", "Lowertorso"), ("Head", "Uppertorso"), ("Upperarm.L", "Uppertorso"), ("Upperarm.R", "Uppertorso"),
                  ("Upperleg.L", "Hips"), ("Upperleg.R", "Hips"), ("Lowerleg.L", "Upperleg.L"), ("Lowerleg.R", "Upperleg.R"),
                  ("Lowerarm.L", "Upperarm.L"), ("Lowerarm.R", "Upperarm.R")):
        Mx[b] = Mx[pn] @ (RL[pn].inverted() @ RL[b]) @ loc[b].to_4x4()
    return {b: loc[b].to_quaternion() for b in BONES + LIMBS2}, Mx, sw


def _body(Mx, r6):
    """lowest z per part + foot centre points (armature space, studs, root at 0)."""
    low = {}
    for k, (bone, P4) in r6["P"].items():
        m = np.array(Mx[bone])
        low[k] = float((m[2] @ P4).min())
    feet = {s: Mx["Lowerleg." + s] @ r6["feet"][s] for s in "LR"}
    return low, feet


LEGK = {"L": "Left Leg", "R": "Right Leg"}


def _leg_low(low, s):
    return min(low[LEGK[s]], low[LEGK[s] + " Lo"])


class _Solve:
    """Everything per target frame for one clip playback (root at 0, armature space studs)."""

    def __init__(self, arm, clip_id, nfr, speed=1.0, offset=0.0, loop=True, mirror=False, opt=None, t_range=None):
        self.r6 = r6 = _r6(arm)
        self.s = arm.scale[0]
        cl = _clip(clip_id)
        opt = dict(opt or {})
        t0, t1 = t_range if t_range else (0.0, cl["dur"])
        span = max(1e-3, t1 - t0)
        if opt.get("stand"):
            opt.setdefault("leg_spread", 0.35)
            opt.setdefault("arm_spread", 0.6)
            opt.setdefault("elbow_mix", 0.55)      # bent-elbow gestures: rigid arm follows the upper arm more
        bias = {}
        if opt.get("stand"):                       # straighten idle legs: remove the clip's mean leg pitch
            acc = {"legL": [], "legR": []}
            pv = None
            for j in range(0, int(span * 15) + 1):
                rec = _sample(cl, t0 + min(span, j / 15.0), False)
                if mirror:
                    rec = _mirror_rec(rec)
                _, _, pv = _solve_frame(rec, r6, opt, pv)
                acc["legL"].append(pv["legL"][1]); acc["legR"].append(pv["legR"][1])
            bias = {k: sum(v) / len(v) for k, v in acc.items()}
        self.q, self.Mx, self.low, self.feet, self.zr, self.yaw, self.ph, self.fc, self.clr = [], [], [], [], [], [], [], [], []
        prev = None
        dz = opt.get("contact_dz", 0.035)
        cth = opt.get("contact", 0.06)             # source foot height (x leg length) that can count as planted
        fh, th = [], []
        for i in range(nfr):
            t = offset + i / FPS * speed
            t = (t % span) if loop else min(max(t, 0.0), span)
            rec = _sample(cl, t0 + t, False)
            if mirror:
                rec = _mirror_rec(rec)
            q, Mx, sw = _solve_frame(rec, r6, opt, prev, bias)
            prev = sw
            low, feet = _body(Mx, r6)
            self.q.append(q); self.Mx.append(Mx); self.low.append(low); self.feet.append(feet)
            self.yaw.append(rec["yaw"]); self.ph.append(rec["ph"]); self.clr.append(rec["clr"])
            fh.append((rec["fL"], rec["fR"])); th.append((sw["legL"][1], sw["legR"][1]))
        # planted = low in the source AND not swinging forward relative to the hips (stance legs sweep back)
        vth = math.radians(opt.get("swing_dps", 25.0)) / FPS
        for i in range(nfr):
            i0, i1 = max(0, i - 2), min(nfr - 1, i + 2)
            fc = {}
            for j, s_ in enumerate("LR"):
                dth = (th[i1][j] - th[i0][j]) / max(1, i1 - i0)
                fc[s_] = fh[i][j] < cth and dth < vth
            low = self.low[i]
            lowest = min(low.values())
            if opt.get("ground") == "seat":
                zr = -self._seat(self.Mx[i])
                fc = {"L": False, "R": False}
            elif fc["L"] or fc["R"]:
                zc = -min(_leg_low(low, s_) for s_ in "LR" if fc[s_])
                zr = max(zc, -lowest)
            else:
                zr = max(0.0, self.clr[i] - dz) * opt.get("hop", 1.0) * r6["hip_h"] - lowest
            self.fc.append(fc); self.zr.append(zr)
        self.n = nfr

    def trim(self, n):
        for a in ("q", "Mx", "low", "feet", "zr", "yaw", "ph", "fc", "clr"):
            setattr(self, a, getattr(self, a)[:n])
        self.n = n

    def _seat(self, Mx):
        r6 = self.r6
        vals = []
        for s, k in (("L", "Left Leg"), ("R", "Right Leg")):
            P4 = r6["P"][k][1]                                           # thigh segment of the leg block
            m = np.array(Mx["Upperleg." + s])
            vals.append(float((m[2] @ P4).min()))
        vals.append(float((np.array(Mx["Lowertorso"])[2] @ r6["P"]["TorsoLo"][1]).min()))
        return min(vals)

    def part_point(self, i, part, j):
        bone, P4 = self.r6["P"][part]
        return Matrix(self.Mx[i][bone]) @ Vector(P4[:3, j])


def _footlock(sv, heading=None, root0=(0.0, 0.0), body_thr=0.03):
    """Root xy (metres) so the planted contact never slides. Stance = the foot the SOURCE has planted (R6 legs are rigid,
    so their own heights can't tell stance from swing); a newly landing foot takes over the lock. With no foot planted
    but the body on the floor (falls), the lowest body point is locked as a material point; in flight the last stance
    velocity carries on. heading(i, root) -> object rotz (rad) for world-space locking (None = char space)."""
    s = sv.s
    xy, rz, stance = [], [], []
    cur = None
    lock = None
    vel = Vector((0.0, 0.0))
    root = Vector(root0)
    hist = []
    prev_fc = {"L": False, "R": False}
    for i in range(sv.n):
        h = heading(i, root) if heading else 0.0
        Rz = Matrix.Rotation(h, 2)
        fc = sv.fc[i]

        def cpt(c):
            if c in ("L", "R"):
                return Vector(sv.feet[i][c].xy)
            return sv.part_point(i, c[0], c[1]).xy
        new = None
        if fc["L"] or fc["R"]:
            landed = [c for c in "LR" if fc[c] and not prev_fc[c]]
            if cur not in ("L", "R") or not fc[cur]:
                new = landed[0] if landed else ("L" if fc["L"] and (not fc["R"] or sv.feet[i]["L"].z <= sv.feet[i]["R"].z) else "R")
            elif landed and landed[0] != cur:
                new = landed[0]
        elif sv.clr[i] < body_thr and not sv.ph[i] > 0.75:
            # body on the floor: lock the lowest point of the lowest part
            part = min(sv.low[i], key=sv.low[i].get)
            if not (isinstance(cur, tuple) and cur[0] == part):
                bone, P4 = sv.r6["P"][part]
                zz = np.array(sv.Mx[i][bone])[2] @ P4
                new = (part, int(np.argmin(zz)))
        else:
            cur = None
        if new is not None:
            cur = new
            lock = root + Rz @ (cpt(cur) * s)
        if cur is not None:
            root = lock - Rz @ (cpt(cur) * s)
        else:
            root = root + vel
        if len(xy):
            v = root - Vector(xy[-1])
            if cur is not None:
                hist.append(v)
                hist = hist[-10:]
                vel = sum(hist, Vector((0, 0))) / len(hist)
        prev_fc = dict(fc)
        xy.append(tuple(root)); rz.append(h); stance.append(cur if not isinstance(cur, tuple) else "B")
    return xy, rz, stance


# =====================================================================================  key writing
def _fc(idb, path, index, group=None):
    for fc in bd.FC(idb):
        if fc.data_path == path and fc.array_index == index:
            return fc
    return None


def _ensure_fc(obj, path, index, group, insert):
    fc = _fc(obj, path, index)
    if fc is None:
        insert()
        fc = _fc(obj, path, index)
    return fc


def _write(fc, frames, values, f0, f1, interp='BEZIER'):
    old = [(k.co.x, k.co.y, k.interpolation) for k in fc.keyframe_points if not (f0 - 0.01 <= k.co.x <= f1 + 0.01)]
    new = [(float(f), float(v), interp) for f, v in zip(frames, values)]
    allk = sorted(old + new, key=lambda k: k[0])
    fc.keyframe_points.clear()
    fc.keyframe_points.add(len(allk))
    co = []
    for k in allk:
        co += [k[0], k[1]]
    fc.keyframe_points.foreach_set("co", co)
    for kp, k in zip(fc.keyframe_points, allk):
        kp.interpolation = k[2]
        kp.handle_left_type = kp.handle_right_type = 'AUTO_CLAMPED'
    fc.update()


def _eval(fc, f, dflt):
    return fc.evaluate(f) if fc is not None and len(fc.keyframe_points) else dflt


def _has_keys_before(arm, f):
    for fc in bd.FC(arm):
        if fc.data_path.startswith('pose.bones["') and any(k.co.x < f - 0.01 for k in fc.keyframe_points):
            return True
    return False


def _bake(arm, f0, sv, blend_in, key_step, root_xy=None, root_rz=None, obj_base=None, master_xy=None, extra_rot=None):
    """write bone eulers (XYZ), Master location and (optionally) object x/y/rotz keys for frames f0..f0+n-1."""
    n = sv.n
    f1 = f0 + n - 1
    idx = list(range(0, n, key_step))
    if idx[-1] != n - 1:
        idx.append(n - 1)
    frames = [f0 + i for i in idx]
    do_blend = blend_in > 0 and _has_keys_before(arm, f0)
    pbs = arm.pose.bones
    s = sv.s
    # previous pose (for the blend)
    prevq = {}
    for b in BONES + LIMBS2:
        e = [_eval(_fc(arm, 'pose.bones["%s"].rotation_euler' % b, i), f0, pbs[b].rotation_euler[i]) for i in range(3)]
        prevq[b] = Euler(e, 'XYZ').to_quaternion()
    mloc_prev = Vector([_eval(_fc(arm, 'pose.bones["Master"].location', i), f0, 0.0) for i in range(3)])
    Rm = _R6["R"]["Master"]
    for b in BONES + LIMBS2:
        pbs[b].rotation_mode = 'XYZ'
        vals = [[], [], []]
        comp = Euler((0, 0, 0), 'XYZ')
        first = True
        for i in idx:
            q = sv.q[i][b]
            if extra_rot and b in extra_rot:
                q = q @ extra_rot[b](i)
            if do_blend and i < blend_in:
                w = (i / blend_in)
                w = w * w * (3 - 2 * w)
                q = prevq[b].slerp(q, w) if prevq[b].dot(q) >= 0 else prevq[b].slerp(-q, w)
            e = q.to_euler('XYZ', comp) if not first else q.to_euler('XYZ', Euler(pbs[b].rotation_euler))
            first = False
            comp = e
            for c in range(3):
                vals[c].append(e[c])
        for c in range(3):
            fc = _ensure_fc(arm, 'pose.bones["%s"].rotation_euler' % b, c, b,
                            lambda: pbs[b].keyframe_insert("rotation_euler", index=c, frame=f0))
            _write(fc, frames, vals[c], f0, f1)
    # Master: z bob (+ optional xy sway), in armature space studs -> Master local
    mv = [[], [], []]
    for i in idx:
        v = Vector((0.0, 0.0, sv.zr[i]))
        if master_xy is not None:
            v.x, v.y = master_xy[i]
        loc = Rm.inverted() @ v
        if do_blend and i < blend_in:
            w = i / blend_in; w = w * w * (3 - 2 * w)
            loc = mloc_prev.lerp(loc, w)
        for c in range(3):
            mv[c].append(loc[c])
    pbm = pbs["Master"]
    for c in range(3):
        fc = _ensure_fc(arm, 'pose.bones["Master"].location', c, "Master",
                        lambda: pbm.keyframe_insert("location", index=c, frame=f0))
        _write(fc, frames, mv[c], f0, f1)
    # object travel
    if root_xy is not None:
        for c in range(2):
            fc = _ensure_fc(arm, "location", c, None, lambda: arm.keyframe_insert("location", index=c, frame=f0))
            _write(fc, frames, [root_xy[i][c] for i in idx], f0, f1, 'LINEAR')
        if obj_base is not None:
            fc = _ensure_fc(arm, "location", 2, None, lambda: arm.keyframe_insert("location", index=2, frame=f0))
            _write(fc, frames, [obj_base[i] for i in idx], f0, f1, 'LINEAR')
    if root_rz is not None:
        fc = _ensure_fc(arm, "rotation_euler", 2, None, lambda: arm.keyframe_insert("rotation_euler", index=2, frame=f0))
        _write(fc, frames, [root_rz[i] for i in idx], f0, f1, 'LINEAR')
    return f1


# =====================================================================================  public: apply / locomote
_RESOLVED = {}
_STYLE = ("lean", "head", "arm_gain", "arm_pitch", "hop", "torso")     # clip-independent options kept on a stand-in


def resolve_action(name):
    """The spec used for a short name: its own clip if the file is there, else an equivalent clip from another
    source (FALLBACK), else a procedural stand-in (PROC). None for names that are not in ACTIONS (raw clip ids)."""
    if name not in ACTIONS:
        return None
    if name in _RESOLVED:
        return dict(_RESOLVED[name])
    spec = None
    for alt in [name] + list(FALLBACK.get(name, ())):
        an, extra = (alt, {}) if isinstance(alt, str) else alt
        s = dict(ACTIONS[an]); s.update(extra)
        if _have(s["clip"]):
            spec = s
            break
    if spec is None:
        kind, extra = _PROC_OF.get(name, (_guess_kind(name), {}))
        spec = dict(PROC[kind])
        spec.update({k: v for k, v in ACTIONS[name].items() if k in _STYLE})
        spec.update(extra)
    if spec["clip"] != ACTIONS[name]["clip"]:
        print("[mocap] '%s': %s not available -> %s" % (name, ACTIONS[name]["clip"], spec["clip"]))
    _RESOLVED[name] = spec
    return dict(spec)


def _raw_fallback(cid):
    """a raw clip id whose source file is missing -> the stand-in of the action using it, else a procedural clip.
    Unknown ids or a wrong clip name in an existing file still raise KeyError later (as before)."""
    src = cid.split("/")[0]
    if src == "PROC" or src not in SOURCES:
        return cid
    _load_key(src)
    if src in _SRC_OK:
        return cid
    for name, spec in ACTIONS.items():
        if spec["clip"] == cid:
            return resolve_action(name)["clip"]
    return "PROC/" + _guess_kind(cid)


def _resolve(clip, kw):
    """short name -> (clip_id, merged options)."""
    spec = resolve_action(clip)
    if spec is None:
        return _raw_fallback(clip), dict(kw)
    o = dict(spec)
    cid = o.pop("clip")
    o.update({k: v for k, v in kw.items() if v is not None})
    return cid, o


def apply_clip(arm, clip, f_start, f_end=None, speed=None, loop=None, root_motion="inplace", blend_in=6, mirror=None,
               offset=None, key_step=None, **opts):
    """Retarget + bake a clip (short name from ACTIONS or raw id from list_clips()) onto an R6 rig.
    root_motion: "inplace" (object untouched, travel removed, bob/sway on the Master bone) or
                 "use" (foot-locked travel + source heading baked onto the object's x/y/rotz from its pose at f_start).
    opts: torso (0..1 chest bend kept, default .85), head, arm_gain, leg_gain, arm_out (deg), lean (deg), hop,
          legs ("ankle"|"knee"), ground ("feet"|"seat": origin = seat top), t_range=(t0,t1) seconds of the source.
    Returns dict(f_end, travel_m, clip, speed)."""
    cid, o = _resolve(clip, dict(speed=speed, loop=loop, mirror=mirror, offset=offset, **opts))
    cl = _clip(cid)
    t_range = o.pop("t_range", None)
    span = (t_range[1] - t_range[0]) if t_range else cl["dur"]
    sp = o.pop("speed", 1.0) or 1.0
    lp = o.pop("loop", None)
    if lp is None:
        lp = cl["loop_ok"]
    mr = bool(o.pop("mirror", False))
    of = o.pop("offset", 0.0) or 0.0
    if f_end is None:
        f_end = f_start + max(1, int(round(span / sp * FPS))) - 1
    n = f_end - f_start + 1
    sv = _Solve(arm, cid, n, sp, of, lp, mr, o, t_range)
    if key_step is None:                       # fast contacts (flight phases) need every frame
        key_step = 1 if (max(sv.clr) > 0.06 or root_motion == "use") else 2
    s = sv.s
    xy, _, st = _footlock(sv)
    travel = Vector(xy[-1]) - Vector(xy[0])
    if root_motion == "use":
        rz0 = _eval(_fc(arm, "rotation_euler", 2), f_start, arm.rotation_euler[2])
        L0 = Vector([_eval(_fc(arm, "location", i), f_start, arm.location[i]) for i in range(3)])
        # rotate the char-space travel by the object's heading (+ source heading change)
        yaws = [y for y in sv.yaw]
        rz = [rz0 + (y - yaws[0]) for y in yaws]
        # re-run the foot lock with the changing heading (world space)
        wxy, wrz, st = _footlock(sv, heading=lambda i, r: rz[i], root0=tuple(L0.xy))
        _bake(arm, f_start, sv, blend_in, key_step, root_xy=wxy, root_rz=wrz)
        travel = Vector(wxy[-1]) - Vector(wxy[0])
    else:
        # remove the travel; keep sway/surge in the Master bone (char space, studs)
        nn = len(xy)
        X = [Vector(p) - Vector(xy[0]) for p in xy]
        if any(c is None for c in st) and any(c is not None for c in st):
            # airborne clips (jumps): cancel drift only while in the air -> planted feet never move, lands on its spot
            corr = [None] * nn
            cur = Vector((0.0, 0.0))
            i = 0
            while i < nn:
                if st[i] is None:
                    j = i
                    while j < nn and st[j] is None:
                        j += 1
                    tgt = X[j] if j < nn else X[nn - 1]
                    for k in range(i, j):
                        corr[k] = cur.lerp(tgt, (k - i + 1) / (j - i + 1))
                    cur = tgt.copy()
                    i = j
                else:
                    corr[i] = cur.copy()
                    i += 1
            R = [X[i] - corr[i] for i in range(nn)]
        else:
            v = X[-1] / max(1, nn - 1)              # walking in place: plain detrend (treadmill)
            R = [X[i] - v * i for i in range(nn)]
        mxy = [(r.x / s, r.y / s) for r in R]
        # centre the sway so the character stays on its spot
        cx = sum(m[0] for m in mxy) / nn; cy = sum(m[1] for m in mxy) / nn
        mxy = [(m[0] - cx, m[1] - cy) for m in mxy]
        _bake(arm, f_start, sv, blend_in, key_step, master_xy=mxy)
    return dict(f_end=f_end, travel_m=travel.length, clip=cid, speed=sp, stance=st,
                planted=(root_motion == "use" or travel.length < 0.05))


def stride(clip, height_m=1.3, arm=None, **opts):
    """(stride per cycle m, natural speed m/s, cycle s) for a locomotion clip on a character of height_m (speed 1)."""
    cid, o = _resolve(clip, opts)
    cl = _clip(cid)
    sp = o.pop("speed", 1.0) or 1.0
    o.pop("loop", None); o.pop("mirror", None); o.pop("offset", None)
    t_range = o.pop("t_range", None)
    if arm is None:
        arm = _any_r6()
    cyc = ((t_range[1] - t_range[0]) if t_range else cl["dur"]) / sp
    n = int(round(cyc * 3 * FPS)) + 1
    sv = _Solve(arm, cid, n, sp, 0.0, True, False, o, t_range)
    sv.s = height_m / 5.2
    xy, _, _ = _footlock(sv)
    i1 = int(round(cyc * FPS))
    d = (Vector(xy[-1]) - Vector(xy[i1])).length / 2.0     # skip the first cycle (lock settles)
    return d, d / cyc, cyc


def _any_r6():
    for o in bpy.data.objects:
        if o.type == 'ARMATURE' and o.data.bones.get("Upperarm.L") and o.data.bones.get("Master"):
            return o
    # no rig in the scene yet: build a hidden probe rig once (only used to measure stride lengths)
    c = bd.coll("_mocap_probe")
    a = bd.spawn_char("_MocapProbe", c, 1.3)
    bpy.context.view_layer.update()
    _r6(a)                                  # cache the R6 body measurements while the probe is still visible
    for o in [a] + list(a.children_recursive):
        o.hide_render = True; o.hide_viewport = True
    return a


def _path_tools(pts):
    P = [Vector((p[0], p[1], p[2] if len(p) > 2 else 0.0)) for p in pts]
    cum = [0.0]
    for a, b in zip(P, P[1:]):
        cum.append(cum[-1] + (b.xy - a.xy).length)
    Ltot = cum[-1]

    def at(sx):
        sx = min(max(sx, 0.0), Ltot)
        for j in range(len(P) - 1):
            if cum[j + 1] >= sx:
                seg = max(1e-9, cum[j + 1] - cum[j])
                return P[j].lerp(P[j + 1], (sx - cum[j]) / seg)
        return P[-1].copy()

    def proj(xy, s_hint):
        best = (1e9, s_hint)
        for j in range(len(P) - 1):
            a, b = P[j].xy, P[j + 1].xy
            ab = b - a
            L2 = max(1e-12, ab.length_squared)
            t = max(0.0, min(1.0, (Vector(xy) - a).dot(ab) / L2))
            q = a + ab * t
            d = (Vector(xy) - q).length
            sx = cum[j] + t * ab.length
            if d < best[0] - 1e-9 and sx >= s_hint - 1.0:
                best = (d, sx)
        return best[1]
    return at, proj, Ltot


def locomote(arm, path_points, f0, speed_mps=None, clip="walk", blend_in=6, key_step=1, look_ahead=None, max_turn_dps=240.0,
             end_clip=None, end_frames=0, **opts):
    """Walk/run an R6 rig along a polyline [(x,y[,z]), ...] starting at frame f0.
    Playback speed is scaled so the foot-locked travel matches speed_mps (clamped 0.6..1.7x of the clip's natural
    speed; None = natural). Facing follows the path (pure-pursuit look-ahead, turn-rate limited); the stance foot is
    locked in world space, so feet never slide. z of the object follows the path points' z (ground height).
    end_clip: optional short name played in place after arrival for end_frames (e.g. "idle").
    Returns dict(f_end (arrival frame), speed_scale, natural_mps, length_m)."""
    cid, o = _resolve(clip, opts)
    cl = _clip(cid)
    t_range = o.pop("t_range", None)
    sp0 = o.pop("speed", 1.0) or 1.0
    o.pop("loop", None); mr = bool(o.pop("mirror", False)); of = o.pop("offset", 0.0) or 0.0
    h = arm.scale[0] * 5.2
    st, v_nat, cyc = stride(clip, h, arm, **opts)     # at the clip's own playback speed sp0
    k = 1.0 if not speed_mps else speed_mps / max(1e-6, v_nat)
    if k < 0.5 or k > 2.5:
        print("[mocap] locomote: %s natural %.2f m/s, asked %.2f -> playback clamped" % (clip, v_nat, speed_mps))
    k = min(2.5, max(0.5, k))
    sp = sp0 * k
    at, proj, Ltot = _path_tools(path_points)
    v = v_nat * k
    n = int((Ltot / max(0.05, v)) * FPS * 1.35) + 30
    span = ((t_range[1] - t_range[0]) if t_range else cl["dur"]) / sp
    if not cl["loop_ok"] and n / FPS > span:
        print("[mocap] locomote: %s is not a loop (%.1f s); it wraps with a pop on this %.1f s path" % (clip, span, n / FPS / 1.35))
    sv = _Solve(arm, cid, n, sp, of, True, mr, o, t_range)
    s = sv.s
    la = look_ahead or max(0.6, 1.2 * st)
    p0 = at(0.0)
    p1 = at(min(Ltot, 0.3))
    rz0 = math.atan2(-(p1.x - p0.x), (p1.y - p0.y))
    state = dict(s=0.0, rz=rz0)
    maxd = math.radians(max_turn_dps) / FPS

    end_dir = (at(Ltot) - at(max(0.0, Ltot - 0.3))).xy
    end_dir = end_dir.normalized() if end_dir.length > 1e-6 else Vector((-math.sin(rz0), math.cos(rz0)))

    def heading(i, root):
        state["s"] = max(state["s"], proj(root, state["s"]))
        sa = state["s"] + la
        tgt = at(sa).xy if sa <= Ltot else at(Ltot).xy + end_dir * (sa - Ltot)
        d = tgt - Vector(root)
        if d.length > 1e-4:
            want = math.atan2(-d.x, d.y)
            dd = (want - state["rz"] + math.pi) % (2 * math.pi) - math.pi
            state["rz"] += max(-maxd, min(maxd, dd))
        return state["rz"]

    xy, rz, stance = _footlock(sv, heading=heading, root0=tuple(p0.xy))
    stance = stance
    # arrival: first frame whose projection reaches the end
    end = n - 1
    sacc = 0.0
    for i in range(n):
        sacc = max(sacc, proj(xy[i], sacc))
        if sacc >= Ltot - 0.02 or (Vector(xy[i]) - at(Ltot).xy).length < 0.05:
            end = i; break
    # trim to the arrival frame
    sv.trim(end + 1)
    xy, rz, stance = xy[:end + 1], rz[:end + 1], stance[:end + 1]
    zb = []
    sacc = 0.0
    for i in range(sv.n):
        sacc = max(sacc, proj(xy[i], sacc))
        zb.append(at(sacc).z)
    _bake(arm, f0, sv, blend_in, key_step, root_xy=xy, root_rz=rz, obj_base=zb)
    f_end = f0 + sv.n - 1
    if end_clip and end_frames > 0:
        apply_clip(arm, end_clip, f_end + 1, f_end + end_frames, blend_in=10)
    return dict(f_end=f_end, speed_scale=k, natural_mps=v_nat, length_m=Ltot, stride_m=st, stance=stance)


# =====================================================================================  procedural overlays
def layer(arm, f0, f1, bones, ease=8, mode="add", key_step=2, osc=None):
    """Blend an extra pose onto already-baked bone keys between f0..f1 (eased in/out over `ease` frames).
    bones: {bone: (x, y, z) degrees}. mode "add": local rotation offset; "set": blend toward the absolute pose.
    osc: optional {bone: ((ax, ay, az) deg amplitude, period_frames, phase)} added on top (e.g. waving)."""
    frames = list(range(f0, f1 + 1, key_step))
    if frames[-1] != f1:
        frames.append(f1)
    allb = set(bones) | set(osc or {})
    for b in allb:
        pb = arm.pose.bones[b]
        fcs = [_ensure_fc(arm, 'pose.bones["%s"].rotation_euler' % b, c, b, lambda: pb.keyframe_insert("rotation_euler", index=c, frame=f0)) for c in range(3)]
        vals = [[], [], []]
        comp = None
        for f in frames:
            w = 1.0
            if ease > 0:
                w = min(1.0, (f - f0) / ease, (f1 - f) / ease)
                w = max(0.0, w); w = w * w * (3 - 2 * w)
            base = Euler([_eval(fcs[c], f, pb.rotation_euler[c]) for c in range(3)], 'XYZ')
            qb = base.to_quaternion()
            off = Vector(bones.get(b, (0, 0, 0)))
            if osc and b in osc:
                amp, per, ph = osc[b]
                sn = math.sin(2 * math.pi * (f - f0) / per + ph)
                off = off + Vector(amp) * sn
            qo = Euler([math.radians(x) for x in off], 'XYZ').to_quaternion()
            if mode == "set":
                tgt = qo
                if osc and b in osc and b not in bones:
                    tgt = qb @ qo
                q = qb.slerp(tgt, w)
            else:
                q = qb @ Quaternion().slerp(qo, w)
            e = q.to_euler('XYZ', comp or base)
            comp = e
            for c in range(3):
                vals[c].append(e[c])
        for c in range(3):
            _write(fcs[c], frames, vals[c], f0, f1)


def wave(arm, f0, f1, side="R", per=32):
    """raise one arm beside the head and wave side to side, over whatever clip is baked there.
    (Euler notes for the R6 Upperarm: X+ = swing forward/up; with the arm UP, Z+ moves the R hand outward, Z- the L hand.)"""
    sg = 1 if side == "R" else -1
    b = "Upperarm." + side
    layer(arm, f0, f1, {b: (165, 0, sg * 22), "Lowerarm." + side: (15, 0, 0)}, ease=10, mode="set", osc={b: ((0, 0, sg * 20), per, 0.0)})
    layer(arm, f0, f1, {"Head": (0, 0, sg * -5)}, ease=12)


def cheer_arms(arm, f0, f1, per=32, ease=8):
    """both arms up in a V, pumping (layer over idle / talk / jump)."""
    layer(arm, f0, f1, {"Upperarm.L": (158, 0, -28), "Upperarm.R": (158, 0, 28), "Lowerarm.L": (8, 0, 0), "Lowerarm.R": (8, 0, 0)},
          ease=ease, mode="set",
          osc={"Upperarm.L": ((14, 0, -6), per, 0.0), "Upperarm.R": ((14, 0, 6), per, 0.0)})
    layer(arm, f0, f1, {"Head": (8, 0, 0)}, ease=ease, osc={"Head": ((5, 0, 0), per, 0.6)})


def clap(arm, f0, f1, per=26):
    """both arms forward, swinging in to meet in front of the chest (Euler Y = swing toward the midline)."""
    layer(arm, f0, f1, {"Upperarm.L": (80, 20, 0), "Upperarm.R": (80, -20, 0), "Lowerarm.L": (20, 0, 0), "Lowerarm.R": (20, 0, 0)},
          ease=8, mode="set",
          osc={"Upperarm.L": ((0, 10, 0), per, 0.0), "Upperarm.R": ((0, -10, 0), per, 0.0)})


def blow_candle(arm, f0, f1):
    """lean in over a cake and blow (upper body forward, hands back a little, head forward)."""
    layer(arm, f0, f1, {"Lowertorso": (-10, 0, 0), "Uppertorso": (-14, 0, 0), "Head": (-12, 0, 0),
                        "Upperarm.L": (-16, 0, 6), "Upperarm.R": (-16, 0, -6)}, ease=14)


def cheer(arm, f0, f1, jump=True, offset=0.0, **opts):
    """jump for joy: real mocap jumps (KayKit Jump_Full_Short, looped) or a bouncy idle, with pumping arms up."""
    info = apply_clip(arm, "jump" if jump else "yes", f0, f1, offset=offset, loop=True, **opts)
    cheer_arms(arm, f0, f1, ease=12)
    return info


# =====================================================================================  story library (short names)
ACTIONS = {
    # ---- idles (pass offset=random seconds to desync crowds)
    "idle": dict(clip="UAL1/Idle_Loop", stand=1),
    "idle2": dict(clip="KK_General/Idle_A", stand=1),
    "idle3": dict(clip="KK_General/Idle_B", stand=1),
    "idle_wait": dict(clip="CMU_137_15/CMU_137_15", t_range=(0.6, 44.5), stand=1),        # 44 s of fidgety waiting (CMU)
    "idle_folded": dict(clip="UAL2/Idle_FoldArms_Loop", stand=1),
    "idle_phone": dict(clip="UAL2/Idle_TalkingPhone_Loop", stand=1),
    "idle_lantern": dict(clip="UAL2/Idle_Lantern_Loop", stand=1),                         # one arm holds a light up
    "look_around": dict(clip="MX_LookAround/MX_LookAround", stand=1),
    "scared": dict(clip="MX_Terrified/MX_Terrified", stand=1),
    # ---- talk / gesture
    "talk": dict(clip="UAL1/Idle_Talking_Loop", stand=1),
    "talk_phone": dict(clip="UAL2/Idle_TalkingPhone_Loop", stand=1),
    "yes": dict(clip="UAL2/Yes", stand=1),
    "no": dict(clip="UAL2/Idle_No_Loop", stand=1),
    "call": dict(clip="UAL2/Idle_Rail_Call", stand=1),
    "interact": dict(clip="UAL1/Interact", stand=1),
    "pickup": dict(clip="KK_General/PickUp", loop=False),
    "use_item": dict(clip="KK_General/Use_Item", stand=1),
    "throw": dict(clip="UAL2/OverhandThrow", loop=False),
    "dance": dict(clip="UAL1/Dance_Loop"),
    "jump": dict(clip="KK_MoveBasic/Jump_Full_Short"),          # in place jump (takeoff, air, land) - loops
    # ---- sitting (place the character origin ON the seat top, facing away from the backrest)
    "sit": dict(clip="UAL1/Sitting_Idle_Loop", legs="knee", ground="seat"),
    "sit_talk": dict(clip="UAL1/Sitting_Talking_Loop", legs="knee", ground="seat"),
    # ---- locomotion (use locomote(); natural speeds for a 1.3 m kid in stride())
    "walk": dict(clip="UAL1/Walk_Loop", speed=1.6, arm_spread=0.6),
    "walk2": dict(clip="KK_MoveBasic/Walking_A", speed=1.2, arm_spread=0.45),
    "walk_cmu": dict(clip="CMU_91_32/CMU_91_32", t_range=(3.6, 13.0), speed=2.0, arm_spread=0.6),  # 4.7 s of real walking (CMU), not a loop
    "walk_formal": dict(clip="UAL1/Walk_Formal_Loop", speed=1.5, arm_spread=0.6),
    "walk_carry": dict(clip="UAL2/Walk_Carry_Loop", speed=1.4),  # both hands forward holding something
    "walk_sad": dict(clip="UAL1/Walk_Loop", speed=0.8, arm_gain=0.4, arm_spread=0.5, lean=6, head=0.6),
    "sneak": dict(clip="KK_MoveAdv/Sneaking"),
    "jog": dict(clip="UAL1/Jog_Fwd_Loop", arm_spread=0.6),
    "run": dict(clip="KK_MoveBasic/Running_A", arm_spread=0.5),
    "run_scared": dict(clip="KK_MoveBasic/Running_A", arm_spread=0.6, arm_pitch=55, arm_gain=0.75, lean=4),
    "sprint": dict(clip="UAL1/Sprint_Loop", arm_spread=0.5),
    "walk_back": dict(clip="KK_MoveAdv/Walking_Backwards"),
    # ---- falls / hits (one-shots)
    "fall": dict(clip="UAL1/Death01", loop=False),
    "fall2": dict(clip="KK_General/Death_A", loop=False),
    "hit": dict(clip="UAL2/Hit_Knockback", loop=False),
    "getup": dict(clip="UAL2/LayToIdle", loop=False),
}

# missing source file -> try these other short names in order (name, or (name, extra options))
FALLBACK = {
    "idle": ["idle2", "idle_wait"], "idle2": ["idle", "idle3"], "idle3": ["idle2", "idle"],
    "idle_wait": ["idle", "idle2"], "idle_folded": ["idle", "idle2"], "idle_lantern": ["idle", "idle2"],
    "idle_phone": ["talk_phone", "talk"], "talk_phone": ["idle_phone", "talk"], "call": ["talk"],
    "look_around": [], "scared": [], "talk": [], "yes": [], "no": [],
    "interact": ["use_item", "pickup"], "pickup": ["interact"], "use_item": ["interact"], "throw": ["interact", "use_item"],
    "sit_talk": ["sit"],
    "walk": ["walk2", "walk_formal"], "walk2": ["walk", "walk_formal"], "walk_cmu": ["walk", "walk2"],
    "walk_formal": ["walk", "walk2"],
    "walk_carry": [("walk", dict(arm_pitch=50, arm_gain=0.3)), ("walk2", dict(arm_pitch=50, arm_gain=0.3))],
    "walk_sad": [("walk2", dict(speed=0.6, arm_gain=0.4, lean=6, head=0.6))],
    "sneak": [("walk", dict(speed=0.9, lean=12)), ("walk2", dict(speed=0.7, lean=12))],
    "jog": ["run", "sprint"], "run": ["jog", "sprint"], "sprint": ["run", "jog"],
    "run_scared": [("jog", dict(arm_pitch=55, arm_gain=0.75, lean=4)), ("sprint", dict(arm_pitch=55, arm_gain=0.75, lean=4))],
    "fall": ["fall2"], "fall2": ["fall"],
}

# last resort: procedural clips (no file needed)
PROC = {
    "idle": dict(clip="PROC/idle", stand=1), "talk": dict(clip="PROC/talk", stand=1),
    "nod": dict(clip="PROC/nod", stand=1), "shake": dict(clip="PROC/shake", stand=1),
    "look": dict(clip="PROC/look", stand=1), "scared": dict(clip="PROC/scared", stand=1),
    "dance": dict(clip="PROC/dance"), "reach": dict(clip="PROC/reach", stand=1, loop=False),
    "bow": dict(clip="PROC/bow", loop=False), "jump": dict(clip="PROC/jump"),
    "sit": dict(clip="PROC/sit", legs="knee", ground="seat"),
    "walk": dict(clip="PROC/walk", speed=1.3, arm_spread=0.6), "run": dict(clip="PROC/run", speed=1.15, arm_spread=0.5),
    "fall": dict(clip="PROC/fall", loop=False), "hit": dict(clip="PROC/hit", loop=False),
    "getup": dict(clip="PROC/getup", loop=False),
}
_PROC_OF = {   # short name -> (procedural kind, extra options)
    "idle_phone": ("talk", {}), "talk_phone": ("talk", {}), "call": ("talk", {}), "look_around": ("look", {}),
    "yes": ("nod", {}), "no": ("shake", {}), "interact": ("reach", {}), "use_item": ("reach", {}), "throw": ("reach", {}),
    "pickup": ("bow", {}), "walk_sad": ("walk", dict(speed=0.7)), "sneak": ("walk", dict(speed=0.6, lean=12)),
    "walk_back": ("walk", {}), "walk_cmu": ("walk", {}), "walk_formal": ("walk", {}), "walk_carry": ("walk", {}),
    "idle_wait": ("idle", {}), "idle_folded": ("idle", {}), "idle_lantern": ("idle", {}),
}
