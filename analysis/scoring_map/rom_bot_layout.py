"""The Genesis ROM Bot in a ROM where nothing of the original game moves (2026-12-31, for NOSE4Web: a ROM people can open there, edit and save).

ROM Bot 4.2 with fixes (EBC97D84) was built over the disassembly with a mod that adds a Game Setup line inside the game's code, so everything from
$F74F5 on lay 8 to 50 bytes later. Here the first megabyte is the original's, every change at the length of what it replaces; what is added is past it:
  $100000 romhacks/rombot94/menu94.asm: the Difficulty line and the title credits      $1022CC-$10C8D3 NOSE4Web's fixes, as in 4.2
  $110000 the bot's block, as in 4.2 (version byte 5; +10 the level at power on)       $17C000 the speed-up (rom_speed_patch.py, put in afresh)

python rom_bot_layout.py STOCK_DISASM_COPY OLD_42_ROM OLD_42_SYM SPEED_FOLDER OUT.bin     also OUT.sym (for rom_bot_check.py) and OUT.json (every change)"""
import json
import subprocess
import sys
import zlib
from pathlib import Path

import rom_speed_patch as speed
from rom_bot_check import symbols

HERE = Path(__file__).parent / "romhacks" / "rombot94"
MB, BASE, FIXES, BOT, SPEED, VERSION = 0x100000, 0x100000, (0x1022CC, 0x10C8D4), 0x110000, 0x17C000, 5
# 4.2's shifts: from this original address on, that many bytes later
SHIFTS = [(0, 0), (0xF7535, 8), (0xF75DE, 14), (0xF77B6, 4), (0xF7942, 16), (0xF7BD3, 34), (0xF8165, 50)]
MENU = (0xF7386, 0xF8165)                            # Game Setup's code: only the mod changed it
NO_ADDRESS = {0x102F08}                              # andi.w #$F,d3 / add.w d3,d3: looks like one
NOP = b"\x4e\x71"
# last in the module, so that nothing in it moves: NOSE4Web sets the credits' pointer in it
STEP = """
	even
RomBotMenuStep							;MoveMenuFrame by d0, a line at a time when that goes above the first line shown:
	tst.w	d0						;it scrolls up only from that line (Shootout and Practice skip Per. Length)
	bpl.s	.all
	move.w	d1,-(sp)
	move.w	d7,d1
	add.w	d0,d1
	asr.w	#1,d1
	cmp.w	(setupfirstline).w,d1
	movem.w	(sp)+,d1					;(leaves the flags)
	bge.s	.all
	move.w	d0,-(sp)
	moveq	#-2,d0
	jsr	(MoveMenuFrame).l
	move.w	(sp)+,d0
	addq.w	#2,d0
	bne.s	RomBotMenuStep
	rts
.all	jmp	(MoveMenuFrame).l
"""
# place, the original's bytes, what goes in (a name: that piece's address), what it is
HOOKS = [(0xF750E, "4240", "7008", "Shootout, down from Goalies: on to the new line"),
         (0xF7520, "610001b26100037c", "4eb9 RomBotMenuMove 4e71", "the cursor down"),
         (0xF75A2, "61000130610002fa", "4eb9 RomBotMenuMove 4e71", "the cursor up"),
         (0xF7756, "0c780003d4226f00000831fc0003d422", "4eb9 SXMenuScroll 4e714e714e714e714e71", "the list scrolls one line further"),
         (0xF777A, "0012", "0014", "the last line"),
         (0xF7942, "4a4766000060", "4ef9 RomBotMenuChange", "a line's value changed"),
         (0xF7B44, "0010", "0012", "the last line printed"),
         (0xF7B8E, "31fc0011b028", "4eb9 RomBotMenuValue", "a line's value printed"),
         (0xF7C08, "0003", "0004", "the arrow for more lines below"),
         (0xF80BC, "4eb900011a48", "4eb9 RomBotMenuName", "the lines' names"),
         (0xFF290, "227c000057b8", "4ef9 RomBotCredits", "the title's credits: ours first")]


def shift(a):
    return next(s for b, s in reversed(SHIFTS) if a >= b)


def back(v):
    return next((v - s for b, s in reversed(SHIFTS) if v - s >= b), None)


def long(b, i):
    return int.from_bytes(b[i:i + 4], "big")


def module(disasm):
    """menu94.asm and credits94.asm assembled at $100000 against the original's own addresses."""
    src, obj = disasm / "src", disasm / "output" / "obj"
    stock = symbols(obj / "nhl94.sym")
    defs = "".join(f"{d}\tequ\t{v}\n" for d, v in (("ROMBOT", 1), *((x, 0) for x in ("MSU", "FIGHT", "CPU", "FOURLINES", "ROSTERS", "DIFFICULTY"))) if d.lower() not in stock)
    lines = (disasm / "mods" / "setuplines" / "src" / "front" / "setuplines94.asm").read_text(encoding="latin-1").replace("\r\n", "\n")
    if "ROMBOT" not in lines:
        lines = lines.replace("+ROSTERS\t", "+ROSTERS+ROMBOT\t")
        a = "LgRosterStrings\n\tENDIF\n"
        assert lines.count(a) == 1
        lines = lines.replace(a, a + "\tIF ROMBOT\n\tdc.l\tRomBotChange,rbLevel,RomBotLevels\n\tENDIF\n")
    a = "SXShootoutMove\t"
    i = lines.index("\tbne.s\t.x", lines.index("cmpi.w\t#4,(OptPlayMode).w", lines.index(a)))
    assert i - lines.index(a) < 500
    lines = lines[:i] + "\tblt.s\t.x" + lines[i + 9:]                # play mode 5, NOSE4Web's Practice, skips the lines Shootout does
    text = defs + (HERE / "menu94.asm").read_text(encoding="utf-8") + "\n" + lines + "\n\teven\n" + (HERE / "credits94.asm").read_text(encoding="utf-8") + STEP
    (src / "rl_block.asm").write_text(text.replace("\r\n", "\n"), encoding="latin-1", newline="\r\n")
    top = (src / "nhl94.asm").read_text(encoding="latin-1")
    (src / "rl_top.asm").write_text(top + f"\n\tdcb.b\t${BASE:X}-*,$FF\nRlStart\n\tinclude\trl_block.asm\n\teven\nRlEnd\n", encoding="latin-1", newline="\r\n")
    args = (obj / "nhl94.rsp").read_text(encoding="latin-1").replace("CHECKSUM=1", "CHECKSUM=0")
    o = "..\\output\\obj\\rl"
    (obj / "rl.rsp").write_text(args[:args.rindex("nhl94.asm")] + f"rl_top.asm,{o}.raw.bin,{o},{o}", encoding="latin-1")
    (obj / "rl.raw.bin").unlink(missing_ok=True)
    r = subprocess.run([str(disasm / "assembler" / "Assembler.exe"), "@..\\output\\obj\\rl.rsp"], cwd=src, capture_output=True, text=True)
    assert (obj / "rl.raw.bin").exists() and "\n0 error" in r.stdout + r.stderr, (r.stdout + r.stderr)[-3000:]
    sym, raw = symbols(obj / "rl.sym"), (obj / "rl.raw.bin").read_bytes()
    assert sym["rlstart"] == BASE and sym["rlend"] <= FIXES[0]
    return raw[BASE:sym["rlend"]], {n: a for n, a in sym.items() if BASE <= a < sym["rlend"] and "." not in n}


def first_megabyte(orig, old):
    """The original with 4.2's fixes: a long that only follows the shift stays the original's, and so do the save memory's detours for ROMs over 2 MB
    ($100000-$1000D5 there, idle at this size), the sum check's constants and the speed-up's hooks (put in afresh)."""
    t, took = bytearray(orig), []
    leave = set(range(0x18E, 0x190)) | {0xFFAC8, 0xFFAC9} | set(range(0xFFADC, 0xFFAE0)) | set(range(0xFF290, 0xFF296)) | set(range(*MENU)) | set(range(0x76B2, 0x76B8))
    for i in range(MB - 50):
        if i in leave or old[i + shift(i)] == orig[i]:
            continue
        for a in range(i - 3, i + 1):
            v, w = long(orig, a), long(old, a + shift(a))
            if a % 2 == 0 and (0xF7000 <= v < MB and w == v + shift(v) or BASE <= w < BASE + 0xD6 or SPEED <= w < SPEED + 0x2000):
                break
        else:
            t[i] = old[i + shift(i)]
            took.append(i)
    return t, took


def main():
    disasm, old, oldsym, fast, out = (Path(x).resolve() for x in sys.argv[1:6])
    orig, old = (disasm / "output" / "nhl94.bin").read_bytes(), old.read_bytes()
    assert zlib.crc32(orig) == 0x9438F5DD and zlib.crc32(old) == 0xEBC97D84
    t, _ = first_megabyte(orig, old)
    for q in json.load(open(fast / "speed.json"))["pieces"]:           # its hooks, whole
        a, n = q["address"], len(q["old"]) // 2
        assert orig[a:a + n].hex() == q["old"]
        t[a:a + n] = orig[a:a + n]
    r = bytearray(t) + b"\xff" * (0x180000 - MB)
    block, names = module(disasm)
    r[BASE:BASE + len(block)] = block
    f0, f1 = FIXES
    r[f0:f1] = old[f0:f1]
    moved = []
    for i in range(f0, f1 - 3, 2):
        v = long(old, i)
        if MENU[0] <= v < MB and i not in NO_ADDRESS:
            assert orig[back(v):back(v) + 6] == old[v:v + 6] or orig[back(v):back(v) + 2] == old[v:v + 2], hex(i)
            r[i:i + 4] = back(v).to_bytes(4, "big")
            moved.append(i)
    end = 0x119600
    assert old[end:0x11B000] == b"\xff" * (0x11B000 - end)
    r[BOT:end] = old[BOT:end]
    at = BOT + 0x28
    assert old[BOT:BOT + 8] == b"ROMBOT94" and old[at - 2:at] == b"\x4e\xb9" and old[at:at + 4] == b"\x00\x10\x03\x00"
    r[at:at + 4] = names["rombotkey"].to_bytes(4, "big")
    r[BOT + 8], r[BOT + 10] = VERSION, 0
    for a, was, new, _ in HOOKS:
        n = b"".join(names[w.lower()].to_bytes(4, "big") if w.lower() in names else bytes.fromhex(w) for w in new.split())
        assert orig[a:a + len(n)].hex() == was, (hex(a), orig[a:a + len(n)].hex())
        r[a:a + len(n)] = n
    r[0x1A4:0x1A8] = (len(r) - 1).to_bytes(4, "big")
    r, says = speed.put(fast, bytes(r), SPEED)                          # sets the header's sum too
    print("speed-up:", [(n, w) for n, _, w in says if w], "all in" if all(y for _, y, _ in says) else "SOME LEFT OUT")
    out.write_bytes(r)
    sy, new = symbols(oldsym), {}
    bot = {n: a for n, a in sy.items() if BOT <= a < end}
    new.update({n: a for n, a in symbols(disasm / "output" / "obj" / "nhl94.sym").items() if a < MB})
    new.update({n: a for n, a in sy.items() if a >= 0xFF0000})
    new.update(bot)
    new.update(names)
    out.with_suffix(".sym").write_bytes(oldsym.read_bytes()[:8] + b"".join(a.to_bytes(4, "little") + b"\x06" + bytes([len(n)]) + n.encode("latin-1") for n, a in new.items()))
    runs = []
    for i in range(MB):
        if r[i] != orig[i]:
            if runs and i - runs[-1][1] <= 4:
                runs[-1][1] = i
            else:
                runs.append([i, i])
    runs = [(a & ~1, (b | 1) + 1) for a, b in runs]
    json.dump(dict(changes=[dict(address=f"{a:06X}", original=orig[a:b].hex(), now=r[a:b].hex()) for a, b in runs], names={n: f"{a:06X}" for n, a in names.items()}),
              open(out.with_suffix(".json"), "w"), indent=1)
    print(f"{out.name} {len(r)} bytes CRC32 {zlib.crc32(r):08X}; {len(runs)} places changed in the first megabyte; {len(moved)} addresses in the fixes put back; module {len(block)} bytes")


if __name__ == "__main__":
    main()
