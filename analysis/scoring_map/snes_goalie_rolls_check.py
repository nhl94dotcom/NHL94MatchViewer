"""The SA-1 builds' computer goalie: pokes, dives and goalie interference (NOSE4Web, 2026-12-05). assgoalie rolls a poke check (RandomWord < $0A00,
an opponent carrying within $23) and a dive (< $0800, a loose puck within $2D) on every step it runs, so at 60 steps a second both come up about twice as
often in real time; the trial build halves both odds. Computer games as snes_breakaway_check.py plays them (snes_goalie_cross_check.started: LA at Montreal,
line changes off, the same seeds), counted with the clock running:
  pokes / dives    goalie animation starts SPAgoaliepoke ($E528) / SPAgdive ($E4B6) (retail words, through the build's layout)
  gfalls           skaters starting to fall (down forward / back, upended) within 24 of a goalie; gfallsCarrier those who had the puck in the 10 frames
                   before, gfallsBreak those whose team's breakaway count went up in the 10 s (real) before with no whistle since (2026-12-05, NOSE4Web:
                   does the 60-step builds' extra breakaways explain their extra falls at a goalie? Added after the goalie-roll run, not yet run)
  pens             penalties by code ($26 interference)
  goals, shots, breaks   the game's own counts (tmgoals, shots by period, tmBreakaways)
  python snes_goalie_rolls_check.py games ROM OUT.jsonl FIRST LAST     (one game a process)
  python snes_goalie_rolls_check.py report OUT.jsonl ...               (per 21,600 frames of play, +- one standard error by resampling games)"""
import json
import math
import random
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2] / "tools"),
                str(Path(__file__).resolve().parents[2] / "tools" / "systems")]

POKE, DIVE = 0xE528, 0xE4B6
FALLS = {0xF49C, 0xF54E, 0xF6C0}
PUCKC, PENBUF, GOALS, BREAKS, SHOTS = 0x0AD9, 0x15DE, 0x178E, 0x17C2, (0x176A, 0x176E, 0x1772, 0x1776)
PEN = set(range(0x14, 0x32, 2))


def words(m, a, n):
    buf, o = m.at(a)
    b = bytes(buf[o:o + 2 * n])
    return [b[2 * i] | b[2 * i + 1] << 8 for i in range(n)]


def game(rom, out, seed):
    import lowload
    import snes_60fps_cvc as C
    import snes_goalie_cross_check as G
    lowload.gentle()
    s16 = G.s16
    e, m, L = G.started(rom, seed)
    w = m.w
    pair = lambda a: [w(a), w(a + 2)]
    f = still = over = live = 0
    starts, pens, seen = Counter(), [], set()
    gfalls = gf_carrier = gf_break = 0
    spa0 = [0] * 12
    held, broke, br0 = [-999] * 12, [-999, -999], [0, 0]    # last frame each man had the puck; each team's last breakaway (no whistle since)
    while f < 70000 and over < 120:
        e.run(1)
        f += 1
        run, per, clock = w(C.CLOCKSTOP) == 0, w(C.GSP), w(C.CLOCK)
        live += run
        c = s16(w(PUCKC))
        if 0 <= c < 24:
            held[c // 2] = f
        br = pair(BREAKS)
        for t in (0, 1):
            if br[t] > br0[t]:
                broke[t] = f
            if not run:
                broke[t] = -999
        br0 = br
        spa = [L.spa(x) for x in words(m, G.SPA, 12)]
        if run and spa != spa0:
            P = words(m, G.POSITION, 12)
            X, Y = words(m, G.XPOS, 12), words(m, G.YPOS, 12)
            goalies = [k for k in range(12) if P[k] == 0]
            for k in range(12):
                if spa[k] == spa0[k]:
                    continue
                if k in goalies:
                    if spa[k] in (POKE, DIVE):
                        starts["poke" if spa[k] == POKE else "dive"] += 1
                elif spa[k] in FALLS and any(math.hypot(s16(X[g]) - s16(X[k]), s16(Y[g]) - s16(Y[k])) < 24 for g in goalies):
                    gfalls += 1
                    gf_carrier += f - held[k] <= 10
                    gf_break += f - broke[k // 6] <= 600
        spa0 = spa
        now = set()
        for i, v in enumerate(words(m, PENBUF, 16)):
            code, o = v & 0xFF, v >> 8 & 0x7F
            if code in PEN and o < 24:
                now.add((i, code, o))
                if (i, code, o) not in seen:
                    pens.append(code)
        seen = now
        g = pair(GOALS)
        over = over + 1 if not run and ((per == 2 and clock == 0 and g[0] != g[1]) or (per > 2 and (clock == 0 or g[0] != g[1]))) else 0
        if f % 300 == 0:
            C.computer_only(m)
            lowload.breathe()
        still = 0 if run else still + 1
        if still > (300 if clock == 0 else 1200):
            e.run(4, hold=["START"])
            still = 0
    shots = [sum(w(a + 2 * t) for a in SHOTS) for t in (0, 1)]
    row = dict(rom=Path(rom).name, seed=seed, frames=f, live=live, finished=over >= 120, goals=pair(GOALS), shots=shots, breaks=pair(BREAKS),
               pokes=starts["poke"], dives=starts["dive"], gfalls=gfalls, gfallsCarrier=gf_carrier, gfallsBreak=gf_break, pens=pens)
    with open(out, "a") as fh:
        fh.write(json.dumps(row) + "\n")
    print(row, flush=True)


def report(files):
    rows = [json.loads(x) for name in files for x in open(name, encoding="utf8") if x.strip()]
    roms = sorted({r["rom"] for r in rows})
    stats = {"goalie pokes": lambda r: r["pokes"], "goalie dives": lambda r: r["dives"], "falls at a goalie": lambda r: r["gfalls"], "  by the carrier": lambda r: r.get("gfallsCarrier", 0),
             "  within 10 s (real) of a breakaway": lambda r: r.get("gfallsBreak", 0),
             "interference": lambda r: sum(p == 0x26 for p in r["pens"]), "all penalties": lambda r: len(r["pens"]),
             "goals": lambda r: sum(r["goals"]), "shots on goal": lambda r: sum(r["shots"]),
             "saves": lambda r: sum(r["shots"]) - sum(r["goals"]), "breakaways": lambda r: sum(r["breaks"])}
    rnd = random.Random(94)
    print(f"{'per 21,600 frames of play':28}" + "".join(f"{x[:24]:>26}" for x in roms))
    gs = {x: [r for r in rows if r["rom"] == x] for x in roms}
    print(f"{'games (finished)':28}" + "".join(f"{f'{len(gs[x])} ({sum(r.get('finished', True) for r in gs[x])})':>26}" for x in roms))
    for name, fn in stats.items():
        cells = []
        for x in roms:
            g = gs[x]
            rate = lambda s: 21600 * sum(fn(r) for r in s) / max(1, sum(r["live"] for r in s))
            boot = [rate([rnd.choice(g) for _ in g]) for _ in range(400)]
            mu = sum(boot) / len(boot)
            cells.append(f"{rate(g):7.2f} +- {math.sqrt(sum((b - mu) ** 2 for b in boot) / len(boot)):5.2f}")
        print(f"{name:28}" + "".join(f"{c:>26}" for c in cells))


if __name__ == "__main__":
    if sys.argv[1] == "games":
        rom, out, first, last = sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
        if first == last:
            game(rom, out, first)
        else:
            for n in range(first, last + 1):
                subprocess.run([sys.executable, __file__, "games", rom, out, str(n), str(n)], check=True)
    else:
        report(sys.argv[2:])
