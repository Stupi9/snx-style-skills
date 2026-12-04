# render_frames.py - render a frame range to JPEG files. Runs inside Blender (4.2 or newer, any OS).
# args after "--": start end step outdir profile [pct]
#   profile: preview (Cycles, fast) | final (Cycles, quality, 3D motion blur) | final16 (16 samples, 3D motion blur)
#            | final16nb (16 samples, cheap 2D vector motion blur: the usual final) | eevee (EEVEE, fastest) | eevee_final
#   pct: resolution percentage (default 50 for preview/eevee, else 100). Resolution and fps come from the .blend.
#   outdir: a relative outdir goes into <project_dir>/renders.
# GPU: "gpu" in snx_config.json. auto tries OPTIX, CUDA, HIP, METAL, ONEAPI, then CPU.
# Frames that already exist are skipped, so a stopped render resumes. Stop one render: create <outdir>/_stop.
# Stop every stream: create a file named STOP two folders above outdir.
import bpy, sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import snx_config as cfg

a = sys.argv[sys.argv.index("--") + 1:]
f0, f1, step = int(a[0]), int(a[1]), int(a[2])
outdir = os.path.expanduser(a[3])
if not os.path.isabs(outdir):
    outdir = cfg.project("renders", outdir)
profile = a[4] if len(a) > 4 else "preview"
pct = int(a[5]) if len(a) > 5 else (50 if profile in ("preview", "eevee") else 100)
os.makedirs(outdir, exist_ok=True)
sc = bpy.context.scene
r = sc.render
r.resolution_percentage = pct
r.use_persistent_data = True
r.image_settings.file_format = 'JPEG'
r.image_settings.quality = 93

GPU_ORDER = ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI")


def gpu_on(want=None):
    """Switch Cycles to the first GPU backend that has a device. Returns its name, or None (CPU)."""
    want = str(want or cfg.get("gpu", "auto")).upper()
    if want == "CPU":
        return None
    try:
        pr = bpy.context.preferences.addons["cycles"].preferences
    except Exception:
        return None
    for t in (GPU_ORDER if want == "AUTO" else (want,)):
        try:
            pr.compute_device_type = t
            (getattr(pr, "get_devices", None) or pr.refresh_devices)()
            ok = False
            for d in pr.devices:
                d.use = d.type == t
                ok = ok or d.use
            if ok:
                return t
        except Exception:
            pass
    if want != "AUTO":
        print("GPU", want, "not available, rendering on CPU", flush=True)
    return None


def _sock(sockets, *names):
    for n in names:
        if n in sockets:
            return sockets[n]
    return None


def vector_blur(sc):
    """Cheap 2D motion blur from the vector pass (3D motion blur roughly doubles render time)."""
    vl = sc.view_layers[0]
    vl.use_pass_vector = True
    vl.use_pass_z = True
    if hasattr(sc, "compositing_node_group"):          # Blender 5.x
        ng = sc.compositing_node_group
        if ng is None:
            bd_ng = bpy.data.node_groups.new("BD_Comp", "CompositorNodeTree")
            bd_ng.interface.new_socket(name="Image", in_out='OUTPUT', socket_type='NodeSocketColor')
            sc.compositing_node_group = ng = bd_ng
            ng.nodes.new("CompositorNodeRLayers"); ng.nodes.new("NodeGroupOutput")
            ng.links.new(ng.nodes[0].outputs["Image"], ng.nodes[1].inputs[0])
    else:                                              # Blender 4.x
        sc.use_nodes = True
        ng = sc.node_tree
    r.use_compositing = True
    rl = next(n for n in ng.nodes if n.bl_idname == "CompositorNodeRLayers")
    img_links = [l for l in ng.links if l.from_node == rl and l.from_socket.name == "Image"]
    vb = ng.nodes.new("CompositorNodeVecBlur")
    for inp, prop, v in (("Samples", "samples", 16), ("Shutter", "factor", 0.45)):
        if inp in vb.inputs:
            vb.inputs[inp].default_value = v
        if hasattr(vb, prop):
            try:
                setattr(vb, prop, v)
            except Exception:
                pass
    ng.links.new(rl.outputs["Image"], vb.inputs["Image"])
    ng.links.new(rl.outputs["Vector"], _sock(vb.inputs, "Speed"))
    ng.links.new(_sock(rl.outputs, "Depth", "Z"), _sock(vb.inputs, "Depth", "Z"))
    for l in img_links:
        to = l.to_socket
        ng.links.remove(l)
        ng.links.new(vb.outputs["Image"], to)
    print("vector blur on", len(img_links), flush=True)


dev = None
if profile.startswith("eevee"):
    try:
        r.engine = 'BLENDER_EEVEE_NEXT'    # Blender 4.2 - 4.5
    except TypeError:
        r.engine = 'BLENDER_EEVEE'         # Blender 5.x
    e = sc.eevee
    e.taa_render_samples = 16 if profile == "eevee" else 48
    for k, v in (("use_raytracing", True), ("use_shadows", True), ("shadow_ray_count", 1), ("shadow_step_count", 6),
                 ("use_fast_gi", True), ("fast_gi_method", 'GLOBAL_ILLUMINATION'), ("use_volumetric_shadows", False)):
        try:
            setattr(e, k, v)
        except Exception:
            pass
    try:
        e.ray_tracing_method = 'SCREEN'
        e.ray_tracing_options.resolution_scale = '2'
    except Exception:
        pass
    r.use_motion_blur = profile == "eevee_final"
else:
    r.engine = 'CYCLES'
    dev = gpu_on()
    c = sc.cycles
    c.device = 'GPU' if dev else 'CPU'
    fin = profile.startswith("final")
    c.samples = 32 if profile == "final" else 16 if profile.startswith("final16") else 12
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.03 if profile == "final" else 0.045 if fin else 0.06
    c.adaptive_min_samples = 0
    c.use_denoising = True
    try:
        c.denoiser = 'OPTIX' if dev == 'OPTIX' else 'OPENIMAGEDENOISE'
        c.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
        c.denoising_prefilter = 'FAST'
    except Exception:
        pass
    c.max_bounces = 6 if fin else 4
    c.diffuse_bounces = 3 if fin else 2
    c.glossy_bounces = 2
    c.transmission_bounces = 4
    c.transparent_max_bounces = 8
    c.volume_bounces = 0
    c.sample_clamp_indirect = 8
    c.caustics_reflective = False
    c.caustics_refractive = False
    try:
        c.use_light_tree = True
    except Exception:
        pass
    try:
        c.use_fast_gi = not fin
        sc.world.light_settings.ao_factor = 1.0
        sc.world.light_settings.distance = 8.0
    except Exception:
        pass
    r.use_simplify = True
    try:
        c.texture_limit_render = '2048' if fin else '1024'
    except Exception:
        pass
    r.use_motion_blur = profile in ("final", "final16")
    r.motion_blur_shutter = 0.5
if profile == "final16nb":
    try:
        vector_blur(sc)
    except Exception as ex:
        print("vector blur skipped", ex, flush=True)
print("RENDER profile", profile, r.engine, "device", dev or "CPU", "pct", pct, flush=True)
prog = os.path.join(outdir, "_progress.txt")
t0 = time.time()
n = 0
STOP = os.path.join(os.path.dirname(os.path.dirname(os.path.normpath(os.path.abspath(outdir)))), "STOP")
for f in range(f0, f1 + 1, step):
    if os.path.exists(STOP) or os.path.exists(os.path.join(outdir, "_stop")):
        print("STOP file found, ending early"); break
    p = os.path.join(outdir, "f_%04d.jpg" % f)
    if os.path.exists(p):
        continue
    tf = time.time()
    sc.frame_set(f)
    r.filepath = p
    bpy.ops.render.render(write_still=True)
    n += 1
    with open(os.path.join(outdir, "_times.txt"), "a") as fh:
        fh.write("%d %.2f\n" % (f, time.time() - tf))
    with open(prog, "w") as fh:
        fh.write("%d %d %.1f %.2f\n" % (f, f1, time.time() - t0, (time.time() - t0) / n))
with open(os.path.join(outdir, "_done.txt"), "w") as fh:
    fh.write("%.1f %d %.2f" % (time.time() - t0, n, (time.time() - t0) / max(n, 1)))
