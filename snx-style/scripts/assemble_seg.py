# assemble_seg.py - VIDEO ONLY for one frame range, with one-word captions burned in (fits in a 3-minute shell call).
# Plain Python with Pillow (not inside Blender).
# usage: python assemble_seg.py seg.mp4 f_first f_last timeline_words.json dir1 [dir2 ...]   (later dirs override earlier ones)
# join the segments and add the narration:
#        python assemble_seg.py --join out.mp4 narration.mp3 f_first seg1.mp4 seg2.mp4 ...
# Frames are f_####.jpg on the scene timeline ("fps" in snx_config.json, default 60).
# An output given as a bare file name goes into <project_dir>/renders (and segments are looked up there).
import sys, os, subprocess, importlib.util
HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("captions", os.path.join(HERE, "captions.py")); cap = importlib.util.module_from_spec(spec); spec.loader.exec_module(cap)
cfg = cap.cfg
FPS = float(cfg.get("fps", 60))
if len(sys.argv) < 5:
    sys.exit("usage: python assemble_seg.py seg.mp4 f_first f_last timeline_words.json dir1 [dir2 ...]\n"
             "       python assemble_seg.py --join out.mp4 narration.mp3 f_first seg1.mp4 [seg2.mp4 ...]")
if sys.argv[1] == "--join":
    out, audio, f_first = cap.out_path(sys.argv[2]), sys.argv[3], int(sys.argv[4])
    segs = [s if os.path.exists(s) or os.path.dirname(s) else cap.out_path(s) for s in sys.argv[5:]]
    lst = out + ".txt"
    with open(lst, "w", encoding="utf-8") as fh:
        fh.write("".join("file '%s'\n" % os.path.abspath(s).replace("\\", "/").replace("'", "'\\''") for s in segs))
    rc = cap.ffmpeg_run(["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-ss", "%.3f" % ((f_first - 1) / FPS), "-i", audio,
                         "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-af", "apad", "-shortest",
                         "-movflags", "+faststart", out]).returncode
    print("JOIN rc", rc, out); sys.exit(0)
from PIL import Image
out, f0, f1, tlp = cap.out_path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
dirs = sys.argv[5:]
tl = cap.load_timeline(tlp)
src = {}
for d in dirs:
    for fn in os.listdir(d):
        n = cap.frame_no(fn)
        if fn.startswith("f_") and fn.endswith(".jpg") and n is not None and os.path.getsize(os.path.join(d, fn)) > 1000:
            src[n] = os.path.join(d, fn)
missing = [f for f in range(f0, f1 + 1) if f not in src]
print("frames", f1 - f0 + 1, "missing", len(missing), missing[:10], flush=True)
if not any(f >= f0 for f in src):
    sys.exit("no frames at or after %d in %s" % (f0, dirs))
first = Image.open(src[min(f for f in src if f >= f0)]); W, H = first.size
cmd = [cfg.tool("ffmpeg"), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H), "-r", "%g" % FPS, "-i", "-",
       "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", "-r", "%g" % FPS, out]
try:
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
except FileNotFoundError:
    sys.exit("ffmpeg not found (%s): %s" % (cmd[0], cfg.download_for("ffmpeg")))
last = src.get(f0) or first.filename
for f in range(f0, f1 + 1):
    fp = src.get(f, last); last = fp
    im = Image.open(fp).convert("RGBA")
    if im.size != (W, H):
        im = im.resize((W, H))
    w = cap.word_at(tl, (f - 1) / FPS)
    if w:
        im = cap.draw_word(im, w)
    p.stdin.write(im.convert("RGB").tobytes())
p.stdin.close(); p.wait()
print("WROTE", out, "rc", p.returncode, flush=True)
