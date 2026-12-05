"""Classic arcade heads and announcer, made from your own MAME romsets (nothing of the arcade game
is shipped: the editor reads the zips you point it at).

    python classic.py heads GAME_ROOT nbajam.zip         the 1993 game's pixel heads for 30 legends (31 players)
    python classic.py announcer GAME_ROOT nbajamte.zip   Tournament Edition's calls ("He's on fire!")
    python classic.py remove-heads GAME_ROOT             back to the game's own faces
    python classic.py status GAME_ROOT

GAME_ROOT is the base game's folder or a mod's (the files go in that folder only).

Instead of a romset, either command also takes a ready-made pack (`classic.py pack`):
    python classic.py pack GAME_ROOT nbajam.zip nbajamte.zip OUT_DIR
writes OUT_DIR/classic_heads.zip (dlc_textures/<texture>.dds, the heads as installed in GAME_ROOT)
and OUT_DIR/classic_announcer.zip (the calls' clips, bankN_XX.wav), which install with no romset.

Heads: the arcade head of each of 30 players is ripped (16 directions) and, for each of the 11
faces of the player's 1024 x 512 head texture, the matching direction is scaled up pixel-sharp
into the box the game's own photo head fills there. The sheets go in GAME_ROOT/dlc_textures as
<texture>.dds, which OpenJam puts in place of the game's when it loads them.

Announcer: TE's calls (rows of data/classic_announcer.tsv: an On Fire Edition line category and
the clip's place in the sound ROM) replace those lines (announcer.py; the stock bank is kept as
*.original, and OpenJam's F10 panel switches between Classic and Original).
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "arcade"))

TE_MAP = os.path.join(getattr(sys, "_MEIPASS", os.path.join(HERE, "..")), "data", "classic_announcer.tsv")
PLAYER_TEX = os.path.join("data", "xenon", "bigs", "ge_player_big.ast")

# the arcade roster's name -> the game's texture prefix
PLAYERS = {
    "Daugherty": "brad_daugherty", "Drexler": "clyde_drexler", "Ewing": "patrick_ewing",
    "Hardaway": "tim_hardaway", "Johnson": "larry_johnson", "Kemp": "shawn_kemp",
    "Laimbeer": "bill_laimbeer", "Majerle": "dan_majerle", "Malone": "karl_malone",
    "Manning": "danny_manning", "McHale": "kevin_mchale", "Mullin": "chris_mullin",
    "Mutombo": "dikimbe_mutumbo", "O_Neal": ("shaquille_oneal", "young_shaq"), "Olajuwon": "hakeem_olajuwon",
    "Person": "chuck_person", "Petrovic": "drazen_petrovic", "Pippen": "scottie_pippen",
    "Price": "mark_price", "Rice": "glen_rice", "Robinson": "david_robinson",
    "Schrempf": "detlef_schrempf", "Seikaly": "rony_seikaly", "Skiles": "scott_skiles",
    "Smith": "kenny_smith", "Stockton": "john_stockton", "Thomas": "isaiah_thomas",
    "Webb": "spud_webb", "Wilkins": "dominique_wilkins", "Worthy": "james_worthy",
}


# Today's Shaq's photo faces are far bigger than any other head's; he takes the young Shaq's boxes.
LAYOUT = {"shaquille_oneal": "young_shaq"}


def prefixes(v):
    return v if isinstance(v, tuple) else (v,)

# The head texture's 11 faces (x, y, w, h) and the arcade direction (01-16) for each.
CELLS = [(x * 256, 0, 256, 256) for x in range(4)] + \
        [(x * 256, 256, 256, 256) for x in range(3)] + \
        [(768, 256, 128, 128), (896, 256, 128, 128), (768, 384, 128, 128), (896, 384, 128, 128)]
ANGLE = [15, 13, 14, 5, 10, 4, 2, 2, 4, 3, 1]


def texture_names():
    """Every texture name the heads could be written as."""
    return [p + side for v in PLAYERS.values() for p in prefixes(v) for side in ("_home_head_dif", "_away_head_dif")]


def _bbox(img, threshold=40):
    return img.getchannel("A").point(lambda v: 255 if v > threshold else 0).getbbox()


def _place(cell, sprite, w, h):
    from PIL import Image
    box = _bbox(cell) or (w // 5, h // 8, w * 4 // 5, h * 7 // 8)
    bw, bh = box[2] - box[0], box[3] - box[1]
    s = sprite.crop(_bbox(sprite, 0) or (0, 0) + sprite.size)
    k = min(bw / s.width, bh / s.height)
    big = s.resize((max(1, round(s.width * k)), max(1, round(s.height * k))), Image.NEAREST)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.paste(big, (box[0] + (bw - big.width) // 2, box[1] + (bh - big.height) // 2))
    return out


def sheet(orig, head_dir):
    """A head texture: the arcade head's directions where the game's photo head (orig) has its faces."""
    from PIL import Image
    out = Image.new("RGBA", orig.size, (0, 0, 0, 0))
    for (x, y, w, h), angle in zip(CELLS, ANGLE):
        sprite = Image.open(os.path.join(head_dir, "%02d.png" % angle)).convert("RGBA")
        out.paste(_place(orig.crop((x, y, x + w, y + h)), sprite, w, h), (x, y))
    return out


def _pack_names(path):
    import zipfile
    with zipfile.ZipFile(path) as z:
        return z.namelist()


def is_heads_pack(path):
    return any(n.startswith("dlc_textures/") and n.endswith(".dds") for n in _pack_names(path))


def is_announcer_pack(path):
    return any(n.startswith("bank") and n.endswith(".wav") for n in _pack_names(path))


def _check_zip(path, want):
    if not path or not os.path.isfile(path):
        raise ValueError("Pick your %s (a MAME romset)." % want)
    names = [n.lower() for n in _pack_names(path)]
    if not any("ug12" in n for n in names) or not any("u12" in n for n in names):
        raise ValueError("%s doesn't look like the arcade NBA Jam romset (%s)." % (os.path.basename(path), want))


def install_heads(root, nbajam_zip, say=print):
    """The classic heads into root/dlc_textures. Returns how many textures were written."""
    if nbajam_zip and os.path.isfile(nbajam_zip) and is_heads_pack(nbajam_zip):
        return _install_heads_pack(root, nbajam_zip, say)
    import rip_sprites
    import teampack
    _check_zip(nbajam_zip, "nbajam.zip")
    pics = teampack.Pictures(root)   # the game's own faces, as the game finds them...
    pics.dirs = []                   # ...apart from these files (an earlier install of them)
    out_dir = os.path.join(root, "dlc_textures")
    os.makedirs(out_dir, exist_ok=True)
    made = 0
    with tempfile.TemporaryDirectory() as tmp:
        say("Reading the arcade heads from %s ..." % os.path.basename(nbajam_zip))
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            rip_sprites.rip(nbajam_zip, tmp)
        heads = os.path.join(tmp, "HEADS")
        for arcade, v in PLAYERS.items():
            d = os.path.join(heads, arcade)
            if not os.path.isfile(os.path.join(d, "01.png")):
                say("  no arcade head for %s" % arcade)
                continue
            for prefix, side in [(p, s) for p in prefixes(v) for s in ("home", "away")]:
                name = "%s_%s_head_dif" % (prefix, side)
                if not pics.has(name):
                    continue
                layout = "%s_%s_head_dif" % (LAYOUT.get(prefix, prefix), side)
                orig = pics.picture(layout if pics.has(layout) else name).convert("RGBA")
                if orig.size != (1024, 512):
                    continue
                dst = os.path.join(out_dir, name + ".dds")
                sheet(orig, d).save(dst + ".new", format="DDS", pixel_format="DXT5")
                os.replace(dst + ".new", dst)   # a new file: a mod's copy may be shared with the game
                made += 1
    say("%d classic head(s) in %s" % (made, out_dir))
    return made


def _install_heads_pack(root, pack, say):
    """A classic_heads.zip: its dlc_textures/*.dds, as they are, into root/dlc_textures."""
    import zipfile
    out_dir = os.path.join(root, "dlc_textures")
    os.makedirs(out_dir, exist_ok=True)
    made = 0
    with zipfile.ZipFile(pack) as z:
        for n in z.namelist():
            name = n[len("dlc_textures/"):]
            if not n.startswith("dlc_textures/") or not name.endswith(".dds") or "/" in name:
                continue
            dst = os.path.join(out_dir, name)
            with open(dst + ".new", "wb") as f:
                f.write(z.read(n))
            os.replace(dst + ".new", dst)   # a new file: a mod's copy may be shared with the game
            made += 1
    say("%d classic head(s) in %s" % (made, out_dir))
    return made


def remove_heads(root, say=print):
    d = os.path.join(root, "dlc_textures")
    n = 0
    for name in texture_names():
        p = os.path.join(d, name + ".dds")
        if os.path.exists(p):
            os.remove(p)
            n += 1
    say("%d classic head(s) removed from %s - the game's own faces are back" % (n, d))
    return n


def heads_installed(root):
    d = os.path.join(root, "dlc_textures")
    return sum(os.path.exists(os.path.join(d, n + ".dds")) for n in texture_names())


def te_map():
    rows = []
    for line in open(TE_MAP, encoding="utf-8").read().splitlines():
        if not line.strip() or line.startswith("#") or line.startswith("category\t"):
            continue
        cat, clip = line.split("\t")[:2]
        rows.append((cat, clip))
    return rows


def install_announcer(root, te_zip, say=print):
    """TE's calls in place of the announcer's lines. Returns how many lines were replaced."""
    import announcer
    import rip_sounds
    pack = bool(te_zip and os.path.isfile(te_zip) and is_announcer_pack(te_zip))
    if not pack:
        _check_zip(te_zip, "nbajamte.zip")
    with tempfile.TemporaryDirectory() as tmp:
        say("Reading the arcade calls from %s ..." % os.path.basename(te_zip))
        import contextlib
        import io
        import zipfile
        if pack:
            with zipfile.ZipFile(te_zip) as z:
                for n in z.namelist():
                    if n.startswith("bank") and n.endswith(".wav") and "/" not in n:
                        z.extract(n, tmp)
        else:
            with contextlib.redirect_stdout(io.StringIO()):
                rip_sounds.rip(te_zip, tmp)
        mapping, missing = [], set()
        for cat, clip in te_map():
            p = os.path.join(tmp, clip)
            if os.path.exists(p):
                mapping.append((cat, p))
            else:
                missing.add(clip)
        if missing:
            say("  %d call(s) not in this romset: %s" % (len(missing), ", ".join(sorted(missing))))
        if not mapping:
            raise ValueError("None of the calls were found - is %s Tournament Edition?" % os.path.basename(te_zip))
        done = announcer.apply(root, mapping, log=say)
    return len(done)


def make_packs(root, nbajam_zip, te_zip, out_dir, say=print):
    """classic_heads.zip (the heads installed in root, else made from nbajam.zip) and
    classic_announcer.zip (TE's calls, from nbajamte.zip) in out_dir."""
    import zipfile
    import contextlib
    import io
    import rip_sounds
    os.makedirs(out_dir, exist_ok=True)
    if not heads_installed(root):
        install_heads(root, nbajam_zip, say)
    d = os.path.join(root, "dlc_textures")
    heads = os.path.join(out_dir, "classic_heads.zip")
    with zipfile.ZipFile(heads, "w", zipfile.ZIP_DEFLATED) as z:
        for name in texture_names():
            p = os.path.join(d, name + ".dds")
            if os.path.exists(p):
                z.write(p, "dlc_textures/" + name + ".dds")
    _check_zip(te_zip, "nbajamte.zip")
    calls = os.path.join(out_dir, "classic_announcer.zip")
    with tempfile.TemporaryDirectory() as tmp:
        with contextlib.redirect_stdout(io.StringIO()):
            rip_sounds.rip(te_zip, tmp)
        with zipfile.ZipFile(calls, "w", zipfile.ZIP_DEFLATED) as z:
            for clip in sorted({clip for _, clip in te_map()}):
                if os.path.exists(os.path.join(tmp, clip)):
                    z.write(os.path.join(tmp, clip), clip)
    say("wrote %s and %s" % (heads, calls))
    return heads, calls


def announcer_installed(root):
    d = os.path.join(root, "data", "xenon", "audio", "speech", "samples", "commentary", "eng")
    sbr = os.path.join(d, "samples.sbr")
    return os.path.exists(sbr + ".original") and open(sbr, "rb").read() != open(sbr + ".original", "rb").read()


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] == "heads":
        install_heads(a[1], a[2])
    elif a[0] == "announcer":
        install_announcer(a[1], a[2])
    elif a[0] == "pack":
        make_packs(a[1], a[2], a[3], a[4])
    elif a[0] == "remove-heads":
        remove_heads(a[1])
    elif a[0] == "status":
        print("classic heads: %d of %d" % (heads_installed(a[1]), len(texture_names())))
        print("classic announcer:", "yes" if announcer_installed(a[1]) else "no")
    else:
        sys.exit(__doc__)
