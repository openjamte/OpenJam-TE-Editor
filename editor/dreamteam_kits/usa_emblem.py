"""The Dream Team's emblem: a stars-and-stripes shield over a basketball (512 x 512, transparent).

usage: usa_emblem.py OUT.png   (teamart.py makes all the team's pictures from it)
"""
import math
import sys

from PIL import Image, ImageDraw, ImageFilter

NAVY = (20, 40, 110, 255)
RED = (196, 24, 44, 255)
WHITE = (255, 255, 255, 255)
ORANGE = (226, 110, 30, 255)


def star(d, cx, cy, r, fill):
    pts = []
    for i in range(10):
        rr = r if i % 2 == 0 else r * 0.42
        a = -math.pi / 2 + i * math.pi / 5
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, fill=fill)


def emblem(size=512):
    s = size
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # the ball behind
    c, r = (s * 0.5, s * 0.42), s * 0.40
    d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=ORANGE, outline=(40, 20, 5, 255), width=s // 64)
    for box, a0, a1 in (([c[0] - r * 1.6, c[1] - r, c[0] + r * 0.2, c[1] + r], -60, 60),
                        ([c[0] - r * 0.2, c[1] - r, c[0] + r * 1.6, c[1] + r], 120, 240)):
        d.arc(box, a0, a1, fill=(40, 20, 5, 255), width=s // 80)
    d.line([(c[0] - r, c[1]), (c[0] + r, c[1])], fill=(40, 20, 5, 255), width=s // 80)
    # the shield
    w, top, bot = s * 0.56, s * 0.18, s * 0.9
    x0, x1 = (s - w) / 2, (s + w) / 2
    shape = [(x0, top), (x1, top), (x1, s * 0.55), (s / 2, bot), (x0, s * 0.55)]
    sh = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    stripes = 7
    for i in range(stripes):
        xa = x0 + i * w / stripes
        sd.rectangle([xa, top, xa + w / stripes, bot], fill=RED if i % 2 == 0 else WHITE)
    sd.rectangle([x0, top, x1, top + s * 0.16], fill=NAVY)
    for k in range(5):
        star(sd, x0 + w * (k + 0.5) / 5, top + s * 0.08, s * 0.028, WHITE)
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).polygon(shape, fill=255)
    shadow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).polygon([(x + s * 0.012, y + s * 0.016) for x, y in shape], fill=(0, 0, 0, 150))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(s // 80)))
    rim = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(rim).polygon(shape, fill=WHITE)
    rim_mask = mask.filter(ImageFilter.MaxFilter(s // 40 | 1))
    img.paste(Image.new("RGBA", (s, s), (235, 235, 240, 255)), (0, 0), rim_mask)
    img.paste(Image.new("RGBA", (s, s), NAVY), (0, 0), mask.filter(ImageFilter.MaxFilter(s // 80 | 1)))
    img.paste(sh, (0, 0), mask)
    # gloss
    gl = Image.new("L", (s, s), 0)
    ImageDraw.Draw(gl).ellipse([x0 - w * 0.3, top - s * 0.25, x1 + w * 0.1, s * 0.45], fill=70)
    img.paste(Image.new("RGBA", (s, s), WHITE), (0, 0), ImageChops_multiply(gl, mask))
    return img


def ImageChops_multiply(a, b):
    from PIL import ImageChops
    return ImageChops.multiply(a, b)


if __name__ == "__main__":
    emblem().save(sys.argv[1])
