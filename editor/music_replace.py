"""Put your own track in place of one of the game's songs, natively (Pathfinder main_stream.mus).

usage: music_replace.py MUS_IN MUS_OUT WAV FIRST_SEG LAST_SEG [--fill loop|silence] [--last-takes-rest]

The title screen plays the title song from segment 1 on: for it use "1 80" (intro_song.py does).
Keep segments at the game's lengths: the game changes song only between segments.
The game times segments by the map (nbajam.mpf), so pass --mpf MPF_IN MPF_OUT as well.

How the music is stored (NBA JAM: On Fire Edition, xenon/audio/music/pathfinder):
  main_stream.mus starts with a table of 12-byte entries from 0x08: (segment << 16, header offset,
  audio offset). Each segment has a 16-byte EA header - codec 5 (EALayer3), channels, 44100 Hz,
  0x40000000 | sample count, then two words kept as they are - and audio blocks: [u32 flags|size,
  u32 samples, EALayer3 granules]; the last block has flag 0x80 and a short sample count, so a
  segment is exactly its header's length; segments are padded to 128 bytes. A song is a run of
  consecutive segments of a couple of seconds; the songs follow the database's eatrax table (ID n
  is the run after ID n-1's; ID 0, the title song, is segments 0-80).

What this does: cuts the WAV (any rate: resampled to 44.1 kHz stereo) into pieces exactly as long
as the song's segments, encodes each like the originals were (ffmpeg's LAME to MP3, then the
ealayer3 tool's -E to EALayer3), trims the blocks to the exact length and writes the file again with
every segment's audio in table order (the new ones in place of the old), the table and the map
pointing at them. Out of order - new audio appended at the end - the game played the moved segment
in place of the match music. If the
track is shorter than the song it is played again (--fill loop, the default) or followed by
silence.

Needs ffmpeg (on the PATH, FFMPEG, or beside the editor) and ealayer3.exe (EALAYER3, beside this file,
or inside the packaged editor).
"""
import os
import struct
import subprocess
import sys
import tempfile

RATE = 44100


def segments(data):
    ents, o = [], 8
    while True:
        a, h, s = struct.unpack_from(">III", data, o)
        if not (0x8000 <= h < 0x20000):
            break
        ents.append((o, h, s))
        o += 12
    return ents


def seg_samples(data, h):
    return struct.unpack_from(">I", data, h + 4)[0] & 0x1FFFFFFF


def seg_size(data, s):
    """Bytes of a segment's audio: its blocks, up to and including the one flagged 0x80."""
    o = s
    while True:
        a = struct.unpack_from(">I", data, o)[0]
        if (a & 0xFFFFFF) < 8:
            raise RuntimeError(f"bad block at 0x{o:X}")
        o += a & 0xFFFFFF
        if a >> 24 == 0x80:
            return o - s


def in_order(data):
    """The file rebuilt with every segment's audio in table order (each padded to 128 bytes), as the
    game's own file is: new audio appended at the end and pointed at is NOT enough - the game then
    plays a moved segment (the title song's segment 0) in place of the match music. Returns the new
    file and each segment's new audio offset."""
    ents = segments(data)
    first = min(s for _, _, s in ents)
    out = bytearray(data[:first])
    offs = []
    for o, h, s in ents:
        while len(out) % 128:
            out.append(0)
        offs.append(len(out))
        out += data[s:s + seg_size(data, s)]
        struct.pack_into(">I", out, o + 8, offs[-1])
    while len(out) % 128:
        out.append(0)
    return out, offs


# No console windows from the packaged editor (a windowed exe).
NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}


def _beside_us(name):
    """Where a helper exe can be: in the packaged editor, beside the editor's exe, beside this file."""
    for d in (getattr(sys, "_MEIPASS", None), os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else None,
              os.path.dirname(os.path.abspath(__file__))):
        if d and os.path.isfile(os.path.join(d, name)):
            return os.path.join(d, name)
    return None


def find_ffmpeg():
    import shutil
    found = os.environ.get("FFMPEG") or shutil.which("ffmpeg") or _beside_us("ffmpeg.exe")
    if not found:
        raise RuntimeError("ffmpeg is needed to read the song. Install it (in a terminal: winget install ffmpeg), "
                           "or put ffmpeg.exe beside the editor, then try again.")
    return found


def find_ealayer3():
    found = os.environ.get("EALAYER3") or _beside_us("ealayer3.exe")
    if not found:
        raise RuntimeError("ealayer3.exe (the game's music encoder) is missing.")
    return found


def pcm_of(wav, tmp):
    raw = os.path.join(tmp, "track.raw")
    subprocess.run([find_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", wav, "-ar", str(RATE), "-ac", "2",
                    "-f", "s16le", raw], check=True, **NO_WINDOW)
    return open(raw, "rb").read()


def encode(pcm, tmp, ealayer3, n):
    raw, mp3 = os.path.join(tmp, f"s{n}.raw"), os.path.join(tmp, f"s{n}.mp3")
    open(raw, "wb").write(pcm)
    subprocess.run([find_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "s16le", "-ar", str(RATE), "-ac", "2",
                    "-i", raw, "-c:a", "libmp3lame", "-b:a", "192k", "-write_xing", "0", "-id3v2_version", "0", mp3],
                   check=True, **NO_WINDOW)
    subprocess.run([ealayer3, "-E", mp3, "--two-files", "-b-"], check=True, cwd=tmp, capture_output=True, **NO_WINDOW)
    body = open(mp3[:-4] + ".ealayer3", "rb").read()
    return body


def trim(body, want):
    """The encoder's blocks, cut to exactly `want` samples (the last one flagged 0x80)."""
    out, got, o = bytearray(), 0, 0
    while o < len(body):
        a, n = struct.unpack_from(">II", body, o)
        size = a & 0xFFFFFF
        if size < 8:
            break
        block = bytearray(body[o:o + size])
        o += size
        if got + n >= want or o >= len(body):
            n = want - got
            struct.pack_into(">II", block, 0, 0x80000000 | size, n)
            out += block
            got += n
            break
        struct.pack_into(">I", block, 0, size)   # (no flags on the others)
        out += block
        got += n
    if got != want:
        raise RuntimeError(f"encoded {got} samples for a {want}-sample segment")
    return bytes(out)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    fill = "loop"
    mpf = None   # --mpf IN OUT: the map (nbajam.mpf) gets the new segments' offsets and durations
    if "--mpf" in args:
        i = args.index("--mpf")
        mpf = (args[i + 1], args[i + 2])
        del args[i:i + 3]
    rest = "--last-takes-rest" in args   # the last segment gets all of the track that's left
    if rest:
        args.remove("--last-takes-rest")
    if "--fill" in args:
        i = args.index("--fill")
        fill = args[i + 1]
        del args[i:i + 2]
    mus_in, mus_out, wav, first, last = args[0], args[1], args[2], int(args[3]), int(args[4])
    ealayer3 = find_ealayer3()
    data = bytearray(open(mus_in, "rb").read())
    ents = segments(data)
    lengths = [seg_samples(data, ents[i][1]) for i in range(first, last + 1)]
    total = sum(lengths)
    with tempfile.TemporaryDirectory() as tmp:
        pcm = pcm_of(wav, tmp)
        if rest:   # e.g. the title screen, which loops only the song's first two segments
            lengths[-1] = max(1152, len(pcm) // 4 - sum(lengths[:-1]))
            total = sum(lengths)
        frames = len(pcm) // 4
        print(f"track {frames / RATE:.1f} s for a song of {total / RATE:.1f} s ({len(lengths)} segments)")
        if fill == "loop":
            while len(pcm) // 4 < total:
                pcm += pcm[:min(len(pcm), (total - len(pcm) // 4) * 4)]
        else:
            # "Silence" as +-1 (of 32767): inaudible, but the encoder makes no frames from exact zeros.
            import random
            n = max(0, total - len(pcm) // 4) * 2
            rnd = random.Random(1)
            pcm += struct.pack(f"<{n}h", *(rnd.choice((-1, 1)) for _ in range(n)))
        at = 0
        placed = []
        for k, n in enumerate(lengths):
            seg = first + k
            body = trim(encode(pcm[at * 4:(at + n) * 4], tmp, ealayer3, k), n)
            at += n
            while len(data) % 128:
                data.append(0)
            off = len(data)
            data += body
            o, h, _ = ents[seg]
            struct.pack_into(">I", data, o + 8, off)                          # the table: new audio
            placed.append((seg, off, n))
            word = struct.unpack_from(">I", data, h + 4)[0]
            struct.pack_into(">I", data, h + 4, (word & 0xE0000000) | n)     # (same length)
            if k % 10 == 0:
                print(f"  segment {seg}: {n} samples, {len(body)} bytes")
    data, offs = in_order(data)
    placed = [(seg, offs[seg], n) for seg, _, n in placed]
    if mpf:
        # The map's samples table (offset at 0x34, end at 0x38): 8-byte entries, one per segment -
        # [audio offset / 128, duration in ms]. The game times a segment by this duration.
        m = bytearray(open(mpf[0], "rb").read())
        if m[:4] != b"PFDx":
            raise RuntimeError("not a PFDx map")
        table, end = struct.unpack_from(">II", m, 0x34)
        for seg, off in enumerate(offs):   # every segment moved: the offsets of all of them
            struct.pack_into(">I", m, table + seg * 8, off // 128)
        for seg, off, n in placed:
            e = table + seg * 8
            if e + 8 > end:
                raise RuntimeError(f"segment {seg} isn't in the map")
            struct.pack_into(">II", m, e, off // 128, round(n * 1000 / RATE))
        tmp_mpf = mpf[1] + ".tmp"
        open(tmp_mpf, "wb").write(m)
        os.replace(tmp_mpf, mpf[1])
        print(f"wrote {mpf[1]} ({len(placed)} durations)")
    tmp_out = mus_out + ".tmp"
    open(tmp_out, "wb").write(data)
    os.replace(tmp_out, mus_out)
    print(f"wrote {mus_out} ({len(data) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
