# hit_sheet.py: render one still per on-screen intersection (shot camera, its frame) with the spot circled in red.
# usage: blender -b -P hit_sheet.py -- scene.blend [report.json] [out_dir]
#   then: python hit_sheet_compose.py out_dir [sheet.jpg]      (plain Python + Pillow: one contact sheet)
#   report.json defaults to what check_intersect.py wrote; out_dir to <scene>_hits next to it.
# Runs inside Blender: numpy only, no Pillow.
import bpy, sys, json, os, re
import numpy as np
HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))
sys.path.insert(0, HERE)


def _ring(px, cx, cy, r, w, col=(1.0, 0.0, 0.0, 1.0)):
    """draw a ring into an (H, W, 4) float array; (cx, cy) in pixels from the bottom-left (Blender order)."""
    H, W = px.shape[:2]
    y0, y1 = max(0, int(cy - r - w)), min(H, int(cy + r + w) + 1)
    x0, x1 = max(0, int(cx - r - w)), min(W, int(cx + r + w) + 1)
    if y0 >= y1 or x0 >= x1:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1]
    d = np.sqrt((xx + 0.5 - cx) ** 2 + (yy + 0.5 - cy) ** 2)
    px[y0:y1, x0:x1][np.abs(d - r) <= w / 2.0] = col


def circle_still(path, marks):
    """open a rendered JPEG, circle every mark (x, y in 0-1 camera view), save it back. False if it fails."""
    img = None
    try:
        img = bpy.data.images.load(path, check_existing=False)
        W, H = img.size
        px = np.empty(W * H * 4, np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(H, W, 4)
        r = max(5.0, W * 22.0 / 270.0)              # 22 px at the default 25% of 1080 wide
        w = max(2.0, W * 3.0 / 270.0)
        for x, y, _ in marks:
            _ring(px, x * W, y * H, r, w)
        img.pixels.foreach_set(px.ravel())
        img.filepath_raw = path
        img.file_format = 'JPEG'
        img.save()
        return True
    except Exception as e:
        print("HIT_SHEET note: could not draw circles in Blender (%s); hit_sheet_compose.py will draw them" % e)
        return False
    finally:
        if img is not None:
            bpy.data.images.remove(img)


if __name__ == "__main__":
    import check_intersect
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    blend = os.path.abspath(a.pop(0)) if a and a[0].lower().endswith(".blend") else None
    js = os.path.abspath(a.pop(0)) if a and a[0].lower().endswith(".json") else None
    out = os.path.abspath(a.pop(0)) if a else None
    if blend:
        bpy.ops.wm.open_mainfile(filepath=blend)
    blend = blend or bpy.data.filepath
    js = js or check_intersect.default_report(blend)
    if out is None:
        out = os.path.splitext(js)[0].replace("_intersect", "") + "_hits"
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = 8; sc.cycles.use_denoising = True
    sc.render.resolution_percentage = 25; sc.render.use_motion_blur = False; sc.render.image_settings.file_format = 'JPEG'
    with open(js, encoding="utf-8") as fh:
        hits = json.load(fh)
    seen = {}
    for h in hits:
        f, x, y, z = h["onscreen"][len(h["onscreen"]) // 2]
        k = (h["cam"], f)
        seen.setdefault(k, []).append((x, y, h["a"] + " x " + h["b"]))
    os.makedirs(out, exist_ok=True)
    for mk in list(sc.timeline_markers):            # markers would switch the camera back
        sc.timeline_markers.remove(mk)
    n = 0
    for (cam, f), marks in seen.items():
        if cam not in bpy.data.objects:
            print("HIT_SHEET skip: camera %s is not in this file" % cam)
            continue
        sc.camera = bpy.data.objects[cam]
        sc.frame_set(f)
        base = os.path.join(out, "%s_%d" % (re.sub(r"[^A-Za-z0-9_.-]+", "_", cam), f))
        sc.render.filepath = base + ".jpg"
        bpy.ops.render.render(write_still=True)
        circled = circle_still(base + ".jpg", marks)
        with open(base + ".json", "w", encoding="utf-8") as fh:
            json.dump({"marks": marks, "circled": circled}, fh)
        n += 1
    print("RENDERED", n, "->", out)
