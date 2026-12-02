"""Make a team's pictures - all the game shows for a team - from a logo, a name and two colours.

    python teamart.py OUT_DIR "City" "Name" SHORT "#PRIMARY" "#SECONDARY" [LOGO.png]

Writes PNGs named as a team pack's art (team.json "art"): the HUD's scoreboard plate, small logo,
"... WINS!", intro LED panel and intro logo, and the front end's twelve (fe_tmlg logo, fe_tmmu /
fe_tmsd / fe_tmmi logo sizes, fe_tmpn LED panel, fe_tmsi select tile, fe_tmbt button, fe_tmbr
banner, fe_tmcp card with the scrolling name, fe_tmsp shadow, fe_tmw1 / fe_tmwd name bars). The
shapes, frames and glows are taken from the base game's Miami Heat pictures; the logo is drawn
into them. Without a logo, a round badge with SHORT is drawn.

Also uniforms: jerseys(primary, secondary, wordmark) recolours the game's NBA JAM home / away
jerseys to the team's colours and letters the wordmark on the chest.
"""
import math
import os
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
FONTS = r"C:\Windows\Fonts"
WHITE = (255, 255, 255, 255)
NAVY = (20, 40, 110, 255)


def rgb(c):
    c = str(c).lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) + (255,)


def font(size, name="ariblk.ttf"):
    for f in (name, "ariblk.ttf", "impact.ttf", "arialbd.ttf"):
        p = os.path.join(FONTS, f)
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def fit_font(text, width, height, name="ariblk.ttf", stroke=0):
    size = max(8, int(height))
    d = ImageDraw.Draw(Image.new("L", (8, 8)))
    while size > 8:
        f = font(size, name)
        l, t, r, b = d.textbbox((0, 0), text, font=f, stroke_width=stroke)
        if r - l <= width and b - t <= height:
            return f
        size -= max(1, size // 14)
    return font(8, name)


def text_layer(size, text, box, fill, stroke=0, stroke_fill=None, name="ariblk.ttf", glow=None, italic=0.0):
    """Text centred in box (x0, y0, x1, y1) on a transparent layer."""
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    x0, y0, x1, y1 = box
    f = fit_font(text, x1 - x0, y1 - y0, name, stroke)
    d = ImageDraw.Draw(img)
    l, t, r, b = d.textbbox((0, 0), text, font=f, stroke_width=stroke)
    x, y = x0 + (x1 - x0 - (r - l)) // 2 - l, y0 + (y1 - y0 - (b - t)) // 2 - t
    if glow:
        g = Image.new("RGBA", size, (0, 0, 0, 0))
        ImageDraw.Draw(g).text((x, y), text, font=f, fill=glow, stroke_width=stroke + 3, stroke_fill=glow)
        img.alpha_composite(g.filter(ImageFilter.GaussianBlur(max(2, (y1 - y0) // 8))))
    d.text((x, y), text, font=f, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
    if italic:
        w, h = size
        img = img.transform(size, Image.AFFINE, (1, italic, -italic * h / 2, 0, 1, 0), resample=Image.BICUBIC)
    return img


def fit(img, w, h, scale=1.0):
    """img scaled to fit (w, h) * scale, centred on a transparent (w, h)."""
    im = img.copy()
    im.thumbnail((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.alpha_composite(im, ((w - im.width) // 2, (h - im.height) // 2))
    return out


def badge(short, primary, secondary, size=512):
    """A round badge: primary disc, secondary ring, SHORT in white - for a team with no logo."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    m = size // 16
    d.ellipse([m, m, size - m, size - m], fill=secondary)
    d.ellipse([m * 2, m * 2, size - m * 2, size - m * 2], fill=primary)
    for k in range(3):     # basketball seams
        a = size // 2
        d.arc([m * 2, m * 2, size - m * 2, size - m * 2], 0, 360, fill=(0, 0, 0, 60), width=2)
    d.line([(m * 2, size // 2), (size - m * 2, size // 2)], fill=(0, 0, 0, 70), width=size // 90)
    d.line([(size // 2, m * 2), (size // 2, size - m * 2)], fill=(0, 0, 0, 70), width=size // 90)
    img.alpha_composite(text_layer((size, size), short, (m * 3, size // 3, size - m * 3, size * 2 // 3), WHITE,
                                   stroke=size // 60, stroke_fill=(0, 0, 0, 255)))
    return img


def emblem(logo, wordmark, size=(512, 512)):
    """The logo with the wordmark under it (like the game's team logos)."""
    w, h = size
    out = Image.new("RGBA", size, (0, 0, 0, 0))
    out.alpha_composite(fit(logo, w, int(h * 0.68), 0.95), (0, 0))
    out.alpha_composite(text_layer((w, h - int(h * 0.68)), wordmark.upper(), (w // 10, 0, w - w // 10, int(h * 0.3)),
                                   WHITE, stroke=max(2, h // 90), stroke_fill=(0, 0, 0, 255),
                                   glow=(255, 255, 255, 140), italic=0.15), (0, int(h * 0.68)))
    return out


def led(img, base_colour, size, alpha_from=None, dot=7):
    """img seen on an LED wall of base_colour (dots), with alpha_from's alpha (soft edges)."""
    w, h = size
    bg = Image.new("RGBA", size, base_colour)
    bg.alpha_composite(fit(img, w, h, 0.95))
    lum = Image.new("L", size, 40)
    dd = ImageDraw.Draw(lum)
    for j, y in enumerate(range(0, h + dot, dot)):
        for x in range(-dot, w + dot, dot):
            cx = x + (dot // 2 if j % 2 else 0)
            dd.ellipse([cx - dot // 2 + 1, y - dot // 2 + 1, cx + dot // 2 - 1, y + dot // 2 - 1], fill=255)
    rgb_ = ImageChops.multiply(bg.convert("RGB"), Image.merge("RGB", (lum, lum, lum)))
    a = alpha_from.split()[3].resize(size) if alpha_from is not None else Image.new("L", size, 255)
    return Image.merge("RGBA", (*rgb_.split(), a))


def framed(template, inside, keep_edge=4):
    """inside drawn within template's shape (its alpha), the template's own rim kept."""
    t = template.convert("RGBA")
    a = t.split()[3]
    inner = a.point(lambda v: 255 if v > 200 else 0).filter(ImageFilter.MinFilter(keep_edge * 2 + 1))
    out = t.copy()
    body = inside.resize(t.size)
    out.paste(body, (0, 0), ImageChops.multiply(inner, body.split()[3]))
    # the template's gloss (bright highlights in its top third) back on top, faintly - not its
    # lettering or logo, lower down
    gl = t.convert("L").point(lambda v: max(0, v - 170) * 2)
    top = Image.new("L", t.size, 0)
    ImageDraw.Draw(top).rectangle([0, 0, t.size[0], t.size[1] // 3], fill=255)
    gl = ImageChops.multiply(gl, top.filter(ImageFilter.GaussianBlur(max(1, t.size[1] // 12))))
    out.alpha_composite(Image.merge("RGBA", (*Image.new("RGB", t.size, (255, 255, 255)).split(),
                                             ImageChops.multiply(gl.point(lambda v: v // 3), inner))))
    return out


def gradient(size, top, bottom):
    w, h = size
    g = Image.new("RGBA", size)
    d = ImageDraw.Draw(g)
    for y in range(h):
        k = y / max(1, h - 1)
        d.line([(0, y), (w, y)], fill=tuple(int(top[i] * (1 - k) + bottom[i] * k) for i in range(3)) + (255,))
    return g


def dark(c, k):
    return tuple(int(v * k) for v in c[:3]) + (255,)


def templates():
    """The base game's Miami Heat pictures, as shapes: {art name: picture}."""
    import teampack as tp
    f = tp.BaseGame.faces()
    out = {"fe_" + k: v for k, v in f.team_pictures(14).items()}
    for word, pattern in tp.ART.items():
        img = f.name_picture(pattern.format(S="MIA").lower())
        if img is not None:
            out[word] = img
    return out


def make(city, name, short, primary, secondary, logo=None):
    """{art name: picture} for a team pack."""
    p, s = rgb(primary), rgb(secondary)
    logo = logo.convert("RGBA") if logo is not None else badge(short, p, s)
    words = ("%s %s" % (city, name)).strip()
    t = templates()
    out = {}
    em = emblem(logo, name or city)
    # front end
    out["fe_tmlg"] = fit(em, 256, 256, 0.92)
    mu = Image.new("RGBA", (1024, 512), (0, 0, 0, 0))
    mu.alpha_composite(fit(em, 512, 512, 0.9), (256, 0))
    out["fe_tmmu"] = mu
    sd = fit(em, 256, 256, 0.9)
    sd = Image.merge("RGBA", (*ImageChops.multiply(sd.convert("RGB"), Image.new("RGB", sd.size, (150, 150, 150))).split(),
                              sd.split()[3]))
    out["fe_tmsd"] = sd
    out["fe_tmmi"] = fit(em, 256, 256, 0.55)
    out["fe_tmpn"] = led(em, dark(p, 0.85), (512, 256), t.get("fe_tmpn"))
    tile = gradient((128, 128), dark(p, 0.9), dark(p, 0.25))
    tile.alpha_composite(fit(logo, 128, 128, 0.85))
    out["fe_tmsi"] = framed(t["fe_tmsi"], tile) if "fe_tmsi" in t else tile
    bt = gradient((256, 128), dark(p, 0.8), dark(p, 0.2))
    bt.alpha_composite(fit(logo, 256, 128, 1.1))
    out["fe_tmbt"] = framed(t["fe_tmbt"], bt) if "fe_tmbt" in t else bt
    br = gradient((256, 64), (25, 25, 25), (0, 0, 0))
    br.alpha_composite(fit(logo, 120, 64, 0.95), (28, 0))
    out["fe_tmbr"] = framed(t["fe_tmbr"], br) if "fe_tmbr" in t else br
    cp = gradient((1024, 512), (35, 35, 38), (5, 5, 8))
    big = fit(logo, 1024, 900, 1.0).crop((0, 120, 1024, 632))
    big = Image.merge("RGBA", (*big.split()[:3], big.split()[3].point(lambda v: v * 3 // 4)))
    cp.alpha_composite(big)
    tick = Image.new("RGBA", (1024, 512), (0, 0, 0, 0))
    td = ImageDraw.Draw(tick)
    f = font(30, "arialbd.ttf")
    unit = words.upper() + "   "
    uw = td.textbbox((0, 0), unit, font=f)[2]
    x = -uw // 2
    while x < 1024:
        td.text((x, 398), unit, font=f, fill=(*s[:3], 170))
        x += uw
    keep = Image.new("L", (1024, 512), 255)
    ImageDraw.Draw(keep).rectangle([300, 380, 724, 446], fill=0)
    tick.putalpha(ImageChops.multiply(tick.split()[3], keep.filter(ImageFilter.GaussianBlur(12))))
    cp.alpha_composite(tick)
    cp.alpha_composite(text_layer((1024, 512), words.upper(), (330, 392, 694, 434), WHITE, name="arialbd.ttf",
                                  glow=(*p[:3], 255)))
    out["fe_tmcp"] = framed(t["fe_tmcp"], cp) if "fe_tmcp" in t else cp
    sp = fit(logo, 256, 256, 1.0).crop((0, 0, 256, 128))
    out["fe_tmsp"] = Image.merge("RGBA", (*sp.split()[:3], sp.split()[3].point(lambda v: v // 4)))
    for key, size, text in (("fe_tmw1", (256, 64), (name or city)), ("fe_tmwd", (512, 64), words)):
        bar = gradient(size, (0, 0, 0), dark(p, 0.7))
        bar.alpha_composite(text_layer(size, text.upper(), (size[0] // 10, size[1] // 4, size[0] - size[0] // 10,
                                                            size[1] - 6), WHITE, name="arialbd.ttf",
                                       glow=(*p[:3], 255)))
        out[key] = framed(t[key], bar) if key in t else bar
    # HUD (the match): scoreboard plate, small logo, "... WINS!", intro LED panel and logo
    plate = gradient((256, 64), dark(p, 1.0), dark(p, 0.45))
    plate.alpha_composite(text_layer((256, 64), short.upper(), (40, 8, 216, 56), WHITE, stroke=2,
                                     stroke_fill=s))
    out["scoreboard"] = framed(t["scoreboard"], plate, 2) if "scoreboard" in t else plate
    small = gradient((128, 32), (250, 250, 250), (215, 215, 225))
    small.alpha_composite(text_layer((128, 32), short.upper(), (14, 3, 114, 27), p))
    out["logo"] = framed(t["logo"], small, 1) if "logo" in t else small
    wins = Image.new("RGBA", (1024, 256), (0, 0, 0, 0))
    wins.alpha_composite(text_layer((1024, 256), (name or city).upper(), (60, 10, 964, 120), WHITE, stroke=5,
                                    stroke_fill=p, glow=(0, 0, 0, 200)))
    wins.alpha_composite(text_layer((1024, 256), "WINS!", (200, 130, 824, 246), s, stroke=5, stroke_fill=WHITE,
                                    glow=(0, 0, 0, 200)))
    out["wins"] = wins
    out["intro_panel"] = led(em, dark(p, 0.85), (512, 256), t.get("intro_panel"))
    out["intro_logo"] = fit(em, 512, 512, 0.9)
    return out


# ------------------------------------------------------------------------------------ uniforms
def jerseys(primary, secondary, wordmark):
    """(home, away) jersey pictures: the game's NBA JAM jerseys recoloured to the team's colours
    (home: white with primary trim; away: primary with secondary trim), the chest logo covered
    and the wordmark lettered on."""
    import numpy as np
    import teampack as tp
    p, s = np.array(rgb(primary)[:3], float), np.array(rgb(secondary)[:3], float)
    out = []
    for name, body, trim, letters, outline in (("jam_current_home_cm", None, p, p, s),
                                               ("jam_current_away_cm", p, s, (255, 255, 255), s)):
        src = tp.BaseGame.picture(name).convert("RGBA")
        a = np.asarray(src, float)
        rgb_, al = a[..., :3], a[..., 3:]
        mx, mn = rgb_.max(-1), rgb_.min(-1)
        sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1), 0)
        lum = rgb_.mean(-1)
        coloured = sat > 0.35                      # the jersey's blue (home trim / away body)
        light = (sat <= 0.35) & (lum > 150)        # its white (home body / away trim)
        out_rgb = rgb_.copy()
        ref_c = lum[coloured].mean() if coloured.any() else 100
        ref_l = lum[light].mean() if light.any() else 220
        if body is None:      # home: white body stays, blue trim -> primary
            out_rgb[coloured] = np.clip(trim * (lum[coloured] / ref_c)[:, None], 0, 255)
        else:                 # away: blue body -> primary, white trim -> secondary
            out_rgb[coloured] = np.clip(body * (lum[coloured] / ref_c)[:, None] * 0.9, 0, 255)
            out_rgb[light] = np.clip(trim * (lum[light] / ref_l)[:, None], 0, 255)
        img = Image.fromarray(np.concatenate([out_rgb, al], -1).astype(np.uint8), "RGBA")
        img = _chest(img, wordmark, tuple(int(v) for v in letters) + (255,), tuple(int(v) for v in outline) + (255,))
        out.append(img)
    return tuple(out)


LOGO_BOX = (56, 306, 216, 456)     # the NBA JAM logo on the jerseys' chest (512 x 512)
CLEAN_BOX = (56, 457, 216, 484)    # plain fabric just under it


def _chest(img, wordmark, fill, outline):
    import numpy as np
    img = img.copy()
    x0, y0, x1, y1 = LOGO_BOX
    patch = img.crop(CLEAN_BOX)
    fillp = Image.new("RGBA", (x1 - x0, y1 - y0))
    for y in range(0, y1 - y0, patch.height):
        fillp.paste(patch if (y // patch.height) % 2 == 0 else patch.transpose(Image.FLIP_TOP_BOTTOM), (0, y))
    mask = Image.new("L", fillp.size, 0)
    ImageDraw.Draw(mask).rectangle([4, 4, fillp.width - 5, fillp.height - 5], fill=255)
    img.paste(fillp, (x0, y0), mask.filter(ImageFilter.GaussianBlur(3)))
    layer = text_layer(img.size, wordmark.upper(), (64, 340, 212, 404), fill, stroke=4, stroke_fill=outline)
    lum = np.asarray(img.convert("L"), np.float32)
    avg = np.asarray(img.convert("L").filter(ImageFilter.GaussianBlur(10)), np.float32) + 1
    fold = np.clip(lum / avg, 0.8, 1.1)
    px = np.asarray(layer, np.float32)
    px[..., :3] = np.clip(px[..., :3] * fold[..., None], 0, 255)
    img.alpha_composite(Image.fromarray(px.astype(np.uint8), "RGBA"))
    return img


if __name__ == "__main__":
    out, city, name, short, pri, sec = sys.argv[1:7]
    logo = Image.open(sys.argv[7]) if len(sys.argv) > 7 else None
    os.makedirs(out, exist_ok=True)
    for k, img in make(city, name, short, pri, sec, logo).items():
        img.save(os.path.join(out, k + ".png"))
    h, a = jerseys(pri, sec, short)
    h.save(os.path.join(out, "home_jersey.png"))
    a.save(os.path.join(out, "away_jersey.png"))
    print("wrote", out)
