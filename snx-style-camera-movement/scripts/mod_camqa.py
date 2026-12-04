# mod_camqa.py — automatic CAMERA QA: run it on every shot before it renders.
#
#   issues, summary = check_camera(cam, f0, f1, subjects=None, step=1, min_clear=0.25)
#   issues, summary = auto_fix_clearance(cam, f0, f1, min_clear=0.3)
#   report_md((issues, summary), path)            # or report_md(issues, path, summary)
#   results = check_shots(report="qa.md")          # every marker-bound camera over its own frame range
#
# Geometry checks (evaluated depsgraph, world space, every visible mesh incl. armature-deformed and
# bone-parented character parts and collection / geometry-nodes instances):
#   too_close      camera point nearer than min_clear to any surface                  (error)
#   inside         camera point inside a closed mesh (ray parity, 3 rays majority)     (error)
#   inside?        same test on an open mesh, all 5 rays odd                           (warn)
#   near_clip      the near-clip rectangle (clip_start) cuts triangles                (error)
#   foreground     geometry within fg_dist (0.15 m) of the lens inside the frustum     (warn, value = screen coverage)
#   pass_through   the camera path between two frames crosses a surface               (error)
#   subject_offscreen / subject_unsafe   required subject off screen / outside safe area (error)
#   subject_blocked (>=3 of 5 rays) / subject_partly_blocked (1-2 rays)  -> reports the blocker (error / warn)
# Motion checks (every frame, cheap F-curve evaluation when the camera has no parent/constraints/drivers):
#   pop (ang. speed > max_ang deg/s or jump > max_jump m, not at a marker/cut)        (error)
#   flip (Euler channel jumps > 180 deg in one frame, up-vector reversal, or a key interval that spins the
#         long way round, e.g. 179 -> -179 interpolated through 358 deg)              (error)
#   roll (|roll| > max_roll)  jitter (back-and-forth shake)  zoom_pop (lens jump)       (warn)
#
# Speed: static objects get one cached BVH (built lazily, only when the camera comes near them); animated
# objects only refresh their AABB per frame and rebuild a BVH when the camera / a subject ray needs it.
# Geometry is sampled every `coarse` frames, then refined to `step` around anything risky. fast=True
# temporarily disables Subdivision/Multires/WeightedNormal (the cage encloses the smooth surface, so the
# check is conservative) and the modifiers of ignored objects (falling snow) — restored afterwards.
import math
import os
import sys
import time
import fnmatch
import numpy as np
import bpy
from mathutils import Vector, Matrix, Euler, Quaternion
from mathutils.bvhtree import BVHTree
from bpy_extras.object_utils import world_to_camera_view


def _snx_scripts():
    """folder with the snx-style scripts (bd.py, snx_config.py): this folder, the current folder,
    or the snx-style skill next to this one. Camera QA itself needs neither; only the report path uses the config."""
    here = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))
    skill = os.path.dirname(here)
    for d in (here, os.getcwd(), os.path.join(skill, "..", "snx-style", "scripts"),
              os.path.join(skill, "..", "..", "snx-style", "scripts")):
        if os.path.isfile(os.path.join(d, "bd.py")):
            return os.path.normpath(d)
    return None


def _channelbag(idblock):
    """the F-curve container of an ID's own action slot. In Blender 4.4+ an object and its data can share
    one action with two slots, and the old action.fcurves only shows the first slot."""
    ad = getattr(idblock, "animation_data", None)
    act = ad.action if ad else None
    if act is None:
        return None
    slot = getattr(ad, "action_slot", None)
    if slot is not None and len(getattr(act, "layers", ())):
        from bpy_extras import anim_utils
        return anim_utils.action_get_channelbag_for_slot(act, slot)
    return act if hasattr(act, "fcurves") else None


def _fcurves(idblock):
    """all F-curves of an ID's action (Blender 4.2 to 5.x)."""
    cb = _channelbag(idblock)
    return list(cb.fcurves) if cb is not None else []


SAFE = (0.08, 0.92, 0.12, 0.88)          # x0, x1, y0, y1 in normalized frame coords (0,0 = bottom-left)
IGNORE = ("SnowFall*",)                  # name patterns never treated as obstacles
GEOM = {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'}
FAST_OFF = {'SUBSURF', 'MULTIRES', 'WEIGHTED_NORMAL'}
DEFAULTS = dict(coarse=2, fg_dist=0.15, safe=SAFE, max_ang=900.0, max_jump=1.5, max_roll=25.0, cuts=(),
                only_active=True, ignore=IGNORE, min_size=0.04, fast=True, verbose=True, risk=None,
                jitter_deg=1.0, jitter_m=0.04, zoom_pop=0.10, spin_slack=150.0)
SEV = {'too_close': 'error', 'inside': 'error', 'inside?': 'warn', 'near_clip': 'error', 'foreground': 'warn',
       'pass_through': 'error', 'subject_offscreen': 'error', 'subject_unsafe': 'error',
       'subject_blocked': 'error', 'subject_partly_blocked': 'warn', 'pop': 'error', 'flip': 'error',
       'roll': 'warn', 'jitter': 'warn', 'zoom_pop': 'warn'}
LOWER_IS_WORSE = {'too_close'}
FIXABLE = {'too_close', 'inside', 'near_clip', 'pass_through', 'foreground'}
_DIRS = [Vector(v).normalized() for v in ((0.3127, 0.5219, 0.7934), (-0.6421, 0.2133, 0.7363), (0.1777, -0.8611, 0.4766),
                                           (0.7071, -0.1013, -0.6997), (-0.2113, -0.3019, -0.9297))]
_GRID = [(k + 0.5) / 10.0 for k in range(10)]
_REF_ATTRS = ("object", "target", "object_from", "object_to", "texture_coords_object", "offset_object",
              "mirror_object", "start_cap", "end_cap", "auxiliary_target", "origin")
_ALWAYS_DYN = {'WAVE', 'CLOTH', 'SOFT_BODY', 'DYNAMIC_PAINT', 'OCEAN', 'FLUID', 'EXPLODE',
               'MESH_SEQUENCE_CACHE', 'PARTICLE_SYSTEM', 'COLLISION'}
_GN_TIME = {'GeometryNodeInputSceneTime', 'GeometryNodeSimulationInput', 'GeometryNodeSimulationOutput',
            'GeometryNodeInputActiveCamera', 'GeometryNodeSelfObject'}


# ============================================================== small helpers
def _obj(x):
    return bpy.data.objects[x] if isinstance(x, str) else x


def _anim(idb):
    ad = getattr(idb, "animation_data", None)
    return bool(ad and (ad.action or len(ad.drivers) or len(ad.nla_tracks)))


_FAR = np.full(3, 1e12)


def _vis_keyed(ob):
    """True when the object's render visibility is animated (hide_render / visible_camera keys)."""
    return any(fc.data_path in ("hide_render", "visible_camera") for fc in _fcurves(ob))


def _opts(**kw):
    o = dict(DEFAULTS)
    for k, v in kw.items():
        if k not in o and k != 'min_clear':
            raise TypeError("unknown option %r" % k)
        o[k] = v
    if o['risk'] is None:
        o['risk'] = max(2.0 * o['min_clear'], 0.5)
    return o


def _mesh_arrays(oe):
    """evaluated object -> (local verts float64 Nx3, triangles int32 Mx3)"""
    tmp = False
    try:
        if oe.type == 'MESH':
            me = oe.data
        else:
            me = oe.to_mesh()
            tmp = True
    except RuntimeError:
        return None, None
    if me is None:
        return None, None
    try:
        v = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", v)
        lt = me.loop_triangles
        if len(lt) == 0 and len(me.polygons) and hasattr(me, "calc_loop_triangles"):
            try:
                me.calc_loop_triangles()
                lt = me.loop_triangles
            except Exception:
                pass
        t = np.empty(len(lt) * 3, np.int32)
        lt.foreach_get("vertices", t)
    finally:
        if tmp:
            oe.to_mesh_clear()
    return v.reshape(-1, 3).astype(np.float64), t.reshape(-1, 3)


def _closed(v, t):
    """watertight test after welding coincident vertices (GLB / UV-seam splits)."""
    if v is None or t is None or len(t) == 0:
        return False
    q = np.round(v / 1e-4).astype(np.int64)
    _, inv = np.unique(q, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    tt = inv[t]
    ok = (tt[:, 0] != tt[:, 1]) & (tt[:, 1] != tt[:, 2]) & (tt[:, 0] != tt[:, 2])
    tt = tt[ok]
    if len(tt) == 0:
        return False
    e = np.concatenate([tt[:, [0, 1]], tt[:, [1, 2]], tt[:, [2, 0]]])
    e.sort(axis=1)
    key = e[:, 0].astype(np.int64) * (int(inv.max()) + 1) + e[:, 1]
    _, cnt = np.unique(key, return_counts=True)
    return bool(np.all(cnt % 2 == 0))


def _bb_world(bound_box, M):
    bb = np.array([tuple(c) for c in bound_box], np.float64)
    A = np.array(M.to_3x3())
    w = bb @ A.T + np.array(M.translation)
    return w.min(0), w.max(0)


def _aabb_dist(p, mn, mx):
    d = np.maximum(np.maximum(mn - p, p - mx), 0.0)
    return np.sqrt((d * d).sum(1))


def _seg_aabb(a, b, mn, mx, pad=0.0):
    a = np.asarray(a, np.float64)
    d = np.asarray(b, np.float64) - a
    d = np.where(np.abs(d) < 1e-12, 1e-12, d)
    inv = 1.0 / d
    t1 = (mn - pad - a) * inv
    t2 = (mx + pad - a) * inv
    tmin = np.minimum(t1, t2).max(1)
    tmax = np.maximum(t1, t2).min(1)
    return (tmax >= np.maximum(tmin, 0.0)) & (tmin <= 1.0)


def _poly_bvh(verts, polys):
    return BVHTree.FromPolygons([tuple(v) for v in verts], polys, all_triangles=False)


def _parity(b, p, d, maxd):
    n, o = 0, Vector(p)
    for _ in range(256):
        h = b.ray_cast(o, d, maxd)
        if h[0] is None:
            break
        n += 1
        o = h[0] + d * 1e-4
    return n & 1


def _render_visible(vl):
    ok = set()

    def walk(lc, parent_ok):
        if lc.exclude:
            return
        vis = parent_ok and not lc.collection.hide_render
        if vis:
            for o in lc.collection.objects:
                if not o.hide_render:
                    ok.add(o.name)
        for ch in lc.children:
            walk(ch, vis)
    walk(vl.layer_collection, True)
    return ok


# ============================================================== what moves over time?
class _Dyn:
    """xform(o): the object's world transform (or an armature's pose) can change with time.
       deform(o): its evaluated geometry can change in local space (armature, hooks, GN time, shape keys...)."""

    def __init__(self):
        self.mx, self.md = {}, {}

    def xform(self, o):
        if o is None:
            return False
        if o.name in self.mx:
            return self.mx[o.name]
        self.mx[o.name] = False
        r = (_anim(o) or len(o.constraints) > 0 or getattr(o, "rigid_body", None) is not None
             or self.xform(o.parent)
             or (o.parent is not None and o.parent_type in ('VERTEX', 'VERTEX_3') and self.deform(o.parent)))
        self.mx[o.name] = r
        return r

    def _ref_dyn(self, ref, o):
        return isinstance(ref, bpy.types.Object) and ref is not o and (self.xform(ref) or self.deform(ref))

    def _gn(self, ng, mod, o, seen):
        if ng is None or ng.name in seen:
            return False
        seen.add(ng.name)
        for n in ng.nodes:
            if n.bl_idname in _GN_TIME:
                return True
            if n.bl_idname == 'GeometryNodeGroup' and self._gn(n.node_tree, mod, o, seen):
                return True
            if n.bl_idname in ('GeometryNodeObjectInfo', 'GeometryNodeCollectionInfo'):
                s = n.inputs[0]
                if s.is_linked:                     # fed from the group input: check the modifier's values
                    for k in mod.keys():
                        v = mod[k]
                        if self._ref_dyn(v, o):
                            return True
                        if isinstance(v, bpy.types.Collection) and any(self.xform(x) or self.deform(x) for x in v.all_objects if x is not o):
                            return True
                else:
                    v = s.default_value
                    if self._ref_dyn(v, o):
                        return True
                    if isinstance(v, bpy.types.Collection) and any(self.xform(x) or self.deform(x) for x in v.all_objects if x is not o):
                        return True
        return False

    def deform(self, o):
        if o is None:
            return False
        if o.name in self.md:
            return self.md[o.name]
        self.md[o.name] = False
        d = getattr(o, "data", None)
        r = _anim(d) or _anim(getattr(d, "shape_keys", None))
        ad = o.animation_data
        if not r and ad:
            fcs = list(ad.drivers) + (_fcurves(o) if ad.action else [])
            r = any(fc.data_path.startswith(("modifiers", "data")) for fc in fcs)
        for m in getattr(o, "modifiers", []):
            if r:
                break
            if not m.show_viewport:
                continue
            if m.type in _ALWAYS_DYN:
                r = True
            elif m.type == 'NODES':
                r = self._gn(m.node_group, m, o, set())
            else:
                r = any(self._ref_dyn(getattr(m, a, None), o) for a in _REF_ATTRS)
        if not r and o.type in ('CURVE', 'FONT') and d is not None:
            r = self._ref_dyn(getattr(d, "bevel_object", None), o) or self._ref_dyn(getattr(d, "taper_object", None), o)
        self.md[o.name] = r
        return r


# ============================================================== geometry cache
class _Ent:
    __slots__ = ("name", "owner", "src", "static", "rigid", "M", "lv", "tris", "closed", "wv", "bvh")

    def __init__(self, name, owner, src, static, rigid, M, lv=None, tris=None, closed=None):
        self.name, self.owner, self.src, self.static, self.rigid, self.M = name, owner, src, static, rigid, M
        self.lv, self.tris, self.closed, self.wv, self.bvh = lv, tris, closed, None, None


class _Geo:
    def __init__(self, sc, o):
        self.sc, self.o = sc, o
        self.dg = bpy.context.evaluated_depsgraph_get()
        self.dyn = _Dyn()
        self.ents, self.dyn_idx, self.stat_idx = [], [], []
        self.dyn_inst = set()
        self.cache = {}
        self.mn = np.zeros((0, 3))
        self.mx = np.zeros((0, 3))
        self._mask = {}
        self.n_fixed = 0
        self.vis_idx = []
        self.builds = 0
        self._scan()

    def ignored(self, name):
        return any(fnmatch.fnmatchcase(name, p) for p in self.o['ignore'])

    def _add(self, e, mn, mx, lst):
        if float((mx - mn).max()) < self.o['min_size']:
            return
        lst.append((e, mn, mx))

    def _scan(self):
        vis = _render_visible(bpy.context.view_layer)
        D = self.dyn
        rows = []
        for inst in self.dg.object_instances:
            ob = inst.object
            if ob.type not in GEOM:
                continue
            orig = ob.original
            if inst.is_instance:
                par = inst.parent.original if inst.parent is not None else None
                if par is None or par.name not in vis or self.ignored(par.name) or self.ignored(orig.name):
                    continue
                if orig is not par and (orig.hide_render or not getattr(orig, "visible_camera", True)):
                    continue
                if D.xform(par) or D.deform(par) or (orig is not par and (D.xform(orig) or D.deform(orig))):
                    self.dyn_inst.add(par.name)
                    continue
                key = ("I", orig.name, ob.data.as_pointer() if ob.data is not None else 0)
                if key not in self.cache:
                    v, t = _mesh_arrays(ob)
                    self.cache[key] = (v, t, _closed(v, t))
                v, t, cl = self.cache[key]
                if v is None or len(t) == 0:
                    continue
                M = inst.matrix_world.copy()
                name = "%s>%s" % (par.name, orig.name if orig is not par else "geo")
                mn, mx = _bb_world(ob.bound_box, M)
                self._add(_Ent(name, par.name, None, True, True, M, v, t, cl), mn, mx, rows)
            else:
                if orig.name not in vis or not getattr(orig, "visible_camera", True) or self.ignored(orig.name):
                    continue
                if ob.is_instancer and not orig.show_instancer_for_render:
                    continue
                M = ob.matrix_world.copy()
                xf, df = D.xform(orig), D.deform(orig)
                mn, mx = _bb_world(ob.bound_box, M)
                self._add(_Ent(orig.name, orig.name, orig, not (xf or df), not df, M), mn, mx, rows)
        self._set_rows(rows)
        self.n_fixed = len(self.ents)
        self.vis_idx = [i for i, e in enumerate(self.ents) if e.src is not None and _vis_keyed(e.src)]

    def _set_rows(self, rows):
        self.ents = [r[0] for r in rows]
        self.mn = np.array([r[1] for r in rows], np.float64).reshape(-1, 3)
        self.mx = np.array([r[2] for r in rows], np.float64).reshape(-1, 3)
        self.dyn_idx = [i for i, e in enumerate(self.ents) if not e.static]
        self.stat_idx = [i for i, e in enumerate(self.ents) if e.static and e.src is not None]
        self._mask = {}

    def update(self):
        """call after frame_set: refresh AABBs of animated entries, invalidate their trees."""
        self.dg = bpy.context.evaluated_depsgraph_get()
        dg = self.dg
        for i in self.dyn_idx:
            e = self.ents[i]
            oe = e.src.evaluated_get(dg)
            M = oe.matrix_world.copy()
            if e.rigid and M == e.M:
                continue
            e.M, e.wv, e.bvh = M, None, None
            if not e.rigid:
                e.lv = None
            self.mn[i], self.mx[i] = _bb_world(oe.bound_box, M)
        promote = []
        for i in self.stat_idx:                    # safety net: "static" object that moved after all
            e = self.ents[i]
            M = e.src.evaluated_get(dg).matrix_world
            if M != e.M:
                e.static, e.M, e.wv, e.bvh = False, M.copy(), None, None
                self.mn[i], self.mx[i] = _bb_world(e.src.evaluated_get(dg).bound_box, e.M)
                promote.append(i)
        if promote:
            self.dyn_idx += promote
            self.stat_idx = [i for i in self.stat_idx if i not in promote]
        for i in self.vis_idx:                     # keyed hidden at this frame: not an obstacle
            e = self.ents[i]
            if e.src.hide_render or not getattr(e.src, "visible_camera", True):
                self.mn[i], self.mx[i] = _FAR, _FAR
            else:
                oe = e.src.evaluated_get(dg)
                self.mn[i], self.mx[i] = _bb_world(oe.bound_box, oe.matrix_world)
        if self.dyn_inst:                          # animated instancers: re-read their instances every frame
            rows = [(e, self.mn[i], self.mx[i]) for i, e in enumerate(self.ents[:self.n_fixed])]
            for inst in dg.object_instances:
                if not inst.is_instance or inst.parent is None or inst.parent.original.name not in self.dyn_inst:
                    continue
                ob = inst.object
                if ob.type not in GEOM or self.ignored(ob.original.name):
                    continue
                v, t = _mesh_arrays(ob)
                if v is None or len(t) == 0:
                    continue
                M = inst.matrix_world.copy()
                par = inst.parent.original.name
                mn, mx = _bb_world(ob.bound_box, M)
                self._add(_Ent("%s>%s" % (par, ob.original.name), par, None, False, True, M, v, t, _closed(v, t)), mn, mx, rows)
            n_fixed = self.n_fixed
            dyn, stat = self.dyn_idx, self.stat_idx
            self._set_rows(rows)
            self.dyn_idx = [i for i in dyn if i < n_fixed]
            self.stat_idx = stat
            self.n_fixed = n_fixed

    def world(self, i):
        e = self.ents[i]
        if e.wv is None:
            if e.lv is None:
                v, t = _mesh_arrays(e.src.evaluated_get(self.dg))
                e.lv = v if v is not None else np.zeros((0, 3))
                if t is not None and (e.tris is None or len(t) != len(e.tris)):
                    e.tris = t
                    e.closed = _closed(v, t)
                elif e.tris is None:
                    e.tris = np.zeros((0, 3), np.int32)
                    e.closed = False
            A = np.array(e.M.to_3x3())
            e.wv = e.lv @ A.T + np.array(e.M.translation)
        return e.wv

    def bvh(self, i):
        e = self.ents[i]
        if e.bvh is None:
            wv = self.world(i)
            if len(e.tris) == 0:
                return None
            e.bvh = BVHTree.FromPolygons(wv.tolist(), e.tris.tolist(), all_triangles=True)
            self.builds += 1
        return e.bvh

    def inside(self, i, p):
        """'closed' / 'open' / None — ray-parity point-in-mesh test."""
        e, b = self.ents[i], self.bvh(i)
        if b is None:
            return None
        diag = float(np.linalg.norm(self.mx[i] - self.mn[i])) + 1.0
        if e.closed:
            return 'closed' if sum(_parity(b, p, d, diag) for d in _DIRS[:3]) >= 2 else None
        return 'open' if all(_parity(b, p, d, diag) for d in _DIRS) else None

    def mask(self, names):
        """bool array: entries owned by any of `names`."""
        k = (frozenset(names), len(self.ents))
        m = self._mask.get(k)
        if m is None:
            m = np.array([e.owner in names for e in self.ents], bool) if self.ents else np.zeros(0, bool)
            self._mask[k] = m
        return m

    def first_hit(self, p, d, maxd, excl, beyond=0.0):
        p2 = p + d * maxd
        best = None
        for i in np.nonzero(_seg_aabb(p, p2, self.mn, self.mx) & ~excl)[0]:
            b = self.bvh(i)
            if b is None:
                continue
            h = b.ray_cast(p + d * beyond, d, maxd - beyond)
            if h[0] is not None and (best is None or h[3] + beyond < best[0]):
                best = (h[3] + beyond, self.ents[i].name, h[0], h[1])
        return best


# ============================================================== session: scene state in / out
def _owned(o):
    """an object plus everything that moves with it (children, meshes deformed by it)."""
    s = {o.name} | {c.name for c in o.children_recursive}
    if o.type == 'ARMATURE':
        for x in bpy.context.scene.objects:
            if any(m.type == 'ARMATURE' and m.object == o for m in getattr(x, "modifiers", [])):
                s.add(x.name)
                s |= {c.name for c in x.children_recursive}
    return s


class _Session:
    def __init__(self, o):
        self.o = o
        self.sc = bpy.context.scene

    def __enter__(self):
        sc = self.sc
        self.frame0 = sc.frame_current
        self.saved = []
        vis = _render_visible(bpy.context.view_layer)
        for ob in sc.objects:
            ign = any(fnmatch.fnmatchcase(ob.name, p) for p in self.o['ignore'])
            for m in getattr(ob, "modifiers", []):
                if m.show_viewport and (ign or (self.o['fast'] and m.type in FAST_OFF)):
                    self.saved.append((m, "show_viewport", True))
                    m.show_viewport = False
            if ob.name in vis and not ign:         # rendered but hidden in the viewport -> evaluate it anyway
                if ob.hide_viewport:
                    self.saved.append((ob, "hide_viewport", True))
                    ob.hide_viewport = False

        def walk(lc):
            c = lc.collection
            if not lc.exclude and not c.hide_render:
                if c.hide_viewport:
                    self.saved.append((c, "hide_viewport", True))
                    c.hide_viewport = False
                if lc.hide_viewport:
                    self.saved.append((lc, "hide_viewport", True))
                    lc.hide_viewport = False
                for ch in lc.children:
                    walk(ch)
        walk(bpy.context.view_layer.layer_collection)
        self.hidden = [ob for ob in sc.objects if ob.name in vis and ob.hide_get()]
        for ob in self.hidden:
            ob.hide_set(False)
        bpy.context.view_layer.update()
        self.geo = _Geo(sc, self.o)
        self.cur = None
        return self

    def __exit__(self, *exc):
        for idb, attr, val in reversed(self.saved):
            setattr(idb, attr, val)
        for ob in self.hidden:
            ob.hide_set(True)
        self.sc.frame_set(self.frame0)
        return False

    def goto(self, f):
        if self.cur != f:
            self.sc.frame_set(f)
            self.geo.update()
            self.cur = f
        return self.geo

    def push_out(self, p, clear, excl, horizontal=False):
        """move point p out of / away from every surface until it has `clear` metres around it."""
        geo = self.geo
        p = Vector(p)
        for _ in range(12):
            P = np.array(p)
            dist = _aabb_dist(P, geo.mn, geo.mx)
            mv, bad = Vector((0, 0, 0)), False
            for i in np.nonzero((dist < clear) & ~excl)[0]:
                b = geo.bvh(i)
                if b is None:
                    continue
                if dist[i] == 0.0 and geo.inside(i, p) == 'closed':
                    loc, n, _, d = b.find_nearest(p)
                    if geo.inside(i, loc + n * 0.01) == 'closed':
                        n = -n
                    mv += n * (d + clear)
                    bad = True
                    continue
                loc, n, _, d = b.find_nearest(p, clear)
                if loc is None:
                    continue
                dirv = (p - loc) / d if d > 1e-6 else Vector(n)
                step_ = clear - d
                if horizontal and abs(dirv.z) < 0.9:      # prefer sliding sideways over lifting the camera
                    h = Vector((dirv.x, dirv.y, dirv.z * 0.3)).normalized()
                    step_ /= max(0.3, h.dot(dirv))
                    dirv = h
                mv += dirv * step_
                bad = True
            if not bad:
                return p, True
            p = p + mv * 1.02
        return p, False


# ============================================================== camera motion track (every frame)
class _CS:
    __slots__ = ("eye", "q", "R", "raw", "lens")

    def __init__(self, M, raw, lens):
        self.R = M.to_3x3().normalized()
        self.eye = M.translation.copy()
        self.q = self.R.to_quaternion()
        self.raw, self.lens = raw, lens


def _cheap(cam):
    ad = cam.animation_data
    return (cam.parent is None and len(cam.constraints) == 0 and not (ad and (len(ad.drivers) or len(ad.nla_tracks)))
            and Vector(cam.delta_location).length == 0 and Vector(cam.delta_rotation_euler).length == 0
            and tuple(cam.delta_scale) == (1.0, 1.0, 1.0) and cam.rotation_mode != 'AXIS_ANGLE')


def _cam_track(S, cam, frames):
    out = {}
    if _cheap(cam):
        fc = {(f.data_path, f.array_index): f for f in _fcurves(cam)}
        dfc = {(f.data_path, f.array_index): f for f in _fcurves(cam.data)}
        mode = cam.rotation_mode

        def ch(path, n, base, f):
            return [fc[(path, i)].evaluate(f) if (path, i) in fc else base[i] for i in range(n)]
        for f in frames:
            loc = Vector(ch("location", 3, cam.location, f))
            sca = Vector(ch("scale", 3, cam.scale, f))
            if mode == 'QUATERNION':
                raw = tuple(ch("rotation_quaternion", 4, cam.rotation_quaternion, f))
                rot = Quaternion(raw).normalized()
                raw = None
            else:
                raw = tuple(ch("rotation_euler", 3, cam.rotation_euler, f))
                rot = Euler(raw, mode)
            lens = dfc[("lens", 0)].evaluate(f) if ("lens", 0) in dfc else cam.data.lens
            out[f] = _CS(Matrix.LocRotScale(loc, rot, sca), raw, lens)
    else:
        for f in frames:
            S.sc.frame_set(f)
            ce = cam.evaluated_get(bpy.context.evaluated_depsgraph_get())
            raw = tuple(cam.rotation_euler) if cam.rotation_mode not in ('QUATERNION', 'AXIS_ANGLE') else None
            out[f] = _CS(ce.matrix_world.copy(), raw, ce.data.lens)
        S.cur = None
    return out


def _roll(R):
    x, y, fwd = R.col[0], R.col[1], -R.col[2]
    if abs(fwd.z) > 0.97:
        return None
    return math.degrees(math.atan2(x.z, y.z))


def _ang(qa, qb):
    a = qa.rotation_difference(qb).angle
    return math.degrees(min(a, 2 * math.pi - a))


def _key_frames(idb, paths):
    ks = set()
    for fc in _fcurves(idb):
        if fc.data_path in paths:
            ks.update(int(round(k.co[0])) for k in fc.keyframe_points)
    return sorted(ks)


def _motion(S, cam, track, frames, act, cuts, o, out, st):
    fps = S.sc.render.fps / S.sc.render.fps_base
    ok = lambda f: act.get(f, False) and act.get(f - 1, False) and f not in cuts
    prev_w = prev_v = None
    for f in frames:
        c = track[f]
        if act.get(f):
            r = _roll(c.R)
            if r is not None:
                if abs(r) > st['max_roll'][0]:
                    st['max_roll'] = (abs(r), f)
                if abs(r) > o['max_roll']:
                    out.append((f, 'roll', cam.name + ' roll', abs(r), "camera roll %.0f deg (limit %.0f)" % (r, o['max_roll'])))
        if f - 1 not in track or not ok(f):
            prev_w = prev_v = None
            continue
        p = track[f - 1]
        dp = (c.eye - p.eye).length
        da = _ang(p.q, c.q)
        if da * fps > st['max_ang'][0]:
            st['max_ang'] = (da * fps, f)
        if dp > st['max_jump'][0]:
            st['max_jump'] = (dp, f)
        if da * fps > o['max_ang']:
            out.append((f, 'pop', cam.name + ' rotation', da * fps, "rotates %.1f deg in one frame = %.0f deg/s (limit %.0f)" % (da, da * fps, o['max_ang'])))
        if dp > o['max_jump']:
            out.append((f, 'pop', cam.name + ' position', dp, "jumps %.2f m in one frame (limit %.2f)" % (dp, o['max_jump'])))
        if c.raw is not None and p.raw is not None:
            dr = max(abs(a - b) for a, b in zip(c.raw, p.raw))
            if math.degrees(dr) > 180:
                out.append((f, 'flip', cam.name + ' euler', math.degrees(dr), "Euler channel jumps %.0f deg in one frame" % math.degrees(dr)))
        if c.R.col[1].dot(p.R.col[1]) < 0:
            out.append((f, 'flip', cam.name + ' up-vector', 180.0, "camera up-vector reverses (upside-down flip)"))
        if p.lens > 0 and abs(c.lens / p.lens - 1) > o['zoom_pop']:
            out.append((f, 'zoom_pop', cam.name + ' lens', abs(c.lens / p.lens - 1), "focal length jumps %.1f -> %.1f mm" % (p.lens, c.lens)))
        w = p.q.rotation_difference(c.q)
        wa, wax = w.angle, Vector(w.axis)
        if wa > math.pi:                            # q / -q hemisphere: take the short way round
            wa, wax = 2 * math.pi - wa, -wax
        wv = p.R @ (wax * math.degrees(wa)) if wa > 1e-9 else Vector((0, 0, 0))   # world-space angular step
        v = c.eye - p.eye
        if prev_w is not None:
            if wv.dot(prev_w) < 0 and wv.length > o['jitter_deg'] and prev_w.length > o['jitter_deg']:
                out.append((f, 'jitter', cam.name + ' rotation', wv.length, "rotation reverses %.1f deg -> %.1f deg between frames" % (prev_w.length, wv.length)))
            if v.dot(prev_v) < 0 and v.length > o['jitter_m'] and prev_v.length > o['jitter_m']:
                out.append((f, 'jitter', cam.name + ' position', v.length, "position reverses %.2f m -> %.2f m between frames" % (prev_v.length, v.length)))
        prev_w, prev_v = wv, v
    # long-way spins: within one key interval the camera must not turn much more than the net change
    ks = [k for k in _key_frames(cam, ("rotation_euler", "rotation_quaternion")) if frames[0] <= k <= frames[-1]]
    if len(ks) < 2:
        ks = list(range(frames[0], frames[-1] + 1, 30)) + [frames[-1]]
    for a, b in zip(ks, ks[1:]):
        if b <= a or not all(act.get(f) for f in range(a, b + 1)) or any(f in cuts for f in range(a + 1, b + 1)):
            continue
        path = sum(_ang(track[f - 1].q, track[f].q) for f in range(a + 1, b + 1))
        net = _ang(track[a].q, track[b].q)
        if path > net + o['spin_slack']:
            fm = (a + b) // 2
            out.append((fm, 'flip', cam.name + ' spin', path, "spins %.0f deg between frames %d-%d for a net turn of %.0f deg (Euler wrap / long-way interpolation)" % (path, a, b, net)))


# ============================================================== subjects
class _Subj:
    def __init__(self, target, fa, fb, required, safe, label, radius):
        self.target, self.fa, self.fb, self.required, self.safe, self.radius = target, fa, fb, required, safe, radius
        self.bone = None
        self.offset = None
        if isinstance(target, tuple) and len(target) == 2 and isinstance(target[0], (bpy.types.Object, str)):
            t0 = _obj(target[0])
            if isinstance(target[1], str):
                self.bone = target[1]
            else:
                self.offset = Vector(target[1])
            target = t0
        if isinstance(target, str):
            target = bpy.data.objects[target]
        self.ob = target if isinstance(target, bpy.types.Object) else None
        self.pt = None if self.ob else Vector(target)
        if self.ob is not None and self.ob.type == 'ARMATURE' and self.bone is None:
            names = [b.name for b in self.ob.pose.bones]
            hb = [n for n in names if n.lower() == "head"] or [n for n in names if "head" in n.lower() and "stretch" not in n.lower()]
            self.bone = hb[0] if hb else None
        self.label = label or (self.ob.name if self.ob else "pt(%.1f,%.1f,%.1f)" % tuple(self.pt))
        self.own = _owned(self.ob) if self.ob else set()
        self.n = self.n_safe = self.n_vis = self.n_block = 0

    def active(self, f):
        return (self.fa is None or f >= self.fa) and (self.fb is None or f <= self.fb)

    def point(self, dg):
        if self.ob is None:
            return self.pt, self.radius or 0.05
        oe = self.ob.evaluated_get(dg)
        M = oe.matrix_world
        if self.bone and self.ob.type == 'ARMATURE':
            pb = oe.pose.bones[self.bone]
            P = M @ ((pb.head + pb.tail) / 2)
            r = self.radius or 0.5 * (M.to_3x3() @ (pb.tail - pb.head)).length
        elif self.offset is not None:
            P, r = M @ self.offset, self.radius or 0.1
        elif self.ob.type in GEOM:
            mn, mx = _bb_world(oe.bound_box, M)
            P = Vector((mn + mx) / 2)
            r = self.radius or max(0.03, 0.35 * float((mx - mn).min()))
        else:
            P, r = M.translation.copy(), self.radius or 0.1
        return P, r


def _subjects(spec, safe):
    out = []
    for s in spec or ():
        if isinstance(s, dict):
            fr = s.get("frames") or (None, None)
            out.append(_Subj(s["target"], fr[0], fr[1], s.get("required", True), s.get("safe", safe), s.get("label"), s.get("radius")))
        elif isinstance(s, tuple) and len(s) == 3 and not all(isinstance(x, (int, float)) for x in s):
            out.append(_Subj(s[0], s[1], s[2], True, safe, None, None))
        else:
            out.append(_Subj(s, None, None, True, safe, None, None))
    return out


# ============================================================== one geometry frame
def _geo_frame(S, cam, f, prev, track, subj, o, cuts, act, cam_own):
    geo = S.goto(f)
    dg, sc = geo.dg, S.sc
    ce = cam.evaluated_get(dg)
    Mc = ce.matrix_world.copy()
    eye = Mc.translation.copy()
    R = Mc.to_3x3().normalized()
    cd = ce.data
    clip, fgd = cd.clip_start, o['fg_dist']
    persp = cd.type != 'ORTHO'
    vf = [Vector(v) for v in cd.view_frame(scene=sc)]            # tr, br, bl, tl (camera space)

    def at(v, z):
        return Vector((v.x * z / -v.z, v.y * z / -v.z, -z)) if persp else Vector((v.x, v.y, -z))
    near = [Mc @ at(v, clip) for v in vf]
    far = [Mc @ at(v, fgd) for v in vf]
    near_reach = max((p - eye).length for p in near)
    fg_reach = max((p - eye).length for p in far)
    excl = geo.mask(cam_own)
    out, risk = [], False
    P = np.array(eye)
    dist = _aabb_dist(P, geo.mn, geo.mx)
    Rs = max(o['risk'], fg_reach, near_reach, o['min_clear']) + 0.02
    CAP = max(Rs, 3.0)                      # true nearest surface is tracked up to 3 m for the summary
    min_d, min_obj = float("inf"), None
    near_bvh = frus_bvh = None
    cand = np.nonzero((dist < CAP) & ~excl)[0]
    for i in cand[np.argsort(dist[cand])]:
        if dist[i] > Rs and dist[i] >= min_d:
            break
        b = geo.bvh(i)
        if b is None:
            continue
        e = geo.ents[i]
        loc, nrm, _, d = b.find_nearest(eye, max(Rs, min(min_d, CAP)))
        if dist[i] == 0.0:
            ins = geo.inside(i, eye)
            if ins == 'closed':
                out.append((f, 'inside', e.name, d if loc is not None else 0.0, "camera is INSIDE closed mesh (%.2f m from its surface)" % (d if loc is not None else -1)))
            elif ins == 'open':
                out.append((f, 'inside?', e.name, d if loc is not None else 0.0, "camera seems inside open mesh (all parity rays odd)"))
        if loc is None:
            continue
        if d < min_d:
            min_d, min_obj = d, e.name
        if d < o['min_clear']:
            out.append((f, 'too_close', e.name, d, "camera %.3f m from surface (min %.2f)" % (d, o['min_clear'])))
        if d <= near_reach + 1e-6:
            near_bvh = near_bvh or _poly_bvh(near, [(0, 1, 2, 3)])
            ov = b.overlap(near_bvh)
            if ov:
                out.append((f, 'near_clip', e.name, len(ov), "near plane (clip_start %.3f m) slices %d triangles" % (clip, len(ov))))
        if d <= fg_reach + 1e-6:
            hits = 0
            bl, br, tl = vf[2], vf[1], vf[3]
            for u in _GRID:
                for v in _GRID:
                    pl = bl + (br - bl) * u + (tl - bl) * v
                    dl = Vector((pl.x / -pl.z, pl.y / -pl.z, -1.0)) if persp else Vector((0, 0, -1.0))
                    k = dl.length
                    dw = (R @ dl).normalized()
                    org = eye + dw * (clip * k) if persp else Mc @ Vector((pl.x, pl.y, -clip))
                    if b.ray_cast(org, dw, (fgd - clip) * k)[0] is not None:
                        hits += 1
            cov = hits / float(len(_GRID) ** 2)
            hit = hits > 0
            if not hit:
                frus_bvh = frus_bvh or _poly_bvh(near + far, [(0, 1, 2, 3), (4, 5, 6, 7), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)])
                hit = bool(b.overlap(frus_bvh))
            if not hit:
                pc = (geo.world(i) - P) @ np.array(R)
                z = -pc[:, 2]
                xs = [v.x / -v.z for v in vf] if persp else [0, 0]
                ys = [v.y / -v.z for v in vf] if persp else [0, 0]
                m = (z > clip) & (z < fgd) & (pc[:, 0] >= min(xs) * z) & (pc[:, 0] <= max(xs) * z) & (pc[:, 1] >= min(ys) * z) & (pc[:, 1] <= max(ys) * z)
                hit = bool(m.any())
            if hit:
                out.append((f, 'foreground', e.name, cov, "geometry within %.2f m of the lens covers %.0f%% of the frame" % (fgd, cov * 100)))
    if min_d < o['risk']:
        risk = True
    # ---- subjects: framing + occlusion
    for s in subj:
        if not s.active(f):
            continue
        Pw, rad = s.point(dg)
        x, y, z = world_to_camera_view(sc, ce, Pw)
        s.n += 1
        if s.required:
            if z <= clip:
                out.append((f, 'subject_offscreen', s.label, 1.0, "subject is behind the camera"))
            elif not (0 <= x <= 1 and 0 <= y <= 1):
                out.append((f, 'subject_offscreen', s.label, max(-x, x - 1, -y, y - 1), "subject off screen at (%.2f, %.2f)" % (x, y)))
            else:
                x0, x1, y0, y1 = s.safe
                dd = max(x0 - x, x - x1, y0 - y, y - y1)
                if dd > 0:
                    out.append((f, 'subject_unsafe', s.label, dd, "subject at (%.2f, %.2f), safe area x %.2f-%.2f y %.2f-%.2f" % (x, y, x0, x1, y0, y1)))
                else:
                    s.n_safe += 1
                    if dd > -0.04:
                        risk = True
        if z > clip and -0.1 <= x <= 1.1 and -0.1 <= y <= 1.1:
            s.n_vis += 1
            ex = excl | geo.mask(s.own)
            idx = np.nonzero(_seg_aabb(eye, Pw, geo.mn, geo.mx, pad=rad) & ~ex)[0]
            nb, who = 0, {}
            if len(idx):
                rt, up = R.col[0], R.col[1]
                for T in (Pw, Pw + rt * rad * 0.6, Pw - rt * rad * 0.6, Pw + up * rad * 0.6, Pw - up * rad * 0.6):
                    dv = T - eye
                    L = dv.length
                    if L < 1e-6:
                        continue
                    dn = dv / L
                    best = None
                    for i in idx:
                        b = geo.bvh(i)
                        if b is None:
                            continue
                        h = b.ray_cast(eye, dn, max(0.0, L - 0.02))
                        if h[0] is not None and (best is None or h[3] < best[0]):
                            best = (h[3], geo.ents[i].name)
                    if best:
                        nb += 1
                        who[best[1]] = who.get(best[1], 0) + 1
            if nb:
                blk = max(who, key=who.get)
                if nb >= 3:
                    s.n_block += 1
                    out.append((f, 'subject_blocked', "%s <- %s" % (s.label, blk), nb, "%d/5 sight rays blocked (by %s)" % (nb, ", ".join(sorted(who)))))
                else:
                    risk = True
                    out.append((f, 'subject_partly_blocked', "%s <- %s" % (s.label, blk), nb, "%d/5 sight rays blocked (by %s)" % (nb, ", ".join(sorted(who)))))
    # ---- tunnelling: does the camera path since the previous checked frame cross any surface?
    if prev is not None:
        for g in range(prev + 1, f + 1):
            if g in cuts or not act.get(g) or not act.get(g - 1) or g - 1 not in track:
                continue
            a, bb = track[g - 1].eye, track[g].eye
            L = (bb - a).length
            if L < 1e-6:
                continue
            dn = (bb - a) / L
            for i in np.nonzero(_seg_aabb(a, bb, geo.mn, geo.mx) & ~excl)[0]:
                b = geo.bvh(i)
                if b is None:
                    continue
                if b.ray_cast(a, dn, L)[0] is not None:
                    out.append((g, 'pass_through', geo.ents[i].name, L, "camera path crosses this surface between frames %d and %d" % (g - 1, g)))
                    risk = True
    return dict(out=out, risk=risk or bool(out), min_d=min_d, min_obj=min_obj)


# ============================================================== merge per-frame hits into readable runs
def _merge(raw, gap):
    best = {}
    for f, kind, obj, val, msg in raw:
        k = (kind, obj, f)
        if k not in best or ((val < best[k][3]) if kind in LOWER_IS_WORSE else (val > best[k][3])):
            best[k] = (f, kind, obj, val, msg)
    rows = sorted(best.values(), key=lambda r: (r[1], r[2], r[0]))
    runs, cur = [], None
    for f, kind, obj, val, msg in rows:
        if cur and cur['kind'] == kind and cur['object'] == obj and f - cur['f1'] <= gap:
            cur['f1'] = f
            cur['count'] += 1
            worse = val < cur['value'] if kind in LOWER_IS_WORSE else val > cur['value']
            if worse:
                cur.update(value=val, worst_frame=f, detail=msg)
        else:
            cur = dict(sev=SEV[kind], kind=kind, object=obj, f0=f, f1=f, count=1, worst_frame=f, value=val, detail=msg)
            runs.append(cur)
    runs.sort(key=lambda r: (r['sev'] != 'error', r['f0'], r['kind']))
    return runs


def _active(sc, cam, f0, f1):
    mk = sorted([(m.frame, m.camera) for m in sc.timeline_markers if m.camera is not None], key=lambda t: t[0])
    if not mk:
        return {f: True for f in range(f0 - 1, f1 + 1)}
    act = {}
    for f in range(f0 - 1, f1 + 1):
        c = [cm for fr, cm in mk if fr <= f]
        act[f] = (c[-1] if c else mk[0][1]) == cam
    return act


# ============================================================== public API
def _check(S, cam, f0, f1, subjects, step, o):
    t0 = time.time()
    sc = S.sc
    cam = _obj(cam)
    step = max(1, int(step))
    coarse = max(step, int(o['coarse']))
    frames = list(range(f0, f1 + 1))
    notes = []
    act = _active(sc, cam, f0, f1) if o['only_active'] else {f: True for f in range(f0 - 1, f1 + 1)}
    if not any(act[f] for f in frames):
        notes.append("camera is not the active marker camera anywhere in %d-%d: checked all frames" % (f0, f1))
        act = {f: True for f in range(f0 - 1, f1 + 1)}
    act[f0 - 1] = False                                  # no motion check across the range start
    cuts = {m.frame for m in sc.timeline_markers} | set(o['cuts'])
    A = [f for f in frames if act[f]]
    raw = []
    st = dict(max_ang=(0.0, None), max_jump=(0.0, None), max_roll=(0.0, None))
    track = _cam_track(S, cam, frames)
    _motion(S, cam, track, frames, act, cuts, o, raw, st)
    subj = _subjects(subjects, o['safe'])
    cam_own = _owned(cam)
    G = A[::step]
    k = max(1, coarse // step)
    C = G[::k] + ([G[-1]] if G and G[-1] not in G[::k] else [])
    done = {}
    prevc = None
    for f in C:
        done[f] = _geo_frame(S, cam, f, prevc, track, subj, o, cuts, act, cam_own)
        prevc = f
    pos = {f: i for i, f in enumerate(G)}
    need = set()
    for j, f in enumerate(C):
        if done[f]['risk']:
            lo = C[j - 1] if j > 0 else f
            hi = C[j + 1] if j + 1 < len(C) else f
            need.update(g for g in G[pos[lo]:pos[hi] + 1] if g not in done)
    for f in sorted(need):
        i = pos[f]
        done[f] = _geo_frame(S, cam, f, G[i - 1] if i > 0 else None, track, subj, o, cuts, act, cam_own)
    for f in sorted(done):
        raw += done[f]['out']
    issues = _merge(raw, max(step, 1))
    md = min(((r['min_d'], f, r['min_obj']) for f, r in done.items()), default=(float("inf"), None, None))
    by = {}
    for r in issues:
        by[r['kind']] = by.get(r['kind'], 0) + 1
    ne = sum(1 for r in issues if r['sev'] == 'error')
    summary = dict(camera=cam.name, f0=f0, f1=f1, ok=ne == 0, errors=ne, warnings=len(issues) - ne, by_kind=by,
                   active_frames=len(A), geo_frames=len(done), coarse_frames=len(C), refined_frames=len(need),
                   seconds=round(time.time() - t0, 2), min_clearance=(round(md[0], 3) if md[1] is not None else None, md[1], md[2]),
                   max_ang_vel=(round(st['max_ang'][0], 1), st['max_ang'][1]), max_jump=(round(st['max_jump'][0], 3), st['max_jump'][1]),
                   max_roll=(round(st['max_roll'][0], 1), st['max_roll'][1]), bvh_builds=S.geo.builds,
                   subjects={s.label: dict(frames=s.n, in_safe=s.n_safe, visible=s.n_vis, blocked=s.n_block, required=s.required) for s in subj},
                   notes=notes)
    if o['verbose']:
        print("camqa %-14s f%d-%d  %s  %d errors %d warnings  (%d geo frames, %.1fs)" % (
            cam.name, f0, f1, "OK  " if summary['ok'] else "FAIL", ne, summary['warnings'], len(done), summary['seconds']))
    return issues, summary


def check_camera(cam, f0, f1, subjects=None, step=1, min_clear=0.25, **opts):
    """QA one camera over frames f0..f1 -> (issues, summary).
    subjects: list of  obj | "name" | (x,y,z) | (target, fa, fb) | dict(target=, frames=(fa,fb), required=True, safe=, label=, radius=)
              target may be (obj, "bone") or (obj, local_offset). Armatures default to their Head bone.
    step: final frame resolution; coarse (default 2) first-pass spacing, refined to `step` around risks.
    opts: fg_dist .15, safe SAFE, max_ang 900, max_jump 1.5, max_roll 25, cuts (), only_active True,
          ignore IGNORE, min_size .04, fast True, verbose True, risk 2*min_clear."""
    o = _opts(min_clear=min_clear, **opts)
    with _Session(o) as S:
        return _check(S, _obj(cam), f0, f1, subjects, step, o)


def _fc(idb, path, i):
    for fc in _fcurves(idb):
        if fc.data_path == path and fc.array_index == i:
            return fc
    return None


def _base(fc, f):
    mods = [(m, m.mute) for m in fc.modifiers]
    for m, _ in mods:
        m.mute = True
    v = fc.evaluate(f)
    for m, mu in mods:
        m.mute = mu
    return v


def _set_key(idb, path, i, f, val):
    fc = _fc(idb, path, i)
    if fc is None:
        idb.keyframe_insert(path, index=i, frame=f)
        fc = _fc(idb, path, i)
    prev = [k for k in fc.keyframe_points if k.co[0] < f - 0.5]
    kp = fc.keyframe_points.insert(f, val)          # inserts, or overwrites a key already on frame f
    kp.interpolation = prev[-1].interpolation if prev else 'BEZIER'
    kp.handle_left_type = kp.handle_right_type = 'AUTO_CLAMPED'
    fc.update()


def _rekey(S, cam, f, p_new, subj, excl):
    """move the camera at frame f to p_new, keep looking at the same target (and the same roll)."""
    geo = S.goto(f)
    ce = cam.evaluated_get(geo.dg)
    M = ce.matrix_world.copy()
    p = M.translation.copy()
    R = M.to_3x3().normalized()
    fwd = -R.col[2]
    D = None
    best = None
    for s in subj or ():
        if s.active(f):
            Pw, _ = s.point(geo.dg)
            v = Pw - p
            if v.dot(fwd) > 0.5:
                off = (v - fwd * v.dot(fwd)).length / v.dot(fwd)
                if best is None or off < best:
                    best, D = off, v.dot(fwd)
    if D is None:
        h = geo.first_hit(p, fwd, 60.0, excl, beyond=1.0)
        D = min(30.0, max(2.0, h[0])) if h else 8.0
    T = p + fwd * D
    Rt = fwd.to_track_quat('-Z', 'Y').to_matrix()
    Rz = Rt.transposed() @ R
    phi = math.atan2(Rz[1][0], Rz[0][0])
    R_new = (T - p_new).normalized().to_track_quat('-Z', 'Y').to_matrix() @ Matrix.Rotation(phi, 3, 'Z')
    delta = p_new - p
    if cam.parent is not None:
        Mp = (cam.parent.matrix_world @ cam.matrix_parent_inverse).to_3x3()
        delta = Mp.inverted() @ delta
        R_new = Mp.normalized().inverted() @ R_new
    for i in range(3):
        fc = _fc(cam, "location", i)
        base = _base(fc, f) if fc else cam.location[i]
        _set_key(cam, "location", i, f, base + delta[i])
    if cam.rotation_mode == 'QUATERNION':
        q_eval = Quaternion(cam.rotation_quaternion)
        q_new = R_new.to_quaternion()
        if q_new.dot(q_eval) < 0:
            q_new.negate()
        for i in range(4):
            fc = _fc(cam, "rotation_quaternion", i)
            base = _base(fc, f) if fc else q_eval[i]
            _set_key(cam, "rotation_quaternion", i, f, base + (q_new[i] - q_eval[i]))
    elif cam.rotation_mode != 'AXIS_ANGLE':
        e_eval = Euler(cam.rotation_euler, cam.rotation_mode)
        e_new = R_new.to_euler(cam.rotation_mode, e_eval)
        for i in range(3):
            fc = _fc(cam, "rotation_euler", i)
            base = _base(fc, f) if fc else e_eval[i]
            _set_key(cam, "rotation_euler", i, f, base + (e_new[i] - e_eval[i]))
    S.cur = None
    return (p_new - p).length


def _snap(cam):
    snap = {}
    for idb in (cam, cam.data):
        for fc in _fcurves(idb):
            snap[(idb.name, fc.data_path, fc.array_index)] = [(tuple(k.co), tuple(k.handle_left), tuple(k.handle_right), k.interpolation,
                                                               k.handle_left_type, k.handle_right_type) for k in fc.keyframe_points]
    return snap


def _remove_fc(idb, fc):
    _channelbag(idb).fcurves.remove(fc)


def _restore(cam, snap):
    for idb in (cam, cam.data):
        for fc in list(_fcurves(idb)):
            ks = snap.get((idb.name, fc.data_path, fc.array_index))
            if ks is None:
                _remove_fc(idb, fc)
                continue
            fc.keyframe_points.clear()
            fc.keyframe_points.add(len(ks))
            for k, (co, hl, hr, it, hlt, hrt) in zip(fc.keyframe_points, ks):
                k.co, k.interpolation = co, it
                k.handle_left_type, k.handle_right_type = hlt, hrt
                k.handle_left, k.handle_right = hl, hr
            fc.update()


def _clusters(runs, gap):
    runs = sorted(runs, key=lambda r: r['f0'])
    out = []
    for r in runs:
        if out and r['f0'] <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], r['f1'])
            out[-1][2].append(r)
        else:
            out.append([r['f0'], r['f1'], [r]])
    return out


def _worst_frame(runs):
    for kind in ('inside', 'too_close', 'near_clip', 'pass_through', 'foreground'):
        rs = [r for r in runs if r['kind'] == kind]
        if rs:
            r = min(rs, key=lambda r: r['value']) if kind in LOWER_IS_WORSE else max(rs, key=lambda r: r['value'])
            return r['worst_frame']
    return runs[0]['worst_frame']


def auto_fix_clearance(cam, f0, f1, min_clear=0.3, subjects=None, max_iter=5, margin=0.04, step=1, horizontal=True, **opts):
    """Fix clearance problems (too_close / inside / near_clip / pass_through / foreground) one cluster at a time:
    push the camera at the worst frame (re-using a location key within 4 frames, else adding one) out of / away
    from the obstacles along the surface normals until it has min_clear (+margin) metres around it, re-aim so the
    look target (subject nearest the lens axis, else whatever the lens points at) and the roll stay the same,
    re-check that stretch, repeat (max_iter). A cluster that is not clean afterwards, or whose fix creates a new
    pop/flip, is rolled back and listed in summary['unfixed'] (e.g. a path that must cross a wall: re-plan it).
    horizontal=True prefers sideways pushes over lifting the camera (vertical part damped unless the obstacle is
    right below/above). Returns (issues, summary) of the final full check; summary['fixes'] lists the moves."""
    o = _opts(min_clear=min_clear, **opts)
    q = dict(o, verbose=False)
    cam = _obj(cam)
    fixes, rolled = [], []
    with _Session(o) as S:
        issues, _ = _check(S, cam, f0, f1, subjects, step, q)
        subj = _subjects(subjects, o['safe'])
        own = _owned(cam)
        for a, b, runs in _clusters([r for r in issues if r['kind'] in FIXABLE], gap=6):
            lo, hi = max(f0, a - 30), min(f1, b + 30)
            before = {(r['kind'], r['object']) for r in issues if r['kind'] in ('pop', 'flip') and r['f1'] >= lo and r['f0'] <= hi}
            objs = {r['object'] for r in runs}
            other = {(r['kind'], r['object']) for r in issues if r['kind'] in FIXABLE and r['f1'] >= lo and r['f0'] <= hi
                     and r['object'] not in objs and not (r['f1'] >= a and r['f0'] <= b)}
            snap = _snap(cam)
            mine, ok, why = [], False, "still blocked after %d passes" % max_iter
            cur = runs
            for it in range(max_iter):
                f = _worst_frame(cur)
                ks = [k for k in _key_frames(cam, ("location",)) if abs(k - f) <= 4 and f0 <= k <= f1]
                if ks:
                    f = min(ks, key=lambda k: abs(k - f))
                geo = S.goto(f)
                p = cam.evaluated_get(geo.dg).matrix_world.translation.copy()
                p2, _ok = S.push_out(p, min_clear + margin, geo.mask(own), horizontal)
                if (p2 - p).length < 1e-3:
                    why = ("the path has to cross %s - no local push clears it" % ", ".join(sorted({r['object'] for r in cur}))
                           if all(r['kind'] == 'pass_through' for r in cur) else
                           "no push clears f%d (left: %s)" % (f, ", ".join(sorted({"%s %s" % (r['kind'], r['object']) for r in cur}))))
                    break
                d = _rekey(S, cam, f, p2, subj, geo.mask(own))
                mine.append(dict(iter=it, frame=f, moved=round(d, 3), to=tuple(round(c, 3) for c in p2)))
                ii, _ = _check(S, cam, lo, hi, subjects, step, q)
                new = [r for r in ii if r['kind'] in ('pop', 'flip') and (r['kind'], r['object']) not in before]
                if new:
                    why = "fix would create %s at f%d" % (new[0]['kind'], new[0]['f0'])
                    break
                cur = [r for r in ii if r['kind'] in FIXABLE and ((r['kind'], r['object']) not in other or (r['f1'] >= a - 8 and r['f0'] <= b + 8))]
                if not cur:
                    ok = True
                    break
            if ok:
                fixes += mine
            else:
                _restore(cam, snap)
                S.cur = None
                rolled.append(dict(frames=(a, b), objects=sorted({r['object'] for r in runs}), reason=why))
        issues, summ = _check(S, cam, f0, f1, subjects, step, o)
    summ['fixes'] = fixes
    summ['rolled_back'] = rolled
    summ['unfixed'] = [r for r in issues if r['kind'] in FIXABLE]
    return issues, summ


def check_shots(f0=None, f1=None, subjects=None, report=None, step=1, min_clear=0.25, **opts):
    """QA every marker-bound camera over its own shot range (marker -> next marker - 1).
    subjects: {camera_name: [subject specs]}. Writes one markdown report if `report` is a path."""
    sc = bpy.context.scene
    f0 = sc.frame_start if f0 is None else f0
    f1 = sc.frame_end if f1 is None else f1
    mk = sorted([(m.frame, m.camera) for m in sc.timeline_markers if m.camera is not None], key=lambda t: t[0])
    if not mk and sc.camera:
        mk = [(f0, sc.camera)]
    o = _opts(min_clear=min_clear, **opts)
    res = {}
    with _Session(o) as S:
        for j, (fr, cam) in enumerate(mk):
            a = max(f0, fr)
            b = min(f1, (mk[j + 1][0] - 1) if j + 1 < len(mk) else sc.frame_end)
            if b < a:
                continue
            key = cam.name if cam.name not in res else "%s@%d" % (cam.name, a)
            res[key] = _check(S, cam, a, b, (subjects or {}).get(cam.name), step, o)
    if report:
        report_md(res, report)
    return res


# ============================================================== markdown report
def _fmt_val(r):
    k, v = r['kind'], r['value']
    if k in ('too_close', 'inside', 'inside?', 'pass_through'):
        return "%.3f m" % v
    if k == 'foreground':
        return "%.0f%% of frame" % (v * 100)
    if k == 'near_clip':
        return "%d tris" % v
    if k in ('subject_blocked', 'subject_partly_blocked'):
        return "%d/5 rays" % v
    if k == 'pop':
        return ("%.2f m" % v) if r['object'].endswith('position') else ("%.0f deg/s" % v)
    if k in ('flip', 'roll', 'jitter'):
        return "%.1f" % v
    return "%.2f" % v


def report_md(issues, path, summary=None):
    """issues: list (+ summary) | (issues, summary) | {camera: (issues, summary)} -> readable markdown table."""
    if isinstance(issues, tuple):
        issues, summary = issues
    blocks = issues.items() if isinstance(issues, dict) else [((summary or {}).get('camera', 'camera'), (issues, summary))]
    L = ["# Camera QA report", ""]
    multi = isinstance(issues, dict)
    if multi:
        tot_e = sum(s['errors'] for _, (i, s) in blocks)
        L += ["**%d shots, %s** - %d errors total" % (len(issues), "ALL PASS" if tot_e == 0 else "FAIL", tot_e), "",
              "| shot | frames | verdict | errors | warnings | min clearance | max deg/s |", "|---|---|---|---|---|---|---|"]
        for name, (iss, s) in blocks:
            mc = s['min_clearance']
            L.append("| %s | %d-%d | %s | %d | %d | %s | %s |" % (name, s['f0'], s['f1'], "PASS" if s['ok'] else "**FAIL**", s['errors'], s['warnings'],
                                                               ("%.2f m (%s)" % (mc[0], mc[2])) if mc[0] is not None else "-", s['max_ang_vel'][0]))
        L.append("")
    for name, (iss, s) in blocks:
        s = s or {}
        L.append("## %s  frames %s-%s  -  %s" % (name, s.get('f0', '?'), s.get('f1', '?'), "PASS" if s.get('ok', not any(r['sev'] == 'error' for r in iss)) else "FAIL"))
        if s:
            mc = s['min_clearance']
            L.append("")
            L.append("%d errors, %d warnings. Checked %d geometry frames (%d coarse + %d refined) and %d motion frames in %.1f s. "
                     "Min clearance %s. Max angular speed %.0f deg/s (f%s), max jump %.3f m (f%s), max roll %.1f deg." % (
                         s['errors'], s['warnings'], s['geo_frames'], s['coarse_frames'], s['refined_frames'], s['f1'] - s['f0'] + 1, s['seconds'],
                         ("%.3f m at f%s (%s)" % mc) if mc[0] is not None else "n/a",
                         s['max_ang_vel'][0], s['max_ang_vel'][1], s['max_jump'][0], s['max_jump'][1], s['max_roll'][0]))
            for lab, d in s.get('subjects', {}).items():
                L.append("- subject **%s**: %d frames checked, %d inside safe area, %d visible, %d blocked" % (lab, d['frames'], d['in_safe'], d['visible'], d['blocked']))
            for n in s.get('notes', []):
                L.append("- note: " + n)
            if s.get('fixes') is not None:
                L.append("- auto-fix moved %d keys; %d clearance problems remain" % (len(s['fixes']), len(s.get('unfixed', []))))
                for rb in s.get('rolled_back', []):
                    L.append("- auto-fix rolled back f%d-%d (%s): %s - re-plan this part of the path" % (rb['frames'][0], rb['frames'][1], ", ".join(rb['objects']), rb['reason']))
        L.append("")
        if not iss:
            L.append("No issues.")
        else:
            L += ["| # | sev | issue | frames | object / subject | worst | at | detail |", "|---|---|---|---|---|---|---|---|"]
            for n, r in enumerate(iss, 1):
                fr = str(r['f0']) if r['f0'] == r['f1'] else "%d-%d" % (r['f0'], r['f1'])
                L.append("| %d | %s | %s | %s | %s | %s | f%d | %s |" % (n, "**ERR**" if r['sev'] == 'error' else "warn", r['kind'], fr,
                                                                     r['object'].replace("|", "/"), _fmt_val(r), r['worst_frame'], r['detail'].replace("|", "/")))
        L.append("")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))
    return path


def summary_line(issues, summary):
    s = summary
    return "%s f%d-%d %s: %d err / %d warn | %s" % (s['camera'], s['f0'], s['f1'], "PASS" if s['ok'] else "FAIL", s['errors'], s['warnings'],
                                                    "; ".join("%s %s f%d-%d" % (r['kind'], r['object'], r['f0'], r['f1']) for r in issues[:6]))


def _default_report(blend_path):
    """<name>_camqa.md in the project's checks folder when an snx_config.json exists, else next to the .blend."""
    name = (os.path.splitext(os.path.basename(blend_path))[0] if blend_path else "camqa") + "_camqa.md"
    try:
        try:
            import snx_config as cfg
        except ImportError:
            d = _snx_scripts()
            if d is None:
                raise
            sys.path.insert(0, d)
            import snx_config as cfg
        if cfg.config_path():
            return cfg.project("checks", name)
    except Exception:
        pass
    return os.path.join(os.path.dirname(os.path.abspath(blend_path)) if blend_path else os.getcwd(), name)


if __name__ == "__main__":
    # Blender:           blender -b -P mod_camqa.py -- scene.blend [report.md] [f0 f1]
    #              or:   blender -b scene.blend -P mod_camqa.py -- [report.md] [f0 f1]
    # Python with bpy:   python mod_camqa.py scene.blend [report.md] [f0 f1]
    # exit code 1 when any shot has errors (gate the render queue on it)
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    a = [x for x in argv if not x.startswith("-")]
    if a and a[0].lower().endswith(".blend"):
        bpy.ops.wm.open_mainfile(filepath=os.path.abspath(a.pop(0)))
    reps = [x for x in a if x.lower().endswith(".md")]
    nums = [int(x) for x in a if x.isdigit()]
    rep = os.path.abspath(reps[0]) if reps else _default_report(bpy.data.filepath)
    fr = (nums[0], nums[1]) if len(nums) >= 2 else (None, None)
    r = check_shots(fr[0], fr[1], report=rep)
    ne = sum(s_['errors'] for _, s_ in r.values())
    print("camqa report:", rep, "-", ne, "errors in", len(r), "shots")
    sys.exit(1 if ne else 0)
