# mod_intersect.py: find 3D objects passing THROUGH each other, per shot, reporting only what the camera can see.
#
#   rep = scan_shots(step=4, allow=[(r"IVLine", r"Kid.*Arm")])    # shots default to the scene's camera markers
#   n = print_report(rep)                                           # one line per (A, B, shot); n = number of on-screen problems
#
# Tests (world-space BVH trees, triangle-vs-triangle overlap, then a depth test so resting contact is not an error):
#   1. every character part (meshes under an armature) vs every other visible mesh near the camera, other characters included.
#      Error when one goes more than DEPTH (3.5 cm) inside the other: a kid inside a tree trunk, a stair post through an arm.
#   2. props vs props and architecture, once per shot. Error when one thin object crosses another from side to side
#      (an IV pole through a windowsill) or sinks more than DEPTH into it. Parts of one model or one built assembly are skipped.
# `allow` = list of (regexA, regexB) for contact that is meant to be there (a held candle, an IV line into the arm).
import re
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from bpy_extras.object_utils import world_to_camera_view

DEPTH = 0.035
SKIP = re.compile(r"(dome|sky|card|whiteout|flash|zzz|note|smoke|spark|glow|beam|fog|haze|caption|probe|shadowcatcher|flame|bulb|string)", re.I)
ARCH = re.compile(r"(wall|floor|ceiling|slab|roof|trim|skirting|baseboard|frame|window|door|sill|stair|step|tread|riser|ground|road|terrain|"
                  r"baluster|newel|rail|snow|lawn|curb|sidewalk)", re.I)


def _rig_of(o):
    p = o
    while p is not None:
        if p.type == 'ARMATURE':
            return p
        p = p.parent
    return None


def _root(o):
    while o.parent is not None:
        o = o.parent
    return o


def _stem(name):
    """first word of a CamelCase / snake name: 'SamTableLeg2.33' -> 'sam', 'BedLeg3' -> 'bed', 'IVPole' -> 'iv'"""
    n = re.sub(r"[\d.]+$", "", name.split(":")[-1])
    m = re.match(r"[A-Z]{2,}(?=[A-Z][a-z]|$)|[A-Z]?[a-z]+|[A-Z]+", n)
    return (m.group(0) if m else n).lower()


def _visible(o):
    return o.type == 'MESH' and not o.hide_render and not SKIP.search(o.name)


def _aabb(o):
    mw = o.matrix_world
    ws = [mw @ Vector(c) for c in o.bound_box]
    return (Vector((min(w.x for w in ws), min(w.y for w in ws), min(w.z for w in ws))),
            Vector((max(w.x for w in ws), max(w.y for w in ws), max(w.z for w in ws))))


def _touch(a, b, pad=0.0):
    return all(a[0][i] - pad <= b[1][i] and b[0][i] - pad <= a[1][i] for i in range(3))


def _world_mesh(o, dg):
    ev = o.evaluated_get(dg)
    me = ev.to_mesh()
    try:
        mw = o.matrix_world
        verts = [mw @ v.co for v in me.vertices]
        polys = [tuple(p.vertices) for p in me.polygons]
    finally:
        ev.to_mesh_clear()
    if not polys:
        return None
    return {"bvh": BVHTree.FromPolygons(verts, polys, all_triangles=False), "verts": verts, "polys": polys}


def _animated(o):
    p = o
    while p is not None:
        if p.type == 'ARMATURE' or (p.animation_data and (p.animation_data.action or p.animation_data.drivers)):
            return True
        p = p.parent
    return False


def _depth_into(a, b, bb_b, max_dist=0.3):
    """deepest vertex of mesh a inside mesh b (sign test against the nearest face), metres; 0 when none is inside.
    Only vertices within max_dist of b's surface count: on open meshes (trees, scans) a far vertex can face a
    back-facing branch and look 'inside' when it is not."""
    lo, hi = bb_b
    best = 0.0
    bt = b["bvh"]
    for v in a["verts"]:
        if not (lo.x <= v.x <= hi.x and lo.y <= v.y <= hi.y and lo.z <= v.z <= hi.z):
            continue
        loc, nrm, idx, dist = bt.find_nearest(v, max_dist)
        if loc is not None and nrm is not None and (v - loc).dot(nrm) < 0 and dist > best:
            best = dist
    return best


def _crosses(bb_a, bb_b, edge=0.01):
    """True when the thinner box is crossed from side to side by the other one along its thinnest axis,
    and the crossing happens inside its footprint (not just grazing an edge)."""
    for thin, other in ((bb_a, bb_b), (bb_b, bb_a)):
        size = thin[1] - thin[0]
        ax = min(range(3), key=lambda i: size[i])
        if other[0][ax] < thin[0][ax] - edge and other[1][ax] > thin[1][ax] + edge:
            ok = True
            for i in range(3):
                if i == ax:
                    continue
                c0, c1 = max(thin[0][i], other[0][i]), min(thin[1][i], other[1][i])
                if c1 - c0 < 0.004:
                    ok = False
            if ok:
                return True
    return False


def overlaps(a_objs, b_meshes, dg):
    """number of crossing triangle pairs between the meshes of a_objs (evaluated now) and prebuilt world meshes b_meshes [(mesh, aabb)]"""
    n = 0
    for o in a_objs:
        m = _world_mesh(o, dg)
        if m is None:
            continue
        bb = _aabb(o)
        for mb, bbb in b_meshes:
            if mb is not None and _touch(bb, bbb):
                n += len(m["bvh"].overlap(mb["bvh"]))
    return n


def shots_from_markers(sc=None):
    sc = sc or bpy.context.scene
    ms = sorted([m for m in sc.timeline_markers if m.camera], key=lambda m: m.frame)
    return [(m.camera, m.frame, (ms[i + 1].frame - 1) if i + 1 < len(ms) else sc.frame_end) for i, m in enumerate(ms)]


def scan_shots(shots=None, step=4, allow=(), test_props=True, view_dist=30.0):
    sc = bpy.context.scene
    shots = shots or shots_from_markers(sc) or ([(sc.camera, sc.frame_start, sc.frame_end)] if sc.camera else [])
    allow = [(re.compile(a, re.I), re.compile(b, re.I)) for a, b in allow]

    def allowed(na, nb):
        return any((x.search(na) and y.search(nb)) or (x.search(nb) and y.search(na)) for x, y in allow)

    rep = {}
    for cam, f0, f1 in shots:
        cache = {}
        frames = list(range(f0, f1 + 1, max(1, step)))
        if not frames:
            continue
        if frames[-1] != f1:
            frames.append(f1)
        for f in frames:
            sc.frame_set(f)
            dg = bpy.context.evaluated_depsgraph_get()
            cp = cam.matrix_world.translation
            fwd = cam.matrix_world.to_quaternion() @ Vector((0, 0, -1))
            objs, box = [], {}
            for o in sc.objects:
                if not _visible(o):
                    continue
                bb = _aabb(o)
                c = (bb[0] + bb[1]) / 2
                rad = (bb[1] - bb[0]).length / 2
                d = c - cp
                if d.length - rad > view_dist or d.dot(fwd) < -rad:
                    continue
                objs.append(o); box[o.name] = bb
            frame_mesh = {}

            def mesh(o):
                if o.name in frame_mesh:
                    return frame_mesh[o.name]
                if not _animated(o) and o.name in cache:
                    m = cache[o.name]
                else:
                    m = _world_mesh(o, dg)
                    if not _animated(o):
                        cache[o.name] = m
                frame_mesh[o.name] = m
                return m

            def record(na, nb, kind, pts, depth):
                c = sum(pts, Vector()) / len(pts)
                v = world_to_camera_view(sc, cam, c)
                vis = v.z > 0.05 and -0.02 <= v.x <= 1.02 and -0.02 <= v.y <= 1.02
                a, b = sorted([na, nb])
                e = rep.setdefault((a, b, cam.name), {"frames": [], "onscreen": [], "kind": kind, "depth": 0.0})
                e["frames"].append(f)
                e["depth"] = max(e["depth"], depth)
                if vis:
                    e["onscreen"].append((f, round(v.x, 2), round(v.y, 2), round(v.z, 1)))

            def pts_of(m, pairs):
                return [sum((m["verts"][i] for i in m["polys"][pa]), Vector()) / len(m["polys"][pa]) for pa, _ in pairs[:24]]

            parts = [(r, o) for o in objs for r in [_rig_of(o)] if r is not None]
            # 1. characters vs everything
            for r, o in parts:
                for q in objs:
                    rq = _rig_of(q)
                    if q is o or rq is r or not _touch(box[o.name], box[q.name]):
                        continue
                    if rq is not None and rq.name < r.name:
                        continue                       # each character pair once
                    na = r.name.replace("_Rig", "") + ":" + o.name.split("_", 1)[-1]
                    nb = (rq.name.replace("_Rig", "") + ":" + q.name.split("_", 1)[-1]) if rq else q.name
                    if allowed(na, nb):
                        continue
                    mo, mq = mesh(o), mesh(q)
                    if mo is None or mq is None:
                        continue
                    pairs = mo["bvh"].overlap(mq["bvh"])
                    if not pairs:
                        continue
                    dep = max(_depth_into(mo, mq, box[q.name]), _depth_into(mq, mo, box[o.name]))
                    if dep > DEPTH:
                        record(na, nb, "char", pts_of(mo, pairs), dep)
            # 2. props vs props / architecture (static only), first frame of each shot
            if test_props and f == f0:
                st = [o for o in objs if _rig_of(o) is None and not _animated(o) and (box[o.name][1] - box[o.name][0]).length < 25]
                for i, o in enumerate(st):
                    for q in st[i + 1:]:
                        if _root(o) is _root(q) or _stem(o.name) == _stem(q.name):
                            continue
                        if ARCH.search(o.name) and ARCH.search(q.name):
                            continue
                        if allowed(o.name, q.name) or not _touch(box[o.name], box[q.name]):
                            continue
                        mo, mq = mesh(o), mesh(q)
                        if mo is None or mq is None:
                            continue
                        pairs = mo["bvh"].overlap(mq["bvh"])
                        if not pairs:
                            continue
                        through = _crosses(box[o.name], box[q.name])
                        dep = max(_depth_into(mo, mq, box[q.name]), _depth_into(mq, mo, box[o.name]))
                        if through or dep > DEPTH:
                            record(o.name, q.name, "prop", pts_of(mo, pairs), dep if not through else max(dep, 0.5))
    return rep


def print_report(rep, only_onscreen=True):
    rows = []
    for (a, b, cam), e in rep.items():
        if only_onscreen and not e["onscreen"]:
            continue
        fs = e["frames"]
        rows.append((min(fs), "INTERSECT %-4s %-30s x %-30s %-18s f%d-%d depth %.2fm on screen %d x, e.g. %s" % (
            e["kind"], a[:30], b[:30], cam[:18], min(fs), max(fs), e["depth"], len(e["onscreen"]), e["onscreen"][0])))
    for _, line in sorted(rows):
        print(line)
    print("INTERSECT TOTAL", len(rows))
    return len(rows)
