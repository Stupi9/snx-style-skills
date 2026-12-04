# mod_clothes.py — "real Roblox avatar" classic-clothing look for the R6 Starter Blocky rig, done in the shader
# (no UV templates needed): quilted puffer bands with baked-looking shading, zips, cuffs, collars, hoods,
# pants with painted sneakers/boots, crevice darkening (AO), fabric micro-normal and a light plastic sheen.
import math, random
import bpy
import bd

_CACHE = {}


def _n(nt, t, **kw):
    n = nt.nodes.new(t)
    for k, v in kw.items():
        setattr(n, k, v)
    return n


def _math(nt, op, a=None, b=None, clamp=False):
    m = nt.nodes.new("ShaderNodeMath"); m.operation = op; m.use_clamp = clamp
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            m.inputs[i].default_value = v
        else:
            nt.links.new(v, m.inputs[i])
    return m.outputs[0]


def _mixc(nt, fac, a, b, blend='MIX'):
    m = nt.nodes.new("ShaderNodeMix"); m.data_type = 'RGBA'; m.blend_type = blend
    if isinstance(fac, (int, float)):
        m.inputs["Factor"].default_value = fac
    else:
        nt.links.new(fac, m.inputs["Factor"])
    for k, v in (("A", a), ("B", b)):
        s = bd.MIXC(m, k)
        if isinstance(v, tuple):
            s.default_value = v if len(v) == 4 else (*v, 1)
        else:
            nt.links.new(v, s)
    return bd.MIXC(m, "Result")


def _base(name):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree
    bs = nt.nodes["Principled BSDF"]
    bs.inputs["Roughness"].default_value = 0.52
    if "Specular IOR Level" in bs.inputs:
        bs.inputs["Specular IOR Level"].default_value = 0.35
    if "Coat Weight" in bs.inputs:
        bs.inputs["Coat Weight"].default_value = 0.08
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ"); nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    nsep = nt.nodes.new("ShaderNodeSeparateXYZ"); nt.links.new(tc.outputs["Normal"], nsep.inputs[0])
    return m, nt, bs, tc, sep, nsep


def _finish(nt, bs, col, height, tc, ao_dist=0.12, bump=0.35):
    # crevice darkening like baked template shading
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion"); ao.inputs["Distance"].default_value = ao_dist; ao.samples = 8
    nt.links.new(col, ao.inputs["Color"])
    aof2 = nt.nodes.new("ShaderNodeMath"); aof2.operation = 'MULTIPLY_ADD'
    nt.links.new(ao.outputs["AO"], aof2.inputs[0]); aof2.inputs[1].default_value = 0.45; aof2.inputs[2].default_value = 0.55
    shaded = _mixc(nt, 1.0, col, aof2.outputs[0], blend='MULTIPLY')
    nt.links.new(shaded, bs.inputs["Base Color"])
    # fabric micro normal (knit texture if available) + puffer/seam bump
    bmp = nt.nodes.new("ShaderNodeBump"); bmp.inputs["Strength"].default_value = bump; bmp.inputs["Distance"].default_value = 0.02
    if height is not None:
        nt.links.new(height, bmp.inputs["Height"])
    p = bd.tex("Fabric004", "NormalGL")
    if not p:
        bd.missing_tex("Fabric004")     # optional knit detail: clothes still work without it
    if p:
        ti = nt.nodes.new("ShaderNodeTexImage"); ti.image = bpy.data.images.load(p, check_existing=True)
        ti.image.colorspace_settings.name = 'Non-Color'; ti.projection = 'BOX'; ti.projection_blend = 0.3
        mp = nt.nodes.new("ShaderNodeMapping"); mp.inputs["Scale"].default_value = (5.0, 5.0, 5.0)
        nt.links.new(tc.outputs["Object"], mp.inputs["Vector"]); nt.links.new(mp.outputs["Vector"], ti.inputs["Vector"])
        nm = nt.nodes.new("ShaderNodeNormalMap"); nm.inputs["Strength"].default_value = 0.6
        nt.links.new(ti.outputs["Color"], nm.inputs["Color"]); nt.links.new(nm.outputs["Normal"], bmp.inputs["Normal"])
    nt.links.new(bmp.outputs["Normal"], bs.inputs["Normal"])


def coat_material(style, coat, trim, part="torso"):
    """style: puffer | parka | hoodie | sweater | flannel | party ; part: torso | arm"""
    key = ("coat", style, coat, trim, part)
    if key in _CACHE:
        return _CACHE[key]
    m, nt, bs, tc, sep, nsep = _base("Cloth_%s_%s_%s" % (style, part, coat.strip("#")))
    C = bd.hexcol(coat)
    D = tuple(c * 0.55 for c in C[:3]) + (1,)
    T = bd.hexcol(trim)
    z = sep.outputs["Y"]; x = sep.outputs["X"]      # rig parts: local +Y is up, local -Z is the front
    height = None
    if style in ("puffer", "parka"):
        n = 5.0 if part == "torso" else 6.0
        f = _math(nt, 'FRACT', _math(nt, 'MULTIPLY', z, n))
        bulge = _math(nt, 'SINE', _math(nt, 'MULTIPLY', f, math.pi))              # 0 at seams, 1 mid-band
        shade = _math(nt, 'MULTIPLY_ADD', bulge, 0.35)                                # 0..0.35
        shade = _math(nt, 'ADD', shade, 0.65)
        cnode = nt.nodes.new("ShaderNodeCombineColor")
        for i in range(3):
            nt.links.new(shade, cnode.inputs[i])
        col = _mixc(nt, 1.0, C, cnode.outputs[0], 'MULTIPLY')
        seamline = _math(nt, 'LESS_THAN', _math(nt, 'MINIMUM', f, _math(nt, 'SUBTRACT', 1.0, f)), 0.035)
        col = _mixc(nt, _math(nt, 'MULTIPLY', seamline, 0.55), col, (0, 0, 0, 1))
        height = bulge
    elif style == "sweater":
        rib = _math(nt, 'SINE', _math(nt, 'MULTIPLY', x, 90.0))
        shade = _math(nt, 'MULTIPLY_ADD', rib, 0.06)
        shade = _math(nt, 'ADD', shade, 0.92)
        cnode = nt.nodes.new("ShaderNodeCombineColor")
        for i in range(3):
            nt.links.new(shade, cnode.inputs[i])
        col = _mixc(nt, 1.0, C, cnode.outputs[0], 'MULTIPLY')
        # knit band across the chest
        band = _math(nt, 'MULTIPLY', _math(nt, 'GREATER_THAN', z, 0.55), _math(nt, 'LESS_THAN', z, 0.68))
        col = _mixc(nt, band, col, T)
        height = rib
    elif style == "flannel":
        gx = _math(nt, 'GREATER_THAN', _math(nt, 'FRACT', _math(nt, 'MULTIPLY', x, 7.0)), 0.62)
        gz = _math(nt, 'GREATER_THAN', _math(nt, 'FRACT', _math(nt, 'MULTIPLY', z, 7.0)), 0.62)
        both = _math(nt, 'MAXIMUM', gx, gz)
        col = _mixc(nt, _math(nt, 'MULTIPLY', both, 0.6), C, D)
        col = _mixc(nt, _math(nt, 'MULTIPLY', _math(nt, 'MULTIPLY', gx, gz), 0.6), col, (0.08, 0.08, 0.08, 1))
    else:   # hoodie / party: flat colour with a kangaroo pocket / print area on the front
        col = _mixc(nt, 0.0, C, C)
    if part == "torso":
        front = _math(nt, 'LESS_THAN', nsep.outputs["Z"], -0.5)
        if style in ("puffer", "parka", "hoodie"):
            zip_ = _math(nt, 'LESS_THAN', _math(nt, 'ABSOLUTE', _math(nt, 'SUBTRACT', x, 0.5)), 0.012)
            col = _mixc(nt, _math(nt, 'MULTIPLY', zip_, front), col, (0.85, 0.85, 0.88, 1) if style != "hoodie" else T)
        if style == "hoodie":
            pocket = _math(nt, 'MULTIPLY', _math(nt, 'MULTIPLY', _math(nt, 'LESS_THAN', _math(nt, 'ABSOLUTE', _math(nt, 'SUBTRACT', x, 0.5)), 0.28),
                                                     _math(nt, 'MULTIPLY', _math(nt, 'GREATER_THAN', z, 0.08), _math(nt, 'LESS_THAN', z, 0.36))), front)
            col = _mixc(nt, _math(nt, 'MULTIPLY', pocket, 0.25), col, (0, 0, 0, 1))
        if style == "party":
            dot = nt.nodes.new("ShaderNodeTexVoronoi"); dot.inputs["Scale"].default_value = 9.0
            nt.links.new(tc.outputs["Object"], dot.inputs["Vector"])
            dm = _math(nt, 'LESS_THAN', dot.outputs["Distance"], 0.16)
            col = _mixc(nt, dm, col, T)
        # collar / hood rim at the top, darker hem at the bottom
        collar = _math(nt, 'GREATER_THAN', z, 0.9)
        col = _mixc(nt, collar, col, T if style == "parka" else D)
        hem = _math(nt, 'LESS_THAN', z, 0.06)
        col = _mixc(nt, _math(nt, 'MULTIPLY', hem, 0.7), col, D)
        # hood draped on the upper back
        if style in ("hoodie", "parka", "puffer"):
            back = _math(nt, 'GREATER_THAN', nsep.outputs["Z"], 0.5)
            hood = _math(nt, 'MULTIPLY', back, _math(nt, 'MULTIPLY', _math(nt, 'GREATER_THAN', z, 0.62),
                                                      _math(nt, 'LESS_THAN', _math(nt, 'ABSOLUTE', _math(nt, 'SUBTRACT', x, 0.5)), 0.33)))
            col = _mixc(nt, _math(nt, 'MULTIPLY', hood, 0.55), col, D)
    else:
        cuff = _math(nt, 'MULTIPLY', _math(nt, 'GREATER_THAN', z, 0.1), _math(nt, 'LESS_THAN', z, 0.18))
        col = _mixc(nt, cuff, col, T if style in ("parka", "sweater") else D)
        mitten = _math(nt, 'LESS_THAN', z, 0.1)
        col = _mixc(nt, mitten, col, (0.06, 0.06, 0.07, 1) if style != "party" else (0.9, 0.75, 0.62, 1))
    _finish(nt, bs, col, height, tc)
    _CACHE[key] = m
    return m


def pants_material(pants, shoe, sole, boots=False):
    key = ("pants", pants, shoe, sole, boots)
    if key in _CACHE:
        return _CACHE[key]
    m, nt, bs, tc, sep, nsep = _base("Pants_%s_%s" % (pants.strip("#"), shoe.strip("#")))
    P = bd.hexcol(pants); S = bd.hexcol(shoe); O = bd.hexcol(sole)
    z = sep.outputs["Y"]; x = sep.outputs["X"]
    seam = _math(nt, 'LESS_THAN', _math(nt, 'ABSOLUTE', _math(nt, 'SUBTRACT', x, 0.5)), 0.01)
    col = _mixc(nt, _math(nt, 'MULTIPLY', seam, 0.35), P, (0, 0, 0, 1))
    top = 0.3 if boots else 0.2
    shoe_m = _math(nt, 'LESS_THAN', z, top)
    col = _mixc(nt, shoe_m, col, S)
    cuff = _math(nt, 'MULTIPLY', _math(nt, 'GREATER_THAN', z, top), _math(nt, 'LESS_THAN', z, top + 0.035))
    col = _mixc(nt, _math(nt, 'MULTIPLY', cuff, 0.5), col, (0, 0, 0, 1))
    sole_m = _math(nt, 'LESS_THAN', z, 0.045)
    col = _mixc(nt, sole_m, col, O)
    front = _math(nt, 'LESS_THAN', nsep.outputs["Z"], -0.5)
    lace = _math(nt, 'MULTIPLY', _math(nt, 'MULTIPLY', front, shoe_m),
                 _math(nt, 'MULTIPLY', _math(nt, 'LESS_THAN', _math(nt, 'ABSOLUTE', _math(nt, 'SUBTRACT', x, 0.5)), 0.12),
                       _math(nt, 'GREATER_THAN', z, 0.08)))
    col = _mixc(nt, _math(nt, 'MULTIPLY', lace, 0.35), col, (0, 0, 0, 1))
    _finish(nt, bs, col, None, tc, bump=0.1)
    _CACHE[key] = m
    return m


COATS = ["#2F6BD8", "#D9473F", "#F2C230", "#3FA36B", "#8E5BD0", "#E86A2C", "#2CB5C8", "#D94A8A", "#4A4F5A", "#F2F2F2", "#7A4A2E", "#1F2A44"]
TRIMS = ["#F2F2F2", "#1E1E24", "#F2C230", "#D9473F", "#9EC9FF"]
PANTS = ["#23242C", "#2E3E6A", "#3A3A48", "#4A3A2E", "#1B1B20", "#5A5F6A", "#3B5BA5"]
SHOES = [("#F4F4F4", "#D94A3A"), ("#F4F4F4", "#2F6BD8"), ("#2A2A2E", "#F4F4F4"), ("#8E5BD0", "#F4F4F4"), ("#7A4A2E", "#2A2A2E"), ("#F4F4F4", "#3FA36B")]
STYLES = ["puffer", "puffer", "parka", "hoodie", "sweater", "flannel", "party"]


def dress(arm, style=None, coat=None, trim=None, pants=None, shoe=None, boots=None, seed=0, white_head=None):
    r = random.Random(seed)
    style = style or r.choice(STYLES)
    coat = coat or r.choice(COATS)
    trim = trim or r.choice(TRIMS)
    pants = pants or r.choice(PANTS)
    sh = shoe or r.choice(SHOES)
    boots = (r.random() < 0.3) if boots is None else boots
    mt = coat_material(style, coat, trim, "torso")
    ma = coat_material(style, coat, trim, "arm")
    mp = pants_material(pants, sh[0], sh[1], boots)
    name = arm.name[:-4] if arm.name.endswith("_Rig") else arm.name
    for o in arm.children_recursive:
        if o.type != 'MESH':
            continue
        base = o.name[len(name) + 1:] if o.name.startswith(name + "_") else o.name
        tgt = mt if base.startswith("Torso") else ma if "Arm" in base else mp if "Leg" in base else None
        if tgt is None:
            continue
        for i in range(len(o.data.materials)):
            o.material_slots[i].link = 'OBJECT'
            o.material_slots[i].material = tgt
    if white_head:
        hd = bpy.data.objects.get(name + "_Head")
        if hd:
            hd.color = (0.93, 0.93, 0.95, 1)
    return style
