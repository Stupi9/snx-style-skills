# setup_check.py - check that everything the Snx style skills need is installed and can be found.
# Plain Python (Python 3.8+, no Blender needed). Windows, macOS and Linux.
#   python setup_check.py [path/to/snx_config.json]     prints a table; exit code 0 = ready, 1 = something required is missing
#   python setup_check.py --template snx_config.json    writes a blank config to fill in, then exits
import sys, os, json, glob, shutil, subprocess, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import snx_config as cfg

USAGE = ("usage: python setup_check.py [path/to/snx_config.json]   check everything (exit 0 = ready)\n"
         "       python setup_check.py --template snx_config.json    write a blank config to fill in")
MOCAP_KEYS = ("ual1", "ual2", "kaykit", "mixamo")
TEX_EXT = (".jpg", ".jpeg", ".png")
HDR_EXT = (".hdr", ".exr")


def _walk_assets(exts, must_contain=""):
    """Files in assets_dir with one of these extensions (and a name part), for items found by type, not by name."""
    root = os.path.expanduser(cfg.get("assets_dir", ""))
    hits = []
    if root and os.path.isdir(root):
        for d, _, files in os.walk(root):
            hits += [os.path.join(d, f) for f in files
                     if f.lower().endswith(exts) and must_contain.lower() in f.lower()]
    return hits


def _common_installs(key):
    """Usual install places, used only to suggest a path when the tool is not on PATH."""
    pf = [os.environ.get(v, "") for v in ("ProgramFiles", "ProgramW6432", "LOCALAPPDATA")]
    home = os.path.expanduser("~")
    if key == "blender":
        pats = [os.path.join(p, "Blender Foundation", "Blender*", "blender.exe") for p in pf if p]
        pats += ["/Applications/Blender.app/Contents/MacOS/Blender",
                 os.path.join(home, "Applications", "Blender.app", "Contents", "MacOS", "Blender"),
                 "/snap/bin/blender", "/opt/blender*/blender", os.path.join(home, "blender*", "blender")]
    else:
        pats = [os.path.join(p, "Microsoft", "WinGet", "Packages", "*FFmpeg*", "*", "bin", "ffmpeg.exe") for p in pf if p]
        if os.environ.get("SystemDrive"):    # Windows
            pats.append(os.environ["SystemDrive"] + "/ffmpeg/bin/ffmpeg.exe")
        pats += ["/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/snap/bin/ffmpeg"]
    for pat in pats:
        hits = sorted(glob.glob(pat), reverse=True)    # newest version first
        if hits and os.path.isfile(hits[0]):
            return hits[0]
    return None


def _run_version(exe, flag, timeout):
    """(first useful output line, error) from `exe flag`."""
    try:
        r = subprocess.run([exe, flag], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           stdin=subprocess.DEVNULL, timeout=timeout)
    except FileNotFoundError:
        return None, "not found"
    except subprocess.TimeoutExpired:
        return None, "did not answer within %d s" % timeout
    except OSError as e:
        return None, str(e)
    lines = [l.strip() for l in r.stdout.decode("utf-8", "replace").splitlines() if l.strip()]
    good = [l.split(" Copyright")[0] for l in lines if l.lower().startswith(("blender ", "ffmpeg version"))]
    if r.returncode != 0 and not good:
        return None, "exit code %d: %s" % (r.returncode, (lines or [""])[-1][:120])
    return (good or lines or ["(no output)"])[0], None


def check_tool(key):
    """Status for blender / ffmpeg: runs it and reads the version."""
    flag, timeout = ("--version", 90) if key == "blender" else ("-version", 30)
    # cfg.tool() would import bpy for an empty "blender" entry; this check stays plain Python
    exe = cfg.tool(key) if cfg.get(key, "") else key
    full = exe if os.path.dirname(exe) else (shutil.which(exe) or exe)
    ver, err = _run_version(full, flag, timeout)
    if ver:
        if key == "blender":
            try:
                num = ver.split()[1].split(".")
                if (int(num[0]), int(num[1])) < (4, 2):
                    return "TOO OLD", ["%s at %s; version 4.2 or newer is needed" % (ver, full)]
            except (IndexError, ValueError):
                pass
        return "FOUND", ["%s  (%s)" % (ver, full)]
    other = _common_installs(key)
    if other:
        return "SET IT", ['"%s" in the config (%s) does not run: %s' % (key, exe, err),
                          'found %s -> put it in snx_config.json as "%s"' % (other, key)]
    return "MISSING", ['"%s" (%s) does not run: %s' % (key, exe, err)]


def check_files(item):
    """Status for downloads found by file or folder name."""
    key = item["key"]
    if key == "rig":
        p = cfg.path("rig_blend")
        return ("FOUND", [p]) if p else ("MISSING", ['looks for %s in assets_dir (or set "rig_blend")' % item["look_for"][0]])
    if key == "faces":
        p = cfg.path("faces_dir")
        return ("FOUND", [p]) if p else ("MISSING", ['looks for the folder "%s" in assets_dir (or set "faces_dir")' % item["look_for"][0]])
    if key in MOCAP_KEYS:
        overrides = {}
        for v in (cfg.load().get("mocap") or {}).values():
            v = cfg.resolve(str(v))
            if v and os.path.isfile(v):
                overrides[os.path.basename(v).lower()] = v
        got, lost = [], []
        for n in item["look_for"]:
            hit = overrides.get(n.lower()) or cfg.find(n)
            (got if hit else lost).append(hit or n)
        if not lost:
            return "FOUND", got
        return ("PARTIAL" if got else "MISSING"), got + ["not found: " + ", ".join(lost)]
    if key == "textures":
        p = cfg.path("textures_dir")
        if p:
            return "FOUND", [p]
        hits = _walk_assets(TEX_EXT, "_color")
        if hits:
            return "FOUND", ["%d colour maps in assets_dir, e.g. %s" % (len(hits), hits[0])]
        return "MISSING", ['set "textures_dir", or unzip the textures inside assets_dir']
    if key == "hdri":
        p = cfg.path("hdri_dir")
        if p:
            return "FOUND", [p]
        hits = _walk_assets(HDR_EXT)
        if hits:
            return "FOUND", ["%d .hdr/.exr files in assets_dir, e.g. %s" % (len(hits), hits[0])]
        return "MISSING", ['set "hdri_dir", or put .hdr/.exr files inside assets_dir']
    if key == "props":
        slots = cfg.load().get("props") or {}
        if not slots:
            return "MISSING", ['no "props" slots set (stand-in boxes are used)']
        got = [s for s in slots if cfg.asset(s)]
        lost = [s for s in slots if s not in got]
        if not lost:
            return "FOUND", ["%d prop slots: %s" % (len(got), ", ".join(sorted(got)))]
        return ("PARTIAL" if got else "MISSING"), ["slots with no file: " + ", ".join(sorted(lost))]
    if key == "voice":
        return "CHECK", ["an online service or your own recording; not checked here"]
    names = item.get("look_for", [])
    found = [cfg.find(n) for n in names]
    if found and all(found):
        return "FOUND", found
    return ("MISSING", ["looks for: " + ", ".join(names)]) if names else ("CHECK", ["not checked here"])


def check_python():
    rows = []
    for mod, pip in (("PIL", "pillow"), ("numpy", "numpy")):
        try:
            m = __import__(mod)
            rows.append(("FOUND", "Python package " + pip, "required", ["%s %s" % (pip, getattr(m, "__version__", ""))], None))
        except Exception as e:
            rows.append(("MISSING", "Python package " + pip, "required",
                         ["%s; install with: %s -m pip install %s" % (e, os.path.basename(sys.executable) or "python", pip)], None))
    return rows


def check_project():
    try:
        d = cfg.project()
        with tempfile.NamedTemporaryFile(dir=d, prefix="snx_write_test_", delete=True) as fh:
            fh.write(b"ok")
        return ("FOUND", "project_dir is writable", "required", [d], None)
    except Exception as e:
        return ("MISSING", "project_dir is writable", "required",
                ["%s: %s (set \"project_dir\" to a folder you can write to)" % (cfg.get("project_dir", ""), e)], None)


def write_template(out):
    if os.path.exists(out):
        sys.exit("%s already exists; not overwriting it" % out)
    d = os.path.dirname(os.path.abspath(out))
    os.makedirs(d, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(cfg.DEFAULTS, fh, indent=2)
        fh.write("\n")
    print("wrote", os.path.abspath(out))
    print("Fill in project_dir and assets_dir (full paths), then run: python setup_check.py", os.path.abspath(out))


def main(argv):
    if argv and argv[0] in ("-h", "--help"):
        print(USAGE)
        return 0
    if argv and argv[0] == "--template":
        if len(argv) < 2:
            sys.exit(USAGE)
        write_template(argv[1])
        return 0
    path = argv[0] if argv else None
    if path and not os.path.isfile(path):
        print("Config file not found:", path)
        print("Make one with: python setup_check.py --template", path)
        return 1
    try:
        cfg.load(path, reload=True)
    except ValueError as e:
        print("Config file is not valid JSON:", path or os.environ.get("SNX_CONFIG") or "snx_config.json", "-", e)
        return 1
    assets = cfg.get("assets_dir", "")
    print("SNX setup check")
    print("  config     :", cfg.config_path() or "(none found - using defaults; make one with --template)")
    print("  project_dir:", cfg.get("project_dir", ""))
    print("  assets_dir :", (assets + ("" if os.path.isdir(os.path.expanduser(assets)) else "   (folder not found)")) if assets else "(not set)")
    print("  python     :", sys.version.split()[0], sys.executable)
    rows = []
    for item in cfg.DOWNLOADS:
        st, detail = check_tool(item["key"]) if item["key"] in ("blender", "ffmpeg") else check_files(item)
        rows.append((st, item["name"], item["needed"], detail, item))
    rows += check_python()
    rows.append(check_project())
    print()
    print("%-8s  %-11s  %s" % ("STATUS", "NEEDED", "ITEM"))
    print("-" * 78)
    for st, name, needed, detail, item in rows:
        print("%-8s  %-11s  %s" % (st, needed, name))
        for line in detail:
            print("%-8s  %-11s    %s" % ("", "", line))
        if st != "FOUND" and item:
            print("%-8s  %-11s    get it : %s" % ("", "", item["url"]))
            print("%-8s  %-11s    license: %s" % ("", "", item["license"]))
    bad = [r for r in rows if r[2] == "required" and r[0] not in ("FOUND", "CHECK")]
    soft = [r for r in rows if r[2] != "required" and r[0] != "FOUND"]
    print("-" * 78)
    extra = " (%d recommended/optional items not found; stand-ins will be used)" % len(soft) if soft else ""
    print(("Ready" if not bad else "Missing %d required item%s" % (len(bad), "" if len(bad) == 1 else "s")) + extra)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
