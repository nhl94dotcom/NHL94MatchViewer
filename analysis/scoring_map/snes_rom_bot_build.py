"""Builds the SNES ROM bot (docs/ROM_BOT_PLAN.md step 8) into a finished SA-1 ROM: compiles romhacks/rombot94s/brain.py (py65816.py), names the
game's addresses from the build's symbol file and applies glue.asm with asar.

python snes_rom_bot_build.py ROM SYM ASAR OUT.sfc [--trace] [--level=N] [--off] [--control] [--skip]
--control: the original with the frame's hook only, the bot off: what the bot switched off is compared with.
--trace: for the checks (snes_rom_bot_check.py): what the brain sees each frame kept at $40:C200 as well. OUT.json beside it: the addresses."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import py65816
import snes_rom_bot_plays

HERE = Path(__file__).resolve().parent / "romhacks" / "rombot94s"
VERSION, RAM, RAMEND, TRACE, BANK = 1, 0xC000, 0xC1D0, 0xC200, 0xB98000
PIECES = 0xBA8000, 0xBB8000, 0xBC8000               # the goals followed, find.asm
OWN = dict(rbOn=0xC1D0, rbTeam=0xC1D2, rbLast=0xC1D4, rbOut=0xC1D6, rbCount=0xC1D8, rbPad=0xC1DA, rbAt=0xC1DC, rbLate=0xC1E0, rbMenu=0xC1F0)       # to $C1F1


def symbols(path):
    s = {}
    for l in open(path):
        p = l.split()
        if len(p) == 2 and ":" in p[0]:
            s[p[1]] = int(p[0].replace(":", ""), 16)
    return s


def find(rom, sym, name, bytes_, n=0, size=2000):
    """The n-th place of the bytes in the routine."""
    at = (sym[name] >> 16 & 0x7F) * 0x8000 + (sym[name] & 0x7FFF)
    p = at - 1
    for _ in range(n + 1):
        p = rom.index(bytes_, p + 1, at + size)
    return sym[name] + p - at


def w(v):
    return (v & 0xFFFF).to_bytes(2, "little")


def l(v):
    return (v & 0xFFFFFF).to_bytes(3, "little")


def assembled(data, s, asar, trace=False, menu=False, bank=BANK, pieces=PIECES):
    """The ROM with the bot in, its main piece at `bank`, the goals' three at `pieces` -> (the ROM, the bot's names, the compiler, the brain, where the job's hook is)."""
    c = py65816.Compiler(HERE / "brain.py")
    low = lambda a: a & 0xFFFF
    game = dict(X=low(s["Xpos"]), Y=low(s["Ypos"]), POS=low(s["position"]), FLAGS=low(s["pflags"]), FACE=low(s["facedir"]), PZ=low(s["puckz"]),
                ATTR=0x6E03, SHP=0x7363)
    g = {n: low(s[n]) for n in ("teampads", "cont1team", "cont2team", "pucky", "tmgoalie", "padchange", "padnew", "paddir", "JoyPad", "sflags",
                                "Xvel", "Yvel", "Xpos", "Ypos", "position", "pflags", "facedir", "puckz", "puckc", "penshotlive", "timestep")}
    g.update(clockstop=low(s["gmclock"]), ots=0x77D6, attr=game["ATTR"], shotspd=game["SHP"], updateplayers=s["updateplayers"], notdemo=s["notdemo"],
             newperiod=s["newperiod"], frames=0x400000 | low(s["gameframes"]), Bank=bank)
    cmp2 = find(data, s, "puckfaceoff", b"\xCD" + w(g["cont2team"]) + b"\xD0")
    at = (cmp2 >> 16 & 0x7F) * 0x8000 + (cmp2 & 0x7FFF)
    assert data[at + 3:at + 6] == b"\xD0\x03\x4C" and data[at + 8:at + 14] == b"\xCD" + w(g["cont2team"] + 2) + b"\xD0\x03\x4C"
    pull = find(data, s, "ChkGoalies", b"\xB9" + w(g["teampads"]) + b"\xD0")
    pat = (pull >> 16 & 0x7F) * 0x8000 + (pull & 0x7FFF)
    assert data[pat + 5:pat + 8] == b"\xAD" + w(g["pucky"]), "ChkGoalies"
    job = find(data, s, "DoGameFrame", b"\xA9" + w(s["updateplayers"]))
    new = b"\xAF" + l(s["newperiod"]) + b"\xD0"
    g.update(HookStart=find(data, s, "StartGame", b"\x9C" + w(g["teampads"]) + b"\x9C" + w(g["teampads"] + 2)),
             HookFigureJoy=find(data, s, "FigureJoy", b"\xAF" + l(s["notdemo"]), size=8), HookJob=job,
             HookLines1=find(data, s, "puckfaceoff", new), HookLines2=find(data, s, "puckfaceoff", new, 1),
             HookComp=cmp2, HookCompYes=int.from_bytes(data[at + 6:at + 8], "little"), HookPull=pull, HookPullNo=data[pat + 4] - 2 & 255,
             HookReturn=find(data, s, "ReturnGoalies", b"\x99" + w(g["tmgoalie"]) + b"\xB9" + w(g["teampads"])))
    jat = (job >> 16 & 0x7F) * 0x8000 + (job & 0x7FFF)
    assert data[jat + 7:jat + 10] == b"\xA9" + w(s["updateplayers"] >> 8), "DoGameFrame"
    with tempfile.TemporaryDirectory() as tmp:
        tmp, org = Path(tmp), (bank & 0xFFFF) + 0x400                         # twice: the brain goes after the glue
        for turn in range(3):
            c.find = pieces[2]
            code, sy, _ = c.build(RAM, game, bank >> 16, org, RAMEND)
            (tmp / "brain.bin").write_bytes(code)
            names = "".join(f"g{k} = ${v:06X}\n" for k, v in g.items()) + "".join(f"{k} = ${0x400000 | v:06X}\n" for k, v in OWN.items())
            names += "".join(f"b{k} = ${v:06X}\n" for k, v in {**{v: 0x400000 | c.addr[v] for v in list(c.vars) + ["VX", "VY"]},
                                                              **{f: bank & 0xFF0000 | sy[f] for f in ("reset", "step")}}.items())
            files, sizes = snes_rom_bot_plays.library().banks()
            for k, v in files.items():
                (tmp / f"{k}.bin").write_bytes(v)
            names += "".join(f"{v} = ${0x400000 | c.addr[v]:06X}\n" for v in c.vars if v.startswith("nn_"))
            names += "".join(f"!{k} = {v}\n" for k, v in sizes.items()) + "".join(f"!PIECE{k + 1} = ${v:06X}\n" for k, v in enumerate(pieces))
            head = f"!RAM = ${RAM:X}\n!RAMEND = ${RAMEND:X}\n!VERSION = ${VERSION:02X}\n!TRACE = {'$%X' % TRACE if trace else 0}\n!MENU = {int(menu)}\n"
            (tmp / "all.asm").write_text(head + names + (HERE / "glue.asm").read_text(encoding="utf-8") + "\n" + (HERE / "find.asm").read_text(encoding="utf-8"), encoding="utf-8")
            (tmp / "x.sfc").write_bytes(data)
            r = subprocess.run([asar, "--symbols=wla", f"--symbols-path={tmp / 'x.sym'}", str(tmp / "all.asm"), str(tmp / "x.sfc")], capture_output=True, text=True)
            if r.returncode:
                sys.exit(r.stdout + r.stderr)
            y = symbols(tmp / "x.sym")
            if y["RbBrain"] & 0xFFFF == org:
                break
            org = y["RbBrain"] & 0xFFFF
        assert y["RbBrain"] & 0xFFFF == org
        b = bytearray((tmp / "x.sfc").read_bytes())
    return b, y, c, code, jat


def main(rom, sym, asar, out, *flags):
    data, s, out = Path(rom).read_bytes(), symbols(sym), Path(out)
    trace, menu = "--trace" in flags, "OptRomBot" in s     # OptRomBot: a build with the Difficulty line in its Game Setup
    b, y, c, code, jat = assembled(data, s, asar, trace, menu)
    lv = (y["RbLevelByte"] >> 16 & 0x7F) * 0x8000 + (y["RbLevelByte"] & 0x7FFF)
    for f in flags:
        if f.startswith("--level="):
            b[lv] = int(f[8:])
        if f == "--off":
            b[lv - 1] = 0
    if "--control" in flags:                         # the bot off and every hook but the job's undone: the same timing, the original's code
        b[lv - 1] = 0
        for i in range(len(b)):
            if b[i] != data[i] and not (BANK >> 16 & 0x7F) * 0x8000 <= i < (BANK >> 16 & 0x7F) * 0x8000 + 0x8000 and not (PIECES[0] >> 16 & 0x7F) * 0x8000 <= i < (PIECES[0] >> 16 & 0x7F) * 0x8000 + 0x18000 and not jat <= i < jat + 10:
                b[i] = data[i]
    if "--skip" in flags:                            # to play at home: from power-on straight to Game Setup (the user, 2026-12-24); the intro and the title not called
        for n in ("IntroSequence", "TitleScreen"):
            q = find(bytes(b), s, "Opening", b"\x22" + l(s[n]), size=160)
            q = (q >> 16 & 0x7F) * 0x8000 + (q & 0x7FFF)
            b[q:q + 4] = b"\xEA" * 4
    b[0x7FDC:0x7FE0] = b"\xFF\xFF\x00\x00"
    k = sum(b) & 0xFFFF
    b[0x7FDC:0x7FE0] = w(k ^ 0xFFFF) + w(k)
    out.write_bytes(b)
    diff = [i for i in range(len(b)) if b[i] != data[i]]
    json.dump(dict(size=y["RbEnd"] - y["RbName"], brain=len(code), ram_end=c.end, own=OWN, trace=TRACE if trace else 0, level=lv,
                   addr={v: c.addr[v] for v in c.vars}, state=[v for v, q in c.vars.items() if q == "state"]), open(out.with_suffix(".json"), "w"))
    print(f"{out.name}: {y['RbEnd'] - y['RbName']} bytes (brain {len(code)}), memory to $40:{c.end - 1:X}; "
          f"{sum(1 for i in diff if not (BANK >> 16 & 0x7F) * 0x8000 <= i < (BANK >> 16 & 0x7F) * 0x8000 + 0x8000)} bytes changed in the game's own code")


if __name__ == "__main__":
    main(*sys.argv[1:])
