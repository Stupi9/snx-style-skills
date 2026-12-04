# mod_tower.py — procedural town CLOCK TOWER landmark for the street's vanishing point.
# Stone plinth + brick shaft with quoins, arched door with lanterns, lit arched windows, dentil cornices,
# clock stage with up to 4 glowing dials (Roman dial PNG drawn with numpy + mesh hands set to any time),
# open belfry with twin arches, two bronze bells and a warm light, parapet + corner pinnacles,
# steep snowy slate pyramid with lit dormers, gilded finial + weathervane,
# 4 Victorian lamp posts at the plaza corners and warm string lights draped from the belfry.
#
#   root = clock_tower(coll, loc=(62, -3.5, 0), height=20.0, hour=5, minute=59, rotz=-90)
#   set_time(root, 6, 60, frame=f)      # key the hands (minute=60 -> exactly 6:00 without a backwards spin)
#
# Local frame: front (door + main dial) faces local -Y; rotz=-90 turns it to world -X (toward the camera).
# Dial art: tower_dial.png, drawn once with numpy (no fonts, no Pillow) into <project>/cache/ and reused.
# A tower_dial.png placed next to this file is used instead. `python3 mod_tower.py` makes it outside Blender.
import math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import snx_config as cfg

try:
    import bpy, bmesh
    from mathutils import Vector, Matrix, Euler
    import bd
except ImportError:          # plain python3 (numpy, no bpy): only make_dial_png() is usable
    bpy = None

DIAL_PNG = "tower_dial.png"
BRICK_TEX = "Bricks075A"     # ambientCG texture (procedural bricks when it is not downloaded)
STONE_TEX = "Concrete012"

# fixed vertical stack (m); the brick shaft absorbs whatever height is left
P1, P2 = 0.22, 0.44                        # plinth steps
CORN1, CLOCK, CORN2, BELF, EAVE, ROOF, SPIRE = 0.45, 3.8, 0.42, 2.5, 0.32, 4.0, 1.5
MIN_BODY = 6.3
HB, HC, HF, HR = 2.45, 2.5, 2.45, 2.3      # half widths: shaft, clock stage, belfry, roof base
DIAL_R = 1.6                               # dial disc radius (visible face 3.14 m inside the iron bezel)
DIAL_EMIT = 4.0
WARM = (1.0, 0.66, 0.36)                   # ~2700 K light colour


# ====================================================================== dial art (numpy only: works in Blender and plain python)
# Roman numerals are drawn as strokes in glyph space (height 1): stems (x at bottom, x at top, width) + serif bars.
_GLYPHS = {
    "I": (0.28, [(0.14, 0.14, 0.17)], [(0.0, 0.28, 0.0, 0.07), (0.0, 0.28, 0.93, 1.0)]),
    "V": (0.60, [(0.30, 0.10, 0.15), (0.30, 0.50, 0.06)], [(-0.02, 0.24, 0.93, 1.0), (0.40, 0.60, 0.93, 1.0)]),
    "X": (0.60, [(0.52, 0.08, 0.15), (0.08, 0.52, 0.06)],
          [(-0.02, 0.20, 0.93, 1.0), (0.42, 0.62, 0.93, 1.0), (-0.02, 0.20, 0.0, 0.07), (0.42, 0.62, 0.0, 0.07)]),
}
_NUMS = ["XII", "I", "II", "III", "IIII", "V", "VI", "VII", "VIII", "IX", "X", "XI"]


def _dial_pixels(n=1024):
    """dial art as an (n, n, 3) float array of sRGB values 0..1, row 0 = bottom (Blender order).
    Warm-white face darker toward the rim, two ink rings, minute ticks, hour bars, radial Roman numerals."""
    import numpy as np
    px = 2.0 / n
    ax = (np.arange(n) + 0.5) * px - 1.0
    U, V = np.meshgrid(ax, ax)                     # U = x (right), V = y (up); 12 o'clock is +y
    r = np.hypot(U, V)

    def cl(x):
        return np.clip(x, 0.0, 1.0)
    edge, mid = np.array((232, 222, 204)) / 255.0, np.array((255, 252, 244)) / 255.0
    ink, grey = np.array((20, 18, 24)) / 255.0, np.array((178, 166, 148)) / 255.0
    face = edge + (mid - edge) * cl(1.6 * (1.0 - r / 0.955))[..., None]
    img = ink + (face - ink) * cl((0.955 - r) / px + 0.5)[..., None]
    g = cl((0.003 - np.abs(r - 0.50)) / px + 0.5)[..., None]
    img = img * (1 - g) + grey * g
    cov = np.maximum(cl((0.006 - np.abs(r - 0.905)) / px + 0.5), cl((0.006 - np.abs(r - 0.795)) / px + 0.5))
    np.maximum(cov, cl((0.07 - r) / px + 0.5), out=cov)

    def stamp(cx, cy, rad, fn):
        i0, i1 = max(0, int((cy - rad + 1) / px)), min(n, int((cy + rad + 1) / px) + 2)
        j0, j1 = max(0, int((cx - rad + 1) / px)), min(n, int((cx + rad + 1) / px) + 2)
        if i0 < i1 and j0 < j1:
            sub = cov[i0:i1, j0:j1]
            np.maximum(sub, fn(U[i0:i1, j0:j1] - cx, V[i0:i1, j0:j1] - cy), out=sub)

    def bar(a, r0, r1, w):                          # radial bar at a degrees clockwise from 12
        d = (math.sin(math.radians(a)), math.cos(math.radians(a)))
        nn = (d[1], -d[0])
        rc, hl = (r0 + r1) / 2, (r1 - r0) / 2
        stamp(rc * d[0], rc * d[1], hl + w, lambda du, dv: cl((hl - np.abs(du * d[0] + dv * d[1])) / px + 0.5) *
              cl((w / 2 - np.abs(du * nn[0] + dv * nn[1])) / px + 0.5))
    for m in range(60):
        if m % 5:
            bar(m * 6, 0.81, 0.895, 0.014)
        else:
            bar(m * 6, 0.78, 0.925, 0.048)
    hg, sp = 0.15, 0.07                             # glyph height (dial radius 1) and letter spacing (glyph units)
    for h, s in enumerate(_NUMS):
        a = math.radians(h * 30.0)
        right, up = (math.cos(a), -math.sin(a)), (math.sin(a), math.cos(a))     # feet toward the centre
        W = sum(_GLYPHS[ch][0] for ch in s) + sp * (len(s) - 1)
        pg = px / hg

        def numeral(du, dv, s=s, W=W, right=right, up=up):
            gx = (du * right[0] + dv * right[1]) / hg + W / 2
            gy = (du * up[0] + dv * up[1]) / hg + 0.5
            out = np.zeros_like(gx)
            band = cl(gy / pg + 0.5) * cl((1 - gy) / pg + 0.5)
            ox = 0.0
            for ch in s:
                adv, stems, serifs = _GLYPHS[ch]
                lx = gx - ox
                for xb, xt, w in stems:
                    k = xt - xb
                    xc = xb + k * gy
                    np.maximum(out, cl((w / 2 - np.abs(lx - xc)) / math.sqrt(1 + k * k) / pg + 0.5) * band, out=out)
                for x0, x1, y0, y1 in serifs:
                    np.maximum(out, cl((lx - x0) / pg + 0.5) * cl((x1 - lx) / pg + 0.5) *
                               cl((gy - y0) / pg + 0.5) * cl((y1 - gy) / pg + 0.5), out=out)
                ox += adv + sp
            return out
        stamp(0.645 * up[0], 0.645 * up[1], hg * max(W, 1.0) * 0.75 + 4 * px, numeral)
    img = img * (1 - cov[..., None]) + ink * cov[..., None]
    return np.clip(img, 0.0, 1.0).astype(np.float32)


def _write_png(path, rgb):
    """8-bit RGB PNG from an (h, w, 3) float array (row 0 = bottom) with zlib only."""
    import numpy as np, struct, zlib
    a = (np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8)[::-1]
    h, w = a.shape[:2]
    raw = b"".join(b"\x00" + a[i].tobytes() for i in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
                 chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    return path


def make_dial_png(path=None, size=1024):
    """draw the dial and save it (default <project>/cache/tower_dial.png). Returns the path."""
    path = path or cfg.project("cache", DIAL_PNG)
    return _write_png(path, _dial_pixels(size))


def dial_png_path():
    """the dial PNG to use: one shipped next to this file, else the cached one, else drawn now. None if unwritable."""
    for p in (os.path.join(HERE, DIAL_PNG), cfg.project("cache", DIAL_PNG)):
        if os.path.isfile(p):
            return p
    try:
        return make_dial_png()
    except Exception as e:
        print("mod_tower: could not save the dial PNG (%s), keeping it inside the .blend" % e)
        return None


# ====================================================================== geometry accumulator (one mesh per material)
def _T(M, p):
    return (M @ Vector(p)) if M is not None else Vector(p)


def _arch(cx, hw, v0, spring, segs=14):
    """arch-topped opening outline in (u, v): flat bottom at v0, semicircle of radius hw above `spring`."""
    pts = [(cx - hw, v0), (cx + hw, v0)]
    pts += [(cx + hw * math.cos(math.pi * i / segs), spring + hw * math.sin(math.pi * i / segs)) for i in range(segs + 1)]
    return pts


def _ring(cx, cz, r0, r1, a0, a1, segs=16):
    """annulus sector outline in (u, v) (degrees, CCW from +u)."""
    A = [math.radians(a0 + (a1 - a0) * i / segs) for i in range(segs + 1)]
    return [(cx + r1 * math.cos(a), cz + r1 * math.sin(a)) for a in A] + \
           [(cx + r0 * math.cos(a), cz + r0 * math.sin(a)) for a in reversed(A)]


def _circle(cx, cz, r, segs=16):
    return [(cx + r * math.cos(2 * math.pi * i / segs), cz + r * math.sin(2 * math.pi * i / segs)) for i in range(segs)]


def _sphere_prof(cz, r, n=8):
    return [(r * math.sin(math.pi * i / n), cz + r * math.cos(math.pi * i / n)) for i in range(n + 1)]


class _Geo:
    def __init__(self):
        self.bms = {}
        self.open = set()       # keys whose normals must not be recalculated (open single faces)

    def bm(self, k):
        if k not in self.bms:
            self.bms[k] = bmesh.new()
        return self.bms[k]

    def box(self, k, x0, x1, y0, y1, z0, z1, M=None):
        x0, x1 = sorted((x0, x1)); y0, y1 = sorted((y0, y1)); z0, z1 = sorted((z0, z1))
        b = self.bm(k)
        v = [b.verts.new(_T(M, p)) for p in ((x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                                             (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1))]
        for f in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            b.faces.new([v[i] for i in f])

    def prism(self, k, poly, y0, y1, M=None, smooth=False):
        """2D outline in (u=x, v=z) extruded along y from y0 to y1."""
        n = len(poly)
        area = sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1] for i in range(n))
        if area < 0:
            poly = poly[::-1]
        b = self.bm(k)
        f = [b.verts.new(_T(M, (u, y0, v))) for u, v in poly]
        r = [b.verts.new(_T(M, (u, y1, v))) for u, v in poly]
        b.faces.new(f)
        b.faces.new(r[::-1])
        for i in range(n):
            j = (i + 1) % n
            fc = b.faces.new((f[j], f[i], r[i], r[j]))
            fc.smooth = smooth

    def lathe(self, k, prof, segs=16, M=None, closed=False, smooth=True):
        """revolve a (r, z) profile around local Z. r == 0 points become poles."""
        b = self.bm(k)
        rings = []
        for r, z in prof:
            if r < 1e-6:
                rings.append([b.verts.new(_T(M, (0, 0, z)))])
            else:
                rings.append([b.verts.new(_T(M, (r * math.cos(2 * math.pi * i / segs), r * math.sin(2 * math.pi * i / segs), z)))
                              for i in range(segs)])
        pairs = list(zip(rings[:-1], rings[1:]))
        if closed:
            pairs.append((rings[-1], rings[0]))
        for A, B in pairs:
            if len(A) == 1 and len(B) == 1:
                continue
            for i in range(segs):
                j = (i + 1) % segs
                if len(A) == 1:
                    vs = (A[0], B[i], B[j])
                elif len(B) == 1:
                    vs = (A[i], A[j], B[0])
                else:
                    vs = (A[i], A[j], B[j], B[i])
                fc = b.faces.new(vs)
                fc.smooth = smooth
        for R_ in (rings[0], rings[-1]):         # caps on open profiles that end on a ring
            if len(R_) > 1 and not closed:
                b.faces.new(R_)

    def pyramid(self, k, h0, z0, z1, M=None):
        b = self.bm(k)
        v = [b.verts.new(_T(M, p)) for p in ((-h0, -h0, z0), (h0, -h0, z0), (h0, h0, z0), (-h0, h0, z0))]
        a = b.verts.new(_T(M, (0, 0, z1)))
        b.faces.new((v[0], v[3], v[2], v[1]))
        for i in range(4):
            b.faces.new((v[i], v[(i + 1) % 4], a))

    def beam(self, k, p0, p1, w, h, up=(0, 0, 1)):
        p0, p1 = Vector(p0), Vector(p1)
        ax = (p1 - p0)
        L = ax.length
        ax.normalize()
        side = ax.cross(Vector(up)).normalized()
        upv = side.cross(ax).normalized()
        M = Matrix((side, ax, upv)).transposed().to_4x4()
        M.translation = p0
        self.box(k, -w / 2, w / 2, 0, L, -h / 2, h / 2, M)

    def disc_uv(self, k, y, cz, r, segs, M=None):
        """single n-gon disc facing -y (in the u/v plane) with a 0..1 UV square over its diameter."""
        b = self.bm(k)
        self.open.add(k)
        uvl = b.loops.layers.uv.verify()
        pts = _circle(0.0, 0.0, r, segs)
        vs = [b.verts.new(_T(M, (u, y, cz + v))) for u, v in pts]
        f = b.faces.new(vs)
        for lp in f.loops:
            i = vs.index(lp.vert)
            lp[uvl].uv = (0.5 + pts[i][0] / (2 * r), 0.5 + pts[i][1] / (2 * r))

    def build(self, name, c, mats, parent, bevel_keys=()):
        out = {}
        for k, b in self.bms.items():
            if k not in self.open:
                bmesh.ops.recalc_face_normals(b, faces=b.faces[:])
            me = bpy.data.meshes.new("%s_%s" % (name, k))
            b.to_mesh(me)
            b.free()
            me.materials.append(mats[k])
            o = bpy.data.objects.new("%s_%s" % (name, k), me)
            c.objects.link(o)
            o.parent = parent
            if k in bevel_keys:
                md = o.modifiers.new("bevel", 'BEVEL')
                md.width = 0.018; md.segments = 1; md.limit_method = 'ANGLE'
                md.angle_limit = math.radians(35); md.use_clamp_overlap = True
            out[k] = o
        self.bms = {}
        return out


# ====================================================================== materials
def _proc_bricks(name, c1, c2, mortar, bw, rh, msize, rough=0.8, bump=0.35):
    """procedural running-bond pattern on (X+Y, Z) object coords — wraps continuously round a square tower."""
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; N, L = nt.nodes, nt.links
    b = N["Principled BSDF"]
    tc = N.new("ShaderNodeTexCoord")
    sep = N.new("ShaderNodeSeparateXYZ"); L.new(tc.outputs["Object"], sep.inputs[0])
    add = N.new("ShaderNodeMath"); add.operation = 'ADD'
    L.new(sep.outputs["X"], add.inputs[0]); L.new(sep.outputs["Y"], add.inputs[1])
    cmb = N.new("ShaderNodeCombineXYZ"); L.new(add.outputs[0], cmb.inputs["X"]); L.new(sep.outputs["Z"], cmb.inputs["Y"])
    br = N.new("ShaderNodeTexBrick")
    br.offset = 0.5
    br.inputs["Color1"].default_value = bd.hexcol(c1)
    br.inputs["Color2"].default_value = bd.hexcol(c2)
    br.inputs["Mortar"].default_value = bd.hexcol(mortar)
    br.inputs["Scale"].default_value = 1.0
    br.inputs["Mortar Size"].default_value = msize
    br.inputs["Mortar Smooth"].default_value = 0.2
    br.inputs["Bias"].default_value = 0.0
    br.inputs["Brick Width"].default_value = bw
    br.inputs["Row Height"].default_value = rh
    L.new(cmb.outputs[0], br.inputs["Vector"])
    L.new(br.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = rough
    bp = N.new("ShaderNodeBump"); bp.invert = True
    bp.inputs["Strength"].default_value = bump; bp.inputs["Distance"].default_value = 0.02
    L.new(br.outputs["Fac"], bp.inputs["Height"]); L.new(bp.outputs["Normal"], b.inputs["Normal"])
    return m


def _dial_image_numpy(name, n=1024):
    """the dial as an image packed inside the .blend (used when the PNG cannot be saved)."""
    import numpy as np
    rgb = _dial_pixels(n)
    col = np.ones((n, n, 4), np.float32)
    col[..., :3] = rgb
    img = bpy.data.images.new(name, n, n)
    img.pixels.foreach_set(col.ravel())
    img.pack()
    return img


def _dial_mat():
    m = bpy.data.materials.get("Tower_Dial")
    if m:
        return m
    m = bpy.data.materials.new("Tower_Dial"); m.use_nodes = True
    nt = m.node_tree; b = nt.nodes["Principled BSDF"]
    p = dial_png_path()
    ti = nt.nodes.new("ShaderNodeTexImage"); ti.extension = 'EXTEND'
    if p and os.path.exists(p):
        ti.image = bpy.data.images.load(p, check_existing=True)
    else:
        ti.image = _dial_image_numpy("Tower_DialImg")
    nt.links.new(ti.outputs["Color"], b.inputs["Base Color"])
    nt.links.new(ti.outputs["Color"], b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = DIAL_EMIT
    b.inputs["Roughness"].default_value = 0.35
    return m


def _materials():
    def get(n, fn):
        return bpy.data.materials.get(n) or fn()

    def brick():
        if bd.tex(BRICK_TEX, "Color"):
            return bd.pbr("Tower_Brick", BRICK_TEX, scale=1.6, tint=(1.0, 0.93, 0.88, 1), bump=1.0)
        if hasattr(bd, "missing_tex"):
            bd.missing_tex(BRICK_TEX)          # optional: procedural bricks are used meanwhile
        return _proc_bricks("Tower_Brick", "#9C5A44", "#7E4536", "#B9AE9F", 0.5, 0.2, 0.018, rough=0.85)

    def stone():
        return bd.pbr("Tower_Stone", STONE_TEX, scale=1.5, tint=(0.95, 0.9, 0.82, 1), snow=1.0)

    def slate():
        m = _proc_bricks("Tower_Slate", "#424B62", "#363D52", "#1E222C", 0.38, 0.24, 0.016, rough=0.5, bump=0.5)
        bd.add_snowcap(m, 1.0, threshold=0.38)
        return m

    def iron():
        m = bd.flat("Tower_Iron", "#1B1B21", rough=0.45, metal=0.6)
        bd.add_snowcap(m, 0.9)
        return m

    def wood():
        return bd.pbr("Tower_Wood", "WoodFloor041", scale=0.7, tint=(0.5, 0.33, 0.22, 1), rough=0.7)

    return {
        "brick": get("Tower_Brick", brick),
        "stone": get("Tower_Stone", stone),
        "slate": get("Tower_Slate", slate),
        "iron": get("Tower_Iron", iron),
        "wood": get("Tower_Wood", wood),
        "gold": get("Tower_Gold", lambda: bd.flat("Tower_Gold", "#C8962F", rough=0.28, metal=1.0)),
        "bronze": get("Tower_Bronze", lambda: bd.flat("Tower_Bronze", "#A8743A", rough=0.32, metal=1.0)),
        "glass": get("Tower_Window", lambda: bd.flat("Tower_Window", "#FFB766", rough=0.35, emit=5.0, emit_col="#FFB060")),
        "lamp": get("Tower_Lamp", lambda: bd.flat("Tower_Lamp", "#FFD8A0", rough=0.3, emit=14.0, emit_col="#FFC27A")),
        "inner": get("Tower_BelfryGlow", lambda: bd.flat("Tower_BelfryGlow", "#F2D2A8", rough=0.8, emit=1.5, emit_col="#FFB070")),
        "dial": _dial_mat(),
    }


def _light(name, c, parent, kind, loc, energy, radius=0.1, color=WARM, aim=None, spot_deg=50.0):
    ld = bpy.data.lights.new(name, kind)
    ld.energy = energy; ld.color = color
    ld.shadow_soft_size = radius
    if kind == 'SPOT':
        ld.spot_size = math.radians(spot_deg); ld.spot_blend = 0.6
    o = bpy.data.objects.new(name, ld); c.objects.link(o)
    o.parent = parent; o.location = loc
    if aim is not None:
        o.rotation_euler = (Vector(aim) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    return o


# ====================================================================== the tower
def clock_tower(coll, loc=(62, -3.5, 0), height=20.0, hour=5, minute=59, rotz=-90, dials=4,
                posts=True, strands=True, perimeter=True, lights=True, uplights=True,
                post_offsets=(4.3, 5.5), name="ClockTower"):
    """Builds the tower (+ plaza lamp posts, string lights, practical lights). Returns the root empty.
    height = ground to weathervane tip (shaft stretches; below ~19.7 m the whole thing is scaled down).
    dials: 4 = all sides, 1 = front only. post_offsets = (local x, local y) of the 4 plaza-corner posts:
    with rotz=-90 that is world dy = -/+4.3 (sidewalks at y -7.8 / 0.8 for the street layout) and dx = -/+5.5."""
    fixed = CORN1 + CLOCK + CORN2 + BELF + EAVE + ROOF + SPIRE
    body = height - P2 - fixed
    s = 1.0
    if body < MIN_BODY:
        s = height / (P2 + MIN_BODY + fixed)
        body = MIN_BODY
    zB = P2 + body
    zc0 = zB + CORN1; zc1 = zc0 + CLOCK; zcm = (zc0 + zc1) / 2
    zb0 = zc1 + CORN2; zb1 = zb0 + BELF
    ze = zb1 + EAVE; za = ze + ROOF

    mats = _materials()
    root = bpy.data.objects.new(name, None); coll.objects.link(root)
    root.empty_display_size = 3.0
    root.location = loc; root.rotation_euler = (0, 0, math.radians(rotz)); root.scale = (s, s, s)
    mw = Matrix.LocRotScale(Vector(loc), Euler((0, 0, math.radians(rotz))), Vector((s, s, s)))
    root["tower_levels"] = {"body_top": zB, "dial_center": zcm, "dial_radius": DIAL_R, "belfry": (zb0, zb1),
                            "eave": ze, "apex": za, "scale": s}
    G = _Geo()
    SIDES = [Matrix.Rotation(k * math.pi / 2, 4, 'Z') for k in range(4)]

    # ---- plinth, shaft, base course, quoins, string course
    G.box("stone", -2.95, 2.95, -2.95, 2.95, -0.05, P1)
    G.box("stone", -2.75, 2.75, -2.75, 2.75, P1, P2)
    G.box("brick", -HB, HB, -HB, HB, P2, zB)
    for k, M in enumerate(SIDES):                       # pinwheel slabs, front split for the door
        if k == 0:
            G.box("stone", -2.58, -1.0, -2.58, -2.4, P2, 1.0, M)
            G.box("stone", 1.0, 2.4, -2.58, -2.4, P2, 1.0, M)
        else:
            G.box("stone", -2.58, 2.4, -2.58, -2.4, P2, 1.0, M)
    nq = int((zB - 0.02 - 1.0) / 0.4)
    for sx in (-1, 1):
        for sy in (-1, 1):
            for i in range(nq):
                z0 = 1.0 + i * 0.4
                lx, ly = (0.62, 0.36) if i % 2 == 0 else (0.36, 0.62)
                G.box("stone", sx * (HB + 0.04), sx * (HB - lx), sy * (HB + 0.04), sy * (HB - ly), z0, z0 + 0.36)
    zband = 4.1
    G.box("stone", -2.56, 2.56, -2.56, 2.56, zband, zband + 0.25)

    # ---- front door: wood arch, stone surround + keystone, iron straps, two lanterns
    dw, ds = 0.75, 2.6
    G.prism("wood", _arch(0, dw, P2, ds), -HB - 0.03, -HB + 0.05)
    G.prism("stone", _ring(0, ds, dw, dw + 0.25, 0, 180), -HB - 0.1, -HB + 0.02)
    G.box("stone", -dw - 0.25, -dw, -HB - 0.1, -HB + 0.02, P2, ds)
    G.box("stone", dw, dw + 0.25, -HB - 0.1, -HB + 0.02, P2, ds)
    G.box("stone", -0.16, 0.16, -HB - 0.14, -HB + 0.02, ds + dw - 0.06, ds + dw + 0.36)
    for vz in (1.05, 2.05):
        G.box("iron", -0.68, 0.68, -HB - 0.06, -HB - 0.02, vz, vz + 0.08)
    for u in (-0.375, 0.0, 0.375):
        G.box("iron", u - 0.012, u + 0.012, -HB - 0.045, -HB - 0.025, P2 + 0.05, ds + math.sqrt(dw * dw - u * u) - 0.05)
    G.box("iron", 0.42, 0.5, -HB - 0.1, -HB - 0.02, 1.5, 1.62)
    for sx in (-1, 1):
        u = sx * 1.3
        G.box("iron", u - 0.08, u + 0.08, -HB - 0.03, -HB + 0.01, 2.55, 3.0)          # wall plate
        G.box("iron", u - 0.025, u + 0.025, -HB - 0.36, -HB, 2.86, 2.92)              # bracket arm
        G.box("iron", u - 0.12, u + 0.12, -HB - 0.42, -HB - 0.18, 2.26, 2.31)         # bottom plate
        G.box("lamp", u - 0.095, u + 0.095, -HB - 0.395, -HB - 0.205, 2.31, 2.64)     # glass
        for ex in (-1, 1):
            for ey in (-1, 1):
                G.box("iron", u + ex * 0.1 - 0.015, u + ex * 0.1 + 0.015, -HB - 0.3 + ey * 0.1 - 0.015,
                      -HB - 0.3 + ey * 0.1 + 0.015, 2.31, 2.64)
        G.pyramid("iron", 0.14, 2.64, 2.84, Matrix.Translation((u, -HB - 0.3, 0)))
        G.box("iron", u - 0.012, u + 0.012, -HB - 0.312, -HB - 0.288, 2.8, 2.89)

    # ---- arched windows on all 4 sides of the shaft
    wh = 0.425
    wz0 = (zband + 0.25 + zB) / 2 - 0.9
    wsp = wz0 + 1.8 - wh
    for M in SIDES:
        G.prism("glass", _arch(0, wh, wz0, wsp), -HB - 0.02, -HB + 0.03, M)
        G.prism("stone", _ring(0, wsp, wh, wh + 0.17, 0, 180), -HB - 0.08, -HB + 0.02, M)
        G.box("stone", -wh - 0.17, -wh, -HB - 0.08, -HB + 0.02, wz0, wsp, M)
        G.box("stone", wh, wh + 0.17, -HB - 0.08, -HB + 0.02, wz0, wsp, M)
        G.box("stone", -wh - 0.24, wh + 0.24, -HB - 0.17, -HB + 0.02, wz0 - 0.14, wz0, M)
        G.box("iron", -0.025, 0.025, -HB - 0.045, -HB, wz0, wsp + wh - 0.03, M)
        G.box("iron", -wh, wh, -HB - 0.045, -HB, wsp - 0.03, wsp + 0.02, M)

    def dentils(z0, z1, hin, hout):
        n = int((2 * (hin - 0.17)) / 0.3)
        for M in SIDES:
            for i in range(n + 1):
                u = -(hin - 0.17) + i * (2 * (hin - 0.17) / n)
                G.box("stone", u - 0.08, u + 0.08, -hout, -hin + 0.01, z0, z1, M)

    # ---- cornice under the clock stage
    G.box("stone", -2.58, 2.58, -2.58, 2.58, zB, zB + 0.14)
    dentils(zB + 0.14, zB + 0.27, 2.58, 2.72)
    G.box("stone", -2.78, 2.78, -2.78, 2.78, zB + 0.27, zc0)

    # ---- clock stage: brick cube, stone corner pilasters, dials with iron bezel + stone ring + gold rosettes
    G.box("brick", -HC, HC, -HC, HC, zc0, zc1)
    for sx in (-1, 1):
        for sy in (-1, 1):
            G.box("stone", sx * 2.05, sx * 2.58, sy * 2.05, sy * 2.58, zc0, zc1)
            G.box("stone", sx * 2.0, sx * 2.63, sy * 2.0, sy * 2.63, zc0, zc0 + 0.22)
    dial_sides = list(range(4)) if dials >= 4 else [0]
    for k in dial_sides:
        M = SIDES[k]
        G.disc_uv("dial", -HC - 0.05, zcm, DIAL_R, 72, M)
        for a0, a1 in ((0, 180), (180, 360)):
            G.prism("iron", _ring(0, zcm, DIAL_R - 0.03, DIAL_R + 0.08, a0, a1, 36), -HC - 0.09, -HC + 0.01, M)
            G.prism("stone", _ring(0, zcm, DIAL_R + 0.08, DIAL_R + 0.28, a0, a1, 36), -HC - 0.12, -HC + 0.01, M)
        for su in (-1, 1):
            for sv in (-1, 1):
                G.prism("gold", _circle(su * 1.72, zcm + sv * 1.52, 0.12, 12), -HC - 0.05, -HC + 0.01, M)

    # ---- cornice under the belfry
    G.box("stone", -2.62, 2.62, -2.62, 2.62, zc1, zc1 + 0.12)
    dentils(zc1 + 0.12, zc1 + 0.24, 2.62, 2.78)
    G.box("stone", -2.84, 2.84, -2.84, 2.84, zc1 + 0.24, zb0)

    # ---- belfry: pinwheel walls with twin arched openings, archivolts, imposts, glowing ceiling, bells
    t = 0.42
    sp = zb1 - 0.32 - 0.8
    span = [(-1.8, sp)]
    span += [(-1.0 + 0.8 * math.cos(math.pi * (1 - i / 14.0)), sp + 0.8 * math.sin(math.pi * (1 - i / 14.0))) for i in range(1, 15)]
    span += [(1.0 + 0.8 * math.cos(math.pi * (1 - i / 14.0)), sp + 0.8 * math.sin(math.pi * (1 - i / 14.0))) for i in range(0, 15)]
    span += [(1.8, zb1), (-1.8, zb1)]
    for M in SIDES:
        G.box("stone", -HF, HF - t, -HF, -HF + t, zb0, zb0 + 0.4, M)
        G.box("stone", -1.8, 1.8, -HF - 0.08, -HF + t + 0.05, zb0 + 0.4, zb0 + 0.5, M)
        G.box("brick", -HF, -1.8, -HF, -HF + t, zb0 + 0.4, zb1, M)
        G.box("brick", 1.8, HF - t, -HF, -HF + t, zb0 + 0.4, zb1, M)
        G.box("brick", -0.2, 0.2, -HF, -HF + t, zb0 + 0.5, sp, M)
        G.prism("brick", span, -HF, -HF + t, M)
        for cx in (-1.0, 1.0):
            G.prism("stone", _ring(cx, sp, 0.8, 0.96, 0, 180, 14), -HF - 0.06, -HF + 0.02, M)
        for u0, u1 in ((-1.96, -1.78), (-0.22, 0.22), (1.78, 1.96)):
            G.box("stone", u0, u1, -HF - 0.08, -HF + 0.02, sp - 0.13, sp, M)
    G.box("inner", -HF + t - 0.02, HF - t + 0.02, -HF + t - 0.02, HF - t + 0.02, zb1 - 0.12, zb1)
    bell = [(0.0, 1.02), (0.12, 1.02), (0.2, 0.98), (0.27, 0.88), (0.3, 0.7), (0.33, 0.45), (0.4, 0.22),
            (0.5, 0.08), (0.55, 0.0), (0.47, 0.0), (0.42, 0.06), (0.3, 0.3), (0.25, 0.6), (0.0, 0.8)]
    for bx in (-0.95, 0.95):
        sc_ = 0.78
        G.lathe("bronze", [(r * sc_, zb0 + 0.62 + z * sc_) for r, z in bell], 20, Matrix.Translation((bx, 0, 0)), closed=True)
        G.box("wood", bx - 0.1, bx + 0.1, -HF + t - 0.06, HF - t + 0.06, zb0 + 1.48, zb0 + 1.66)
        G.box("iron", bx - 0.07, bx + 0.07, -0.05, 0.05, zb0 + 0.62 + 0.95 * sc_, zb0 + 1.5)

    # ---- eave, parapet, corner pinnacles
    G.box("stone", -2.56, 2.56, -2.56, 2.56, zb1, zb1 + 0.12)
    G.box("stone", -2.78, 2.78, -2.78, 2.78, zb1 + 0.12, ze)
    for M in SIDES:
        G.box("stone", -2.78, 2.6, -2.78, -2.6, ze, ze + 0.3, M)
    for sx in (-1, 1):
        for sy in (-1, 1):
            Mc = Matrix.Translation((sx * 2.6, sy * 2.6, 0))
            G.box("stone", -0.24, 0.24, -0.24, 0.24, ze, ze + 0.6, Mc)
            G.box("stone", -0.29, 0.29, -0.29, 0.29, ze + 0.6, ze + 0.68, Mc)
            G.pyramid("slate", 0.22, ze + 0.68, ze + 1.5, Mc)
            G.lathe("gold", _sphere_prof(ze + 1.55, 0.075), 12, Mc)

    # ---- steep slate pyramid, lead hip ridges, lit dormers, finial + weathervane
    G.pyramid("slate", HR, ze, za)
    for sx in (-1, 1):
        for sy in (-1, 1):
            p0 = Vector((sx * (HR + 0.03), sy * (HR + 0.03), ze))
            G.beam("iron", p0, Vector((0, 0, za + 0.05)), 0.12, 0.12, up=(sx, sy, 1.2))
    for M in SIDES:
        yf = -(HR * (1 - 0.75 / ROOF) + 0.06)
        G.box("stone", -0.36, 0.36, yf, -1.0, ze + 0.6, ze + 1.4, M)
        G.prism("slate", [(-0.48, ze + 1.36), (0.48, ze + 1.36), (0.0, ze + 1.84)], yf - 0.1, -0.9, M)
        G.prism("glass", _arch(0, 0.17, ze + 0.86, ze + 1.12, 10), yf - 0.02, yf + 0.03, M)
    G.lathe("iron", [(0.0, za + 0.22), (0.07, za + 0.22), (0.15, za + 0.04), (0.15, za - 0.25), (0.0, za - 0.25)], 16)
    G.lathe("iron", [(0.0, za + SPIRE - 0.08), (0.032, za + SPIRE - 0.08), (0.032, za + 0.2), (0.0, za + 0.2)], 10)
    G.lathe("gold", _sphere_prof(za + 0.42, 0.16, 10), 16)
    G.box("iron", -0.45, 0.45, -0.018, 0.018, za + 0.72, za + 0.756)
    G.box("iron", -0.018, 0.018, -0.45, 0.45, za + 0.72, za + 0.756)
    for ex, ey in ((0.47, 0), (-0.47, 0), (0, 0.47), (0, -0.47)):
        G.lathe("gold", _sphere_prof(za + 0.738, 0.04, 6), 8, Matrix.Translation((ex, ey, 0)))
    va = za + 1.08
    Mv = Matrix.Rotation(math.radians(35), 4, 'Z')
    G.prism("gold", [(-0.5, va - 0.022), (0.4, va - 0.022), (0.4, va + 0.022), (-0.5, va + 0.022)], -0.012, 0.012, Mv)
    G.prism("gold", [(0.38, va - 0.11), (0.66, va), (0.38, va + 0.11)], -0.014, 0.014, Mv)
    G.prism("gold", [(-0.62, va - 0.13), (-0.42, va - 0.02), (-0.36, va + 0.02), (-0.48, va + 0.16), (-0.66, va + 0.16)],
            -0.012, 0.012, Mv)
    G.lathe("gold", _sphere_prof(za + SPIRE - 0.07, 0.07, 8), 12)

    # ---- plaza-corner lamp posts + uplight housings
    hooks = []
    if posts:
        px, py = post_offsets
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            P = Matrix.Translation((sx * px, sy * py, 0))
            G.lathe("iron", [(0.0, 0.52), (0.1, 0.52), (0.14, 0.44), (0.2, 0.36), (0.22, 0.12), (0.26, 0.05),
                             (0.26, -0.05), (0.0, -0.05)], 16, P)
            G.lathe("iron", [(0.0, 3.36), (0.065, 3.36), (0.065, 0.5), (0.0, 0.5)], 12, P)
            G.lathe("iron", [(0.0, 1.28), (0.095, 1.28), (0.095, 1.18), (0.0, 1.18)], 12, P)
            G.lathe("iron", [(0.0, 3.44), (0.17, 3.44), (0.17, 3.4), (0.065, 3.3), (0.0, 3.3)], 12, P)
            G.box("lamp", -0.11, 0.11, -0.11, 0.11, 3.44, 3.84, P)
            for ex in (-1, 1):
                for ey in (-1, 1):
                    G.box("iron", ex * 0.13 - 0.02, ex * 0.13 + 0.02, ey * 0.13 - 0.02, ey * 0.13 + 0.02, 3.44, 3.84, P)
            G.pyramid("iron", 0.21, 3.84, 4.08, P)
            G.lathe("gold", _sphere_prof(4.12, 0.045, 6), 8, P)
            d = Vector((-sx * px, -sy * py, 0)).normalized()
            base = Vector((sx * px, sy * py, 3.2))
            G.beam("iron", base, base + d * 0.3, 0.035, 0.035)
            hooks.append(base + d * 0.3)
    if uplights:
        for sx in (-1, 1):
            G.box("iron", sx * 1.9 - 0.16, sx * 1.9 + 0.16, -3.71, -3.39, -0.02, 0.16)
            G.box("lamp", sx * 1.9 - 0.12, sx * 1.9 + 0.12, -3.67, -3.43, 0.16, 0.18)

    objs = G.build(name, coll, mats, root, bevel_keys=("stone", "brick"))

    # ---- clock hands (separate objects so they can be keyed): pivot per dial, rotate about local Y
    hp = [(-0.075, -0.26), (0.075, -0.26), (0.09, 0.0), (0.07, 0.56), (0.16, 0.68), (0.0, 0.96), (-0.16, 0.68), (-0.07, 0.56), (-0.09, 0.0)]
    mp = [(-0.06, -0.32), (0.06, -0.32), (0.07, 0.0), (0.045, 1.12), (0.11, 1.2), (0.0, 1.44), (-0.11, 1.2), (-0.045, 1.12), (-0.07, 0.0)]
    for k in dial_sides:
        piv = bpy.data.objects.new("%s_ClockPivot%d" % (name, k), None); coll.objects.link(piv)
        piv.parent = root
        piv.location = SIDES[k] @ Vector((0, -HC - 0.05, zcm))
        piv.rotation_euler = (0, 0, k * math.pi / 2)
        piv.empty_display_size = 0.5
        for tag, poly, y0, y1 in (("h", hp, -0.075, -0.045), ("m", mp, -0.04, -0.012)):
            g = _Geo()
            g.prism("iron", [(u, v) for u, v in poly], y0, y1)
            ho = g.build("%s_Hand%s%d" % (name, tag.upper(), k), coll, mats, piv)["iron"]
            ho["tower_hand"] = tag
        cap = _Geo()
        cap.lathe("gold", [(0.0, 0.0), (0.09, 0.0), (0.09, 0.07), (0.05, 0.1), (0.0, 0.1)], 16,
                  Matrix.Rotation(math.radians(90), 4, 'X'))      # local +Z -> -Y (out of the dial)
        cap.build("%s_HandCap%d" % (name, k), coll, mats, piv)
    set_time(root, hour, minute)

    # ---- lights
    if lights:
        _light(name + "_BelfryLight", coll, root, 'POINT', (0, -0.9, zb0 + 1.15), 160.0, 0.12)
        _light(name + "_DoorLight", coll, root, 'POINT', (0, -HB - 0.9, 2.7), 60.0, 0.2)
        if posts:
            px, py = post_offsets
            for i, (sx, sy) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1))):
                _light("%s_PostLight%d" % (name, i), coll, root, 'POINT', (sx * px, sy * py, 3.64), 35.0, 0.1)
        if uplights:
            for sx in (-1, 1):
                _light("%s_Uplight%d" % (name, (sx + 1) // 2), coll, root, 'SPOT', (sx * 1.9, -3.55, 0.2), 700.0, 0.15,
                       color=(1.0, 0.72, 0.45), aim=(sx * 0.9, -HB, zcm - 1.0), spot_deg=38.0)

    # ---- warm string lights: belfry pinnacles -> post hooks, plus the plaza perimeter
    if strands and posts:
        cols = ("#FFC27A", "#FFE0A8", "#FFB45E")
        inv = mw.inverted()
        made = []
        for i, (sx, sy) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1))):
            p0 = mw @ Vector((sx * 2.86, sy * 2.86, ze + 0.3))
            made += list(bd.string_lights("%s_Drape%d" % (name, i), coll, p0, mw @ hooks[i], sag=0.25, spacing=0.5,
                                          bulb_r=0.06, colors=cols, strength=16.0, seed=i)[:2])
        if perimeter:
            for i in range(4):
                a, b = hooks[i], hooks[(i + 1) % 4]
                da = (b - a).normalized() * 0.2
                made += list(bd.string_lights("%s_Ring%d" % (name, i), coll, mw @ (a + da), mw @ (b - da), sag=0.45,
                                              spacing=0.5, bulb_r=0.06, colors=cols, strength=16.0, seed=10 + i)[:2])
        for o in made:
            o.parent = root
            o.matrix_parent_inverse = inv
    return root


def set_time(root, hour, minute, frame=None):
    """turn every dial's hands to hour:minute (minute may be 60 for a forward step to the full hour)."""
    for o in root.children_recursive:
        tag = o.get("tower_hand")
        if tag not in ("h", "m"):
            continue
        ang = ((hour % 12) + minute / 60.0) * 30.0 if tag == "h" else minute * 6.0
        o.rotation_euler = (0.0, math.radians(ang), 0.0)
        if frame is not None:
            o.keyframe_insert("rotation_euler", index=1, frame=frame)


if __name__ == "__main__" and bpy is None:
    print("dial ->", make_dial_png())
