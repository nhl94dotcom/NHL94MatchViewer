"""NOSE4Web's NHL '95 line options played (lines95, 2026-12-04): the line change box's time, the NLC line when the box
runs out with no line chosen, PP1 / PK1 on a power play, A / B still Sc1 / Sc2, NLC's RAM ($FFF7F0 home, $FFF7F8 away,
8 bytes each) written only when the lines are set up; Line Changes Off playing Sc1; the lines' names.

From power-on, Game Setup by the pad (Team 1 at home, Team 2, Penalties On, Line Changes as asked), save RAM cleared.
Team struct (home $C288, away +$366): +$16 the line on (tmline: 0 Sc1, 1 Sc2, 2 Sc3, 3 PP1, 4 PP2, 5 PK1, 6 PK2), +$30
bit 5 NLC on, +$24 skaters, +$16C the seven lines (8 bytes: goalie, LD, RD, LW, C, RW, roster place + 1). The box's
timer: the puck record's +$40 (home) / +$42 (away) in a stoppage (gmode bit 8), set to $F0 (4 s, real) as the box opens
($258 / $168 in the original; a box is the word jumping up in a stoppage),
closed at 0 or below; in play the same words hold the puck's own values. The players on: records' +$66.

  box ROM OUT HOME AWAY OPTLINE [FRAMES]   both teams on a pad (each box runs out, or the plan's A / B / C press 30
        frames after it opens; the computer skates the pads' players, the person flag cleared every 10 frames), the check tension held at 40 so penalties come: every box with its time open,
        the strength, the line chosen, the NLC flag, which line's players are on; screenshots of the box and the faceoff
        window; every write to $FFF7F0-$FFF7FF. Each box also: its stoppage (counted from play to play) and its place
        in it (nth), the frame it opened, both timers then, tmline and the NLC flag before (2026-12-05, NOSE4Web's
        follow-up; SAVEBOX=1 saves a state as each box opens: open_FRAME_h / _a.state); every change of either team's
        tmap (+$24) with the lines on 10, 60 and 120 frames later and whether a box is open (penalties starting and ending); SETROWS=R=V,... more Game Setup
        rows by the pad (8=0: Fighting Off on the all-hacks ROMs)
  play ROM OUT HOME AWAY OPTLINE [FRAMES]  the computer on both sides: the players on against each line, a sample a
        second (Line Changes Off: Sc1 throughout?)
  same ROM_A ROM_B OUT OPTLINE [FRAMES]    the same game on two ROMs (pads on both teams, the computer skating them, no
        presses), each ROM in its own process: frames where the players on or tmline differ. FGT=N in the
        environment (box) holds every skater's fighting byte (+$74) at N: W18's are 0
python gen95_lines95_check.py MODE ..."""
import json
import os
import sys
from pathlib import Path

import lowload
from emu import Emu

SETUP, OPTLINE, HOME, TMSIZE, BASE, SZ = 0xD282, 0xCC5C, 0xC288, 0x366, 0xAC62, 0x80
PUCK = BASE + 14 * SZ
GSP, CLOCK, GMODE, CONT1, CONT2, CHKCNT = 0xC020, 0xC022, 0xBEF0, 0xBF4C, 0xBF4E, 0xC028
NLC = 0xF7F0
FGT = int(os.environ["FGT"]) if os.environ.get("FGT") else None
PLAN = ["-", "-", "A", "-", "B", "-", "-", "C", "-", "A", "-"]           # each team's boxes in turn: - runs out


def press(e, key, pad=1, n=1):
    for _ in range(n):
        e.run(6, hold=[key] if pad == 1 else [], hold2=[key] if pad == 2 else [])
        e.run(24)


def start(rom, home, away, optline, penalties=1, mode=None, plen=None):
    """Game Setup by the pad: row 1 Team 1 (home), 2 Team 2, 3 Period Length, 6 Penalties, 7 Line Changes."""
    e = Emu(rom)
    e.run(1500)
    for _ in range(8):                                                   # START until Game Setup's values are in (the
        if e.b(SETUP + 1):                                               # original NHL '95 takes one press more)
            break
        press(e, "START")
        e.run(180)
    want = {1: home, 2: away, 6: penalties, 7: optline}
    for kv in filter(None, os.environ.get("SETROWS", "").split(",")):    # more rows: SETROWS=8=0 (Fighting Off on the all-hacks ROMs)
        r, v = kv.split("=")
        want[int(r)] = int(v)
    if plen is not None:
        want[3] = plen
    if mode is not None:
        want[0] = mode
    row = 0
    for r in sorted(want):
        press(e, "DOWN", n=r - row)
        row = r
        for _ in range(40):
            if e.b(SETUP + r) == want[r]:
                break
            press(e, "RIGHT")
    ok = all(e.b(SETUP + r) == v for r, v in want.items())
    print("setup", [e.b(SETUP + i) for i in range(8)], "ok" if ok else "NOT SET", flush=True)
    press(e, "START", 1); e.run(300)
    press(e, "START", 1); e.run(60); e.run(1800)
    press(e, "START", 1); e.run(400)
    press(e, "START", 1); e.run(10)
    for i in range(1200):
        e.run(1)
        if e.w(0xB3C2) < 12 and i > 200:
            break
    print("in play: optline", e.w(OPTLINE), "teams", e.w(0xBF54), e.w(0xBF56), "pads", e.w(CONT1), e.w(CONT2), flush=True)
    return e


def team(t):
    return HOME + TMSIZE * t


def lines(e, t):
    return [[e.b(team(t) + 0x16C + 8 * k + i) for i in range(8)] for k in range(7)]


def nlc(e, t):
    return [e.b(NLC + 8 * t + i) for i in range(8)]


def on_ice(e, t):
    return sorted(e.b(BASE + SZ * (6 * t + k) + 0x66) for k in range(6))


def which(e, t):
    """The lines whose six players are the six on (names: Sc1 Sc2 Sc3 PP1 PP2 PK1 PK2, NLC)."""
    now, names = on_ice(e, t), ["Sc1", "Sc2", "Sc3", "PP1", "PP2", "PK1", "PK2"]
    sets = [(names[k], ln) for k, ln in enumerate(lines(e, t))] + [("NLC", nlc(e, t))]
    hits = [n for n, ln in sets if sorted(p - 1 for p in ln[:6]) == now]
    if not hits:                                                         # short-handed: the line less the man in the box
        hits = [n + "~" for n, ln in sets if len(set(now) & {p - 1 for p in ln[:6]}) == 5]
    return hits


def box(rom, out, home, away, optline, frames=60 * 60 * 30):
    lowload.gentle()
    e = start(rom, home, away, optline)
    e.setw(CONT1, 1); e.setw(CONT2, 2)                                   # (printed above: the game's own values)
    print("lines home", lines(e, 0), "NLC home", nlc(e, 0), "\nlines away", lines(e, 1), "NLC away", nlc(e, 1), flush=True)
    opened, count, rows, ram = [None, None], [0, 0], [], bytes(e.b(NLC + i) for i in range(16))
    pending, waiting, still, last_clock = {}, [], 0, None
    stoppage, nth, was_stopped = 0, [0, 0], True                         # a stoppage counted from play to play
    last_tmaps, later = (e.w(team(0) + 0x24), e.w(team(1) + 0x24)), []
    prev_tm = [e.w(PUCK + 0x40), e.w(PUCK + 0x42)]
    for f in range(frames):
        if f % 10 == 0:                                                  # the pads stay on (the boxes open for them), the
            for k in range(12):                                          # computer skates their players: whistles come
                e.setb(BASE + SZ * k + 0x62, e.b(BASE + SZ * k + 0x62) & ~8)
        if f % 60 == 0:
            e.setw(CHKCNT, max(e.w(CHKCNT), 40))
            if FGT is not None:                                          # W18's rosters fight 0: FGT=N holds the skaters' byte
                for k in range(12):
                    if k not in (5, 11):
                        e.setb(BASE + SZ * k + 0x74, FGT)
            if f % 3600 == 0:
                lowload.breathe()
        clk = e.w(CLOCK)
        still = still + 1 if clk == last_clock and opened == [None, None] else 0
        last_clock = clk
        if still and still % 600 == 0:                                   # an intermission or an end screen: START on
            press(e, "START")
            if e.w(GSP) >= 3 and e.w(CLOCK) == 0 and still > 6000:
                break
        hold, hold2 = [], []
        for t in (0, 1):
            if opened[t] is not None and f - opened[t] == 30:
                act = PLAN[count[t] % len(PLAN)]
                if act != "-":
                    (hold if t == 0 else hold2).append(act)
        e.run(1, hold=hold, hold2=hold2)
        if hold or hold2:
            e.run(5, hold=hold, hold2=hold2)
        now = bytes(e.b(NLC + i) for i in range(16))
        if now != ram:
            print(f"f{f}: $FFF7F0 written: {now.hex()} (gsp {e.w(GSP)} clock {e.w(CLOCK)} gmode ${e.w(GMODE):04X})", flush=True)
            ram = now
        tmaps = (e.w(team(0) + 0x24), e.w(team(1) + 0x24))
        if tmaps != last_tmaps:                                          # a penalty starting or ending: the lines 2 s (real) on
            for d in (10, 60, 120):
                later.append((f + d, last_tmaps, tmaps, bool(e.w(GMODE) & 0x0100), d, list(opened)))
            last_tmaps = tmaps
        for item in [x for x in later if x[0] == f]:
            later.remove(item)
            row = dict(f=f, after=item[4], box_open=[o is not None for o in opened], strength_change=[list(item[1]), list(item[2])], in_stoppage=item[3], gsp=e.w(GSP), clock=e.w(CLOCK),
                       lines=[e.w(team(t) + 0x16) for t in (0, 1)], nlc_flags=[e.b(team(t) + 0x30) >> 5 & 1 for t in (0, 1)],
                       on=[which(e, t) for t in (0, 1)])
            print(json.dumps(row), flush=True)
        if e.w(GMODE) & 0x0100 and not was_stopped:
            stoppage, nth = stoppage + 1, [0, 0]
        was_stopped = bool(e.w(GMODE) & 0x0100)
        if waiting and not e.w(GMODE) & 0x0100:                         # play on: who is on the ice
            for t, row in waiting:
                row["on"], row["on_places"] = which(e, t), [p + 1 for p in on_ice(e, t)]
                print(json.dumps(row), flush=True)
            waiting = []
        for t in (0, 1):
            tm = e.w(PUCK + 0x40 + 2 * t)
            stopped = e.w(GMODE) & 0x0100
            rose = tm <= 0x258 and (prev_tm[t] >= 0x8000 or tm > prev_tm[t] + 8)  # the box opens: the timer set ($F0 on the
            prev_tm[t] = tm                                                  # builds, $258 / $168 in the original)
            if stopped and rose and tm >= 0xE0 and opened[t] is None:
                opened[t] = f
                nth[t] += 1
                pending[t] = dict(strength=[e.w(team(0) + 0x24), e.w(team(1) + 0x24)], before=e.w(team(t) + 0x16), stoppage=stoppage,
                                  nth=nth[t], f_open=f, timer=tm, other_timer=e.w(PUCK + 0x42 - 2 * t), nlc_before=e.b(team(t) + 0x30) >> 5 & 1)
                if os.environ.get("SAVEBOX"):
                    (out / f"open_{f}_{'ha'[t]}.state").write_bytes(bytes(e.serialize()))
            if opened[t] is not None and f - opened[t] == 40 and count[t] < 6:
                e.screenshot(out / f"box_{'ha'[t]}{count[t]}.png")
            if opened[t] is not None and (tm == 0 or tm >= 0x8000 or not stopped):
                e.run(2)
                act = PLAN[count[t] % len(PLAN)]
                row = dict(f=f, team="home" if t == 0 else "away", n=count[t], action=act, open_frames=f - opened[t],
                           strength=pending[t]["strength"], **{k: pending[t][k] for k in ("stoppage", "nth", "f_open", "timer", "other_timer", "before",
                                                                                          "nlc_before")}, line=e.w(team(t) + 0x16), nlc_flag=e.b(team(t) + 0x30) >> 5 & 1, gsp=e.w(GSP), clock=e.w(CLOCK))
                rows.append(row)
                waiting.append((t, row))
                if count[t] < 6:
                    e.run(60)
                    e.screenshot(out / f"window_{'ha'[t]}{count[t]}.png")
                opened[t] = None
                count[t] += 1
    (out / "boxes.json").write_text(json.dumps(rows))


def play(rom, out, home, away, optline, frames=60 * 60 * 20):
    lowload.gentle()
    e = start(rom, home, away, optline)
    seen = {}
    for f in range(frames):
        if f % 60 == 0:
            e.setw(CONT1, 0); e.setw(CONT2, 0)
            for k in range(12):
                e.setb(BASE + SZ * k + 0x62, e.b(BASE + SZ * k + 0x62) & ~8)
            if not e.w(GMODE) & 1:
                for t in (0, 1):
                    key = (t, tuple(which(e, t)) or ("other",), e.w(team(t) + 0x16), e.w(team(t) + 0x24))
                    seen[key] = seen.get(key, 0) + 1
            if f % 3600 == 0:
                lowload.breathe()
        e.run(1)
    for (t, on, line, sk), n in sorted(seen.items()):
        print(f"{'home' if t == 0 else 'away'}: on {list(on)} tmline {line} skaters {sk}: {n} s (real) sampled", flush=True)


def trace(rom, out, optline, frames):
    """One ROM's game (pads on both teams, the computer skating them, no presses): the players on and tmline each frame."""
    lowload.gentle()
    e = start(rom, 1, 2, optline)
    e.setw(CONT1, 1); e.setw(CONT2, 2)
    rows = []
    for f in range(frames):
        e.run(1)
        if f % 10 == 0:
            for k in range(12):
                e.setb(BASE + SZ * k + 0x62, e.b(BASE + SZ * k + 0x62) & ~8)
        rows.append([[on_ice(e, t), e.w(team(t) + 0x16)] for t in (0, 1)])
    out.write_text(json.dumps(rows))


def same(rom_a, rom_b, out, optline, frames=60 * 60 * 10):
    """trace() on each ROM in its own process (one core a process), then compared frame by frame."""
    import subprocess
    for k, rom in enumerate((rom_a, rom_b)):
        subprocess.run([sys.executable, __file__, "trace", rom, str(out), str(optline), str(frames), str(k)], check=True)
    a, b = (json.loads((out / f"trace_{k}.json").read_text()) for k in (0, 1))
    diff = [f for f in range(min(len(a), len(b))) if a[f] != b[f]]
    for f in diff[:5]:
        print(f"f{f}: {a[f]} against {b[f]}", flush=True)
    print(f"{min(len(a), len(b))} frames, {len(diff)} with the players on or tmline different", flush=True)


def main():
    mode = sys.argv[1]
    if mode == "trace":
        trace(sys.argv[2], Path(sys.argv[3]) / f"trace_{sys.argv[6]}.json", int(sys.argv[4]), int(sys.argv[5]))
        return
    if mode == "same":
        out = Path(sys.argv[4]); out.mkdir(parents=True, exist_ok=True)
        same(sys.argv[2], sys.argv[3], out, int(sys.argv[5]), *map(int, sys.argv[6:7]))
        return
    rom, out = sys.argv[2], Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    args = list(map(int, sys.argv[4:]))
    {"box": box, "play": play}[mode](rom, out, *args)


if __name__ == "__main__":
    main()
