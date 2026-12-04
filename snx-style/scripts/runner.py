# runner.py - the render job queue. Runs inside Blender (Blender 4.2 or newer, Windows, macOS or Linux).
#
# Start it once per Blender session: open the Scripting tab, paste this ONE line into the Python Console,
# replace the two <...> parts with your own full paths, and press Enter:
#
#   import os; os.environ["SNX_CONFIG"] = r"<PROJECT>/snx_config.json"; p = r"<SKILL>/scripts/runner.py"; exec(compile(open(p).read(), p, "exec"))
#
# It checks <project_dir>/_jobs/queue every 3 seconds and runs each .job (in name order) in a background
# Blender, one at a time. Finished jobs move to _jobs/done with their .log and a .rc file (exit code).
# Park a job by moving it into _jobs/hold. _jobs/heartbeat.txt shows what the runner is doing.
# Job file (JSON): {"blend": optional .blend, "script": .py file, "args": [...]}
# A script given by bare name (e.g. "render_frames.py") is taken from this scripts folder.
# Running the line again restarts the runner cleanly; a job that is already running keeps going.
import bpy, os, sys, json, subprocess, time, types


def _snx_here():
    """This scripts folder (needs the start line above, which passes the file name to compile)."""
    for f in (sys._getframe(0).f_code.co_filename, globals().get("__file__"), os.environ.get("SNX_SCRIPTS")):
        if f and os.path.isfile(f):
            return os.path.dirname(os.path.abspath(f))
        if f and os.path.isdir(f):
            return os.path.abspath(f)
    raise RuntimeError("runner.py cannot find its folder: start it with the one line at the top of runner.py")


HERE = _snx_here()
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import snx_config as cfg

cfg.load(reload=True)
if cfg.config_path():
    os.environ["SNX_CONFIG"] = os.path.abspath(cfg.config_path())   # background jobs read the same config
else:
    print("SNX: no snx_config.json found (set SNX_CONFIG in the start line); using", cfg.project())
ROOT = cfg.project("_jobs")
Q, RUN, DONE, HOLD = (cfg.project("_jobs", d) for d in ("queue", "running", "done", "hold"))
_POPEN_KW = {"creationflags": 0x08000000} if os.name == "nt" else {}   # CREATE_NO_WINDOW on Windows

# State lives in sys.modules so running the start line again does not lose a job that is still running.
_ST = sys.modules.get("snx_job_runner_state")
if _ST is None:
    _ST = sys.modules["snx_job_runner_state"] = types.ModuleType("snx_job_runner_state")
    _ST.proc = _ST.job = _ST.log = _ST.run = _ST.done = _ST.tick = None


def _bj_beat(msg):
    try:
        with open(os.path.join(ROOT, "heartbeat.txt"), "w") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S") + " " + msg)
    except Exception:
        pass


def _bj_script(s):
    s = os.path.expanduser(str(s))
    if os.path.isabs(s) or os.path.exists(os.path.join(ROOT, s)):
        return s
    return os.path.join(HERE, s) if os.path.exists(os.path.join(HERE, s)) else s


def _bj_finish(name, run, done, rc):
    for ext in ("", ".log"):
        src = os.path.join(run, name + ext)
        if os.path.exists(src):
            os.replace(src, os.path.join(done, name + ext))
    with open(os.path.join(done, name + ".rc"), "w") as fh:
        fh.write(str(rc))


def _bj_tick():
    st = _ST
    try:
        if st.proc is not None:
            rc = st.proc.poll()
            if rc is None:
                _bj_beat("running " + st.job)
                return 3.0
            st.log.close()
            _bj_finish(st.job, st.run, st.done, rc)
            st.proc = None
        jobs = sorted(f for f in os.listdir(Q) if f.endswith(".job"))
        if not jobs:
            _bj_beat("idle")
            return 3.0
        name = jobs[0]
        dst = os.path.join(RUN, name)
        os.replace(os.path.join(Q, name), dst)
        log = open(os.path.join(RUN, name + ".log"), "w")
        try:
            with open(dst, encoding="utf-8") as fh:
                spec = json.load(fh)
            cmd = [bpy.app.binary_path, "-b"]
            cmd += [spec["blend"]] if spec.get("blend") else ["--factory-startup"]
            cmd += ["-P", _bj_script(spec["script"]), "--"] + [str(a) for a in spec.get("args", [])]
            st.proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                       cwd=ROOT, **_POPEN_KW)
        except Exception as e:   # bad job file: log it and move it to done
            log.write("job could not start: %r\n" % (e,))
            log.close()
            _bj_finish(name, RUN, DONE, "bad job")
            _bj_beat("error " + name + " " + repr(e))
            return 3.0
        st.job, st.log, st.run, st.done = name, log, RUN, DONE
        _bj_beat("started " + name)
    except Exception as e:
        _bj_beat("error " + repr(e))
    return 3.0


if _ST.tick is not None and bpy.app.timers.is_registered(_ST.tick):
    bpy.app.timers.unregister(_ST.tick)
_ST.tick = _bj_tick
bpy.app.timers.register(_bj_tick, first_interval=1.0, persistent=True)
print("SNX job runner is watching:", Q)
print("SNX config:", cfg.config_path() or "(none, defaults)")
