"""The ROM bot as a patch for other NHL '94 Genesis ROMs (docs/ROM_BOT_PLAN.md, for NOSE4Web): romhacks/rombot94/ without the Game Setup line and
the title's credits, with a rule for fights (fight94.asm), one block that runs at any even address, a level byte in the ROM, and the seven hooks.

python rom_bot_patch.py build STOCK_DISASM_COPY OUT     a scratch copy whose stock build has been made (node tools/build.js): the block is
  assembled there against retail's own addresses, at four places: it must come out the same at each (nothing in it depends on where it sits).
  Writes OUT/rombot.bin (the block), rombot.json (hooks, the level byte, size), rombot.sym.
python rom_bot_patch.py apply OUT ROM NEW_ROM ADDRESS [LEVEL] [--grow=SIZE]     puts it in at ADDRESS (hex; the room must be all $FF or $00),
  --goals=ADDRESS puts the recorded goals (the block's tail) somewhere else; every hook found by the code round it; LEVEL 0 Expert, 2 Easy, 3 Medium, 4 Hard; off: every hook's original bytes put back, the block blanked.
  --difficulty: the Difficulty line in Game Setup too (Expert, Original, Easy, Medium, Hard), LEVEL its value at power on; on the original's
  menu or below NOSE4Web's Fighting line, refused on any other.
  NEW_ROM.sym: retail's names and the block's, for rom_bot_check.py.
python rom_bot_patch.py probe PATCHED_ROM TEST_ROM     a scratch copy for rom_bot_check.py: each game loop's start and end left in RAM (as the
  disassembly's perfprobe does), by two stubs at the ROM's end; needs PATCHED_ROM.sym.
python rom_bot_patch.py crc OUT RETAIL ADDRESS     the CRC32 of retail with only the patch, a level a line.
python rom_bot_patch.py pack OUT RETAIL ZIP     the block, the list and a README with the credits, zipped."""
import json
import subprocess
import sys
import zlib
from pathlib import Path

from rom_bot_check import symbols
from snes_rom_bot_plays import genesis_asm

HERE = Path(__file__).parent / "romhacks" / "rombot94"
VERSION = 0x87                                       # the top bit: the patch, not one of our own ROMs
LEVELS = {"Expert": 0, "Easy": 2, "Medium": 3, "Hard": 4}
AT_VERSION, AT_SWITCH, AT_LEVEL = 8, 9, 10           # from the marker
CONT2 = "c32a"
VCOUNT = 0xB03E                                      # the game's count of vertical blanks
# name, the label it comes after, the original's bytes (. = any), what goes in: * the block's routine, or bytes
HOOKS = [("pad 2 joins", "FigureJoy", "4cdf030f4e75", "4ef9 RomBotJoin"),
         ("the bot's turn", "periodicevents", "4eb9 PenaltyManager", "4eb9 RomBotFrame"),
         ("pad 2 read", "updateplayers", "6100....7802", "4eb9 RomBotJoy2"),
         ("faceoff line", "SetFaceoffComputerLine", "b078" + CONT2, "b078ea02"),
         ("goalie pull", "ChkGoalies", "b078" + CONT2, "b078ea02"),
         ("goalie back", "ReturnGoalies", "b078" + CONT2, "b078ea02"),
         ("name entry", "UserNameEntry", "4a78" + CONT2, "4a78ea02")]


MENU_ON = 0x80                                       # the level byte's top bit: the Difficulty line is in, its value counts
# the Difficulty line's places in Game Setup: address, the bytes there (the original's menu; one with NOSE4Web's Fighting line, None: the same), what goes in
MENU = [(0xF7520, "610001b26100037c", None, "4eb9 RomBotMenuDown 4e71", None, "the cursor down"),
        (0xF75A2, "61000130610002fa", None, "4eb9 RomBotMenuUp 4e71", None, "the cursor up"),
        (0xF7758, "0003", "0004", "0004", "0005", "the list scrolls one line further"),
        (0xF7762, "0003", "0004", "0004", "0005", "the same"),
        (0xF777A, "0012", "0014", "0014", "0016", "past the last line"),
        (0xF7942, "4a4766000060", None, "4ef9 RomBotMenuChange", None, "a line's value changed"),
        (0xF7B44, "0010", "0014", "0012", "0014", "the last line printed"),
        (0xF7B8E, "31fc0011b028", None, "4eb9 RomBotMenuValue", None, "a line's value printed"),
        (0xF7C08, "0003", "0004", "0004", "0005", "the arrow for more lines below"),
        (0xF80BC, "4eb900011a48", None, "4eb9 RomBotMenuName", None, "the lines' names")]
LINES = {"plain": 0x12, "fighting": 0x14}


def menus():
    """The two lists of places: for the original's menu and for one with the Fighting line."""
    return {k: [dict(address=a, name=name, old=(o2 or o1) if k == "fighting" else o1, new=(n2 or n1) if k == "fighting" else n1)
                for a, o1, o2, n1, n2, name in MENU] for k in LINES}


def swap(t, a, b):
    assert t.count(a) == 1, (a, t.count(a))
    return t.replace(a, b)


def between(t, a, b):
    """t without what is from a up to b."""
    assert t.count(a) == 1 and t.count(b) == 1, (a, b)
    return t[:t.index(a)] + t[t.index(b):]


def sources():
    rom, brain = ((HERE / f).read_text(encoding="utf-8").replace("\r\n", "\n") for f in ("rombot94.asm", "brain94.asm"))
    rom = swap(rom, "RomBotVersion\tdc.b\tRB_VERSION\n", f"RomBotVersion\tdc.b\t${VERSION:X}\n")
    i = rom.index("RomBotSwitch\tdc.b")
    j = rom.index("\n", i) + 1
    rom = rom[:j] + "RomBotLevel\tdc.b\t0\n" + rom[j:]
    rom = swap(rom, "\ttst.b\t(RomBotSwitch).l\n", "\tmove.b\tRomBotSwitch(pc),d1\n")
    i = rom.index("\tbsr.w\tRomBotKey\n")
    j = rom.index("\tmoveq\t#3,d1\n", i)
    rom = rom[:i] + ("\tmoveq\t#0,d1\t\t\t\t\t;the ROM's level: 0, 2, 3 or 4, any other Expert\n\tmove.b\tRomBotLevel(pc),d1\n\tbpl.s\t.fix\n"
                     "\tbsr.w\tRomBotKey\t\t\t\t;the Difficulty line is in: its level\n\tcmp.w\t#1,(rbLevel).w\n\tbeq.s\t.x\n\tbra.s\t.in\n.fix"
                     "\tcmp.b\t#2,d1\n\tbcs.s\t.exp\n\tcmp.b\t#4,d1\n\tbls.s\t.lv\n.exp\tmoveq\t#0,d1\n.lv\tmove.w\td1,(rbLevel).w\n.in") + rom[j:]
    i = rom.index("\nRomBotKey\t")
    j = rom.index(";\t---- the reader")
    rom = rom[:i + 1] + "".join((HERE / f).read_text(encoding="utf-8").replace("\r\n", "\n") + "\n" for f in ("fight94.asm", "menu_patch94.asm")) + rom[j:]
    rom = swap(rom, ".late\tmove.b\td5,(rbPad).w\n", ".late\tbsr.w\tRomBotFight\n\tmove.b\td5,(rbPad).w\n")
    return rom, swap(brain, "\tlea\t(RomBotLags).l,a1\n", "\tlea\tRomBotLags(pc),a1\n")


def build(disasm, out):
    disasm, out = Path(disasm).resolve(), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    src, obj = disasm / "src", disasm / "output" / "obj"
    for name, t in zip(("rb_rom.asm", "rb_brain.asm"), sources()):
        (src / name).write_text(t, encoding="latin-1", errors="replace", newline="\r\n")
    (src / "rb_goals.asm").write_text(genesis_asm(), encoding="latin-1", newline="\r\n")
    top = (src / "nhl94.asm").read_text(encoding="latin-1")
    args = (obj / "nhl94.rsp").read_text(encoding="latin-1").replace("CHECKSUM=1", "CHECKSUM=0")
    args = args[:args.rindex("nhl94.asm")]
    blocks = {}
    for base in (0x100000, 0x100002, 0x13A7F6, 0x2C0C0E):
        (src / "rb_top.asm").write_text(top + f"\n\tdcb.b\t${base:X}-*,$FF\nRbStart\n\tinclude\trb_rom.asm\n\tinclude\trb_brain.asm\n\tinclude\trb_goals.asm\n\teven\nRbEnd\n",
                                        encoding="latin-1", newline="\r\n")
        o = "..\\output\\obj\\rb"
        (obj / "rb.rsp").write_text(args + f"rb_top.asm,{o}.raw.bin,{o},{o}", encoding="latin-1")
        (obj / "rb.raw.bin").unlink(missing_ok=True)
        r = subprocess.run([str(disasm / "assembler" / "Assembler.exe"), "@..\\output\\obj\\rb.rsp"], cwd=src, capture_output=True, text=True)
        assert (obj / "rb.raw.bin").exists() and "\n0 error" in r.stdout + r.stderr, (r.stdout + r.stderr)[-3000:]
        sym, raw = symbols(obj / "rb.sym"), (obj / "rb.raw.bin").read_bytes()
        assert sym["rbstart"] == base and sym["rbend"] <= len(raw), (hex(sym["rbstart"]), hex(sym["rbend"]), len(raw))
        blocks[base] = raw[base:sym["rbend"]]
        if base == 0x100000:
            names = {n: a - base for n, a in sym.items() if base <= a < sym["rbend"] and (n.startswith("rombot") or n.startswith("br")) and "." not in n}
            game = {n: a for n, a in sym.items() if a < base or a >= 0xFF0000}
    b = blocks[0x100000]
    for base, x in blocks.items():
        print(f"at ${base:X}: {len(x)} bytes, {'the same' if x == b else 'DIFFERENT in ' + str(sum(p != q for p, q in zip(x, b)))}")
    assert len(set(blocks.values())) == 1
    m = b.index(b"ROMBOT94")
    assert b[m + 8:m + 11] == bytes((VERSION, 1, 0)) and names["rombotlevel"] == m + AT_LEVEL
    retail = (disasm / "output" / "nhl94.bin").read_bytes()
    assert zlib.crc32(retail) == 0x9438F5DD
    stock, hooks = symbols(obj / "nhl94.sym"), []
    calls = [dict(name=n + (f"+{d}" if d else ""), address=stock[n.lower()] + d, places=[i for i in range(0, len(b) - 3, 2) if b[i:i + 4] == (stock[n.lower()] + d).to_bytes(4, "big")])
             for n, d in (("ReadJoy2", 0), ("ReadJoy2", 4), ("PenaltyManager", 0))]
    for name, label, old, new in HOOKS:
        a = stock[label.lower()]
        old = bytes_of(old, stock)
        i = next(i for i in range(a, a + 0x1000, 2) if all(x is None or retail[i + k] == x for k, x in enumerate(old)))
        was = retail[i:i + len(old)]
        hooks.append(dict(name=name, address=i, old=was.hex(), new=new, before=retail[i - 12:i].hex(), after=retail[i + len(old):i + len(old) + 12].hex()))
    json.dump(dict(version=VERSION, size=len(b), marker=m, switch=m + AT_SWITCH, level=m + AT_LEVEL, levels=LEVELS, ram=["FFEA00", "FFEAF4"],
                   hooks=hooks, calls=calls, names=names, menu=menus(), menu_on=MENU_ON, line=names["rombotline"], lines=LINES, goals=names["rombotgoals"], goals_at=names["rombotgoalsat"]), open(out / "rombot.json", "w"), indent=1)
    (out / "rombot.bin").write_bytes(b)
    (out / "rombot.sym").write_bytes((obj / "nhl94.sym").read_bytes())
    print(f"block {len(b)} bytes, marker at +{m}, level byte at marker +{AT_LEVEL}")
    for h in hooks:
        print(f"  ${h['address']:06X}  {h['name']:14s} {h['old']} -> {h['new']}")
    for c in calls:
        print(f"  calls {c['name']} ${c['address']:X}: places in the block {[hex(i) for i in c['places']]}")


def bytes_of(spec, stock):
    out = []
    for w in spec.split():
        if w.lower() in stock:
            out += stock[w.lower()].to_bytes(4, "big")
        else:
            out += [None if w[k] == "." else int(w[k:k + 2], 16) for k in range(0, len(w), 2)]
    return out


def find(rom, h, state="old", names=None, base=0):
    """Where a hook is: retail's address if its bytes are there, else the only place with the code round it."""
    old = bytes.fromhex(h["old"]) if state == "old" else new_bytes(h, names, base)
    a, before, after = h["address"], bytes.fromhex(h["before"]), bytes.fromhex(h["after"])
    if rom[a:a + len(old)] == old and (rom[a - 12:a] == before or rom[a + len(old):a + len(old) + 12] == after):
        return a
    at = [i for i in range(12, 0x100000, 2) if rom[i:i + len(old)] == old and (rom[i - 12:i] == before or rom[i + len(old):i + len(old) + 12] == after)]
    assert len(at) == 1, f"{h['name']}: {len(at)} places"
    return at[0]


def new_bytes(h, names, base):
    w = h["new"].split()
    return bytes.fromhex(w[0]) + (b"" if len(w) == 1 else (base + names[w[1].lower()]).to_bytes(4, "big"))


def menu_places(rom, info, names=None, base=0):
    """Which menu a ROM has (names: with our line in): its list, or None and the first place that is neither."""
    says = ""
    for kind, places in info["menu"].items():
        want = [bytes.fromhex(h["old"]) if names is None else menu_bytes(h, names, base) for h in places]
        bad = [h for h, w in zip(places, want) if rom[h["address"]:h["address"] + len(w)] != w]
        if not bad:
            return kind, places
        says += f" {kind}: {len(bad)} places differ, first ${bad[0]['address']:X};"
    return None, says


def menu_bytes(h, names, base):
    return b"".join((base + names[w.lower()]).to_bytes(4, "big") if w.lower() in names else bytes.fromhex(w) for w in h["new"].split())


def put(folder, rom, base, level="0", grow=0, goals=None, difficulty=False):
    """goals: where the recorded goals go, None: right behind the code, as they are built."""
    folder = Path(folder)
    b, info = (folder / "rombot.bin").read_bytes(), json.load(open(folder / "rombot.json"))
    r = bytearray(rom)
    if grow:
        r += b"\xff" * (grow - len(r))
        r[0x1A4:0x1A8] = (len(r) - 1).to_bytes(4, "big")
    cut = info["goals"]
    goals = base + cut if goals is None else goals
    parts = (base, b[:cut]), (goals, b[cut:])
    assert base % 2 == 0 == goals % 2 and all(a + len(x) <= len(r) for a, x in parts) and (goals >= base + cut or goals + len(b) - cut <= base)
    if level == "off":
        assert r[base:base + 2] == b[:2]
        for h in info["hooks"]:
            a = find(r, h, "new", info["names"], base)
            r[a:a + len(h["old"]) // 2] = bytes.fromhex(h["old"])
        if r[base + info["level"]] & info["menu_on"]:
            kind, places = menu_places(r, info, info["names"], base)
            assert kind, places
            for h in places:
                r[h["address"]:h["address"] + len(h["old"]) // 2] = bytes.fromhex(h["old"])
        for a, x in parts:
            r[a:a + len(x)] = b"\xff" * len(x)
        left = [hex(i) for i in range(0, len(r) - 5, 2) if r[i:i + 2] in (b"\x4e\xb9", b"\x4e\xf9")
                and any(q <= int.from_bytes(r[i + 2:i + 6], "big") < q + len(x) for q, x in parts)]
        assert not left, f"still called from {left}: the speed-up's copy of a hooked routine? Take the speed-up out first and put it back last"
    else:
        assert all(set(r[a:a + len(x)]) <= {0xFF} or set(r[a:a + len(x)]) <= {0} for a, x in parts), "no room there"
        for h in info["hooks"]:
            a, n = find(r, h), new_bytes(h, info["names"], base)
            assert len(n) == len(h["old"]) // 2
            r[a:a + len(n)] = n
        for a, x in parts:
            r[a:a + len(x)] = x
        at = base + info["goals_at"]
        r[at:at + 4] = (goals - at & 0xFFFFFFFF).to_bytes(4, "big")
        r[base + info["level"]] = int(level)
        if difficulty:
            kind, places = menu_places(r, info)
            assert kind, f"Game Setup is changed on this ROM, no room for the Difficulty line:{places}"
            for h in places:
                n = menu_bytes(h, info["names"], base)
                assert len(n) == len(h["old"]) // 2
                r[h["address"]:h["address"] + len(n)] = n
            r[base + info["line"]] = info["lines"][kind]
            r[base + info["level"]] |= info["menu_on"]
    if r[0x300:0x306] == bytes.fromhex("4eb9000ffac0") and level != "off":   # the power-on check of the ROM's sum
        r[0x300:0x306] = b"\x4e\x71" * 3
    r[0x18E:0x190] = (sum(int.from_bytes(r[i:i + 2], "big") for i in range(0x200, len(r), 2)) & 0xFFFF).to_bytes(2, "big")
    return bytes(r), info


def probe(rom, out):
    from gen_speed_check import PROBE
    r, sym = bytearray(Path(rom).read_bytes()), symbols(Path(rom).with_suffix(".sym"))
    at = len(r) - 0x100
    assert set(r[at:]) <= {0xFF} or set(r[at:]) <= {0}, "no room for the stubs"
    w, l = lambda o: (PROBE + o).to_bytes(2, "big"), lambda a: a.to_bytes(4, "big")
    vcount, turn = VCOUNT.to_bytes(2, "big"), b"\x4e\xb9" + l(sym["rombotframe"])
    hv = lambda o: bytes.fromhex("33f900c00008") + l(0xFF0000 | PROBE + o)
    start = hv(12) + b"\x31\xf8" + vcount + w(10) + b"\x4e\xf9" + l(sym["rombotframe"])
    end = b"\x4e\xb9" + l(sym["setvideo"]) + hv(4) + b"\x31\xf8" + vcount + w(2) + b"\x31\xf8" + w(10) + w(0) + b"\x31\xf8" + w(12) + w(8) \
        + b"\x52\x78" + w(6) + b"\x4e\x75"
    assert r[:0x100000].count(turn) == 1
    i = r.index(turn)
    r[i + 2:i + 6] = l(at)
    i = r.index(b"\x4e\xf9" + l(sym["setvideo"]), sym["dogameframe"], sym["periodicevents"])
    r[i + 2:i + 6] = l(at + 0x40)
    r[at:at + len(start)], r[at + 0x40:at + 0x40 + len(end)] = start, end
    Path(out).write_bytes(r)
    Path(out).with_suffix(".sym").write_bytes(Path(rom).with_suffix(".sym").read_bytes())
    print("test copy written:", Path(out).name)


def pack(folder, retail, out):
    import zipfile
    info, base = json.load(open(folder / "rombot.json")), 0x100000
    b, cut = (folder / "rombot.bin").read_bytes(), info["goals"]
    lines = [f"ROM Bot 4.2 as a patch for NHL '94 Genesis ROMs (NHL94 Match Viewer project). Version byte ${VERSION:X}.", "",
             f"Two pieces, each at any even address, together or apart, in any order:",
             f"  rombot.bin  the code, {cut} bytes",
             f"  goals.bin   the recorded goals it follows, {len(b) - cut} bytes (read only while the bot has the puck)",
             f"One long has to be set, at start+${info['goals_at']:X}: the address of goals.bin less the address of that long itself (32 bits, may be negative).",
             f"As delivered it is ${int.from_bytes(b[info['goals_at']:info['goals_at'] + 4], 'big'):08X}: goals.bin right behind rombot.bin. Nothing else in either piece depends on where it sits.",
             "goals.bin must be readable during play: not where save RAM is switched in over the ROM ($200000 up on bigger ROMs).",
             "RAM: $FFEA00-$FFEAF4.", "", "From the start of rombot.bin (the marker ROMBOT94):",
             "  +0 the marker, 8 bytes; +8 the version (top bit set: the patch; clear: one of our own ROMs); +9 the switch, 1 on, 0 off;",
             "  +10 the level: 0 Expert, 2 Easy, 3 Medium, 4 Hard; anything else plays as Expert. Top bit ($80) set: the Difficulty line is in Game Setup;",
             "      the player's choice counts, and the byte's low bits are what the line shows at power on (1 there: Original, no bot).",
             f"  +{info['line']} (${info['line']:X}) the Difficulty line's place in the menu: $12, or $14 below the Fighting line. One byte (a word there breaks it). Read only with the line in.", "",
             "The seven hooks, retail's addresses (new: an address in it is the block's start plus the offset shown):"]
    for h in info["hooks"]:
        w = h["new"].split()
        lines.append(f"  ${h['address']:06X}  {h['name']:15s} {h['old']:12s} -> {w[0]}" + (f" + the long of start+${info['names'][w[1].lower()]:X}" if len(w) > 1 else "")
                     + f"   (before it {h['before']}, after it {h['after']})")
    lines += ["", "THE DIFFICULTY LINE (new in $87, a choice: without it leave these ten places and the level byte's top bit alone).",
              "The last line of Game Setup: Expert, Original, Easy, Medium, Hard. Its code is in rombot.bin. Set the ten places, the level byte's top bit and the",
              "line's place. Two lists: for the original's menu, and for one that has NOSE4Web's Fighting line. Put it in only when all ten hold the bytes of one",
              "list; otherwise refuse it. The Practice play mode is fine with either list. Turning the Fighting line on or off later: take these ten out first,",
              "then put the other list in."]
    for kind, places in info["menu"].items():
        lines.append(f"  {'The original menu' if kind == 'plain' else 'With the Fighting line'} (line's place ${info['lines'][kind]:X}):")
        for h in places:
            w = h["new"].split()
            lines.append(f"    ${h['address']:06X}  {h['old']:16s} -> " + " ".join(f"(start+${info['names'][x.lower()]:X})" if x.lower() in info["names"] else x for x in w) + f"   {h['name']}")
    lines += ["", "Addresses of the game's inside the block (they matter only on a ROM where these routines have moved):"]
    lines += [f"  start+${c['places'][0]:X}: ${c['address']:06X} {c['name']}" for c in info["calls"]]
    lines += ["", f"The retail ROM with only this in: 2 MB filled with $FF, rombot.bin at ${base:X}, goals.bin right behind it at ${base + cut:X}, header end $1FFFFF, the power-on sum check at $300",
              "blanked (3 x 4E71), the header's checksum set. CRC32:"]
    for name, v in LEVELS.items():
        lines.append(f"  {name:7s} {zlib.crc32(put(folder, retail, base, str(v), 0x200000)[0]):08X}")
    lines.append(f"With the Difficulty line, Expert at power on: {zlib.crc32(put(folder, retail, base, '0', 0x200000, None, True)[0]):08X}")
    lines.append(f"The same at Expert with goals.bin at $180000 instead: {zlib.crc32(put(folder, retail, base, '0', 0x200000, 0x180000)[0]):08X}")
    lines += ["", "Credits: built over abdulahmad's (Abdul Ahmad's) disassembly, https://github.com/abdulahmad/NHL94Genesis, with permission. That project",
              "credits chaos, StaticEck, McMarkis (Mhopkinsinc) and Drezz, with special thanks to smozoma and kingraph.",
              "The idea of a line after Line Changes is that project's setuplines mod.",
              "Expert moves by angryjay93, used with permission.", ""]
    text = "\r\n".join(lines)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", text)
        z.writestr("rombot.bin", b[:cut])
        z.writestr("goals.bin", b[cut:])
        z.writestr("rombot.json", json.dumps(dict(info, size=cut, goals_size=len(b) - cut), indent=1))
    print(text)


def main():
    a = [x for x in sys.argv[1:] if x[:2] != "--"]
    if a[0] == "build":
        build(a[1], a[2])
    elif a[0] == "pack":
        pack(Path(a[1]), Path(a[2]).read_bytes(), Path(a[3]))
    elif a[0] == "probe":
        probe(a[1], a[2])
    elif a[0] == "apply":
        grow = next((int(x[7:], 16) for x in sys.argv if x.startswith("--grow=")), 0)
        base, goals = int(a[4], 16), next((int(x[8:], 16) for x in sys.argv if x.startswith("--goals=")), None)
        r, info = put(a[1], Path(a[2]).read_bytes(), base, a[5] if len(a) > 5 else "0", grow, goals, "--difficulty" in sys.argv)
        Path(a[3]).write_bytes(r)
        s = bytearray((Path(a[1]) / "rombot.sym").read_bytes())
        for n, o in info["names"].items():
            s += (base + o).to_bytes(4, "little") + bytes((2, len(n))) + n.encode()
        Path(a[3]).with_suffix(".sym").write_bytes(s)
        print(Path(a[3]).name, len(r), f"CRC32 {zlib.crc32(r):08X}")
    else:
        for name, v in LEVELS.items():
            r, _ = put(a[1], Path(a[2]).read_bytes(), int(a[3], 16), str(v), 0x200000)
            print(f"{name:7s} {v}  CRC32 {zlib.crc32(r):08X}")
        r, _ = put(a[1], r, int(a[3], 16), "off")
        o = Path(a[2]).read_bytes()
        x, _ = put(a[1], Path(a[2]).read_bytes(), int(a[3], 16), "0", 0x200000, None, True)
        y, _ = put(a[1], x, int(a[3], 16), "off")
        print(f"the Difficulty line in: CRC32 {zlib.crc32(x):08X}; taken out the same as without it:", y == r)
        print("taken out again: other than the original at", [hex(i) for i in range(0, len(o), 2) if o[i:i + 2] != r[i:i + 2]], "and all $FF after it:", set(r[len(o):]) == {255})


if __name__ == "__main__":
    main()
