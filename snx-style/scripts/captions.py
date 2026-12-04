# captions.py - burn one-word captions (reference spec) onto rendered frames and encode an mp4.
# Plain Python with Pillow (not inside Blender).
# usage: python captions.py frames_dir out.mp4 fps timeline_words.json [start_frame]
#   fps: frame rate of the encoded video. Frame numbers are read on the scene timeline ("fps" in snx_config.json, default 60).
#   out.mp4 without a folder goes into <project_dir>/renders.
#   timeline_words.json: [{"word": "in", "start": 0.0, "end": 0.18}, ...] (seconds), or {"words": [...]}.
# spec @1080x1920: DM Sans SemiBold (scripts/fonts, SIL Open Font License), cap height 56 px (~80 px font), white,
# 4 px black outline, hard black shadow +4/+6 px, centre at y=1235 (64.3%), lowercase, hard swaps (no animation).
import sys, os, json, glob, subprocess
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import snx_config as cfg


def _font_path():
    for p in (cfg.get("caption_font"), os.path.join(HERE, "fonts", "DMSans-SemiBold.ttf"),
              os.path.join(HERE, "DMSans-SemiBold.ttf")):
        if p and os.path.isfile(os.path.expanduser(p)):
            return os.path.expanduser(p)
    return None


FONT = _font_path()
_FONTS = {}


def _font(size):
    if size not in _FONTS:
        if FONT:
            _FONTS[size] = ImageFont.truetype(FONT, size)
        else:
            cfg.missing("caption font DMSans-SemiBold.ttf (scripts/fonts)", "https://fonts.google.com/specimen/DM+Sans (SIL OFL)")
            try:
                _FONTS[size] = ImageFont.load_default(size)
            except TypeError:    # Pillow older than 10.1
                _FONTS[size] = ImageFont.load_default()
    return _FONTS[size]


def load_timeline(path):
    """Word list from timeline_words.json: a list of {word, start, end}, or {"words": [...]}."""
    with open(path, encoding="utf-8") as fh:
        tl = json.load(fh)
    if isinstance(tl, dict):
        tl = tl.get("words", [])
    return [{"word": w.get("word", w.get("text", "")), "start": float(w["start"]), "end": float(w["end"])} for w in tl]


def frame_no(path):
    """Frame number from a file name like f_0123.jpg (also past 9999), or None."""
    s = os.path.basename(path)[2:]
    n = len(s) - len(s.lstrip("0123456789"))
    return int(s[:n]) if n else None


def out_path(p):
    """A bare file name goes into <project_dir>/renders."""
    p = os.path.expanduser(p)
    return p if os.path.dirname(p) else cfg.project("renders", p)


def ffmpeg_run(args, **kw):
    """Run ffmpeg from snx_config ("ffmpeg"); a clear message if it is not installed."""
    exe = cfg.tool("ffmpeg")
    try:
        return subprocess.run([exe] + args, **kw)
    except FileNotFoundError:
        sys.exit("ffmpeg not found (%s). Install it and set \"ffmpeg\" in snx_config.json: %s" % (exe, cfg.download_for("ffmpeg")))


def word_at(tl, t):
    for w in tl:
        if w["start"] <= t < w["end"]:
            return w["word"]
    return None


def draw_word(im, word):
    W, H = im.size
    k = W / 1080.0
    font = _font(int(round(80 * k)))
    d = ImageDraw.Draw(im)
    bbox = d.textbbox((0, 0), word, font=font, anchor="ls")
    tw = bbox[2] - bbox[0]
    x = W / 2 - tw / 2 - bbox[0]
    base = 1262 * k
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ds = ImageDraw.Draw(sh)
    o = max(1, int(round(4 * k)))
    ds.text((x + 4 * k, base + 6 * k), word, font=font, anchor="ls", fill=(0, 0, 0, 255), stroke_width=o, stroke_fill=(0, 0, 0, 255))
    im.alpha_composite(sh)
    d = ImageDraw.Draw(im)
    d.text((x, base), word, font=font, anchor="ls", fill=(255, 255, 255, 255), stroke_width=o, stroke_fill=(0, 0, 0, 255))
    return im


def main():
    if len(sys.argv) < 5:
        sys.exit("usage: python captions.py frames_dir out.mp4 fps timeline_words.json [start_frame]")
    fdir, out, fps, tlp = sys.argv[1], out_path(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
    f_first = int(sys.argv[5]) if len(sys.argv) > 5 else 1
    tl_fps = float(cfg.get("fps", 60))
    tl = load_timeline(tlp)
    frames = sorted((p for p in glob.glob(os.path.join(fdir, "f_*.jpg")) if frame_no(p) is not None), key=frame_no)
    if not frames:
        sys.exit("no f_*.jpg frames in " + fdir)
    tmp = out + "_cap"
    os.makedirs(tmp, exist_ok=True)
    for i, fp in enumerate(frames):
        t = (frame_no(fp) - f_first) / tl_fps       # frames are numbered on the scene timeline
        im = Image.open(fp).convert("RGBA")
        w = word_at(tl, t)
        if w:
            im = draw_word(im, w)
        im.convert("RGB").save(os.path.join(tmp, "c_%05d.jpg" % i), quality=94)
    ffmpeg_run(["-y", "-loglevel", "error", "-framerate", str(fps), "-i", os.path.join(tmp, "c_%05d.jpg"),
                "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], check=True)
    print("wrote", out, len(frames), "frames")


if __name__ == "__main__":
    main()
