# bd.py — small build library for Roblox-look (R6) story shorts in Blender 4.2-5.x (bpy)
# Every downloaded file is found through snx_config.py. A missing optional file gets a simple stand-in
# and one "SNX MISSING" line; only the R6 rig is required.
import bpy, math, os, re, sys
from mathutils import Vector, Matrix, Euler

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import snx_config as cfg

FPS = int(cfg.get("fps", 60))
_ASSETS = cfg.get("assets_dir", "")
LIB = os.path.join(os.path.normpath(os.path.expanduser(_ASSETS)), "") if _ASSETS else ""   # old callers only
RIG = cfg.path("rig_blend")             # Starter_Blocky_Rig.blend (required to make characters)
FACES = cfg.dir_path("faces_dir")       # "Roblox HD Faces" folder
AVATARS = cfg.dir_path("avatars_dir")   # optional avatar .blend files (real hair)


# ------------------------------------------------------------------ finding files (via snx_config)
_MEDIA = (".jpg", ".jpeg", ".png", ".tga", ".hdr", ".exr", ".blend", ".glb", ".gltf", ".fbx", ".obj")
_WALK = {}


def _norm(p):
    return os.path.normpath(os.path.expanduser(str(p))) if p else ""


def _files_under(root):
    """lower-case file name -> [paths] for asset files under root (walked once)."""
    if root not in _WALK:
        idx = {}
        if root and os.path.isdir(root):
            for d, _dirs, fs in os.walk(root):
                for f in fs:
                    if f.lower().endswith(_MEDIA):
                        idx.setdefault(f.lower(), []).append(os.path.join(d, f))
        _WALK[root] = idx
    return _WALK[root]


def _roots(key):
    """folders to search: the config folder for this kind of asset, then assets_dir."""
    out = []
    for p in (_norm(cfg.get(key, "")), _norm(cfg.get("assets_dir", ""))):
        if p and os.path.isdir(p) and p not in out:
            out.append(p)
    return out


def _in_dir(d, name):
    """a file by name inside folder d: directly, or anywhere below it (zips often unpack into a same-named subfolder)."""
    d = _norm(d)
    if not d or not os.path.isdir(d):
        return None
    q = os.path.join(d, name)
    if os.path.isfile(q):
        return q
    hits = _files_under(d).get(os.path.basename(name).lower())
    return sorted(hits, key=len)[0] if hits else None


def S(socks, name, typ):
    """socket by name+type (index order differs between Blender 4.5 and 5.x)"""
    for s_ in socks:
        if s_.name == name and s_.type == typ:
            return s_
    raise KeyError((name, typ))


def MIXC(mx, k):   # colour mix sockets: "A", "B", "Result"
    return S(mx.outputs, "Result", 'RGBA') if k == "Result" else S(mx.inputs, k, 'RGBA')


def MIXF(mx, k):   # float mix sockets
    return S(mx.outputs, "Result", 'VALUE') if k == "Result" else S(mx.inputs, k, 'VALUE')


def RNDF(rnd):     # random value FLOAT: (min, max, out)
    return S(rnd.inputs, "Min", 'VALUE'), S(rnd.inputs, "Max", 'VALUE'), S(rnd.outputs, "Value", 'VALUE')


def F(t):
    """seconds -> frame (60 fps, frame 1 = t 0)"""
    return int(round(t * FPS)) + 1


def reset(frames):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.fps = FPS
    sc.frame_start, sc.frame_end = 1, frames
    sc.render.resolution_x, sc.render.resolution_y = int(cfg.get("width", 1080)), int(cfg.get("height", 1920))
    sc.render.resolution_percentage = 100
    return sc


def coll(name, parent=None):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
        (parent or bpy.context.scene.collection).children.link(c)
    return c


def link(o, c):
    c.objects.link(o)
    return o


def hexcol(h, a=1.0):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple((x / 12.92) if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c) + (a,)


# ------------------------------------------------------------------ materials
_TEX = {}


def tex(folder, kind):
    """ambientCG map <folder>_<res>-JPG_<kind>.jpg/png, searched by name in textures_dir, then assets_dir. None if missing."""
    key = (folder, kind)
    if key in _TEX:
        return _TEX[key]
    pre, suf = folder.lower() + "_", "_" + kind.lower()
    best = None
    for r in _roots("textures_dir"):
        hits = [p for n, ps in _files_under(r).items() for p in ps
                if n.startswith(pre) and n.endswith((".jpg", ".jpeg", ".png")) and os.path.splitext(n)[0].endswith(suf)]
        if hits:
            exact = [h for h in hits if os.path.basename(h).lower() in (pre + "2k-jpg" + suf + ".jpg", pre + "2k-jpg" + suf + ".png")]
            best = (exact or sorted(hits, key=lambda h: (os.path.basename(h).lower(), len(h))))[0]
            break
    _TEX[key] = best
    return best


def missing_tex(folder):
    """one SNX MISSING line for an ambientCG texture."""
    cfg.missing("ambientCG texture " + folder, "https://ambientcg.com/view?id=%s (2K-JPG zip) - %s" % (folder, cfg.download_for("textures")))


# rough average colour of a texture kind, for the flat stand-in when it is not downloaded
_TEX_COLS = (("wood", (0.30, 0.17, 0.08)), ("brick", (0.35, 0.13, 0.08)), ("asphalt", (0.10, 0.10, 0.10)),
             ("concrete", (0.40, 0.40, 0.38)), ("paving", (0.35, 0.33, 0.30)), ("stone", (0.35, 0.33, 0.30)),
             ("rock", (0.35, 0.33, 0.30)), ("tile", (0.70, 0.70, 0.68)), ("snow", (0.85, 0.88, 0.92)),
             ("grass", (0.10, 0.22, 0.05)), ("ground", (0.20, 0.15, 0.10)), ("plaster", (0.70, 0.68, 0.62)),
             ("wallpaper", (0.60, 0.55, 0.42)), ("fabric", (0.45, 0.45, 0.45)), ("metal", (0.55, 0.55, 0.56)))


def _tex_col(folder):
    f = folder.lower()
    return next((c for k, c in _TEX_COLS if k in f), (0.6, 0.6, 0.6))


def pbr(name, folder, scale=1.0, tint=None, bump=1.0, rough=None, snow=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    b = N["Principled BSDF"]
    tc = N.new("ShaderNodeTexCoord")
    mp = N.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0 / scale,) * 3
    L.new(tc.outputs["Object"], mp.inputs["Vector"])

    def img(kind, nc):
        p = tex(folder, kind)
        if p is None:
            return None
        n = N.new("ShaderNodeTexImage")
        n.image = bpy.data.images.load(p, check_existing=True)
        n.projection = 'BOX'
        n.projection_blend = 0.25
        if nc:
            n.image.colorspace_settings.name = 'Non-Color'
        L.new(mp.outputs["Vector"], n.inputs["Vector"])
        return n
    col = img("Color", False)
    if col is None:      # texture not downloaded: flat colour stand-in
        missing_tex(folder)
        rgb = _tex_col(folder)
        if tint:
            rgb = tuple(a * b_ for a, b_ in zip(rgb, tint[:3]))
        b.inputs["Base Color"].default_value = (*rgb[:3], 1)
        b.inputs["Roughness"].default_value = rough if rough is not None else 0.7
        if snow > 0:
            add_snowcap(m, snow)
        return m
    out_col = col.outputs["Color"]
    if tint:
        mx = N.new("ShaderNodeMix"); mx.data_type = 'RGBA'; mx.blend_type = 'MULTIPLY'
        mx.inputs["Factor"].default_value = 1.0
        MIXC(mx, "B").default_value = tint if len(tint) == 4 else (*tint, 1)
        L.new(out_col, MIXC(mx, "A")); out_col = MIXC(mx, "Result")
    L.new(out_col, b.inputs["Base Color"])
    rg = img("Roughness", True)
    if rg and rough is None:
        L.new(rg.outputs["Color"], b.inputs["Roughness"])
    elif rough is not None:
        b.inputs["Roughness"].default_value = rough
    nm = img("NormalGL", True)
    if nm:
        nmap = N.new("ShaderNodeNormalMap"); nmap.inputs["Strength"].default_value = bump
        L.new(nm.outputs["Color"], nmap.inputs["Color"]); L.new(nmap.outputs["Normal"], b.inputs["Normal"])
    if snow > 0:
        add_snowcap(m, snow)
    return m


def flat(name, color, rough=0.5, emit=0.0, emit_col=None, metal=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = hexcol(color) if isinstance(color, str) else color
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color"].default_value = hexcol(emit_col or color) if isinstance(emit_col or color, str) else (emit_col or color)
        b.inputs["Emission Strength"].default_value = emit
    return m


def add_snowcap(m, amount=1.0, threshold=0.55):
    """white snow on up-facing surfaces of any material (roofs, branches, rails)."""
    if not m or not m.use_nodes:
        return
    nt = m.node_tree
    bs = [n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED']
    if not bs:
        return
    b = bs[0]
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Normal"], sep.inputs[0])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = threshold
    mr.inputs["From Max"].default_value = threshold + 0.15
    mr.inputs["To Max"].default_value = amount
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    # noisy edge
    nz = nt.nodes.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 18.0
    mul = nt.nodes.new("ShaderNodeMath"); mul.operation = 'MULTIPLY'
    gt = nt.nodes.new("ShaderNodeMath"); gt.operation = 'GREATER_THAN'; gt.inputs[1].default_value = 0.35
    nt.links.new(nz.outputs["Fac"], gt.inputs[0])
    nt.links.new(mr.outputs["Result"], mul.inputs[0]); nt.links.new(gt.outputs[0], mul.inputs[1])
    src = [l for l in nt.links if l.to_socket == b.inputs["Base Color"]]
    mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = 'RGBA'
    MIXC(mx, "B").default_value = (0.92, 0.95, 1.0, 1)
    if src:
        nt.links.new(src[0].from_socket, MIXC(mx, "A"))
    else:
        MIXC(mx, "A").default_value = b.inputs["Base Color"].default_value
    nt.links.new(mul.outputs[0], mx.inputs["Factor"])
    nt.links.new(MIXC(mx, "Result"), b.inputs["Base Color"])
    # snow is rough
    rmx = nt.nodes.new("ShaderNodeMix"); rmx.data_type = 'FLOAT'
    rs = [l for l in nt.links if l.to_socket == b.inputs["Roughness"]]
    if rs:
        nt.links.new(rs[0].from_socket, MIXF(rmx, "A"))
    else:
        MIXF(rmx, "A").default_value = b.inputs["Roughness"].default_value
    MIXF(rmx, "B").default_value = 0.8
    nt.links.new(mul.outputs[0], rmx.inputs["Factor"])
    nt.links.new(MIXF(rmx, "Result"), b.inputs["Roughness"])


def box(name, c, x0, x1, y0, y1, z0, z1, mat, bevel=0.0):
    me = bpy.data.meshes.new(name)
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    me.from_pydata(v, [], f)
    if mat:
        me.materials.append(mat)
    o = link(bpy.data.objects.new(name, me), c)
    if bevel:
        md = o.modifiers.new("bevel", 'BEVEL'); md.width = bevel; md.segments = 2
    return o


def cyl(name, c, loc, r, h, mat, verts=24, r2=None):
    bm_ = bpy.data.meshes.new(name)
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=verts, radius1=r, radius2=r if r2 is None else r2, depth=h)
    bm.to_mesh(bm_); bm.free()
    if mat:
        bm_.materials.append(mat)
    o = link(bpy.data.objects.new(name, bm_), c)
    o.location = (loc[0], loc[1], loc[2] + h / 2)
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def sphere(name, c, loc, r, mat, scale=(1, 1, 1), segs=24):
    import bmesh
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=segs // 2, radius=r)
    bm.to_mesh(me); bm.free()
    if mat:
        me.materials.append(mat)
    o = link(bpy.data.objects.new(name, me), c)
    o.location = loc; o.scale = scale
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def text_plane(name, c, loc, rot, w, h, png):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(-w / 2, 0, -h / 2), (w / 2, 0, -h / 2), (w / 2, 0, h / 2), (-w / 2, 0, h / 2)], [], [(0, 1, 2, 3)])
    me.uv_layers.new(name="UVMap")
    uv = me.uv_layers[0].data
    for i, (u, v) in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)]):
        uv[i].uv = (u, v)
    m = bpy.data.materials.new(name + "_m"); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    src = png if png and os.path.isfile(png) else cfg.resolve(png)
    if src:
        ti = m.node_tree.nodes.new("ShaderNodeTexImage"); ti.image = bpy.data.images.load(src)
        m.node_tree.links.new(ti.outputs["Color"], b.inputs["Base Color"])
    else:
        cfg.missing("image " + os.path.basename(str(png)), "made by an earlier build step; run that step first")
    b.inputs["Roughness"].default_value = 0.8
    me.materials.append(m)
    o = link(bpy.data.objects.new(name, me), c)
    o.location = loc; o.rotation_euler = rot
    return o


# ------------------------------------------------------------------ imports
def model_path(path):
    """a prop file from: an absolute path, a path inside assets_dir, a bare file name (searched), or a props slot name."""
    if not path:
        return None
    return cfg.resolve(path) or cfg.asset(path)


def _placeholder(name, c, loc):
    root = bpy.data.objects.new(name, None); c.objects.link(root); root.location = loc
    return root, Vector((1.0, 1.0, 1.0))


def _import_file(p):
    """import .glb/.gltf/.fbx/.obj, or append every object of a .blend (cameras and lights skipped). Returns new objects."""
    ext = os.path.splitext(p)[1].lower()
    before = set(bpy.data.objects)
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=p)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=p)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=p)
    elif ext == ".blend":
        with bpy.data.libraries.load(p, link=False) as (src, dst):
            dst.objects = list(src.objects)
        for o in dst.objects:
            if o is not None and o.type in ('CAMERA', 'LIGHT'):
                bpy.data.objects.remove(o)
    else:
        raise ValueError("unsupported file type " + ext)
    return [o for o in bpy.data.objects if o not in before]


def import_glb(path, name, c, loc=(0, 0, 0), rotz=0.0, target=None, scale=None, keep=None, snow=0.0):
    """import a prop (glb/gltf/fbx/obj/blend) under one empty `name`; returns (root, size). Missing: empty placeholder."""
    p = model_path(path)
    if not p:
        cfg.missing("prop " + (os.path.basename(str(path)) if path else name), cfg.download_for("props"))
        return _placeholder(name, c, loc)
    try:
        new = _import_file(p)
    except Exception as e:     # broken or unsupported file: keep building
        cfg.missing("prop %s (could not import: %s)" % (os.path.basename(p), e), "re-download it or use a .glb file")
        return _placeholder(name, c, loc)
    for o in new:
        for cc in o.users_collection:
            cc.objects.unlink(o)
        c.objects.link(o)
    if keep is not None:
        bpy.context.view_layer.update()
        drop = [o for o in new if o.type == 'MESH' and not keep(o)]
        dn = set(o.name for o in drop)
        new = [o for o in new if o.name not in dn]
        for o in drop:
            bpy.data.objects.remove(o)
    root = bpy.data.objects.new(name, None)
    c.objects.link(root)
    for o in new:
        if o.parent is None:
            o.parent = root
    bpy.context.view_layer.update()
    meshes = [o for o in new if o.type == 'MESH']
    pts = [o.matrix_world @ Vector(cc) for o in meshes for cc in o.bound_box] or [Vector((0.0, 0.0, 0.0))]
    mn = Vector([min(p[i] for p in pts) for i in range(3)])
    mx = Vector([max(p[i] for p in pts) for i in range(3)])
    s = 1.0
    if target is not None and mx[target[0]] - mn[target[0]] > 1e-9:
        s = target[1] / (mx[target[0]] - mn[target[0]])
    if scale is not None:
        s = scale
    cen = (mn + mx) / 2
    for o in new:
        if o.parent == root:
            o.location -= Vector((cen.x, cen.y, mn.z))
    root.scale = (s, s, s)
    root.rotation_euler = (0, 0, rotz)
    root.location = loc
    if snow:
        seen = set()
        for o in meshes:
            for m in o.data.materials:
                if m and m.name not in seen:
                    seen.add(m.name); add_snowcap(m, snow)
    return root, (mx - mn) * s


def dup_tree(root, c, loc, rotz=0.0, scale=None):
    """linked duplicate of a whole hierarchy (all depths), meshes shared."""
    r2 = root.copy(); c.objects.link(r2)
    mp = {root: r2}
    for ch in sorted(root.children_recursive, key=lambda o: len(o.name)):
        pass
    stack = list(root.children)
    while stack:
        ch = stack.pop(0)
        cc = ch.copy(); c.objects.link(cc)
        cc.parent = mp[ch.parent]
        cc.matrix_parent_inverse = ch.matrix_parent_inverse.copy()
        mp[ch] = cc
        stack.extend(ch.children)
    r2.location = loc; r2.rotation_euler = (0, 0, rotz)
    if scale:
        r2.scale = (scale,) * 3
    return r2


# ------------------------------------------------------------------ world (keyable mix of two HDRIs + camera-ray backplate)
def _hdri_path(name):
    """an HDRI by file name in hdri_dir, then assets_dir; any resolution/format of the same Poly Haven sky is accepted."""
    if not name:
        return None
    p = _norm(name)
    if os.path.isabs(p) and os.path.isfile(p):
        return p
    for r in _roots("hdri_dir"):
        hit = _in_dir(r, p)
        if hit:
            return hit
    stem = re.sub(r"_\d+k$", "", os.path.splitext(os.path.basename(p))[0].lower())
    for r in _roots("hdri_dir"):
        hits = [q for n_, qs in _files_under(r).items() for q in qs
                if n_.endswith((".hdr", ".exr")) and re.sub(r"_\d+k$", "", os.path.splitext(n_)[0]) == stem]
        if hits:
            return sorted(hits, key=lambda q: ("_2k" not in q.lower(), q.lower()))[0]
    return None


def _sky_node(n, elev_deg, az_deg, **settings):
    """procedural sun sky (Nishita in 4.x, Multiple Scattering in 5.x)."""
    e = n.new("ShaderNodeTexSky")
    types = [i.identifier for i in e.bl_rna.properties["sky_type"].enum_items]
    e.sky_type = 'NISHITA' if 'NISHITA' in types else 'MULTIPLE_SCATTERING'
    e.sun_elevation = math.radians(elev_deg); e.sun_rotation = math.radians(az_deg)
    for k, v in settings.items():
        if hasattr(e, k):
            setattr(e, k, v)
    return e


def _sky_stand_in(n, l, hdr_name, rot_deg):
    """sky colour socket used when an HDRI is missing: night names -> dark blue gradient, dusk/dawn -> low sun, else day sun."""
    s = os.path.basename(str(hdr_name)).lower()
    if any(k in s for k in ("night", "moon", "midnight", "star", "dark")):
        tc = n.new("ShaderNodeTexCoord"); sep = n.new("ShaderNodeSeparateXYZ")
        l.new(tc.outputs["Generated"], sep.inputs[0])
        mr = n.new("ShaderNodeMapRange"); mr.inputs["From Min"].default_value = -0.05; mr.inputs["From Max"].default_value = 0.7
        l.new(sep.outputs["Z"], mr.inputs["Value"])
        mx = n.new("ShaderNodeMix"); mx.data_type = 'RGBA'
        MIXC(mx, "A").default_value = (0.030, 0.040, 0.085, 1)     # horizon
        MIXC(mx, "B").default_value = (0.004, 0.006, 0.020, 1)     # zenith
        l.new(mr.outputs["Result"], mx.inputs["Factor"])
        return MIXC(mx, "Result")
    low = any(k in s for k in ("sunset", "sunrise", "dusk", "dawn", "evening", "golden", "twilight"))
    sky = _sky_node(n, 4.0 if low else 40.0, rot_deg)
    k = 0.35 if low else 0.10        # the physical sky is much brighter than an HDRI at strength 1
    mx = n.new("ShaderNodeMix"); mx.data_type = 'RGBA'; mx.blend_type = 'MULTIPLY'
    mx.inputs["Factor"].default_value = 1.0
    l.new(sky.outputs["Color"], MIXC(mx, "A")); MIXC(mx, "B").default_value = (k, k, k, 1)
    return MIXC(mx, "Result")


def world(light_hdr, back_hdr, rot_deg=0.0, light_str=1.0, back_str=1.4, back_sat=1.3, alt_hdr=None, alt_rot_deg=0.0, alt_str=1.0):
    """light_hdr lights the scene, back_hdr is what the camera sees (HDRI file names from hdri_dir / assets_dir)."""
    W = bpy.data.worlds.new("Sky"); bpy.context.scene.world = W
    W.use_nodes = True
    n, l = W.node_tree.nodes, W.node_tree.links
    for x in list(n):
        if x.type != 'OUTPUT_WORLD':
            n.remove(x)
    out = [x for x in n if x.type == 'OUTPUT_WORLD'][0]
    tc = n.new("ShaderNodeTexCoord"); mp = n.new("ShaderNodeMapping"); mp.name = "SkyRot"
    mp.inputs["Rotation"].default_value = (0, 0, math.radians(rot_deg))
    l.new(tc.outputs["Generated"], mp.inputs["Vector"])

    def env(p, mapping, rot):
        f = _hdri_path(p)
        if f is None:
            stem = re.sub(r"_\d+k$", "", os.path.splitext(os.path.basename(str(p)))[0])
            cfg.missing("HDRI " + os.path.basename(str(p)), "https://polyhaven.com/a/%s - %s" % (stem, cfg.download_for("hdri")))
            return _sky_stand_in(n, l, p, rot)
        e = n.new("ShaderNodeTexEnvironment"); e.image = bpy.data.images.load(f, check_existing=True)
        l.new(mapping.outputs["Vector"], e.inputs["Vector"]); return e.outputs["Color"]
    c1, c2 = env(light_hdr, mp, rot_deg), env(back_hdr, mp, rot_deg)
    b1 = n.new("ShaderNodeBackground"); b1.inputs["Strength"].default_value = light_str; b1.name = "LightBG"
    hs = n.new("ShaderNodeHueSaturation"); hs.inputs["Saturation"].default_value = back_sat
    b2 = n.new("ShaderNodeBackground"); b2.inputs["Strength"].default_value = back_str; b2.name = "BackBG"
    l.new(c1, b1.inputs["Color"]); l.new(c2, hs.inputs["Color"]); l.new(hs.outputs["Color"], b2.inputs["Color"])
    lp = n.new("ShaderNodeLightPath"); ms = n.new("ShaderNodeMixShader")
    l.new(lp.outputs["Is Camera Ray"], ms.inputs["Fac"]); l.new(b1.outputs[0], ms.inputs[1]); l.new(b2.outputs[0], ms.inputs[2])
    final = ms
    if alt_hdr:   # second sky (dawn / night) blended by a keyable value node "SkyMix"
        mp2 = n.new("ShaderNodeMapping"); mp2.name = "AltRot"
        mp2.inputs["Rotation"].default_value = (0, 0, math.radians(alt_rot_deg))
        l.new(tc.outputs["Generated"], mp2.inputs["Vector"])
        if alt_hdr.startswith("NISHITA"):   # procedural sunrise: "NISHITA:<elev_deg>:<azimuth_deg>"; sun dir = (sin az, cos az)
            _, el, az = alt_hdr.split(":")
            c3 = _sky_node(n, float(el), float(az), air_density=1.2, dust_density=3.0, aerosol_density=3.0, ozone_density=1.0,
                           sun_size=math.radians(2.2), sun_intensity=0.6).outputs["Color"]
        else:
            c3 = env(alt_hdr, mp2, alt_rot_deg)
        b3 = n.new("ShaderNodeBackground"); b3.inputs["Strength"].default_value = alt_str; b3.name = "AltBG"
        l.new(c3, b3.inputs["Color"])
        mv = n.new("ShaderNodeValue"); mv.name = "SkyMix"; mv.outputs[0].default_value = 0.0
        m2 = n.new("ShaderNodeMixShader")
        l.new(mv.outputs[0], m2.inputs["Fac"]); l.new(ms.outputs[0], m2.inputs[1]); l.new(b3.outputs[0], m2.inputs[2])
        final = m2
    l.new(final.outputs[0], out.inputs["Surface"])
    return W


def key_value(node_socket, frame, v, constant=True):
    node_socket.default_value = v
    node_socket.keyframe_insert("default_value", frame=frame)


def FC(idblock):
    """all F-curves of an ID's action (Blender 4.x legacy actions and 5.x layered/slotted actions)"""
    ad = getattr(idblock, "animation_data", None)
    if not ad or not ad.action:
        return []
    act = ad.action
    # 4.4+: one action can hold several slots (camera object + camera data); act.fcurves only shows the first
    if len(getattr(act, "layers", ())) and getattr(ad, "action_slot", None) is not None:
        try:
            from bpy_extras import anim_utils
            cb = anim_utils.action_get_channelbag_for_slot(act, ad.action_slot)
            return list(cb.fcurves) if cb else []
        except (ImportError, AttributeError):
            pass
    return list(act.fcurves) if hasattr(act, "fcurves") else []


def constant_keys(idblock):
    if True:
        for fc in FC(idblock):
            for k in fc.keyframe_points:
                k.interpolation = 'CONSTANT'


# ------------------------------------------------------------------ falling snow (geometry nodes, animated by scene time)
def falling_snow(c, center, size=(30, 30, 14), density=0.08, speed=0.9, name="SnowFall"):
    me = bpy.data.meshes.new(name)
    sx, sy, sz = size
    me.from_pydata([(-sx / 2, -sy / 2, 0), (sx / 2, -sy / 2, 0), (sx / 2, sy / 2, 0), (-sx / 2, sy / 2, 0)], [], [(0, 1, 2, 3)])
    o = link(bpy.data.objects.new(name, me), c)
    o.location = center
    ng = bpy.data.node_groups.new(name + "GN", "GeometryNodeTree")
    ng.interface.new_socket(name="Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    ng.interface.new_socket(name="Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    N, L = ng.nodes, ng.links
    gi, go = N.new("NodeGroupInput"), N.new("NodeGroupOutput")
    dist = N.new("GeometryNodeDistributePointsOnFaces"); dist.inputs["Density"].default_value = density * 400
    L.new(gi.outputs[0], dist.inputs["Mesh"])
    # random start height, fall with time, wrap
    rnd = N.new("FunctionNodeRandomValue"); rnd.data_type = 'FLOAT'; RNDF(rnd)[0].default_value = 0.0; RNDF(rnd)[1].default_value = sz
    st = N.new("GeometryNodeInputSceneTime")
    mul = N.new("ShaderNodeMath"); mul.operation = 'MULTIPLY'; mul.inputs[1].default_value = speed
    L.new(st.outputs["Seconds"], mul.inputs[0])
    sub = N.new("ShaderNodeMath"); sub.operation = 'SUBTRACT'
    L.new(RNDF(rnd)[2], sub.inputs[0]); L.new(mul.outputs[0], sub.inputs[1])
    wrap = N.new("ShaderNodeMath"); wrap.operation = 'WRAP'; wrap.inputs[1].default_value = sz; wrap.inputs[2].default_value = 0.0
    L.new(sub.outputs[0], wrap.inputs[0])
    # sideways drift
    rx = N.new("FunctionNodeRandomValue"); rx.data_type = 'FLOAT'; RNDF(rx)[0].default_value = 0; RNDF(rx)[1].default_value = 6.28; rx.inputs["Seed"].default_value = 3
    add = N.new("ShaderNodeMath"); add.operation = 'ADD'; L.new(st.outputs["Seconds"], add.inputs[0]); L.new(RNDF(rx)[2], add.inputs[1])
    sn = N.new("ShaderNodeMath"); sn.operation = 'SINE'; L.new(add.outputs[0], sn.inputs[0])
    sm = N.new("ShaderNodeMath"); sm.operation = 'MULTIPLY'; sm.inputs[1].default_value = 0.25; L.new(sn.outputs[0], sm.inputs[0])
    comb = N.new("ShaderNodeCombineXYZ"); L.new(sm.outputs[0], comb.inputs[0]); L.new(wrap.outputs[0], comb.inputs[2])
    setp = N.new("GeometryNodeSetPosition"); L.new(dist.outputs["Points"], setp.inputs["Geometry"]); L.new(comb.outputs[0], setp.inputs["Offset"])
    ico = N.new("GeometryNodeMeshIcoSphere"); ico.inputs["Radius"].default_value = 0.012; ico.inputs["Subdivisions"].default_value = 1
    iop = N.new("GeometryNodeInstanceOnPoints"); L.new(setp.outputs[0], iop.inputs["Points"]); L.new(ico.outputs["Mesh"], iop.inputs["Instance"])
    rs = N.new("FunctionNodeRandomValue"); rs.data_type = 'FLOAT'; RNDF(rs)[0].default_value = 0.5; RNDF(rs)[1].default_value = 1.6; rs.inputs["Seed"].default_value = 7
    L.new(RNDF(rs)[2], iop.inputs["Scale"])
    mat = flat("SnowFlake", (1, 1, 1, 1), rough=0.6, emit=0.6, emit_col=(1, 1, 1, 1))
    smat = N.new("GeometryNodeSetMaterial"); smat.inputs["Material"].default_value = mat
    L.new(iop.outputs[0], smat.inputs["Geometry"]); L.new(smat.outputs[0], go.inputs[0])
    md = o.modifiers.new("snow", 'NODES'); md.node_group = ng
    return o


# ------------------------------------------------------------------ characters
_char_cache = {}


def _stop_no_rig(why):
    """the one required download is missing: stop the build with one clear message."""
    msg = ("SNX STOP: %s, so no character can be made. Download %s, unzip it inside your assets folder "
           "(or set rig_blend in snx_config.json) and run again." % (why, cfg.download_for("rig")))
    print(msg, flush=True)
    if bpy.app.background:
        raise SystemExit(1)
    raise RuntimeError(msg)       # inside the Blender window: do not close Blender


def rig_path():
    """Starter_Blocky_Rig.blend, or stop the build with a download hint."""
    p = RIG if RIG and os.path.isfile(RIG) else cfg.path("rig_blend")
    if not p:
        _stop_no_rig("the R6 rig Starter_Blocky_Rig.blend was not found")
    return p


def spawn_char(name, c, height=1.46, skin="#F2B183", shirt="#2F6BD8", pants="#3A3A48", faces=(("Friendly Smile.png", 1),),
               hat=None, hair=None, face_scale=0.88):
    with bpy.data.libraries.load(rig_path(), link=False) as (src, dst):
        dst.collections = ["Starter Blocky Rig"]
    cc = dst.collections[0]
    if cc is None:
        _stop_no_rig("the rig file has no 'Starter Blocky Rig' collection")
    cc.name = name
    c.children.link(cc)
    arm = [o for o in cc.objects if o.type == 'ARMATURE'][0]
    arm.name = name + "_Rig"
    mats = {}
    head = None
    for o in list(cc.objects):
        if o.type != 'MESH':
            continue
        base = o.name.split(".")[0]
        o.name = name + "_" + base
        if base == "Head":
            head = o
        for md in o.modifiers:
            if md.type == 'SUBSURF':
                md.levels = 1; md.render_levels = 2
        for i, m in enumerate(o.data.materials):
            if m is None:
                continue
            if m.name not in mats:
                mats[m.name] = m.copy(); mats[m.name].name = name + "_" + m.name
            o.data.materials[i] = mats[m.name]
        o.color = hexcol(shirt if base.startswith("Torso") else pants if "Leg" in base else skin)
    for m in mats.values():
        nt = m.node_tree
        main = nt.nodes.get("Image Texture")
        oi = nt.nodes.new("ShaderNodeObjectInfo")
        for l in list(nt.links):
            if l.from_node == main and l.from_socket.name == "Color":
                to = l.to_socket; nt.links.remove(l); nt.links.new(oi.outputs["Color"], to)
        bs = [n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'][0]
        bs.inputs["Roughness"].default_value = 0.6
        if "Specular IOR Level" in bs.inputs:
            bs.inputs["Specular IOR Level"].default_value = 0.3
        face_chain(m, faces, face_scale)
    # accessories are built at the rig's rest scale (5.2 studs) and parented to the head mesh
    bpy.context.view_layer.update()
    acc = []
    if hat:
        acc += make_beanie(name, cc, hat)
    if hair:
        acc += make_hair(name, cc, hair)
    for a in acc:
        a.parent = head
        a.matrix_parent_inverse = head.matrix_world.inverted()
    s = height / 5.2
    arm.scale = (s, s, s)
    for pb in arm.pose.bones:
        pb.rotation_mode = 'XYZ'
    return arm


def _face_file(f):
    p = _norm(f)
    if os.path.isabs(p) and os.path.isfile(p):
        return p
    return _in_dir(FACES if FACES and os.path.isdir(FACES) else cfg.dir_path("faces_dir"), p) or cfg.find(p)


def _plain_face():
    """simple drawn face (two dot eyes, a smile) on a transparent image, packed into the .blend."""
    im = bpy.data.images.get("SNX_PlainFace")
    if im:
        return im
    import numpy as np
    S = 256
    y, x = np.mgrid[0:S, 0:S] / (S - 1.0)          # row 0 is the bottom of the image
    ink = np.zeros((S, S), dtype=bool)
    for ex in (0.40, 0.60):
        ink |= np.hypot(x - ex, (y - 0.60) * 0.75) < 0.04
    ink |= (np.abs(np.hypot(x - 0.5, y - 0.53) - 0.13) < 0.016) & (y < 0.46)
    px = np.zeros((S, S, 4), dtype=np.float32)
    px[..., 3] = ink
    im = bpy.data.images.new("SNX_PlainFace", S, S, alpha=True)
    im.pixels.foreach_set(px.ravel())
    im.pack()
    return im


def face_image(f):
    """a face png from the faces folder as a Blender image; a plain drawn face if it is missing."""
    p = _face_file(f)
    if p:
        return bpy.data.images.load(p, check_existing=True)
    cfg.missing("face " + os.path.basename(str(f)), cfg.download_for("faces"))
    return _plain_face()


def face_chain(mat, faces, face_scale=0.8):
    nt = mat.node_tree
    base = nt.nodes.get("Face Texture")
    if base is None:
        return
    imgs = [face_image(f) for f, _ in faces]
    base.image = imgs[0]
    base.extension = 'CLIP'
    vin = [l for l in nt.links if l.to_socket == base.inputs["Vector"]]
    if vin:
        mp_ = nt.nodes.new("ShaderNodeMapping"); mp_.name = "FaceScale"
        mp_.inputs["Scale"].default_value = (face_scale, face_scale, 1.0)
        mp_.inputs["Location"].default_value = ((1 - face_scale) / 2, (1 - face_scale) / 2 + 0.02, 0.0)
        srcv = vin[0].from_socket; nt.links.remove(vin[0])
        nt.links.new(srcv, mp_.inputs["Vector"]); nt.links.new(mp_.outputs["Vector"], base.inputs["Vector"])
    if len(faces) == 1:
        return
    tc_ = [l.to_socket for l in nt.links if l.from_socket == base.outputs["Color"]]
    ta_ = [l.to_socket for l in nt.links if l.from_socket == base.outputs["Alpha"]]
    oc, oa = base.outputs["Color"], base.outputs["Alpha"]
    vsrc = [l.from_socket for l in nt.links if l.to_socket == base.inputs["Vector"]][0]
    for i, ((f, fr), im) in enumerate(zip(faces[1:], imgs[1:]), 1):
        n = nt.nodes.new("ShaderNodeTexImage"); n.image = im; n.extension = 'CLIP'
        nt.links.new(vsrc, n.inputs["Vector"])
        v = nt.nodes.new("ShaderNodeValue"); v.name = "FaceSw%d" % i
        mc = nt.nodes.new("ShaderNodeMix"); mc.data_type = 'RGBA'
        ma = nt.nodes.new("ShaderNodeMix"); ma.data_type = 'FLOAT'
        nt.links.new(v.outputs[0], mc.inputs["Factor"]); nt.links.new(v.outputs[0], ma.inputs["Factor"])
        nt.links.new(oc, MIXC(mc, "A")); nt.links.new(n.outputs["Color"], MIXC(mc, "B"))
        nt.links.new(oa, MIXF(ma, "A")); nt.links.new(n.outputs["Alpha"], MIXF(ma, "B"))
        oc, oa = MIXC(mc, "Result"), MIXF(ma, "Result")
        # this face is on from its frame until the next face's frame
        nxt = faces[i + 1][1] if i + 1 < len(faces) else None
        o = v.outputs[0]
        o.default_value = 0.0; o.keyframe_insert("default_value", frame=1)
        o.default_value = 1.0; o.keyframe_insert("default_value", frame=fr)
        if nxt:
            o.default_value = 0.0; o.keyframe_insert("default_value", frame=nxt)
    for s in tc_:
        nt.links.new(oc, s)
    for s in ta_:
        nt.links.new(oa, s)
    constant_keys(nt)


def make_beanie(name, c, color):
    m = flat(name + "_beanie", color, rough=0.85)
    knit = bpy.data.materials.get("Fabric_knit")
    if tex("Fabric004", "Color"):
        m = pbr(name + "_beanie", "Fabric004", scale=0.35, tint=hexcol(color), bump=1.4, rough=0.9)
    cuff_m = m
    # sits ABOVE the eyes: cuff bottom 4.86 (eyes are ~4.5-4.8 on the head front)
    top = sphere(name + "_beanieTop", c, (0, 0, 5.08), 0.665, m, scale=(1.0, 1.0, 0.74))
    cuff = cyl(name + "_beanieCuff", c, (0, 0, 4.86), 0.672, 0.27, cuff_m, verts=48)
    pom = sphere(name + "_beaniePom", c, (0, 0, 5.62), 0.15, flat(name + "_pom", "#F2F2F2", rough=0.95))
    return [top, cuff, pom]


_AV_CACHE = {}


def _avatar_file(blend):
    nm = str(blend) if str(blend).lower().endswith(".blend") else str(blend) + ".blend"
    p = _norm(nm)
    if os.path.isabs(p) and os.path.isfile(p):
        return p
    return _in_dir(AVATARS if AVATARS and os.path.isdir(AVATARS) else cfg.dir_path("avatars_dir"), p) or cfg.find(p)


def _avatar_part(blend, part):
    """load one accessory from an avatar .blend; returns (mesh data, matrix in OUR rig space at rest), or None if missing."""
    key = (blend, part)
    if key in _AV_CACHE:
        return _AV_CACHE[key]
    from mathutils import Matrix, Vector
    f = _avatar_file(blend)
    if not f:
        _AV_CACHE[key] = None
        return None
    before = set(bpy.data.objects)
    with bpy.data.libraries.load(f, link=False) as (src, dst):
        dst.objects = [n for n in src.objects if n == part or n == "Head" or n.endswith("_Rig")]
    tmp = bpy.data.collections.new("_av_tmp"); bpy.context.scene.collection.children.link(tmp)
    new = [o for o in bpy.data.objects if o not in before]
    for o in new:
        tmp.objects.link(o)
        if o.type == 'ARMATURE':
            o.data.pose_position = 'REST'
    bpy.context.view_layer.update()
    hairs = [o for o in new if o.name.startswith(part)]
    heads = [o for o in new if o.name.startswith("Head") and o.type == 'MESH']
    if not hairs or not heads:      # not the expected avatar layout
        for o in new:
            bpy.data.objects.remove(o)
        bpy.data.collections.remove(tmp)
        _AV_CACHE[key] = None
        return None
    hair, head = hairs[0], heads[0]
    bb = [head.matrix_world @ Vector(c) for c in head.bound_box]
    mn = Vector([min(v[i] for v in bb) for i in range(3)]); mx = Vector([max(v[i] for v in bb) for i in range(3)])
    ca = (mn + mx) / 2; k = 1.196 / (mx.x - mn.x)
    # avatar faces -Y, our blocky rig faces +Y: turn 180 about the head centre, match head size
    M = Matrix.Translation((0, 0, 4.5)) @ Matrix.Rotation(math.pi, 4, 'Z') @ Matrix.Scale(k, 4) @ Matrix.Translation(-ca)
    res = (hair.data, M @ hair.matrix_world)
    for o in new:
        bpy.data.objects.remove(o)
    bpy.data.collections.remove(tmp)
    _AV_CACHE[key] = res
    return res


_HAIR_COLS = (("blond", "#E3C16F"), ("chestnut", "#7A3E22"), ("brown", "#5A3A22"), ("black", "#1E1A18"),
              ("red", "#9A3A1E"), ("gray", "#A8A8A8"), ("grey", "#A8A8A8"), ("white", "#E8E8E8"))


def _hair_stand_in(part, tint):
    """blocky hair spec guessed from the avatar part name (e.g. "Chestnut_Bun" -> bun, chestnut)."""
    s = str(part).lower()
    col = next((v for k, v in _HAIR_COLS if k in s), "#4A3222")
    col = "#A8A8A8" if tint == "gray" else "#2A1E16" if tint == "dark" else col
    return ("bun" if "bun" in s else "bob" if ("long" in s or "bob" in s) else "short", col)


def avatar_hair(name, c, blend, part, tint=None):
    """real Roblox hair from an avatar .blend in avatars_dir, fitted on the blocky head. Missing: blocky hair."""
    res = _avatar_part(blend, part)
    if res is None:
        cfg.missing("avatar hair %s/%s" % (blend, part),
                    "optional: put %s.blend in your avatars folder (avatars_dir); simple blocky hair is used" % blend)
        return make_hair(name, c, _hair_stand_in(part, tint))
    me, mw = res
    me2 = me.copy()
    if tint:
        for i, m in enumerate(me2.materials):
            if not m:
                continue
            m2 = m.copy(); me2.materials[i] = m2
            nt = m2.node_tree
            bs = [n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'][0]
            l = bs.inputs["Base Color"].links
            hsv = nt.nodes.new("ShaderNodeHueSaturation")
            if tint == "gray":
                hsv.inputs["Saturation"].default_value = 0.0; hsv.inputs["Value"].default_value = 3.4
            elif tint == "dark":
                hsv.inputs["Saturation"].default_value = 0.8; hsv.inputs["Value"].default_value = 0.45
            if l:
                src = l[0].from_socket; nt.links.remove(l[0]); nt.links.new(src, hsv.inputs["Color"])
            else:
                hsv.inputs["Color"].default_value = bs.inputs["Base Color"].default_value
            nt.links.new(hsv.outputs["Color"], bs.inputs["Base Color"])
            for sock, v in (("Metallic", 0.0), ("Roughness", 0.75)):     # matte, so dim skies don't turn it black
                for l2 in list(bs.inputs[sock].links):
                    nt.links.remove(l2)
                bs.inputs[sock].default_value = v
    o = link(bpy.data.objects.new(name + "_" + part, me2), c)
    o.matrix_world = mw
    return [o]


def make_hair(name, c, spec):
    """blocky placeholder hair fitted to the R6 head (x/y +-0.6, z 3.9-5.1, face on +Y). Never covers the eyes."""
    if spec[0] == "rbx":
        return avatar_hair(name, c, *spec[1:])
    style, color = spec
    m = flat(name + "_hair", color, rough=0.55)
    P = []
    B = lambda nm, *a: P.append(box(name + "_" + nm, c, *a, m, bevel=0.07))
    if style in ("short", "bob", "bun"):
        B("hairTop", -0.65, 0.65, -0.66, 0.64, 4.98, 5.24)
        B("hairFringe", -0.64, 0.64, 0.45, 0.67, 4.93, 5.12)
    if style == "short":
        B("hairBack", -0.65, 0.65, -0.67, -0.45, 4.45, 5.1)
        B("hairSideL", -0.67, -0.58, -0.62, 0.2, 4.6, 5.1); B("hairSideR", 0.58, 0.67, -0.62, 0.2, 4.6, 5.1)
    elif style in ("bob", "bun"):
        low = 3.98 if style == "bob" else 4.35
        B("hairBack", -0.68, 0.68, -0.7, -0.35, low, 5.12)
        B("hairSideL", -0.71, -0.59, -0.7, 0.38, low, 5.12); B("hairSideR", 0.59, 0.71, -0.7, 0.38, low, 5.12)
        if style == "bun":
            P.append(sphere(name + "_hairBun", c, (0, -0.55, 5.28), 0.3, m))
    elif style == "bald_sides":
        B("hairL", -0.66, -0.56, -0.5, 0.2, 4.25, 4.75); B("hairR", 0.56, 0.66, -0.5, 0.2, 4.25, 4.75)
        B("hairBk", -0.6, 0.6, -0.64, -0.5, 4.25, 4.65)
    return P


def pose(arm, frame, bones, interp='LINEAR'):
    """bones: {bone: (x,y,z) degrees}. Blocky rig: X+ = arm/leg forward, X- = torso/head lean forward, Z = sideways."""
    for b, r in bones.items():
        p = arm.pose.bones[b]
        p.rotation_euler = tuple(math.radians(v) for v in r)
        p.keyframe_insert("rotation_euler", frame=frame)


REST = {"Upperarm.L": (0, 0, 0), "Upperarm.R": (0, 0, 0), "Upperleg.L": (0, 0, 0), "Upperleg.R": (0, 0, 0),
        "Uppertorso": (0, 0, 0), "Lowertorso": (0, 0, 0), "Head": (0, 0, 0)}


def walk_cycle(arm, f0, f1, frames_per_step=17, leg=34, arm_amp=30, bob=0.0, lean=0.0):
    """Roblox-style straight-limb walk. 60 fps: walk ~17 f/step, run ~9 f/step (measured from the reference shorts)."""
    period = 2 * frames_per_step
    f = f0
    step = max(2, frames_per_step // 3)
    while f <= f1:
        s = math.sin(2 * math.pi * (f - f0) / period)
        pose(arm, f, {"Upperleg.L": (leg * s, 0, 0), "Upperleg.R": (-leg * s, 0, 0),
                      "Upperarm.L": (-arm_amp * s, 0, 0), "Upperarm.R": (arm_amp * s, 0, 0),
                      "Lowertorso": (-lean, 0, 0)})
        f += step


def place(arm, frame, loc, rotz_deg):
    arm.location = loc
    arm.rotation_euler = (0, 0, math.radians(rotz_deg))
    arm.keyframe_insert("location", frame=frame)
    arm.keyframe_insert("rotation_euler", frame=frame)


def linear_obj(o):
    if o.animation_data and o.animation_data.action:
        for fc in FC(o):
            if not fc.data_path.startswith("pose.bones"):
                for k in fc.keyframe_points:
                    k.interpolation = 'LINEAR'


# ------------------------------------------------------------------ cameras: reference-short grammar (linear push, dutch roll, optional whip-in)
def look_euler(cam_loc, target, roll_deg):
    d = (Vector(target) - Vector(cam_loc)).normalized()
    q = d.to_track_quat('-Z', 'Y')
    m = q.to_matrix() @ Matrix.Rotation(math.radians(roll_deg), 3, 'Z')
    return m.to_euler()


def shot(name, c, f0, f1, loc0, tgt0, loc1, tgt1, roll0=0.0, roll1=0.0, fov=70, whip=False, whip_roll=-20.0):
    cd = bpy.data.cameras.new(name)
    cd.sensor_fit = 'VERTICAL'; cd.lens_unit = 'FOV'; cd.angle = math.radians(fov)
    cd.clip_start = 0.02; cd.clip_end = 600
    cam = link(bpy.data.objects.new(name, cd), c)
    keys = [(f0, loc0, tgt0, roll0), (f1, loc1, tgt1, roll1)]
    if whip:   # frame 0 mid-whip: rolled + offset, settles in 5 frames, then the normal linear move
        a = Vector(loc0); b = Vector(loc1)
        t5 = 5 / max(1, (f1 - f0))
        settle = a.lerp(b, t5)
        tg = Vector(tgt0).lerp(Vector(tgt1), t5)
        keys = [(f0, tuple(settle + Vector((0.6, 0, 0.15))), tuple(tg + Vector((1.5, 0, 0.4))), whip_roll),
                (f0 + 5, tuple(settle), tuple(tg), roll0 + (roll1 - roll0) * t5), (f1, loc1, tgt1, roll1)]
    for f, l, t, r in keys:
        cam.location = l
        cam.rotation_euler = look_euler(l, t, r)
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)
    for fc in FC(cam):
        for k in fc.keyframe_points:
            k.interpolation = 'LINEAR'
    m = bpy.context.scene.timeline_markers.new(name, frame=f0)
    m.camera = cam
    return cam


def render_setup(spp=24, motion_blur=True):
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    cy = sc.cycles
    cy.device = 'CPU'
    cy.samples = spp
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.05
    cy.use_denoising = True
    cy.max_bounces = 6; cy.diffuse_bounces = 3; cy.glossy_bounces = 2; cy.transparent_max_bounces = 8
    cy.sample_clamp_indirect = 10
    sc.view_settings.view_transform = 'AgX'
    try:
        sc.view_settings.look = 'AgX - Punchy'
    except Exception:
        pass
    sc.render.use_motion_blur = motion_blur
    sc.render.motion_blur_shutter = 0.5
    sc.render.use_persistent_data = True
    setup_bloom(threshold=0.85, size=7, strength=0.5)


def setup_bloom(threshold=0.9, size=7, strength=0.5):
    """Fog-glow bloom in the compositor (Blender 5.x node-group compositor, falls back to 4.x scene.node_tree)."""
    sc = bpy.context.scene
    try:
        if hasattr(sc, "compositing_node_group"):
            ng = bpy.data.node_groups.new("BD_Comp", "CompositorNodeTree")
            ng.interface.new_socket(name="Image", in_out='OUTPUT', socket_type='NodeSocketColor')
            sc.compositing_node_group = ng
            rl = ng.nodes.new("CompositorNodeRLayers")
            out = ng.nodes.new("NodeGroupOutput")
            nt = ng
            out_sock = out.inputs[0]
        else:
            sc.use_nodes = True
            nt = sc.node_tree
            rl = nt.nodes.get("Render Layers") or nt.nodes.new("CompositorNodeRLayers")
            out_sock = (nt.nodes.get("Composite") or nt.nodes.new("CompositorNodeComposite")).inputs["Image"]
        gl = nt.nodes.new("CompositorNodeGlare")
        if "Type" in gl.inputs:                     # Blender 5.x: settings are input sockets
            gl.inputs["Type"].default_value = 'Fog Glow'
            gl.inputs["Quality"].default_value = 'Medium'
            gl.inputs["Threshold"].default_value = threshold
            gl.inputs["Size"].default_value = min(1.0, size / 9.0)
            gl.inputs["Strength"].default_value = strength
        elif "Threshold" in gl.inputs:                # Blender 4.5: type is a property, settings are sockets
            gl.glare_type = 'FOG_GLOW'; gl.quality = 'MEDIUM'
            gl.inputs["Threshold"].default_value = threshold
            gl.inputs["Size"].default_value = min(1.0, size / 9.0)
            gl.inputs["Strength"].default_value = strength
        else:                                         # Blender 4.2-4.4
            gl.glare_type = 'FOG_GLOW'; gl.threshold = threshold; gl.size = int(size); gl.mix = strength - 1.0
        nt.links.new(rl.outputs["Image"], gl.inputs["Image"])
        nt.links.new(gl.outputs["Image"], out_sock)
        print("bloom on", [i.name for i in gl.inputs])
    except Exception as e:
        print("bloom skipped", e)


# ------------------------------------------------------------------ dressing: string lights, balloons, party hats, presents
def string_lights(name, c, p0, p1, sag=0.6, spacing=0.42, bulb_r=0.045, colors=("#FFC27A",), strength=18.0, wire_col="#1A1A1A", seed=0):
    """catenary-ish strand of glowing bulbs between p0 and p1 (one mesh for bulbs, one curve for the wire)."""
    import random
    rnd = random.Random(seed)
    p0, p1 = Vector(p0), Vector(p1)
    L = (p1 - p0).length
    n = max(2, int(L / spacing))
    pts = [p0.lerp(p1, i / n) - Vector((0, 0, 4 * sag * (i / n) * (1 - i / n))) for i in range(n + 1)]
    cu = bpy.data.curves.new(name + "_wire", 'CURVE'); cu.dimensions = '3D'; cu.bevel_depth = 0.006
    sp = cu.splines.new('POLY'); sp.points.add(len(pts) - 1)
    for i, p in enumerate(pts):
        sp.points[i].co = (p.x, p.y, p.z, 1)
    w = link(bpy.data.objects.new(name + "_wire", cu), c)
    w.data.materials.append(flat(name + "_wireM", wire_col, rough=0.6))
    mats = [flat(name + "_bulb%d" % i, col, rough=0.3, emit=strength, emit_col=col) for i, col in enumerate(colors)]
    import bmesh
    me = bpy.data.meshes.new(name + "_bulbs"); bm = bmesh.new()
    for i, p in enumerate(pts[1:-1], 1):
        q = p - Vector((0, 0, 0.05))
        r = bmesh.ops.create_uvsphere(bm, u_segments=8, v_segments=6, radius=bulb_r)
        for v in r["verts"]:
            v.co = Vector((v.co.x, v.co.y, v.co.z * 1.35)) + q
        mi = rnd.randrange(len(mats))
        for f in {f for v in r["verts"] for f in v.link_faces}:
            f.material_index = mi
    bm.to_mesh(me); bm.free()
    for m in mats:
        me.materials.append(m)
    b = link(bpy.data.objects.new(name + "_bulbs", me), c)
    for p in b.data.polygons:
        p.use_smooth = True
    return w, b, pts


def balloon(name, c, loc, color, r=0.16, string_len=0.9, seed=0):
    """party balloon with a thin string; loc = knot position (bottom of balloon)."""
    m = flat(name + "_m", color, rough=0.15)
    b = sphere(name, c, (loc[0], loc[1], loc[2] + r * 1.15), r, m, scale=(1, 1, 1.18))
    s = cyl(name + "_str", c, (loc[0], loc[1], loc[2] - string_len), 0.003, string_len, flat(name + "_s", "#EEEEEE", rough=0.8), verts=6)
    return [b, s]


def party_hat(name, c, color, color2="#FFFFFF", h=0.75, r=0.42):
    """cone hat in rig rest space (sits on the 5.2-stud head top); parent to head like other accessories."""
    m = flat(name + "_hat", color, rough=0.45)
    cone = cyl(name + "_hatCone", c, (0.05, 0.05, 5.06), r, h, m, verts=24, r2=0.02)
    cone.location = (0.0, 0.0, 5.06)
    pom = sphere(name + "_hatPom", c, (0, 0, 5.06 + h + 0.05), 0.09, flat(name + "_hp", color2, rough=0.9))
    return [cone, pom]


def present(name, c, loc, size=(0.35, 0.35, 0.28), color="#D94A3A", ribbon="#F2C230", rotz=0.0):
    sx, sy, sz = size
    x, y, z = loc
    m = flat(name + "_box", color, rough=0.5); rm = flat(name + "_rib", ribbon, rough=0.35)
    parts = [box(name, c, x - sx / 2, x + sx / 2, y - sy / 2, y + sy / 2, z, z + sz, m, bevel=0.01),
             box(name + "_r1", c, x - sx / 2 - 0.004, x + sx / 2 + 0.004, y - 0.025, y + 0.025, z - 0.004, z + sz + 0.006, rm),
             box(name + "_r2", c, x - 0.025, x + 0.025, y - sy / 2 - 0.004, y + sy / 2 + 0.004, z - 0.004, z + sz + 0.006, rm)]
    if rotz:
        piv = Vector((x, y, z))
        R = Matrix.Rotation(rotz, 4, 'Z')
        for p in parts:
            p.matrix_world = Matrix.Translation(piv) @ R @ Matrix.Translation(-piv) @ p.matrix_world
    return parts


# ------------------------------------------------------------------ camera life: handheld noise on any camera
def handheld(cam, strength_deg=0.35, scale=28.0, loc_cm=0.6):
    """adds F-curve noise to a camera's rotation (and a little location) so no frame is ever perfectly still."""
    for dp, idxs, amp in (("rotation_euler", (0, 1, 2), math.radians(strength_deg)), ("location", (0, 1, 2), loc_cm / 100.0)):
        for i in idxs:
            fc = None
            for f_ in FC(cam):
                if f_.data_path == dp and f_.array_index == i:
                    fc = f_
            if fc is None:
                cam.keyframe_insert(dp, index=i, frame=1)
                fc = [f_ for f_ in FC(cam) if f_.data_path == dp and f_.array_index == i][0]
            md = fc.modifiers.new('NOISE')
            import zlib
            md.scale = scale; md.strength = amp * 2; md.phase = zlib.crc32(("%s|%s|%d" % (cam.name, dp, i)).encode()) % 1000
