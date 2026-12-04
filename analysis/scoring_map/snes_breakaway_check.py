"""Breakaways, penalties and skating speed in SNES computer games, retail against the SA-1 builds (NOSE4Web, 2026-12-03: the SA-1 ROM with both fixes
counts 3.99 breakaways and 3.71 penalties a game, retail 2.69 and 2.74; why). The games are snes_goalie_cross_check.py's (LA at Montreal, line changes off,
the same seeds): only reads are added, so a seed gives the same game again with more recorded.

  games ROM OUT.jsonl FIRST LAST   a game a line:
     breaks   each breakaway the game counts (tmBreakaways up: StartBreakaway, when the puck crosses a blue line, in or out, and no opposing skater is between the
              carrier and the goal): which way the puck crossed, the carrier and how he got it, skaters a side, the last one counted for him, every skater's place,
              speed, animation and lock
     cross    blue line crossings with a carrier, in and out, so breakaways are given a crossing too
     starts / contact   bursts, hooks, holds and sweep checks started; those that touched a man (a burst turned into a check, a hook or hold into its second half:
              checkcheck / holdcheck; a sweep check: an opponent in reach started to fall); falls by animation
     pens     each penalty called: number, team, frame
     carrier / defence   speed histograms (the speed words / 250) of the carrier and of the two defencemen of the team without the puck, the clock running
  report OUT.jsonl ...     a game each, +- by resampling games

How a carrier got the puck: the last man to have it before him, with no stoppage between: a teammate who passed (his animation a pass within 30 frames), a teammate
otherwise, an opponent who passed (picked off), an opponent within 2 frames (stolen), an opponent whose puck was loose longer; a rebound (the last man had shot); faceoff: the first to hold it after one.
Compare ROMs per equal time with the clock running (`live`), not per game: the retail game's first period starts with 3:14-4:04 left here, the SA-1 builds' with about 4:57. Seeds up to about 170: from 201 the title's demo game plays instead."""
import json
import math
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "tools"), str(Path(__file__).resolve().parents[2] / "tools" / "systems")]
import snes_goalie_cross_check as G  # noqa: E402

BREAKS, XVEL, YVEL, LOCK, GMODE, PENBUF = 0x17C2, 0x0EC3, 0x0EE3, 0x14E3, 0x15D4, 0x15DE
BURST, HOOK, HOLD, SWEEP, HOOK2, HOLD2 = 0xF342, 0xF864, 0xF374, 0xF208, 0xF3D8, 0xF3A6
CHECKS = {0xF27A, 0xF2AC, 0xF2DE, 0xF310, 0xF196}
FALLS = {0xF49C: "forward", 0xF54E: "back", 0xF6C0: "flip"}
PASSES = {0xEC66, 0xECD8, 0xE34E}
PEN = {0x14: "roughing (late)", 0x18: "charging", 0x1A: "slashing", 0x1C: "roughing", 0x1E: "cross-checking", 0x20: "hooking", 0x22: "tripping", 0x24: "penalty shot", 0x26: "interference", 0x28: "holding", 0x2A: "fighting", 0x2C: "fighting (the winner)", 0x2E: "instigator"}
LINE = 0x54
s16 = G.s16


def words(m, a, n):
    buf, o = m.at(a)
    b = bytes(buf[o:o + 2 * n])
    return [b[2 * i] | b[2 * i + 1] << 8 for i in range(n)]


def games(rom, out, first, last):
    import subprocess
    if first != last:
        for n in range(first, last + 1):
            subprocess.run([sys.executable, __file__, "games", str(rom), str(out), str(n), str(n)], check=True)
        return
    import lowload
    import snes_60fps_cvc as C
    e, m, L = G.started(rom, first)
    w = m.w
    goal = lambda: [w(0x178E), w(0x1790)]
    f = still = over = live = 0
    starts, contact, falls, ncheck, cross = Counter(), Counter(), Counter(), Counter(), Counter()
    breaks, pens, seen = [], [], set()
    car, dfn = Counter(), Counter()
    spa0 = [0] * 12
    b0 = words(m, BREAKS, 2)
    y0 = s16(w(G.YPOS + G.PUCK))
    have, how, got, prev_run, fo = None, "start", 0, False, False
    shot = False
    lost, lastpass, lastbreak, lastcross = 0, {}, {}, -999
    nstep = Counter()
    trips = {}
    stall = presses = fights = 0
    was_fight = False
    options = {f"{a:04X}": w(a) for a in (0x34C2, 0x34C4, 0x34C6, 0x34C8)} | ({"E708": w(0xE708)} if m.sa1 else {})
    while f < 70000 and over < 120:
        e.run(1)
        f += 1
        run, per, clock = w(C.CLOCKSTOP) == 0, w(C.GSP), w(C.CLOCK)
        live += run
        raw = words(m, G.SPA, 12)
        spa = [L.spa(x) for x in raw]
        if run and not prev_run:
            fo = True                                             # the next man to hold it won it off the draw (or a restart)
        c = w(G.PUCKC)
        c = c // 2 if c < 24 else None
        for k in range(12):
            if spa[k] != spa0[k]:
                a, b = spa0[k], spa[k]
                if b in PASSES:
                    lastpass[k] = f
                if run:
                    if b in (BURST, HOOK, HOLD, SWEEP):
                        starts[{BURST: "burst", HOOK: "hook", HOLD: "hold", SWEEP: "sweep"}[b]] += 1
                        trips.pop(k, None)
                    if b in CHECKS:
                        contact["burst"] += 1
                    if b == HOOK2:
                        contact["hook"] += 1
                    if b == HOLD2:
                        contact["hold"] += 1
                    if b in FALLS:
                        falls[FALLS[b]] += 1
                        X, Y = words(m, G.XPOS, 12), words(m, G.YPOS, 12)
                        near = [j for j in (range(6, 12) if k < 6 else range(6)) if spa[j] == SWEEP and j not in trips and math.hypot(s16(X[j]) - s16(X[k]), s16(Y[j]) - s16(Y[k])) < 40]
                        if near and not any(spa[j] in CHECKS and math.hypot(s16(X[j]) - s16(X[k]), s16(Y[j]) - s16(Y[k])) < 40 for j in (range(6, 12) if k < 6 else range(6))):
                            contact["sweep"] += 1
                            trips[near[0]] = f
        spa0 = spa
        if c is not None:
            if c != have or lost:
                if fo:
                    how = "faceoff"
                elif c != have and have is not None:
                    mate = (c < 6) == (have < 6)
                    passed = lost and lost - lastpass.get(have, -999) <= 30
                    how = ("pass" if passed else "loose, off a teammate") if mate else "pass picked off" if passed else "steal" if f - (lost or f) <= 2 else "loose, off an opponent"
                    if shot and lost:
                        how = "rebound"                           # loose since a shot (whoever shot it)
                    got = f
                if fo:
                    got = f
                have, lost, fo = c, 0, False
        elif have is not None and not lost:
            lost = f
            shot = 0xED4A <= spa[have] <= 0xF020
        if not run:
            have = None
            lost = 0
        y = s16(w(G.YPOS + G.PUCK))
        if run and y != y0:
            nstep["moved"] += 1
        up = None
        if y0 != y and c is not None and run:
            for s in (1, -1):
                if (s * y0 >= LINE) != (s * y >= LINE):
                    top = w(0x14C3 + 2 * c) != 0                    # he shoots at the top goal
                    inward = (s * y >= LINE)
                    up = "in" if inward and (s == 1) == top else "out of his own end" if not inward and (s == 1) != top else "out of their end" if not inward else "into his own end"
                    cross[up] += 1
                    lastcross = f
        b = words(m, BREAKS, 2)
        if b != b0:
            t = 0 if b[0] != b0[0] else 1
            P, X, Y, VX, VY, LK = (words(m, a, 12) for a in (G.POSITION, G.XPOS, G.YPOS, XVEL, YVEL, LOCK))
            on = [s16(p) for p in P]
            sk = [sum(1 <= p <= 5 for p in on[6 * q:6 * q + 6]) for q in (0, 1)]
            breaks.append(dict(f=f, per=per, clock=clock, team=t, up=(b[0] - b0[0], b[1] - b0[1]), by=c, pos=on[c] if c is not None else None, cross=up, since_cross=f - lastcross,
                               puck=[s16(w(G.XPOS + G.PUCK)), y, y0, s16(w(G.PUCKVY))], how=how, held=f - got, again=None if c is None else f - lastbreak.get(c, -99999), sk=sk,
                               pl=[[on[k], s16(X[k]), s16(Y[k]), s16(VX[k]), s16(VY[k]), spa[k], LK[k]] for k in range(12)], top=c is not None and w(0x14C3 + 2 * c) != 0, goals=goal()))
            if c is not None:
                lastbreak[c] = f
            b0 = b
        y0 = y
        now = set()
        pb = words(m, PENBUF, 16)
        for i, v in enumerate(pb):
            code, o = v & 0xFF, v >> 8 & 0x7F
            if code in PEN and o < 24:
                now.add((i, code, o))
                if (i, code, o) not in seen:
                    pens.append([f, code, o, per, int(bool(w(GMODE) & 0x10))])
        seen = now
        if run and c is not None:
            VX, VY = words(m, XVEL, 12), words(m, YVEL, 12)
            P = words(m, G.POSITION, 12)
            sp = lambda k: int(math.hypot(s16(VX[k]), s16(VY[k])) // 250)
            if P[c]:
                car[sp(c)] += 1
            for k in (range(6, 12) if c < 6 else range(6)):
                if P[k] in (1, 2):
                    dfn[sp(k)] += 1
        level = goal()[0] == goal()[1]
        over = over + 1 if not run and ((per == 2 and clock == 0 and not level) or (per > 2 and (clock == 0 or not level))) else 0
        if f % 300 == 0:
            C.computer_only(m)
            lowload.breathe()
        still = 0 if run else still + 1
        stall = max(stall, still)
        now_fight = any(v & 0x400 for v in words(m, 0x1283, 12))
        fights += now_fight and not was_fight
        was_fight = now_fight
        if still > (300 if clock == 0 else 1200):
            e.run(4, hold=["START"])
            presses += 1
            still = 0
        prev_run = run
    row = dict(rom=Path(rom).name, seed=first, frames=f, live=live, goals=goal(), breakTried=words(m, BREAKS, 2), penalties=words(m, 0x174A, 2), checks=words(m, 0x17B6, 2), steps=nstep["moved"],
               end=dict(period=w(C.GSP), clock=w(C.CLOCK), finished=over >= 120, stall=stall, presses=presses, fights=fights), options=options, shots=[sum(w(0x176A + 4 * q + 2 * t) for q in range(4)) for t in (0, 1)],
               starts=starts, contact=contact, falls=falls, cross=cross, breaks=breaks, pens=pens, carrier=car, defence=dfn)
    with open(out, "a") as fh:
        fh.write(json.dumps(row) + "\n")
    print({k: v for k, v in row.items() if k not in ("breaks", "pens", "carrier", "defence")}, "breaks", len(breaks), "pens", len(pens), flush=True)


def report(files):
    import numpy as np
    by = defaultdict(dict)
    for p in files:
        for line in open(p):
            g = json.loads(line)
            by[g["rom"]][g["seed"]] = g
    first = [r for r in ("retail.sfc", "SA1_Original_goalie.sfc", "SA1_Original_goalie_timing.sfc") if r in by]
    roms = first + [r for r in by if r not in first]
    rng = np.random.default_rng(1)

    def line(label, f, d=2):
        v = []
        for r in roms:
            gs = list(by[r].values())
            b = []
            for _ in range(300):
                try:
                    b.append(f([gs[i] for i in rng.integers(0, len(gs), len(gs))]))
                except ZeroDivisionError:
                    pass
            try:
                v.append((f(gs), float(np.std(b))))
            except ZeroDivisionError:
                v.append(None)
        z = lambda i, j: f"{(v[j][0] - v[i][0]) / max(1e-9, math.hypot(v[i][1], v[j][1])):7.1f}" if v[i] and v[j] else "      -"
        print(f"{label:52}" + "".join(f"{x[0]:>10.{d}f} +-{x[1]:<6.{d}f}" if x else f"{'-':>19}" for x in v) + ("".join(z(i, j) for i, j in ((0, 1), (0, 2), (1, 2))) if len(v) > 2 else ""))
    print(f"{'':52}" + "".join(f"{r[:-4].replace('SA1_Original', 'SA1')[:17]:>19}" for r in roms) + "   se apart: 1-2, 1-3, 2-3")
    print(f"{'games':52}" + "".join(f"{len(by[r]):>19}" for r in roms))
    a = lambda f: (lambda G_: sum(f(g) for g in G_) / len(G_))
    ratio = lambda f, h: (lambda G_: sum(f(g) for g in G_) / sum(h(g) for g in G_))
    line("goals a game", a(lambda g: sum(g["goals"])))
    line("breakaways a game (the game's count)", a(lambda g: sum(g["breakTried"])))
    line("penalties a game (the game's count)", a(lambda g: sum(g["penalties"])))
    line("live frames a game", a(lambda g: g["live"]), 0)
    line("checks counted a game", a(lambda g: sum(g["checks"])), 1)
    print()
    print("Penalties called, by type, a game")
    for code, name in PEN.items():
        if any(x[1] == code for r in roms for g in by[r].values() for x in g["pens"]):
            line("  " + name, a(lambda g: sum(x[1] == code for x in g["pens"])))
    calls = dict(burst=(0x18, 0x1A, 0x1C, 0x1E), hook=(0x20,), hold=(0x28,), sweep=(0x22,))
    print()
    print("Started, made contact, called (a game); contact a start, calls a contact (%)")
    for k in ("burst", "hook", "hold", "sweep"):
        line(f"  {k}: started", a(lambda g: g["starts"].get(k, 0)), 1)
        line(f"  {k}: made contact", a(lambda g: g["contact"].get(k, 0)), 1)
        line(f"  {k}: contact a start, %", ratio(lambda g: 100 * g["contact"].get(k, 0), lambda g: g["starts"].get(k, 0)), 1)
        line(f"  {k}: called", a(lambda g: sum(x[1] in calls[k] for x in g["pens"])))
        line(f"  {k}: called a contact, %", ratio(lambda g: 100 * sum(x[1] in calls[k] for x in g["pens"]), lambda g: g["contact"].get(k, 0)), 2)
    line("  falls a game", a(lambda g: sum(g["falls"].values())), 1)
    print()
    print("Breakaways")
    way = lambda b: "entering" if b["puck"][3] * b["puck"][1] > 0 else "leaving"
    B = lambda c: a(lambda g: sum(bool(c(b)) for b in g["breaks"]))
    for w in ("entering", "leaving"):
        line(f"  {w} the attacking zone", B(lambda b: way(b) == w))
    for k in ("in", "out of their end"):
        line(f"  line crossings with the puck carried, {k}", a(lambda g: g["cross"].get(k, 0)), 1)
    line("  breakaways a 100 carried entries", ratio(lambda g: 100 * sum(way(b) == "entering" for b in g["breaks"]), lambda g: g["cross"].get("in", 0)), 1)
    line("  the same man had one in the 120 frames before", B(lambda b: b["again"] is not None and b["again"] <= 120))
    line("  ... in the 300 frames before", B(lambda b: b["again"] is not None and b["again"] <= 300))
    for lab, c in (("even", lambda d: d == 0), ("his team a man up", lambda d: d > 0), ("his team a man down", lambda d: d < 0)):
        line(f"  skaters: {lab}", B(lambda b: c(b["sk"][b["team"]] - b["sk"][1 - b["team"]])))
    for h in ("pass", "loose, off a teammate", "steal", "pass picked off", "loose, off an opponent", "rebound", "faceoff"):
        line(f"  he got it by: {h}", B(lambda b: b["how"] == h))

    def dmen(b):
        o = range(6, 12) if b["team"] == 0 else range(6)
        s = 1 if b["top"] else -1
        return [(s * (b["pl"][k][2] - b["puck"][1]), b["pl"][k][5] in FALLS or b["pl"][k][5] == 0xF600, bool(b["pl"][k][6]), k) for k in o if b["pl"][k][0] in (1, 2)]
    line("  a defenceman locked in an animation", B(lambda b: any(d[2] for d in dmen(b))))
    line("  a defenceman down", B(lambda b: any(d[1] for d in dmen(b))))
    line("  both defencemen free (neither locked)", B(lambda b: dmen(b) and not any(d[2] for d in dmen(b))))
    line("  nearest defenceman behind the puck, mean", lambda G_: (lambda v: sum(v) / len(v))([-max(d[0] for d in dmen(b)) for g in G_ for b in g["breaks"] if dmen(b)]), 1)
    line("  time he had held it, frames, mean", lambda G_: (lambda v: sum(v) / len(v))([b["held"] for g in G_ for b in g["breaks"]]), 0)
    print()
    print("Skating speed (the speed words; the clock running)")
    def q(key, p):
        def f(G_):
            c = Counter()
            for g in G_:
                for k, n in g[key].items():
                    c[int(k)] += n
            n, at = sum(c.values()) * p, 0
            for k in sorted(c):
                if at + c[k] >= n:
                    return 250 * (k + (n - at) / c[k])
                at += c[k]
        return f
    for key, lab in (("carrier", "carriers"), ("defence", "defencemen without the puck")):
        for p, n in ((.5, "median"), (.95, "95th in 100"), (.999, "top (999th in 1,000)")):
            line(f"  {lab}, {n}", q(key, p), 0)


if __name__ == "__main__":
    if sys.argv[1] == "games":
        games(sys.argv[2], Path(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]))
    else:
        report(sys.argv[2:])
