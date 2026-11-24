"""View, export and replace textures inside OpenJam (Xbox 360) .ast archives.

Needs Pillow: run with ..\\.venv\\Scripts\\python.

    textures.py list    ARCHIVE [filter]
    textures.py export  ARCHIVE NAME OUT.png
    textures.py replace ARCHIVE NAME IN.png [OUT.ast]   (default: in place, keeping ARCHIVE.original)
"""
import io
import os
import shutil
import struct
import sys

import os as _os  # noqa: E402
sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import paths  # noqa: E402,F401  (puts OpenJam's tools folder on sys.path)
from ast_repack import Archive, build_xpr2  # noqa: E402
from ast_textures import xpr2_layout, xpr2_to_dds  # noqa: E402
from PIL import Image  # noqa: E402

FMT_NAME = {18: "DXT1", 19: "DXT3", 20: "DXT5"}


def info(blob):
    """(kind, width, height, format name) or None if this entry is not a texture we handle."""
    if blob[:4] == b"XPR2":
        try:
            _n, _o, _s, desc = xpr2_layout(blob)
            w1, w2 = struct.unpack_from(">2I", blob, desc + 4)
        except struct.error:
            return None
        fmt = w1 & 0x3F
        if fmt not in FMT_NAME:
            return None
        return "xpr2", (w2 & 0x1FFF) + 1, ((w2 >> 13) & 0x1FFF) + 1, FMT_NAME[fmt]
    if blob[:4] == b"DDS " and len(blob) > 0x80:
        h, w = struct.unpack_from("<II", blob, 0x0C)
        return "dds", w, h, blob[0x54:0x58].decode("latin-1")
    return None


def to_image(blob):
    kind = info(blob)
    if not kind:
        raise ValueError("not a supported texture")
    if kind[0] == "dds":
        dds = blob
    else:
        _n, off, size, desc = xpr2_layout(blob)
        w0, w1 = struct.unpack_from(">2I", blob, desc)
        if w0 >> 31:  # tiled: the stock layout
            dds = xpr2_to_dds(blob)[0]
        else:  # linear rows at the declared pitch, as build_xpr2 writes them
            _k, w, h, fourcc = kind
            unit = 8 if fourcc == "DXT1" else 16
            row = max(1, (w + 3) // 4) * unit
            pitch = (((w0 >> 22) & 0x1FF) * 32 // 4) * unit or row
            src = blob[off:off + size]
            if (w1 >> 6) & 3:
                src = bytes(b for pair in zip(src[1::2], src[0::2]) for b in pair)
            rows = max(1, (h + 3) // 4)
            px = b"".join(src[y * pitch:y * pitch + row] for y in range(rows))
            dds = encode_header(w, h, fourcc, len(px)) + px
    return Image.open(io.BytesIO(dds)).convert("RGBA")


def encode_header(w, h, fourcc, size):
    hdr = bytearray(128)
    hdr[0:4] = b"DDS "
    struct.pack_into("<I", hdr, 4, 124)
    struct.pack_into("<I", hdr, 8, 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000)
    struct.pack_into("<I", hdr, 12, h)
    struct.pack_into("<I", hdr, 16, w)
    struct.pack_into("<I", hdr, 20, size)
    struct.pack_into("<I", hdr, 76, 32)
    struct.pack_into("<I", hdr, 80, 0x4)
    hdr[84:88] = fourcc.encode()
    struct.pack_into("<I", hdr, 108, 0x1000)
    return bytes(hdr)


def encode_dds(img, fourcc):
    buf = io.BytesIO()
    img.save(buf, "DDS", pixel_format=fourcc)
    return buf.getvalue()


def replacement(blob, img):
    """New entry bytes: img resized to the original's size and format."""
    kind, w, h, fourcc = info(blob)
    img = img.convert("RGBA")
    if img.size != (w, h):
        img = img.resize((w, h), Image.LANCZOS)
    dds = encode_dds(img, fourcc)
    if kind == "dds":
        return dds
    name, _off, _size, desc = xpr2_layout(blob)
    w0, w1 = struct.unpack_from(">2I", blob, desc)
    fmt = w1 & 0x3F
    pitch_texels = ((w0 >> 22) & 0x1FF) * 32 or None
    unit = 8 if fmt == 18 else 16
    row = max(1, (w + 3) // 4) * unit
    out = build_xpr2(name, w, h, fmt, unit, 4, 0, 0x00000D10, dds[0x80:], row, pitch_texels)
    if out is None:
        raise ValueError("could not build texture")
    return out


class TexArchive:
    def __init__(self, path):
        self.path = path
        self.a = Archive(path)
        self.pending = {}  # index -> new bytes
        self.textures = []  # (name, index, w, h, fmt)
        for e in self.a.entries:
            try:
                b = self.a.read(e)
            except Exception:
                continue
            i = info(b)
            if i:
                self.textures.append((e["name"], e["index"], i[1], i[2], i[3]))

    def blob(self, index):
        if index in self.pending:
            return self.pending[index]
        return self.a.read(self.a.entries[index])

    def image(self, index):
        return to_image(self.blob(index))

    def replace(self, index, img):
        self.pending[index] = replacement(self.a.read(self.a.entries[index]), img)

    def save(self, dst=None):
        dst = dst or self.path
        if dst == self.path:
            backup = self.path + ".original"
            if not os.path.exists(backup):
                shutil.copy2(self.path, backup)
        tmp = dst + ".new"
        self.a.write(tmp, self.pending)
        check = Archive(tmp)  # read every replaced entry back before swapping it in
        for i in self.pending:
            to_image(check.read(check.entries[i]))
        os.replace(tmp, dst)
        self.__init__(dst)


def find(ta, name):
    for n, i, *_ in ta.textures:
        if n.lower() == name.lower():
            return i
    raise SystemExit("no texture named %r" % name)


def main():
    cmd, path = sys.argv[1], sys.argv[2]
    ta = TexArchive(path)
    if cmd == "list":
        flt = sys.argv[3].lower() if len(sys.argv) > 3 else ""
        for n, i, w, h, f in ta.textures:
            if flt in n.lower():
                print("%-44s %5dx%-5d %s" % (n, w, h, f))
        print(len(ta.textures), "textures")
    elif cmd == "export":
        ta.image(find(ta, sys.argv[3])).save(sys.argv[4])
        print("wrote", sys.argv[4])
    elif cmd == "replace":
        ta.replace(find(ta, sys.argv[3]), Image.open(sys.argv[4]))
        ta.save(sys.argv[5] if len(sys.argv) > 5 else None)
        print("replaced", sys.argv[3])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
