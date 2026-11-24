"""Disassemble every function of EA Apt screens with constant pools resolved.

PUSHCONST n refers to the active CONSTANTPOOL (a list of indices into the screen's
constant file), not to the constant file directly. Each function is decoded with the
last pool declared before it in the movie.

usage: apt_dump.py OUT.txt screen.ast...
"""
import bisect
import struct
import sys

import os as _os  # noqa: E402
sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import paths  # noqa: E402,F401  (puts OpenJam's tools folder on sys.path)
import apt  # noqa: E402

CONST_OPS = apt.NAMES_A_CONSTANT


def pools(s):
    """[(offset of CONSTANTPOOL op, [constant index, ...])] found anywhere in the movie."""
    out = []
    p = 0
    buf = s.apt
    while True:
        p = buf.find(b"\x88", p)
        if p < 0:
            return out
        q = (p + 1 + 3) & ~3
        if q + 8 <= len(buf):
            count, pos = struct.unpack_from(">II", buf, q)
            if 0 < count < 20000 and 0 < pos < len(buf) and pos + 4 * count <= len(buf):
                idx = list(struct.unpack_from(">%dI" % count, buf, pos))
                if all(i < len(s.constants) for i in idx):
                    out.append((p, idx))
        p += 1


def main():
    out = open(sys.argv[1], "w", encoding="utf-8")
    for path in sys.argv[2:]:
        s = apt.Screen(path)
        pl = pools(s)
        starts = [a for a, _ in pl]
        funcs = s.functions()
        out.write("#### %s  (%d functions, %d constant pools)\n" % (path, len(funcs), len(pl)))

        def name(op, arg, at):
            if op not in CONST_OPS:
                return None
            k = bisect.bisect_right(starts, at) - 1
            if k >= 0 and arg < len(pl[k][1]):
                return s.constants[pl[k][1][arg]]
            return None

        for f in funcs:
            fname = f["name"] or "<anon>"
            out.write("== function %s(%d params) @0x%x\n" % (fname, f["nparams"], f["at"]))
            try:
                for at, op, arg in s.disassemble(f["code"], f["size"]):
                    n = name(op, arg, at)
                    txt = apt.OPCODES[op] + ("" if arg is None else " %d" % arg) + (" ; " + n if n else "")
                    out.write("   %06x  %s\n" % (at, txt))
            except Exception as ex:
                out.write("   !! %s\n" % ex)


if __name__ == "__main__":
    main()
