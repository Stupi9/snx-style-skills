# scene_house.py — the family house (living room with Noah's bed, kitchen, stairs) + the classroom, 12.52–55.92 s
# Shots (real narration timings): C1 classroom 12.52-15.40 | E windowsill candles 18.20-20.92 | F Sam/Noah intro 20.92-27.30
# G bed/monitor/August 27.30-33.16 | H Mom bakes 33.16-36.44 | I promise + Hill Street 36.44-44.10
# J night before: stairs/kitchen/doctor 44.10-52.86 | K Mom holds Noah's candle 52.86-55.92 (white flash out)
#
# Prop slots (set them in snx_config.json "props"; any empty slot gets a simple stand-in):
#   house_b  - a free low-poly suburban house (.glb), the houses up Hill Street seen through the window
#   pines    - a conifer / pine tree pack, lines Hill Street
# Poly Haven models (CC0, polyhaven.com/models, glTF 1k): found by file name anywhere in assets_dir
# (<name>_1k.gltf, 2k/4k or .glb also work), or set a props slot with the same name:
#   wheelchair_01, dining_chair_02, sofa_02, coffee_table_round_01, Television_01, wooden_bookshelf_worn,
#   potted_plant_01, potted_plant_04, hanging_picture_frame_01, hanging_picture_frame_02, wall_clock,
#   standing_picture_frame_01, rubber_duck_toy, throw_pillows_01, wooden_bowl_01, wooden_cutting_board,
#   brass_pot_01, ceramic_vase_01, strawberry_chocolate_cake, carrot_cake, SchoolDesk_01
# Example images (ecg.png, clock_559.png, cal_august.png, rug_round.png, rug_runner.png, math_board.png, zzz.png):
# put your own in examples/assets/ or anywhere in assets_dir; otherwise simple drawn stand-ins are made.
# Run:  blender -b --python scene_house.py   (env: BD_OUT output folder)
import sys, os, math, random
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)                      # snx-style/scripts (bd.py, mod_*.py, snx_config.py)
SKILLS = os.path.dirname(os.path.dirname(SCRIPTS))   # folder holding the snx-style* skills side by side
for _sib in ("snx-style-3d-bugs-check", "snx-style-camera-movement"):     # mod_cam, mod_camqa, mod_intersect, mod_clip
    for _root in (SKILLS, os.path.dirname(SKILLS)):
        _p = os.path.join(_root, _sib, "scripts")
        if os.path.isdir(_p):
            if _p not in sys.path:
                sys.path.insert(0, _p)
            break
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import bpy
from mathutils import Vector, Matrix
import snx_config as cfg
import bd, mod_town, mod_actors, cast
try:
    import mod_cam
except ImportError:
    raise SystemExit("SNX: mod_cam.py not found. Install the snx-style-camera-movement skill next to snx-style.")

OUT = os.path.join(os.environ.get("BD_OUT") or cfg.project("builds"), "")      # always ends with a separator
os.makedirs(OUT, exist_ok=True)
F = bd.F
END = F(56.0)
sc = bd.reset(END)
ENV, PROPS, CHARS, CAMS, FX = [bd.coll(n) for n in ("ENV", "PROPS", "CHARS", "CAMS", "FX")]
rnd = random.Random(21)


def ph_file(name):
    """a Poly Haven model by its asset name: a props slot of that name, else <name>_1k.gltf (2k/4k/.glb) in assets_dir."""
    p = cfg.asset(name)
    for suf in ("_1k.gltf", "_2k.gltf", "_4k.gltf", "_1k.glb", "_2k.glb", ".gltf", ".glb"):
        p = p or cfg.resolve(name + suf)
    if not p:     # same wording as bd.import_glb, so only this line (with the Poly Haven link) is printed
        cfg.missing("prop " + name, "Poly Haven https://polyhaven.com/a/%s (glTF 1k, CC0)" % name)
    return p


def ph_standin(name, c, loc, rotz, target):
    """simple shapes for the props the story needs (cakes under the candles, class desks); None = bd leaves an empty."""
    w = target[1] if target else 1.0
    parts = []
    if name.endswith("_cake"):
        h = w * 0.4
        parts = [bd.cyl(name + "_sponge", c, (0, 0, 0), w / 2, h, bd.flat(name + "_sp", "#7A4A2E", rough=0.6), verts=48),
                 bd.cyl(name + "_icing", c, (0, 0, h), w / 2 + 0.004, h * 0.18, bd.flat(name + "_ic", "#F9E4EC", rough=0.4), verts=48)]
        size = (w, w, h * 1.18)
    elif name == "SchoolDesk_01":
        M_D, M_L = bd.flat("DeskTop", "#C89A64", rough=0.5), bd.flat("DeskLeg", "#8C9096", rough=0.4, metal=0.7)
        parts = [bd.box(name + "_top", c, -w / 2, w / 2, -0.25, 0.25, 0.71, 0.75, M_D, bevel=0.005)]
        parts += [bd.cyl(name + "_leg%d" % i, c, (sx * (w / 2 - 0.05), sy * 0.2, 0), 0.015, 0.71, M_L, verts=8)
                  for i, (sx, sy) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1)))]
        size = (w, 0.5, 0.75)
    else:
        return None
    root = bd.link(bpy.data.objects.new(name, None), c)
    for o in parts:
        o.parent = root
    root.location = loc; root.rotation_euler = (0, 0, rotz)
    return root, Vector(size)


def ph(name, loc, rotz=0.0, target=None, scale=None, c=None):
    p = ph_file(name)
    if not p:
        st = ph_standin(name, c or PROPS, loc, math.radians(rotz), target)
        if st:
            return st
    return bd.import_glb(p, name, c or PROPS, loc=loc, rotz=math.radians(rotz), target=target, scale=scale)


# ---- example images: examples/assets/<name>, else <name> anywhere in assets_dir, else a simple drawn stand-in
_GLYPH = {  # 5x7 dot font for the stand-ins, rows top to bottom
    "0": "01110 10001 10011 10101 11001 10001 01110", "1": "00100 01100 00100 00100 00100 00100 01110",
    "2": "01110 10001 00001 00010 00100 01000 11111", "3": "11110 00001 00001 01110 00001 00001 11110",
    "4": "00010 00110 01010 10010 11111 00010 00010", "5": "11111 10000 11110 00001 00001 10001 01110",
    "6": "00110 01000 10000 11110 10001 10001 01110", "7": "11111 00001 00010 00100 01000 01000 01000",
    "8": "01110 10001 10001 01110 10001 10001 01110", "9": "01110 10001 10001 01111 00001 00010 01100",
    "A": "01110 10001 10001 11111 10001 10001 10001", "G": "01110 10001 10000 10111 10001 10001 01111",
    "S": "01111 10000 10000 01110 00001 00001 11110", "T": "11111 00100 00100 00100 00100 00100 00100",
    "U": "10001 10001 10001 10001 10001 10001 01110", "X": "10001 10001 01010 00100 01010 10001 10001",
    "Z": "11111 00001 00010 00100 01000 10000 11111", "+": "00000 00100 00100 11111 00100 00100 00000",
    "=": "00000 00000 11111 00000 11111 00000 00000", ":": "00000 01100 01100 00000 01100 01100 00000",
}


def _text(img, s, x, y, px, col):
    """dot-font text into img (h, w, 4) from its top-left corner; px = size of one dot."""
    for ch in s.upper():
        for r, row in enumerate(_GLYPH.get(ch, "").split()):
            for c_, bit in enumerate(row):
                if bit == "1":
                    img[y + r * px:y + (r + 1) * px, x + c_ * px:x + (c_ + 1) * px] = col
        x += 6 * px


def _write_png(path, img):
    """plain RGBA PNG writer (no Pillow inside Blender). img: uint8 (h, w, 4), top row first."""
    import zlib, struct
    h, w = img.shape[:2]
    raw = b"".join(b"\x00" + img[y].tobytes() for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def _draw(name):
    """simple stand-in for one example image."""
    import numpy as np
    def canvas(w, h, col):
        a = np.zeros((h, w, 4), np.uint8); a[:] = col
        return a
    if name == "ecg.png":                     # green heartbeat trace, 4 beats, tiles left-right
        w, h = 1024, 256
        a = canvas(w, h, (8, 20, 12, 255)); a[::32, :] = (16, 44, 24, 255); a[:, ::32] = (16, 44, 24, 255)
        ys = []
        for x in range(w):
            t = (x % 256) / 256.0
            v = (0.08 * math.exp(-((t - 0.22) / 0.03) ** 2) - 0.10 * math.exp(-((t - 0.36) / 0.008) ** 2)
                 + 0.80 * math.exp(-((t - 0.40) / 0.012) ** 2) - 0.22 * math.exp(-((t - 0.44) / 0.01) ** 2)
                 + 0.16 * math.exp(-((t - 0.65) / 0.05) ** 2))
            ys.append(int(h * 0.62 - v * h * 0.5))
        for x in range(w):
            y0, y1 = sorted((ys[x - 1], ys[x]))
            a[max(0, y0 - 2):min(h, y1 + 3), x] = (90, 255, 140, 255)
    elif name == "clock_559.png":             # red digital clock reading 5:59
        a = canvas(464, 200, (18, 18, 22, 255)); _text(a, "5:59", 48, 44, 16, (255, 40, 30, 255))
    elif name == "cal_august.png":            # wall calendar: red AUGUST header + day grid
        a = canvas(400, 504, (246, 244, 238, 255)); a[:110] = (200, 50, 45, 255)
        _text(a, "AUGUST", 42, 23, 9, (255, 255, 255, 255))
        for i in range(8):
            a[130:491, 20 + i * 51:23 + i * 51] = (170, 170, 170, 255)
        for j in range(6):
            a[130 + j * 72:133 + j * 72, 20:380] = (170, 170, 170, 255)
    elif name == "rug_round.png":             # round braided rug: coloured rings
        yy, xx = np.mgrid[0:512, 0:512]
        band = (np.hypot(xx - 255.5, yy - 255.5) / 512.0 * 18).astype(int) % 4
        pal = np.array([(150, 50, 45, 255), (226, 208, 170, 255), (52, 70, 110, 255), (226, 208, 170, 255)], np.uint8)
        a = pal[band]
    elif name == "rug_runner.png":            # striped runner with a border
        a = canvas(256, 768, (150, 50, 45, 255)); a[24:-24, 24:-24] = (226, 208, 170, 255)
        for i in range(48, 720, 48):
            a[i:i + 16, 40:-40] = (52, 70, 110, 255)
    elif name == "math_board.png":            # green chalkboard with sums
        a = canvas(1024, 576, (38, 78, 58, 255))
        a[:, :, :3] = np.clip(a[:, :, :3] + np.random.default_rng(3).integers(-6, 7, (576, 1024, 1)), 0, 255).astype(np.uint8)
        for k, line in enumerate(("2X + 3 = 11", "X = 4", "7 X 8 = 56")):
            _text(a, line, 110, 70 + k * 160, 12, (232, 236, 228, 255))
    elif name == "zzz.png":                   # a white Z on a clear background
        a = canvas(256, 256, (0, 0, 0, 0)); _text(a, "Z", 58, 30, 28, (230, 240, 255, 255))
    else:
        a = canvas(256, 256, (160, 160, 160, 255))
    return a


def apng(name):
    """path of an example image; draws and caches a stand-in when the image is not found."""
    p = os.path.join(HERE, "assets", name)
    if os.path.isfile(p):
        return p
    p = cfg.resolve(name)
    if p:
        return p
    p = cfg.project("cache", "example_images", name)
    if not os.path.isfile(p):
        _write_png(p, _draw(name))
    cfg.missing("example image %s (drawn stand-in used)" % name, "optional: put your own in your assets folder")
    return p


try:
    import mod_mocap as mocap
except Exception as e:
    print("MODULE mod_mocap not used", e)
    mocap = None

# day / night ranges (seconds): everything else is night
DAY = [(12.52, 15.40), (20.92, 27.30), (33.16, 44.10)]


def key_ranges(setter, on_val, off_val, ranges=DAY):
    """constant keys: on_val inside the ranges, off_val elsewhere."""
    setter(off_val, 1)
    for a, b in ranges:
        setter(on_val, F(a)); setter(off_val, F(b))


def kconst(idb):
    for fc in bd.FC(idb):
        for k in fc.keyframe_points:
            k.interpolation = 'CONSTANT'


# ================================================================ world: night sky outside + day dome + sun
W, moon = mod_town.night_sky(moon_dir=(-0.35, 0.85, 0.40), glow_dir=(1.0, -0.05, 0.0))
dm = bpy.data.materials.new("DayDome"); dm.use_nodes = True
nt = dm.node_tree; nt.nodes.remove(nt.nodes["Principled BSDF"])
tc_ = nt.nodes.new("ShaderNodeTexCoord"); sep = nt.nodes.new("ShaderNodeSeparateXYZ"); nt.links.new(tc_.outputs["Normal"], sep.inputs[0])
ramp = nt.nodes.new("ShaderNodeValToRGB"); cr = ramp.color_ramp
cr.elements[0].position = 0.0; cr.elements[0].color = (0.86, 0.92, 1.0, 1)
cr.elements[1].position = 0.6; cr.elements[1].color = (0.25, 0.48, 0.92, 1)
mr = nt.nodes.new("ShaderNodeMapRange"); mr.inputs["From Min"].default_value = -0.05; mr.inputs["From Max"].default_value = 1.0
nt.links.new(sep.outputs["Z"], mr.inputs["Value"]); nt.links.new(mr.outputs[0], ramp.inputs["Fac"])
em_ = nt.nodes.new("ShaderNodeEmission"); em_.inputs["Strength"].default_value = 1.6
nt.links.new(ramp.outputs["Color"], em_.inputs["Color"]); nt.links.new(em_.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
bpy.ops.mesh.primitive_uv_sphere_add(radius=250, location=(10, 10, -30), segments=40, ring_count=20)
dome = bpy.context.active_object; dome.name = "DayDome"; dome.data.materials.append(dm)
for c_ in list(dome.users_collection):
    c_.objects.unlink(dome)
ENV.objects.link(dome); dome.visible_shadow = False


def _dome(v, f):
    dome.hide_render = v; dome.keyframe_insert("hide_render", frame=f)


key_ranges(_dome, False, True)
sun_d = bpy.data.lights.new("DaySun", 'SUN'); sun_d.color = (1.0, 0.93, 0.82); sun_d.angle = math.radians(1.5)
sun = bd.link(bpy.data.objects.new("DaySun", sun_d), ENV)
sun.rotation_euler = (Vector((0.45, -0.75, -0.48))).to_track_quat('-Z', 'Y').to_euler()   # low winter sun through the back windows


def _sun(v, f):
    sun_d.energy = v; sun_d.keyframe_insert("energy", frame=f)


key_ranges(_sun, 4.0, 0.0)
md = moon.data


def _moon(v, f):
    md.energy = v; md.keyframe_insert("energy", frame=f)


key_ranges(_moon, 0.0, 0.6)

# ================================================================ house shell  (living x -1.5..6.5, kitchen 6.5..12.5, y 0..6.5)
M_FLOOR = bd.pbr("HouseFloor", "WoodFloor041", scale=1.6)
M_WALL = bd.pbr("HouseWall", "Wallpaper001A", scale=1.2, tint=(1.0, 0.86, 0.62, 1)) if bd.tex("Wallpaper001A", "Color") else bd.flat("HouseWall", "#E6CFA0", rough=0.9)
M_PLASTER = bd.pbr("Plaster", "PaintedPlaster017", scale=1.5, tint=(1.0, 0.9, 0.7, 1)) if bd.tex("PaintedPlaster017", "Color") else bd.flat("Plaster", "#EAD6AE", rough=0.9)
M_CEIL = bd.flat("Ceiling", "#F2E6CC", rough=0.95)
M_TRIM = bd.flat("Trim", "#FAFAF7", rough=0.5)
M_WOOD = bd.flat("WarmWood", "#8A5A36", rough=0.55)
M_DARKW = bd.flat("DarkWood", "#5A3A24", rough=0.6)
M_TOP = bd.flat("CounterTop", "#E8E4DC", rough=0.25)
M_CAB = bd.flat("Cabinet", "#EEE7D8", rough=0.45)
M_METAL = bd.flat("BedMetal", "#C9CDD2", rough=0.35, metal=0.8)
M_SHEET = bd.flat("Sheet", "#EEF3F7", rough=0.85)
def soft_blanket(name="Blanket", base="#7FA8E0", folder="Fabric004", scale=0.35):
    """matte knit blanket: light blue, rough 0.92, the fabric only as a faint weave (colour mix + normal)."""
    m = bd.flat(name, base, rough=0.92)
    pc, pn = bd.tex(folder, "Color"), bd.tex(folder, "NormalGL")
    if not pc:
        return m
    N, L = m.node_tree.nodes, m.node_tree.links
    b = N["Principled BSDF"]
    tc = N.new("ShaderNodeTexCoord"); mp = N.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0 / scale,) * 3
    L.new(tc.outputs["Object"], mp.inputs["Vector"])
    ci = N.new("ShaderNodeTexImage"); ci.image = bpy.data.images.load(pc, check_existing=True)
    ci.projection = 'BOX'; ci.projection_blend = 0.25; L.new(mp.outputs["Vector"], ci.inputs["Vector"])
    mx = N.new("ShaderNodeMix"); mx.data_type = 'RGBA'; mx.blend_type = 'OVERLAY'
    mx.inputs["Factor"].default_value = 0.35
    bd.MIXC(mx, "A").default_value = bd.hexcol(base)
    L.new(ci.outputs["Color"], bd.MIXC(mx, "B")); L.new(bd.MIXC(mx, "Result"), b.inputs["Base Color"])
    if pn:
        ni = N.new("ShaderNodeTexImage"); ni.image = bpy.data.images.load(pn, check_existing=True)
        ni.image.colorspace_settings.name = 'Non-Color'
        ni.projection = 'BOX'; ni.projection_blend = 0.25; L.new(mp.outputs["Vector"], ni.inputs["Vector"])
        nm = N.new("ShaderNodeNormalMap"); nm.inputs["Strength"].default_value = 0.6
        L.new(ni.outputs["Color"], nm.inputs["Color"]); L.new(nm.outputs["Normal"], b.inputs["Normal"])
    return m


M_BLANKET = soft_blanket()
M_SNOW = bd.pbr("SnowOut", "Snow006", scale=3.0, bump=0.6)
X0, X1, Y0, Y1, ZC = -1.5, 12.5, 0.0, 6.5, 2.9
bd.box("Floor", ENV, X0, X1, Y0, Y1, -0.05, 0.0, M_FLOOR)
bd.box("CeilingSlab", ENV, X0, X1, Y0, Y1, ZC, ZC + 0.1, M_CEIL)


def wall_x(name, x0, x1, y, holes, mat=M_WALL, t=0.15):
    """wall along X at y (thickness toward +y) with rectangular window holes [(xa, xb, za, zb)]."""
    xs = sorted([x0, x1] + [h[0] for h in holes] + [h[1] for h in holes])
    cur = x0
    for (xa, xb, za, zb) in sorted(holes):
        bd.box(name + "_s%.1f" % cur, ENV, cur, xa, y, y + t, 0, ZC, mat)
        bd.box(name + "_lo%.1f" % xa, ENV, xa, xb, y, y + t, 0, za, mat)
        bd.box(name + "_hi%.1f" % xa, ENV, xa, xb, y, y + t, zb, ZC, mat)
        bd.box(name + "_sill%.1f" % xa, ENV, xa - 0.05, xb + 0.05, y - 0.12, y + t + 0.02, za - 0.04, za, M_TRIM)
        bd.box(name + "_frT%.1f" % xa, ENV, xa - 0.06, xb + 0.06, y - 0.02, y + 0.02, zb, zb + 0.07, M_TRIM)
        bd.box(name + "_frL%.1f" % xa, ENV, xa - 0.06, xa, y - 0.02, y + 0.02, za, zb, M_TRIM)
        bd.box(name + "_frR%.1f" % xa, ENV, xb, xb + 0.06, y - 0.02, y + 0.02, za, zb, M_TRIM)
        bd.box(name + "_mul%.1f" % xa, ENV, (xa + xb) / 2 - 0.025, (xa + xb) / 2 + 0.025, y + 0.05, y + 0.08, za, zb, M_TRIM)
        bd.box(name + "_mulh%.1f" % xa, ENV, xa, xb, y + 0.05, y + 0.08, (za + zb) / 2 - 0.025, (za + zb) / 2 + 0.025, M_TRIM)
        cur = xb
    bd.box(name + "_e", ENV, cur, x1, y, y + t, 0, ZC, mat)


W1 = (0.7, 2.5, 0.9, 2.2)          # back window by Noah's bed (candles on its sill, Hill Street outside)
W2 = (8.2, 10.6, 1.15, 2.1)        # kitchen window over the counter
wall_x("BackWall", X0, X1, Y1, [W1, W2])
wall_x("FrontWall", X0, X1, Y0 - 0.15, [(3.0, 5.0, 0.9, 2.2)], mat=M_PLASTER)
bd.box("LeftWall", ENV, X0 - 0.15, X0, Y0, Y1, 0, ZC, M_PLASTER)
bd.box("RightWall", ENV, X1, X1 + 0.15, Y0, Y1, 0, ZC, M_PLASTER)
for x0_, x1_ in ((X0, X1),):
    bd.box("Baseboard", ENV, x0_, x1_, Y1 - 0.02, Y1, 0, 0.12, M_TRIM)
bd.box("KitchenFloorTiles", ENV, 6.6, X1, Y0, Y1, 0.0, 0.004, bd.flat("Tiles", "#D9D4CB", rough=0.35))

# ---- exterior seen through the windows: snowy yards, Hill Street rising away with sledders
bd.box("SnowOutBack", ENV, -60, 60, Y1 + 0.15, 90, -0.05, 0.0, M_SNOW)
bd.box("SnowOutFront", ENV, -60, 60, -90, Y0 - 0.15, -0.05, 0.0, M_SNOW)
HILL0, HILL1 = Vector((-14.0, 13.0, 0.0)), Vector((-14.0, 60.0, 16.0))
hv = HILL1 - HILL0
me = bpy.data.meshes.new("HillStreet")
me.from_pydata([(HILL0.x - 4.5, HILL0.y, 0), (HILL0.x + 4.5, HILL0.y, 0), (HILL1.x + 4.5, HILL1.y, HILL1.z), (HILL1.x - 4.5, HILL1.y, HILL1.z)], [], [(0, 1, 2, 3)])
hill = bd.link(bpy.data.objects.new("HillStreet", me), ENV); me.materials.append(M_SNOW)
for side in (-1, 1):
    me2 = bpy.data.meshes.new("HillSide%d" % side)
    xa = HILL0.x + side * 4.5
    me2.from_pydata([(xa, HILL0.y, 0), (xa + side * 30, HILL0.y, 0), (xa + side * 30, HILL1.y, HILL1.z * 0.8), (xa, HILL1.y, HILL1.z)], [], [(0, 1, 2, 3)])
    bd.link(bpy.data.objects.new("HillSide%d" % side, me2), ENV); me2.materials.append(M_SNOW)
hz = lambda y: HILL0.z + (y - HILL0.y) / hv.y * hv.z


# house_b / pines slots: the slot file if set, else mod_town's procedural stand-ins (same look as the town)
h1, _ = mod_town._prop("house_b", "HillHouse1", ENV, mod_town._house_standin("B"),
                       loc=(-24.0, 24.0, hz(24) * 0.8), rotz=math.radians(90), target=(0, 10.0), snow=1.0)
bpy.context.view_layer.update()        # centre the footprint on the origin like bd.import_glb (the town stand-in's origin is its back wall)
_inv = h1.matrix_world.inverted()
_pts = [_inv @ (o.matrix_world @ Vector(cc)) for o in h1.children_recursive if o.type == 'MESH' for cc in o.bound_box]
if _pts:
    _cx = (min(p.x for p in _pts) + max(p.x for p in _pts)) / 2; _cy = (min(p.y for p in _pts) + max(p.y for p in _pts)) / 2
    if abs(_cx) + abs(_cy) > 0.01:
        for o in h1.children:
            o.matrix_parent_inverse = Matrix.Translation((-_cx, -_cy, 0.0)) @ o.matrix_parent_inverse
for i, (x, y, rz) in enumerate([(-3.5, 30.0, -90), (-25.0, 40.0, 90), (-4.0, 46.0, -90), (6.0, 20.0, 180)]):
    bd.dup_tree(h1, ENV, (x, y, max(0.0, hz(y) * (0.8 if x < -14 else 0.85))), rotz=math.radians(rz))
try:
    pine, _ = mod_town._prop("pines", "Pine0", ENV, mod_town._pine_standin,
                             test=lambda o: "pine" in o.name.lower() or "spruce" in o.name.lower() or "fir" in o.name.lower(),
                             loc=(-300, -300, 0), target=(2, 7.0), snow=1.0)
    PINE_OUT = 0.0 if cfg.asset("pines") else 3.0      # the stand-in is a wide 3-tree cluster: keep it off the sled lanes
    for i in range(14):
        y = 14 + i * 3.4
        for side in (-1, 1):
            x = HILL0.x + side * (6.5 + PINE_OUT + rnd.uniform(0, 3))
            bd.dup_tree(pine, ENV, (x, y, hz(y) * 0.92), rotz=rnd.uniform(0, 6.28), scale=rnd.uniform(0.8, 1.2) * pine.scale.x)
except Exception as e:
    print("pines skipped", e)
# sledders on Hill Street during the window shot (39.98-44.10): two small kids on red sleds sliding toward the house
M_SLED = bd.flat("Sled", "#D8342C", rough=0.4)
sleds = []
for i, (x, y0, y1, h, hat, delay) in enumerate([(-15.0, 44.0, 16.0, 1.1, "#2F6BD8", 0.0), (-12.6, 50.0, 22.0, 1.2, "#F2C230", 1.2)]):
    kid = bd.spawn_char("Sledder%d" % i, CHARS, h, skin=rnd.choice(["#F2C9A0", "#C88A5A", "#E8B48C"]), hat=hat, faces=(("Xtreme Happy.png", 1),))
    try:
        import mod_clothes
        mod_clothes.dress(kid, style="puffer", seed=400 + i)
    except Exception:
        pass
    sled = bd.box("Sled%d" % i, PROPS, -0.25, 0.25, -0.55, 0.55, 0.0, 0.08, M_SLED, bevel=0.02)
    s = h / 5.2
    bd.pose(kid, 1, {**bd.REST, **cast.SIT_BED, "Upperarm.L": (40, 0, 0), "Upperarm.R": (40, 0, 0)})
    t0, t1 = 39.6 + delay, 44.2 + delay
    for t, yy in ((t0, y0), (t1, y1)):
        z = hz(yy) + 0.08
        bd.place(kid, F(t), (x, yy + 0.1, z - 1.49 * s + 0.02), 180)
        sled.location = (x, yy, z - 0.08); sled.keyframe_insert("location", frame=F(t))
        sled.rotation_euler = (math.atan2(hv.z, hv.y), 0, 0); sled.keyframe_insert("rotation_euler", frame=F(t))
        kid.rotation_euler = (math.atan2(hv.z, hv.y), 0, math.radians(180)); kid.keyframe_insert("rotation_euler", frame=F(t))
    bd.linear_obj(kid); bd.linear_obj(sled)
    sleds.append(kid)

# ================================================================ furniture
# Noah's hospital bed: head against the back wall, x 2.95..4.05, y 4.45..6.42, mattress top 0.62
BX0, BX1, BY0, BY1, BZ = 2.95, 4.05, 4.45, 6.40, 0.62
for (x, y) in ((BX0 + 0.05, BY0 + 0.05), (BX1 - 0.05, BY0 + 0.05), (BX0 + 0.05, BY1 - 0.05), (BX1 - 0.05, BY1 - 0.05)):
    bd.cyl("BedLeg%.1f%.1f" % (x, y), PROPS, (x, y, 0.0), 0.025, 0.42, M_METAL, verts=12)
    bd.sphere("BedWheel%.1f%.1f" % (x, y), PROPS, (x, y, 0.05), 0.05, bd.flat("Wheel", "#2A2A2E", rough=0.6))
bd.box("BedBase", PROPS, BX0, BX1, BY0, BY1, 0.40, 0.50, M_METAL, bevel=0.01)
bd.box("Mattress", PROPS, BX0 + 0.03, BX1 - 0.03, BY0 + 0.03, BY1 - 0.03, 0.50, BZ, M_SHEET, bevel=0.04)
bd.box("HeadBoard", PROPS, BX0, BX1, BY1 - 0.04, BY1, 0.40, 1.25, bd.flat("HeadBoard", "#DDE3EA", rough=0.4), bevel=0.02)
bd.box("FootBoard", PROPS, BX0, BX1, BY0, BY0 + 0.04, 0.40, 0.95, bd.flat("HeadBoard", "#DDE3EA", rough=0.4), bevel=0.02)
for xr in (BX0 - 0.02, BX1 - 0.01):                      # side rails
    for zr in (0.78, 0.92):
        bd.box("Rail%.2f%.2f" % (xr, zr), PROPS, xr, xr + 0.03, BY0 + 0.55, BY1 - 0.45, zr, zr + 0.03, M_METAL)
bd.box("Backrest", PROPS, BX0 + 0.06, BX1 - 0.06, 6.05, 6.3, BZ, BZ + 0.6, M_SHEET, bevel=0.05)
bd.box("Pillow", PROPS, 3.15, 3.85, 5.92, 6.06, BZ + 0.3, BZ + 0.62, bd.flat("Pillow", "#FFFFFF", rough=0.9), bevel=0.05)
bd.box("BlanketLegs", PROPS, BX0 + 0.02, BX1 - 0.02, BY0 + 0.1, 5.55, BZ, BZ + 0.16, M_BLANKET, bevel=0.05)
# IV pole + bag, heart monitor on a stand, bedside table with the red clock, lamp
bd.cyl("IVPole", PROPS, (2.72, 6.12, 0.0), 0.015, 1.95, M_METAL, verts=10)
bd.box("IVBag", PROPS, 2.64, 2.80, 6.09, 6.15, 1.62, 1.86, bd.flat("IVBag", "#CFE8F2", rough=0.1))
bd.cyl("MonPole", PROPS, (4.42, 6.15, 0.0), 0.02, 1.15, M_METAL, verts=10)
bd.box("MonBody", PROPS, 4.16, 4.68, 6.08, 6.24, 1.12, 1.50, bd.flat("MonBody", "#2A2D33", rough=0.4), bevel=0.015)
ecg = bpy.data.materials.new("ECGScreen"); ecg.use_nodes = True
nt = ecg.node_tree; nt.nodes.remove(nt.nodes["Principled BSDF"])
uvn = nt.nodes.new("ShaderNodeTexCoord"); mpn = nt.nodes.new("ShaderNodeMapping"); mpn.name = "ECGMap"
mpn.inputs["Scale"].default_value = (0.5, 1.0, 1.0)
ti = nt.nodes.new("ShaderNodeTexImage"); ti.image = bpy.data.images.load(apng("ecg.png")); ti.extension = 'REPEAT'
eme = nt.nodes.new("ShaderNodeEmission"); eme.inputs["Strength"].default_value = 2.2
nt.links.new(uvn.outputs["UV"], mpn.inputs["Vector"]); nt.links.new(mpn.outputs["Vector"], ti.inputs["Vector"])
nt.links.new(ti.outputs["Color"], eme.inputs["Color"]); nt.links.new(eme.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
scr = bd.text_plane("MonScreen", PROPS, (4.42, 6.075, 1.31), (0, 0, 0), 0.46, 0.32, apng("ecg.png"))
scr.data.materials.clear(); scr.data.materials.append(ecg)
# the line scrolls: 0.25 texture per beat (4 beats per texture), ~70 bpm now (slower in the second half)
loc_s = mpn.inputs["Location"]
loc_s.default_value = (0.0, 0, 0); loc_s.keyframe_insert("default_value", frame=1)
loc_s.default_value = (0.25 * (70 / 60.0) * (END / 60.0), 0, 0); loc_s.keyframe_insert("default_value", frame=END)
for fc in bd.FC(ecg.node_tree):
    for k in fc.keyframe_points:
        k.interpolation = 'LINEAR'
gl_ = bpy.data.lights.new("MonGlow", 'POINT'); gl_.energy = 4; gl_.color = (0.35, 1.0, 0.55); gl_.shadow_soft_size = 0.2
bd.link(bpy.data.objects.new("MonGlow", gl_), PROPS).location = (4.42, 5.85, 1.3)
bd.box("BedsideTable", PROPS, 4.25, 4.75, 5.15, 5.6, 0.0, 0.58, M_WOOD, bevel=0.01)
bd.box("ClockBody", PROPS, 4.38, 4.62, 5.30, 5.40, 0.58, 0.70, bd.flat("ClockBody", "#1A1A1E", rough=0.4), bevel=0.01)
ck = bd.text_plane("ClockFace", PROPS, (4.50, 5.296, 0.64), (0, 0, 0), 0.2, 0.086, apng("clock_559.png"))
ckm = ck.data.materials[0]; bs_ = ckm.node_tree.nodes["Principled BSDF"]
bs_.inputs["Emission Strength"].default_value = 1.6
ckm.node_tree.links.new(ckm.node_tree.nodes["Image Texture"].outputs["Color"], bs_.inputs["Emission Color"])
bd.cyl("LampBase", PROPS, (4.62, 5.52, 0.58), 0.06, 0.32, bd.flat("LampBase", "#B89A6A", rough=0.4), verts=16)
bd.cyl("LampShade", PROPS, (4.62, 5.52, 0.86), 0.16, 0.2, bd.flat("LampShade", "#F6E9CF", rough=0.9, emit=1.2, emit_col="#FFD9A0"), verts=20, r2=0.11)
bl = bpy.data.lights.new("BedLamp", 'POINT'); bl.color = (1.0, 0.78, 0.5); bl.shadow_soft_size = 0.12
bedlamp = bd.link(bpy.data.objects.new("BedLamp", bl), PROPS); bedlamp.location = (4.62, 5.52, 0.98)
key_ranges(lambda v, f: (setattr(bl, "energy", v), bl.keyframe_insert("energy", frame=f)), 10.0, 34.0)
# wheelchair, little sneakers, calendar "AUGUST"
ph("wheelchair_01", (1.85, 4.2, 0.0), rotz=-90, target=(2, 0.95))
for dx in (-0.07, 0.07):
    bd.box("Sneaker%.2f" % dx, PROPS, 1.9 + dx - 0.045, 1.9 + dx + 0.045, 3.45, 3.62, 0.0, 0.07, bd.flat("SneakerW", "#F4F4F4", rough=0.6), bevel=0.02)
    bd.box("SneakerS%.2f" % dx, PROPS, 1.9 + dx - 0.047, 1.9 + dx + 0.047, 3.44, 3.63, 0.0, 0.02, bd.flat("SneakerSole", "#D9473F", rough=0.6))
bd.text_plane("Calendar", PROPS, (0.15, Y1 - 0.01, 1.55), (0, 0, 0), 0.5, 0.63, apng("cal_august.png"))
# Sam's chair at the bedside
chair, _ = ph("dining_chair_02", (2.42, 5.25, 0.0), rotz=-90, target=(2, 0.95))
# living room: sofa, coffee table, TV, shelves, plants, pictures, ceiling lamps
ph("sofa_02", (1.6, 1.0, 0.0), rotz=0, target=(0, 2.1))
ph("coffee_table_round_01", (1.6, 2.35, 0.0), target=(0, 0.9))
ph("Television_01", (-1.05, 3.0, 0.62), rotz=-90, target=(1, 1.1))
bd.box("TVStand", PROPS, -1.45, -0.95, 2.3, 3.7, 0.0, 0.62, M_DARKW, bevel=0.01)
ph("wooden_bookshelf_worn", (5.6, 6.2, 0.0), rotz=180, target=(0, 1.2))
ph("potted_plant_01", (-1.0, 5.9, 0.0), target=(2, 1.1))
ph("potted_plant_04", (6.2, 0.45, 0.0), target=(2, 0.9))
ph("hanging_picture_frame_01", (-1.44, 1.2, 1.6), rotz=-90, target=(2, 0.5))
ph("hanging_picture_frame_02", (5.2, Y1 - 0.02, 1.75), rotz=180, target=(2, 0.45))
ph("hanging_picture_frame_01", (-0.75, Y1 - 0.02, 1.85), rotz=180, target=(2, 0.4))
ph("hanging_picture_frame_02", (-1.44, 4.6, 1.75), rotz=-90, target=(2, 0.42))
ph("wall_clock", (5.6, Y1 - 0.02, 2.4), rotz=180, target=(2, 0.3))
ph("standing_picture_frame_01", (5.7, 6.15, 1.25), rotz=180, target=(2, 0.22))
ph("rubber_duck_toy", (4.55, 5.25, 0.585), rotz=200, target=(2, 0.08))
ph("throw_pillows_01", (1.6, 1.25, 0.45), target=(0, 1.2))
# kitchen: counter run along the back wall, upper cabinets, stove, fridge, island, pendant lamps
bd.box("Counter", PROPS, 6.8, 12.4, 5.85, 6.48, 0.0, 0.88, M_CAB, bevel=0.01)
bd.box("CounterTop", PROPS, 6.75, 12.45, 5.80, 6.49, 0.88, 0.92, M_TOP, bevel=0.005)
for x in (6.9, 7.65, 10.75, 11.5):
    bd.box("UpperCab%.1f" % x, PROPS, x, x + 0.7, 6.15, 6.48, 1.55, 2.35, M_CAB, bevel=0.01)
ph("electric_stove", (9.1, 6.1, 0.0), rotz=180, target=(0, 0.76)) if False else None
bd.box("Fridge", PROPS, 11.65, 12.42, 5.65, 6.46, 0.0, 1.95, bd.flat("Fridge", "#E9ECEE", rough=0.25, metal=0.2), bevel=0.03)
bd.box("FridgeHandle", PROPS, 11.68, 11.72, 5.6, 5.63, 0.9, 1.6, M_METAL)
bd.box("Island", PROPS, 8.4, 10.6, 2.95, 3.75, 0.0, 0.88, M_WOOD, bevel=0.01)
bd.box("IslandTop", PROPS, 8.35, 10.65, 2.9, 3.8, 0.88, 0.92, M_TOP, bevel=0.005)
M_BULB = bd.flat("WarmBulb", "#FFE2B0", rough=0.3, emit=12.0, emit_col="#FFD9A0")
for x in (8.9, 10.1):
    bd.cyl("Pendant%.1f" % x, PROPS, (x, 3.35, 2.05), 0.2, 0.16, bd.flat("PendantShade", "#F1EADB", rough=0.35), verts=24, r2=0.05)
    bd.cyl("PendantCord%.1f" % x, PROPS, (x, 3.35, 2.21), 0.006, 0.7, bd.flat("Cord", "#222222", rough=0.6), verts=6)
    bd.sphere("PendantBulb%.1f" % x, PROPS, (x, 3.35, 2.04), 0.05, M_BULB)
# living-room pendant (ref: a warm lamp over every room)
bd.cyl("LivPendant", PROPS, (2.4, 3.1, 2.25), 0.24, 0.18, bd.flat("PendantShade", "#F1EADB", rough=0.35), verts=24, r2=0.06)
bd.cyl("LivPendantCord", PROPS, (2.4, 3.1, 2.43), 0.006, 0.5, bd.flat("Cord", "#222222", rough=0.6), verts=6)
bd.sphere("LivPendantBulb", PROPS, (2.4, 3.1, 2.24), 0.055, M_BULB)
lp_ = bpy.data.lights.new("LivPendantL", 'POINT'); lp_.color = (1.0, 0.76, 0.48); lp_.shadow_soft_size = 0.1
bd.link(bpy.data.objects.new("LivPendantL", lp_), ENV).location = (2.4, 3.1, 2.1)
key_ranges(lambda v, f: (setattr(lp_, "energy", v), lp_.keyframe_insert("energy", frame=f)), 30.0, 45.0)
# rugs (round under the coffee table, runner by the stairs, round under the island) + gingham cloth on the island
def rug(name, png, x0, x1, y0, y1):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(x0, y0, 0.006), (x1, y0, 0.006), (x1, y1, 0.006), (x0, y1, 0.006)], [], [(0, 1, 2, 3)])
    me.uv_layers.new(name="UVMap")
    for i, (u, v) in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)]):
        me.uv_layers[0].data[i].uv = (u, v)
    m = bpy.data.materials.new(name + "_m"); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]; b.inputs["Roughness"].default_value = 0.95
    ti = m.node_tree.nodes.new("ShaderNodeTexImage"); ti.image = bpy.data.images.load(png)
    m.node_tree.links.new(ti.outputs["Color"], b.inputs["Base Color"])
    if "round" in os.path.basename(png):
        sep_ = m.node_tree.nodes.new("ShaderNodeTexCoord"); vm_ = m.node_tree.nodes.new("ShaderNodeVectorMath"); vm_.operation = 'DISTANCE'
        vm_.inputs[1].default_value = (0.5, 0.5, 0.0)
        m.node_tree.links.new(sep_.outputs["UV"], vm_.inputs[0])
        lt_ = m.node_tree.nodes.new("ShaderNodeMath"); lt_.operation = 'LESS_THAN'; lt_.inputs[1].default_value = 0.5
        m.node_tree.links.new(vm_.outputs["Value"], lt_.inputs[0]); m.node_tree.links.new(lt_.outputs[0], b.inputs["Alpha"])
    me.materials.append(m)
    return bd.link(bpy.data.objects.new(name, me), PROPS)


rug("RugRound", apng("rug_round.png"), 0.4, 2.8, 1.15, 3.55)
rug("RugKitchen", apng("rug_round.png"), 8.2, 10.8, 2.05, 4.65)
rug("RugRunner", apng("rug_runner.png"), -0.35, 0.45, 0.6, 3.0)
gm_ = bpy.data.materials.new("Gingham"); gm_.use_nodes = True
gb_ = gm_.node_tree.nodes["Principled BSDF"]; gb_.inputs["Roughness"].default_value = 0.9
ck_ = gm_.node_tree.nodes.new("ShaderNodeTexChecker"); ck_.inputs["Scale"].default_value = 14.0
ck_.inputs["Color1"].default_value = (0.92, 0.92, 0.95, 1); ck_.inputs["Color2"].default_value = (0.32, 0.42, 0.68, 1)
tcg_ = gm_.node_tree.nodes.new("ShaderNodeTexCoord"); gm_.node_tree.links.new(tcg_.outputs["Object"], ck_.inputs["Vector"])
gm_.node_tree.links.new(ck_.outputs["Color"], gb_.inputs["Base Color"])
bd.box("IslandCloth", PROPS, 8.3, 10.7, 2.85, 3.85, 0.92, 0.926, gm_)
bd.box("IslandClothF", PROPS, 8.3, 10.7, 2.844, 2.85, 0.62, 0.926, gm_)
ph("wooden_bowl_01", (9.5, 3.45, 0.92), target=(0, 0.34))
ph("wooden_cutting_board", (10.25, 3.3, 0.92), target=(0, 0.45))
ph("brass_pot_01", (8.0, 6.12, 0.92), target=(0, 0.3))
ph("ceramic_vase_01", (11.2, 6.15, 0.92), target=(2, 0.3))
ph("dining_table", (5.2, 1.4, 0.0), target=(0, 1.5)) if False else None
# stairs on the left wall: 13 steps, y 0.6 -> 4.37, z 0 -> 2.9, balusters on the open side (x = -0.42)
SR, ST = 0.223, 0.29
for i in range(13):
    y0 = 0.6 + i * ST
    bd.box("Step%02d" % i, ENV, X0, -0.45, y0, y0 + ST + 0.02, 0.0, (i + 1) * SR, M_WOOD)
    bd.box("Tread%02d" % i, ENV, X0, -0.43, y0 - 0.02, y0 + ST, (i + 1) * SR - 0.03, (i + 1) * SR + 0.005, M_DARKW)
    for k in range(2):
        yb = y0 + 0.07 + k * 0.145
        bd.box("Baluster%02d%d" % (i, k), ENV, -0.445, -0.415, yb - 0.015, yb + 0.015, (i + 1) * SR, (i + 1) * SR + 0.9, M_TRIM)

# room lights: warm ceiling areas (dim at night, off in daytime), kitchen pendants, string lights along the ceiling
def area(name, loc, size, color, night, day):
    ld = bpy.data.lights.new(name, 'AREA'); ld.size = size; ld.color = color
    o = bd.link(bpy.data.objects.new(name, ld), ENV); o.location = loc
    key_ranges(lambda v, f: (setattr(ld, "energy", v), ld.keyframe_insert("energy", frame=f)), day, night)
    return o


area("LivingLight", (2.5, 3.0, 2.85), 1.2, (1.0, 0.76, 0.48), 55, 190)
area("KitchenLight", (9.5, 3.4, 2.85), 1.4, (1.0, 0.78, 0.5), 170, 190)
area("DayFill", (4.0, 3.2, 2.86), 3.0, (1.0, 0.9, 0.75), 0, 260)
stl = bpy.data.lights.new("StairLamp", 'POINT'); stl.energy = 26; stl.color = (1.0, 0.75, 0.5); stl.shadow_soft_size = 0.2
bd.link(bpy.data.objects.new("StairLamp", stl), ENV).location = (-0.2, 2.2, 2.65)
for x in (8.9, 10.1):
    pl_ = bpy.data.lights.new("PendantL%.1f" % x, 'POINT'); pl_.energy = 45; pl_.color = (1.0, 0.8, 0.55); pl_.shadow_soft_size = 0.1
    bd.link(bpy.data.objects.new("PendantL%.1f" % x, pl_), ENV).location = (x, 3.35, 1.88)
for i, (p0, p1) in enumerate([((-1.3, 6.35, 2.75), (6.4, 6.35, 2.75)), ((-1.3, 0.15, 2.75), (6.4, 0.15, 2.75)), ((-1.35, 0.2, 2.75), (-1.35, 6.3, 2.75))]):
    bd.string_lights("RoomLights%d" % i, PROPS, p0, p1, sag=0.12, spacing=0.3, bulb_r=0.03,
                     colors=("#FFC27A", "#FF8A6A", "#9AD0FF", "#FFE7A0"), strength=9.0, seed=i)

# ---- birthday props: two cakes on the island (F3) and the cake on the bedside tray (K1)
cakeA, szA = ph("strawberry_chocolate_cake", (9.05, 3.35, 0.92), target=(0, 0.3))
cakeB, szB = ph("carrot_cake", (10.05, 3.35, 0.92), target=(0, 0.3))
M_FLAME = bd.flat("Flame", "#FFB347", emit=25.0, emit_col="#FFB347")


def number_candle(name, txt, loc, col):
    cu = bpy.data.curves.new(name, 'FONT'); cu.body = txt; cu.extrude = 0.012; cu.size = 0.11; cu.align_x = 'CENTER'
    o = bd.link(bpy.data.objects.new(name, cu), PROPS); o.location = loc; o.rotation_euler = (math.radians(90), 0, 0)
    o.data.materials.append(bd.flat(name + "_m", col, rough=0.4))
    fl = bd.sphere(name + "_flame", PROPS, (loc[0], loc[1], loc[2] + 0.13), 0.014, M_FLAME, scale=(1, 1, 1.8))
    lt = bpy.data.lights.new(name + "_glow", 'POINT'); lt.energy = 3; lt.color = (1, 0.7, 0.4); lt.shadow_soft_size = 0.03
    bd.link(bpy.data.objects.new(name + "_glow", lt), PROPS).location = (loc[0], loc[1], loc[2] + 0.17)
    for ob in (o, fl):
        for f_, h in ((1, True), (F(24.52), False), (F(27.30), True)):
            ob.hide_render = h; ob.keyframe_insert("hide_render", frame=f_)
    for f_, e_ in ((1, 0.0), (F(24.52), 3.0), (F(27.30), 0.0)):
        lt.energy = e_; lt.keyframe_insert("energy", frame=f_)
    kconst(lt)
    return o


number_candle("Num12", "12", (9.05, 3.35, 0.92 + min(szA.z, 0.2) + 0.005), "#3D7BE0")
number_candle("Num6", "6", (10.05, 3.35, 0.92 + min(szB.z, 0.2) + 0.005), "#E05BA0")
trayc, _ = ph("strawberry_chocolate_cake", (4.5, 5.0, 0.585), target=(0, 0.24))
for o in [trayc] + list(trayc.children_recursive):
    for f_, h in ((1, True), (F(52.86), False)):
        o.hide_render = h; o.keyframe_insert("hide_render", frame=f_)

# ---- windowsill candles (E): one goes out on "gone", the empty one lights on "the empty one"
SILL_Z = W1[2]
M_WAX = bd.flat("Wax", "#F6EEDC", rough=0.6)
for nm, x, t_out, t_in in (("CandleA", 1.38, 18.96, None), ("CandleB", 1.84, None, 20.05)):
    bd.cyl(nm, PROPS, (x, Y1 - 0.05, SILL_Z), 0.035, 0.24, M_WAX, verts=16)
    fl = bd.sphere(nm + "_flame", PROPS, (x, Y1 - 0.05, SILL_Z + 0.29), 0.022, M_FLAME, scale=(1, 1, 1.9))
    lt = bpy.data.lights.new(nm + "_glow", 'POINT'); lt.color = (1, 0.7, 0.4); lt.shadow_soft_size = 0.04
    bd.link(bpy.data.objects.new(nm + "_glow", lt), PROPS).location = (x, Y1 - 0.08, SILL_Z + 0.33)
    on, off = (1, 1.9), (0.0, 0.0)
    if t_out:
        for f_, s_, e_ in ((F(t_out) - 1, 1.0, 9.0), (F(t_out) + 7, 0.0, 0.0)):
            fl.scale = (s_, s_, 1.9 * s_); fl.keyframe_insert("scale", frame=f_); lt.energy = e_; lt.keyframe_insert("energy", frame=f_)
        for i in range(4):          # smoke wisp drifting toward the other candle
            sm = bd.sphere(nm + "_smoke%d" % i, FX, (x, Y1 - 0.05, SILL_Z + 0.3), 0.008 + 0.004 * i, bd.flat("Smoke", "#E4E6EA", rough=1.0))
            f_a = F(t_out) + 4 + i * 6
            sm.scale = (0, 0, 0); sm.keyframe_insert("scale", frame=1); sm.keyframe_insert("scale", frame=f_a - 1)
            sm.scale = (1, 1, 1); sm.location = (x, Y1 - 0.05, SILL_Z + 0.3); sm.keyframe_insert("scale", frame=f_a); sm.keyframe_insert("location", frame=f_a)
            sm.location = (x + 0.36 + 0.02 * i, Y1 - 0.06, SILL_Z + 0.4 + 0.04 * i); sm.scale = (1.5, 1.5, 1.5)
            sm.keyframe_insert("location", frame=f_a + 50); sm.keyframe_insert("scale", frame=f_a + 50)
            sm.scale = (0, 0, 0); sm.keyframe_insert("scale", frame=f_a + 64)
    else:
        for f_, s_, e_ in ((1, 0.0, 0.0), (F(t_in), 0.0, 0.0), (F(t_in) + 6, 1.0, 9.0)):
            fl.scale = (s_, s_, 1.9 * s_); fl.keyframe_insert("scale", frame=f_); lt.energy = e_; lt.keyframe_insert("energy", frame=f_)

# ================================================================ classroom (x 38..46): math class, a kid naps (C1 12.52-15.40)
CX = 38.0
M_CLW = bd.flat("ClassWall", "#E6E2C8", rough=0.9)
bd.box("ClassFloor", ENV, CX, CX + 8, 0, 8, -0.05, 0.0, bd.pbr("ClassFloor", "WoodFloor041", scale=2.0, tint=(0.9, 0.9, 0.85, 1)))
bd.box("ClassCeil", ENV, CX, CX + 8, 0, 8, 3.0, 3.1, M_CEIL)
bd.box("ClassBack", ENV, CX, CX + 8, 8.0, 8.15, 0, 3.0, M_CLW)
bd.box("ClassRight", ENV, CX + 8, CX + 8.15, 0, 8, 0, 3.0, M_CLW)
bd.box("ClassFront", ENV, CX, CX + 8, -0.15, 0, 0, 3.0, M_CLW)
for i, (ya, yb) in enumerate(((0, 1.0), (2.6, 3.3), (4.9, 5.6), (7.2, 8.0))):       # left wall with 3 big windows (day light)
    bd.box("ClassLeft%d" % i, ENV, CX - 0.15, CX, ya, yb, 0, 3.0, M_CLW)
for (ya, yb) in ((1.0, 2.6), (3.3, 4.9), (5.6, 7.2)):
    bd.box("ClassWinLo%.1f" % ya, ENV, CX - 0.15, CX, ya, yb, 0, 0.9, M_CLW)
    bd.box("ClassWinHi%.1f" % ya, ENV, CX - 0.15, CX, ya, yb, 2.5, 3.0, M_CLW)
bd.text_plane("MathBoard", PROPS, (CX + 4.0, 7.965, 1.65), (0, 0, 0), 3.2, 1.8, apng("math_board.png"))
bd.box("BoardFrame", PROPS, CX + 2.3, CX + 5.7, 7.98, 8.0, 0.7, 2.6, M_DARKW)
ph("wall_clock", (CX + 6.6, 7.98, 2.35), rotz=180, target=(2, 0.35))
desk, dsz = ph("SchoolDesk_01", (-200, -200, 0), target=(0, 0.75))
cl_sun = bpy.data.lights.new("ClassFill", 'AREA'); cl_sun.size = 4.0; cl_sun.energy = 1000; cl_sun.color = (1.0, 0.95, 0.88)
bd.link(bpy.data.objects.new("ClassFill", cl_sun), ENV).location = (CX + 4, 4, 2.95)
win_l = bpy.data.lights.new("ClassWindow", 'AREA'); win_l.size = 6.0; win_l.energy = 900; win_l.color = (0.9, 0.95, 1.0)
wl = bd.link(bpy.data.objects.new("ClassWindow", win_l), ENV); wl.location = (CX - 0.6, 4, 1.7); wl.rotation_euler = (0, math.radians(-90), 0)
SEATS = [(CX + 1.9 + c * 2.1, 2.3 + r * 1.7) for r in range(3) for c in range(3)]
students = []
SLEEPER = 4                                  # middle seat
for i, (x, y) in enumerate(SEATS):
    bd.dup_tree(desk, PROPS, (x, y + 0.55, 0.0), rotz=0)
    M_CH = bd.flat("ChairSeat", "#3E6E9E", rough=0.5)
    bd.box("ChairSeat%d" % i, PROPS, x - 0.21, x + 0.21, y - 0.2, y + 0.2, 0.42, 0.46, M_CH, bevel=0.01)
    bd.box("ChairBack%d" % i, PROPS, x - 0.21, x + 0.21, y - 0.24, y - 0.2, 0.46, 0.85, M_CH, bevel=0.01)
    for (lx, ly) in ((x - 0.18, y - 0.17), (x + 0.18, y - 0.17), (x - 0.18, y + 0.17), (x + 0.18, y + 0.17)):
        bd.cyl("ChairLeg%d_%.2f%.2f" % (i, lx, ly), PROPS, (lx, ly, 0.0), 0.014, 0.42, M_METAL, verts=8)
    kid = (cast.make("Mom", CHARS, tag="ClassMomKid") if False else None)
    h = rnd.uniform(1.18, 1.32)
    if i == SLEEPER:
        faces = (("Don't Wake Me Up.png", 1),)
    else:
        faces = ((rnd.choice(["Thinking.png", "Concerned.png", "Friendly Smile.png", "Smug.png"]), 1),)
        if i in (3, 5):
            faces = faces + (("Laughing Fun Face.png", F(14.45)),)
    k = bd.spawn_char("Student%d" % i, CHARS, h, skin=rnd.choice(["#F2C9A0", "#E0A878", "#C88A5A", "#8D5A3B", "#F0B48A"]),
                      hat=("#7BE36B" if i == SLEEPER else rnd.choice(["#D9473F", "#2F6BD8", "#3FA36B"]) if rnd.random() < 0.3 else None),
                      hair=(None if (i == SLEEPER or rnd.random() < 0.3) else rnd.choice([("rbx", "Man_238", "Brown_Hair", None), ("rbx", "Woman_239", "Chestnut_Bun", None),
                                                                        ("rbx", "John_126", "John_s_Hair", "dark"), ("rbx", "Lin_130", "Lin_s_Hair", None)])),
                      faces=faces)
    try:
        import mod_clothes
        mod_clothes.dress(k, style=rnd.choice(["hoodie", "sweater", "flannel"]), seed=500 + i)
    except Exception:
        pass
    seat_top = 0.46
    bd.place(k, 1, (x, y, seat_top), 0)
    try:
        mocap.apply_clip(k, "sit", F(12.0), F(15.6), offset=rnd.uniform(0, 4))
    except Exception as e:
        print("sit clip failed", e)
        bd.pose(k, 1, {**bd.REST, **cast.SIT})
    students.append(k)
sl = students[SLEEPER]
try:
    mocap.layer(sl, F(12.0), F(14.0), {"Uppertorso": (-12, 0, 0), "Head": (-18, 0, 8)}, ease=8)          # dozing, head nodding
    mocap.layer(sl, F(14.04), F(15.6), {"Uppertorso": (-40, 0, 0), "Head": (-20, 60, 0), "Upperarm.L": (70, 0, 20), "Upperarm.R": (70, 0, -20)}, ease=4)
except Exception as e:
    print("sleeper layer failed", e)
teacher = bd.spawn_char("Teacher", CHARS, 1.78, skin="#C88A5A", hair=("rbx", "Woman_239", "Chestnut_Bun", "dark"), faces=(("Woman Face.png", 1), ("I Am Not Amused.png", F(14.6))))
try:
    import mod_clothes
    mod_clothes.dress(teacher, style="sweater", coat="#6B4E8C", seed=77)
except Exception:
    pass
bd.place(teacher, 1, (CX + 5.2, 7.25, 0.0), 200)
try:
    mocap.apply_clip(teacher, "talk", F(12.0), F(15.6), offset=1.0)
    mocap.layer(teacher, F(12.6), F(13.6), {"Upperarm.L": (120, 0, -30)}, ease=8)       # points at the board
except Exception as e:
    print("teacher clip failed", e)


def sprite(name, png, loc, size, f_on, f_off, rise=0.35, coll=FX):
    """emissive transparent sprite (music note / Zzz) that fades in, rises and drifts."""
    me = bpy.data.meshes.new(name)
    me.from_pydata([(-size / 2, 0, -size / 2), (size / 2, 0, -size / 2), (size / 2, 0, size / 2), (-size / 2, 0, size / 2)], [], [(0, 1, 2, 3)])
    me.uv_layers.new(name="UVMap")
    for i, (u, v) in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)]):
        me.uv_layers[0].data[i].uv = (u, v)
    m = bpy.data.materials.new(name + "_m"); m.use_nodes = True; t = m.node_tree
    t.nodes.remove(t.nodes["Principled BSDF"])
    tx = t.nodes.new("ShaderNodeTexImage"); tx.image = bpy.data.images.load(png, check_existing=True)
    em = t.nodes.new("ShaderNodeEmission"); em.inputs["Strength"].default_value = 1.6
    tr = t.nodes.new("ShaderNodeBsdfTransparent"); mx = t.nodes.new("ShaderNodeMixShader")
    t.links.new(tx.outputs["Color"], em.inputs["Color"]); t.links.new(tx.outputs["Alpha"], mx.inputs["Fac"])
    t.links.new(tr.outputs[0], mx.inputs[1]); t.links.new(em.outputs[0], mx.inputs[2])
    t.links.new(mx.outputs[0], t.nodes["Material Output"].inputs["Surface"])
    me.materials.append(m)
    o = bd.link(bpy.data.objects.new(name, me), coll)
    o.location = loc; o.scale = (0, 0, 0); o.keyframe_insert("scale", frame=1); o.keyframe_insert("scale", frame=f_on)
    o.keyframe_insert("location", frame=f_on)
    o.scale = (1, 1, 1); o.keyframe_insert("scale", frame=f_on + 8)
    o.location = (loc[0] + 0.12, loc[1], loc[2] + rise); o.keyframe_insert("location", frame=f_off)
    o.keyframe_insert("scale", frame=f_off - 8); o.scale = (0, 0, 0); o.keyframe_insert("scale", frame=f_off)
    return o


slx, sly = SEATS[SLEEPER]
for i in range(3):
    z = sprite("Zzz%d" % i, apng("zzz.png"), (slx - 0.12 - 0.06 * i, sly + 0.25, 1.12 + 0.1 * i), 0.1 + 0.03 * i, F(14.25) + 14 * i, F(15.5), rise=0.35)
    z.rotation_euler = (0, 0, math.radians(-90))

# ================================================================ cast: Sam, Noah, Mom, Dad, Doctor
NOAH_FACES = (("Friendly Smile.png", 1), ("Joyful Smile.png", F(24.0)), ("Don't Wake Me Up.png", F(27.3)),
              ("Cheerful Grin.png", F(36.44)), ("Super Happy Joy.png", F(39.2)), ("Thinking.png", F(39.98)),
              ("Friendly Smile.png", F(42.9)), ("Don't Wake Me Up.png", F(44.1)), ("Xtreme Happy.png", F(52.86)), ("Whistle.png", F(55.2)))
SAM_FACES = (("Friendly Smile.png", 1), ("Cheerful Grin.png", F(22.0)), ("Friendly Smile.png", F(36.44)), ("Concerned.png", F(44.1)),
             ("Absolutely Shocked.png", F(51.98)), ("Friendly Smile.png", F(52.86)))
MOM_FACES = (("Woman Face.png", 1), ("Singing.png", F(33.5)), ("Concerned.png", F(44.1)), ("I Am Not Amused.png", F(50.3)),
             ("Smiling Girl.png", F(52.86)))
noah = cast.make("Noah", CHARS, faces=NOAH_FACES, party_hat="#E8546B")        # hats built at the origin, shown only in K
sam = cast.make("Sam", CHARS, faces=SAM_FACES, party_hat="#3D7BE0")
mom = cast.make("Mom", CHARS, faces=MOM_FACES, party_hat="#7BE36B")
dad = cast.make("Dad", CHARS, faces=(("Man Face.png", 1), ("Friendly Smile.png", F(53.2))), party_hat="#F2C230")
doc = cast.make("Doctor", CHARS, faces=(("Concerned.png", 1),))
sN = 1.02 / 5.2
NOAH_POS = (3.5, 5.80, BZ - 1.49 * sN)
bd.place(noah, 1, NOAH_POS, 180)
for f in range(1, END + 1, 12):              # sitting up in bed, legs under the blanket, slow breathing
    b_ = math.sin(f / 150.0 * math.tau)
    bd.pose(noah, f, {**cast.SIT_BED, "Lowertorso": (0, 0, 0), "Uppertorso": (9 + 1.5 * b_, 0, 0)})
bd.pose(noah, 1, {"Upperarm.L": (12, 0, 6), "Upperarm.R": (12, 0, -6)})
# Noah's head / arms acting
cast.head_beats(noah, [(0, (4, 0, 0)), (22.62, (2, 6, 4)), (23.3, (8, 0, -6)), (24.1, (6, -8, 6)), (27.3, (-14, 10, 16)),
                       (33.16, (-14, 10, 16)), (36.44, (4, -62, 4)), (39.2, (10, -56, -4)), (39.98, (6, -75, 0)),
                       (42.75, (6, -72, 0)), (42.95, (2, 0, 0)), (44.1, (-14, 10, 16)), (52.86, (4, -30, 0)), (55.15, (-8, -12, 0))], F)
bd.pose(noah, F(23.25), {"Upperarm.R": (12, 0, -6)}); bd.pose(noah, F(23.4), {"Upperarm.R": (150, 0, -20)})
bd.pose(noah, F(23.6), {"Upperarm.R": (150, 0, -38)}); bd.pose(noah, F(23.8), {"Upperarm.R": (150, 0, -20)}); bd.pose(noah, F(24.0), {"Upperarm.R": (12, 0, -6)})
# promise (I1): Noah's left arm reaches toward Sam's hand
bd.pose(noah, F(36.9), {"Upperarm.R": (12, 0, -6)}); bd.pose(noah, F(37.2), {"Upperarm.R": (68, 0, 0)})
bd.pose(noah, F(39.6), {"Upperarm.R": (68, 0, 0)}); bd.pose(noah, F(39.95), {"Upperarm.R": (12, 0, -6)})
bd.pose(noah, F(52.86) - 1, {"Upperarm.L": (12, 0, 6), "Upperarm.R": (12, 0, -6)})
# Sam set-ups
sS = 1.42 / 5.2


def stage(a, t, loc, rz):
    bd.place(a, F(t), loc, rz)


stage(sam, 1, (6.0, 3.2, 0.0), 180)               # F1 intro, facing the camera
stage(sam, 36.44, (2.52, 5.55, 0.0), -90)          # I1 at Noah's right side, facing him (14 cm back: his arm was inside the bed rail)
stage(sam, 44.10, (-0.95, 2.52, 7 * SR), 180)         # J1 sitting on step 7 facing down the stairs (8 cm forward: his back was in the next step)
stage(sam, 51.64, (-0.95, 2.6, 7 * SR), 180)          # J4 keeps its rendered framing
stage(sam, 52.86, (2.5, 3.95, 0.0), -30)           # K1 left of the bed, facing Noah
cast.hold(sam)
try:
    mocap.apply_clip(sam, "idle", F(20.5), F(36.44), offset=0.5)
    mocap.wave(sam, F(21.25), F(21.95), side="R")
    mocap.apply_clip(sam, "idle", F(36.44), F(44.1), blend_in=0, offset=1.2)
    mocap.layer(sam, F(36.9), F(39.95), {"Upperarm.R": (72, 0, -18)}, ease=10)          # hand out for the promise
    mocap.apply_clip(sam, "sit", F(44.1), F(52.86), blend_in=0, offset=0.3)
    mocap.layer(sam, F(44.1), F(52.86), {"Head": (-6, 45, 0), "Uppertorso": (-8, 25, 0)}, ease=6)   # turned to peek at the kitchen
    mocap.layer(sam, F(51.85), F(52.86), {"Head": (8, 0, 0)}, ease=3)
    mocap.apply_clip(sam, "idle", F(52.86), END, blend_in=0, offset=2.0)
except Exception as e:
    import traceback; traceback.print_exc()
cast.head_beats(sam, [(36.44, (6, 14, 0)), (37.9, (8, 10, -6)), (39.2, (-6, 12, 0)), (39.5, (4, 12, 0))], F)
# Mom set-ups: kitchen island (H, day), kitchen with the doctor (J, night), beside the bed with the candle (K)
stage(mom, 1, (9.5, 4.05, 0.0), 180)
stage(mom, 44.10, (8.95, 4.35, 0.0), -90)
stage(mom, 52.86, (2.55, 5.35, 0.0), -90)
cast.hold(mom)
try:
    mocap.apply_clip(mom, "idle", F(20.5), F(44.1), offset=0.8)
    mocap.layer(mom, F(33.0), F(36.6), {"Upperarm.R": (58, 0, 8), "Upperarm.L": (40, 0, -8)}, ease=8,
                osc={"Upperarm.R": ((10, 0, 10), 26, 0.0)})                                 # stirring the bowl
    mocap.layer(mom, F(33.4), F(36.6), {"Head": (2, 0, 0)}, ease=10, osc={"Head": ((0, 0, 7), 52, 0.0)})   # humming sway
    mocap.apply_clip(mom, "idle", F(44.1), F(52.86), blend_in=0, offset=0.2)
    mocap.layer(mom, F(49.6), F(51.6), {"Head": (4, 0, 0)}, ease=6, osc={"Head": ((5, 0, 0), 30, 0.0)})    # firm nods
except Exception as e:
    import traceback; traceback.print_exc()
# Doctor (J only), Dad (K only)
stage(doc, 1, (10.15, 4.3, 0.0), 90)
cast.hold(doc)
stage(dad, 1, (1.75, 5.65, 0.0), -80)
cast.hold(dad)
try:
    mocap.apply_clip(doc, "talk", F(44.0), F(52.9), offset=0.6)
    mocap.apply_clip(dad, "idle", F(52.5), END, offset=1.5)
    mocap.clap(dad, F(53.3), F(54.6))
except Exception as e:
    import traceback; traceback.print_exc()


def show_only(a, ranges):
    objs = [o for o in [a] + list(a.children_recursive) if not o.hide_render]
    for o in objs:
        try:
            o.driver_remove("hide_render")          # the rig drives head visibility; keys must win
        except Exception:
            pass
        o.hide_render = True; o.keyframe_insert("hide_render", frame=1)
        for (t0, t1) in ranges:
            o.hide_render = False; o.keyframe_insert("hide_render", frame=F(t0))
            o.hide_render = True; o.keyframe_insert("hide_render", frame=F(t1))


show_only(doc, [(44.10, 52.86)])
show_only(dad, [(52.86, 56.0)])
show_only(mom, [(20.92, 24.52), (33.16, 44.10), (44.10, 56.0)])
show_only(sam, [(20.92, 22.62), (36.44, 39.98), (44.10, 56.0)])
for k in sleds:
    show_only(k, [(39.6, 44.2)])
# party hats (K only): replace whatever show_only keyed on them
for nm in ("Noah", "Sam", "Dad", "Mom"):
    for part in ("_hatCone", "_hatPom"):
        o = bpy.data.objects.get(nm + part)
        if o is None:
            continue
        for fc in bd.FC(o):
            if fc.data_path == "hide_render":
                fc.keyframe_points.clear()
        for f_, h in ((1, True), (F(52.86), False)):
            o.hide_render = h; o.keyframe_insert("hide_render", frame=f_)

# K: Mom and Noah hold ONE candle (their inner hands meet on it), Noah blows, white flash
sc.frame_set(F(52.86)); bpy.context.view_layer.update()
CP, HN, HM = mod_actors.candle_pair(noah, mom, (4.2, 4.3, 1.4), "MN", F(52.86), F(55.45), END + 1, bd.flat("CandlePink2", "#E05BA0", rough=0.4), PROPS,
                                    slide_frame=F(52.86))
cast.hold(mom)
bd.pose(noah, F(52.86), HN); bd.pose(noah, END, HN)
bd.pose(mom, F(52.86), HM); bd.pose(mom, END, HM)
# hands must not slide into the candle while the breathing keys run: hold the gripping arm from the cut on
for f in range(F(52.86), END + 1, 12):
    bd.pose(noah, f, HN); bd.pose(mom, f, HM)
bd.pose(noah, F(55.15), {"Head": (-8, -12, 0)}); bd.pose(noah, F(55.3), {"Head": (-16, -8, 0)})

# ================================================================ cameras (one per shot; markers bind them)
def dshot(name, t0, t1, l0, g0, l1, g1, fov0=45, fov1=None, r0=0, r1=0, shake=0.22):
    return mod_cam.drift_shot(name, CAMS, t0, t1, l0, g0, l1, g1, r0, r1, fov0, fov1, shake=shake)


nh = Vector((NOAH_POS[0], NOAH_POS[1], NOAH_POS[2] + 4.6 * sN))      # Noah's head
SHOTS = []
# C1 classroom: board + teacher, dolly down the aisle to the napping kid
SHOTS.append(mod_cam.oner("H_C1_class", CAMS, [(12.52, (CX + 2.95, 0.5, 1.8), (CX + 4.4, 7.5, 1.5), 0, 58),
                                                  (13.4, (CX + 2.95, 2.0, 1.55), (CX + 4.2, 6.5, 1.3), -2, 54),
                                                  (14.1, (CX + 2.95, 3.6, 1.35), (slx, sly + 0.2, 0.98), -3, 50),
                                                  (15.40, (CX + 2.88, 4.22, 1.08), (slx, sly + 0.2, 0.96), -2, 48)], F(12.52), F(15.40), shake=0.22))
# E windowsill candles
SHOTS.append(dshot("H_E1_candles", 18.20, 19.50, (1.62, 5.0, 1.16), (1.61, Y1 - 0.05, 1.02), (1.62, 5.16, 1.14), (1.61, Y1 - 0.05, 1.02), 40, 38))
SHOTS.append(dshot("H_E2_empty", 19.50, 20.92, (1.98, 5.62, 1.1), (1.84, Y1 - 0.05, 1.05), (1.93, 5.76, 1.08), (1.84, Y1 - 0.05, 1.06), 36, 34, 2, -1))
# F intro
SHOTS.append(dshot("H_F1_sam", 20.92, 22.62, (6.0, 0.8, 1.3), (6.0, 3.2, 1.02), (6.0, 1.3, 1.28), (6.0, 3.2, 1.05), 50, 46))
SHOTS.append(dshot("H_F2_noah", 22.62, 24.52, (3.2, 3.4, 1.2), tuple(nh), (3.3, 3.9, 1.15), tuple(nh), 42, 38, -2, 1))
SHOTS.append(dshot("H_F3_cakes", 24.52, 27.30, (8.7, 2.35, 1.28), (9.05, 3.35, 1.05), (10.35, 2.4, 1.24), (10.05, 3.35, 1.05), 38, 36))
# G night: the bed, the monitor, August
SHOTS.append(dshot("H_G1_bed", 27.30, 29.06, (6.9, 0.7, 1.75), (3.5, 5.4, 0.9), (6.3, 1.15, 1.68), (3.5, 5.4, 0.9), 56, 52))
SHOTS.append(dshot("H_G2_monitor", 29.06, 31.24, (4.25, 5.35, 1.33), (4.42, 6.08, 1.31), (4.33, 5.55, 1.32), (4.42, 6.08, 1.31), 36, 32))
SHOTS.append(mod_cam.oner("H_G3_august", CAMS, [(31.24, (1.25, 2.75, 0.32), (1.9, 3.55, 0.06), 0, 48),
                                                  (32.3, (1.0, 3.9, 1.1), (0.4, 6.0, 1.4), 0, 46),
                                                  (33.16, (0.6, 4.9, 1.5), (0.15, Y1, 1.55), 0, 42)], F(31.24), F(33.16), shake=0.2))
# H Mom bakes
SHOTS.append(dshot("H_H1_mom", 33.16, 36.44, (9.0, 1.55, 1.5), (9.5, 4.0, 1.5), (9.3, 2.2, 1.45), (9.5, 4.0, 1.52), 44, 40))
# I promise, Hill Street
mid_pr = Vector((3.15, 5.2, 0.95))
SHOTS.append(dshot("H_I1_promise", 36.44, 39.98, (3.12, 3.2, 1.38), (3.08, 5.65, 1.15), (3.1, 3.55, 1.34), (3.08, 5.65, 1.15), 46, 44))
# I2: straight at the window (sill candles + the sledders on Hill Street); the IV pole and the bed stay out of frame
SHOTS.append(dshot("H_I2_window", 39.98, 44.10, (1.62, 4.5, 1.45), (1.6, Y1 + 0.5, 1.55), (1.61, 4.75, 1.46), (1.6, Y1 + 0.5, 1.56), 50, 47))
# J night before
# J1: from lower on the stairs, looking up at Sam (no stair posts across his face)
SHOTS.append(dshot("H_J1_stairs", 44.10, 47.22, (-0.75, 0.75, 1.25), (-0.95, 2.45, 1.95), (-0.74, 0.95, 1.32), (-0.95, 2.45, 1.98), 52, 48))
mh = Vector((8.95, 4.35, 1.70 * 0.88)); dh = Vector((10.15, 4.3, 1.78 * 0.88))
SHOTS.append(dshot("H_J2_doctor", 47.22, 49.56, tuple(mh + Vector((-0.35, -0.9, 0.02))), tuple(dh), tuple(mh + Vector((-0.25, -0.78, 0.0))), tuple(dh), 40, 36))
SHOTS.append(dshot("H_J3_mom", 49.56, 51.64, tuple(dh + Vector((0.1, -0.95, -0.05))), tuple(mh), tuple(dh + Vector((0.05, -0.8, -0.05))), tuple(mh), 38, 34))
sh_ = Vector((-0.95, 2.6, 7 * SR + 0.68))
SHOTS.append(dshot("H_J4_samshock", 51.64, 52.86, (0.25, 2.05, sh_.z + 0.02), tuple(sh_), (0.05, 2.15, sh_.z + 0.02), tuple(sh_), 40, 34))
# K birthday candle
SHOTS.append(dshot("H_K1_candle", 52.86, 55.92, (4.3, 4.3, 1.55), (3.3, 5.6, 1.15), (4.15, 4.55, 1.5), (3.3, 5.6, 1.15), 48, 44))
kcam = SHOTS[-1]
# white puff flash at the end of K (55.60-55.92): an emissive card in front of the lens
wm = bpy.data.materials.new("WhiteoutK"); wm.use_nodes = True
wn = wm.node_tree; wn.nodes.remove(wn.nodes["Principled BSDF"])
we = wn.nodes.new("ShaderNodeEmission"); we.inputs["Color"].default_value = (1, 1, 1, 1)
wt = wn.nodes.new("ShaderNodeBsdfTransparent"); wmx = wn.nodes.new("ShaderNodeMixShader")
wn.links.new(wt.outputs[0], wmx.inputs[1]); wn.links.new(we.outputs[0], wmx.inputs[2]); wn.links.new(wmx.outputs[0], wn.nodes["Material Output"].inputs["Surface"])
fac = wmx.inputs["Fac"]
for f_, v in ((1, 0.0), (F(55.58), 0.0), (F(55.84), 1.0), (END, 1.0)):
    fac.default_value = v; fac.keyframe_insert("default_value", frame=f_)
for f_, v in ((1, 0.0), (F(55.58), 0.0), (F(55.84), 3.0), (END, 3.0)):
    we.inputs["Strength"].default_value = v; we.inputs["Strength"].keyframe_insert("default_value", frame=f_)
card = bd.box("WhiteCardK", FX, -1, 1, -1, 1, 0, 0.001, wm)
card.parent = kcam; card.location = (0, 0, -0.05); card.scale = (0.1, 0.16, 1); card.visible_shadow = False

# ================================================================ checks + render settings
camqa = None
try:
    import mod_camqa as camqa
except Exception as e:
    print("camqa not used", e)
if camqa:
    allq = []
    for cm in SHOTS:
        mk = [m for m in sc.timeline_markers if m.camera == cm]
        if not mk:
            continue
        f0 = mk[0].frame
        nxt = sorted([m.frame for m in sc.timeline_markers if m.frame > f0])
        f1 = (nxt[0] if nxt else END) - 1
        try:
            camqa.auto_fix_clearance(cm, f0, f1, min_clear=0.12)
            iss, summ = camqa.check_camera(cm, f0, f1, subjects=None, step=3)
            allq += iss
            print("CAMQA", cm.name, {k: summ.get(k) for k in ("ok", "errors", "warnings", "min_clearance")})
        except Exception as e:
            print("camqa failed", cm.name, e)
    try:
        camqa.report_md(allq, OUT + "camqa_house.md")
    except Exception:
        pass
bd.render_setup()
sc.frame_set(F(21.5))
bpy.ops.wm.save_as_mainfile(filepath=OUT + "house.blend")
print("SAVED", OUT + "house.blend")
