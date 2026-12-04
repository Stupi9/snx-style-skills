# check_intersect.py: 3D intersection check of every shot in a .blend (shots = camera markers).
# usage: blender -b -P check_intersect.py -- scene.blend [STEP] [report.json] [shot-name-filter ...]
#   or:  python check_intersect.py scene.blend 6 report.json        (Python with the bpy module)
#   prints one INTERSECT line per on-screen problem + INTERSECT TOTAL; 0 = pass. Then hit_sheet.py draws them.
#   STEP defaults to 6. report.json defaults to <scene>_intersect.json in the project's "checks" folder
#   (when an snx_config.json is found), else next to the .blend.
import sys, time, json, os
HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))
sys.path.insert(0, HERE)
import bpy


def _snx_scripts():
    """folder with the snx-style scripts (bd.py, snx_config.py): here, the current folder, or the skill next to this one."""
    skill = os.path.dirname(HERE)
    for d in (HERE, os.getcwd(), os.path.join(skill, "..", "snx-style", "scripts"),
              os.path.join(skill, "..", "..", "snx-style", "scripts")):
        if os.path.isfile(os.path.join(d, "bd.py")):
            return os.path.normpath(d)
    return None


def checks_dir(blend):
    """where check outputs go: cfg.project("checks") when a config exists, else the .blend's folder."""
    try:
        try:
            import snx_config as cfg
        except ImportError:
            d = _snx_scripts()
            if d is None:
                raise
            sys.path.insert(0, d)
            import snx_config as cfg
        if cfg.config_path():
            return cfg.project("checks")
    except Exception:
        pass
    return os.path.dirname(os.path.abspath(blend)) if blend else os.getcwd()


def default_report(blend):
    name = os.path.splitext(os.path.basename(blend))[0] if blend else "scene"
    return os.path.join(checks_dir(blend), name + "_intersect.json")


if __name__ == "__main__":
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    blend = os.path.abspath(a.pop(0)) if a and a[0].lower().endswith(".blend") else None
    step = int(a.pop(0)) if a and a[0].isdigit() else 6
    out = os.path.abspath(a.pop(0)) if a and a[0].lower().endswith(".json") else None
    only = a
    if blend:
        bpy.ops.wm.open_mainfile(filepath=blend)
    blend = blend or bpy.data.filepath
    out = out or default_report(blend)
    import mod_intersect
    sc = bpy.context.scene
    shots = mod_intersect.shots_from_markers(sc)
    if not shots and sc.camera:
        print("INTERSECT note: no camera markers, checking the scene camera over the whole range")
        shots = [(sc.camera, sc.frame_start, sc.frame_end)]
    if only:
        shots = [s for s in shots if any(k in s[0].name for k in only)]
    # contact that is MEANT to be there (edit per scene; every entry must be justified by a hit-sheet picture)
    ALLOW = [(r"Blanket", r"Leg|Hip|Torso"), (r"IVLine|MonLead", r"Arm|Torso"), (r"Pillow", r"Head|beanie|Torso|Arm|Hair|hat"),
             (r"Candle|Wick", r"Arm"), (r"Backrest", r"beanie|Head"), (r"Sled", r"Sledder"),
             (r"Bed|HeadBoard|FootBoard|Mattress|Backrest|Rail|Pillow|Blanket|Sheet", r"Bed|HeadBoard|FootBoard|Mattress|Backrest|Rail|Pillow|Blanket|Sheet")]
    t = time.time()
    rep = mod_intersect.scan_shots(shots, step=step, allow=ALLOW) if shots else {}
    n = mod_intersect.print_report(rep)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump([{"a": k[0], "b": k[1], "cam": k[2], "kind": e["kind"], "depth": e["depth"], "frames": e["frames"], "onscreen": e["onscreen"]}
                   for k, e in rep.items() if e["onscreen"]], fh)
    print("INTERSECT REPORT", out)
    print("SECONDS", round(time.time() - t, 1))
