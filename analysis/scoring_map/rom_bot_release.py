"""The ROM bot's release (docs/ROM_BOT_PLAN.md): patch files for the original NHL '94 ROM (never the ROM itself), instructions and credits, zipped.

python rom_bot_release.py VERSION ORIGINAL_ROM OUT_FOLDER NAME=BUILT_ROM ...
  (the original Genesis or SNES ROM: the README, the checksum and the names follow it)
  e.g. 3 nhl94.bin release "ROM Bot 3=ROMBot3.bin" "ROM Bot 3 faster=ROMBot3_faster.bin"

Each built ROM gets its header's checksum, then a BPS patch: unchanged and moved parts of the original are written as places in the
original, so the patch holds only new bytes, and it carries the checksums of both ROMs, so a patcher refuses a wrong original. Every patch is
applied again here and must give the ROM back. The patched ROMs land in OUT_FOLDER/roms, for the last tests; they aren't in the zip."""
import sys
import zipfile
import zlib
from pathlib import Path

README = Path(__file__).parent / "romhacks" / "rombot94" / "README.txt"
KEY = 12


def number(n):
    out = bytearray()
    while True:
        x, n = n & 0x7F, n >> 7
        if not n:
            out.append(x | 0x80)
            return bytes(out)
        out.append(x)
        n -= 1


def same(a, i, b, j):
    n, m = 0, min(len(a) - i, len(b) - j)
    while n < m and a[i + n] == b[j + n]:
        n += 1
    return n


def make(s, t):
    """A BPS patch from s to t, and how many new bytes it holds."""
    index = {}
    for i in range(len(s) - KEY, -1, -1):
        index.setdefault(s[i:i + KEY], []).append(i)
    out, lit, at, back, new = bytearray(b"BPS1" + number(len(s)) + number(len(t)) + number(0)), bytearray(), 0, 0, 0

    def flush():
        nonlocal new
        if lit:
            out.extend(number(len(lit) - 1 << 2 | 1) + lit)
            new += len(lit)
            lit.clear()

    def jump(d):
        return number(abs(d) << 1 | (d < 0))
    o = 0
    while o < len(t):
        n = same(s, o, t, o)
        if n >= 4 or n and o + n == len(t):
            flush()
            out += number(n - 1 << 2)
            o += n
            continue
        n = same(t, o - 1, t, o) if o else 0        # a fill: the byte before, over and over
        if n >= 16:
            flush()
            out += number(n - 1 << 2 | 3) + jump(o - 1 - back)
            back = o - 1 + n
            o += n
            continue
        n, i = max(((same(s, i, t, o), i) for i in index.get(t[o:o + KEY], [])[:64]), default=(0, 0))
        if n >= KEY:
            flush()
            out += number(n - 1 << 2 | 2) + jump(i - at)
            at = i + n
            o += n
            continue
        lit.append(t[o])
        o += 1
    flush()
    out += zlib.crc32(s).to_bytes(4, "little") + zlib.crc32(t).to_bytes(4, "little")
    return bytes(out + zlib.crc32(out).to_bytes(4, "little")), new


def apply(p, s):
    assert p[:4] == b"BPS1" and zlib.crc32(p[:-4]).to_bytes(4, "little") == p[-4:]
    i = 4

    def read():
        nonlocal i
        n, shift = 0, 1
        while True:
            x = p[i]
            i += 1
            n += (x & 0x7F) * shift
            if x & 0x80:
                return n
            shift <<= 7
            n += shift
    assert read() == len(s)
    size = read()
    skip = read()
    i += skip
    t, at, back = bytearray(), 0, 0
    while i < len(p) - 12:
        c = read()
        n, kind = (c >> 2) + 1, c & 3
        if kind == 0:
            t += s[len(t):len(t) + n]
        elif kind == 1:
            t += p[i:i + n]
            i += n
        else:
            d = read()
            d = -(d >> 1) if d & 1 else d >> 1
            if kind == 2:
                at += d
                t += s[at:at + n]
                at += n
            else:
                back += d
                for _ in range(n):
                    t.append(t[back])
                    back += 1
    assert len(t) == size and zlib.crc32(s).to_bytes(4, "little") == p[-12:-8] and zlib.crc32(t).to_bytes(4, "little") == p[-8:-4]
    return bytes(t)


def main(version, original, out, *builds):
    s, out = Path(original).read_bytes(), Path(out)
    snes = zlib.crc32(s) == 0x42212A77
    assert snes or zlib.crc32(s) == 0x9438F5DD, "not the original NHL '94"
    readme, what = (README.parent.parent / "rombot94s" / "README.txt", "SNES ROM Bot") if snes else (README, "ROM Bot")
    (out / "roms").mkdir(parents=True, exist_ok=True)
    files = {}
    for b in builds:
        name, rom = b.split("=", 1)
        t = bytearray(Path(rom).read_bytes())
        if snes:                                     # the header's checksum and its complement (2 MB: every byte once)
            t[0x7FDC:0x7FE0] = b"\xFF\xFF\x00\x00"
            c = sum(t) & 0xFFFF
            t[0x7FDC:0x7FE0] = (c ^ 0xFFFF).to_bytes(2, "little") + c.to_bytes(2, "little")
        else:
            t[0x18E:0x190] = (sum(int.from_bytes(t[i:i + 2], "big") for i in range(0x200, len(t), 2)) & 0xFFFF).to_bytes(2, "big")
        p, new = make(s, bytes(t))
        assert apply(p, s) == t
        (out / "roms" / (name + (".sfc" if snes else ".bin"))).write_bytes(t)
        files[f"{name}.bps"] = p
        print(f"{name}: patch {len(p)} bytes, {new} of them new; applied to the original it gives the ROM back")
    files["README.txt"] = readme.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\n", "\r\n").encode()
    z = out / f"{what} {version}.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
        for name, data in files.items():
            f.writestr(name, data)
    print(z.name, z.stat().st_size, "bytes")


if __name__ == "__main__":
    main(*sys.argv[1:])
