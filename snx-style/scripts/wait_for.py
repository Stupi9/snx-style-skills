# wait_for.py: block until a text appears in a file (used to chain a second render stream after the first).
# Runs as a job inside Blender (args after "--") or with plain Python: wait_for.py path text [poll_seconds]
import sys, time
a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
path, text = a[0], a[1]
poll = float(a[2]) if len(a) > 2 else 20.0
while True:
    try:
        with open(path, errors="ignore") as fh:
            if text in fh.read():
                break
    except Exception:
        pass
    time.sleep(poll)
print("WAIT DONE", text)
