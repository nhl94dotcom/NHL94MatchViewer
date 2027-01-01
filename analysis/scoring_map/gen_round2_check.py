"""NOSE4Web's playoffs from round 2 and shootout shooters from Sc1 (2026-12-01; nhl94_round2_shootoutSc1.bin: NewPO
stores bosgames 7 / gamelevel 1 at $17D52, the 32 draws hold 8 teams as bye pairs, InitShooters reads line 2 at
$FC59C). Modes, one emulator each:

  newpo ROM OUT TEAM WAIT     Game Setup, Team 1 = TEAM, New Playoffs (best of 7) entered by the pad after power-on
                              random seed number WAIT (one case a process: the core is one DLL): the tree read from RAM (postarts, bosgames,
                              gamelevel, potreeteam, WinBits, potree's 31 bytes) checked against the ROM's draw row:
                              round 1 = the row, round 2 = its even slots, gamelevel 1, Team 1 at an even slot of it.
                              The tree screen and its pages (LEFT, RIGHT) as OUT/tree_T_W*.png.
  play ROM OUT TEAM MODE      New Playoffs for TEAM (MODE 2 single games, 3 best of 7), every game played by the
                              computer on both sides with Team 1's side made to win at the end of regulation (so the
                              playoffs go to the final), or not (MODE 2x / 3x: as played). After each game the state
                              (as newpo), the series wins (gstruct) and the play mode; at each game's start a
                              screenshot (the ticker's round title). The save memory kept after every game
                              (OUT/sram_N.bin) with the state (OUT/state_N.json).
  cont ROM OUT N              Power-on with OUT/sram_N.bin, Continue Playoffs entered by the pad: the state read back
                              against OUT/state_N.json; then the next game played as in play.
  shoot ROM OUT HOME AWAY     Shootout from Game Setup: homeshooters / awayshooters ($D57A / $D588) against each team's
                              data lines 1 (NLC) and 2 (Sc1), slots G LD RD LW C RW reversed, less 1; then Shootout SetUp
                              from the intermission menu: C, DOWN, C on the first slot, the lists again.
  season ROM OUT              A regular-season game tied 1-1 with 3 s of period 3 left (a build with the season
                              shootout): the lists when its flag ($FFF082) is set, against both teams' lines.

python gen_round2_check.py MODE ROM OUT ..."""
import ctypes as C
import json
import struct
import sys
from pathlib import Path

import gen_ot_check as G
import lowload
from emu import Emu

TEAM1, TEAM2, ITEM, OPTPEN, OPTLINE, PERLEN = 0xD04C, 0xD04E, 0xCF20, 0xD056, 0xD058, 0xD050
POSTARTS, BOSGAMES, GAMELEVEL, POTREETEAM, POJOY, WINBITS, POTREE = 0xCEE8, 0xCEEA, 0xCEEC, 0xCEEE, 0xCEF0, 0xCEF2, 0xCEF4
GSTRUCT, HOMETEAM, VISTEAM = 0xCE66, 0xC330, 0xC332
HOMESH, AWAYSH, SOFLAG, GMODE2 = 0xD57A, 0xD588, 0xF082, 0xC2FA
CONT1, CONT2, HM, AW, BASE, SZ = 0xC328, 0xC32A, 0xC6DA, 0xCA3E, 0xB04A, 0x80
DRAWS, TEAMLIST = 0x5576, 0x30E


def press(e, b, n=1):
    for _ in range(n):
        e.run(4, hold=[b])
        e.run(26)


def boot(e, wait=0):
    e.run(900 + wait)
    e.run(4, hold=["START"])
    e.run(120)
    if not G.os.environ.get("NHL94_ONE_START"):
        e.run(4, hold=["START"])
    e.run(320)


def state(e):
    return dict(postarts=e.w(POSTARTS), bosgames=e.w(BOSGAMES), gamelevel=e.w(GAMELEVEL), potreeteam=e.w(POTREETEAM),
                pojoy=e.w(POJOY), winbits=e.w(WINBITS), potree=[e.b(POTREE + i) for i in range(31)],
                series=[[e.w(GSTRUCT + 16 * g + o) for o in range(0, 16, 2)] for g in range(8)],
                mode=e.w(G.PLAYMODE), team1=e.w(TEAM1), team2=e.w(TEAM2))


def check_tree(rom, s, team):
    row = list(rom[DRAWS + 16 * s["postarts"]:DRAWS + 16 * s["postarts"] + 16])
    t = s["potree"]
    probs = []
    if t[:16] != row:
        probs.append("round 1 is not the draw row")
    if t[16:24] != row[0::2]:
        probs.append(f"round 2 {t[16:24]} is not the row's even slots {row[0::2]}")
    if s["gamelevel"] != 1:
        probs.append(f"gamelevel {s['gamelevel']}")
    if t[s["potreeteam"]] != team or s["potreeteam"] % 2:
        probs.append(f"potreeteam {s['potreeteam']} holds {t[s['potreeteam']]}")
    return row, probs


def to_mode(e, want):
    """Play Mode by the pad from Regular Season, as a player does (ChangeOption runs FigureJoy, then NewPO /
    ContinuePlayoffs; Continue Playoffs with nothing saved goes on to New Playoffs)."""
    e.setw(G.PLAYMODE, 0)
    e.run(30)
    key = "LEFT" if want == 4 else "RIGHT"
    for _ in range(8):
        if e.w(G.PLAYMODE) == want:
            return True
        before = e.w(G.PLAYMODE)
        press(e, key)
        if e.w(G.PLAYMODE) == before:
            press(e, key)
    return e.w(G.PLAYMODE) == want


def shot(e, path):
    e.screenshot(path)


def sram(e):
    p, n = e.lib.retro_get_memory_data(0), e.lib.retro_get_memory_size(0)
    return (C.c_ubyte * n).from_address(p)


def lines(rom, team):
    p = struct.unpack(">I", rom[TEAMLIST + 4 * team:TEAMLIST + 4 * team + 4])[0]
    ls = p + struct.unpack(">H", rom[p + 6:p + 8])[0]
    return [[b - 1 for b in reversed(rom[ls + 8 * i:ls + 8 * i + 6])] for i in range(2)]   # NLC, Sc1 as the list


def newpo(rom_path, out, teams, waits):
    rom = Path(rom_path).read_bytes()
    bad = 0
    for team in teams:
        for w in waits:
            e = Emu(rom_path)
            G.to_setup(e, out)
            e.run(120)
            e.setw(TEAM1, team)
            e.setw(TEAM2, (team + 1) % 10)
            e.run(30)
            e.setl(0xD066, (0x2545F491 * (w + 1) + team) & 0xFFFFFFFF or 1)     # the random seed: another draw row
            ok = to_mode(e, 3)
            s = state(e)
            row, probs = check_tree(rom, s, team)
            bad += bool(probs) or not ok
            print(f"team {team} wait {w}: mode {s['mode']} draw {s['postarts'] + 1} {row}; round 2 {s['potree'][16:24]}; "
                  f"potreeteam {s['potreeteam']}, bosgames {s['bosgames']}, gamelevel {s['gamelevel']}, WinBits "
                  f"${s['winbits']:04X}; {'OK' if not probs and ok else probs}", flush=True)
            if w == 0:
                e.run(4, hold=["START"]); e.run(400)
                shot(e, out / f"tree_{team}_{w}.png")
                for k, key in enumerate(("LEFT", "RIGHT", "RIGHT")):
                    e.run(4, hold=[key]); e.run(200)
                    shot(e, out / f"tree_{team}_{w}_{k + 1}{key[0]}.png")
    if bad:
        print("PROBLEM")


def play_games(e, out, rom, team, force, tag, n0=0, limit=40):
    """Play the playoffs on from Game Setup (Continue Playoffs or New Playoffs set): until the play mode leaves 1."""
    lowload.gentle()
    prev = (e.w(BOSGAMES), e.w(GAMELEVEL))
    games, f, still, last, started, shot_at = n0, 0, 0, None, False, None
    print(f"{tag}: start {state(e)['potree'][16:24]} level {prev[1]} game {prev[0]} mode {e.w(G.PLAYMODE)}", flush=True)
    while f < 60 * 60 * 60 * 3 and games < limit:
        if f % 60 == 0:
            e.setw(CONT1, 0)
            e.setw(CONT2, 0)
            for k in range(12):
                e.setb(BASE + SZ * k + 0x62, e.b(BASE + SZ * k + 0x62) & ~8)
            c = e.w(G.CLOCK)
            still = still + 1 if c == last else 0
            last = c
            if f % 3600 == 0:
                lowload.breathe()
        play = e.b(G.SCREEN) == 0
        if play and not started and still == 0 and f % 60 == 1:
            started, shot_at = True, f + 30
        if shot_at == f:
            shot(e, out / f"{tag}_game{games + 1:02d}_start.png")
        if force and play and e.w(G.GSP) == 2 and e.w(G.CLOCK) <= 4:
            home = e.w(HOMETEAM) == team
            me, them = (HM, AW) if home else (AW, HM)
            if e.w(me) <= e.w(them):
                e.setw(me, e.w(them) + 1)
        hold = ["START"] if (not play and f % 90 < 4) or (play and still >= 8 and f % 60 < 2) else []
        e.run(1, hold=hold)
        f += 1
        now = (e.w(BOSGAMES), e.w(GAMELEVEL))
        if now != prev or (e.w(G.PLAYMODE) != 1 and games > n0 and started):
            if now != prev:
                games += 1
                s = state(e)
                print(f"{tag} game {games}: level {s['gamelevel']} game {s['bosgames']} mode {s['mode']} WinBits "
                      f"${s['winbits']:04X}; rounds 2-4 {s['potree'][16:24]} {s['potree'][24:28]} {s['potree'][28:30]} "
                      f"{s['potree'][30]}; series wins {[r[2:4] for r in s['series'][:4]]}; teams "
                      f"{e.w(HOMETEAM)}-{e.w(VISTEAM)} score {e.w(HM)}-{e.w(AW)}", flush=True)
                (out / f"state_{games}.json").write_text(json.dumps(s))
                (out / f"sram_{games}.bin").write_bytes(bytes(sram(e)))
                prev, started = now, False
            if e.w(G.PLAYMODE) != 1 and games > n0:
                print(f"{tag}: playoffs over after {games} games (play mode {e.w(G.PLAYMODE)})", flush=True)
                return games
    print(f"{tag}: stopped at {games} games, frame {f}")
    return games


def play(rom_path, out, team, mode):
    rom = Path(rom_path).read_bytes()
    force = not mode.endswith("x")
    e = Emu(rom_path)
    G.to_setup(e, out)
    e.run(120)
    e.setw(PERLEN, 0)
    e.setw(TEAM1, team)
    e.setw(TEAM2, (team + 1) % 10)
    to_mode(e, int(mode[0]))
    s = state(e)
    row, probs = check_tree(rom, s, team)
    print(f"new playoffs for {team}: draw {s['postarts'] + 1} {row}, {probs or 'tree OK'}")
    play_games(e, out, rom, team, force, f"play{mode}")


def cont(rom_path, out, n):
    rom = Path(rom_path).read_bytes()
    want = json.loads((out / f"state_{n}.json").read_text())
    e = Emu(rom_path)
    mem = sram(e)
    data = (out / f"sram_{n}.bin").read_bytes()
    for i, v in enumerate(data):
        mem[i] = v
    G.to_setup(e, out)
    e.run(120)
    ok = to_mode(e, 1)
    s = state(e)
    keys = ("postarts", "bosgames", "gamelevel", "potreeteam", "winbits", "potree", "series")
    diffs = [k for k in keys if s[k] != want[k]]
    print(f"continue after game {n}: mode {s['mode']} ({ok}); differs from the saved state in: {diffs or 'nothing'}")
    for k in diffs:
        print(f"  {k}: now {s[k]} saved {want[k]}")
    team = s["potree"][s["potreeteam"]]
    play_games(e, out, rom, team, True, f"cont{n}", n0=n, limit=n + int(sys.argv[5]) if len(sys.argv) > 5 else n + 2)


def shooters(e):
    return [e.w(HOMESH + 2 * i) for i in range(6)], [e.w(AWAYSH + 2 * i) for i in range(6)]


def shoot(rom_path, out, home, away):
    rom = Path(rom_path).read_bytes()
    e = Emu(rom_path)
    G.to_setup(e, out)
    e.run(120)
    e.setw(TEAM1, home)
    e.setw(TEAM2, away)
    to_mode(e, 4)
    e.run(4, hold=["START"])
    e.run(300)
    h, a = shooters(e)
    for name, got, t in (("home", h, e.w(HOMETEAM)), ("away", a, e.w(VISTEAM))):
        nlc, sc1 = lines(rom, t)
        print(f"{name} team {t}: shooters {got}; Sc1 {sc1} {'= Sc1' if got == sc1 else ''}; NLC {nlc} "
              f"{'= NLC' if got == nlc else ''}")
    shot(e, out / "shootout_menu.png")
    print("intermission menu item", e.w(ITEM))
    press(e, "DOWN")
    print("item after DOWN", e.w(ITEM))
    e.run(4, hold=["C"]); e.run(120)
    shot(e, out / "setup_screen.png")
    e.run(4, hold=["C"]); e.run(90)
    shot(e, out / "select_list.png")
    press(e, "DOWN")
    e.run(4, hold=["C"]); e.run(90)
    shot(e, out / "after_pick.png")
    h2, a2 = shooters(e)
    print(f"after C, DOWN, C on the first slot: home {h2} away {a2} (changed: home {h2 != h}, away {a2 != a})")
    e.run(4, hold=["START"]); e.run(200)
    shot(e, out / "back_to_menu.png")
    print("after START:", shooters(e))


def season(rom_path, out):
    rom = Path(rom_path).read_bytes()
    e = Emu(rom_path)
    G.to_setup(e, out)
    if not G.into_play(e):
        print("never reached play")
        return
    e.setw(G.PLAYMODE, 0)
    e.setw(G.GSP, 2)
    e.setw(G.CLOCK, 3)
    e.setw(HM, 1)
    e.setw(AW, 1)
    before = shooters(e)
    for f in range(60 * 60 * 10):
        if f % 60 == 0:
            e.setw(CONT1, 0)
            e.setw(CONT2, 0)
        e.run(1, hold=["START"] if e.b(G.SCREEN) != 0 and f % 90 < 4 else [])
        if e.b(SOFLAG):
            e.run(30)
            h, a = shooters(e)
            print(f"season shootout on at frame {f} (gmode2 ${e.w(GMODE2):04X}); before {before}")
            for name, got, t in (("home", h, e.w(HOMETEAM)), ("away", a, e.w(VISTEAM))):
                nlc, sc1 = lines(rom, t)
                print(f"{name} team {t}: shooters {got}; Sc1 {sc1} {'= Sc1' if got == sc1 else ''}; NLC {nlc} "
                      f"{'= NLC' if got == nlc else ''}")
            return
    print("no shootout")


def main():
    mode, rom, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    if mode == "newpo":
        newpo(rom, out, [int(sys.argv[4])], [int(sys.argv[5])])
    elif mode == "play":
        play(rom, out, int(sys.argv[4]), sys.argv[5])
    elif mode == "cont":
        cont(rom, out, int(sys.argv[4]))
    elif mode == "shoot":
        shoot(rom, out, int(sys.argv[4]), int(sys.argv[5]))
    elif mode == "season":
        season(rom, out)


if __name__ == "__main__":
    main()
