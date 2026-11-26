"""Live edits: read and write the running game's memory (OpenJam, Windows).

OpenJam maps the Xbox 360's 4 GB address space into the nbajam_ofe.exe process, at
0x100000000 when it can. Data the game loaded from disk sits there big-endian, as on the
console. This finds a loaded file by searching for runs of its bytes, then reads and writes
values at their file offsets.

    python live.py find                 locate ATTRIBDB in the running game
    python live.py get  LABEL           e.g. lebron_james.HeadScale
    python live.py set  LABEL VALUE     write it into the running game (not to disk)
    python live.py hold LABEL VALUE [SECONDS]
                                        keep it written; takes effect from the next match
    python live.py players              players on court and their head scale
    python live.py head PLAYER|all VALUE
                                        change head size mid-match (e.g. head all 3)

Findings (OpenJam build, Nov 2026): ATTRIBDB_BIN is in guest memory with its pointers
fixed up. The game reloads it from disk when a match starts (an editor save while the game
runs is picked up by the next match, no restart needed), and players copy their values
when they're built, so a write shows up at the next match only if it's re-applied after
that reload (`hold`). A write during a match doesn't change the player already on court.
"""
import ctypes
import ctypes.wintypes as wt
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

PROCESS_VM_READ, PROCESS_VM_WRITE, PROCESS_VM_OPERATION, PROCESS_QUERY_INFORMATION = 0x10, 0x20, 0x08, 0x400
MEM_COMMIT = 0x1000
READABLE = {0x02, 0x04, 0x08, 0x20, 0x40, 0x80}  # PAGE_READONLY .. PAGE_EXECUTE_WRITECOPY
k32 = ctypes.WinDLL("kernel32", use_last_error=True)


class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_uint64), ("AllocationBase", ctypes.c_uint64),
                ("AllocationProtect", wt.DWORD), ("PartitionId", wt.WORD), ("RegionSize", ctypes.c_uint64),
                ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD)]


k32.OpenProcess.restype = wt.HANDLE
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_uint64, ctypes.POINTER(MBI), ctypes.c_size_t]
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t,
                                  ctypes.POINTER(ctypes.c_size_t)]
k32.WriteProcessMemory.argtypes = k32.ReadProcessMemory.argtypes


def game_pid():
    out = subprocess.run(["tasklist", "/fi", "imagename eq nbajam_ofe.exe", "/fo", "csv", "/nh"],
                         capture_output=True, text=True).stdout
    for line in out.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if parts and parts[0].lower() == "nbajam_ofe.exe":
            return int(parts[1])
    return None


class Game:
    """The running game's memory."""

    GUEST_LO, GUEST_HI = 0x100000000, 0x300000000

    def __init__(self, pid=None):
        self.pid = pid or game_pid()
        if not self.pid:
            raise RuntimeError("The game isn't running.")
        self.h = k32.OpenProcess(PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_VM_OPERATION |
                                 PROCESS_QUERY_INFORMATION, False, self.pid)
        if not self.h:
            raise OSError(ctypes.get_last_error(), "can't open the game process")

    def regions(self, lo=None, hi=None):
        lo = self.GUEST_LO if lo is None else lo
        hi = self.GUEST_HI if hi is None else hi
        mbi, addr = MBI(), lo
        while addr < hi and k32.VirtualQueryEx(self.h, addr, ctypes.byref(mbi), ctypes.sizeof(mbi)):
            if mbi.State == MEM_COMMIT and (mbi.Protect & 0xFF) in READABLE and not mbi.Protect & 0x100:
                yield mbi.BaseAddress, mbi.RegionSize
            addr = mbi.BaseAddress + mbi.RegionSize

    def read(self, addr, n):
        buf = ctypes.create_string_buffer(n)
        got = ctypes.c_size_t()
        if not k32.ReadProcessMemory(self.h, addr, buf, n, ctypes.byref(got)):
            raise OSError(ctypes.get_last_error(), "read failed at 0x%x" % addr)
        return buf.raw[:got.value]

    def write(self, addr, data):
        got = ctypes.c_size_t()
        if not k32.WriteProcessMemory(self.h, addr, data, len(data), ctypes.byref(got)) or got.value != len(data):
            raise OSError(ctypes.get_last_error(), "write failed at 0x%x" % addr)

    def find_all(self, needle, chunk=16 << 20):
        """Every address where needle occurs in guest memory."""
        out = []
        for base, size in self.regions():
            pos = 0
            while pos < size:
                n = min(chunk, size - pos)
                try:
                    data = self.read(base + pos, n + len(needle) - 1 if pos + n < size else n)
                except OSError:
                    break
                i = data.find(needle)
                while i >= 0:
                    out.append(base + pos + i)
                    i = data.find(needle, i + 1)
                pos += n
        return out


def locate(game, data, probes=30, width=16, quorum=0.4):
    """Addresses where a copy of `data` (a loaded file) starts in memory.

    The game rewrites pointers inside ATTRIBDB when it loads it, so a copy never matches
    byte for byte. Short fragments from across the file vote for where it starts; bases that
    enough fragments agree on are returned. The guest's memory is mirrored every 512 MB, so
    one copy shows up at several addresses (writing one changes them all).
    """
    offs = [off for off in range(64, len(data) - width, max(width, len(data) // probes))
            if len(set(data[off:off + width])) >= width // 2]  # zeros / repeats match everywhere
    # One pass over one copy of memory, looking for a few fragments; each hit proposes a base
    # address, which is then checked against all fragments with small direct reads.
    cands = set()
    for base, size in game.regions():
        if not one_copy(base):
            continue
        try:
            m = game.read(base, size)
        except OSError:
            continue
        for off in offs[:3]:
            w = data[off:off + width]
            i, n = m.find(w), 0
            while i >= 0 and n < 8:
                cands.add(base + i - off)
                i, n = m.find(w, i + 1), n + 1
    out = []
    for c in cands:
        ok = 0
        for off in offs:
            try:
                ok += game.read(c + off, width) == data[off:off + width]
            except OSError:
                pass
        if ok >= quorum * len(offs):
            out.append(c)
    # the same memory is visible every 512 MB
    return sorted({c + k * MIRROR_STEP for c in out for k in range(-3, 4)
                   if Game.GUEST_LO <= c + k * MIRROR_STEP < Game.GUEST_HI and _readable(game, c + k * MIRROR_STEP)
                   and game.read(c + k * MIRROR_STEP + offs[0], width) == data[offs[0]:offs[0] + width]})


MIRROR_STEP = 0x20000000


def one_copy(base):
    """Host 0x1a0000000-0x220000000 is four views of the same 512 MB; scan one of them."""
    return base < 0x1a0000000 or 0x1c0000000 <= base < 0x1e0000000


def _readable(game, addr):
    try:
        game.read(addr, 4)
        return True
    except OSError:
        return False


class LiveAttrib:
    """ATTRIBDB values in the running game, by label (collection.field)."""

    def __init__(self, game, ast_path):
        import jampatch
        self.game = game
        d, v = jampatch._vault(ast_path)
        self.v = v
        self.slots = {label: (buf, off, size) for (_c, _k, _s), (buf, off, size, label)
                      in jampatch.attrib_slots(v).items()}
        bins = locate(game, v.bin)
        if not bins:
            raise RuntimeError("ATTRIBDB isn't in the game's memory (is the game loaded past the title?)")
        self.bin_at = bins
        self._vlt_at = None

    @property
    def vlt_at(self):
        # only needed for VLT values; the game doesn't seem to keep the VLT as-is, so don't
        # pay for the search unless asked
        if self._vlt_at is None:
            self._vlt_at = locate(self.game, self.v.vlt)
        return self._vlt_at

    def addrs(self, label):
        buf, off, size = self.slots[label]
        bases = self.bin_at if buf == "bin" else self.vlt_at
        return [b + off for b in bases], size

    def get(self, label):
        addrs, size = self.addrs(label)
        return [self.game.read(a, size) for a in addrs]

    def set(self, label, raw):
        addrs, size = self.addrs(label)
        if len(raw) != size:
            raise ValueError("%s is %d bytes" % (label, size))
        for a in addrs:
            self.game.write(a, raw)
        return len(addrs)


MIRRORS = (0x80000000, 0xa0000000, 0xc0000000, 0xe0000000)
BIG_HEAD_MULTIPLIER = 0x8214cd70  # guest .rdata float, 1.6: Big Head mode = HeadScale * this
# Player objects (built at match start, guest 0x82817b10): +0xd8 -> the player's ge_gen3player
# record in ATTRIBDB, +0x104 head scale (float, used every frame), +0x108 Big Head flag.
P_LAYOUT, P_HEAD, P_BIGHEAD = 0xd8, 0x104, 0x108
PLAYER_CLASS, REFLECTION_CLASS = 0x8214dd00, 0x8214e1c0  # vtables (the _r twin is the reflection)
HEADSCALE_IN_RECORD = 0x48


def guest_ptrs(host_addr):
    """The guest pointer values that can refer to a host address (memory is mirrored)."""
    low = (host_addr - Game.GUEST_LO) & 0x1fffffff
    return [m | low for m in MIRRORS]


def players_on_court(game, la):
    """[(label, object host address, head scale)] for every player object in memory."""
    import numpy as np
    records = {}
    for label, (buf, off, size) in la.slots.items():
        if buf == "bin" and label.endswith(".HeadScale"):
            for p in guest_ptrs(la.bin_at[0] + off - HEADSCALE_IN_RECORD):
                records[p] = label.rsplit(".", 1)[0]
    found = []
    for base, size in game.regions():
        if not one_copy(base):
            continue
        try:
            m = game.read(base, size)
        except OSError:
            continue
        words = np.frombuffer(m, ">u4", len(m) // 4)
        # player objects start with one of two class pointers; few words in memory match
        for i in np.nonzero((words == PLAYER_CLASS) | (words == REFLECTION_CLASS))[0]:
            o = 4 * int(i)
            if o + P_BIGHEAD >= len(m):
                continue
            rec = struct.unpack(">I", m[o + P_LAYOUT:o + P_LAYOUT + 4])[0]
            head = struct.unpack(">f", m[o + P_HEAD:o + P_HEAD + 4])[0]
            if rec in records and 0.01 < head < 50:
                name = records[rec]
                if words[i] == REFLECTION_CLASS and not name.endswith("_r"):
                    name += "_r"
                found.append((name, base + o, head))
    return found


def main(argv):
    import paths
    g = Game()
    la = LiveAttrib(g, os.path.join(paths.GAME_ROOT or paths.find_game(), paths.ATTRIB_REL))
    if argv[1] == "find":
        print("pid", g.pid, "ATTRIBDB_BIN at", [hex(a) for a in la.bin_at], "VLT at", [hex(a) for a in la.vlt_at])
    elif argv[1] == "get":
        print([r.hex() for r in la.get(argv[2])])
    elif argv[1] == "set":
        n = la.set(argv[2], struct.pack(">f", float(argv[3])))
        print("wrote %s = %s in %d place(s)" % (argv[2], argv[3], n))
    elif argv[1] == "players":
        for name, o, head in players_on_court(g, la):
            print("%-28s object 0x%x  head %.3f" % (name, o, head))
    elif argv[1] == "head":
        # live.py head PLAYER|all VALUE  -- changes heads mid-match
        who, raw = argv[2], struct.pack(">f", float(argv[3]))
        n = 0
        for name, o, head in players_on_court(g, la):
            if who in ("all", name):
                g.write(o + P_HEAD, raw)
                n += 1
                print("%s: %.3f -> %s" % (name, head, argv[3]))
        print("%d player(s) changed" % n)
    elif argv[1] == "hold":
        # The game reloads ATTRIBDB from disk at each match start, and players copy their
        # values when they're built, so a single write is lost. Keep rewriting it instead.
        import time
        raw = struct.pack(">f", float(argv[3]))
        secs = float(argv[4]) if len(argv) > 4 else 600
        addrs, _ = la.addrs(argv[2])
        end = time.time() + secs
        print("holding %s = %s for %ds; start a new match (Ctrl+C to stop)" % (argv[2], argv[3], secs))
        while time.time() < end:
            for a in addrs:
                if g.read(a, len(raw)) != raw:
                    g.write(a, raw)
                    print("  game reloaded it at %s, rewrote" % time.strftime("%H:%M:%S"))
            time.sleep(0.002)


if __name__ == "__main__":
    main(sys.argv)
