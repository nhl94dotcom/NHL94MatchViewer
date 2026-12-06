"""NOSE4Web's NHL '95 playoffs from round 2 (2026-12-04: r2sc1_95_retail / r2sc1_95_w18; the 32 draws as bye pairs, NewPO starting at round 2;
also the Sc1 shooters, the three-round shootout, the injured sit out and the season shootout straight after period 3). gen_round2_check.py's NHL '94
test at NHL '95's addresses (ram95.asm). Game Setup by the pad from power-on: line 0 the mode (setupvalues $D282: 3 New Playoffs single games, 4 best
of 7, 5 Continue Playoffs), line 1 Team 1. Modes, one emulator each:

  newpo ROM OUT TEAM SEED     New Playoffs (best of 7), Team 1 = TEAM by the pad, START: the tree from RAM (postarts, gamelevel, potreeteam, potree,
                              bosgames, WinBits) checked: round 2 = round 1's even slots (bye pairs), 8 different teams, TEAM at potreeteam, gamelevel 1.
  play ROM OUT TEAM MODE      New Playoffs for TEAM (MODE 3 single games, 4 best of 7; ...x as played, ...l TEAM made to lose), the computer on both
                              sides, 60-second periods, TEAM's side put ahead (behind) at the end of regulation. After each game the state and the save
                              RAM (OUT/state_N.json, OUT/sram_N.bin).
  cont ROM OUT N [GAMES]      Power-on with OUT/sram_N.bin as save RAM, Continue Playoffs, START: the state against the saved one, then GAMES more.
python gen95_round2_check.py MODE ROM OUT ..."""
import ctypes as C
import json
import sys
from pathlib import Path

import lowload
from emu import Emu

SETUP, OPTPLAYMODE, OPT1 = 0xD282, 0xCC4C, 0xCC50
POSTARTS, BOSGAMES, GAMELEVEL, POTREETEAM, POJOY, WINBITS, POTREE, GSSTRUCT = 0xCAA6, 0xCAA8, 0xCAAA, 0xCAAC, 0xCAAE, 0xCAB0, 0xCAB2, 0xCA24
HOMETEAM, VISTEAM, HM, AW, GSP, CLOCK, GMODE, CONT1, CONT2, BASE, SZ = 0xBF54, 0xBF56, 0xC294, 0xC5FA, 0xC020, 0xC022, 0xBEF0, 0xBF4C, 0xBF4E, 0xAC62, 0x80


def state(e):
    return dict(postarts=e.w(POSTARTS), bosgames=e.w(BOSGAMES), gamelevel=e.w(GAMELEVEL), potreeteam=e.w(POTREETEAM), pojoy=e.w(POJOY),
                winbits=e.w(WINBITS), potree=[e.b(POTREE + i) for i in range(31)],
                series=[[e.w(GSSTRUCT + 16 * g + o) for o in range(0, 16, 2)] for g in range(8)], mode=e.w(OPTPLAYMODE), team1=e.w(OPT1))


def check_tree(s, team):
    t, probs = s["potree"], []
    if t[16:24] != t[0:16:2]:
        probs.append(f"round 2 {t[16:24]} is not round 1's even slots {t[0:16:2]}")
    if t[0:16:2] != t[1:16:2]:
        probs.append(f"round 1 isn't bye pairs: {t[:16]}")
    if len(set(t[16:24])) != 8:
        probs.append(f"round 2 hasn't 8 different teams: {t[16:24]}")
    if s["gamelevel"] != 1:
        probs.append(f"gamelevel {s['gamelevel']}")
    if t[s["potreeteam"] % 32] != team or s["potreeteam"] % 2:
        probs.append(f"potreeteam {s['potreeteam']}")
    return probs


def sram(e):
    return (C.c_ubyte * e.lib.retro_get_memory_size(0)).from_address(e.lib.retro_get_memory_data(0))


def press(e, key, n=1):
    for _ in range(n):
        e.run(6, hold=[key])
        e.run(24)


def to_setup(e, mode, team, seed=0):
    e.run(1500)                                                         # one boot timing: a longer wait (+17 x seed) lost the START presses from team 13 up
    for _ in range(3):
        press(e, "START")
        e.run(180)
    for _ in range(16):
        if e.b(SETUP) == mode:
            break
        press(e, "RIGHT")
    if team is not None:
        press(e, "DOWN")
        for _ in range(30):
            if e.b(SETUP + 1) == team:
                break
            press(e, "RIGHT")
    e.run(30)
    return e.b(SETUP) == mode and (team is None or e.b(SETUP + 1) == team)


def start(e):
    before = (e.w(POSTARTS), e.w(POTREETEAM), e.w(GAMELEVEL), e.w(WINBITS))
    s0 = state(e)
    press(e, "START")
    for _ in range(60):
        e.run(10)
        if (e.w(POSTARTS), e.w(POTREETEAM), e.w(GAMELEVEL), e.w(WINBITS)) != before:
            break
    e.run(60)
    return s0


def newpo(rom, out, team, seed):
    e = Emu(rom)
    ok = to_setup(e, 4, team, seed)
    s0 = start(e)
    s = state(e)
    probs = check_tree(s, team)
    t = s["potree"]
    print(f"team {team} seed {seed}: setup {ok}, in setup: draw {s0['postarts'] + 1} level {s0['gamelevel']}; after START: draw {s['postarts'] + 1}, "
          f"round 1 {t[:16]}, round 2 {t[16:24]}, potreeteam {s['potreeteam']}, gamelevel {s['gamelevel']}, bosgames {s['bosgames']}, WinBits "
          f"${s['winbits']:04X}, mode {s['mode']}: {'OK' if not probs and ok else probs}", flush=True)
    for k in range(5):
        e.run(240)
        e.screenshot(out / f"newpo_{team}_{seed}_{k}.png")
        if k in (1, 3):
            press(e, "START")
    if probs or not ok:
        print("PROBLEM")


def play_games(e, out, team, how, tag, n0=0, limit=30):
    lowload.gentle()
    keys = (BOSGAMES, GAMELEVEL, WINBITS)
    prev = tuple(e.w(k) for k in keys)
    games, f, still, last, quiet, final = n0, 0, 0, None, 0, None
    ring, pending = [], False
    s = state(e)
    print(f"{tag}: start level {s['gamelevel']} game {s['bosgames']} WinBits ${s['winbits']:04X} round 2 {s['potree'][16:24]}", flush=True)
    while f < 60 * 60 * 60 * 6 and games < limit:
        e.run(10)
        f += 10
        playing = not e.w(GMODE) & 1
        if f % 60 == 0:
            e.setw(CONT1, 0)
            e.setw(CONT2, 0)
            for k in range(12):
                e.setb(BASE + SZ * k + 0x62, e.b(BASE + SZ * k + 0x62) & ~8)
            if f % 3600 == 0:
                lowload.breathe()
        if playing and e.w(CLOCK) > 60 and e.w(GSP) < 3:
            e.setw(CLOCK, 60)
        if how != "x" and e.w(GSP) == 2 and e.w(CLOCK) <= 3 and playing and team in (e.w(HOMETEAM), e.w(VISTEAM)):
            mine, theirs = (HM, AW) if e.w(HOMETEAM) == team else (AW, HM)
            if how == "w" and e.w(mine) <= e.w(theirs):
                e.setw(mine, e.w(theirs) + 1)
            elif how == "l" and e.w(mine) >= e.w(theirs):
                e.setw(theirs, e.w(mine) + 1)
        c = e.w(CLOCK)
        still = still + 10 if c == last else 0
        last = c
        if still >= 600 and still % 300 == 0:
            press(e, "START")
        now = tuple(e.w(k) for k in keys)
        quiet = 0 if now != prev or playing else quiet + 10
        if f % 600 == 0:                                                     # the last few minutes kept, to look back at a crash
            ring.append((f, e.serialize()))
            del ring[:-12]
        if e.w(GAMELEVEL) == 0xFFFF and e.w(WINBITS) == 0xFFFF:
            print(f"{tag}: playoff RAM all $FFFF at frame {f}: states kept from frames {[x[0] for x in ring]}", flush=True)
            for k, (g, st) in enumerate(ring):
                (out / f"crash_{k:02d}_f{g}.state").write_bytes(bytes(st))
            e.screenshot(out / f"{tag}_crash.png")
            break
        if now != prev:
            e.run(60)
            now = tuple(e.w(k) for k in keys)
            games += 1
            s = state(e)
            print(f"{tag} game {games}: level {s['gamelevel']} game {s['bosgames']} WinBits ${s['winbits']:04X}; rounds 2-4 {s['potree'][16:24]} "
                  f"{s['potree'][24:28]} {s['potree'][28:30]} {s['potree'][30]}; series wins {[r[2:4] for r in s['series'][:4]]}; teams "
                  f"{e.w(HOMETEAM)}-{e.w(VISTEAM)} score {e.w(HM)}-{e.w(AW)}; mode {s['mode']}", flush=True)
            (out / f"state_{games}.json").write_text(json.dumps(s))
            pending = True
            prev = now
            if s["gamelevel"] >= 4 and final is None:
                final = f
        if pending and playing:                                              # the next game under way: the last one's save RAM is written
            (out / f"sram_{games}.bin").write_bytes(bytes(sram(e)))
            pending = False
        if final is not None and f - final in (600, 1800, 3600, 6000):
            e.screenshot(out / f"{tag}_after_final_{f - final}.png")
        if quiet >= 60 * 60 * 30 and games > n0:
            break
    s = state(e)
    print(f"{tag}: stopped after {games} games, mode {s['mode']}, level {s['gamelevel']}, WinBits ${s['winbits']:04X}", flush=True)
    e.screenshot(out / f"{tag}_end.png")


def play(rom, out, team, mode):
    e = Emu(rom)
    print("setup", to_setup(e, int(mode[0]), team), flush=True)
    start(e)
    s = state(e)
    print(f"new playoffs ({'single games' if mode[0] == '3' else 'best of 7'}) for {team}: {check_tree(s, team) or 'tree OK'}", flush=True)
    play_games(e, out, team, mode[1] if len(mode) > 1 else "w", f"play{mode}")


def cont(rom, out, n, more=2):
    want = json.loads((out / f"state_{n}.json").read_text())
    e = Emu(rom)
    mem, data = sram(e), (out / f"sram_{n}.bin").read_bytes()
    for i, v in enumerate(data):
        mem[i] = v
    print("setup", to_setup(e, 5, None), flush=True)
    start(e)
    e.run(120)
    s = state(e)
    keys = ("postarts", "bosgames", "gamelevel", "potreeteam", "winbits", "potree", "series")
    diffs = [k for k in keys if s[k] != want[k]]
    print(f"continue after game {n}: mode {s['mode']}; differs from the saved state in: {diffs or 'nothing'}", flush=True)
    for k in diffs:
        print(f"  {k}: now {s[k]} saved {want[k]}")
    team = s["potree"][s["potreeteam"] % 32]
    sub = out / f"cont_{n}"                                              # its own folder: the play run's state_N / sram_N files stay as they are
    sub.mkdir(exist_ok=True)
    play_games(e, sub, team, "w", f"cont{n}", n0=n, limit=n + more)


def main():
    mode, rom, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    if mode == "newpo":
        newpo(rom, out, int(sys.argv[4]), int(sys.argv[5]))
    elif mode == "play":
        play(rom, out, int(sys.argv[4]), sys.argv[5])
    elif mode == "cont":
        cont(rom, out, int(sys.argv[4]), *map(int, sys.argv[5:6]))


if __name__ == "__main__":
    main()
