# scene_town.py (the "hook" scene) — the 5-second opening as ONE continuous camera move (reference grammar):
# crowd street -> birthday party ("birthday") -> whip -> kid+dad holding one candle ("trade bodies") -> whip up to the
# clock tower at 5:59 with the sunrise glow ("until sunrise") -> cut-in on the hands + candle ("you both hold the candle")
#
# Prop slots (set them in snx_config.json "props"; any empty slot gets a simple stand-in):
#   house_a, house_b  - two free low-poly suburban houses (.glb), about 10-12 m wide   (used by mod_town)
#   pines             - a conifer / pine tree pack                                     (used by mod_town)
#   oaks              - a bare deciduous tree (winter oak), the grandkid climbs one     (used by mod_town)
#   fence             - one low picket fence section                                   (used by mod_town)
#   mailbox           - a US-style post mailbox                                        (used by mod_town)
#   cars              - a parked car (or a car pack)                                   (used by mod_town)
#   street_lamp       - one old-style street lamp post, about 4 m tall
# Run:  blender -b --python scene_town.py   (env: BD_OUT output folder, BD_SECONDS length, BD_CROWD walkers)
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
from mathutils import Vector
import snx_config as cfg
import bd, mod_town, mod_actors
try:
    import mod_cam
except ImportError:
    raise SystemExit("SNX: mod_cam.py not found. Install the snx-style-camera-movement skill next to snx-style.")

OUT = os.path.join(os.environ.get("BD_OUT") or cfg.project("builds"), "")      # always ends with a separator
os.makedirs(OUT, exist_ok=True)
F = bd.F
END = F(float(os.environ.get('BD_SECONDS', '18.2')))
sc = bd.reset(END)
ENV, PROPS, CHARS, CAMS, FX = [bd.coll(n) for n in ("ENV", "PROPS", "CHARS", "CAMS", "FX")]
rnd = random.Random(11)


def try_mod(name):
    try:
        return __import__(name)
    except Exception as e:
        print("MODULE", name, "not used:", repr(e)[:120])
        return None


# ---------------------------------------------------------------- world + town
TOWER = Vector((62.0, -3.5, 0.0))
W, moon = mod_town.night_sky(moon_dir=(0.93, 0.10, 0.36), glow_dir=(1.0, -0.05, 0.0))
mod_town.ground(ENV, -70, 110)
H = mod_town.houses(PROPS)
oaks, pines, oak = mod_town.trees_fences(ENV, H)
PARKED_CARS = mod_town.cars(PROPS)

tower_mod = try_mod("mod_tower")
if tower_mod:
    TROOT = tower_mod.clock_tower(PROPS, loc=tuple(TOWER), height=20.0, hour=5, minute=59, rotz=-90)
else:                                   # stand-in: stone shaft + glowing 5:59 dial
    M_ST = bd.pbr("TowerStone", "Bricks075A", scale=1.2, tint=(0.75, 0.7, 0.68, 1), snow=0.8)
    bd.box("Tower", PROPS, TOWER.x - 2.5, TOWER.x + 2.5, TOWER.y - 2.5, TOWER.y + 2.5, 0, 15, M_ST, bevel=0.05)
    bd.box("TowerTop", PROPS, TOWER.x - 2.8, TOWER.x + 2.8, TOWER.y - 2.8, TOWER.y + 2.8, 15, 15.4, M_ST)
    rf = bd.cyl("TowerRoof", PROPS, (TOWER.x, TOWER.y, 15.4), 3.4, 6.0, bd.flat("Slate", "#2E3240", rough=0.7), verts=4, r2=0.05)
    rf.rotation_euler.z = math.radians(45)
    dial = bd.cyl("Dial", PROPS, (TOWER.x - 2.52, TOWER.y, 11.2), 1.5, 0.04, bd.flat("DialM", "#FFF6E0", emit=4.0, emit_col="#FFE9C0"), verts=48)
    dial.rotation_euler = (0, math.radians(90), 0); dial.location = (TOWER.x - 2.56, TOWER.y, 11.2)

street = try_mod("mod_street")
lamp_heads = []
if street:
    try:
        lamp_heads = street.street_lamps(PROPS, -40, 56)
        street.street_strings(PROPS, lamp_heads)
        street.luminaria(PROPS, -40, 56, 1.85, 0.15)
        street.luminaria(PROPS, -40, 56, -8.75, 0.15)
        street.snowbanks(PROPS, -40, 56)
        for (r, side, x, k) in H:
            try:
                street.house_lights(PROPS, r, side)
            except Exception as e:
                print("house_lights failed", e)
    except Exception as e:
        print("mod_street failed, using fallback", e)
        street = None
if not street:
    LAMP_FILE = cfg.asset("street_lamp")
    if LAMP_FILE:
        lamp, _ = bd.import_glb(LAMP_FILE, "Lamp0", PROPS, loc=(-400, -400, 0), target=(2, 4.2), snow=1.0)
    else:                               # stand-in post: dark pole + base under the glowing globe
        cfg.missing("prop slot street_lamp (plain lamp posts used)", cfg.download_for("props"))
        lamp = bd.link(bpy.data.objects.new("Lamp0", None), PROPS)
        M_POST = bd.flat("LampPost", "#23262B", rough=0.45, metal=0.6)
        for nm_, r_, z_, h_ in (("LampPole", 0.055, 0.0, 3.85), ("LampBase", 0.13, 0.0, 0.45), ("LampCap", 0.09, 3.82, 0.06)):
            p_ = bd.cyl(nm_, PROPS, (0, 0, z_), r_, h_, M_POST, verts=16)
            p_.parent = lamp
        lamp.location = (-400, -400, 0)
    M_GLOBE = bd.flat("LampGlobe", "#FFE2B0", rough=0.3, emit=9.0, emit_col="#FFD199")
    for i, x in enumerate(range(-36, 57, 12)):
        for (y, z0, off) in ((0.25, 0.15, 0), (-7.15, 0.15, 6)):
            xx = x + off
            if xx > 56:
                continue
            bd.dup_tree(lamp, PROPS, (xx, y, z0))
            head = Vector((xx, y, z0 + 4.0))
            bd.sphere("Globe%d_%d" % (i, int(y)), PROPS, tuple(head), 0.17, M_GLOBE)
            L = bpy.data.lights.new("LampL", 'POINT'); L.energy = 70; L.color = (1.0, 0.78, 0.5); L.shadow_soft_size = 0.15
            bd.link(bpy.data.objects.new("LampL", L), PROPS).location = head - Vector((0, 0, 0.25))
            lamp_heads.append((head, "N" if y > -3 else "S"))
    # zig-zag strands across the road + lengthwise along both sidewalks
    cols = ("#FFC27A", "#FFC27A", "#FFC27A", "#FF5A4A", "#5AE07A", "#FFD24A")
    for i, x in enumerate(range(-36, 50, 12)):
        bd.string_lights("StrX%d" % i, PROPS, (x, 0.25, 4.6), (x + 6, -7.15, 4.6), sag=0.9, colors=cols, strength=22, seed=i)
        bd.string_lights("StrY%d" % i, PROPS, (x + 6, -7.15, 4.6), (x + 12, 0.25, 4.6), sag=0.9, colors=cols, strength=22, seed=i + 50)
    for i, x in enumerate(range(-36, 50, 6)):
        for yy in (-1.6, -3.4, -5.2):
            Lp = bpy.data.lights.new("StrL", 'POINT'); Lp.energy = 22; Lp.color = (1.0, 0.8, 0.55); Lp.shadow_soft_size = 0.3
            bd.link(bpy.data.objects.new("StrL", Lp), PROPS).location = (x + 3 + (yy + 3.4) * 0.6, yy, 4.0)
    for i, x in enumerate(range(-36, 50, 12)):
        bd.string_lights("StrN%d" % i, PROPS, (x, 0.25, 4.3), (x + 12, 0.25, 4.3), sag=0.5, strength=20, seed=i + 100)
        bd.string_lights("StrS%d" % i, PROPS, (x + 6, -7.15, 4.3), (x + 18, -7.15, 4.3), sag=0.5, strength=20, seed=i + 150)
    # warm windows: make house glass glow
    for mn in ("glass", "Window_Glass"):
        m = bpy.data.materials.get(mn)
        if m:
            bs = [n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'][0]
            bs.inputs["Emission Color"].default_value = (1.0, 0.72, 0.42, 1)
            bs.inputs["Emission Strength"].default_value = 3.0
            if "Transmission Weight" in bs.inputs:
                bs.inputs["Transmission Weight"].default_value = 0.0
            bs.inputs["Alpha"].default_value = 1.0

# ---------------------------------------------------------------- birthday party yard (north house at x=4, yard y 2.3..8.6)
PARTY = Vector((8.6, 4.1, 0.16))
party = try_mod("mod_party")
cake_flames = []
if party:
    try:
        party.party_table(PROPS, tuple(PARTY), rotz=0)
        ck = party.birthday_cake(PROPS, (PARTY.x, PARTY.y, PARTY.z + 0.78), tiers=2, candles=6, f0=1, f1=END)
        cake_flames = ck.get("flames", [])
        party.balloon_cluster(PROPS, (6.4, 2.3, 1.1), n=7, seed=1, f0=1, f1=END)
        party.balloon_cluster(PROPS, (11.2, 7.9, 1.2), n=5, seed=2, f0=1, f1=END)
        party.bunting(PROPS, (5.4, 7.6, 2.6), (12.2, 7.6, 2.6), text="HAPPY BIRTHDAY", sag=0.35)
    except Exception as e:
        print("mod_party failed, fallback", e)
        party = None
if not party:
    M_TAB = bd.pbr("PartyTable", "WoodFloor041", scale=0.6, tint=(0.8, 0.62, 0.48, 1))
    M_CLOTH = bd.flat("Tablecloth", "#E8546B", rough=0.7)
    bd.box("PTable", PROPS, PARTY.x - 0.9, PARTY.x + 0.9, PARTY.y - 0.55, PARTY.y + 0.55, PARTY.z + 0.7, PARTY.z + 0.76, M_CLOTH, bevel=0.01)
    for dx in (-0.8, 0.8):
        for dy in (-0.45, 0.45):
            bd.box("PLeg", PROPS, PARTY.x + dx - 0.03, PARTY.x + dx + 0.03, PARTY.y + dy - 0.03, PARTY.y + dy + 0.03, PARTY.z, PARTY.z + 0.7, M_TAB)
    cz = PARTY.z + 0.76
    bd.cyl("PCake1", PROPS, (PARTY.x, PARTY.y, cz), 0.22, 0.14, bd.flat("Icing", "#F9C7D6", rough=0.45), verts=64)
    bd.cyl("PCake2", PROPS, (PARTY.x, PARTY.y, cz + 0.14), 0.15, 0.1, bd.flat("Icing2", "#FFF2F6", rough=0.4), verts=64)
    M_FL = bd.flat("Flame", "#FFB347", emit=25.0, emit_col="#FFB347")
    for i in range(6):
        a = i * math.tau / 6
        px, py = PARTY.x + 0.1 * math.cos(a), PARTY.y + 0.1 * math.sin(a)
        bd.cyl("PCandle%d" % i, PROPS, (px, py, cz + 0.24), 0.008, 0.08, bd.flat("Cnd%d" % i, ("#3D7BE0", "#E05BA0", "#F2C230")[i % 3]))
        cake_flames.append(bd.sphere("PFlame%d" % i, PROPS, (px, py, cz + 0.335), 0.012, M_FL, scale=(1, 1, 1.8)))
    gl = bpy.data.lights.new("CakeGlow", 'POINT'); gl.energy = 14; gl.color = (1, 0.7, 0.4); gl.shadow_soft_size = 0.05
    bd.link(bpy.data.objects.new("CakeGlow", gl), PROPS).location = (PARTY.x, PARTY.y, cz + 0.45)
    for i, (bx, by, col) in enumerate([(6.3, 2.35, "#FF4D6D"), (6.5, 2.4, "#4DA3FF"), (6.4, 2.3, "#FFD23F"), (6.6, 2.32, "#7BE36B"),
                                       (11.3, 7.7, "#B36BFF"), (11.1, 7.8, "#FF8A3D")]):
        bd.balloon("Bal%d" % i, PROPS, (bx + rnd.uniform(-0.15, 0.15), by + rnd.uniform(-0.1, 0.1), 1.0 + rnd.uniform(0, 0.5)), col, string_len=0.85)
    for i in range(5):
        bd.present("Gift%d" % i, PROPS, (PARTY.x + 1.25 + (i % 2) * 0.4, PARTY.y - 0.4 + (i // 2) * 0.38, PARTY.z),
                   size=(0.32, 0.32, 0.26 + 0.06 * (i % 3)), color=("#D94A3A", "#3A7BD9", "#2FA35B", "#F2C230", "#9B4AD9")[i],
                   ribbon=("#F2C230", "#FFFFFF", "#D94A3A", "#3A7BD9", "#F2C230")[i], rotz=rnd.uniform(-0.4, 0.4))

# ---------------------------------------------------------------- people
SKINS = ["#F2C9A0", "#E0A878", "#C88A5A", "#8D5A3B", "#F0B48A", "#E8B48C"]
COATS = ["#D9473F", "#2F6BD8", "#F2C230", "#3FA36B", "#8E5BD0", "#E86A2C", "#2CB5C8", "#D94A8A", "#4A7FD0", "#F2F2F2"]
PANTS = ["#2E2E3A", "#3A3A48", "#2E4A8A", "#4A3A2E", "#1E1E24"]
HAPPY = ["Friendly Smile.png", "Cheerful Grin.png", "Joyful Smile.png", "Super Happy Joy.png", "Smiling Girl.png", "Xtreme Happy.png", "Laughing Fun Face.png"]
HAIRS = [("rbx", "Man_238", "Brown_Hair", None), ("rbx", "Woman_239", "Chestnut_Bun", None), ("rbx", "Cindy_606", "NeoClassic_Female_v2_Hair", None),
         ("rbx", "John_126", "John_s_Hair", None), ("rbx", "Man_238", "Brown_Hair", "dark")]
outfits = try_mod("mod_outfits")
mocap = try_mod("mod_mocap")


def person(name, h, seed, hat=None, hair=None, face=None, party_hat=False, faces=None):
    r = random.Random(seed)
    if hat is None and hair is None:
        if r.random() < 0.5:
            hat = r.choice(COATS)
        else:
            hair = r.choice(HAIRS)
    a = bd.spawn_char(name, CHARS, h, skin=r.choice(SKINS), shirt=r.choice(COATS), pants=r.choice(PANTS),
                      hat=hat, hair=hair, faces=faces or ((face or r.choice(HAPPY), 1),))
    if party_hat:
        s0 = tuple(a.scale)
        a.scale = (1, 1, 1); bpy.context.view_layer.update()
        head = bpy.data.objects.get(name + "_Head")
        acc = bd.party_hat(name, CHARS, r.choice(COATS), "#FFFFFF")
        bpy.context.view_layer.update()
        if head:
            for o in acc:
                o.parent = head; o.matrix_parent_inverse = head.matrix_world.inverted()
        a.scale = s0
    try:
        import mod_clothes
        mod_clothes.dress(a, seed=seed, white_head=(r.random() < 0.15))
    except Exception as e:
        print("clothes failed", e)
    return a


def walker(a, x0, y, z, f0, f1, direction, fps_step, h):
    """mocap walk if available, else the measured R6 walk (9 f/step, leg 28, arm 28) with matched root speed."""
    leg = 28.0
    v = 2 * 0.385 * h * math.sin(math.radians(leg)) / (fps_step / 60.0)
    x1 = x0 + direction * v * (f1 - f0) / 60.0
    rz = -90 if direction > 0 else 90
    if mocap:
        try:
            mocap.locomote(a, [(x0, y, z), (x1, y, z)], f0, v, clip="walk")
            return
        except Exception as e:
            print("mocap locomote failed", e)
    bd.place(a, f0, (x0, y, z), rz); bd.place(a, f1, (x1, y, z), rz)
    for fc in bd.FC(a):
        if fc.data_path in ("location", "rotation_euler"):
            for k in fc.keyframe_points:
                k.interpolation = 'LINEAR'
    bd.walk_cycle(a, f0, f1, frames_per_step=fps_step, leg=leg, arm_amp=28, lean=2)
    # bob: root dips at each leg split
    step = fps_step
    f = f0
    i = 0
    while f <= f1:
        t = (f - f0) / 60.0
        a.location = (x0 + direction * v * t, y, z - (0.02 * h if i % 2 == 0 else 0.0))
        a.keyframe_insert("location", frame=f)
        f += step // 2 if step >= 2 else 1
        i += 1


PX, PY = 20.0, 1.0
# ---------------------------------------------------------------- camera: one speed-ramped move, then a cut-in
P = PARTY
keys = [
    (0.00, (-24.0, -3.3, 1.5), (-12.0, -3.0, 1.55), 0, 72),
    (0.50, (-19.5, -3.25, 1.6), (-7.0, -2.8, 1.6), 1, 72),
    (0.95, (-14.5, -3.1, 1.75), (-2.0, -1.0, 1.6), -2, 70),
    (1.40, (-3.5, -1.6, 2.20), (P.x, P.y, 1.1), -6, 64),          # arc right + crane up toward the party
    (1.70, (5.6, 0.9, 2.35), (P.x, P.y, 0.9), -3, 58),            # over the fence: near-hold on "birthday" (1.52-2.0)
    (1.98, (6.3, 1.2, 2.30), (P.x + 0.2, P.y, 0.9), -2, 58),
    (2.22, (10.5, -0.9, 1.75), (17.0, 1.2, 1.3), 4, 66),         # whip-truck along the houses on "trade"
    (2.50, (15.6, -2.0, 1.25), (PX, PY, 1.05), 2, 58),           # arrive at the pair on "bodies"
    (3.80, (17.4, -1.55, 1.15), (PX, PY, 1.08), -2, 54),          # near-hold, slow arc ("bodies with anyone")
    (4.02, (17.8, -1.8, 1.35), (TOWER.x, TOWER.y, 9.0), 6, 50),  # whip-pan up toward the tower on "until"
    (4.60, (18.6, -2.1, 1.55), (TOWER.x, TOWER.y, 10.5), 2, 36),  # hold on the clock + sunrise glow ("sunrise")
    (5.04, (18.75, -2.15, 1.6), (TOWER.x, TOWER.y, 10.6), 1, 34),
]
cam1 = mod_cam.oner("C01_oner", CAMS, keys, 1, F(5.04), shake=0.22)

crowd = try_mod("mod_crowd")
crowd_rigs = []
CAM_CLEAR = [(-24 + i * 2.0, -3.3, 1.2) for i in range(14)]
if crowd:
    try:
        RL = lambda y, w, d=+1, z=0.0, x0=-23, x1=9: {"x0": x0, "x1": x1, "y": y, "z": z, "dir": d, "w": w}
        lanes = [RL(-0.95, 0.4), RL(-1.85, 0.22), RL(-4.65, 0.22), RL(-5.55, 0.4), RL(-6.45, 0.4, -1),
                 RL(-3.6, 0.3, +1, 0.0, 9, 44), RL(-5.3, 0.4, +1, 0.0, 9, 44),
                 RL(0.95, 0.42, +1, 0.15, -26, 10), RL(0.95, 0.4, +1, 0.15, 26, 44), RL(-7.9, 0.42, -1, 0.15, -26, 40)]
        kc = [(PARTY.x, PARTY.y, 1.0, F(1.3), F(2.0)), (PX, PY, 1.05, F(2.45), F(3.85)),
              (PARTY.x, PARTY.y, 0.16, 2.2), (PX, PY, 0.15, 1.6)]
        crowd_rigs = crowd.make_crowd(CHARS, int(os.environ.get("BD_CROWD", "48")), lanes, 1, F(4.6), seed=7, cam=cam1, anim_f1=END,
                                      keep_clear=kc, prop_frac=0.72, kid_frac=0.6)
    except Exception as e:
        import traceback; traceback.print_exc()
        print("mod_crowd failed, fallback", e)
        crowd = None
if not crowd:
    lanes = [(-1.55, 0.0, +1, -32, 24), (-5.05, 0.0, +1, -32, 24), (-5.95, 0.0, -1, -10, 60), (0.95, 0.15, +1, -34, 40), (-7.8, 0.15, -1, -30, 60)]
    n = 0
    for li, (y, z, d, xa, xb) in enumerate(lanes):
        x = xa + rnd.uniform(0, 2)
        while x < xb:
            kid = rnd.random() < 0.55
            h = rnd.uniform(1.15, 1.35) if kid else rnd.uniform(1.65, 1.85)
            a = person("Crowd%02d" % n, h, 100 + n)
            walker(a, x, y + rnd.uniform(-0.25, 0.25), z, 1, END, d, rnd.choice((8, 9, 9, 10, 11)), h)
            crowd_rigs.append(a)
            n += 1
            x += rnd.uniform(3.4, 6.0)
print("crowd:", len(crowd_rigs))

hero = person("HeroKid", 1.26, 777, hat="#F2C230", face="Cheerful Grin.png")
try:
    crowd._make_present(hero, "HeroKid", hero.users_collection[0], "#D94A3A", "#F2C230")
    HOLD = {"Upperarm.L": (74, 0, 0), "Upperarm.R": (74, 0, 0)}
    mocap.locomote(hero, [(-21.2 + 0.35 * i, -3.0, 0.0) for i in range(70)], -13, None, clip="walk", blend_in=0, speed=1.35)
    mocap.layer(hero, -13, F(3.0), HOLD, ease=0, mode="set", osc={b: ((5, 0, 0), 22, 0.0) for b in HOLD})
except Exception as e:
    import traceback; traceback.print_exc()
    walker(hero, -21.2, -3.0, 0.0, -13, END, +1, 10, 1.26)

# party guests around the table (party hats, cheering)
guests = []
for i, (dx, dy, rz) in enumerate([(-1.25, 0.0, -90), (1.25, 0.35, 90), (-0.5, 0.95, 180), (0.5, 0.95, 180), (0.2, -1.05, 0), (-0.9, -0.95, -30)]):
    h = rnd.uniform(1.15, 1.32) if i < 5 else 1.78
    g = person("Guest%d" % i, h, 300 + i, hat=None, hair=rnd.choice(HAIRS), party_hat=True)
    bd.place(g, 1, (PARTY.x + dx, PARTY.y + dy, PARTY.z), rz)
    try:
        kind = ("clap", "cheer", "clap", "dance", "clap", "talk")[i]
        if kind == "cheer":
            mocap.cheer(g, 1, END, jump=True, offset=rnd.uniform(0, 1.0))
        elif kind == "dance":
            mocap.apply_clip(g, "dance", 1, END, offset=rnd.uniform(0, 2.0))
        else:
            mocap.apply_clip(g, "idle" if kind == "clap" else "talk", 1, END, offset=rnd.uniform(0, 3.0))
            if kind == "clap":
                mocap.clap(g, 1, END, per=rnd.choice((24, 27, 30)))
    except Exception as e:
        print("guest mocap failed", e)
    guests.append(g)

# hero pair: kid + dad holding ONE candle on the north sidewalk
kidA = person("KidA", 1.30, 501, hat="#2F6BD8",
              faces=(("Friendly Smile.png", 1), ("Cheerful Grin.png", F(2.58)), ("Joyful Smile.png", F(3.95)),
                     ("Whistle.png", F(6.40)), ("I Am Not Amused.png", F(8.36))))
dadA = person("DadA", 1.80, 502, hair=("rbx", "Man_238", "Brown_Hair", None),
              faces=(("Man Face.png", 1), ("Friendly Smile.png", F(2.76)), ("Super Happy Joy.png", F(8.36))))
bd.place(kidA, 1, (PX - 0.5, PY, 0.15), -135)
bd.place(dadA, 1, (PX + 0.5, PY, 0.15), 135)
CP, HK, HD = mod_actors.candle_pair(kidA, dadA, (PX, PY - 3, 1.0), "KD", 1, F(6.9), F(8.34), bd.flat("CandleBlue", "#3D7BE0", rough=0.4), PROPS)
SWAP = F(8.34)
NOHEAD = lambda d: {k: v for k, v in d.items() if k != "Head"}
for f in range(1, SWAP, 10):          # breathing idle while holding (arms stay on the candle)
    s_ = math.sin(f / 150.0 * math.tau)
    bd.pose(kidA, f, NOHEAD({**bd.REST, **HK, "Uppertorso": (1.5 * s_, 0, 0)}))
    bd.pose(dadA, f, NOHEAD({**bd.REST, **HD, "Uppertorso": (-1.5 * s_, 0, 0)}))


def head_beats(a, beats):
    """(time s, (pitch, yaw, roll)) look targets; fast 7-10 f re-targets, then holds that keep drifting a little."""
    for t, (p, y, r) in beats:
        bd.pose(a, F(t), {"Head": (p, y, r)})


# acting on the words: kid looks up at dad on "bodies", dad answers 7 f later, both settle on the candle on "until"
head_beats(kidA, [(0.0, (-6, 10, 0)), (2.48, (-6, 12, 0)), (2.62, (14, 42, 4)), (3.15, (12, 38, -3)),
                  (3.30, (4, 22, -7)), (3.80, (2, 18, -5)), (3.96, (-10, 8, 0)), (6.20, (-12, 6, 2))])
head_beats(dadA, [(0.0, (-10, -10, 0)), (2.60, (-10, -12, 0)), (2.76, (-17, -40, -3)), (3.30, (-14, -34, 5)),
                  (3.85, (-13, -30, 4)), (4.00, (-14, -8, 0)), (6.60, (-16, -6, 0))])
# the blow on "blow": kid leans in over the flame
bd.pose(kidA, F(6.40), {"Head": (-12, 6, 2)}); bd.pose(kidA, F(6.55), {"Head": (-18, 0, 0)}); bd.pose(kidA, F(7.1), {"Head": (-17, 0, 0)})
bd.pose(kidA, SWAP - 1, {**HK, "Head": (-10, 0, 0)}); bd.pose(dadA, SWAP - 1, HD)
for c_ in (kidA, dadA):
    mod_actors.tele_hold(c_, [SWAP])
# after the swap (hidden by the white puff): dad's body jumps for joy like a kid, kid's body folds its arms like a tired dad
try:
    mocap.cheer(dadA, SWAP, END, jump=True, blend_in=0)
    mocap.apply_clip(kidA, "idle_folded", SWAP, END, blend_in=0)
    mocap.layer(kidA, F(8.6), END, {"Head": (6, -14, 8)}, ease=12)          # unimpressed side glance up at the bouncing dad
except Exception as e:
    import traceback; traceback.print_exc()
    bd.pose(kidA, SWAP, {**bd.REST, "Upperarm.L": (78, 0, -42), "Upperarm.R": (74, 0, 42), "Head": (8, 0, 10)})
    for i, f in enumerate(range(SWAP, END + 1, 9)):
        up = i % 2 == 0
        bd.pose(dadA, f, {**bd.REST, "Upperarm.L": (172 if up else 150, 0, -10), "Upperarm.R": (165 if up else 140, 0, 12), "Head": (-6 if up else 4, 0, 0)})

# grandpa + grandkid (next house's yard): hold a candle, then the old man climbs the tree in the kid's body
GX, GY = 31.0, 4.4
gpa = person("Grandpa", 1.72, 601, hair=("rbx", "Man_238", "Brown_Hair", "gray"),
             faces=(("Old Timer.png", 1), ("Xtreme Happy.png", F(11.24))))
gkid = person("Grandkid", 1.22, 602, hat="#D94A3A",
              faces=(("Cheerful Grin.png", 1), ("Whistle.png", F(10.72)), ("Old Timer.png", F(11.24))))
bd.place(gpa, 1, (GX + 0.48, GY, 0.16), 135)
bd.place(gkid, 1, (GX - 0.48, GY, 0.16), -135)
GP, HGK, HG = mod_actors.candle_pair(gkid, gpa, (GX, GY - 3, 1.0), "GG", 1, F(11.0), F(11.22), bd.flat("CandlePink", "#E05BA0", rough=0.4), PROPS)
for f in range(1, F(11.24), 10):
    s_ = math.sin(f / 140.0 * math.tau)
    bd.pose(gkid, f, NOHEAD({**bd.REST, **HGK, "Uppertorso": (1.2 * s_, 0, 0)})); bd.pose(gpa, f, NOHEAD({**bd.REST, **HG, "Uppertorso": (-1.2 * s_, 0, 0)}))
head_beats(gkid, [(0.0, (-8, 10, 0)), (9.85, (-8, 10, 0)), (10.0, (14, 40, 5)), (10.45, (10, 36, -4)), (10.62, (-16, 4, 0)), (10.75, (-19, 0, 0))])
head_beats(gpa, [(0.0, (-12, -10, 0)), (9.95, (-12, -10, 0)), (10.10, (-18, -38, -4)), (10.55, (-15, -30, 5)), (10.72, (-14, -6, 0))])
CLIMB_OAK = Vector((GX + 3.4, GY + 1.2, 0.16))
climb_tree = bd.dup_tree(oak, ENV, tuple(CLIMB_OAK), rotz=0.7)
bpy.context.view_layer.update()
# kid body hugging the trunk ~1 m up (trunk radius measured by a ray cast)
dg = bpy.context.evaluated_depsgraph_get()
tr = 0.35
for dy in (0.0, 0.1, -0.1):
    hit, loc, *_ = sc.ray_cast(dg, Vector((CLIMB_OAK.x - 3, CLIMB_OAK.y + dy, 1.3)), Vector((1, 0, 0)), distance=4)
    if hit:
        tr = min(tr, CLIMB_OAK.x - loc.x) if tr != 0.35 else CLIMB_OAK.x - loc.x
cx = CLIMB_OAK.x - tr - 0.5 * 1.22 / 5.2 - 0.02
T9 = F(11.24)
# climb on the SOUTH side of the trunk (facing +y): the west side has a root flare low and the fork at 2.4 m, so any
# kid there ends up inside the bark. Position found by the intersection grid (mod_intersect.overlaps): 16 crossing
# triangles over the climb = palms on the bark only.
CLIMB_Z = (0.7, 1.05)
KX, KY = CLIMB_OAK.x - 0.08, CLIMB_OAK.y - 0.66
cx = KX
bd.place(gkid, T9, (KX, KY, CLIMB_Z[0]), 0)
bd.place(gkid, F(12.52), (KX, KY, CLIMB_Z[1]), 0)
CL1 = {"Upperarm.L": (150, 0, 14), "Upperarm.R": (138, 0, -14), "Upperleg.L": (35, 0, 0), "Upperleg.R": (-10, 0, 0), "Head": (8, 40, 0)}
CL2 = {"Upperarm.L": (138, 0, 14), "Upperarm.R": (152, 0, -14), "Upperleg.L": (-10, 0, 0), "Upperleg.R": (38, 0, 0), "Head": (8, 40, 0)}
for i, f in enumerate(range(T9, F(12.52) + 1, 14)):
    bd.pose(gkid, f, CL1 if i % 2 == 0 else CL2)
# keep the climbing kid OUTSIDE the trunk: measure how deep any body part goes into the tree over the whole climb,
# and slide him back from the trunk until nothing is inside (it was hugging the trunk from INSIDE the bark)
try:
    import mod_intersect as _mi
    _dg = bpy.context.evaluated_depsgraph_get()
    _lo = Vector((KX - 1.2, KY - 1.2, 0.3)); _hi = Vector((KX + 1.2, KY + 1.6, 3.8))
    _tree = []
    for _o in [climb_tree] + list(climb_tree.children_recursive):
        if _o.type != 'MESH' or _o.hide_render:
            continue
        _m = _mi._world_mesh(_o, _dg)
        if _m is None:
            continue
        _m["verts_near"] = [v for v in _m["verts"] if _lo.x <= v.x <= _hi.x and _lo.y <= v.y <= _hi.y and _lo.z <= v.z <= _hi.z]
        _tree.append((_m, _mi._aabb(_o)))
    _off = 0.0
    _kid_parts = [k for k in gkid.children_recursive if k.type == 'MESH' and not k.hide_render]
    for _it in range(25):
        _hits = 0
        for _f in range(T9, F(12.52) + 1, 6):
            sc.frame_set(_f)
            _hits += _mi.overlaps(_kid_parts, _tree, bpy.context.evaluated_depsgraph_get())
        print("CLIMB push-out", _it, "offset", round(_off, 3), "crossing triangles", _hits)
        if _hits <= 40 or _off >= 0.3:      # a few crossing triangles = palms on the bark; more = a body inside the tree
            break
        _off += 0.03
        bd.place(gkid, T9, (KX, KY - _off, CLIMB_Z[0]), 0)
        bd.place(gkid, F(12.52), (KX, KY - _off, CLIMB_Z[1]), 0)
except Exception:
    import traceback; traceback.print_exc()
bd.place(gpa, T9, (CLIMB_OAK.x + 0.9, CLIMB_OAK.y - 1.5, 0.16), 160)
try:
    mocap.cheer(gpa, T9, END, jump=True, blend_in=0)
except Exception as e:
    import traceback; traceback.print_exc()
for c_ in (gpa, gkid):
    mod_actors.tele_hold(c_, [T9])

# ---------------------------------------------------------------- D1 "Grandpa says" (15.40-16.16): an old man on his front path, kids listening
SX, SY = -18.0, 5.35
storyGpa = person("StoryGpa", 1.74, 701, hair=("rbx", "Man_238", "Brown_Hair", "gray"), faces=(("Old Man Jenkins.png", 1),))
bd.place(storyGpa, 1, (SX, SY, 0.17), 180)
listeners = []
for i, (dx, dy, rz, fc) in enumerate([(-1.0, -1.55, -18, "Thinking.png"), (-0.25, -1.75, -4, "Concerned.png"), (0.45, -1.5, 12, "Friendly Smile.png")]):
    k_ = person("Listener%d" % i, rnd.uniform(1.12, 1.3), 710 + i, faces=((fc, 1),))
    bd.place(k_, 1, (SX + dx, SY + dy, 0.17), rz)
    listeners.append(k_)
try:
    mocap.apply_clip(storyGpa, "talk", F(15.0), END, offset=0.4)
    for i, k_ in enumerate(listeners):
        mocap.apply_clip(k_, "idle", F(15.0), END, offset=0.7 * i)
        mocap.layer(k_, F(15.0), END, {"Head": (14, 0, 0)}, ease=6)          # looking up at him
except Exception as e:
    import traceback; traceback.print_exc()
pl = bpy.data.lights.new("PorchLamp", 'POINT'); pl.energy = 70; pl.color = (1.0, 0.78, 0.52); pl.shadow_soft_size = 0.25
po = bpy.data.objects.new("PorchLamp", pl); ENV.objects.link(po); po.location = (SX - 0.6, SY + 1.4, 2.5)
gh = Vector((SX, SY, 0.17 + 1.74 * 0.9))
cam8 = mod_cam.drift_shot("C08_storyGpa", CAMS, 15.40, 16.16, (SX + 1.75, 2.55, 1.62), tuple(gh + Vector((-0.2, 0, -0.35))),
                          (SX + 1.5, 2.95, 1.6), tuple(gh + Vector((-0.2, 0, -0.3))), 3, 1, 52, 50, shake=0.25)

# ---------------------------------------------------------------- D2 sunrise (16.16-18.20): dawn dome + low sun, clock ticks to 6:00, light pulse on "home"
D_ON = F(16.16)
def dawn_sky_nodes(dm, sun_dir=(1.0, -0.12, 0.16), base=1.0, glow_k=2.6):
    """dawn sky on the inside of the dome, by VIEW direction (Geometry.Incoming): smooth, no ring seams, no flipped normals."""
    from mathutils import Vector as _V
    nt = dm.node_tree
    for n in list(nt.nodes):
        if n.type != 'OUTPUT_MATERIAL':
            nt.nodes.remove(n)
    out = [n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL'][0]
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    neg = nt.nodes.new("ShaderNodeVectorMath"); neg.operation = 'SCALE'; neg.inputs["Scale"].default_value = -1.0
    nt.links.new(geo.outputs["Incoming"], neg.inputs[0])
    nrm = nt.nodes.new("ShaderNodeVectorMath"); nrm.operation = 'NORMALIZE'; nt.links.new(neg.outputs[0], nrm.inputs[0])
    sep = nt.nodes.new("ShaderNodeSeparateXYZ"); nt.links.new(nrm.outputs[0], sep.inputs[0])
    mr = nt.nodes.new("ShaderNodeMapRange"); mr.inputs["From Min"].default_value = -0.05; mr.inputs["From Max"].default_value = 0.75
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    ramp = nt.nodes.new("ShaderNodeValToRGB"); cr = ramp.color_ramp
    cr.elements[0].position = 0.0; cr.elements[0].color = (1.0, 0.50, 0.18, 1)
    cr.elements[1].position = 1.0; cr.elements[1].color = (0.20, 0.36, 0.78, 1)
    for p, c in ((0.08, (1.0, 0.64, 0.36, 1)), (0.20, (0.98, 0.62, 0.55, 1)), (0.42, (0.52, 0.60, 0.88, 1))):
        e = cr.elements.new(p); e.color = c
    nt.links.new(mr.outputs[0], ramp.inputs["Fac"])
    sd = _V(sun_dir).normalized()
    dot = nt.nodes.new("ShaderNodeVectorMath"); dot.operation = 'DOT_PRODUCT'; dot.inputs[1].default_value = tuple(sd)
    nt.links.new(nrm.outputs[0], dot.inputs[0])
    mx = nt.nodes.new("ShaderNodeMath"); mx.operation = 'MAXIMUM'; mx.inputs[1].default_value = 0.0; nt.links.new(dot.outputs["Value"], mx.inputs[0])
    pw = nt.nodes.new("ShaderNodeMath"); pw.operation = 'POWER'; pw.inputs[1].default_value = 8.0; nt.links.new(mx.outputs[0], pw.inputs[0])
    ma = nt.nodes.new("ShaderNodeMath"); ma.operation = 'MULTIPLY_ADD'; ma.inputs[1].default_value = glow_k; ma.inputs[2].default_value = base
    nt.links.new(pw.outputs[0], ma.inputs[0])
    em = nt.nodes.new("ShaderNodeEmission"); nt.links.new(ramp.outputs["Color"], em.inputs["Color"]); nt.links.new(ma.outputs[0], em.inputs["Strength"])
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return dm


dm = bpy.data.materials.new("DawnDome"); dm.use_nodes = True
dawn_sky_nodes(dm)
bpy.ops.mesh.primitive_uv_sphere_add(radius=320, location=(20, 0, -20), segments=48, ring_count=24)
dome = bpy.context.active_object; dome.name = "DawnDome"; dome.data.materials.append(dm)
for c_ in list(dome.users_collection):
    c_.objects.unlink(dome)
ENV.objects.link(dome)
dome.visible_shadow = False
for f_, hid in ((1, True), (D_ON, False)):
    dome.hide_render = hid; dome.keyframe_insert("hide_render", frame=f_)
sd = bpy.data.lights.new("DawnSun", 'SUN'); sd.color = (1.0, 0.68, 0.42); sd.angle = math.radians(2.0)
so = bpy.data.objects.new("DawnSun", sd); ENV.objects.link(so)
so.rotation_euler = (Vector((-1.0, 0.12, -0.16))).to_track_quat('-Z', 'Y').to_euler()
for f_, e_ in ((1, 0.0), (D_ON - 1, 0.0), (D_ON, 3.2), (END, 3.6)):
    sd.energy = e_; sd.keyframe_insert("energy", frame=f_)
for f_, e_ in ((1, moon.data.energy), (D_ON - 1, moon.data.energy), (D_ON, 0.15)):
    moon.data.energy = e_; moon.data.keyframe_insert("energy", frame=f_)
if tower_mod:
    try:
        tower_mod.set_time(TROOT, 5, 59, frame=1); tower_mod.set_time(TROOT, 5, 59, frame=F(17.62))
        tower_mod.set_time(TROOT, 5, 60, frame=F(17.76))      # 5:60 = 6:00 on "home"
    except Exception as e:
        print("clock keys failed", e)
vs = sc.view_settings
for f_, ex in ((1, vs.exposure), (F(17.70), vs.exposure), (F(17.78), vs.exposure + 1.5), (F(18.1), vs.exposure + 0.15), (END, vs.exposure + 0.1)):
    vs.exposure = ex; vs.keyframe_insert("exposure", frame=f_)
cam9 = mod_cam.oner("C09_sunrise", CAMS, [(16.16, (21.5, -3.2, 1.45), (TOWER.x, TOWER.y, 9.0), 2, 48),
                                          (17.2, (24.5, -3.3, 1.7), (TOWER.x, TOWER.y, 10.0), 0, 45),
                                          (18.2, (27.0, -3.35, 1.95), (TOWER.x, TOWER.y, 10.6), -1, 42)], F(16.16), END, shake=0.2)
EXTRA_HOLDS = [((SX, SY, 1.5), F(15.40), F(16.16))]

cpv = Vector(CP)
cam2 = mod_cam.drift_shot("C02_hands", CAMS, 5.04, 6.32, tuple(cpv + Vector((-0.45, -1.0, 0.1))), tuple(cpv + Vector((0, 0, 0.24))),
                          tuple(cpv + Vector((-0.2, -0.85, 0.14))), tuple(cpv + Vector((0.05, 0, 0.25))), 3, -2, 46, 46, shake=0.25)
kh = Vector((PX - 0.5, PY, 0.15 + 1.30 * 4.55 / 5.2))
fl = cpv + Vector((0, 0, 0.44))
mid6 = kh.lerp(fl, 0.4)
cam3 = mod_cam.drift_shot("C03_blow", CAMS, 6.32, 7.12, tuple(mid6 + Vector((0.15, -1.15, -0.05))), tuple(mid6),
                          tuple(mid6 + Vector((0.08, -0.85, -0.02))), tuple(mid6 + Vector((0, 0, 0.02))), -2, 2, 50, 50, shake=0.3)
two = Vector((PX, PY, 1.05))
cam4 = mod_cam.drift_shot("C04_boom", CAMS, 7.12, 8.36, tuple(two + Vector((0.6, -3.2, -0.35))), tuple(two),
                          tuple(two + Vector((0.3, -1.7, -0.25))), tuple(two + Vector((0, 0, 0.05))), -3, 4, 62, 62, shake=0.4)
cam5 = mod_cam.oner("C05_swapped", CAMS, [(8.36, tuple(two + Vector((-1.6, -2.6, -0.45))), tuple(two + Vector((0, 0, 0.15))), 4, 66),
                                           (8.84, tuple(two + Vector((-0.2, -2.8, -0.5))), tuple(two + Vector((0, 0, 0.2))), 0, 66),
                                           (9.32, tuple(two + Vector((1.2, -2.5, -0.45))), tuple(two + Vector((0.1, 0, 0.2))), -3, 64)],
                    F(8.36), F(9.32), shake=0.3)
gm = Vector((GX, GY, 1.0))
cam6 = mod_cam.oner("C06_grandpa", CAMS, [(9.32, tuple(gm + Vector((-1.5, -1.75, 0.3))), tuple(gm + Vector((0, 0, 0.1))), 2, 66),
                                          (10.3, tuple(gm + Vector((-0.4, -1.85, 0.22))), tuple(gm + Vector((0, 0, 0.12))), 0, 64),
                                          (11.24, tuple(gm + Vector((0.7, -1.7, 0.18))), tuple(gm + Vector((0.15, 0, 0.12))), -2, 62)],
                    F(9.32), F(11.24), shake=0.25)
ct = Vector((cx, CLIMB_OAK.y, 1.9))
# inside the yard (the picket fence is at y = GY - 2.1): the grandkid body climbing the oak, Grandpa's body cheering at the right
cam7 = mod_cam.drift_shot("C07_climb", CAMS, 11.24, 12.52, (GX + 0.5, GY - 1.7, 1.4), (GX + 3.7, GY + 0.4, 1.65),
                          (GX + 0.6, GY - 1.6, 1.42), (GX + 3.68, GY + 0.42, 1.75), 3, -2, 66, 65, shake=0.3)   # kid on the trunk + Grandpa's whole cheer
SHOTS = [(cam1, 1, F(5.04)), (cam2, F(5.04), F(6.32)), (cam3, F(6.32), F(7.12)), (cam4, F(7.12), F(8.36)),
         (cam5, F(8.36), F(9.32)), (cam6, F(9.32), F(11.24)), (cam7, F(11.24), F(12.52)),
         (cam8, F(15.40), F(16.16)), (cam9, F(16.16), END)]

# "boom": white smoke whiteout closing in from the edges over 13 frames, 2 white frames, hard cut
wm = bpy.data.materials.new("Whiteout"); wm.use_nodes = True
nt = wm.node_tree; nt.nodes.remove(nt.nodes["Principled BSDF"])
tcw = nt.nodes.new("ShaderNodeTexCoord")
nz = nt.nodes.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 3.5; nz.inputs["Detail"].default_value = 8
nt.links.new(tcw.outputs["Generated"], nz.inputs["Vector"])
vm = nt.nodes.new("ShaderNodeVectorMath"); vm.operation = 'DISTANCE'; vm.inputs[1].default_value = (0.5, 0.5, 0.0)
nt.links.new(tcw.outputs["Generated"], vm.inputs[0])
edge = nt.nodes.new("ShaderNodeMath"); edge.operation = 'MULTIPLY_ADD'
nt.links.new(vm.outputs["Value"], edge.inputs[0]); edge.inputs[1].default_value = 1.4; nt.links.new(nz.outputs["Fac"], edge.inputs[2])
thr = nt.nodes.new("ShaderNodeValue"); thr.name = "WhiteThr"
cmpn = nt.nodes.new("ShaderNodeMath"); cmpn.operation = 'GREATER_THAN'
nt.links.new(edge.outputs[0], cmpn.inputs[0]); nt.links.new(thr.outputs[0], cmpn.inputs[1])
em = nt.nodes.new("ShaderNodeEmission"); em.inputs["Strength"].default_value = 2.2; em.inputs["Color"].default_value = (1, 1, 1, 1)
trn = nt.nodes.new("ShaderNodeBsdfTransparent"); mxs = nt.nodes.new("ShaderNodeMixShader")
nt.links.new(cmpn.outputs[0], mxs.inputs["Fac"]); nt.links.new(trn.outputs[0], mxs.inputs[1]); nt.links.new(em.outputs[0], mxs.inputs[2])
nt.links.new(mxs.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
tv = thr.outputs[0]
for f, v in ((1, 3.0), (F(8.02), 3.0), (F(8.36) - 2, -0.5), (F(8.36), -0.5)):
    tv.default_value = v; tv.keyframe_insert("default_value", frame=f)
wcard = bd.box("WhiteCard", FX, -1, 1, -1, 1, 0, 0.001, wm)
wcard.parent = cam4; wcard.location = (0, 0, -0.06); wcard.scale = (0.08, 0.12, 1); wcard.visible_shadow = False
for f_, hid in ((1, True), (F(7.12), False), (F(8.36), True)):        # only exists during C04 (was floating white in C05)
    wcard.hide_render = hid; wcard.keyframe_insert("hide_render", frame=f_)
sc.camera = cam1


def _clear_crowd(rigs, cam, f0, f1, holds, min_d=0.75):
    """delete walkers that pass too close to the lens or stand between the camera and a held subject.
    (frames outer, rigs inner: one scene evaluation per sampled frame)"""
    kill = set()
    for f in range(f0, f1 + 1, 3):
        sc.frame_set(f)
        cp = cam.matrix_world.translation.copy()
        act = [h for h in holds if h[1] <= f <= h[2]]
        for a in rigs:
            if a.name in kill:
                continue
            p = a.matrix_world.translation + Vector((0, 0, 0.6 * a.scale.z * 5.2 / 2))
            if (p - cp).length < min_d + 0.25:
                kill.add(a.name); continue
            for (tgt, fa, fb) in act:
                d = Vector(tgt) - cp
                t = max(0.0, min(1.0, (p - cp).dot(d) / d.length_squared))
                if 0.05 < t < 0.95 and (cp + d * t - p).length < 0.55:
                    kill.add(a.name); break
    for a in list(rigs):
        if a.name in kill:
            for o in list(a.children_recursive) + [a]:
                bpy.data.objects.remove(o, do_unlink=True)
            rigs.remove(a)
    print("crowd cleared:", len(kill), "removed,", len(rigs), "left")


holds = [((PARTY.x, PARTY.y, 1.0), F(1.3), F(2.0)), ((PX, PY, 1.0), F(2.45), F(3.85)), ((PX, PY, 1.0), F(5.04), F(9.32)),
         ((GX, GY, 1.0), F(9.32), F(11.24)), ((KX, KY, 1.7), F(11.24), F(12.52))] + EXTRA_HOLDS
for cm, fa, fb in (SHOTS if not crowd else SHOTS[1:]):
    _clear_crowd(crowd_rigs, cm, fa, fb, [h for h in holds if not (h[2] < fa or h[1] > fb)])
try:
    import mod_clip
    mod_clip.fix_clips_in_shot(crowd_rigs, PARKED_CARS, F(16.16), END, step=2)
except Exception as e:
    import traceback; traceback.print_exc()
for row in mod_cam.speed_report(cam1, 1, F(5.04)):
    print("CAMSPEED", row)

camqa = try_mod("mod_camqa")
if camqa:
    try:
        for cm, fa, fb in SHOTS:
            try:
                camqa.auto_fix_clearance(cm, fa, fb, min_clear=0.3)
            except Exception as e:
                print("autofix failed", e)
        allq = []
        for cm, fa, fb in SHOTS:
            iss, summ = camqa.check_camera(cm, fa, fb, subjects=None, step=2)
            allq += iss
            print("CAMQA", cm.name, summ)
        camqa.report_md(allq, OUT + "camqa_hook.md")
    except Exception as e:
        print("camqa failed", e)

# ---------------------------------------------------------------- look
bd.render_setup(spp=24, motion_blur=True)
sc.view_settings.view_transform = 'AgX'
try:
    sc.view_settings.look = 'AgX - Medium High Contrast'
except Exception:
    pass
sc.view_settings.exposure = 0.0
bpy.ops.wm.save_as_mainfile(filepath=OUT + "hook.blend")
print("SAVED hook", END)
