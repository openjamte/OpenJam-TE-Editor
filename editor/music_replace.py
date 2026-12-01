"""Put your own track in place of one of the game's songs, natively (Pathfinder main_stream.mus).

usage: music_replace.py MUS_IN MUS_OUT WAV FIRST_SEG LAST_SEG [--fill loop|silence] [--last-takes-rest]

The title screen loops only the title song's first two segments (0 and 1): for it use
"0 1 --last-takes-rest", which puts the whole track in them (segment 1 as long as it needs).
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
ealayer3 tool's -E to EALayer3), trims the blocks to the exact length, appends the new segments at
the end of the file and points the table at them. Everything else in the file is untouched. If the
track is shorter than the song it is played again (--fill loop, the default) or followed by
silence.

Needs ffmpeg on the PATH and ealayer3.exe (EALAYER3 environment variable, or beside this file).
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


def pcm_of(wav, tmp):
    raw = os.path.join(tmp, "track.raw")
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", wav, "-ar", str(RATE), "-ac", "2",
                    "-f", "s16le", raw], check=True)
    return open(raw, "rb").read()


def encode(pcm, tmp, ealayer3, n):
    raw, mp3 = os.path.join(tmp, f"s{n}.raw"), os.path.join(tmp, f"s{n}.mp3")
    open(raw, "wb").write(pcm)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "s16le", "-ar", str(RATE), "-ac", "2",
                    "-i", raw, "-c:a", "libmp3lame", "-b:a", "192k", "-write_xing", "0", "-id3v2_version", "0", mp3],
                   check=True)
    subprocess.run([ealayer3, "-E", mp3, "--two-files", "-b-"], check=True, cwd=tmp, capture_output=True)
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


def main():
    args = sys.argv[1:]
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
    ealayer3 = os.environ.get("EALAYER3") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "ealayer3.exe")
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
    while len(data) % 128:
        data.append(0)
    if mpf:
        # The map's samples table (offset at 0x34, end at 0x38): 8-byte entries, one per segment -
        # [audio offset / 128, duration in ms]. The game times a segment by this duration.
        m = bytearray(open(mpf[0], "rb").read())
        if m[:4] != b"PFDx":
            raise RuntimeError("not a PFDx map")
        table, end = struct.unpack_from(">II", m, 0x34)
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
