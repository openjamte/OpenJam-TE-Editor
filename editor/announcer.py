"""Replace On Fire Edition announcer lines with other recordings (e.g. the classic arcade calls).

The commentary bank is two files in data/xenon/audio/speech/samples/commentary/eng/:
  samples.sbs  - 11,815 EA "SPS" streams (header block 'H', data blocks 'D', end 'E'), all EA-XMA
  samples.sbr  - 'SBKR': 11,872 ten-byte records from 0xB6 (line key u32, count u16, ptr u32);
                 each ptr leads to a 6-byte entry (u16, u32 address of a slot); the slots are a
                 table of stream offsets into samples.sbs (0x2E560 to the end of the file).
  samples.xml  - names each line key, e.g. ..._ON_FIRE_GEN_03 = 0x1B32.

The game also plays EA codec 2 (16-bit big-endian PCM), confirmed in game, so no XMA encoder is
needed: a replacement is appended to samples.sbs as a PCM stream and the line's slot is pointed
at it. Lines not mapped keep their own recording.

    python announcer.py GAME_ROOT MAP.tsv [--dry-run]

MAP.tsv: two columns, `category` and `wav` (one row per clip; several rows for one category take
turns across its lines). A category is a line name without its number (ON_FIRE_GEN), or a regex
in /slashes/ matched against full line names (/^DUNK_MADE_/).
"""
import argparse
import csv
import os
import re
import shutil
import struct
import wave

REL = os.path.join("data", "xenon", "audio", "speech", "samples", "commentary", "eng")
RECORDS, NRECORDS, TABLE = 0xB6, 11872, 0x2E560
PREFIX = "RWAUDIOSB_COMMENTARY_P4_JAM12_DL_DATA_BOUNCEDATAAUDIO_DEV_SPEECH_SAMPLES_ENGLISH_TIM_KITZROW_MST_16B_48K_"
RATE = 44100
CODEC_PCM16BE = 2
BLOCK = 5760


def lines(root):
    """{line name: slot index} for every named line."""
    d = os.path.join(root, REL)
    sbr = open(os.path.join(d, "samples.sbr"), "rb").read()
    slot_of = {}
    for p in range(RECORDS, RECORDS + 10 * NRECORDS, 10):
        key, cnt, ptr = struct.unpack_from(">IHI", sbr, p)
        if cnt:
            _flags, slot = struct.unpack_from(">HI", sbr, ptr)
            slot_of[key] = (slot - TABLE) // 4
    xml = open(os.path.join(d, "samples.xml"), encoding="ascii", errors="replace").read()
    out = {}
    for name, val in re.findall(r'name="%s([A-Z0-9_]+)" value="0x([0-9A-F]+)"' % PREFIX, xml):
        k = int(val, 16)
        if k in slot_of:
            out[name] = slot_of[k]
    return out


def category(name):
    return re.sub(r"_\d+[A-Z]?$", "", name)


def pcm(path):
    """A WAV as 44.1 kHz mono big-endian 16-bit samples."""
    import numpy as np
    w = wave.open(path, "rb")
    ch, width, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
    raw = w.readframes(w.getnframes())
    a = np.frombuffer(raw, "<i2" if width == 2 else "u1").astype(np.float64)
    if width == 1:
        a = (a - 128) * 256
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if rate != RATE:
        t = np.arange(int(len(a) * RATE / rate)) * rate / RATE
        a = np.interp(t, np.arange(len(a)), a)
    peak = float(np.abs(a).max()) or 1.0
    return (a * min(1.0, 30000 / peak)).astype(">i2")


def stream(samples):
    n = len(samples)
    out = bytearray(b"\x48" + (12).to_bytes(3, "big") +
                    struct.pack(">II", (1 << 28) | (CODEC_PCM16BE << 24) | RATE, (1 << 30) | n))
    for i in range(0, n, BLOCK):
        chunk = samples[i:i + BLOCK].tobytes()
        out += b"\x44" + (8 + len(chunk)).to_bytes(3, "big") + struct.pack(">I", len(chunk) // 2) + chunk
    out += b"\x45" + (4).to_bytes(3, "big")
    return bytes(out)


def plan(root, mapping):
    """[(line name, slot, wav)] for every line a mapping row covers."""
    ls = lines(root)
    by_cat = {}
    for cat, wav in mapping:
        by_cat.setdefault(cat, []).append(wav)
    out = []
    for cat, wavs in by_cat.items():
        if cat.startswith("/") and cat.endswith("/"):
            rx = re.compile(cat[1:-1])
            names = sorted(n for n in ls if rx.search(n))
        else:
            names = sorted(n for n in ls if category(n) == cat)
        for i, n in enumerate(names):
            out.append((n, ls[n], wavs[i % len(wavs)]))
    return out


def apply(root, mapping, dry=False, log=print):
    d = os.path.join(root, REL)
    todo = plan(root, mapping)
    log("%d announcer line(s) to replace, %d recording(s)" % (len(todo), len({w for _, _, w in todo})))
    if dry or not todo:
        return todo
    sbr_p, sbs_p = os.path.join(d, "samples.sbr"), os.path.join(d, "samples.sbs")
    for p in (sbr_p, sbs_p):
        if not os.path.exists(p + ".original"):
            shutil.copy2(p, p + ".original")
    # always start from the stock files, so re-running doesn't keep growing samples.sbs
    sbr = bytearray(open(sbr_p + ".original", "rb").read())
    shutil.copyfile(sbs_p + ".original", sbs_p + ".new")
    at = {}
    with open(sbs_p + ".new", "r+b") as f:
        f.seek(0, 2)
        for wav in sorted({w for _, _, w in todo}):
            pad = (-f.tell()) % 16
            f.write(b"\0" * pad)
            at[wav] = f.tell()
            f.write(stream(pcm(wav)))
    for _n, slot, wav in todo:
        struct.pack_into(">I", sbr, TABLE + 4 * slot, at[wav])
    open(sbr_p + ".new", "wb").write(sbr)
    os.replace(sbs_p + ".new", sbs_p)
    os.replace(sbr_p + ".new", sbr_p)
    log("done")
    return todo


def read_map(path):
    base = os.path.dirname(os.path.abspath(path))
    with open(path, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.reader(f, delimiter="\t") if r and not r[0].startswith("#")]
    if rows and rows[0][0].lower() == "category":
        rows = rows[1:]
    return [(r[0].strip(), os.path.normpath(os.path.join(base, r[1].strip()))) for r in rows]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("map")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    for n, slot, wav in apply(a.root, read_map(a.map), a.dry_run)[:20]:
        print("  %-28s slot %5d <- %s" % (n, slot, os.path.basename(wav)))
