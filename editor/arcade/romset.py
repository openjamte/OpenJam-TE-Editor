"""Load an arcade NBA Jam / NBA Jam TE (Midway T-Unit) MAME romset zip into memory.

Program ROM: uj12 (low byte) and ug12 (high byte) interleaved into 1 MB of little-endian 16-bit
words, mapped at TMS34010 bit address 0xFF800000. The 34010 addresses memory in bits, so every
pointer in the game is a bit address.

Graphics ROM: 16 chips, four to a 2 MB block, each chip one byte lane of a 32-bit word (MAME's
ROM_LOAD32_BYTE). Sprite data is addressed by bit offset into this 8 MB space and packed
LSB first at 1-8 bits per pixel.
"""
import zipfile

PROG_BASE = 0xFF800000
GFX_BLOCKS = [("14", "19"), ("16", "20"), ("17", "22"), ("18", "23")]  # lanes: ugA ujA ugB ujB


class RomSet:
    def __init__(self, zpath):
        z = zipfile.ZipFile(zpath)
        top = {n.rsplit(".", 1)[-1].lower(): n for n in z.namelist() if "/" not in n}

        def chip(ext):
            if ext not in top:
                raise SystemExit("%s has no %s ROM" % (zpath, ext))
            return z.read(top[ext])

        lo, hi = chip("uj12"), chip("ug12")
        prog = bytearray(len(lo) * 2)
        prog[0::2], prog[1::2] = lo, hi
        self.prog = bytes(prog)

        gfx = bytearray(0x800000)
        for blk, (a, b) in enumerate(GFX_BLOCKS):
            base = blk * 0x200000
            for lane, ext in enumerate(("ug" + a, "uj" + a, "ug" + b, "uj" + b)):
                gfx[base + lane: base + 0x200000: 4] = chip(ext)
        self.gfx = bytes(gfx)

    # --- program ROM, by 34010 bit address ---
    def in_prog(self, addr):
        return PROG_BASE <= addr < PROG_BASE + len(self.prog) * 8 and addr % 16 == 0

    def off(self, addr):
        return (addr - PROG_BASE) >> 3

    def u16(self, addr):
        o = self.off(addr)
        return self.prog[o] | self.prog[o + 1] << 8

    def u32(self, addr):
        return self.u16(addr) | self.u16(addr + 16) << 16

    def palette(self, addr):
        """A palette in program ROM: a count word, then that many xRRRRRGGGGGBBBBB colours."""
        n = self.u16(addr)
        return [self.u16(addr + 16 * (i + 1)) for i in range(n)]

    # --- graphics ROM, by bit offset ---
    def bits(self, pos, n):
        o = pos >> 3
        v = int.from_bytes(self.gfx[o:o + 3], "little") >> (pos & 7)
        return v & ((1 << n) - 1)


def rgb555(c):
    r, g, b = (c >> 10) & 31, (c >> 5) & 31, c & 31
    return (r << 3 | r >> 2, g << 3 | g >> 2, b << 3 | b >> 2)
