"""EA Apt front-end screens (.ast archives holding an "Apt Data" movie and an "Apt constant file").

The movie is Flash-style ActionScript bytecode with EA's own opcode numbering (as
documented for SAGE-era EA games by libapt). Every reference inside it is an absolute
offset, so only same-length edits are safe; growing a movie is unsolved (see LEARNINGS.md).

PUSHCONST n / GETNAMEDMEMBER n etc. index the active CONSTANTPOOL, a list of indices into
the constant file, not the constant file itself. pools() finds every pool in the movie.
"""
import bisect
import struct

from bgfa import Archive

FUNC_MAGIC = bytes.fromhex("9876543212345678")  # sits between a function header and its code

# opcode -> (name, operand kind). Kinds: None, "u8", "u16", "u32", "s32", "pool" (two u32),
# "func" (a nested function: 20-byte header, magic, code). Operands of opcodes in ALIGNED
# start at the next 4-byte boundary.
OPS = {
    0x00: "END", 0x04: "NEXTFRAME", 0x05: "PREVFRAME", 0x06: "PLAY", 0x07: "STOP",
    0x08: "TOGGLEQUALITY", 0x09: "STOPSOUNDS", 0x0A: "ADD", 0x0B: "SUBTRACT", 0x0C: "MULTIPLY",
    0x0D: "DIVIDE", 0x0E: "EQUALS", 0x0F: "LESSTHAN", 0x10: "AND", 0x11: "OR", 0x12: "NOT",
    0x13: "STRINGEQUALS", 0x14: "STRINGLENGTH", 0x15: "SUBSTRING", 0x17: "POP", 0x18: "TOINT",
    0x1C: "GETVARIABLE", 0x1D: "SETVARIABLE", 0x21: "STRINGADD", 0x22: "GETPROPERTY",
    0x23: "SETPROPERTY", 0x24: "CLONESPRITE", 0x25: "REMOVESPRITE", 0x26: "TRACE",
    0x27: "STARTDRAG", 0x28: "ENDDRAG", 0x29: "STRINGLESS", 0x2A: "THROW", 0x2B: "CAST",
    0x2C: "IMPLEMENTS", 0x30: "RANDOM", 0x31: "MBSTRINGLENGTH", 0x32: "CHARTOASCII",
    0x33: "ASCIITOCHAR", 0x34: "GETTIME", 0x35: "MBSUBSTRING", 0x36: "MBCHARTOASCII",
    0x37: "MBASCIITOCHAR", 0x3A: "DELETE", 0x3C: "DEFINELOCAL", 0x3D: "CALLFUNCTION",
    0x3E: "RETURN", 0x3F: "MODULO", 0x40: "NEWOBJECT", 0x41: "DEFINELOCAL2", 0x42: "INITARRAY",
    0x43: "INITOBJECT", 0x44: "TYPEOF", 0x45: "TARGETPATH", 0x46: "ENUMERATE", 0x47: "ADD2",
    0x48: "LESS2", 0x49: "EQUALS2", 0x4A: "TONUMBER", 0x4B: "TOSTRING", 0x4C: "PUSHDUPLICATE",
    0x4D: "STACKSWAP", 0x4E: "GETMEMBER", 0x4F: "SETMEMBER", 0x50: "INCREMENT", 0x51: "DECREMENT",
    0x52: "CALLMETHOD", 0x53: "NEWMETHOD", 0x54: "INSTANCEOF", 0x55: "ENUMERATE2",
    0x56: "PUSHTHIS", 0x58: "PUSHGLOBAL", 0x59: "PUSHZERO", 0x5A: "PUSHONE",
    0x5B: "CALLFUNCTIONPOP", 0x5C: "CALLFUNCTION2", 0x5D: "CALLMETHODPOP", 0x5E: "CALLMETHOD2",
    0x60: "BITAND", 0x61: "BITOR", 0x62: "BITXOR", 0x63: "BITLSHIFT", 0x64: "BITRSHIFT",
    0x65: "BITURSHIFT", 0x66: "STRICTEQ", 0x67: "GREATER", 0x68: "STRINGGREATER", 0x69: "EXTENDS",
    0x70: "PUSHTHISVAR", 0x71: "PUSHGLOBALVAR", 0x72: "ZEROVAR", 0x73: "PUSHTRUE",
    0x74: "PUSHFALSE", 0x75: "PUSHNULL", 0x76: "PUSHUNDEFINED", 0x77: "TRACESTART",
    0x81: "GOTOFRAME", 0x83: "GETURL", 0x87: "SETREGISTER", 0x88: "CONSTANTPOOL",
    0x8A: "WAITFORFRAME", 0x8B: "SETTARGET", 0x8C: "GOTOLABEL", 0x8D: "WAITFORFRAMEEXPR",
    0x8E: "DEFINEFUNCTION2", 0x8F: "TRY", 0x94: "WITH", 0x96: "PUSHDATA", 0x99: "BRANCHALWAYS",
    0x9A: "GETURL2", 0x9B: "DEFINEFUNCTION", 0x9D: "BRANCHIFTRUE", 0x9E: "CALLFRAME",
    0x9F: "GOTOFRAME2", 0xA1: "PUSHSTRING", 0xA2: "PUSHCONST8", 0xA3: "PUSHCONST16",
    0xA4: "GETSTRINGVAR", 0xA5: "GETSTRINGMEMBER", 0xA6: "SETSTRINGVAR", 0xA7: "SETSTRINGMEMBER",
    0xAE: "PUSHVALUEOFVAR", 0xAF: "GETNAMEDMEMBER", 0xB0: "CALLNAMEDFUNCPOP",
    0xB1: "CALLNAMEDFUNC", 0xB2: "CALLNAMEDMETHODPOP", 0xB3: "CALLNAMEDMETHOD",
    0xB4: "PUSHFLOAT", 0xB5: "PUSHBYTE", 0xB6: "PUSHSHORT", 0xB7: "PUSHLONG",
    0xB8: "BRANCHIFFALSE", 0xB9: "PUSHREGISTER",
}
OPERAND = {}
OPERAND.update({op: "u8" for op in (0xA2, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3, 0xB5, 0xB9)})
OPERAND.update({op: "u16" for op in (0xA3, 0xB6)})
OPERAND.update({op: "u32" for op in (0x81, 0x83, 0x87, 0x8C, 0x96, 0xA1, 0xA4, 0xA5, 0xA6, 0xA7,
                                     0xB4, 0xB7)})
OPERAND.update({op: "s32" for op in (0x99, 0x9D, 0xB8)})
OPERAND.update({0x88: "pool", 0x8E: "func", 0x9B: "func"})
ALIGNED = {0x81, 0x83, 0x87, 0x88, 0x8C, 0x8E, 0x96, 0x99, 0x9B, 0x9D, 0xA1, 0xA4, 0xA5, 0xA6,
           0xA7, 0xB8}
NAMES_A_CONSTANT = {0xA2, 0xA3, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3}


def _cstr(buf, off):
    if not off or off >= len(buf):
        return ""
    return bytes(buf[off:buf.index(b"\0", off)]).decode("latin-1")


class Screen:
    def __init__(self, path):
        self.path = path
        self.archive = Archive(path)
        self.apt = self.const = None
        for e in self.archive.entries:
            b = self.archive.read(e)
            if b[:8] == b"Apt Data":
                self.apt, self.apt_index = bytearray(b), e["index"]
            elif b[:17] == b"Apt constant file":
                self.const, self.const_index = bytearray(b), e["index"]
        if self.apt is None or self.const is None:
            raise ValueError("%s: not an Apt screen" % path)
        n = struct.unpack_from(">I", self.const, 0x18)[0]
        self.constants = []
        for i in range(n):
            typ, off = struct.unpack_from(">II", self.const, 0x20 + 8 * i)
            self.constants.append(_cstr(self.const, off) if typ == 1 else "<%d>" % typ)

    def save(self, path):
        self.archive.write(path, {self.apt_index: bytes(self.apt), self.const_index: bytes(self.const)})

    # -- reading code ---------------------------------------------------
    def functions(self):
        """[{at, name, nparams, code, size}] for every function body in the movie."""
        out, pos, buf = [], 0, self.apt
        while True:
            m = buf.find(FUNC_MAGIC, pos)
            if m < 0:
                return out
            pos = m + 8
            head = m - 20
            if head < 1:
                continue
            name_off, nparams, _f, _p, size = struct.unpack_from(">5I", buf, head)
            op = head - 1
            while op > 0 and buf[op] == 0:  # back over alignment padding
                op -= 1
            if buf[op] in (0x8E, 0x9B):
                out.append({"at": op, "name": _cstr(buf, name_off), "nparams": nparams,
                            "code": m + 8, "size": size})

    def disassemble(self, start, size):
        """[(offset, opcode, operand)]; nested functions are stepped over (operand = their size)."""
        out, p, end, buf = [], start, start + size, self.apt
        while p < end:
            op, at = buf[p], p
            p += 1
            if op not in OPS:
                raise ValueError("unknown opcode 0x%02X at 0x%X" % (op, at))
            if op in ALIGNED:
                p = (p + 3) & ~3
            kind, arg = OPERAND.get(op), None
            if kind == "func":
                arg = struct.unpack_from(">I", buf, p + 16)[0]
                p += 28 + arg
            elif kind == "pool":
                arg = struct.unpack_from(">I", buf, p)[0]
                p += 8
            elif kind in ("u32", "s32"):
                arg = struct.unpack_from(">I" if kind == "u32" else ">i", buf, p)[0]
                p += 4
            elif kind == "u16":
                arg = struct.unpack_from(">H", buf, p)[0]
                p += 2
            elif kind == "u8":
                arg = buf[p]
                p += 1
            out.append((at, op, arg))
        if p != end:
            raise ValueError("code at 0x%X overran its %d bytes" % (start, size))
        return out

    def pools(self):
        """[(offset of a CONSTANTPOOL op, [constant index, ...])], in movie order."""
        out, p, buf = [], 0, self.apt
        while True:
            p = buf.find(b"\x88", p)
            if p < 0:
                return out
            q = (p + 4) & ~3
            if q + 8 <= len(buf):
                count, pos = struct.unpack_from(">II", buf, q)
                if 0 < count < 20000 and 0 < pos and pos + 4 * count <= len(buf):
                    idx = list(struct.unpack_from(">%dI" % count, buf, pos))
                    if all(i < len(self.constants) for i in idx):
                        out.append((p, idx))
            p += 1

    def pool_at(self, at, pools=None):
        """The constant pool in force at offset `at` (the last one declared before it)."""
        pl = pools if pools is not None else self.pools()
        k = bisect.bisect_right([a for a, _ in pl], at) - 1
        return pl[k][1] if k >= 0 else []
