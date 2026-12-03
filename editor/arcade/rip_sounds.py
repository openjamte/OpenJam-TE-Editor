"""Rip the voice and effect samples from arcade NBA Jam / NBA Jam TE (Midway T-Unit) to WAV.

    python rip_sounds.py ROMSET.zip [OUT_DIR]

Reads the MAME romset zip directly (nbajam.zip or nbajamte.zip); nothing is unpacked.

The T-Unit's Williams ADPCM sound board plays samples on an OKI MSM6295. Its 256 KB address
space is split in two: 0x00000-0x1FFFF is a 128 KB window onto the 1 MB of sample ROM (u12 then
u13), picked by the sound CPU, and 0x20000-0x3FFFF is fixed to ROM offset 0x60000. Each bank
that holds samples starts with its own phrase table: 128 eight-byte entries of start (3 bytes),
end (3 bytes) and 2 unused bytes; entry 0 is never used. Samples in the fixed half show up in
every bank's table and are written once.

The music is not here: it's FM synth driven by the sound CPU (u3). Record it with MAME's
-wavwrite instead.
"""
import os
import struct
import sys
import wave
import zipfile

RATE = 7575  # OKI clock 1 MHz, pin 7 high: 1e6 / 132
BANK = 0x20000
FIXED = 0x60000

STEPS = [16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107, 118,
         130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658,
         724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552]
ADJUST = [-1, -1, -1, -1, 2, 4, 6, 8]


def decode(data):
    """OKI / Dialogic 4-bit ADPCM, high nibble first, to 16-bit samples."""
    out, sig, idx = [], 0, 0
    for b in data:
        for n in (b >> 4, b & 15):
            step = STEPS[idx]
            diff = step >> 3
            if n & 1: diff += step >> 2
            if n & 2: diff += step >> 1
            if n & 4: diff += step
            sig = sig - diff if n & 8 else sig + diff
            sig = max(-2048, min(2047, sig))
            idx = max(0, min(48, idx + ADJUST[n & 7]))
            out.append(sig << 4)
    return out


def sample_rom(zpath):
    z = zipfile.ZipFile(zpath)
    names = [n for n in z.namelist() if "/" not in n]
    u12 = [n for n in names if n.lower().endswith("u12")]
    u13 = [n for n in names if n.lower().endswith("u13")]
    if not (u12 and u13):
        sys.exit("no u12/u13 sample ROMs in %s" % zpath)
    rom = z.read(u12[0]) + z.read(u13[0])
    if len(rom) != 0x100000:
        sys.exit("expected 1 MB of sample ROM, got %d bytes" % len(rom))
    return rom


def phrases(rom, bank):
    """(phrase number, rom start, rom end) for each valid entry of a bank's table."""
    def to_rom(a):
        return bank * BANK + a if a < BANK else FIXED + (a - BANK)
    found = []
    for i in range(1, 128):
        e = rom[bank * BANK + i * 8: bank * BANK + i * 8 + 8]
        s, t = int.from_bytes(e[0:3], "big") & 0x3FFFF, int.from_bytes(e[3:6], "big") & 0x3FFFF
        # A sample sits after the table, which can be shorter than 128 entries (bank 7 has samples
        # from 0x230), and never spans both halves.
        if 0x80 <= s < t < 0x40000 and (s < BANK) == (t < BANK):
            found.append((i, to_rom(s), to_rom(t) + 1))
    # Unused slots hold leftover bytes that can pass the check above. Real samples were packed
    # back to back, each starting on the last byte of the one before, so keep only entries that
    # belong to such a chain.
    starts = {s for _, s, _ in found}
    ends = {e for _, _, e in found}
    chained = [f for f in found if (f[2] - 1) in starts or (f[1] + 1) in ends]
    return chained


def rip(zpath, out_dir):
    rom = sample_rom(zpath)
    os.makedirs(out_dir, exist_ok=True)
    seen, index = {}, []
    for bank in range(8):
        if bank * BANK == FIXED:
            continue  # the fixed half has no table of its own
        table = phrases(rom, bank)
        if len(table) < 16:
            continue  # not a phrase table
        for num, start, end in table:
            if (start, end) in seen:
                continue
            fixed = start >= FIXED and end <= FIXED + BANK
            name = ("fixed_%02x" % num) if fixed else ("bank%d_%02x" % (bank, num))
            seen[(start, end)] = name
            pcm = decode(rom[start:end])
            with wave.open(os.path.join(out_dir, name + ".wav"), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(RATE)
                w.writeframes(struct.pack("<%dh" % len(pcm), *pcm))
            index.append((name, bank, num, start, end, len(pcm) / RATE))
    with open(os.path.join(out_dir, "index.tsv"), "w") as f:
        f.write("file\tbank\tphrase\trom_start\trom_end\tseconds\n")
        for name, bank, num, s, e, secs in index:
            f.write("%s.wav\t%d\t0x%02x\t0x%06x\t0x%06x\t%.2f\n" % (name, bank, num, s, e, secs))
    total = sum(r[5] for r in index)
    print("%d samples, %.0f seconds, in %s" % (len(index), total, out_dir))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    zp = sys.argv[1]
    rip(zp, sys.argv[2] if len(sys.argv) > 2 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "out", os.path.splitext(os.path.basename(zp))[0], "sounds"))
