"""Disassemble every function of EA Apt screens with constant pools resolved.

PUSHCONST n refers to the active CONSTANTPOOL (a list of indices into the screen's
constant file), not to the constant file directly. Each instruction is shown with the
last pool declared before it in the movie.

usage: apt_dump.py OUT.txt screen.ast...
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from aptfile import Screen, OPS, NAMES_A_CONSTANT  # noqa: E402


def main():
    out = open(sys.argv[1], "w", encoding="utf-8")
    for path in sys.argv[2:]:
        s = Screen(path)
        pl = s.pools()
        funcs = s.functions()
        out.write("#### %s  (%d functions, %d constant pools)\n" % (path, len(funcs), len(pl)))
        for f in funcs:
            out.write("== function %s(%d params) @0x%x\n" % (f["name"] or "<anon>", f["nparams"], f["at"]))
            try:
                for at, op, arg in s.disassemble(f["code"], f["size"]):
                    note = ""
                    if op in NAMES_A_CONSTANT:
                        pool = s.pool_at(at, pl)
                        if arg < len(pool):
                            note = " ; " + s.constants[pool[arg]]
                    out.write("   %06x  %s%s%s\n" % (at, OPS[op], "" if arg is None else " %d" % arg, note))
            except Exception as ex:
                out.write("   !! %s\n" % ex)


if __name__ == "__main__":
    main()
