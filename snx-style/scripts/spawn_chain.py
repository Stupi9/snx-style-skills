# spawn_chain.py: run a list of Blender jobs one after another in a DETACHED process, so a second render stream
# runs on the GPU next to the job runner. Usage (as a job): script = spawn_chain.py, args = [chain_json]
#   chain_json: [{"blend": optional, "script": path, "args": [...]}, ...]   (same shape as runner jobs)
# Progress goes to <chain_json>.log, which ends with "CHAIN DONE" (wait_for.py can wait for that).
# Works on Windows, macOS and Linux.
import sys, os, subprocess
import bpy
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
chain = os.path.abspath(argv[0])
blender = bpy.app.binary_path
here = os.path.dirname(os.path.abspath(__file__))
runner = os.path.join(os.path.dirname(chain), os.path.basename(chain) + "_run.py")
with open(runner, "w", encoding="utf-8") as f:
    f.write("""import json, os, subprocess, sys, time
with open(%r, encoding="utf-8") as fh:
    jobs = json.load(fh)
log = open(%r, "a")
kw = {"creationflags": 0x08000000} if os.name == "nt" else {}   # no console window on Windows
for j in jobs:
    s = j["script"]
    if not os.path.isabs(s) and not os.path.exists(s) and os.path.exists(os.path.join(%r, s)):
        s = os.path.join(%r, s)
    cmd = [%r, "-b"] + ([j["blend"]] if j.get("blend") else []) + ["-P", s, "--"] + [str(a) for a in j.get("args", [])]
    log.write(time.strftime("%%H:%%M:%%S") + " START " + " ".join(cmd) + "\\n"); log.flush()
    rc = subprocess.call(cmd, stdout=log, stderr=log, stdin=subprocess.DEVNULL, **kw)
    log.write(time.strftime("%%H:%%M:%%S") + " END rc=%%d\\n" %% rc); log.flush()
log.write("CHAIN DONE\\n"); log.close()
""" % (chain, chain + ".log", here, here, blender))
# Blender's own Python runs the chain; very old builds report Blender itself as sys.executable.
py = sys.executable
cmd = [py, runner] if py and "blender" not in os.path.basename(py).lower() else [blender, "-b", "--factory-startup", "-P", runner]
kw = {"close_fds": True, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
if os.name == "nt":
    kw["creationflags"] = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
else:
    kw["start_new_session"] = True                   # keeps running after this Blender job ends
subprocess.Popen(cmd, **kw)
print("SPAWNED", runner)
