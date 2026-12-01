"""Write the index OpenJam's live player swap reads: who plays for whom, and their textures.

    python swap_index.py GAME_ROOT        (writes GAME_ROOT/player_swap_index.txt)

Also GAME_ROOT/player_swap_textures.txt: for every texture named in the index, how to recognise
it in the game's memory, where the pictures sit with their headers gone and the pixels on a
4 KB page of their own:
    name  pixel-bytes  shape  offset-1  32-bytes-there(hex)  offset-2  32-bytes-there(hex)
(shape = the descriptor's (width-1) | (height-1) << 13; the samples are 32-byte stretches with some
variety in them, from about half and a quarter of the way in).

One line per player (tab-separated):
    id  team  first  last  attrib-key  name-texture  packs  ratings  scaled-height
    speech,hotspot,archetype,handedness(char code),weight,jersey number  dunk;shot;loco packages
    body-geometry
where packs is `head,body,shoes,jersey` for each of the player's uniforms, joined with `;`. Texture
names are as in data/xenon/bigs/ge_player_big.ast (and the name texture in ge_hud_big.ast),
upper case; ratings are the ten 1-10 ratings in the editor's order (speed, 3pt, 2pt, dunk,
pass, dribble, steal, block, strength, clutch), which the match keeps as rating / 10. OpenJam finds the on-court player's textures in memory and writes the
replacement's over them, so only these names are needed - it reads the pictures itself.
"""
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import player_editor as pe  # noqa: E402
from bgfa import Archive  # noqa: E402


def build(root, log=print):
    attrib = os.path.join(root, "data", "xenon", "bigs", "attribdb_big.ast")
    # A roster update (rend_roster_update_big.ast beside data\) carries its own ATTRIBDB, and the
    # game builds players from that one: read it when it's there.
    update = os.path.join(root, "rend_roster_update_big.ast")
    tmp_dir = None
    if os.path.exists(update):
        ua = Archive(update)
        inner = [e for e in ua.entries if e["name"].upper() == "ATTRIBDB_BIG"]
        if inner:
            import tempfile
            tmp_dir = tempfile.mkdtemp(prefix="swap_attrib_")
            attrib = os.path.join(tmp_dir, "attribdb_big.ast")
            with open(attrib, "wb") as f:
                f.write(ua.read(inner[0]))
            log("player models from the roster update's ATTRIBDB")
    model = pe.Model(attrib)
    if tmp_dir:
        import shutil
        shutil.rmtree(tmp_dir, ignore_errors=True)
    roster = pe.Roster(root)
    names = {e["name"].upper() for e in Archive(os.path.join(root, "data", "xenon", "bigs", "ge_player_big.ast")).entries}
    hud = {e["name"].upper() for e in Archive(os.path.join(root, "data", "xenon", "bigs", "ge_hud_big.ast")).entries}
    p = roster.p
    # The HUD's name picture goes by roster ID, through the player the stock game has at that
    # ID (its <attrib key>_NAME_TEX): a mod reusing an ID repaints that texture (the Legends mod's
    # Kyrie Irving, ID 61, is BRYANT_REEVES_NAME_TEX). So the stock roster's keys, by ID.
    stock_key = {}
    try:
        import xml.etree.ElementTree as ET
        import tdb
        db_dir = os.path.join(pe.GAME, pe.DB_REL)
        stock = os.path.join(db_dir, "bounce.db.original")
        if not os.path.exists(stock):
            stock = os.path.join(db_dir, "bounce.db")
        meta = os.path.join(db_dir, "bounce-meta.xml")
        st = pe.Table(tdb.DB(stock, meta), "player", ET.parse(meta).getroot())
        stock_key = {st.get(x, "ID"): str(st.get(x, "AttribKey") or "").strip().lower() for x in st.t.rows()}
    except Exception as e:  # noqa: BLE001 - without it, names fall back to the player's own key
        log("stock roster not read (%s): name pictures by the player's own key" % e)

    # every string a hash could stand for: the vault's own table keeps one per hash, and which
    # one depends on the run, so a pack's texture name could come out as another string
    from vlthash import hash32
    all_names = {}
    srcs = [{l.strip() for l in open(pe.NAMES, encoding="latin-1") if l.strip()}]
    pool = set()
    for src in srcs:
        for t in src:
            pool.add(t)
            pool.add(t.lower())
            pool.update(x for x in re.split(r"[^A-Za-z0-9_]", t) if x)
    for t in sorted(pool):
        all_names.setdefault(hash32(t), []).append(t.upper())
    players_by_hash = {hash32(n): lay for n, lay in model.players.items()}

    def body_geo(key):
        """The player's body geometry (ATTRIBDB Body: average_body_mesh -> AVERAGE_BODY_GEO)."""
        b = str(model.get(key, "Body") or "")
        g = (b[:-5] if b.endswith("_mesh") else b) + "_geo"
        return g.upper() if g.upper() in names else ""

    lines, missing = [], 0
    for r in p.t.rows():
        if p.get(r, "Deleted"):
            continue
        key = str(p.get(r, "AttribKey") or "").strip().lower()
        if key not in model.players and hash32(key) in players_by_hash:   # named as another string
            model.players[key] = players_by_hash[hash32(key)]
        if key not in model.players:
            missing += 1
            continue
        packs = []
        for _pk, lay in model.packs(key):
            tex = []
            for slot in ("Head", "Body", "Shoes", "Jersey"):   # Jersey: the uniform picture (e.g. BOS_LEGEND_HOME_CM)
                k = pe.u32(model.data, lay + model.PACK_SLOTS[slot] + 4)
                n = model.v.n(k).upper() if k else ""
                if k and n not in names:   # another string with the same hash may be the texture's
                    n = next((c for c in all_names.get(k, ()) if c in names), n)
                tex.append(n if n in names else "")
            if tex[0]:
                packs.append(",".join(tex))
        if not packs:
            missing += 1
            continue
        name_tex = (stock_key.get(p.get(r, "ID")) or key).upper() + "_NAME_TEX"
        lines.append("\t".join([str(p.get(r, "ID")), str(p.get(r, "TeamId")),
                                str(p.get(r, "FirstName")), str(p.get(r, "LastName")), key,
                                name_tex if name_tex in hud else "", ";".join(dict.fromkeys(packs)),
                                ",".join(str(p.get(r, f)) for f in pe.RATINGS), str(p.get(r, "ScaledHeight")),
                                ",".join(str(v) for v in (p.get(r, "SpeechID"), p.get(r, "HotSpot_Id"), p.get(r, "Archetype"),
                                                          ord(str(p.get(r, "Handedness") or "r")[0]), p.get(r, "Weight"),
                                                          p.get(r, "JerseyNum"))),
                                ";".join(str(p.get(r, f) or "") for f in ("Dunk_Package", "Shot_Package", "Loco_Package")),
                                body_geo(key)]))
    # how each texture can be recognised in memory
    pa = Archive(os.path.join(root, "data", "xenon", "bigs", "ge_player_big.ast"))
    ha = Archive(os.path.join(root, "data", "xenon", "bigs", "ge_hud_big.ast"))
    by_name = {e["name"].upper(): (pa, e) for e in pa.entries}
    by_name.update({e["name"].upper(): (ha, e) for e in ha.entries if e["name"].upper().endswith("_NAME_TEX")})
    wanted = set()
    for line in lines:
        c = line.split("\t")
        if c[5]:
            wanted.add(c[5])
        if len(c) > 11 and c[11]:
            wanted.add(c[11])
        for pack in c[6].split(";"):
            wanted.update(t for t in pack.split(",") if t)
    sigs = []
    for name in sorted(wanted):
        if name not in by_name:
            continue
        arc, e = by_name[name]
        b = arc.read(e)
        if name.endswith("_GEO"):
            # a body's vertices (STRM: count at +9, stride at +13, data at +21); the body types
            # share their triangle lists, so the vertices are what differ. shape = count, stride
            st = b.find(b"STRM")
            if st < 0:
                continue
            count, stride = struct.unpack_from(">II", b, st + 9)
            px = b[st + 21: st + 21 + count * stride]
            shape = (count << 8) | stride
        elif b[:4] != b"XPR2":
            continue
        else:
            data = struct.unpack_from(">I", b, 4)[0] + 12
            desc = struct.unpack_from(">I", b, 0x14)[0] + 40
            shape = struct.unpack_from(">I", b, desc + 8)[0]
            px = b[data:]
        if len(px) < 4096:
            continue
        # two samples with some variety in them (blank stretches would match empty memory)
        def sample(frm):
            for o in range(frm - frm % 32, len(px) - 32, 32):
                if len(set(px[o:o + 32])) >= 8:
                    return o
            return None
        o1, o2 = sample(len(px) // 2), sample(len(px) // 4)
        if o1 is None or o2 is None or o1 == o2:
            continue
        sigs.append("\t".join([name, str(len(px)), str(shape), str(o1), px[o1:o1 + 32].hex(),
                               str(o2), px[o2:o2 + 32].hex()]))
    # a player with no name picture of his own (an ID past the stock game's, or one whose stock
    # player had none) borrows another entry's for the same name - the same man on another team
    by_person = {}
    for line in lines:
        f = line.split("\t")
        if f[5]:
            by_person.setdefault((f[2], f[3]), f[5])
    for i, line in enumerate(lines):
        f = line.split("\t")
        if not f[5] and (f[2], f[3]) in by_person:
            f[5] = by_person[(f[2], f[3])]
            lines[i] = "\t".join(f)

    def write(path, text):
        # a new file swapped in: a mod's files can be hard links to the base game's, and writing
        # through one would change the base game's too
        with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(path + ".tmp", path)
    write(os.path.join(root, "player_swap_textures.txt"),
          "# OpenJam live player swap: how to recognise each texture in memory (swap_index.py)\n"
          + "\n".join(sigs) + "\n")
    log("%d texture fingerprints" % len(sigs))
    out = os.path.join(root, "player_swap_index.txt")
    write(out, "# OpenJam live player swap index - written by nbajam-ofe-tools/editor/swap_index.py\n"
          + "\n".join(lines) + "\n")
    log("%d players written to %s (%d without textures skipped)" % (len(lines), out, missing))
    return out


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else pe.GAME)
