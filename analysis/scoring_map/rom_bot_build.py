"""Builds the ROM bot (docs/ROM_BOT_PLAN.md) over a scratch copy of the Genesis disassembly: analysis/scoring_map/romhacks/rombot94/ laid in
as a mod of its own, the hooks put in here (each the size of what it replaces, so no address in the game moves).

python rom_bot_build.py DISASM_COPY MODS...    e.g. speed,rombot (to play), perfprobe,speed and perfprobe,speed,rombot
(to measure). --ram-e602: the bot's memory at $FFE602, for the check with the
bot off only (the timing probe's log lies over $FFEA00 there). The ROMs land in DISASM_COPY/output/nhl94-<mods>.bin. In that copy the boot screens (its bootinfo mod) are
switched off; the clone itself is never touched."""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from snes_rom_bot_plays import genesis_asm

HERE = Path(__file__).resolve().parents[2] / "analysis" / "scoring_map" / "romhacks" / "rombot94"
HOOKS = [       # file, what stands there (once, after the label), what goes in
    ("engine/setup94.asm", "FigureJoy\t", "\tmovem.l\t(sp)+,d0-d3/a0-a1\n\trts\n", "\tjmp\t(RomBotJoin).l\n"),
    ("engine/hockey94.asm", "periodicevents\t", "\tjsr\t(PenaltyManager).l\n", "\tjsr\t(RomBotFrame).l\n"),
    ("engine/logic94.asm", "updateplayers\t", "\tbsr.w\tReadJoy2\n\tmoveq\t#2,d4\t\t\t\t\t;pad index for cont 2 player\n",
     "\tjsr\t(RomBotJoy2).l\n"),
    ("engine/logic94.asm", "SetFaceoffComputerLine\t", "\tcmp.w\t(cont2team).w,d0\n", "\tcmp.w\t(rbHuman).w,d0\n"),
    ("engine/logic94.asm", ".nopen\t", "\tcmp.w\t(cont2team).w,d0\n", "\tcmp.w\t(rbHuman).w,d0\n"),
    ("engine/logic94.asm", "ReturnGoalies\t", "\tcmp.w\t(cont2team).w,d0\n", "\tcmp.w\t(rbHuman).w,d0\n"),
    ("front/records94.asm", "UserNameEntry\t", "\ttst.w\t(cont2team).w\n", "\ttst.w\t(rbHuman).w\n"),
    ("front/title94.asm", "\tmovea.l\t#Credits,a1", "\tmovea.l\t#CreditsPages,a1\n.loop3", "\tjmp\t(RomBotCredits).l\nRomBotTitleLoop\n.loop3"),     # ours first
]


def lay(disasm, speed=False):
    mod = disasm / "mods" / "rombot"
    (mod / "src").mkdir(parents=True, exist_ok=True)
    for f in ("rombot94.asm", "brain94.asm", "credits94.asm"):
        s = (HERE / f).read_bytes()
        if "--ram-e602" in sys.argv:                 # rom_bot_check.py off_a / off_b: clear of the timing probe's log
            s = s.replace(b"PALflag+$B0E", b"PALflag+$710")
        if speed:                                    # abdulahmad's speed mod, with permission (2026-12-24)
            s = s.replace(b"'disassembly by'", b"'disassembly and speed-up by'")
        (mod / "src" / f).write_bytes(s)
    (mod / "src" / "goals94.asm").write_text(genesis_asm(), encoding="latin-1", newline="\r\n")      # people's goals, made here
    boot = disasm / "mods" / "bootinfo" / "mod.json"     # his boot screens left out, as agreed with him: credits in the title's instead
    boot.write_text(json.dumps(dict(json.loads(boot.read_text(encoding="utf-8")), always=False), indent=2), encoding="utf-8")
    (mod / "README.md").write_text("The ROM bot of the NHL94 Match Viewer project.\n")
    (mod / "mod.json").write_text(json.dumps(dict(
        title="ROM bot", code="ROMBOT", section="developer", source="NHL94 Match Viewer project",
        about="The computer's team played by a bot through controller 2.", includeHigh=["rombot94.asm", "brain94.asm", "goals94.asm", "credits94.asm"],
        needs=["setuplines"], defines=dict(ROMBOT=1), conflicts=["cpu"]), indent=1))
    lines = disasm / "mods" / "setuplines"             # abdulahmad's mod for more Game Setup lines: ours the last
    menu, patch = lines / "src" / "front" / "setuplines94.asm", lines / "src.patch"
    s = menu.read_bytes().decode("latin-1")
    if "ROMBOT" not in s:
        nl = "\r\n" if "\r\n" in s else "\n"
        assert s.count("+ROSTERS\t") == 1 and s.count("LgRosterStrings" + nl + "\tENDIF" + nl) == 1
        s = s.replace("+ROSTERS\t", "+ROSTERS+ROMBOT\t").replace("LgRosterStrings" + nl + "\tENDIF" + nl, nl.join((
            "LgRosterStrings", "\tENDIF", "\tIF ROMBOT", "\tdc.l\tRomBotChange,rbLevel,RomBotLevels", "\tENDIF", "")))
        menu.write_bytes(s.encode("latin-1"))
        d = patch.read_bytes().decode("latin-1")
        a = "+\t\tString\t'Roster       '\r\n+\t\tENDIF\r\n"
        assert d.count(a) == 1 and d.count(" +800,26 @@") == 1
        d = d.replace(a, a + "+\t\tIF ROMBOT\r\n+\t\tString\t'Difficulty   '\r\n+\t\tENDIF\r\n").replace(" +800,26 @@", " +800,29 @@")
        patch.write_bytes(d.encode("latin-1"))
    with tempfile.TemporaryDirectory() as tmp:
        for f in {h[0] for h in HOOKS}:
            raw = (disasm / "src" / f).read_bytes().decode("latin-1")
            nl = "\r\n" if "\r\n" in raw else "\n"
            t = raw.replace("\r\n", "\n")
            for g, label, old, new in HOOKS:
                if g == f:
                    # the label at a line's start, the .nopen one being the goalie check's
                    at = t.index("\n" + label) if label[0] != "." else t.index("\n.nopen\t", t.index("\tst\ttmgoalie(a2)\t\t\t\t;sets to FFFF"))
                    i = t.index(old, at)
                    assert i - at < 9000, (f, label)
                    t = t[:i] + new + t[i + len(old):]
            for side, text in (("a", raw), ("b", t.replace("\n", nl))):
                p = Path(tmp) / side / "src" / f
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(text.encode("latin-1"))
        d = subprocess.run(["git", "diff", "--no-index", "--no-prefix", "a/src", "b/src"], cwd=tmp, capture_output=True).stdout
        (mod / "src.patch").write_bytes(d)


if __name__ == "__main__":
    disasm = Path(sys.argv[1])
    for mods in (x for x in sys.argv[2:] if x[0] != "-"):
        lay(disasm, "speed" in mods.split(","))
        r = subprocess.run(["node", "tools/build.js", "--mods", mods], cwd=disasm, capture_output=True, text=True)
        log = r.stdout + r.stderr
        print(mods, "exit", r.returncode)
        print("\n".join(x for x in log.splitlines() if "error" in x.lower() or "warning" in x.lower() or "patched" in x or "hunk" in x)
              or log[-1500:])
        sym = disasm / "output" / "obj" / "nhl94.sym"
        if sym.exists():
            shutil.copy(sym, disasm / "output" / f"nhl94-{'-'.join(sorted(mods.split(',')))}.sym")
