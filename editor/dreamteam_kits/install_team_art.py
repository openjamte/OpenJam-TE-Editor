"""Install the Dream Team's team art (make_team_art.py) into the usa-dream-team-1992 mod.

usage: install_team_art.py GAME_ROOT ART_DIR [RENDER_ID] [TEAM_ID]

- the PNGs in ART_DIR replace the same-named textures in the mod's data/xenon/bigs/ge_hud_big.ast
  (written new and swapped in, so the base game's and the other mods' hard-linked copies are
  untouched; the first time, the original is kept as ge_hud_big.ast.original);
- the team (default 31) gets RenderAssetID = RENDER_ID (default 39, the SSX promo set, which no team
  in this mod uses) - the scoreboard and intro art follow RenderAssetID - in the mod's database and
  in its progress saves, which keep their own copy of the team table (and the game reads theirs).
"""
import glob
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import savefile  # noqa: E402
import textures  # noqa: E402
from tdb import DB  # noqa: E402

MOD = "usa-dream-team-1992"


def set_render(table, team_id, render_id):
    for r in range(table.count):
        if table.get(r, table.longnames["ID"]) == team_id:
            table.set(r, table.longnames["RenderAssetID"], render_id)


def main():
    game, art = sys.argv[1], sys.argv[2]
    render_id = int(sys.argv[3]) if len(sys.argv) > 3 else 39
    team_id = int(sys.argv[4]) if len(sys.argv) > 4 else 31
    root = os.path.join(game, "mods", MOD)

    hud = os.path.join(root, "data", "xenon", "bigs", "ge_hud_big.ast")
    if not os.path.exists(hud + ".original"):
        os.link(hud, hud + ".original")
    ta = textures.TexArchive(hud + ".original")
    for png in sorted(glob.glob(os.path.join(art, "*.png"))):
        name = os.path.splitext(os.path.basename(png))[0]
        try:
            idx = textures.find(ta, name)
        except SystemExit:
            continue
        from PIL import Image
        ta.replace(idx, Image.open(png).convert("RGBA"))
        print("texture", name)
    ta.save(hud + ".new_art")
    os.replace(hud + ".new_art", hud)

    dbdir = os.path.join(root, "data", "xenon", "database")
    meta = os.path.join(dbdir, "bounce-meta.xml")
    db_path = os.path.join(dbdir, "bounce.db")
    if not os.path.exists(db_path + ".before-team-art"):
        shutil.copy2(db_path, db_path + ".before-team-art")
    db = DB(db_path, meta)
    set_render(db.tables["team"], team_id, render_id)
    db.fix_crcs()
    db.save(db_path + ".tmp")
    os.replace(db_path + ".tmp", db_path)
    print("database: team %d RenderAssetID %d" % (team_id, render_id))

    for p in savefile.find_saves(game, MOD):
        ps = savefile.ProgressSave(p, meta)
        set_render(ps.db.tables["team"], team_id, render_id)
        if ps.dirty():
            ps.save(os.path.join(HERE, "..", "..", "save_backups", MOD))
            print("save:", os.path.basename(p))


if __name__ == "__main__":
    main()
