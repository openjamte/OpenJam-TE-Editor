"""Grow EA Apt menu movies safely: insert code and append data, fixing every position.

Builds on OpenJam's tools/apt_movie.py, whose Payload records every absolute pointer in
the movie and every function's code-length field. An insertion at P shifts everything
at or after P by n bytes; every recorded pointer whose target moved is rewritten, and
every function whose body contains P grows by n. Insertions are padded to a multiple
of 4 so the alignment of every later instruction is unchanged.

Safety checks before anything is written:
  * a rebuild with no edits must reproduce the payload byte for byte
  * every function in the result must still decode to exactly its declared length
  * the pointer map must cover every CONSTANTPOOL in the movie
"""
import struct
import sys

import os as _os  # noqa: E402
sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import paths  # noqa: E402,F401  (puts OpenJam's tools folder on sys.path)
import apt  # noqa: E402
import apt_movie  # noqa: E402

OP = {v: k for k, v in apt.OPCODES.items()}


class Asm:
    """Assembles a snippet that will sit at absolute position `base` in the new payload."""

    def __init__(self, base):
        self.base = base
        self.b = bytearray()
        self.labels, self.fixups = {}, []

    def _align(self):
        while (self.base + len(self.b)) % 4:
            self.b.append(0)

    def op(self, name, *args):
        code = OP[name]
        self.b.append(code)
        if code in apt.ALIGNED:
            self._align()
        if code in apt.U8:
            self.b.append(args[0])
        elif code in apt.U16:
            self.b += struct.pack(">H", args[0])
        elif code in apt.U32 or code in apt.U32X2:
            self.b += struct.pack(">I", args[0])
        elif code in apt.S32:
            if isinstance(args[0], str):  # label, resolved later
                self.fixups.append((len(self.b), args[0]))
                self.b += b"\0\0\0\0"
            else:
                self.b += struct.pack(">i", args[0])
        return self

    def label(self, name):
        self.labels[name] = len(self.b)
        return self

    def pad4(self):
        while (self.base + len(self.b)) % 4:
            self.b.append(0x76)  # PUSHUNDEFINED: never reached; END is not used inside stock functions
        return self

    def bytes(self):
        for at, name in self.fixups:
            struct.pack_into(">i", self.b, at, self.labels[name] - (at + 4))
        return bytes(self.b)


class Movie:
    def __init__(self, path):
        self.screen = apt.Screen(path)
        self.entry = struct.unpack_from(">I", self.screen.const, 0x14)[0]
        self.p = apt_movie.Payload(bytes(self.screen.apt))
        self.p.character(self.entry)
        self.p.function_headers()
        self._check_pools()
        if self.rebuild([], b"") != bytes(self.screen.apt):
            raise RuntimeError("an empty rebuild does not reproduce the file; refusing to edit")

    def _check_pools(self):
        import apt_dump
        known = set(self.p.pointers)
        for at, _idx in apt_dump.pools(self.screen):
            field = ((at + 1 + 3) & ~3) + 4
            if field not in known:
                raise RuntimeError("CONSTANTPOOL at 0x%X is not in the pointer map" % at)

    def function_at(self, addr):
        best = None
        for f in self.screen.functions():
            if f["code"] <= addr < f["code"] + f["size"] and (best is None or f["size"] < best["size"]):
                best = f
        return best

    def rebuild(self, inserts, tail):
        """inserts: [(position, bytes)] with len % 4 == 0. tail: bytes appended at the end."""
        buf = self.p.buf
        inserts = sorted(inserts)
        for pos, data in inserts:
            if len(data) % 4:
                raise ValueError("insertions must be a multiple of 4 bytes")

        def moved(old):
            return old + sum(len(d) for pos, d in inserts if pos <= old)

        out = bytearray()
        prev = 0
        for pos, data in inserts:
            out += buf[prev:pos] + data
            prev = pos
        out += buf[prev:]
        for field, target in self.p.pointers.items():
            struct.pack_into(">I", out, moved(field), moved(target))
        for field, _block in self.p.sizes:
            size = self.p.u32(field)
            body = field + 4 + 8
            grow = sum(len(d) for pos, d in inserts if body <= pos <= body + size)
            if grow:
                struct.pack_into(">I", out, moved(field), size + grow)
        if tail:
            while len(out) % 4:
                out.append(0)
            out += tail
        self.moved = moved
        return bytes(out)

    # -- constants -------------------------------------------------------
    def add_constants(self, strings):
        """Append string constants to the constant file. Returns their constant-file indices.

        Layout: 0x20-byte header (count at 0x18, table position at 0x1C), then a table of
        (type, value) pairs, 8 bytes each, then the strings. Growing the table moves every
        string, so every string entry's offset is shifted by the bytes added."""
        c = self.screen.const
        n = struct.unpack_from(">I", c, 0x18)[0]
        table = struct.unpack_from(">I", c, 0x1C)[0]
        end = table + 8 * n
        k = len(strings)
        entries = [list(struct.unpack_from(">II", c, table + 8 * i)) for i in range(n)]
        for e in entries:
            if e[0] == 1 and e[1] >= end:
                e[1] += 8 * k
        body = bytearray(c[end:])
        first_new = n
        new_entries = []
        for st in strings:
            new_entries.append([1, end + 8 * k + len(body)])
            body += st.encode("latin-1") + b"\0"
        out = bytearray(c[:table])
        struct.pack_into(">I", out, 0x18, n + k)
        for t, v in entries + new_entries:
            out += struct.pack(">II", t, v)
        out += body
        self.screen.const = out
        self.screen.constants = self.screen._constants()
        for i, st in enumerate(strings):
            if self.screen.constants[first_new + i] != st:
                raise RuntimeError("constant file rebuild failed")
        return list(range(first_new, first_new + k))

    def pool_at(self, op_at):
        """(count field, array position, [constant indices]) of the CONSTANTPOOL at op_at."""
        q = (op_at + 1 + 3) & ~3
        cnt, pos = struct.unpack_from(">II", self.p.buf, q)
        return q, pos, list(struct.unpack_from(">%dI" % cnt, self.p.buf, pos))

    def apply(self, inserts, tail, out_path, patches=None):
        """patches: {old position: u32} written into the payload before it is rebuilt."""
        if patches:
            buf = bytearray(self.p.buf)
            for at, val in patches.items():
                struct.pack_into(">I", buf, at, val)
            self.p.buf = bytes(buf)
        new = self.rebuild(inserts, tail)
        s = self.screen
        s.apt = bytearray(new)
        if self.moved(self.entry) != self.entry:
            struct.pack_into(">I", s.const, 0x14, self.moved(self.entry))
        # every function must still decode to exactly its length
        for f in s.functions():
            s.disassemble(f["code"], f["size"])
        s.save(out_path)
        check = apt.Screen(out_path)
        if bytes(check.apt) != new:
            raise RuntimeError("written file did not read back identically")
        return new
