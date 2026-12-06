"""Shootout shooters from Sc1 (NOSE4Web, 2026-12-04: the r2sc1 builds, SNES and NHL '95). Shootout mode from the menu with HOME at home and AWAY
away (Play Mode 4 / Game Setup mode $C), the computer on both sides: the two lists as the game holds them once the shootout's lists are built, by
name (the ROM's roster).
  SNES      homeshooters $1D71 / awayshooters $1D79: bytes, the goalie then the five shooters, roster index + 1
  NHL '95   homeshooters $D186 / awayshooters $D194: six words, the shooters from the last slot back (RW, C, LW, RD, LD, G), roster index; the
            rosters from the team data at HomeTeamRosterPtr ($C2A6, +$366 the visitors)
python shootout_sc1_check.py ROM OUT HOME AWAY"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import lowload  # noqa: E402
import menu_shots as M  # noqa: E402


def gen_roster(rom, team):
    players_off = struct.unpack_from(">H", rom, team)[0]
    out, off = [], team + players_off
    while True:
        n = struct.unpack_from(">H", rom, off)[0]
        if not 2 < n <= 40:
            return out
        out.append(rom[off + 2:off + n].decode("latin-1").rstrip("\x00"))
        off += n + 8


def snes(rom, out, home, away):
    from snes_60fps_cvc import Mem, computer_only
    from systems.snes import read_teams
    teams = read_teams(Path(rom))
    e = M.emulator(rom)
    m = Mem(e, rom)
    M.play(e, "w1800 START w240" if m.sa1 else "w1500 START w240 START w240", out)
    for _ in range(8):
        if m.w(0x34BC) == 4:
            break
        M.play(e, "RIGHT w30", out)
    for row, addr, want in ((1, 0x34BE, home), (2, 0x34C0, away)):              # the teams by the pad: DOWN to the row, RIGHT until it holds the team
        M.play(e, "DOWN w30", out)
        for _ in range(40):
            if m.w(addr) == want:
                break
            M.play(e, "RIGHT w20", out)
    print("teams on the menu", m.w(0x34BE), m.w(0x34C0), flush=True)
    e.run(30)
    for _ in range(40):
        if m.w(0x1D81) & 0xFF and m.w(0x1D71) & 0xFF:
            break
        e.run(4, hold=["START"])
        e.run(150)
        computer_only(m)
    e.run(60)
    e.screenshot(out / "lists.png")
    for side, at, t in (("home", 0x1D71, m.w(0x1C98)), ("away", 0x1D79, m.w(0x1C9A))):
        buf, o = m.at(at)
        got = [buf[o + i] for i in range(6)]
        names = [teams[t]["players"][v - 1]["name"] if 0 < v <= len(teams[t]["players"]) else f"?{v}" for v in got]
        print(f"{side} {teams[t]['name']} (team {t}): {names[0]}; {', '.join(names[1:])}   (bytes {got})", flush=True)


def gen95(rom, out, home, away):
    from emu import Emu
    data = Path(rom).read_bytes()
    e = Emu(rom)
    e.run(1500)
    for _ in range(3):
        e.run(6, hold=["START"]); e.run(200)
    for _ in range(16):
        if e.b(0xD282) == 0xC:
            break
        e.run(6, hold=["RIGHT"]); e.run(24)
    for line, want in ((1, home), (2, away)):                                    # the teams by the pad
        e.run(6, hold=["DOWN"]); e.run(24)
        for _ in range(30):
            if e.b(0xD282 + line) == want:
                break
            e.run(6, hold=["RIGHT"]); e.run(24)
    print("mode and teams on the menu", e.b(0xD282), e.b(0xD283), e.b(0xD284), flush=True)
    e.run(30)
    e.run(6, hold=["START"]); e.run(300)
    e.run(6, hold=["START"]); e.run(400)
    e.screenshot(out / "lists.png")
    for side, at, k in (("home", 0xD186, 0), ("away", 0xD194, 1)):
        team = e.w(0xC2A6 + 0x366 * k) << 16 | e.w(0xC2A8 + 0x366 * k)
        roster = gen_roster(data, team)
        got = [e.w(at + 2 * i) for i in range(6)]
        names = [roster[v] if v < len(roster) else f"?{v}" for v in reversed(got)]
        tname = e.w(0xBF54 + 2 * k)
        print(f"{side} team {tname} (data ${team:X}): {names[0]}; {', '.join(names[1:])}   (words {got})", flush=True)


def main():
    rom, out, home, away = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    out.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    (gen95 if rom.lower().endswith(".bin") else snes)(rom, out, home, away)


if __name__ == "__main__":
    main()
