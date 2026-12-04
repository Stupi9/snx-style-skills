# hit_sheet_compose.py: one contact sheet from hit_sheet.py's stills (plain Python + Pillow, not Blender).
# usage: python hit_sheet_compose.py hits_dir [sheet.jpg]        (sheet defaults to hits_dir + ".jpg")
import sys, os, json, glob
try:
    from PIL import Image, ImageDraw
except ImportError:
    sys.exit("hit_sheet_compose.py needs Pillow: python -m pip install pillow")

TW = 270                                         # tile width; height follows the frame's aspect (480 for 9:16)


def _marks(p):
    """marks list and whether hit_sheet.py already drew the circles (old files are plain lists)."""
    j = os.path.splitext(p)[0] + ".json"
    if not os.path.isfile(j):
        return [], True
    with open(j, encoding="utf-8") as fh:
        d = json.load(fh)
    return (d.get("marks", []), bool(d.get("circled"))) if isinstance(d, dict) else (d, False)


def main(d, out):
    tiles = []
    for p in sorted(glob.glob(os.path.join(d, "*.jpg"))):
        im = Image.open(p).convert("RGB"); W, H = im.size
        marks, circled = _marks(p)
        if not circled:
            dr = ImageDraw.Draw(im)
            r, w = max(5, round(W * 22 / TW)), max(2, round(W * 3 / TW))
            for x, y, lab in marks:
                px, py = x * W, (1 - y) * H
                dr.ellipse((px - r, py - r, px + r, py + r), outline=(255, 0, 0), width=w)
        th = max(1, round(TW * H / W))
        im = im.resize((TW, th)); dr = ImageDraw.Draw(im)
        dr.rectangle((0, 0, TW, 12 + 11 * len(marks)), fill=(0, 0, 0))
        dr.text((3, 1), os.path.splitext(os.path.basename(p))[0], fill=(255, 255, 0))
        for i, (x, y, lab) in enumerate(marks):
            dr.text((3, 12 + 11 * i), lab[:44], fill=(255, 120, 120))
        tiles.append(im)
    if not tiles:
        print("SHEET none: no .jpg stills in", d)
        return 0
    TH = max(t.size[1] for t in tiles)
    cols = min(6, len(tiles)); rows = (len(tiles) + cols - 1) // cols
    s = Image.new("RGB", (TW * cols, TH * rows), (20, 20, 20))
    for i, t in enumerate(tiles):
        s.paste(t, ((i % cols) * TW, (i // cols) * TH))
    s.save(out, quality=85)
    print("SHEET", out, len(tiles))
    return len(tiles)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: python hit_sheet_compose.py hits_dir [sheet.jpg]")
    src = os.path.normpath(os.path.abspath(sys.argv[1]))
    main(src, os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else src + ".jpg")
