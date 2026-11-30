"""Save kit textures from the Dream Team mod's archive as PNGs (magenta where transparent)."""
import io, os, sys
sys.path.insert(0, r"C:\Users\you\projects\nbajam-ofe-tools\editor")
from bgfa import Archive
import xpr2
from PIL import Image
M = r"C:\Users\you\Games\OpenJam\app\OpenJam-v1.2.1-win64\mods\usa-dream-team-1992\data\xenon\bigs\ge_player_big.ast"
OUT = os.path.dirname(os.path.abspath(__file__))
a = Archive(M)
by = {e["name"]: e for e in a.entries}
for n in sys.argv[1:]:
    im = Image.open(io.BytesIO(xpr2.to_dds(a.read(by[n])))).convert("RGBA")
    im.save(os.path.join(OUT, n + ".png"))
    bg = Image.new("RGBA", im.size, (255, 0, 255, 255))
    bg.alpha_composite(im)
    bg.convert("RGB").save(os.path.join(OUT, n + "_view.png"))
    print(n, im.size)
