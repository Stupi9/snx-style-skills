# cast.py — the story's people, built the same way in every scene (same seed, size, clothes, hair, skin)
import math, random
import bpy
import bd

CAST = {
    # name: height m, skin, hair/hat, clothes (style, coat, trim, pants, (shoe, sole), boots), base face
    "Sam":    dict(h=1.42, skin="#E8B48C", hair=("rbx", "Man_238", "Brown_Hair", None), hat=None,
                   clothes=("hoodie", "#3F7FD8", "#F2F2F2", "#2E3A52", ("#F4F4F4", "#D8D8D8"), False), face="Friendly Smile.png"),
    "Noah":   dict(h=1.02, skin="#F2D3B8", hair=None, hat="#F2A23A",
                   clothes=("sweater", "#9CC7F0", "#FFFFFF", "#7FA8D8", ("#F2F2F2", "#CCCCCC"), False), face="Friendly Smile.png"),
    "Mom":    dict(h=1.70, skin="#E8B48C", hair=("rbx", "Woman_239", "Chestnut_Bun", None), hat=None,
                   clothes=("sweater", "#C8453E", "#F2E2C8", "#2E3442", ("#3A2A22", "#1E1612"), False), face="Woman Face.png"),
    "Dad":    dict(h=1.82, skin="#E0A878", hair=("rbx", "Man_238", "Brown_Hair", "dark"), hat=None,
                   clothes=("flannel", "#4E6E3A", "#2A2A2A", "#33405A", ("#5A3A22", "#2A1A10"), True), face="Man Face.png"),
    "Doctor": dict(h=1.78, skin="#C88A5A", hair=("rbx", "Man_238", "Brown_Hair", "gray"), hat=None,
                   clothes=("parka", "#F4F4F4", "#7FB4D8", "#3A4A6A", ("#222222", "#111111"), False), face="Concerned.png"),
}


def make(name, coll, faces=None, tag=None, party_hat=None):
    """spawn a cast member. faces: ((png, frame), ...) chain; tag: unique object name (default = name)."""
    spec = CAST[name]
    nm = tag or name
    a = bd.spawn_char(nm, coll, spec["h"], skin=spec["skin"], shirt="#888888", pants="#444444",
                      hat=spec["hat"], hair=spec["hair"], faces=faces or ((spec["face"], 1),))
    st, coat, trim, pants, shoe, boots = spec["clothes"]
    try:
        import mod_clothes
        mod_clothes.dress(a, style=st, coat=coat, trim=trim, pants=pants, shoe=shoe, boots=boots, seed=sum(map(ord, name)))
    except Exception as e:
        print("dress failed", name, e)
    if party_hat:
        add_party_hat(a, nm, coll, party_hat)
    return a


def add_party_hat(a, nm, coll, col):
    s0 = tuple(a.scale)
    a.scale = (1, 1, 1); bpy.context.view_layer.update()
    head = bpy.data.objects.get(nm + "_Head")
    acc = bd.party_hat(nm, coll, col, "#FFFFFF")
    bpy.context.view_layer.update()
    if head:
        for o in acc:
            o.parent = head; o.matrix_parent_inverse = head.matrix_world.inverted()
    a.scale = s0
    return acc


def hold(arm):
    """constant (stepped) object-level location/rotation keys: characters jump between set-ups at cuts, never glide."""
    for fc in bd.FC(arm):
        if not fc.data_path.startswith("pose.bones"):
            for k in fc.keyframe_points:
                k.interpolation = 'CONSTANT'


def head_beats(a, beats, F):
    for t, (p, y, r) in beats:
        bd.pose(a, F(t), {"Head": (p, y, r)})


SIT = {"Upperleg.L": (90, 0, 0), "Upperleg.R": (90, 0, 0), "Lowerleg.L": (-88, 0, 0), "Lowerleg.R": (-88, 0, 0)}
SIT_BED = {"Upperleg.L": (90, 0, 2), "Upperleg.R": (90, 0, -2), "Lowerleg.L": (0, 0, 0), "Lowerleg.R": (0, 0, 0)}


def seat_offset(arm):
    """height of the hip pivot above the soles at rest (m): sitting characters are placed with the origin this far
    below the seat top so the bottom of the torso rests on the seat."""
    return 0.0
