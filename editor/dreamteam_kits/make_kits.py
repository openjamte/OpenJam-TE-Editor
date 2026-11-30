"""USA Dream Team kits (home: white, away: navy) from the Celtics legend home kit: its green trim
recoloured, CELTICS erased, USA lettered, the cloth's own shading kept. Writes USA_HOME.png and
USA_AWAY.png (512 x 512 RGBA) beside this script."""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))  # PNGs are written / read here (not committed)
src = np.asarray(Image.open(os.path.join(HERE, "BOS_LEGEND_HOME_CM.png")).convert("RGBA")).astype(np.float32)
rgb, alpha = src[..., :3], src[..., 3:]
r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]

NAVY = np.array([16, 32, 78], np.float32)
RED = np.array([200, 20, 46], np.float32)
WHITE = np.array([246, 246, 246], np.float32)

green = (g > r + 18) & (g > b + 4)                       # trim and lettering
lum = rgb.mean(axis=2)
# the lettering: green inside the chest box
H, W = lum.shape
yy, xx = np.mgrid[0:H, 0:W]
letters_box = (xx >= 70) & (xx <= 205) & (yy >= 300) & (yy <= 378)
letters = letters_box & ((green) | (lum < 200))
trim = green & ~letters_box


def blur(a, radius):
    """Box blur, three passes (close to a Gaussian), edges clamped."""
    k = 2 * radius + 1
    for _ in range(3):
        for axis in (0, 1):
            pad = [(0, 0)] * a.ndim
            pad[axis] = (radius, radius)
            p = np.pad(a, pad, mode="edge")
            c = np.cumsum(p, axis=axis, dtype=np.float64)
            c = np.insert(c, 0, 0, axis=axis)
            a = (np.take(c, range(k, c.shape[axis]), axis=axis) - np.take(c, range(0, c.shape[axis] - k), axis=axis)) / k
    return a.astype(np.float32)


def fill_from_around(img, mask, radius=6):
    """Masked pixels from the blur of the unmasked ones around them (normalised convolution)."""
    keep = (~mask).astype(np.float32)
    den = blur(keep, radius)
    out = img.copy()
    for c in range(img.shape[2]):
        est = blur(img[..., c] * keep, radius) / np.maximum(den, 1e-3)
        out[..., c] = np.where(mask, est, img[..., c])
    return out


# the cloth with the lettering (and a rim round it) taken out
grow = np.asarray(Image.fromarray((letters * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))) > 0
cloth = fill_from_around(rgb, grow)
shade = np.clip(cloth.mean(axis=2, keepdims=True) / 235.0, 0.35, 1.08)   # the folds, 1 = flat white

# trim shading: the trim's own lightness relative to its average
tl = lum[trim].mean() if trim.any() else 100.0
trim_shade = np.clip(lum[..., None] / tl, 0.4, 1.6)

# the shorts' side stripes (right half, the long vertical green bands): alternate navy / red rows
stripe_red = trim & (xx > 270) & ((yy // 12) % 3 == 1)


def lettering(mask_size, text, fill, outline, font_px):
    for f in ("ariblk.ttf", "impact.ttf", "arialbd.ttf"):
        try:
            font = ImageFont.truetype(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", f), font_px)
            break
        except OSError:
            continue
    im = Image.new("RGBA", mask_size, (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    box = d.textbbox((0, 0), text, font=font, stroke_width=4)
    w, h = box[2] - box[0], box[3] - box[1]
    cx, cy = 138, 340                                    # the chest, where CELTICS was
    d.text((cx - w / 2 - box[0], cy - h / 2 - box[1]), text, font=font, fill=tuple(fill) + (255,),
           stroke_width=4, stroke_fill=tuple(outline) + (255,))
    return np.asarray(im).astype(np.float32)


def build(body, trim_a, trim_b, letter_fill, letter_outline):
    out = body[None, None, :] * shade                     # the cloth in the body colour
    tcol = np.where(stripe_red[..., None], trim_b, trim_a)
    out = np.where(trim[..., None], tcol * trim_shade * 0.85, out)
    lt = lettering((W, H), "USA", letter_fill.astype(int), letter_outline.astype(int), 64)
    a = lt[..., 3:] / 255.0
    out = out * (1 - a) + lt[..., :3] * np.clip(shade, 0.6, 1.05) * a
    # leave the NBA logo and the dark (inside) areas as they were
    keep = (lum < 60) & ~trim & ~grow
    out = np.where(keep[..., None], rgb, out)
    return Image.fromarray(np.concatenate([np.clip(out, 0, 255), alpha], axis=2).astype(np.uint8), "RGBA")


build(WHITE, NAVY, RED, RED, NAVY).save(os.path.join(HERE, "USA_HOME.png"))
build(NAVY, WHITE, RED, WHITE, RED).save(os.path.join(HERE, "USA_AWAY.png"))
for n in ("USA_HOME", "USA_AWAY"):
    im = Image.open(os.path.join(HERE, n + ".png"))
    bg = Image.new("RGBA", im.size, (255, 0, 255, 255)); bg.alpha_composite(im)
    bg.convert("RGB").save(os.path.join(HERE, n + "_view.png"))
print("ok")
