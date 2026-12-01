"""Paint the USA Dream Team's team art over a spare team-art set (default: SSX, render asset 39).

usage: make_team_art.py GE_HUD_BIG.ast OUTDIR [SET]

Reads the set's textures and Miami's (for the plate shapes) from the archive, paints:
  SCORE_TEAM_<SET>_TEX    256x64   scoreboard name plate: "USA" on a navy plate
  <SET>_LOGO_TEX          128x32   small logo: "USA" with a red stripe
  TEAM_WINS_<SET>_TEX     1024x256 "USA WINS!" in red, white and blue
  INTRO_TEAM_BG_<SET>_DIF 512x256  the intro's LED panel: stars and stripes, "DREAM TEAM"
and writes them as PNGs to OUTDIR (install_team_art.py puts them in). The game art stays local.
"""
import os
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import textures  # noqa: E402

NAVY = (20, 40, 110, 255)
RED = (200, 20, 40, 255)
WHITE = (255, 255, 255, 255)
FONTS = r"C:\Windows\Fonts"


def font(name, size):
    return ImageFont.truetype(os.path.join(FONTS, name), size)


def get(ta, name):
    return ta.image(textures.find(ta, name)).convert("RGBA")


def centred_text(img, text, fnt, fill, stroke=0, stroke_fill=None, dy=0, shadow=None):
    d = ImageDraw.Draw(img)
    l, t, r, b = d.textbbox((0, 0), text, font=fnt, stroke_width=stroke)
    x = (img.width - (r - l)) // 2 - l
    y = (img.height - (b - t)) // 2 - t + dy
    if shadow:
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((x + 3, y + 4), text, font=fnt, fill=shadow, stroke_width=stroke, stroke_fill=shadow)
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(3)))
    d.text((x, y), text, font=fnt, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)


def plate(template, fill_top, fill_bottom):
    """A plate the shape of template's opaque area, with a vertical gradient and a white rim."""
    w, h = template.size
    a = template.split()[3]
    grad = Image.new("RGBA", (w, h))
    for y in range(h):
        k = y / max(1, h - 1)
        c = tuple(int(fill_top[i] * (1 - k) + fill_bottom[i] * k) for i in range(3)) + (255,)
        ImageDraw.Draw(grad).line([(0, y), (w, y)], fill=c)
    rim = a.filter(ImageFilter.MaxFilter(3))
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.paste(Image.new("RGBA", (w, h), (235, 235, 235, 255)), (0, 0), rim)
    inner = a.filter(ImageFilter.MinFilter(5))
    out.paste(grad, (0, 0), inner)
    return out


def score_plate(mia):
    img = plate(mia, (40, 70, 160), (10, 25, 80))
    centred_text(img, "USA", font("impact.ttf", 44), WHITE, stroke=2, stroke_fill=RED, dy=-1)
    return img


def small_logo(mia_logo):
    img = plate(mia_logo, (250, 250, 250), (215, 215, 225))
    d = ImageDraw.Draw(img)
    w, h = img.size
    d.rectangle([10, h - 9, w - 10, h - 7], fill=RED)
    centred_text(img, "USA", font("impact.ttf", 22), NAVY, dy=-2)
    return img


def wins(size):
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    big = font("ariblk.ttf", 84)
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    centred_text(layer, "USA", big, WHITE, stroke=5, stroke_fill=NAVY, dy=-48, shadow=(0, 0, 0, 200))
    centred_text(layer, "WINS!", big, RED, stroke=5, stroke_fill=WHITE, dy=48, shadow=(0, 0, 0, 200))
    img.alpha_composite(layer)
    return img


def led_panel(ssx_bg):
    """Stars and stripes seen through the original's LED dot pattern (its alpha and brightness)."""
    w, h = ssx_bg.size
    flag = Image.new("RGBA", (w, h), WHITE)
    d = ImageDraw.Draw(flag)
    stripe = h / 13
    for i in range(13):
        if i % 2 == 0:
            d.rectangle([0, int(i * stripe), w, int((i + 1) * stripe)], fill=RED)
    d.rectangle([0, 0, int(w * 0.4), int(stripe * 7)], fill=NAVY)
    for row in range(5):
        for col in range(6):
            cx, cy = int(w * 0.4 / 6 * (col + 0.5)), int(stripe * 7 / 5 * (row + 0.5))
            d.ellipse([cx - 4, cy - 4, cx + 4, cy + 4], fill=WHITE)
    # An LED grid like the original's (staggered round dots), and the original's alpha for the fade.
    lum = Image.new("L", (w, h), 25)
    dd = ImageDraw.Draw(lum)
    step = 7
    for j, y in enumerate(range(0, h + step, step)):
        for x in range(-step, w + step, step):
            cx = x + (step // 2 if j % 2 else 0)
            dd.ellipse([cx - 3, y - 3, cx + 3, y + 3], fill=255)
    shaded = ImageChops.multiply(flag.convert("RGB"), Image.merge("RGB", (lum, lum, lum)))
    out = Image.merge("RGBA", (*shaded.split(), ssx_bg.split()[3]))
    txt = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    centred_text(txt, "DREAM TEAM", font("ariblk.ttf", 44), WHITE, stroke=3, stroke_fill=NAVY, dy=0,
                 shadow=(0, 0, 0, 220))
    out.alpha_composite(txt)
    return out


def main():
    hud, outdir = sys.argv[1], sys.argv[2]
    s = (sys.argv[3] if len(sys.argv) > 3 else "SSX").upper()
    os.makedirs(outdir, exist_ok=True)
    ta = textures.TexArchive(hud)
    art = {
        f"SCORE_TEAM_{s}_TEX": score_plate(get(ta, "SCORE_TEAM_MIA_TEX")),
        f"{s}_LOGO_TEX": small_logo(get(ta, "MIA_LOGO_TEX")),
        f"TEAM_WINS_{s}_TEX": wins(get(ta, f"TEAM_WINS_{s}_TEX").size),
        f"INTRO_TEAM_BG_{s}_DIF": led_panel(get(ta, f"INTRO_TEAM_BG_{s}_DIF")),
    }
    for name, img in art.items():
        img.save(os.path.join(outdir, name + ".png"))
        print(name, img.size)


if __name__ == "__main__":
    main()
