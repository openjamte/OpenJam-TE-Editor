"""Rip every sprite from arcade NBA Jam / NBA Jam TE (Midway T-Unit) to PNG.

    python rip_sprites.py ROMSET.zip [--names SRC_IMG_DIR] [--out DIR]

Finds the image headers in the program ROM, decodes each sprite from the graphics ROMs with its
own palette, and writes a transparent PNG per image plus index.json.

--names points at a checkout of the released source (historicalsource/nba-jam-tournament-
edition). Sprites whose pixels match an image in its IMG folder get that name and are filed under
the IMG file they came from (MUGSHOTS/EWG_NEY.png); the rest are named by header address. The
in-game heads are also written per player (HEADS/Ewing/01.png .. 16.png and sheet.png), named
by matching the ROM's roster records to the ones in PLYRAT.ASM, or from data/<set>_roster.tsv
(the original 1993 game, whose source isn't released).

Image header, from the source's LOD files: IHDR SIZX:W,SIZY:W,ANIX:W,ANIY:W,SAG:L,CTRL:W,PAL:L.
That's 9 little-endian words, back to back in ROM. SAG is the bit address of the pixels (MAME
drops 0x2000000 from it); CTRL bits 14-12 are bits per pixel (0 means 8) and bit 7 turns on
per-row skip compression; PAL points at a count word followed by xRGB1555 colours.
"""
import argparse
import hashlib
import json
import os
import struct
import sys

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from romset import PROG_BASE, RomSet, rgb555  # noqa: E402

HDR_BITS = 144


class Header:
    __slots__ = ("addr", "w", "h", "anix", "aniy", "sag", "ctrl", "pal")

    def __init__(self, addr, w):
        self.addr = addr
        self.w, self.h = w[0], w[1]
        self.anix, self.aniy = (v - 0x10000 if v & 0x8000 else v for v in (w[2], w[3]))
        self.sag = w[4] | w[5] << 16
        self.ctrl = w[6]
        self.pal = w[7] | w[8] << 16

    @property
    def bpp(self):
        return (self.ctrl >> 12) & 7 or 8

    @property
    def gfx_bit(self):
        return self.sag - 0x2000000 if self.sag >= 0x2000000 else self.sag


def find_headers(rom):
    words = struct.unpack("<%dH" % (len(rom.prog) // 2), rom.prog)

    def valid(i):
        if i < 0 or i + 9 > len(words):
            return None
        w = words[i:i + 9]
        h = Header(PROG_BASE + i * 16, w)
        if not (1 <= h.w <= 512 and 1 <= h.h <= 400):
            return None
        if h.ctrl & 0x807F:  # only bpp, skip sizes and the skip flag belong in a header
            return None
        if h.gfx_bit + h.w * h.h * h.bpp // (4 if h.ctrl & 0x80 else 1) > len(rom.gfx) * 8:
            return None
        if not rom.in_prog(h.pal):
            return None
        n = rom.u16(h.pal)
        if not (1 <= n <= 256) or n > (1 << h.bpp) + 1:
            return None
        return h

    cands = {}
    for i in range(len(words) - 9):
        h = valid(i)
        if h:
            cands[i] = h
    # Headers sit in tables; a lone match is usually code or data that happens to fit.
    return [h for i, h in sorted(cands.items()) if (i - 9) in cands or (i + 9) in cands]


def decode(rom, h):
    """Palette indices, row by row; 0 is transparent."""
    pos, bpp, rows = h.gfx_bit, h.bpp, []
    for _ in range(h.h):
        pre = post = 0
        if h.ctrl & 0x80:
            v = rom.bits(pos, 8)
            pos += 8
            pre = (v & 15) << ((h.ctrl >> 8) & 3)
            post = (v >> 4) << ((h.ctrl >> 10) & 3)
        row = [0] * h.w
        for x in range(pre, max(pre, h.w - post)):
            row[x] = rom.bits(pos, bpp)
            pos += bpp
        rows.append(row)
    return rows


def to_png(rows, colours):
    h, w = len(rows), len(rows[0])
    im = Image.new("RGBA", (w, h))
    im.putdata([(colours[i] + (255,)) if 0 < i < len(colours) else (0, 0, 0, 0)
                for row in rows for i in row])
    return im


def pixel_key(w, rows):
    return hashlib.sha1(bytes([w & 255, w >> 8]) + bytes(i for row in rows for i in row)).hexdigest()


def source_names(img_dir):
    """Pixel hash -> (IMG file, image name) for every image in the source's .IMG libraries."""
    names = {}
    for fn in sorted(os.listdir(img_dir)):
        if not fn.upper().endswith(".IMG"):
            continue
        d = open(os.path.join(img_dir, fn), "rb").read()
        if len(d) < 28:
            continue
        count, _, table = struct.unpack_from("<HHI", d, 0)
        for k in range(count):
            o = table + k * 50
            if o + 50 > len(d):
                break
            name = d[o:o + 16].split(b"\0")[0].decode("latin-1")
            w, h = struct.unpack_from("<HH", d, o + 22)
            data = struct.unpack_from("<I", d, o + 28)[0]
            stride = (w + 3) & ~3
            if not (w and h) or data + stride * h > len(d):
                continue
            rows = [list(d[data + y * stride: data + y * stride + w]) for y in range(h)]
            src = (os.path.splitext(fn)[0].upper(), name.upper())
            names.setdefault(pixel_key(w, rows), src)
            names.setdefault(pixel_key(w, rows[::-1]), src)  # some libraries store rows bottom-up
    return names


def find_head_tables(rom, by_addr):
    """Head tables: 17 image pointers, the first repeated (default, then the 16 directions the
    head can face); most are followed by 5 spares. Keyed by table address."""
    words = struct.unpack("<%dH" % (len(rom.prog) // 2), rom.prog)

    def ptr(i):
        return words[i] | words[i + 1] << 16

    tables = {}
    for i in range(0, len(words) - 34):
        a = ptr(i)
        if a in by_addr and ptr(i + 2) == a and all(
                ptr(i + 2 * k) in by_addr and by_addr[ptr(i + 2 * k)].w <= 48 for k in range(17)):
            tables[PROG_BASE + i * 16] = [ptr(i + 2 * k) for k in range(17)]
    # A real head table is pointed at by a roster record; this drops look-alikes (ball shadows,
    # score digits, font tables) that nothing points to.
    pointed = {ptr(i) for i in range(len(words) - 1)}
    return {t: v for t, v in tables.items() if t in pointed}


def find_player_records(rom, head_tables):
    """The roster: scale (L), speed, shot, dunk, defence, steal, drone skill (6 W), flesh and
    uniform and trim palettes (5 L), head table (L), pass, power, clutch (3 W). 23 words each."""
    words = struct.unpack("<%dH" % (len(rom.prog) // 2), rom.prog)

    def ptr(i):
        return words[i] | words[i + 1] << 16

    recs = []
    for i in range(18, len(words) - 4):
        if ptr(i) in head_tables and all(rom.in_prog(ptr(i - 10 + 2 * k)) for k in range(5)) \
                and all(words[i + 2 + k] <= 10 for k in range(3)):
            recs.append((PROG_BASE + (i - 18) * 16, ptr(i)))
    return recs


def source_players(src_root):
    """(team, head label) for each roster record in the source's PLYRAT.ASM, in order."""
    path = os.path.join(src_root, "PLYRAT.ASM")
    if not os.path.exists(path):
        return []
    team, out = None, []
    for line in open(path, encoding="latin-1"):
        code = line.split(";")[0]
        bare = line.strip().lstrip(";")
        if bare.endswith("_t") and " " not in bare and "\t" not in bare:
            team = bare[:-2]
        elif bare.startswith("Special defeated all 27 teams"):
            team = "BEAT27"  # the squad you face after beating every team
        elif bare.startswith("Superstar guests"):
            team = "GUESTS"
        if code.strip().startswith(".long") and code.rstrip().endswith("_h"):
            out.append((team, code.split(",")[-1].strip()[:-2]))
    return out


def name_heads(records, players):
    """Match ROM roster records to source ones by the order in which new heads first appear
    (the n-th new head in ROM is the n-th new head in the source). Returns table ->
    (label, teams)."""
    src_new = []
    for team, label in players:
        if label not in src_new:
            src_new.append(label)
    rom_new, label_of = [], {}
    for _, tbl in records:
        if tbl not in rom_new:
            rom_new.append(tbl)
            if len(rom_new) <= len(src_new):
                label_of[tbl] = src_new[len(rom_new) - 1]
    teams = {}
    for team, label in players:
        teams.setdefault(label, [])
        if team and team not in teams[label]:
            teams[label].append(team)
    return {t: (label_of[t], teams.get(label_of[t], [])) for t in label_of}


def safe(s):
    return "".join(c if c.isalnum() or c in "_-" else "_" for c in s) or "_"


def rip(zpath, out_dir, src_root=None):
    rom = RomSet(zpath)
    headers = find_headers(rom)
    img_dir = src_root and os.path.join(src_root, "IMG")
    names = source_names(img_dir) if img_dir and os.path.isdir(img_dir) else {}
    os.makedirs(out_dir, exist_ok=True)
    pal_cache, done, index, named = {}, {}, [], 0
    for h in headers:
        key = (h.sag, h.w, h.h, h.ctrl, h.pal)
        if key in done:  # same image listed twice
            index.append(dict(done[key], addr="0x%08X" % h.addr))
            continue
        if h.pal not in pal_cache:
            pal_cache[h.pal] = [rgb555(c) for c in rom.palette(h.pal)]
        rows = decode(rom, h)
        src = names.get(pixel_key(h.w, rows))
        if src:
            named += 1
            rel = os.path.join(safe(src[0]), safe(src[1]) + ".png")
            if os.path.exists(os.path.join(out_dir, rel)):
                rel = os.path.join(safe(src[0]), "%s_%08X.png" % (safe(src[1]), h.addr))
        else:
            rel = os.path.join("_unnamed", "%08X.png" % h.addr)
        os.makedirs(os.path.join(out_dir, os.path.dirname(rel)), exist_ok=True)
        to_png(rows, pal_cache[h.pal]).save(os.path.join(out_dir, rel))
        entry = {"file": rel.replace(os.sep, "/"), "addr": "0x%08X" % h.addr, "w": h.w, "h": h.h,
                 "anix": h.anix, "aniy": h.aniy, "sag": "0x%08X" % h.sag, "ctrl": "0x%04X" % h.ctrl,
                 "bpp": h.bpp, "palette": "0x%08X" % h.pal, "colours": len(pal_cache[h.pal])}
        if src:
            entry["source"] = "%s/%s" % src
        done[key] = entry
        index.append(entry)
    with open(os.path.join(out_dir, "index.json"), "w") as f:
        json.dump(index, f, indent=1)
    print("%d headers, %d images, %d named from source, in %s" % (len(index), len(done), named, out_dir))
    rip_heads(rom, headers, done, out_dir, src_root,
              os.path.splitext(os.path.basename(zpath))[0])


def roster_labels(rom, set_name):
    """table -> (player, teams) from data/<set>_roster.tsv (record address, team, player), where
    it exists. The head table pointer is word 18 of the record in both games."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", set_name + "_roster.tsv")
    if not os.path.exists(path):
        return {}
    labels = {}
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or not line.strip():
            continue
        addr, team, player = line.rstrip("\n").split("\t")
        tbl = rom.u32(int(addr, 16) + 18 * 16)
        label, teams = labels.setdefault(tbl, (player, []))
        if team not in teams:
            teams.append(team)
    return labels


def rip_heads(rom, headers, done, out_dir, src_root, set_name=""):
    """HEADS/<player>/NN.png for the 16 directions of each in-game head, plus a sheet per player."""
    by_addr = {h.addr: h for h in headers}
    tables = find_head_tables(rom, by_addr)
    records = find_player_records(rom, tables)
    labels = name_heads(records, source_players(src_root)) if src_root and records else {}
    if not labels:
        labels = roster_labels(rom, set_name)
    heads_dir = os.path.join(out_dir, "HEADS")
    index = []
    for tbl, ptrs in sorted(tables.items()):
        label, teams = labels.get(tbl, ("head_%08X" % tbl, []))
        d = os.path.join(heads_dir, safe(label))
        os.makedirs(d, exist_ok=True)
        imgs = []
        for n, a in enumerate(ptrs[1:17], 1):
            h = by_addr[a]
            e = done[(h.sag, h.w, h.h, h.ctrl, h.pal)]
            im = Image.open(os.path.join(out_dir, e["file"]))
            im.save(os.path.join(d, "%02d.png" % n))
            imgs.append((im, h))
        # One strip, all 16 directions lined up on their anchor points.
        left = max(h.anix for _, h in imgs)
        top = max(h.aniy for _, h in imgs)
        right = max(h.w - h.anix for _, h in imgs)
        bottom = max(h.h - h.aniy for _, h in imgs)
        cw, ch = left + right + 2, top + bottom + 2
        sheet = Image.new("RGBA", (cw * 16, ch))
        for k, (im, h) in enumerate(imgs):
            sheet.paste(im, (k * cw + 1 + left - h.anix, 1 + top - h.aniy))
        sheet.save(os.path.join(d, "sheet.png"))
        index.append({"player": label, "teams": teams, "table": "0x%08X" % tbl,
                      "images": ["0x%08X" % a for a in ptrs[1:17]]})
    with open(os.path.join(heads_dir, "index.json"), "w") as f:
        json.dump(index, f, indent=1)
    print("%d heads (%d named), %d roster records, in %s"
          % (len(tables), sum(1 for t in tables if t in labels), len(records), heads_dir))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("romset")
    ap.add_argument("--names", help="folder of the released source (with PLYRAT.ASM and IMG\\), "
                                    "to name sprites and heads")
    ap.add_argument("--out")
    a = ap.parse_args()
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(__file__)), "out",
                                os.path.splitext(os.path.basename(a.romset))[0], "sprites")
    rip(a.romset, out, a.names)
