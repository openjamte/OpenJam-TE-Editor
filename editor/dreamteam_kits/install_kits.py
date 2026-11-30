"""Put the USA kits into the Dream Team mod: the kit pictures over MING_HOME/AWAY_JERSEY_CM (unused
by any pack) in the mod's own ge_player_big.ast, and the Dream Team players' packs pointed at them in
the mod's own attribdb_big.ast. Both files are written new and swapped in, so the hard links the mod
shares with the Legends mod are broken, not written through. Backups are hard links to the
untouched originals (no extra disk)."""
import os, sys
sys.path.insert(0, r"C:\Users\you\projects\nbajam-ofe-tools\editor")
from PIL import Image
import player_editor as pe
import textures

HERE = os.path.dirname(os.path.abspath(__file__))
MOD = os.path.join(pe.GAME, "mods", "usa-dream-team-1992")
BIGS = os.path.join(MOD, "data", "xenon", "bigs")
PLAYER_AST = os.path.join(BIGS, "ge_player_big.ast")
ATTRIB_AST = os.path.join(BIGS, "attribdb_big.ast")
KITS = {"MING_HOME_JERSEY_CM": "USA_HOME.png", "MING_AWAY_JERSEY_CM": "USA_AWAY.png"}

for p in (PLAYER_AST, ATTRIB_AST):
    if not os.path.exists(p + ".original"):
        os.link(p, p + ".original")          # the untouched file, kept by a second name

# 1. the pictures
ta = textures.TexArchive(PLAYER_AST)
idx = {e["name"]: e["index"] for e in ta.a.entries}
for tex, png in KITS.items():
    ta.replace(idx[tex], Image.open(os.path.join(HERE, png)).convert("RGBA"))
links_before = os.stat(PLAYER_AST).st_nlink
ta.save()   # writes .new, checks it, os.replace
print("kits written; player archive now its own file:", os.stat(PLAYER_AST).st_nlink == 1, "(had %d links)" % links_before)

# 2. the packs of the Dream Team players (team 31)
r = pe.Roster(MOD)
keys = sorted({str(r.p.get(x, "AttribKey")).strip().lower() for x in r.p.t.rows()
               if not r.p.get(x, "Deleted") and r.p.get(x, "TeamId") == 31})
m = pe.Model(ATTRIB_AST)
done = []
for k in keys:
    for _pk, lay in m.packs(k):
        now = m.pack_get(lay, "Jersey").lower()
        kind = "away" if "away" in now else "home"
        m.pack_set(lay, "Jersey", "ming_%s_jersey_cm" % kind)
        done.append("%s %s->%s" % (k, now, "ming_%s_jersey_cm" % kind))
m.save()
print("packs set:", len(done))
for d in done: print("  ", d)
print("attrib now its own file:", os.stat(ATTRIB_AST).st_nlink == 1)
