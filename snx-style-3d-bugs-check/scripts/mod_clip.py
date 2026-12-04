# mod_clip.py: catch characters walking THROUGH solid props (cars, benches, tables, trunks) and fix them per shot.
#   clips = find_clips(rigs, solids, f0, f1)          -> [(rig_name, solid_name, first_frame, last_frame), ...]
#   fix_clips_in_shot(rigs, solids, f0, f1)           -> hides every walker that clips a solid during [f0, f1]
#                                                        (keyed hide_render, only inside that shot, so other shots stay identical)
# A clip = a body point (hips, chest, head, both feet) inside a solid's world box shrunk by `inset` (default 5 cm).
import bpy
from mathutils import Vector

BODY = ("Lowertorso", "Uppertorso", "Head", "Lowerleg.L", "Lowerleg.R")


def mesh_boxes(roots):
    """world-space axis-aligned boxes of every visible mesh under the given root objects: [(name, lo, hi), ...]"""
    out = []
    for r in roots:
        for o in [r] + list(r.children_recursive):
            if o.type != 'MESH' or o.hide_render:
                continue
            ws = [o.matrix_world @ Vector(c) for c in o.bound_box]
            lo = Vector((min(w.x for w in ws), min(w.y for w in ws), min(w.z for w in ws)))
            hi = Vector((max(w.x for w in ws), max(w.y for w in ws), max(w.z for w in ws)))
            if (hi - lo).length < 0.3:      # tiny trim pieces (badges, lamps) never block a walker
                continue
            out.append((r.name, lo, hi))
    return out


def body_points(rig):
    pts = []
    for b in BODY:
        pb = rig.pose.bones.get(b)
        if pb:
            pts.append(rig.matrix_world @ pb.head)
            if b.startswith("Lowerleg"):
                pts.append(rig.matrix_world @ pb.tail)
    return pts


def _inside(p, lo, hi, inset):
    return (lo.x + inset < p.x < hi.x - inset and lo.y + inset < p.y < hi.y - inset and lo.z + inset < p.z < hi.z - inset)


def find_clips(rigs, solids, f0, f1, step=2, inset=0.05):
    sc = bpy.context.scene
    boxes = []
    hits = {}
    for f in range(f0, f1 + 1, step):
        sc.frame_set(f)
        if not boxes or f == f0:
            boxes = mesh_boxes(solids)
        for a in rigs:
            if a.hide_render:
                continue
            for p in body_points(a):
                hit = next((nm for nm, lo, hi in boxes if _inside(p, lo, hi, inset)), None)
                if hit:
                    k = (a.name, hit)
                    fa, fb = hits.get(k, (f, f))
                    hits[k] = (min(fa, f), max(fb, f))
                    break
    return [(r, s, fa, fb) for (r, s), (fa, fb) in sorted(hits.items(), key=lambda kv: kv[1][0])]


def hide_in_range(rig, f0, f1):
    """hide a rig and everything under it from f0 to f1 (inclusive), keeping its state before and after untouched."""
    sc = bpy.context.scene
    objs = [rig] + list(rig.children_recursive)
    sc.frame_set(f0 - 1)
    before = {o.name: o.hide_render for o in objs}
    sc.frame_set(f1 + 1)
    after = {o.name: o.hide_render for o in objs}
    for o in objs:
        ad = o.animation_data
        if ad and any(d.data_path == "hide_render" for d in ad.drivers):
            o.driver_remove("hide_render")       # a driver would override the keys (floating-head bug)
        o.hide_render = before[o.name]; o.keyframe_insert("hide_render", frame=f0 - 1)
        o.hide_render = True; o.keyframe_insert("hide_render", frame=f0)
        o.hide_render = True; o.keyframe_insert("hide_render", frame=f1)
        o.hide_render = after[o.name]; o.keyframe_insert("hide_render", frame=f1 + 1)


def fix_clips_in_shot(rigs, solids, f0, f1, step=2):
    clips = find_clips(rigs, solids, f0, f1, step=step)
    done = set()
    for r, s, fa, fb in clips:
        if r in done:
            continue
        hide_in_range(bpy.data.objects[r], f0, f1)
        done.add(r)
        print("CLIPFIX hide %s for f%d-%d (inside %s f%d-%d)" % (r, f0, f1, s, fa, fb))
    return clips
