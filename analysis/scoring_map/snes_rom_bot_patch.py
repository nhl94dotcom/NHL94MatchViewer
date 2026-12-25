"""The SNES ROM bot as a patch for any SA-1 build of NHL '94 (for NOSE4Web; docs/ROM_BOT_PLAN.md): four pieces, each inside one bank at any address,
and nine hooks found by the code round them. The game's own addresses in the pieces are the same in every build looked at.

python snes_rom_bot_patch.py build ROM SYM ASAR OUT     from a build with symbols: OUT/main.bin, goals1.bin, goals2.bin, goals3.bin and patch.json (sizes,
  every address to change, the hooks). The addresses are found by building again and again with one piece moved, and checked by building at places
  of their own: the list must account for every byte.
python snes_rom_bot_patch.py apply OUT ROM NEW_ROM MAIN,GOALS1,GOALS2,GOALS3|auto [LEVEL] [--trace]     addresses as $B98000; auto: the first free room.
  --trace: the check's build (OUT/trace), with NEW_ROM's .json for snes_rom_bot_check.py
python snes_rom_bot_patch.py hooks OUT ROM ...     where the hooks are in each ROM
python snes_rom_bot_patch.py pack OUT ZIP NAME=ROM=PATCHED_ROM=MAIN,GOALS1,GOALS2,GOALS3 ...     the four files, patch.json and a README with these examples
MAIN's byte 9 is the bot on / off (1 / 0), byte 10 the level: 0 Expert, 2 Easy, 3 Medium, 4 Hard."""
import json
import re
import shutil
import sys
import zlib
from pathlib import Path

import snes_rom_bot_build as B

NAMES = ["main", "goals1", "goals2", "goals3"]
HOME = [0xB98000, 0xBA8000, 0xBB8000, 0xBC8000]
fo = lambda a: (a >> 16 & 0x7F) * 0x8000 + (a & 0x7FFF)
ad = lambda o: 0x800000 | o // 0x8000 << 16 | 0x8000 | o % 0x8000
# hook, the code found (its bytes, .. any; the hook begins at the bar), bytes replaced
HOOKS = [("StartGame", "A9 01 00 8F 4E 34 40", 0, "9C D0 79 9C D2 79 A2 08 00", 6),
         ("FigureJoy", "", 0, "AF CC 34 40 D0 03 4C .. .. AF BC 34 40 D0 03 4C", 4),
         ("DoGameFrame", "08 C2 20 48", 4, "A9 A0 86 8F 02 37 00 A9 86 9F 8F 03", 10),
         ("puckfaceoff 1", "", 0, "AF 4E 34 40 D0 10 AD D0", 4),
         ("puckfaceoff 2", "", 0, "AF 4E 34 40 D0 10 AD D2", 4),
         ("puckfaceoff 3", "", 0, "CD 86 7C D0 03 4C .. .. CD 88 7C D0 03 4C .. ..", 16),
         ("ChkGoalies", "", 0, "B9 D0 79 D0 17 AD D3 6D", 8),
         ("ReturnGoalies", "", 0, "99 AA 77 B9 D0 79", 6)]


def crc(b):
    return f"{zlib.crc32(bytes(b)):08X}"


def pattern(h):
    return re.compile(b"".join(b"." if x == ".." else re.escape(bytes.fromhex(x)) for x in h.split()), re.S)


def sum_(b):
    b[0x7FDC:0x7FE0] = b"\xFF\xFF\x00\x00"
    k = sum(b) & 0xFFFF
    b[0x7FDC:0x7FE0] = (k ^ 0xFFFF).to_bytes(2, "little") + k.to_bytes(2, "little")


def pieces_of(b, y, at):
    ends = [y["RbEnd"], y["RbPiece1End"], y["RbPiece2End"], y["RbPiece3End"]]
    return [bytes(b[fo(a):fo(a) + (e & 0xFFFF) - (a & 0xFFFF)]) for a, e in zip(at, ends)]


def spots(rom, new, at, sizes):
    """The bytes changed outside the pieces and the checksum."""
    away = [(fo(a), fo(a) + n) for a, n in zip(at, sizes)] + [(0x7FDC, 0x7FE0)]
    d = [i for i in range(len(rom)) if rom[i] != new[i] and not any(p <= i < q for p, q in away)]
    return d


def addresses(ref, moved, where, of=None):
    """ref: a piece's (or a hook's) bytes with every piece at home; moved[k][j]: with piece k's low, high or bank byte one on -> the addresses in it."""
    kind = {}
    for k in range(4):
        for j in range(3):
            for i, (x, z) in enumerate(zip(ref, moved[k][j])):
                if x != z:
                    if j == 0 and i and ref[i - 1] == 0xFF and moved[k][j][i - 1] == 0:
                        continue                     # carried from the low byte
                    assert z - x & 255 == 1, f"{where} {i:X}: {x:02X} {z:02X}"
                    assert i not in kind, f"{where} {i:X}: two parts"
                    kind[i] = (k, j)
    out, i, n = [], 0, len(ref)
    while i < n:
        if i not in kind:
            i += 1
            continue
        k, j = kind[i]
        m = 1
        while m < 3 - j and kind.get(i + m) == (k, j + m):
            m += 1
        assert j < 2 or m == 1
        v = sum(ref[i + q] << 8 * (j + q) for q in range(m))
        home = HOME[k] >> 8 * j & (1 << 8 * m) - 1
        out.append(dict(at=i, bytes=m, part=j, piece=NAMES[k], home=v, offset=v - home if j == 0 else of if j == 1 else 0))
        assert out[-1]["offset"] is not None, f"{where} {i:X}: a high byte by itself"
        i += m
    return out


def build(rom, sym, asar, out):
    out = Path(out)
    data, s = Path(rom).read_bytes(), B.symbols(sym)
    for folder, trace in ((out, False), (out / "trace", True)):
        folder.mkdir(parents=True, exist_ok=True)
        make = lambda at: B.assembled(data, s, asar, trace, False, at[0], tuple(at[1:]))
        b, y, c, *_ = make(HOME)
        ref = pieces_of(b, y, HOME)
        sizes = [len(x) for x in ref]
        changed = spots(data, b, HOME, sizes)
        moved, hooks_moved = [[None] * 3 for _ in range(4)], [[None] * 3 for _ in range(4)]
        for k in range(4):
            for j, d in enumerate((1, 0x100, 0x100000)):         # (a bank 16 on: the pieces stay apart; the byte is brought to one on below)
                at = list(HOME)
                at[k] = at[k] + d if j < 2 else (at[k] & 0xFFFF) | ((at[k] >> 16) - 0x10 << 16)
                z, yz, *_ = make(at)
                got = pieces_of(z, yz, at)
                assert [len(x) for x in got] == sizes
                fix = lambda new, old: bytes(o + 1 & 255 if n != o and n == o - 0x10 & 255 else n for n, o in zip(new, old)) if j == 2 else new
                moved[k][j] = [fix(x, r) for x, r in zip(got, ref)]
                hooks_moved[k][j] = fix(bytes(z), bytes(b))
        relocs = {n: addresses(ref[i], [[moved[k][j][i] for j in range(3)] for k in range(4)], n) for i, n in enumerate(NAMES)}
        hooks = []
        for name, before, skip, code, n in HOOKS:
            at = place(data, name, before, skip, code)
            old, new = data[fo(at):fo(at) + n], bytes(b[fo(at):fo(at) + n])
            adr = addresses(new, [[hooks_moved[k][j][fo(at):fo(at) + n] for j in range(3)] for k in range(4)], name, y["RbFrame"] - HOME[0])
            hooks.append(dict(name=name, before=before, find=code, old=old.hex(" ").upper(), new=new.hex(" ").upper(), addresses=adr))
            changed = [i for i in changed if not fo(at) <= i < fo(at) + n]
        assert not changed, [hex(ad(i)) for i in changed]
        spec = dict(version=3, pieces=[dict(name=n, file=f"{n}.bin", size=len(x), crc32=crc(x), home=f"${HOME[i]:06X}", addresses=relocs[n]) for i, (n, x) in enumerate(zip(NAMES, ref))],
                    hooks=hooks, switch=dict(piece="main", offset=9, values={"1": "on", "0": "off"}),
                    level=dict(piece="main", offset=10, values={"0": "Expert", "2": "Easy", "3": "Medium", "4": "Hard"}),
                    memory="$40C000-$40C1EF",
                    game={k: f"${v:06X}" for k, v in dict(updateplayers=s["updateplayers"], notdemo=s["notdemo"], newperiod=s["newperiod"], frames=0x400000 | s["gameframes"] & 0xFFFF).items()})
        for n, x in zip(NAMES, ref):
            (folder / f"{n}.bin").write_bytes(x)
        (folder / "patch.json").write_text(json.dumps(spec, indent=1))
        info = dict(size=sizes[0], own=B.OWN, trace=B.TRACE if trace else 0, addr={v: c.addr[v] for v in c.vars}, state=[v for v, q in c.vars.items() if q == "state"])
        (folder / "check.json").write_text(json.dumps(info))
        for at in ([0xA48123, 0xB1A3F7, 0xAD9001, 0xBFB0E5], [0xBD8CFF, 0xA7B201, 0xA68000, 0xB5B8AB]):      # all moved at once: the list must give the same bytes as a build there
            z, yz, *_ = make(at)
            mine = put(data, folder, at)
            sum_(z)
            bad = [i for i in range(len(z)) if z[i] != mine[i]]
            assert not bad, [hex(ad(i)) for i in bad[:10]]
        print(folder.name, "sizes", dict(zip(NAMES, sizes)), "addresses", {n: len(v) for n, v in relocs.items()}, "hooks", len(hooks), "- built at two more sets of places: every byte as listed")


def place(rom, name, before, skip, code):
    p = pattern(f"{before} {code}")
    found = [m.start() for m in p.finditer(rom)]
    assert len(found) == 1, f"{name}: found {[hex(ad(i)) for i in found]}"
    return ad(found[0] + len(before.split()))


def moved(x, adrs, at):
    x = bytearray(x)
    for a in adrs:
        k = NAMES.index(a["piece"])
        part = lambda v: v >> 8 * a["part"] & (1 << 8 * a["bytes"]) - 1
        v = part(at[k] + a["offset"])
        x[a["at"]:a["at"] + a["bytes"]] = v.to_bytes(a["bytes"], "little")
    return bytes(x)


def put(rom, folder, at, level=0):
    spec = json.loads((Path(folder) / "patch.json").read_text())
    new = bytearray(rom)
    for p, a in zip(spec["pieces"], at):
        x = moved((Path(folder) / p["file"]).read_bytes(), p["addresses"], at)
        assert 0x8000 <= a & 0xFFFF and (a & 0xFFFF) + len(x) <= 0x10000, f"{p['name']} over its bank's end"
        assert set(rom[fo(a):fo(a) + len(x)]) <= {0xFF} or set(rom[fo(a):fo(a) + len(x)]) <= {0}, f"{p['name']}: ${a:06X} isn't free"
        new[fo(a):fo(a) + len(x)] = x
    new[fo(at[0]) + 10] = level
    for h in spec["hooks"]:
        q = fo(place(rom, h["name"], h["before"], 0, h["find"]))
        x = bytearray(moved(bytes.fromhex(h["new"]), h["addresses"], at))
        if h["name"] == "puckfaceoff 3":
            x[7:9] = rom[q + 6:q + 8]                # the game's own jump, kept
        new[q:q + len(x)] = x
    sum_(new)
    return bytes(new)


def free(rom, sizes):
    """A place for each: the ends of the banks that are filled with FF."""
    room = []
    for k in range(0x20, len(rom) // 0x8000):
        for m in re.finditer(rb"\xFF{2000,}", rom[k * 0x8000:(k + 1) * 0x8000]):
            room.append([ad(k * 0x8000 + m.start()) + 16, len(m.group()) - 16])
    at = [None] * 4
    for i in sorted(range(4), key=lambda i: -sizes[i]):
        r = min((r for r in room if r[1] >= sizes[i]), key=lambda r: r[1], default=None)
        assert r, f"no room for {NAMES[i]}: {sorted((r[1] for r in room), reverse=True)[:6]}"
        at[i] = r[0]
        r[0] += sizes[i] + 16
        r[1] -= sizes[i] + 16
    return at


def apply(folder, rom, out, where="auto", *more):
    folder, out, data = Path(folder), Path(out), Path(rom).read_bytes()
    if "--trace" in more:
        folder = folder / "trace"
    spec = json.loads((folder / "patch.json").read_text())
    at = free(data, [p["size"] for p in spec["pieces"]]) if where == "auto" else [int(x.replace("$", ""), 16) for x in where.split(",")]
    level = next((int(x) for x in more if x.isdigit()), 0)
    new = put(data, folder, at, level)
    out.write_bytes(new)
    shutil.copy(folder / "check.json", out.with_suffix(".json"))
    print(f"{out.name}: {crc(new)} from {crc(data)}, pieces at", ", ".join(f"${a:06X}" for a in at))


def hooks(folder, *roms):
    spec = json.loads((Path(folder) / "patch.json").read_text())
    for r in roms:
        b = Path(r).read_bytes()
        print(Path(r).stem, crc(b), " ".join(f"${place(b, h['name'], h['before'], 0, h['find']):06X}" for h in spec["hooks"]))


def pack(folder, out, *examples):
    import zipfile
    folder = Path(folder)
    spec = json.loads((folder / "patch.json").read_text())
    L = ["SNES ROM Bot 3.1 as a patch for the SA-1 builds of NHL '94 (NHL94 Match Viewer project)", "", "THE PIECES", "Four pieces, each inside one bank, at any bank and any address from $8000 on. One set for every build."]
    for q in spec["pieces"]:
        L.append(f"  {q['file']:11s} {q['size']:6d} bytes  CRC32 {q['crc32']}  addresses to change: {len(q['addresses'])}  (as if at {q['home']})")
    L += ["", "main.bin: +0 the marker ROMBOT94, +8 the version, +9 the switch (1 on, 0 off), +10 the level: 0 Expert, 2 Easy, 3 Medium, 4 Hard.",
          "Memory: $40C000 to $40C1EF. It also writes the game's own words for controller 2.", "", "ADDRESSES TO CHANGE (patch.json, `addresses` of each piece and each hook)",
          "Each entry: the address of `piece` + `offset` as a 24-bit number, shifted right by 8 x `part` bits, its low `bytes` bytes written at `at`, low byte first.",
          "  part 0, 3 bytes: a whole address. part 0, 2 bytes: an address inside the bank. part 1, 2 bytes: the middle and bank bytes (one place, in the hook",
          "  in DoGameFrame, whose first half is the part 0 entry beside it). There are no bank bytes by themselves.",
          "goals3.bin sets the data bank to its own (phk, plb) and reads its own tables through it: 2-byte addresses, all in the list.",
          "Checked by building at two more sets of banks and addresses: the list gives every byte.", "", "THE HOOKS (find each by its bytes; .. is any byte; the hook begins after `before`)"]
    for h in spec["hooks"]:
        L += [f"  {h['name']}", f"      before  {h['before'] or '-'}", f"      find    {h['find']}", f"      old     {h['old']}", f"      new     {h['new']}"]
    L += ["  puckfaceoff 3: the new bytes 8 and 9 are the game's own jump: keep the old bytes 7 and 8 of that ROM there.",
          "  DoGameFrame begins 4 bytes after the place in your table (after 08 C2 20 48).",
          "All old bytes are the same in the six builds, but for the jump in puckfaceoff 3. So are the game's addresses inside the pieces:",
          "  " + ", ".join(f"{k} {v}" for k, v in spec["game"].items()) + ", and the low variables at $6000-$7FFF.", "", "EXAMPLES (off = the ROM untouched)",
          f"  {'build':26s} {'off':9s} {'on':9s} main, goals1, goals2, goals3   hooks in the order above"]
    for x in examples:
        name, rom, on, at = x.split("=")
        a, b = Path(rom).read_bytes(), Path(on).read_bytes()
        at = [int(q.replace("$", ""), 16) for q in at.split(",")]
        assert put(a, folder, at) == b, name
        L.append(f"  {name:26s} {crc(a):9s} {crc(b):9s} " + " ".join(f"${q:06X}" for q in at) + "   " + " ".join(f"${place(a, h['name'], h['before'], 0, h['find']):06X}" for h in spec["hooks"]))
    L += ["", "The header's checksum is worked out again at the end ($FFDC-$FFDF).", "", "CREDITS",
          "Built on the NHL '94 SNES disassembly by Abdul Ahmad (abdulahmad), https://github.com/abdulahmad/NHL94SNES, and on the SA-1 build of the game",
          "by McMarkis (Mhopkinsinc), with permission. Disassembly support: chaos, StaticEck, McMarkis and Drezz. Special thanks to smozoma and kingraph.",
          "ROM Bot by NHL94 Match Viewer: https://github.com/nhl94dotcom/NHL94MatchViewer", ""]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", "\r\n".join(L))
        z.write(folder / "patch.json", "patch.json")
        for q in spec["pieces"]:
            z.write(folder / q["file"], q["file"])
    print("\n".join(L))


if __name__ == "__main__":
    dict(build=build, apply=apply, hooks=hooks, pack=pack)[sys.argv[1]](*sys.argv[2:])
