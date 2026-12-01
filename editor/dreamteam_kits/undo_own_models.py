"""Undo own_models.py: the Dream Team rows back on their old models (the game names a player's
face/body pictures after the model, so the spare models showed other players), the attrib back to
the untouched file plus the USA kit on those models' packs (what install_kits.py did)."""
import os, shutil, sys
sys.path.insert(0, r"C:\Users\you\projects\nbajam-ofe-tools\editor")
import player_editor as pe

MOD = os.path.join(pe.GAME, "mods", "usa-dream-team-1992")
ATTRIB = os.path.join(MOD, "data", "xenon", "bigs", "attribdb_big.ast")
OLD = {  # LastName: (AttribKey, ReflectionKey) before own_models.py
    "Bird": ("larry_bird", "larry_bird_r"), "Pippen": ("scottie_pippen_fcp", "mehmet_okur_r"),
    "Mullin": ("chris_mullin", "chris_mullin_r"), "Johnson": ("magic_johnson", "magic_johnson_r"),
    "Ewing": ("amare_stoudemire", "amare_stoudemire_r"), "Drexler": ("john_stockton_dd", "john_stockton_r"),
    "Robinson": ("tj_ford", "tj_ford_r"), "Malone": ("young_shaq", "young_shaq_r"),
    "Stockton": ("scott_skiles", "scott_skiles_r"), "Jordan": ("lamarcus_aldridge", "lamarcus_aldridge_r"),
    "Barkley": ("young_vince", "young_vince_r"),
}

r = pe.Roster(MOD)
team = [x for x in r.p.t.rows() if not r.p.get(x, "Deleted") and r.p.get(x, "TeamId") == 31]
assert len(team) == 11, len(team)
for x in team:
    k, rk = OLD[r.p.get(x, "LastName")]
    r.p.set(x, "AttribKey", k)
    r.p.set(x, "ReflectionKey", rk)
r.save()

# the attrib: a fresh copy of the untouched file (a copy, so the .original link isn't written through)
shutil.copyfile(ATTRIB + ".original", ATTRIB + ".fresh")
os.replace(ATTRIB + ".fresh", ATTRIB)
m = pe.Model(ATTRIB)
for k, _rk in OLD.values():
    for _pk, lay in m.packs(k):
        kind = "away" if "away" in m.pack_get(lay, "Jersey").lower() else "home"
        m.pack_set(lay, "Jersey", "ming_%s_jersey_cm" % kind)
m.save()
print("undone; attrib own file:", os.stat(ATTRIB).st_nlink == 1)
