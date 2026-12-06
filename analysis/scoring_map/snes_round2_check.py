"""NOSE4Web's SNES playoffs from round 2 (2026-12-04: r2sc1_snes_1mb / _2mb / _sa1; 10 teams in the menu, the 32 draws as bye pairs, NewPO
starting at round 2). The NHL '94 Genesis test (gen_round2_check.py) on the SNES. Modes, one emulator each:

  newpo ROM OUT TEAM SEED      Play Mode New Playoffs (best of 7) by the pad, Opt1team = TEAM, START: setoptions runs NewPO. The tree from RAM (postarts,
                               potreeteam, potree's 31 bytes, bosgames, playoffRoundIdx, WinBits) checked: round 2 = the draw row's even slots, 8
                               different teams, all menu teams (0-9), TEAM among them at potreeteam, the round 1. Screenshots of what follows.
  play ROM OUT TEAM MODE       New Playoffs for TEAM (MODE 2 single games, 3 best of 7; 2x / 3x as played, 2l / 3l TEAM made to lose), every game the
                               computer on both sides, 60-second periods, TEAM's side put ahead (or behind) at the end of regulation. After each game the
                               state, the series wins (gspotwins / gspobwins) and the password (PassWord, 16 characters): OUT/state_N.json.
  pw ROM OUT N [GAMES]         Power-on, Play Mode Continue Playoffs, the password of OUT/state_N.json put in the password screen's buffer and START: the
                               state against the saved one, then GAMES more games (default 2) as in play.
python snes_round2_check.py MODE ROM OUT ..."""
import json
import sys
from pathlib import Path

import lowload
import menu_shots as M
from snes_60fps_cvc import PADSIDE, Mem, computer_only

OPTPLAYMODE, OPT1, OPT2 = 0x34BC, 0x34BE, 0x34C0
POSTARTS, POTREE, POTREETEAM, POJOY, ROUND, BOSGAMES, WINBITS = 0x34D0, 0x34D2, 0x34F2, 0x34CE, 0x35D4, 0x0ACF, 0x0AD5
GSPOT, GSPOB, GSFLAGS, PASSWORD = 0x3548, 0x3558, 0x3598, 0x34F4
HOMETEAM, VISTEAM, HOME, VIS, GSP, CLOCK, CLOCKSTOP, SFLAGS = 0x1C98, 0x1C9A, 0x178E, 0x1790, 0x1630, 0x1632, 0x15D6, 0x15D8
SEED = 0x0792


def b(m, a):
    buf, o = m.at(a)
    return buf[o]


def setb(m, a, v):
    buf, o = m.at(a)
    buf[o] = v


def state(m):
    return dict(postarts=m.w(POSTARTS), potreeteam=m.w(POTREETEAM), pojoy=m.w(POJOY), round=m.w(ROUND), bosgames=m.w(BOSGAMES),
                winbits=m.w(WINBITS), potree=[b(m, POTREE + i) for i in range(31)], spot=[m.w(GSPOT + 2 * i) for i in range(8)],
                spob=[m.w(GSPOB + 2 * i) for i in range(8)], flags=[m.w(GSFLAGS + 2 * i) for i in range(8)],
                password=[b(m, PASSWORD + i) for i in range(16)], mode=m.w(OPTPLAYMODE), team1=m.w(OPT1))


def check_tree(s, team):
    t, probs = s["potree"], []
    if t[16:24] != t[0:16:2]:
        probs.append(f"round 2 {t[16:24]} is not round 1's even slots {t[0:16:2]}")
    if t[0:16:2] != t[1:16:2]:
        probs.append(f"round 1 isn't bye pairs: {t[:16]}")
    if len(set(t[16:24])) != 8:
        probs.append(f"round 2 hasn't 8 different teams: {t[16:24]}")
    if any(x > 9 for x in t[16:24]):
        probs.append("a team outside the menu's 10")
    if s["round"] != 1:
        probs.append(f"round index {s['round']}")
    if t[s["potreeteam"]] != team or s["potreeteam"] % 2:
        probs.append(f"potreeteam {s['potreeteam']} holds {t[s['potreeteam']] if s['potreeteam'] < 31 else '?'}")
    return probs


def boot(rom, out, mode, team, seed=0):
    e = M.emulator(rom)
    m = Mem(e, rom)
    M.play(e, f"w{(1800 if m.sa1 else 1500) + 17 * seed} START w240" + ("" if m.sa1 else " START w240"), out)
    for _ in range(10):
        if m.w(OPTPLAYMODE) == mode:
            break
        M.play(e, "RIGHT w30", out)
    if team is not None:
        m.setw(OPT1, team)
        m.setw(OPT2, (team + 1) % 10)
    e.run(30)
    return e, m


def at_player_select(m):
    """Pad 1 Not Playing before a game (period 0, 0-0, not paused): the only place a RIGHT is safe (on the intermission menu it quit the game)."""
    return m.w(PADSIDE) == 0xFFFE and m.w(GSP) == 0 and m.w(HOME) == 0 and m.w(VIS) == 0 and not m.w(SFLAGS) & 1


def wait_change(e, m, keys, frames=900):
    before = {k: m.w(k) for k in keys}
    for _ in range(frames // 10):
        e.run(10)
        if any(m.w(k) != v for k, v in before.items()):
            e.run(20)
            return True
    return False


def newpo(rom, out, team, seed):
    e, m = boot(rom, out, 3, team, seed)
    print(f"play mode {m.w(OPTPLAYMODE)}, team 1 {m.w(OPT1)}", flush=True)
    e.run(4, hold=["START"])
    wait_change(e, m, (POSTARTS, POTREETEAM, ROUND, WINBITS), 600)
    e.run(60)
    s = state(m)
    probs = check_tree(s, team)
    t = s["potree"]
    print(f"team {team} seed {seed}: draw {s['postarts'] + 1}, round 1 {t[:16]}, round 2 {t[16:24]}, potreeteam {s['potreeteam']}, round index "
          f"{s['round']}, bosgames {s['bosgames']}, WinBits ${s['winbits']:04X}: {'OK' if not probs else probs}", flush=True)
    for k in range(6):
        e.run(240)
        e.screenshot(out / f"newpo_{team}_{seed}_{k}.png")
        if k in (1, 3):
            e.run(4, hold=["START"])
    if probs:
        print("PROBLEM")


def play_games(e, m, out, team, how, tag, n0=0, limit=30):
    """The playoffs played on: each game's end is a change in the round, bosgames or WinBits; ends when nothing changes for 30 minutes of
    frames (the playoffs over) or after limit games."""
    lowload.gentle()
    keys = (ROUND, BOSGAMES, WINBITS)
    prev = tuple(m.w(k) for k in keys)
    games, f, still, last, quiet, shot_round = n0, 0, 0, None, 0, None
    s = state(m)
    print(f"{tag}: start round {s['round']} game {s['bosgames']} WinBits ${s['winbits']:04X} round 2 {s['potree'][16:24]}", flush=True)
    while f < 60 * 60 * 60 * 6 and games < limit:
        e.run(10)
        f += 10
        playing = m.w(CLOCKSTOP) == 0
        if f % 300 == 0 and playing:                                          # in play only: at Player Select it leaves both pads Not Playing,
            computer_only(m)                                                  # and the playoffs' Player Select then never goes on
            if f % 3600 == 0:
                lowload.breathe()
        if playing and m.w(CLOCK) > 60:
            m.setw(CLOCK, 60)
        if how != "x" and m.w(GSP) == 2 and m.w(CLOCK) <= 3 and playing:
            mine, theirs = (HOME, VIS) if m.w(HOMETEAM) == team else (VIS, HOME)
            if m.w(HOMETEAM) != team and m.w(VISTEAM) != team:
                pass
            elif how == "w" and m.w(mine) <= m.w(theirs):
                m.setw(mine, m.w(theirs) + 1)
            elif how == "l" and m.w(mine) >= m.w(theirs):
                m.setw(theirs, m.w(mine) + 1)
        c = m.w(CLOCK)
        still = still + 10 if c == last else 0
        last = c
        if still >= 600 and still % 300 == 0:
            if at_player_select(m):                                     # pad 1 Not Playing: the playoffs' Player Select won't go on
                e.run(4, hold=["RIGHT"])                                      # with no one playing, so pad 1 takes a side (computer_only
                e.run(20)                                                     # hands it back to the computer once play starts)
            e.run(4, hold=["START"])
        now = tuple(m.w(k) for k in keys)
        quiet = 0 if now != prev or playing else quiet + 10
        if now != prev:
            e.run(60)
            now = tuple(m.w(k) for k in keys)
            games += 1
            s = state(m)
            pw = "".join(f"{x:02X}" for x in s["password"])
            print(f"{tag} game {games}: round {s['round']} game {s['bosgames']} WinBits ${s['winbits']:04X}; rounds 2-4 {s['potree'][16:24]} "
                  f"{s['potree'][24:28]} {s['potree'][28:30]} {s['potree'][30]}; series wins {list(zip(s['spob'][:4], s['spot'][:4]))}; teams "
                  f"{m.w(HOMETEAM)}-{m.w(VISTEAM)} score {m.w(HOME)}-{m.w(VIS)}; password {pw}", flush=True)
            (out / f"state_{games}.json").write_text(json.dumps(s))
            prev = now
            if s["round"] >= 4 and shot_round is None:
                shot_round = f
        if shot_round is not None and f - shot_round in (600, 1800, 3600, 6000):
            e.screenshot(out / f"{tag}_after_final_{f - shot_round}.png")
        if quiet >= 60 * 60 * 30 // 10 * 10 and games > n0:
            break
    s = state(m)
    print(f"{tag}: stopped after {games} games, mode {s['mode']}, round {s['round']}, WinBits ${s['winbits']:04X}", flush=True)
    e.screenshot(out / f"{tag}_end.png")


def play(rom, out, team, mode):
    e, m = boot(rom, out, int(mode[0]), team)
    e.run(4, hold=["START"])
    wait_change(e, m, (POSTARTS, POTREETEAM, ROUND), 600)
    s = state(m)
    print(f"new playoffs ({'single games' if mode[0] == '2' else 'best of 7'}) for {team}: {check_tree(s, team) or 'tree OK'}", flush=True)
    play_games(e, m, out, team, mode[1] if len(mode) > 1 else "w", f"play{mode}")


def pw(rom, out, n, more=2):
    want = json.loads((out / f"state_{n}.json").read_text())
    e, m = boot(rom, out, 1, None)
    print(f"play mode {m.w(OPTPLAYMODE)}", flush=True)
    e.run(4, hold=["START"])
    e.run(240)
    e.screenshot(out / f"pw_{n}_screen.png")
    for i, v in enumerate(want["password"]):
        setb(m, PASSWORD + i, v)
    e.run(30)
    e.screenshot(out / f"pw_{n}_typed.png")
    e.run(4, hold=["START"])
    wait_change(e, m, (POSTARTS, POTREETEAM, ROUND, WINBITS), 600)
    e.run(120)
    s = state(m)
    keys = ("postarts", "potreeteam", "round", "bosgames", "winbits", "potree", "spot", "spob")
    diffs = [k for k in keys if s[k] != want[k]]
    print(f"password after game {n}: differs from the saved state in: {diffs or 'nothing'}", flush=True)
    for k in diffs:
        print(f"  {k}: now {s[k]} saved {want[k]}")
    team = s["potree"][s["potreeteam"]] if s["potreeteam"] < 31 else 0
    sub = out / f"pw_{n}"                                                # its own folder: the play run's state_N files stay as they are
    sub.mkdir(exist_ok=True)
    play_games(e, m, sub, team, "w", f"pw{n}", n0=n, limit=n + more)


def main():
    mode, rom, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    if mode == "newpo":
        newpo(rom, out, int(sys.argv[4]), int(sys.argv[5]))
    elif mode == "play":
        play(rom, out, int(sys.argv[4]), sys.argv[5])
    elif mode == "pw":
        pw(rom, out, int(sys.argv[4]), *map(int, sys.argv[5:6]))


if __name__ == "__main__":
    main()
