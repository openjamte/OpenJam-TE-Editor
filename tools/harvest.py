"""Collect candidate name strings from game data. usage: harvest.py GAMEDIR OUT.txt"""
import os, re, sys
import os as _os  # noqa: E402
sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..', 'editor'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bgfa import Archive
import refpack
names = set()
def grab(b):
    for m in re.findall(rb"[\x20-\x7e]{3,64}", b):
        names.add(m.decode())
for root, _, files in os.walk(sys.argv[1]):
    if os.sep + "mods" in root or "attribdb" in root: pass
    for f in files:
        p = os.path.join(root, f)
        names.add(os.path.splitext(f)[0])
        try:
            if f.endswith(".ast"):
                a = Archive(p)
                for e in a.entries:
                    names.add(e["name"]); names.add(os.path.splitext(e["name"])[0])
                    if e["usize"] < 4_000_000 and "attribdb" not in f:
                        blob = a.raw[e["offset"]:e["offset"] + e["zsize"]]
                        try: grab(refpack.decompress(blob) if blob[1:2] == b"\xfb" else a.read(e))
                        except Exception: pass
            elif os.path.getsize(p) < 20_000_000:
                grab(open(p, "rb").read())
        except Exception as ex:
            pass
open(sys.argv[2], "w").write("\n".join(sorted(names)))
print(len(names))
