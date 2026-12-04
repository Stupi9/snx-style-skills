# build_scene.py — run inside Blender: runs a scene script, which builds the scene and saves the .blend.
# args after "--": script_path [out_dir]   (no out_dir: <project_dir>/builds from snx_config.json)
import sys, os, runpy
try:
    HERE = os.path.dirname(os.path.abspath(__file__))
except NameError:     # no __file__: find this script in the command line
    HERE = os.path.dirname(os.path.abspath(next((x for x in sys.argv if x.endswith("build_scene.py")), "build_scene.py")))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
out = a[1] if len(a) > 1 and a[1] else ""
if not out:
    import snx_config as cfg
    out = cfg.project("builds")
os.environ["BD_OUT"] = out if out.endswith(os.sep) or out.endswith("/") else out + os.sep
sys.argv = [a[0]]
runpy.run_path(a[0], run_name="__main__")
