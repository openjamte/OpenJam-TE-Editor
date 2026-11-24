"""Make every dunk a 720 (or put the file back).

    python all_720.py apply     # backs up bounce.cba as bounce.cba.original first
    python all_720.py restore

Every RandomChooserEntryAsset in a DunkPackage* chooser that plays an InterceptController
dunk (int_dunk_*) gets its controller reference (16-byte GUID, 0x4C after the entry's
Weight) pointed at int_dunk_overthetop_720. Each one is checked to hold the GUID of the
dunk the package report says it plays before it is changed. Same size, nothing moves.
"""
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "out")
import os as _os  # noqa: E402
sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import paths  # noqa: E402,F401  (puts OpenJam's tools folder on sys.path)
CBA = paths.ant_file()
TARGET = "int_dunk_overthetop_720"
REF_AFTER_WEIGHT = 0x4C


def guids():
    rows = [l.rstrip("\n").split("\t") for l in open(os.path.join(OUT, "assets.tsv"), encoding="utf-8")]
    hdr = rows[0]
    return {r[hdr.index("name")]: bytes.fromhex(r[hdr.index("guid")]) for r in rows[1:] if len(r) == len(hdr)}


def entries():
    """{weight offset: dunk name} for entries of DunkPackage* choosers that play int_dunk_* clips."""
    out, chooser, pending = {}, None, None
    for line in open(os.path.join(OUT, "dunk_packages.txt"), encoding="utf-8"):
        m = re.search(r'ChooserControllerAsset "([^"]+)"', line)
        if m:
            chooser, pending = m.group(1), None
            continue
        m = re.search(r"Weight=[-0-9.e]+\(@(0x[0-9a-f]+)\)", line)
        if m:
            pending = int(m.group(1), 16)
            continue
        m = re.search(r'InterceptControllerAsset "(int_dunk_[^"]+)"', line)
        if m and pending is not None and chooser and chooser.startswith("DunkPackage") and "Layup" not in chooser:
            out[pending] = m.group(1)
        pending = None
    return out


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    backup = CBA + ".original"
    if cmd == "restore":
        shutil.copy2(backup, CBA)
        print("restored original bounce.cba")
        return
    if cmd != "apply":
        raise SystemExit(__doc__)
    if not os.path.exists(backup):
        shutil.copy2(CBA, backup)
    g = guids()
    data = bytearray(open(backup, "rb").read())
    target = g[TARGET]
    changed, skipped = 0, []
    for w, name in sorted(entries().items()):
        at = w + REF_AFTER_WEIGHT
        if bytes(data[at:at + 16]) != g[name]:
            skipped.append((hex(w), name))
            continue
        if name != TARGET:
            data[at:at + 16] = target
            changed += 1
    if skipped:
        print("not changed (reference not where expected):", skipped)
    tmp = CBA + ".new"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, CBA)
    print("%d dunk entries now play %s" % (changed, TARGET))


if __name__ == "__main__":
    main()
