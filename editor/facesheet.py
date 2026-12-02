"""Build a player's head texture (the 1024 x 512 sheet of seven faces the game wraps around his
head) from cut-out pictures, fitted where the look-alike's sheet has its faces.

    python facesheet.py PLAYER_DIR LOOKALIKE_HEAD_TEXTURE   (e.g. larry_bird_home_head_dif)

PLAYER_DIR holds the cut-outs (any size; a plain white or transparent background):
  shout, effort, smile, serious  - the expressions (front-ish)       spots 1-4 (top row)
  front                          - neutral, facing the camera        spot 5
  side                           - a side profile (either way)       spot 6 (faces right)
  back                           - the back of the head              spot 7
Missing expressions use the front. Writes head.png (the sheet) and portrait.png (if there is
none) beside them.

Each picture: a white background touching the edges becomes transparent (white inside the face -
teeth, eyes - stays), trimmed to the head, scaled to the look-alike's face in that spot (its
height, its width at most), chin on his chin, centred on his face; edges feathered. The four small
faces (far-away copies) are made from front, side and back.
"""
import os
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

CELL = 256
SPOTS = {"shout": (0, 0), "effort": (256, 0), "smile": (512, 0), "serious": (768, 0),
         "front": (0, 256), "side": (256, 256), "back": (512, 256)}
SMALL = {(768, 256): ("side", True), (896, 256): ("side", False), (768, 384): ("front", False),
         (896, 384): ("back", False)}


def cut_out(img, tol=28):
    """White (near-white) background connected to the picture's edges -> transparent."""
    img = img.convert("RGBA")
    a = img.split()[3]
    if a.getextrema()[0] < 250:          # already has transparency
        return img
    w, h = img.size
    rgb = img.convert("RGB")
    # near-white mask, then flood from every edge pixel through it
    lum_min = ImageChops.darker(ImageChops.darker(*rgb.split()[:2]), rgb.split()[2])
    white = lum_min.point(lambda v: 255 if v >= 255 - tol else 0)
    seed = Image.new("L", (w + 2, h + 2), 255)
    seed.paste(white, (1, 1))
    ImageDraw.floodfill(seed, (0, 0), 128)
    bg = seed.crop((1, 1, w + 1, h + 1)).point(lambda v: 255 if v == 128 else 0)
    alpha = ImageChops.invert(bg).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(1.2))
    img.putalpha(alpha)
    return img


def trimmed(img):
    box = img.split()[3].point(lambda v: 255 if v > 40 else 0).getbbox()
    return img.crop(box) if box else img


def faces_in(sheet):
    """{spot: alpha bbox inside the cell} of a head sheet."""
    out = {}
    for k, (x, y) in SPOTS.items():
        cell = sheet.crop((x, y, x + CELL, y + CELL))
        out[k] = cell.split()[3].point(lambda v: 255 if v > 40 else 0).getbbox() or (28, 20, 228, 240)
    return out


def place(img, box):
    """img (trimmed) scaled to box's height (its width at most), chin on box's bottom, centred."""
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    k = min(bh / img.height, (bw * 1.15) / img.width)
    im = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), Image.LANCZOS)
    cell = Image.new("RGBA", (CELL, CELL), (0, 0, 0, 0))
    cx = (x0 + x1) // 2
    cell.alpha_composite(im, (max(0, min(CELL - im.width, cx - im.width // 2)), max(0, y1 - im.height)))
    # soften the neck (the bottom ~12%) so it blends into the body
    a = cell.split()[3]
    fade = Image.new("L", (CELL, CELL), 255)
    d = ImageDraw.Draw(fade)
    top = y1 - int(im.height * 0.12)
    for yy in range(top, CELL):
        d.line([(0, yy), (CELL, yy)], fill=max(0, int(255 * (1 - (yy - top) / max(1, y1 - top)))))
    cell.putalpha(ImageChops.multiply(a, fade))
    return cell


def _silhouette(img, size=(64, 64)):
    a = trimmed(img).split()[3].resize(size, Image.BILINEAR)
    return a.point(lambda v: 255 if v > 100 else 0)


def match_side(img, template_cell):
    """img, or its mirror image, whichever matches the look-alike's side view better."""
    t = _silhouette(template_cell)
    def overlap(im):
        s_ = _silhouette(im)
        inter = sum(ImageChops.multiply(s_, t).point(lambda v: 1 if v else 0).getdata())
        union = sum(ImageChops.lighter(s_, t).point(lambda v: 1 if v else 0).getdata())
        return inter / max(1, union)
    flipped = img.transpose(Image.FLIP_LEFT_RIGHT)
    return flipped if overlap(flipped) > overlap(img) else img


def small_faces(template):
    """Whether the bottom-right cell of a sheet holds four small faces (far-away copies) - some
    players' sheets have a fifth full-size face there instead."""
    cell = template.crop((768, 256, 1024, 512)).split()[3].point(lambda v: 1 if v > 40 else 0)
    def filled(box):
        band = cell.crop(box)
        return sum(band.getdata()) / max(1, band.width * band.height)
    # four small faces leave the bands between them (across the middle) nearly empty
    return filled((0, 120, 256, 136)) < 0.08 and filled((120, 0, 136, 256)) < 0.08


def facing_right(img):
    """Whether a side profile faces right: more of the head's mass (the back of the skull, the hair
    and cap) sits on the side away from the face, so the face side is the lighter-weight one."""
    a = img.split()[3]
    w, h = a.size
    left = sum(a.crop((0, 0, w // 2, h)).point(lambda v: 1 if v > 40 else 0).getdata())
    right = sum(a.crop((w // 2, 0, w, h)).point(lambda v: 1 if v > 40 else 0).getdata())
    return right <= left


def load(pdir, kind):
    for ext in (".png", ".PNG", ".webp", ".jpg"):
        p = os.path.join(pdir, kind + ext)
        if os.path.exists(p):
            return trimmed(cut_out(Image.open(p)))
    return None


def build(pdir, template):
    """The sheet (1024 x 512) from the pictures in pdir, laid out like template (a head sheet)."""
    boxes = faces_in(template)
    pics = {k: load(pdir, k) for k in SPOTS}
    if pics["front"] is None:
        raise ValueError("%s needs at least front.png" % pdir)
    if pics["side"] is not None:
        x, y = SPOTS["side"]
        pics["side"] = match_side(pics["side"], template.crop((x, y, x + CELL, y + CELL)))
    sheet = Image.new("RGBA", (1024, 512), (0, 0, 0, 0))
    for k, (x, y) in SPOTS.items():
        img = pics[k] or (pics["front"] if k not in ("side", "back") else None)
        if img is None:              # no side / back: the look-alike's stays
            sheet.alpha_composite(template.crop((x, y, x + CELL, y + CELL)), (x, y))
            continue
        sheet.alpha_composite(place(img, boxes[k]), (x, y))
    if not small_faces(template):      # a fifth full-size face there: an expression
        box = template.crop((768, 256, 1024, 512)).split()[3].point(lambda v: 255 if v > 40 else 0).getbbox()
        img = pics.get("effort") or pics.get("shout") or pics["front"]
        sheet.alpha_composite(place(img, box or (28, 20, 228, 240)), (768, 256))
        return sheet
    for (x, y), (k, flip) in SMALL.items():
        src = sheet.crop((SPOTS[k][0], SPOTS[k][1], SPOTS[k][0] + CELL, SPOTS[k][1] + CELL))
        if flip:
            src = src.transpose(Image.FLIP_LEFT_RIGHT)
        sheet.alpha_composite(src.resize((128, 128), Image.LANCZOS), (x, y))
    return sheet


def portrait(front):
    """A 256 x 256 team-select portrait from the front cut-out (head, centred, a little low)."""
    img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    im = front.copy()
    im.thumbnail((200, 215), Image.LANCZOS)
    img.alpha_composite(im, ((256 - im.width) // 2, 256 - im.height - 8))
    return img


if __name__ == "__main__":
    import teampack as tp
    pdir, look = sys.argv[1], sys.argv[2]
    sheet = build(pdir, tp.BaseGame.picture(look))
    sheet.save(os.path.join(pdir, "head.png"))
    if not os.path.exists(os.path.join(pdir, "portrait.png")):
        portrait(load(pdir, "front")).save(os.path.join(pdir, "portrait.png"))
    print("wrote", os.path.join(pdir, "head.png"))
