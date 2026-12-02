"""Paint a player's in-match name picture (512 x 128, like the game's <model>_NAME_TEX): his last
name in chrome italic capitals with a black outline."""
import os

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

FONTS = r"C:\Windows\Fonts"


def _font(size):
    for f in ("impact.ttf", "ariblk.ttf", "arialbd.ttf"):
        p = os.path.join(FONTS, f)
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def paint(text, size=(512, 128)):
    text = text.upper()
    w, h = size
    big = Image.new("L", (w * 2, h), 0)
    fs = int(h * 0.55)
    sw = max(1, h // 21)
    while True:
        f = _font(fs)
        l, t, r, b = ImageDraw.Draw(big).textbbox((0, 0), text, font=f, stroke_width=sw)
        if r - l <= w - w // 12 or fs <= 8:
            break
        fs -= max(1, fs // 16)
    mask = Image.new("L", (w, h), 0)
    x, y = (w - (r - l)) // 2 - l, (h - (b - t)) // 2 - t
    ImageDraw.Draw(mask).text((x, y), text, font=f, fill=255)
    outline = Image.new("L", (w, h), 0)
    ImageDraw.Draw(outline).text((x, y), text, font=f, fill=255, stroke_width=sw, stroke_fill=255)
    # chrome: a vertical gradient, light - dark band - light, on the letters
    grad = Image.new("L", (1, h))
    for yy in range(h):
        k = (yy - (y + t)) / max(1, (b - t))
        v = 250 if k < 0.45 else 110 + int(120 * min(1, (k - 0.45) / 0.55)) if k < 1 else 230
        if 0.42 <= k < 0.5:
            v = 140
        grad.putpixel((0, yy), max(0, min(255, v)))
    grad = grad.resize((w, h))
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    img.paste(Image.new("RGBA", (w, h), (0, 0, 0, 255)), (0, 0), outline)
    chrome = Image.merge("RGBA", (grad, grad, ImageChops.add(grad, Image.new("L", (w, h), 8)), mask))
    img.alpha_composite(chrome)
    # italic, as the game's are
    img = img.transform((w, h), Image.AFFINE, (1, 0.22, -0.22 * h / 2, 0, 1, 0), resample=Image.BICUBIC)
    return img


if __name__ == "__main__":
    import sys
    paint(sys.argv[1]).save(sys.argv[2])
