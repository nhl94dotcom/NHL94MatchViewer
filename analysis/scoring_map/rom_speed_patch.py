"""The Genesis speed-up as a patch for other NHL '94 ROMs (for NOSE4Web): abdulahmad's faster copies of the game's busiest routines
(github.com/abdulahmad/NHL94Genesis, mods/speed, with permission), one block that runs at any even address, eight pieces that go in one by one.
The mod itself fits its copies to the other mods while it builds; a patch can't, so a piece goes in only where the ROM's own routine is the
original, but for a few places that are carried over into the copy: values (a table's address, a delay) and calls put there by a ROM's options.

python rom_speed_patch.py build STOCK_DISASM_COPY FAST OUT     FAST: modsrc/speed as the mod's build made it for the stock game (node tools/build.js
  --mods speed), the copy then built stock again. Writes OUT/speed.bin (the block), speed.json (each piece: its hook, what must be the original, what
  is carried), speed.sym.
python rom_speed_patch.py apply OUT ROM NEW_ROM ADDRESS|off [--grow=SIZE] [--only=PIECE,...]     every piece the ROM allows; says which were left
  out and why. To go in after everything else (the ROM bot too).
python rom_speed_patch.py survey OUT ROM ...     which pieces each ROM would take, by kind of ROM.
python rom_speed_patch.py pack OUT RETAIL ZIP     the block, the list, a README with the credits and the CRC32 of retail with only this in.
Checks: gen_speed_patch_check.py."""
import json
import re
import subprocess
import sys
import zlib
from pathlib import Path

from rom_bot_check import symbols

VERSION, MARK = 1, b"SPEEDH94"
BASE = 0x100000
FILES = ["speedpieces94.asm", "replay94.asm", "collide94.asm", "logic94.asm", "crowd94.asm", "accel94.asm", "addframe94.asm"]
# piece, routine, the fast copy, bytes its hook takes
PIECES = [("updateplayers", "FastUpdatePlayers", 6), ("checkcoll", "FastCheckColl", 10), ("checkplcoll", "FastCheckPlColl", 6), ("checkcx", "FastCheckCx", 6),
          ("addframe2", "FastAddFrame2", 8), ("showcrowd", "FastShowCrowd", 6), ("updatereplay", "FastUpdateReplay", 6), ("playeracc", "FastPlayerAcc", 6)]
NOP = b"\x4e\x71"


def source(fast):
    t = {f: (Path(fast) / f).read_text(encoding="latin-1").replace("\r\n", "\n") for f in FILES}

    def swap(f, a, b, n=1):
        assert t[f].count(a) == n, (f, a, t[f].count(a))
        t[f] = t[f].replace(a, b)
    # each piece stands alone: one fast copy reaches another through the game's own entry, hooked or not
    swap("collide94.asm", "\tbsr.w\tFastCheckPlColl", "\tjsr\t(checkplcoll).l")
    swap("logic94.asm", "\tjsr\t(FastCheckColl).l", "\tjsr\t(checkcoll).l")
    # and nothing holds an address in the block
    swap("addframe94.asm", "\tjsr\t(SpeedFast).l", "\tbsr.w\tSpeedFast")
    swap("addframe94.asm", "(SpeedAF2Loop).l", "(addframe2_loop).l")
    swap("crowd94.asm", "\tlea\tSpeedCrowdP,a2", "\tlea\tSpeedCrowdP(pc),a2")
    swap("crowd94.asm", "\tlea\tSpeedCrowdG,a2", "\tlea\tSpeedCrowdG(pc),a2")
    return "".join(t[f] + "\n\teven\n" for f in FILES)


def build(disasm, fast, out):
    disasm, out = Path(disasm).resolve(), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    src, obj = disasm / "src", disasm / "output" / "obj"
    retail, stock = (disasm / "output" / "nhl94.bin").read_bytes(), symbols(obj / "nhl94.sym")
    assert zlib.crc32(retail) == 0x9438F5DD
    names = sorted((a, n) for n, a in stock.items() if a < 0x100000 and "." not in n)

    def region(name):
        a = stock[name.lower()]
        return a, next(x for x, _ in names if x > a)

    def after(start, code, n=0):                     # the place of some code in the original, from a routine's start on
        b = bytes.fromhex(code)
        i = retail.index(b, start)
        assert i - start < 0x600
        return i + n
    af, af_end = region("addframe2")
    loop = after(af, "3F00302B0006024007FF")         # .sloop: move.w d0,-(sp) / move.w frame(a3),d0 / andi.w #$7FF,d0
    (src / "rs_block.asm").write_text(f"addframe2_loop\tequ\t${loop:X}\n" + source(fast), encoding="latin-1", newline="\r\n")
    top = (src / "nhl94.asm").read_text(encoding="latin-1")
    args = (obj / "nhl94.rsp").read_text(encoding="latin-1").replace("CHECKSUM=1", "CHECKSUM=0")
    args = args[:args.rindex("nhl94.asm")]
    blocks = {}
    for base in (BASE, 0x100002, 0x13A7F6, 0x2C0C0E):
        (src / "rs_top.asm").write_text(top + f"\n\tdcb.b\t${base:X}-*,$FF\nRsStart\n\tdc.b\t'{MARK.decode()}'\n\tdc.b\t{VERSION},0\n\tinclude\trs_block.asm\n"
                                        "\teven\nRsEnd\n", encoding="latin-1", newline="\r\n")
        o = "..\\output\\obj\\rs"
        (obj / "rs.rsp").write_text(args + f"rs_top.asm,{o}.raw.bin,{o},{o}", encoding="latin-1")
        (obj / "rs.raw.bin").unlink(missing_ok=True)
        r = subprocess.run([str(disasm / "assembler" / "Assembler.exe"), "@..\\output\\obj\\rs.rsp"], cwd=src, capture_output=True, text=True)
        assert (obj / "rs.raw.bin").exists() and "\n0 error" in r.stdout + r.stderr, (r.stdout + r.stderr)[-3000:]
        sym, raw = symbols(obj / "rs.sym"), (obj / "rs.raw.bin").read_bytes()
        assert sym["rsstart"] == base and sym["rsend"] <= len(raw)
        blocks[base] = raw[base:sym["rsend"]]
        if base == BASE:
            first = sym
    b = blocks[BASE]
    print(f"{len(b)} bytes; at {len(blocks)} addresses:", "the same" if len(set(blocks.values())) == 1 else "DIFFERENT")
    assert len(set(blocks.values())) == 1 and b[:10] == MARK + bytes((VERSION, 0))
    at = {f: first[f.lower()] - BASE for _, f, _ in PIECES}
    starts = sorted([v for v in at.values()] + [len(b)])

    def there(piece, a, n, around=(0, 0)):           # where a stretch of the original is in the piece's copy
        s = at[next(f for p, f, _ in PIECES if p == piece)]
        e = next(x for x in starts if x > s)
        code = retail[a - around[0]:a + n + around[1]]
        assert b[s:e].count(code) == 1, (piece, hex(a), b[s:e].count(code))
        return s + b[s:e].index(code) + around[0]
    up, ua, gh, cc, pa, ta = (stock[x] for x in ("updateplayers", "updateanim", "gethot", "checkcx", "playeracc", "showcrowd"))
    crowd = stock["crowdsprites"]
    cx = [(cc, after(cc, "CBC5")), (after(cc, "4CDF0FFF4E75"), after(cc, "4CDF0FFF4E75") + 6)]       # its early tests and its way out
    needs = {"updateplayers": [region("updateplayers"), region("updateanim"), region("loadTeamStruct")],
             "checkcoll": [region("checkcoll"), region("GetHot"), region("checkwallcoll")],
             "checkplcoll": [region("checkplcoll")] + cx, "checkcx": cx,
             "addframe2": [(af, after(loop, "48E7F800") if retail.find(bytes.fromhex("48E7F800"), loop, af_end) > 0 else after(loop, "48A7F800")),
                           (after(loop, "301F48A7E000"), af_end)],
             "showcrowd": [region("showcrowd"), (crowd, crowd + 0x2D5A)],
             "updatereplay": [region("updatereplay")], "playeracc": [region("playeracc"), region("getpde")]}
    values, calls = {p: [] for p, _, _ in PIECES}, {p: [] for p, _, _ in PIECES}

    def value(piece, a, n, what, around=(2, 0)):
        values[piece].append(dict(what=what, address=a, size=n, block=there(piece, a, n, around)))
    i = after(up, "31FC1111BF06")
    value("updateplayers", i + 2, 2, "the A / B hold timers' start", (2, 8))
    value("updateplayers", i + 8, 2, "the same, pads 3 and 4", (8, 2))
    i = after(up, "7409")
    value("updateplayers", i + 1, 1, "the puck's friction", (1, 4))
    value("updateplayers", after(ua, "207C") + 2, 4, "the animations' table")
    value("checkcoll", after(gh, "227C") + 2, 4, "the sticks' hot points' table")
    value("addframe2", after(af, "247C") + 2, 4, "the sprite frames' table")
    value("playeracc", after(pa, "04400021") + 2, 2, "the energy a shift takes")
    slow = after(up, "302B0028", 0)                  # slowing down: Xvel, then Yvel, to the end of sub.w d0,Yvel(a3)
    end = after(slow, "916B002A", 4)
    calls["updateplayers"] += [dict(what="slowing down", address=slow, size=end - slow, block=there("updateplayers", slow, end - slow), kind="whole"),
                               dict(what="the falling-down flag cleared", address=after(ua, "08AB00050064"), size=6,
                                    block=there("updateplayers", after(ua, "08AB00050064"), 6), kind="whole")]
    joy = after(up, "7802") - 4                      # bsr.w ReadJoy2 / moveq #2,d4: a call there (the ROM bot's) becomes the copy's jsr
    s = at["FastUpdatePlayers"]
    k = b.index(b"\x4e\xb9" + stock["readjoy2"].to_bytes(4, "big") + b"\x78\x02", s)
    calls["updateplayers"].append(dict(what="pad 2 read", address=joy, size=6, block=k, kind="address"))
    for what, code in ("setsflags8bit1 called", "4EB9000FEF66"), ("PlaceBoardFall called", "4EB9000FEB54"):      # they move when code is added before them
        i = after(up, code)
        calls["updateplayers"].append(dict(what=what, address=i, size=6, block=there("updateplayers", i, 6), kind="address"))
    info = dict(version=VERSION, size=len(b), pieces=[])
    for p, f, n in PIECES:
        a = stock[p]
        info["pieces"].append(dict(name=p, address=a, old=retail[a:a + n].hex(), entry=at[f], original=[[x, y - x, f"{zlib.crc32(retail[x:y]):08X}"] for x, y in needs[p]],
                                   values=values[p], calls=calls[p]))
    refs = sorted({int.from_bytes(b[i + 2:i + 6], "big") for i in range(0, len(b) - 5, 2) if b[i:i + 2] in (b"\x4e\xb9", b"\x4e\xf9") and b[i + 2] < 0x10})
    where = {a: n for n, a in stock.items() if "." not in n}
    info["game_routines_called"] = {where.get(a, hex(a)): a for a in refs}
    json.dump(info, open(out / "speed.json", "w"), indent=1)
    (out / "speed.bin").write_bytes(b)
    (out / "speed.sym").write_bytes((obj / "nhl94.sym").read_bytes())
    (out / "original.bin").write_bytes(retail)       # (ours only: apply compares with it; the public list has CRC32s)
    for q in info["pieces"]:
        print(f"  ${q['address']:06X} {q['name']:14s} copy at +${q['entry']:X}, {sum(n for _, n, _ in q['original'])} bytes to be the original, "
              f"{len(q['values'])} values and {len(q['calls'])} calls carried")
    print("  calls into the game:", info["game_routines_called"])


def fits(rom, orig, q):
    """The bytes to carry into the block for this piece, or why it stays out."""
    rom, carry, free = bytes(rom), [], set()
    for v in q["values"]:
        free |= set(range(v["address"], v["address"] + v["size"]))
        carry.append((v["block"], rom[v["address"]:v["address"] + v["size"]], v["what"], v["address"]))
    for c in q["calls"]:
        a, n = c["address"], c["size"]
        now = rom[a:a + n]
        if now == orig[a:a + n]:
            continue
        # a call to a routine anywhere (it must come back with rts and not look at the stack above it), then nops
        if now[:2] != b"\x4e\xb9" or len(now) > 6 and set(now[i:i + 2] for i in range(6, n, 2)) != {NOP}:
            return None, f"{c['what']} (${a:X}) is changed in a way that can't be carried"
        free |= set(range(a, a + n))
        carry.append((c["block"], now, c["what"], a) if c["kind"] == "whole" else (c["block"], now[:6], c["what"], a))
    for a, n, _ in q["original"]:
        bad = [i for i in range(a, a + n) if rom[i] != orig[i] and i not in free]
        if bad:
            return None, f"${bad[0]:X}-${bad[-1]:X} isn't the original"
    return carry, ""


def put(folder, rom, base, only=None, grow=0):
    folder = Path(folder)
    block, info, orig = bytearray((folder / "speed.bin").read_bytes()), json.load(open(folder / "speed.json")), (folder / "original.bin").read_bytes()
    r = bytearray(rom)
    if base == "off":
        base = r.index(MARK)
        for q in info["pieces"]:
            a, n = q["address"], len(q["old"]) // 2
            if r[a:a + 6] == b"\x4e\xf9" + (base + q["entry"]).to_bytes(4, "big"):
                r[a:a + n] = bytes.fromhex(q["old"])
        r[base:base + len(block)] = b"\xff" * len(block)
        says = []
    else:
        if grow:
            r += b"\xff" * (grow - len(r))
            r[0x1A4:0x1A8] = (len(r) - 1).to_bytes(4, "big")
        assert base % 2 == 0 and base + len(block) <= len(r) and MARK not in r
        assert set(r[base:base + len(block)]) <= {0xFF} or set(r[base:base + len(block)]) <= {0}, "no room there"
        says = []
        for k, q in enumerate(info["pieces"]):
            carry, why = fits(r, orig, q) if not only or q["name"] in only else (None, "not asked for")
            if carry is None:
                says.append((q["name"], False, why))
                continue
            moved = []
            for at, new, what, a in carry:
                if block[at:at + len(new)] != new:
                    moved.append(f"{what} ({new[:6].hex()})")
                    block[at:at + len(new)] = new
            says.append((q["name"], True, ", ".join(moved)))
            block[9] |= 1 << k                       # which pieces are in
        for q, (_, yes, _) in zip(info["pieces"], says):
            if yes:
                a, n = q["address"], len(q["old"]) // 2
                r[a:a + n] = b"\x4e\xf9" + (base + q["entry"]).to_bytes(4, "big") + NOP * ((n - 6) // 2)
        r[base:base + len(block)] = block
    if r[0x300:0x306] == bytes.fromhex("4eb9000ffac0") and base != "off":     # the power-on check of the ROM's sum
        r[0x300:0x306] = NOP * 3
    r[0x18E:0x190] = (sum(int.from_bytes(r[i:i + 2], "big") for i in range(0x200, len(r), 2)) & 0xFFFF).to_bytes(2, "big")
    return bytes(r), says


def survey(folder, roms):
    info, orig = json.load(open(Path(folder) / "speed.json")), (Path(folder) / "original.bin").read_bytes()
    seen, kinds = set(), {}
    for p in roms:
        r = Path(p).read_bytes()
        c = zlib.crc32(r)
        if c in seen or len(r) < 0x100000 or sum(r[i] == orig[i] for i in range(0x4000, 0x20000, 7)) < 0.7 * 16384:
            continue
        seen.add(c)
        k = tuple((q["name"], f[0] is not None, f[1]) for q in info["pieces"] for f in [fits(r, orig, q)])
        kinds.setdefault(k, []).append(Path(p).name)
    for k, v in sorted(kinds.items(), key=lambda x: -len(x[1])):
        out = [(n, w) for n, y, w in k if not y]
        print(len(v), "ROMs:", "all eight pieces" if not out else f"{8 - len(out)} pieces, without {out}", "|", ", ".join(v[:3]))


def pack(folder, retail, out):
    import zipfile
    info = json.load(open(folder / "speed.json"))
    L = [f"The speed-up as a patch for NHL '94 Genesis ROMs (NHL94 Match Viewer project), version {VERSION}.", "",
         "Faster copies of the game's busiest routines, by abdulahmad (Abdul Ahmad), from his disassembly's mods/speed. The game does the same things;",
         "fewer of its steps come late.", "",
         f"speed.bin: the block, {info['size']} bytes, for any even address. RAM: none. From its start: +0 the marker {MARK.decode()}, +8 the version,",
         "+9 which pieces are in (bit 0 the first below; to be filled in; nothing reads it).", "",
         "It goes in AFTER every other option, the ROM bot too, and comes out first: it copies what the options left in the routines.", "",
         "Eight pieces, each on its own. For each one:",
         "  1. Its 'original' ranges must hold retail's bytes (CRC32 given), but for its 'values' and 'calls'. If not, leave this piece out: the game's",
         "     own routine goes on running, and the other pieces don't need it.",
         "  2. Copy each of its values from the ROM into the block (the same bytes if nothing changed them).",
         "  3. A call place holds either retail's bytes, or 4EB9 and an address (then nops to its end): copy it into the block; for 'pad 2 read' the first 6",
         "     bytes only. Anything else there: leave the piece out. A routine called from there must return with rts and not look at the stack above it.",
         "  4. Hook: 4EF9 and the long of start + the copy's offset, then 4E71s to the length of the bytes shown.",
         "To take it out: the hooks' bytes back, the block blanked.", ""]
    for q in info["pieces"]:
        L.append(f"${q['address']:06X} {q['name']}: {q['old']} -> 4EF9 + the long of start+${q['entry']:X}")
        L += [f"    original: ${a:06X}, {n} bytes, CRC32 {c}" + ("" if not any(a <= v["address"] < a + n for v in q["values"] + q["calls"]) else " (with its values and calls as retail's)")
              for a, n, c in q["original"]]
        L += [f"    value: ${v['address']:06X}, {v['size']} byte{'s' * (v['size'] > 1)} -> start+${v['block']:X}   {v['what']}" for v in q["values"]]
        L += [f"    call:  ${v['address']:06X}, {v['size']} bytes -> start+${v['block']:X}   {v['what']}" for v in q["calls"]]
    L += ["", "Routines of the game's that the block calls by address: " + ", ".join(f"{n} ${a:X}" for n, a in info["game_routines_called"].items()), "",
          f"Retail with only this in: 2 MB filled with $FF, the block at ${BASE:X}, header end $1FFFFF, the power-on sum check at $300 blanked (3 x 4E71),",
          f"byte +9 $FF, the header's checksum set: CRC32 {zlib.crc32(put(folder, retail, BASE, None, 0x200000)[0]):08X}.", "",
          "Credits (a condition of its use): the fast routines are abdulahmad's (Abdul Ahmad's), https://github.com/abdulahmad/NHL94Genesis, with permission.",
          "That project credits chaos, StaticEck, McMarkis (Mhopkinsinc) and Drezz, with special thanks to smozoma and kingraph.", ""]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", "\r\n".join(L))
        z.write(folder / "speed.bin", "speed.bin")
        z.write(folder / "speed.json", "speed.json")
    print("\n".join(L))


def main():
    a = [x for x in sys.argv[1:] if x[:2] != "--"]
    opt = {k: v for k, _, v in (x[2:].partition("=") for x in sys.argv[1:] if x[:2] == "--")}
    if a[0] == "build":
        build(*a[1:4])
    elif a[0] == "survey":
        survey(a[1], a[2:])
    elif a[0] == "pack":
        pack(Path(a[1]), Path(a[2]).read_bytes(), Path(a[3]))
    else:
        base = "off" if a[4] == "off" else int(a[4], 16)
        r, says = put(a[1], Path(a[2]).read_bytes(), base, opt.get("only", "").split(",") if "only" in opt else None, int(opt.get("grow", "0"), 16))
        Path(a[3]).write_bytes(r)
        for n, yes, w in says:
            print(f"  {n:14s} {'in' if yes else 'LEFT OUT'}{': ' + w if w else ''}")
        print(Path(a[3]).name, len(r), f"CRC32 {zlib.crc32(r):08X}")


if __name__ == "__main__":
    main()
