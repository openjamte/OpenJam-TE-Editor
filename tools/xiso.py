"""Read-only XDVDFS (Xbox 360 disc) lister/extractor.
usage: xiso.py ISO list [filter]
       xiso.py ISO extract PATH OUTFILE
"""
import struct, sys

SECTOR = 2048
MAGIC = b"MICROSOFT*XBOX*MEDIA"
# Known game partition offsets: plain XISO, XGD2, XGD1, XGD3
CANDIDATES = [0, 0xFD90000, 0x18300000, 0x2080000]


def find_partition(f):
    for off in CANDIDATES:
        f.seek(off + 32 * SECTOR)
        if f.read(20) == MAGIC:
            return off
    raise SystemExit("no XDVDFS header found")


def walk(f, base, sector, size, prefix, out):
    f.seek(base + sector * SECTOR)
    data = f.read(size)
    seen = set()
    stack = [0]
    while stack:
        pos = stack.pop()
        if pos in seen or pos + 14 > len(data):
            continue
        seen.add(pos)
        left, right, start, length, attr, nlen = struct.unpack_from("<HHIIBB", data, pos)
        if left == 0xFFFF:
            continue
        name = data[pos + 14: pos + 14 + nlen].decode("latin-1")
        if left:
            stack.append(left * 4)
        if right:
            stack.append(right * 4)
        path = prefix + "/" + name
        if attr & 0x10:
            if length:
                walk(f, base, start, length, path, out)
        else:
            out.append((path, start, length))


def entries(f):
    base = find_partition(f)
    f.seek(base + 32 * SECTOR + 20)
    root_sector, root_size = struct.unpack("<II", f.read(8))
    out = []
    walk(f, base, root_sector, root_size, "", out)
    return base, sorted(out)


def main():
    iso, cmd = sys.argv[1], sys.argv[2]
    with open(iso, "rb") as f:
        base, ents = entries(f)
        if cmd == "list":
            flt = sys.argv[3].lower() if len(sys.argv) > 3 else ""
            print(f"partition offset 0x{base:X}, {len(ents)} files")
            for p, s, l in ents:
                if flt in p.lower():
                    print(f"{l:>12}  {p}")
        elif cmd == "extract":
            want = sys.argv[3].lower()
            for p, s, l in ents:
                if p.lower() == want:
                    f.seek(base + s * SECTOR)
                    with open(sys.argv[4], "wb") as o:
                        remaining = l
                        while remaining:
                            chunk = f.read(min(remaining, 1 << 20))
                            o.write(chunk)
                            remaining -= len(chunk)
                    print("wrote", sys.argv[4], l)
                    return
            raise SystemExit("not found: " + want)


main()
