# mod_town.py — the snowy birthday town at blue hour (street, houses, trees, fences, sky, moon)
import math, os, random, sys
import bpy
from mathutils import Vector
import bd

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import snx_config as cfg

# Prop slots: set them in snx_config.json, e.g. "props": {"house_a": "C:/.../my_house.glb"}. Any free model works
# (Poly Haven, Sketchfab CC0/CC-BY: credit CC-BY authors). An empty slot gets a simple procedural stand-in.
SLOTS = {
    "house_a": "a two-storey suburban house .glb, front facing -Y",
    "house_b": "a second, different family house .glb, front facing -Y",
    "pines": "a pine / conifer tree or small pine cluster .glb (bark + branch meshes are kept if named so)",
    "oaks": "a bare winter oak tree .glb (meshes with 'bare' materials are kept if present), scaled to 9 m",
    "fence": "one low wooden picket fence segment .glb, running along its Y axis, scaled to 0.95 m high",
    "mailbox": "a US-style mailbox on a post .glb, scaled to 1.25 m high",
    "cars": "a parked car or car pack .glb (in a pack, the cars at x > 3 m are used)",
}

# street geometry (matches scene1): road y -6.5..-0.45 at z 0; sidewalks z 0.15; lawns z 0.16
ROAD_Y = (-6.5, -0.45)
N_WALK = (-0.25, 2.0)
S_WALK = (-8.9, -6.7)


def night_sky(moon_dir=(0.93, 0.18, 0.32), cam_strength=1.0, light_strength=0.35,
              zenith="#1E2150", mid="#4B4680", horizon="#9C86B0", glow="#E8A98A", glow_dir=(1.0, -0.15, 0.0)):
    """procedural blue-hour sky: lavender gradient, warm horizon glow toward +X (sunrise side), stars, moon + halo.
    Camera rays see the full sky; everything else is lit by a dimmer copy (light_strength)."""
    W = bpy.data.worlds.new("NightSky"); bpy.context.scene.world = W
    W.use_nodes = True
    nt = W.node_tree; N, L = nt.nodes, nt.links
    for x in list(N):
        if x.type != 'OUTPUT_WORLD':
            N.remove(x)
    out = [x for x in N if x.type == 'OUTPUT_WORLD'][0]
    tc = N.new("ShaderNodeTexCoord")
    dirn = N.new("ShaderNodeVectorMath"); dirn.operation = 'NORMALIZE'; L.new(tc.outputs["Generated"], dirn.inputs[0])
    sep = N.new("ShaderNodeSeparateXYZ"); L.new(dirn.outputs[0], sep.inputs[0])
    # vertical gradient
    mr = N.new("ShaderNodeMapRange"); mr.inputs["From Min"].default_value = -0.08; mr.inputs["From Max"].default_value = 0.75
    L.new(sep.outputs["Z"], mr.inputs["Value"])
    ramp = N.new("ShaderNodeValToRGB"); cr = ramp.color_ramp
    cr.elements[0].position = 0.0; cr.elements[0].color = bd.hexcol(horizon)
    cr.elements[1].position = 1.0; cr.elements[1].color = bd.hexcol(zenith)
    e = cr.elements.new(0.28); e.color = bd.hexcol(mid)
    L.new(mr.outputs[0], ramp.inputs[0])
    # warm horizon glow (the coming sunrise) toward glow_dir
    gd = Vector(glow_dir).normalized()
    dg = N.new("ShaderNodeVectorMath"); dg.operation = 'DOT_PRODUCT'; dg.inputs[1].default_value = gd
    L.new(dirn.outputs[0], dg.inputs[0])
    gmr = N.new("ShaderNodeMapRange"); gmr.inputs["From Min"].default_value = 0.2; gmr.inputs["From Max"].default_value = 1.0
    L.new(dg.outputs["Value"], gmr.inputs["Value"])
    low = N.new("ShaderNodeMapRange"); low.inputs["From Min"].default_value = 0.35; low.inputs["From Max"].default_value = -0.02
    L.new(sep.outputs["Z"], low.inputs["Value"])
    gm = N.new("ShaderNodeMath"); gm.operation = 'MULTIPLY'; L.new(gmr.outputs[0], gm.inputs[0]); L.new(low.outputs[0], gm.inputs[1])
    gp = N.new("ShaderNodeMath"); gp.operation = 'POWER'; gp.inputs[1].default_value = 1.6; L.new(gm.outputs[0], gp.inputs[0])
    gmix = N.new("ShaderNodeMix"); gmix.data_type = 'RGBA'; gmix.blend_type = 'MIX'
    L.new(gp.outputs[0], gmix.inputs["Factor"]); L.new(ramp.outputs["Color"], bd.MIXC(gmix, "A")); bd.MIXC(gmix, "B").default_value = bd.hexcol(glow)
    # stars (only above the horizon)
    vor = N.new("ShaderNodeTexVoronoi"); vor.inputs["Scale"].default_value = 520.0
    L.new(dirn.outputs[0], vor.inputs["Vector"])
    st = N.new("ShaderNodeMapRange"); st.inputs["From Min"].default_value = 0.06; st.inputs["From Max"].default_value = 0.0
    st.inputs["To Max"].default_value = 3.0
    L.new(vor.outputs["Distance"], st.inputs["Value"])
    hz = N.new("ShaderNodeMapRange"); hz.inputs["From Min"].default_value = 0.12; hz.inputs["From Max"].default_value = 0.4
    L.new(sep.outputs["Z"], hz.inputs["Value"])
    stm = N.new("ShaderNodeMath"); stm.operation = 'MULTIPLY'; L.new(st.outputs[0], stm.inputs[0]); L.new(hz.outputs[0], stm.inputs[1])
    # moon disc + halo
    md = Vector(moon_dir).normalized()
    dm = N.new("ShaderNodeVectorMath"); dm.operation = 'DOT_PRODUCT'; dm.inputs[1].default_value = md
    L.new(dirn.outputs[0], dm.inputs[0])
    disc = N.new("ShaderNodeMapRange"); disc.inputs["From Min"].default_value = 0.99955; disc.inputs["From Max"].default_value = 0.99975
    disc.inputs["To Max"].default_value = 14.0; L.new(dm.outputs["Value"], disc.inputs["Value"])
    halo = N.new("ShaderNodeMapRange"); halo.inputs["From Min"].default_value = 0.985; halo.inputs["From Max"].default_value = 1.0
    L.new(dm.outputs["Value"], halo.inputs["Value"])
    hp = N.new("ShaderNodeMath"); hp.operation = 'POWER'; hp.inputs[1].default_value = 4.0; L.new(halo.outputs[0], hp.inputs[0])
    hs = N.new("ShaderNodeMath"); hs.operation = 'MULTIPLY'; hs.inputs[1].default_value = 0.45; L.new(hp.outputs[0], hs.inputs[0])
    add1 = N.new("ShaderNodeMath"); add1.operation = 'ADD'; L.new(stm.outputs[0], add1.inputs[0]); L.new(disc.outputs[0], add1.inputs[1])
    add2 = N.new("ShaderNodeMath"); add2.operation = 'ADD'; L.new(add1.outputs[0], add2.inputs[0]); L.new(hs.outputs[0], add2.inputs[1])
    moonc = N.new("ShaderNodeMix"); moonc.data_type = 'RGBA'; moonc.blend_type = 'ADD'
    L.new(add2.outputs[0], moonc.inputs["Factor"]); L.new(bd.MIXC(gmix, "Result"), bd.MIXC(moonc, "A"))
    bd.MIXC(moonc, "B").default_value = (0.9, 0.93, 1.0, 1)
    bg_cam = N.new("ShaderNodeBackground"); bg_cam.inputs["Strength"].default_value = cam_strength
    L.new(bd.MIXC(moonc, "Result"), bg_cam.inputs["Color"])
    bg_lit = N.new("ShaderNodeBackground"); bg_lit.inputs["Strength"].default_value = light_strength
    L.new(bd.MIXC(gmix, "Result"), bg_lit.inputs["Color"])
    lp = N.new("ShaderNodeLightPath")
    ms = N.new("ShaderNodeMixShader")
    L.new(lp.outputs["Is Camera Ray"], ms.inputs["Fac"]); L.new(bg_lit.outputs[0], ms.inputs[1]); L.new(bg_cam.outputs[0], ms.inputs[2])
    L.new(ms.outputs[0], out.inputs["Surface"])
    # moon lamp: cool backlight with long crisp shadows toward the camera (camera mostly looks +X)
    ld = bpy.data.lights.new("Moon", 'SUN'); ld.energy = 1.1; ld.angle = math.radians(0.6)
    ld.color = (0.74, 0.82, 1.0)
    mo = bpy.data.objects.new("Moon", ld); bpy.context.scene.collection.objects.link(mo)
    mo.rotation_euler = (-md).to_track_quat('-Z', 'Y').to_euler()
    return W, mo


def ground(c, x0=-70, x1=140):
    M_SNOW = bd.pbr("SnowGround", "Snow006", scale=2.5, bump=0.6)
    M_ASPH = bd.pbr("Asphalt", "Asphalt015", scale=3.0, tint=(0.26, 0.26, 0.3, 1), snow=0.12)
    M_CONC = bd.pbr("Sidewalk", "Concrete012", scale=2.0, tint=(1.0, 1.0, 1.0, 1), snow=0.6)
    M_CURB = bd.pbr("Curb", "Concrete012", scale=1.0, tint=(1.1, 1.1, 1.08, 1), snow=0.9)
    M_LINE = bd.flat("RoadLine", "#E8C23A", rough=0.6)
    xr = min(x1, 56.0)                                    # road ends at the tower plaza
    bd.box("Road", c, x0, xr, ROAD_Y[0], ROAD_Y[1], -0.05, 0.0, M_ASPH)
    bd.box("CurbN", c, x0, x1, -0.45, -0.25, -0.05, 0.15, M_CURB)
    bd.box("WalkN", c, x0, x1, N_WALK[0], N_WALK[1], -0.05, 0.15, M_CONC)
    bd.box("LawnN", c, x0, x1, 2.0, 120, -0.05, 0.16, M_SNOW)
    bd.box("CurbS", c, x0, x1, -6.7, -6.5, -0.05, 0.15, M_CURB)
    bd.box("WalkS", c, x0, x1, S_WALK[0], S_WALK[1], -0.05, 0.15, M_CONC)
    bd.box("LawnS", c, x0, x1, -120, -8.9, -0.05, 0.16, M_SNOW)
    M_PAVE = bd.pbr("Plaza", "PavingStones138", scale=1.5, tint=(0.85, 0.82, 0.8, 1), snow=0.5) if bd.tex("PavingStones138", "Color") \
        else bd.pbr("Plaza", "Concrete012", scale=1.0, tint=(0.8, 0.78, 0.76, 1), snow=0.5)
    bd.box("Plaza", c, xr, x1, ROAD_Y[0], ROAD_Y[1], -0.05, 0.02, M_PAVE)
    dashes = []
    for i in range(int(x0 / 4), int(xr / 4)):
        dashes.append(bd.box("Dash%d" % i, c, i * 4.0, i * 4.0 + 2.0, -3.55, -3.4, 0.0, 0.004, M_LINE))
    return M_SNOW


# ---------------------------------------------------------------- props: a slot file, else a procedural stand-in
def _prop(slot, name, c, standin, test=None, **kw):
    """(root, size) for a prop slot. With a file: bd.import_glb (test = keep filter, only applied when at least
    one imported mesh passes it, so another model is kept whole). Without one: standin(name, c)."""
    p = cfg.asset(slot)
    if p:
        before = set(bpy.data.objects)
        st = {}

        def keep(o):
            if "on" not in st:
                st["on"] = any(test(x) for x in bpy.data.objects if x not in before and x.type == 'MESH')
            return test(o) if st["on"] else True
        root, size = bd.import_glb(p, name, c, keep=keep if test else None, **kw)
        if any(o.type == 'MESH' for o in root.children_recursive):
            return root, size
        bpy.data.objects.remove(root)           # import failed (bd printed why): use the stand-in
    else:
        given = (cfg.load().get("props") or {}).get(slot)
        cfg.missing("prop slot '%s' (%s)%s" % (slot, SLOTS[slot], (": file not found " + str(given)) if given else ""),
                    'stand-in used; set "props": {"%s": "<file>"} in snx_config.json - %s' % (slot, cfg.download_for("props")))
    root, size = standin(name, c)
    root.location = kw.get("loc", (0, 0, 0))
    root.rotation_euler = (0, 0, kw.get("rotz", 0.0))
    return root, size


def _mat(name, col, rough=0.7, emit=0.0, emit_col=None, snow=0.0, metal=0.0):
    m = bpy.data.materials.get(name)
    if m is None:
        m = bd.flat(name, col, rough=rough, emit=emit, emit_col=emit_col, metal=metal)
        if snow:
            bd.add_snowcap(m, snow)
    return m


class _Parts:
    """stand-in geometry in a template's local space; one mesh object per material."""

    def __init__(self):
        self.d = {}

    def add(self, k, verts, faces):
        V, F = self.d.setdefault(k, ([], []))
        o = len(V)
        V.extend(tuple(v) for v in verts)
        F.extend(tuple(i + o for i in f) for f in faces)

    def box(self, k, x0, x1, y0, y1, z0, z1):
        self.add(k, [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
                 [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])

    def gable(self, k, x0, x1, y0, y1, z0, z1):
        """triangular prism, ridge along X over the middle of y0..y1."""
        ym = (y0 + y1) / 2
        self.add(k, [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, ym, z1), (x1, ym, z1)],
                 [(0, 3, 2, 1), (0, 1, 5, 4), (2, 3, 4, 5), (1, 2, 5), (3, 0, 4)])

    def slab(self, k, x0, x1, a, b, t):
        """roof slab across x0..x1 from (y, z) point a up to b, thickness t on the upper side."""
        s = Vector((0, b[0] - a[0], b[1] - a[1])).normalized()
        n = Vector((0, -s.z, s.y))
        if n.z < 0:
            n = -n
        P = [Vector((x0, a[0], a[1])), Vector((x1, a[0], a[1])), Vector((x1, b[0], b[1])), Vector((x0, b[0], b[1]))]
        self.add(k, P + [q + n * t for q in P], [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])

    def tube(self, k, p0, p1, r0, r1, n=8):
        """tapered tube (r1 = 0: cone) between two points, capped."""
        p0, p1 = Vector(p0), Vector(p1)
        ax = (p1 - p0).normalized()
        t = ax.orthogonal().normalized()
        b = ax.cross(t)

        def ring(p, r):
            return [p + (t * math.cos(2 * math.pi * i / n) + b * math.sin(2 * math.pi * i / n)) * r for i in range(n)]
        V = ring(p0, r0)
        F = [tuple(range(n))]
        if r1 > 1e-6:
            V += ring(p1, r1)
            F += [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)] + [tuple(range(n, 2 * n))]
        else:
            V.append(p1)
            F += [(i, (i + 1) % n, n) for i in range(n)]
        self.add(k, V, F)

    def build(self, name, c, mats):
        import bmesh
        root = bpy.data.objects.new(name, None)
        c.objects.link(root)
        for k, (V, F) in self.d.items():
            me = bpy.data.meshes.new("%s_%s" % (name, k))
            me.from_pydata(V, [], F)
            bm = bmesh.new(); bm.from_mesh(me)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
            bm.to_mesh(me); bm.free()
            me.materials.append(mats[k])
            o = bpy.data.objects.new("%s_%s" % (name, k), me)
            c.objects.link(o)
            o.parent = root
        return root


def _house_standin(kind):
    """simple house (A: two storeys, B: one storey + garage). Front faces local -Y, front wall at y -9.4,
    so the front steps meet the garden path of the street layout."""
    def make(name, c):
        P = _Parts()
        yf, yb = -9.4, -0.6
        ym = (yf + yb) / 2
        if kind == "A":
            x0, x1, zw, zr, wall, door = -5.5, 5.5, 6.0, 9.0, "sidingA", "doorA"
        else:
            x0, x1, zw, zr, wall, door = -6.5, 2.5, 3.6, 6.4, "sidingB", "doorB"
        P.box("base", x0 - 0.15, x1 + 0.15, yf - 0.15, yb + 0.15, -0.05, 0.45)
        P.box(wall, x0, x1, yf, yb, 0.45, zw)
        P.gable(wall, x0, x1, yf, yb, zw, zr - 0.15)                      # gable end walls
        for ya in (yf, yb):                                                # two roof slabs with overhang
            s = Vector((ym - ya, zr - zw)).normalized()
            P.slab("roof", x0 - 0.45, x1 + 0.45, (ya - s.x * 0.7, zw - s.y * 0.7), (ym, zr), 0.22)

        def window(x, z0, z1, lit, face=yf, w=0.55):
            P.box("trim", x - w - 0.1, x + w + 0.1, face - 0.05, face + 0.01, z0 - 0.1, z1 + 0.1)
            P.box("glassLit" if lit else "glassDark", x - w, x + w, face - 0.08, face, z0, z1)
        dx = 0.0 if kind == "A" else -1.6
        P.box("trim", dx - 0.67, dx + 0.67, yf - 0.05, yf + 0.01, 0.45, 2.87)
        P.box(door, dx - 0.55, dx + 0.55, yf - 0.09, yf, 0.45, 2.75)
        P.box("base", dx - 1.3, dx + 1.3, yf - 1.2, yf, -0.05, 0.45)       # front steps
        P.box("path", dx - 0.7, dx + 0.7, -10.6, yf - 1.2, -0.05, 0.02)    # walk to the street path
        if kind == "A":
            for x, lit in ((-4.0, False), (-2.3, True), (2.3, True), (4.0, False)):
                window(x, 1.3, 2.7, lit)
            for x, lit in ((-4.0, False), (-1.4, False), (1.4, True), (4.0, False)):
                window(x, 3.7, 5.1, lit)
            P.box("trim", -1.6, 1.6, yf - 1.5, yf, 3.0, 3.15)               # porch roof + posts
            for x in (-1.45, 1.45):
                P.box("trim", x - 0.07, x + 0.07, yf - 1.42, yf - 1.28, 0.45, 3.0)
            P.box("brick", x1 - 2.1, x1 - 1.3, ym + 0.6, ym + 1.4, zw, zr + 1.0)
        else:
            for x, lit in ((-5.0, False), (-3.4, True), (0.6, True)):
                window(x, 1.2, 2.6, lit)
            gx0, gx1, gy = x1, 6.8, yf + 1.0                                # garage
            P.box("base", gx0, gx1 + 0.15, gy - 0.15, yb + 0.15, -0.05, 0.45)
            P.box(wall, gx0, gx1, gy, yb, 0.45, 3.2)
            P.gable(wall, gx0, gx1, gy, yb, 3.2, 4.9)
            gym = (gy + yb) / 2
            for ya in (gy, yb):
                s = Vector((gym - ya, 5.0 - 3.2)).normalized()
                P.slab("roof", gx0 - 0.1, gx1 + 0.35, (ya - s.x * 0.5, 3.2 - s.y * 0.5), (gym, 5.0), 0.2)
            P.box("garage", gx0 + 0.5, gx1 - 0.5, gy - 0.06, gy, 0.45, 2.7)
            P.box("path", gx0 + 0.4, gx1 - 0.4, -10.6, gy, -0.05, 0.02)
        mats = {"base": _mat("Town_Base", "#6F6A64", 0.85, snow=1.0), "sidingA": _mat("Town_SidingA", "#8FA6BE", 0.8),
                "sidingB": _mat("Town_SidingB", "#D8C9A8", 0.8), "roof": _mat("Town_Roof", "#3A3F4C", 0.75, snow=1.0),
                "trim": _mat("Town_Trim", "#EEEDE6", 0.6, snow=1.0), "doorA": _mat("Town_DoorA", "#8E2F2B", 0.5),
                "doorB": _mat("Town_DoorB", "#2F4F7A", 0.5), "brick": _mat("Town_Chimney", "#8A4A3A", 0.9, snow=1.0),
                "glassLit": _mat("Town_WindowLit", "#FFC780", 0.4, emit=4.0, emit_col="#FFB866"),
                "glassDark": _mat("Town_WindowDark", "#23324A", 0.15), "garage": _mat("Town_Garage", "#E4E2DA", 0.6),
                "path": _mat("Town_Path", "#9A9794", 0.8, snow=0.6)}
        root = P.build(name, c, mats)
        return root, Vector((x1 - x0 + 0.9, yb - yf + 1.0, zr))
    return make


def _pine_standin(name, c):
    """three pines (trunk + three snowy cones), 6-9 m."""
    P = _Parts()
    for x, y, h in ((0.0, 0.0, 9.0), (2.8, 1.6, 7.0), (-2.3, 2.1, 6.0)):
        P.tube("bark", (x, y, -0.1), (x, y, h * 0.35), 0.1 + 0.14 * h / 9, 0.1, 8)
        for z0, z1, rf in ((0.16, 0.56, 0.30), (0.38, 0.8, 0.23), (0.6, 1.0, 0.15)):
            P.tube("needles", (x, y, h * z0), (x, y, h * z1), h * rf, 0.0, 10)
    root = P.build(name, c, {"bark": _mat("Town_PineBark", "#4A3628", 0.9),
                             "needles": _mat("Town_PineNeedles", "#1E3A2A", 0.85, snow=0.9)})
    return root, Vector((8.0, 7.0, 9.0))


def _oak_standin(name, c, seed=4):
    """bare winter oak, about 9 m: trunk, five main limbs, two twigs each, a leader."""
    rnd = random.Random(seed)
    P = _Parts()
    top = Vector((0.0, 0.0, 3.6))
    P.tube("bark", (0, 0, -0.1), top, 0.4, 0.26, 10)
    limbs = [(top, top + Vector((0.3, 0.2, 3.3)), 0.22)]          # (start, end, radius); first = leader
    for i in range(5):
        az = math.radians(i * 72 + rnd.uniform(-15, 15)); el = math.radians(rnd.uniform(38, 55))
        p0 = Vector((0, 0, rnd.uniform(2.9, 3.5)))
        d = Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
        limbs.append((p0, p0 + d * rnd.uniform(3.0, 3.8), 0.2))
    for p0, p1, r in limbs:
        P.tube("bark", p0, p1, r, 0.07, 7)
        d = (p1 - p0).normalized()
        for s in (-1, 1):
            q0 = p0.lerp(p1, rnd.uniform(0.55, 0.75))
            az = math.atan2(d.y, d.x) + s * math.radians(rnd.uniform(25, 45))
            el = math.asin(max(-1.0, min(1.0, d.z))) + math.radians(15)
            L = rnd.uniform(1.4, 2.2)
            P.tube("bark", q0, q0 + Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el))) * L, 0.08, 0.025, 6)
    root = P.build(name, c, {"bark": _mat("Town_OakBark", "#4E4038", 0.9, snow=0.7)})
    return root, Vector((8.0, 8.0, 9.0))


def _fence_standin(name, c):
    """one white picket fence segment, 1.16 m along local Y, 0.95 m high."""
    P = _Parts()
    L = 1.16
    P.box("fence", -0.03, 0.03, -L / 2, L / 2, 0.22, 0.3)
    P.box("fence", -0.03, 0.03, -L / 2, L / 2, 0.62, 0.7)
    for i in range(7):
        yc = -L / 2 + (i + 0.5) * L / 7
        P.box("fence", 0.03, 0.06, yc - 0.045, yc + 0.045, 0.04, 0.84)
        P.add("fence", [(0.03, yc - 0.045, 0.84), (0.06, yc - 0.045, 0.84), (0.06, yc + 0.045, 0.84), (0.03, yc + 0.045, 0.84),
                        (0.03, yc, 0.95), (0.06, yc, 0.95)], [(0, 3, 2, 1), (0, 1, 5, 4), (2, 3, 4, 5), (1, 2, 5), (3, 0, 4)])
    P.box("fence", -0.05, 0.05, -L / 2, -L / 2 + 0.09, -0.02, 0.98)
    root = P.build(name, c, {"fence": _mat("Town_Fence", "#ECEBE4", 0.7, snow=1.0)})
    return root, Vector((0.12, L, 0.98))


def _mailbox_standin(name, c):
    """mailbox on a post, opening toward local +X, 1.25 m."""
    P = _Parts()
    P.box("post", -0.05, 0.05, -0.05, 0.05, -0.02, 1.0)
    P.box("box", -0.26, 0.26, -0.11, 0.11, 1.0, 1.2)
    P.gable("box", -0.26, 0.26, -0.11, 0.11, 1.2, 1.25)
    P.box("flag", -0.1, -0.06, 0.11, 0.13, 1.08, 1.34)
    root = P.build(name, c, {"post": _mat("Town_MailPost", "#5A4636", 0.9), "box": _mat("Town_MailBox", "#2B2F36", 0.4, metal=0.5, snow=1.0),
                             "flag": _mat("Town_MailFlag", "#C23B2E", 0.5)})
    return root, Vector((0.52, 0.26, 1.34))


def _car_standin(name, c):
    """boxy parked car, 4.4 m long along local X (front +X), lights on."""
    P = _Parts()
    P.box("body", -2.2, 2.2, -0.88, 0.88, 0.28, 0.95)
    P.box("glass", -1.15, 0.9, -0.8, 0.8, 0.95, 1.42)
    P.box("body", -1.2, 0.95, -0.82, 0.82, 1.42, 1.48)
    for x in (-1.35, 1.35):
        for y0, y1 in ((-0.94, -0.7), (0.7, 0.94)):
            P.tube("tyre", (x, y0, 0.33), (x, y1, 0.33), 0.33, 0.33, 14)
    for y in (-0.6, 0.6):
        P.box("head", 2.19, 2.23, y - 0.18, y + 0.18, 0.68, 0.8)
        P.box("tail", -2.23, -2.19, y - 0.16, y + 0.16, 0.7, 0.82)
    root = P.build(name, c, {"body": _mat("Town_CarBody", "#7E1F24", 0.35, snow=0.9), "glass": _mat("Town_CarGlass", "#1C2430", 0.1),
                             "tyre": _mat("Town_Tyre", "#151515", 0.9),
                             "head": _mat("Town_CarHead", "#FFF4DD", 0.3, emit=6.0, emit_col="#FFF0D0"),
                             "tail": _mat("Town_CarTail", "#C0151A", 0.4, emit=3.0, emit_col="#FF2020")})
    return root, Vector((4.46, 1.88, 1.48))


# ---------------------------------------------------------------- town layout
def houses(c, seed=3):
    """two rows of houses facing the street. Returns [(root, side, x, kind)]."""
    rnd = random.Random(seed)
    A, _ = _prop("house_a", "HouseA0", c, _house_standin("A"), loc=(-200, -200, 0.16), snow=1.0)
    B, _ = _prop("house_b", "HouseB0", c, _house_standin("B"), loc=(-230, -200, 0.16), snow=1.0)
    out = []
    north = [(-40, "A"), (-18, "B"), (4, "A"), (27, "B"), (49, "A")]
    south = [(-29, "B"), (-6, "A"), (16, "B"), (39, "A")]
    for x, k in north:
        r = bd.dup_tree(A if k == "A" else B, c, (x, 16.4 if k == "A" else 16.8, 0.16), rotz=math.radians(rnd.uniform(-2, 2)))
        out.append((r, "N", x, k))
    for x, k in south:
        r = bd.dup_tree(A if k == "A" else B, c, (x, -23.3 if k == "A" else -23.6, 0.16), rotz=math.pi + math.radians(rnd.uniform(-2, 2)))
        out.append((r, "S", x, k))
    return out


def trees_fences(c, house_list, seed=5):
    rnd = random.Random(seed)
    pines, _ = _prop("pines", "Pines0", c, _pine_standin,
                     test=lambda o: any(m.name.startswith(("Bark", "Branch")) for m in o.data.materials if m)
                     and not any(m.name.startswith("BarkMat.003") for m in o.data.materials if m),
                     loc=(-260, -260, 0.16), scale=0.9, snow=0.9)
    oak, _ = _prop("oaks", "Oak0", c, _oak_standin, test=lambda o: any("bare" in m.name for m in o.data.materials if m),
                   loc=(-290, -260, 0.16), target=(2, 9.0), snow=0.7)
    for mn in ("bare_branches", "bare_trunk"):
        m = bpy.data.materials.get(mn)
        if not m or not m.node_tree:
            continue
        bs = [n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED']
        imgs = [n for n in m.node_tree.nodes if n.type == 'TEX_IMAGE' and not any(l.to_node.type == 'NORMAL_MAP' for l in n.outputs["Color"].links)]
        if bs and imgs and mn == "bare_branches":
            m.node_tree.links.new(imgs[0].outputs["Alpha"], bs[0].inputs["Alpha"])
    oaks = []
    # one bare oak per lot near the sidewalk, both sides; pines behind the houses
    for (r, side, x, k) in house_list:
        y = 3.4 if side == "N" else -10.2
        ox = x + rnd.uniform(-8.5, -6.0)
        oaks.append(bd.dup_tree(oak, c, (ox, y, 0.16), rotz=rnd.uniform(0, 6.28)))
        for j in range(2):
            py = (26 + rnd.uniform(0, 10)) if side == "N" else -(32 + rnd.uniform(0, 10))
            bd.dup_tree(pines, c, (x + rnd.uniform(-10, 10), py, 0.16), rotz=rnd.uniform(0, 6.28), scale=rnd.uniform(0.8, 1.15))
    # distant pine wall closing the horizon on both sides + behind the tower
    for i in range(14):
        bd.dup_tree(pines, c, (-60 + i * 15 + rnd.uniform(-4, 4), 52 + rnd.uniform(0, 8), 0.16), rotz=rnd.uniform(0, 6.28), scale=1.3)
        bd.dup_tree(pines, c, (-60 + i * 15 + rnd.uniform(-4, 4), -58 - rnd.uniform(0, 8), 0.16), rotz=rnd.uniform(0, 6.28), scale=1.3)
    for i in range(8):
        bd.dup_tree(pines, c, (84 + rnd.uniform(0, 14), -38 + i * 10 + rnd.uniform(-3, 3), 0.16), rotz=rnd.uniform(0, 6.28), scale=1.4)
    fence, fd = _prop("fence", "Fence0", c, _fence_standin, loc=(-320, -260, 0.16), rotz=math.radians(90), target=(2, 0.95), snow=1.0)
    seg = fd.y if fd.y > 0.2 else 1.16
    for (r, side, x, k) in house_list:
        y = 2.3 if side == "N" else -9.2
        xa, xb = x - 10.5, x + 10.5
        n = int((xb - xa) / seg)
        for i in range(n):
            fx = xa + i * seg
            if abs(fx - x) < 1.4:          # gap for the front path
                continue
            bd.dup_tree(fence, c, (fx, y, 0.16), rotz=math.radians(90))
    mb, _ = _prop("mailbox", "Mailbox0", c, _mailbox_standin, loc=(-330, -260, 0.16), rotz=math.radians(-90), target=(2, 1.25), snow=1.0)
    M_PATH = bpy.data.materials.get("Sidewalk")
    for (r, side, x, k) in house_list:
        if side == "N":
            bd.dup_tree(mb, c, (x + 2.2, 1.75, 0.15), rotz=math.radians(-90))
            bd.box("Path%d" % x, c, x - 1.1, x + 1.1, 2.0, 6.0, -0.05, 0.17, M_PATH)
        else:
            bd.dup_tree(mb, c, (x - 2.2, -8.65, 0.15), rotz=math.radians(90))
            bd.box("PathS%d" % x, c, x - 1.1, x + 1.1, -13.0, -8.9, -0.05, 0.17, M_PATH)
    return oaks, pines, oak


def cars(c, seed=9):
    rnd = random.Random(seed)

    def car_keep(o):
        bpy.context.view_layer.update()
        cc = sum((o.matrix_world @ Vector(v) for v in o.bound_box), Vector()) / 8
        return cc.x > 3.0 and abs(cc.y) < 3.5
    car, cd = _prop("cars", "Car0", c, _car_standin, test=car_keep, loc=(-350, -260, 0.0), snow=0.9)
    rz = math.radians(90) if cd.y > cd.x else 0.0
    out = []
    for x, y in ((-34, -1.6), (31, -1.6), (55, -5.4), (-12, -5.4)):
        out.append(bd.dup_tree(car, c, (x, y, 0.0), rotz=rz + (math.pi if y < -3 else 0)))
    return out
