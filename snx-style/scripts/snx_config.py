# snx_config.py - where your files are. Every script reads paths from here, never from a fixed folder.
#
# The skill asks you each time where your project and downloads are, then writes snx_config.json.
# This module finds that file in this order:
#   1. the SNX_CONFIG environment variable (full path to a .json file)
#   2. snx_config.json in the current folder
#   3. snx_config.json next to the scene script being run (and its parent folder)
# With no config file the scripts still run: assets you have not set are replaced by simple stand-ins
# and a "SNX MISSING" line tells you what to download.
#
# Works with plain Python and inside Blender (no bpy import here).
import json
import os
import sys

DEFAULTS = {
    "project_dir": "",       # where builds, renders, jobs and caches go
    "assets_dir": "",        # the folder where you unzipped your downloads (searched by file name)
    "rig_blend": "",         # Starter_Blocky_Rig.blend (found automatically inside assets_dir if empty)
    "faces_dir": "",         # the "Roblox HD Faces" folder (found automatically if empty)
    "avatars_dir": "",       # optional: folder of avatar .blend files
    "textures_dir": "",      # optional: ambientCG textures (one folder per texture)
    "hdri_dir": "",          # optional: Poly Haven .hdr / .exr files
    "mocap": {},             # optional: clip source key -> file, overrides the automatic search
    "props": {},             # optional: prop slot -> .glb/.gltf/.fbx/.blend file
    "blender": "",           # Blender executable, for steps started outside Blender
    "ffmpeg": "ffmpeg",      # ffmpeg executable (or full path)
    "caption_font": "",      # optional: another .ttf for captions (default: the bundled DM Sans SemiBold)
    "gpu": "auto",           # auto | OPTIX | CUDA | HIP | METAL | ONEAPI | CPU
    "fps": 60,
    "width": 1080,
    "height": 1920,
}

# Free downloads the skills can use. "needed": required = nothing works without it,
# recommended = big quality jump, optional = nice to have. "look_for" = file or folder names searched in assets_dir.
DOWNLOADS = [
    {"key": "blender", "name": "Blender 4.2 LTS or newer (4.5 LTS recommended)", "needed": "required",
     "url": "https://www.blender.org/download/", "license": "GPL, free",
     "used_for": "building and rendering every scene", "look_for": []},
    {"key": "ffmpeg", "name": "FFmpeg", "needed": "required",
     "url": "https://ffmpeg.org/download.html", "license": "free",
     "used_for": "joining frames, captions and voice into the final video", "look_for": []},
    {"key": "rig", "name": "Roblox Starter Rigs by SoftGB ($0+, type 0 to get it free)", "needed": "required",
     "url": "https://softgb.gumroad.com/l/robloxstarterrigs",
     "license": "free for personal and commercial videos; do not re-share the files",
     "used_for": "the blocky R6 body of every character", "look_for": ["Starter_Blocky_Rig.blend"]},
    {"key": "faces", "name": "Roblox HD Faces (comes inside the Roblox Starter Rigs download)", "needed": "required",
     "url": "https://softgb.gumroad.com/l/robloxstarterrigs", "license": "same as above",
     "used_for": "the 2D faces swapped on key words", "look_for": ["Roblox HD Faces"]},
    {"key": "ual1", "name": "Universal Animation Library (Standard, free) by Quaternius", "needed": "recommended",
     "url": "https://quaternius.com/packs/universalanimationlibrary.html", "license": "CC0",
     "used_for": "idle, talk, walk, run, sit and more acting clips", "look_for": ["UAL1_Standard.glb"]},
    {"key": "ual2", "name": "Universal Animation Library 2 (Standard, free) by Quaternius", "needed": "recommended",
     "url": "https://quaternius.com/packs/universalanimationlibrary2.html", "license": "CC0",
     "used_for": "more acting clips", "look_for": ["UAL2_Standard.glb"]},
    {"key": "kaykit", "name": "KayKit Character Animations 1.1 (free) by Kay Lousberg", "needed": "recommended",
     "url": "https://kaylousberg.itch.io/kaykit-character-animations", "license": "CC0",
     "used_for": "walk, jog, jump, cheer and special clips",
     "look_for": ["Rig_Medium_General.glb", "Rig_Medium_MovementBasic.glb", "Rig_Medium_MovementAdvanced.glb", "Rig_Medium_Special.glb"]},
    {"key": "mixamo", "name": "Mixamo clips 'Looking Around' and 'Terrified' (FBX, free Adobe account)", "needed": "optional",
     "url": "https://www.mixamo.com/", "license": "free to use in your videos",
     "used_for": "look-around and scared reactions",
     "look_for": ["Looking Around idle stand.fbx", "Terrified.fbx"]},
    {"key": "cmu", "name": "CMU Motion Capture Database, BVH version: clips 137_15 and 91_32", "needed": "optional",
     "url": "http://mocap.cs.cmu.edu/", "license": "free to use",
     "used_for": "a long fidgety idle and a real walk", "look_for": ["137_15.bvh", "91_32.bvh"]},
    {"key": "textures", "name": "ambientCG textures (2K JPG): wood floor, plaster, bricks, asphalt, grass, fabric", "needed": "recommended",
     "url": "https://ambientcg.com/", "license": "CC0",
     "used_for": "floors, walls, roads and clothes that look real", "look_for": []},
    {"key": "hdri", "name": "Poly Haven HDRIs (2K or 4K .hdr/.exr), one sunny day and one night sky", "needed": "recommended",
     "url": "https://polyhaven.com/hdris", "license": "CC0",
     "used_for": "sky and soft light", "look_for": []},
    {"key": "props", "name": "Free props: Poly Haven models, Sketchfab downloads (houses, trees, fence, mailbox, cars, street lamp)", "needed": "optional",
     "url": "https://polyhaven.com/models", "license": "Poly Haven CC0; Sketchfab: check each model, CC-BY needs credit in your video description",
     "used_for": "the town and the house; stand-in boxes are used for any slot you leave empty", "look_for": []},
    {"key": "voice", "name": "ElevenLabs (free tier works) or your own recorded voice", "needed": "required",
     "url": "https://elevenlabs.io/", "license": "check your plan",
     "used_for": "the narration and its word timings (own voice: get word timings with faster-whisper, free)", "look_for": []},
]

_CFG = None
_PATH = None
_INDEX = None
_WARNED = set()


def _candidates():
    env = os.environ.get("SNX_CONFIG")
    if env:
        yield env
    yield os.path.join(os.getcwd(), "snx_config.json")
    for a in list(sys.argv):
        if a.endswith(".py") and os.path.exists(a):
            d = os.path.dirname(os.path.abspath(a))
            yield os.path.join(d, "snx_config.json")
            yield os.path.join(os.path.dirname(d), "snx_config.json")


def load(path=None, reload=False):
    """Return the config dict (defaults filled in). Cached after the first call."""
    global _CFG, _PATH, _INDEX
    if _CFG is not None and not reload and path is None:
        return _CFG
    cfg = json.loads(json.dumps(DEFAULTS))
    found = None
    for p in ([path] if path else _candidates()):
        if p and os.path.isfile(p):
            found = p
            break
    if found:
        with open(found, "r", encoding="utf-8") as fh:
            user = json.load(fh)
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    if not cfg.get("project_dir"):
        base = os.path.dirname(os.path.abspath(found)) if found else os.getcwd()
        cfg["project_dir"] = os.path.join(base, "snx_project")
    _CFG, _PATH, _INDEX = cfg, found, None
    return cfg


def config_path():
    load()
    return _PATH


def get(key, default=None):
    v = load().get(key)
    return default if v in (None, "") else v


def _norm(p):
    return os.path.normpath(os.path.expanduser(str(p))) if p else ""


def _index():
    """name (lower case) -> [paths] for every file and folder inside assets_dir. Built once."""
    global _INDEX
    if _INDEX is None:
        _INDEX = {}
        root = _norm(get("assets_dir", ""))
        if root and os.path.isdir(root):
            for d, dirs, files in os.walk(root):
                for n in dirs + files:
                    _INDEX.setdefault(n.lower(), []).append(os.path.join(d, n))
    return _INDEX


def find(name):
    """First file or folder called `name` (case-insensitive) inside assets_dir, or None."""
    hits = _index().get(os.path.basename(name).lower())
    return sorted(hits, key=len)[0] if hits else None


def path(key):
    """A path from the config. Falls back to searching assets_dir for the usual file name. None if missing."""
    p = _norm(get(key, ""))
    if p and os.path.exists(p):
        return p
    for item in DOWNLOADS:
        if item["key"] == {"rig_blend": "rig", "faces_dir": "faces"}.get(key, key):
            for n in item["look_for"]:
                hit = find(n)
                if hit:
                    return hit
    return None


def dir_path(key):
    p = path(key)
    return p + os.sep if p and os.path.isdir(p) and not p.endswith(os.sep) else p


def asset(slot):
    """A prop file for a named slot from config["props"], or None (the caller builds a stand-in)."""
    p = _norm(load().get("props", {}).get(slot, ""))
    if p and os.path.exists(p):
        return p
    if p:
        hit = find(p)
        if hit:
            return hit
    return None


def resolve(rel_or_name):
    """Absolute path for a file the scripts know by name: an existing absolute path, a path under
    assets_dir, or a file with that name anywhere inside assets_dir. None if not found."""
    if not rel_or_name:
        return None
    p = _norm(rel_or_name)
    if os.path.isabs(p) and os.path.exists(p):
        return p
    root = _norm(get("assets_dir", ""))
    if root:
        q = os.path.join(root, p)
        if os.path.exists(q):
            return q
    return find(p)


def project(*parts, make=True):
    """A folder (or file path) inside project_dir. Folders are created."""
    root = _norm(load()["project_dir"])
    p = os.path.join(root, *parts) if parts else root
    d = p if (not parts or not os.path.splitext(parts[-1])[1]) else os.path.dirname(p)
    if make and d:
        os.makedirs(d, exist_ok=True)
    return p


def missing(what, hint=""):
    """Print one 'SNX MISSING' line per item, so the person knows what to download."""
    if what in _WARNED:
        return
    _WARNED.add(what)
    print("SNX MISSING: %s%s" % (what, (" -> " + hint) if hint else ""))


def download_for(key):
    for item in DOWNLOADS:
        if item["key"] == key:
            return "%s (%s)" % (item["name"], item["url"])
    return ""


def tool(key):
    """Executable for blender / ffmpeg from config, else the bare name (found on PATH)."""
    v = get(key, "")
    if v:
        return _norm(v)
    if key == "blender":
        try:
            import bpy  # noqa: F401  (inside Blender: use this Blender)
            return bpy.app.binary_path
        except Exception:
            return "blender"
    return key
