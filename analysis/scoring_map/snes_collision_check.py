"""Do players' collisions still work with checkplcoll run only on even gameframes (NOSE4Web's SA-1 timing fixes, 2026-12-04)? The retail game, the SA-1 build
with collisions every frame and the one with every second, side by side.

  natural ROM OUT.jsonl FIRST LAST     computer games (LA at Montreal, line changes Off, or On with NHL94_LINES=on), every frame: each meeting of two opponents (centres within 16, the game's own
        reach, until they part): did the game count a hit (impact up, impactp the other one; a hold), how near they came, their closing speed, whether they ended on each other's far
        side (gone through), whether one was bursting, whether one was a goalie, the clock running or stopped. Also how many frames have an odd gameframes count, by clock
  placed ROM OUT.jsonl PLACES [standing|coming|away]     the same meetings set up in open ice with the pad's own presses: a Home skater (pad 1) skates at a Visitor from 30-60 units, off to a side by 0-14, the Visitor standing,
        coming at him or going away: A (speed burst / body check), Y (hold / hook), B (sweep check), nothing; at a goalie; the clock running and stopped (gmclock 1 every frame)
  kept ROM OUT.jsonl FIRST LAST     NOSE4Web's step-back fix: the places kept at BW-RAM $40:5850 (other writers; old places used)
  natural-report / placed-report FILE.jsonl ..."""
import json
import math
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "tools"), str(Path(__file__).resolve().parents[2] / "tools" / "systems")]
import snes_breakaway_check as B  # noqa: E402
import snes_goalie_cross_check as G  # noqa: E402

X, Y, VX, VY, SPA, POS, IMP, IMPP = 0x0D55, 0x0DB7, 0x0EC3, 0x0EE3, 0x11A3, 0x0F43, 0x0F23, 0x0F03
PFLAGS, PFNC, LOCK, FACE, PUCKC, GF, STEP = 0x1283, 0x1563, 0x14E3, 0x1163, 0x0AD9, 0x1D6D, 0x0ADB
CLOCKSTOP, CLOCK, PAD, PENBUF = 0x15D6, 0x1632, 0x19D4, 0x15DE
s16, words = G.s16, B.words
HELD = {B.HOOK2, B.HOLD2}
D8 = [(0, 1), (.7071, .7071), (1, 0), (.7071, -.7071), (0, -1), (-.7071, -.7071), (-1, 0), (-.7071, .7071)]
KEYS = [["UP"], ["UP", "RIGHT"], ["RIGHT"], ["DOWN", "RIGHT"], ["DOWN"], ["DOWN", "LEFT"], ["LEFT"], ["UP", "LEFT"]]


class Frame:
    def __init__(s, m, L):
        r = lambda a: words(m, a, 12)
        s.x, s.y, s.vx, s.vy = ([s16(v) for v in r(a)] for a in (X, Y, VX, VY))
        s.spa, s.pos, s.imp, s.impp, s.fl, s.nc = [L.spa(v) for v in r(SPA)], [s16(v) for v in r(POS)], r(IMP), r(IMPP), r(PFLAGS), r(PFNC)

    def ok(s, k):
        return s.pos[k] >= 0 and not s.fl[k] & 0x8000 and not s.nc[k]


def hit(a, b, i, j):
    """Between frames a and b the game counted a contact of i and j."""
    return any(b.impp[p] == 2 * q and b.imp[p] > a.imp[p] for p, q in ((i, j), (j, i))) or any(b.spa[p] in HELD and a.spa[p] not in HELD and b.impp[p] == 2 * q for p, q in ((i, j), (j, i)))


class Meetings:
    """Every pair of opponents from within 16 of each other until they part."""
    def __init__(s):
        s.on, s.done = {}, []

    def step(s, a, b, f, run):
        for i in range(6):
            if not b.ok(i):
                continue
            for j in range(6, 12):
                dx, dy = b.x[j] - b.x[i], b.y[j] - b.y[i]
                near = b.ok(j) and abs(dx) < 16 and abs(dy) < 16 and math.hypot(dx, dy) < 16
                m = s.on.get((i, j))
                if near and m is None:
                    vx, vy = b.vx[i] - b.vx[j], b.vy[i] - b.vy[j]
                    m = s.on[i, j] = dict(f=f, i=i, j=j, run=int(run), rel=(dx, dy), close=round((vx * dx + vy * dy) / max(1, math.hypot(dx, dy))), near=99.0, hit=None, power=0, burst=0, goalie=int(b.pos[i] == 0 or b.pos[j] == 0),
                                          locked=int(any(x.spa[k] in B.FALLS for x in (a, b) for k in (i, j))), first=None)
                if m is None:
                    continue
                if near:
                    m["near"] = min(m["near"], round(math.hypot(dx, dy), 1))
                    m["burst"] |= int(a.spa[i] == B.BURST or a.spa[j] == B.BURST)
                if hit(a, b, i, j):
                    if m["hit"] is None:
                        m["hit"], m["first"] = f - m["f"], round(math.hypot(dx, dy), 1)
                    m["power"] = max(m["power"], *(b.imp[p] - a.imp[p] for p in (i, j)))
                if not near:
                    m["through"] = int(m["rel"][0] * dx + m["rel"][1] * dy < 0)
                    m["len"] = f - m["f"]
                    m["fell"] = sum(b.spa[k] in B.FALLS for k in (i, j))
                    s.done.append(m)
                    del s.on[i, j]


def natural(rom, out, first, last):
    import subprocess
    if first != last:
        for n in range(first, last + 1):
            subprocess.run([sys.executable, __file__, "natural", str(rom), str(out), str(n), str(n)], check=True)
        return
    import lowload
    import snes_60fps_cvc as C
    e, m, L = G.started(rom, first)
    M, a, odd, steps, gfstep = Meetings(), Frame(m, L), Counter(), Counter(), Counter()
    f = still = over = 0
    live = [0, 0]
    falls = Counter()
    g0 = m.w(GF)
    while f < 70000 and over < 120:
        e.run(1)
        f += 1
        run, per, clock = m.w(CLOCKSTOP) == 0, m.w(C.GSP), m.w(CLOCK)
        b = Frame(m, L)
        live[run] += 1
        g = m.w(GF)
        odd[f"{int(run)} {g & 1}"] += 1
        gfstep[f"{int(run)} {min((g - g0) & 0xFFFF, 9)}"] += 1
        steps[f"{int(run)} {m.w(STEP)}"] += 1
        g0 = g
        M.step(a, b, f, run)
        for k in range(12):
            if b.spa[k] in B.FALLS and a.spa[k] not in B.FALLS:
                gk = any(b.pos[j] == 0 and math.hypot(b.x[j] - b.x[k], b.y[j] - b.y[k]) < 24 for j in (range(6, 12) if k < 6 else range(6)))
                falls[f"{'running' if run else 'stopped'}{', at a goalie' if gk else ''}"] += 1
        a = b
        goals = [m.w(0x178E), m.w(0x1790)]
        over = over + 1 if not run and ((per == 2 and clock == 0 and goals[0] != goals[1]) or (per > 2 and (clock == 0 or goals[0] != goals[1]))) else 0
        if f % 300 == 0:
            C.computer_only(m)
            lowload.breathe()
        still = 0 if run else still + 1
        if still > (300 if clock == 0 else 1200):
            e.run(4, hold=["START"])
            still = 0
    with open(out, "a") as fh:
        fh.write(json.dumps(dict(rom=Path(rom).name, seed=first, frames=f, live=live, finished=over >= 120, odd=odd, steps=steps, gfstep=gfstep, falls=falls, meet=M.done)) + "\n")
    print(Path(rom).name, first, f, len(M.done), dict(falls), flush=True)


KEPT = 0x5850                     # BW-RAM: 12 X words, 12 Y words, 12 gameframes words


def kept(rom, out, first, last):
    """The places NOSE4Web's step-back fix keeps (BW-RAM $40:5850-$5897) through whole games, every frame: on a build without the fix any write there is
    another writer's; on the fixed one a write must be the skater's own old place, stamped with this step's gameframes, and a skater put back on one
    must not have been moved there from afar (a faceoff, a change, the box)."""
    import subprocess
    if first != last:
        for n in range(first, last + 1):
            subprocess.run([sys.executable, __file__, "kept", str(rom), str(out), str(n), str(n)], check=True)
        return
    import lowload
    import snes_60fps_cvc as C
    e, m, L = G.started(rom, first)
    bw = lambda: [m.bw[KEPT + 2 * i] | m.bw[KEPT + 2 * i + 1] << 8 for i in range(36)]
    a, k0, c, odd = Frame(m, L), bw(), Counter(), []
    b0, f, still, over, g0 = m.w(CLOCKSTOP) == 0, 0, 0, 0, m.w(GF)
    prev_pos = [list(a.pos), [0] * 12]
    while f < 70000 and over < 120:
        e.run(1)
        f += 1
        run, per, clock, g = m.w(CLOCKSTOP) == 0, m.w(C.GSP), m.w(CLOCK), m.w(GF)
        b, k1 = Frame(m, L), bw()
        c["frames run" if run else "frames stopped"] += 1
        for i in range(12):
            w0, w1 = (k0[i], k0[12 + i], k0[24 + i]), (k1[i], k1[12 + i], k1[24 + i])
            if w1 != w0:
                c["writes"] += 1
                if (g - w1[2]) & 0xFFFF > 1:
                    c["writes not stamped with this step"] += 1
                    odd.append(["stamp", f, i, g, list(w0), list(w1)])
                d = min(math.hypot(s16(w1[0]) - z.x[i], s16(w1[1]) - z.y[i]) for z in (a, b))
                c["kept place away from the man by over 12"] += d > 12
                if d > 12:
                    odd.append(["away", f, i, round(d), int(run)])
            # put back: he was not on the kept place a frame ago, he is now, and it was kept on the step before
            kx, ky = s16(w1[0]), s16(w1[1])
            was, now = math.hypot(a.x[i] - kx, a.y[i] - ky), math.hypot(b.x[i] - kx, b.y[i] - ky)
            if (g - w1[2]) & 0xFFFF == 1 and now < 1 <= was:
                c["put back"] += 1
                c["put back, the clock stopped"] += not run
                c["put back from over 10 away"] += was > 10
                if was > 10:
                    odd.append(["jump", f, i, round(was), int(run), b.pos[i]])
            c["jumps of over 12 in a frame, running"] += bool(run and b.pos[i] >= 0 and a.pos[i] >= 0 and math.hypot(b.x[i] - a.x[i], b.y[i] - a.y[i]) > 12)
            c["came on or went off"] += (a.pos[i] < 0) != (b.pos[i] < 0)
        c["whistles"] += b0 and not run
        c["penalties"] += 0
        a, k0, b0 = b, k1, run
        goals = [m.w(0x178E), m.w(0x1790)]
        over = over + 1 if not run and ((per == 2 and clock == 0 and goals[0] != goals[1]) or (per > 2 and (clock == 0 or goals[0] != goals[1]))) else 0
        if f % 300 == 0:
            C.computer_only(m)
            lowload.breathe()
        still = 0 if run else still + 1
        if still > (300 if clock == 0 else 1200):
            e.run(4, hold=["START"])
            still = 0
    with open(out, "a") as fh:
        fh.write(json.dumps(dict(rom=Path(rom).name, seed=first, frames=f, finished=over >= 120, n=c, odd=odd[:60])) + "\n")
    print(Path(rom).name, first, f, dict(c), odd[:3], flush=True)


def natural_report(files):
    import numpy as np
    by = defaultdict(list)
    for fn in files:
        for x in open(fn):
            r = json.loads(x)
            by[r["rom"]].append(r)
    rng = np.random.default_rng(1)

    def ci(R, f):
        b = [f([R[i] for i in rng.integers(0, len(R), len(R))]) for _ in range(300)]
        return f"{f(R):8.2f} +-{np.std(b):5.2f}"
    per = lambda q: lambda R: sum(sum(1 for x in r["meet"] if q(x)) for r in R) / len(R)
    roms = sorted(by, key=lambda r: (r != "retail.sfc", len(r)))
    for r in roms:
        R = by[r]
        tot = lambda k: dict(sorted(sum((Counter(g[k]) for g in R), Counter()).items()))
        print(f"{r}: games {len(R)}, finished {sum(g['finished'] for g in R)}; frames by 'clock running, gameframes odd' {tot('odd')}; steps {tot('steps')}; gameframes a frame {tot('gfstep')}")
    print(f"{'a game':66}" + "".join(f"{r[:-4][-18:]:>18}" for r in roms))
    tell = lambda lab, f: print(f"{lab:66}" + "".join(f"{ci(by[r], f):>18}" for r in roms))
    sk = lambda x: not x["goalie"] and not x["locked"]
    for run in (1, 0):
        w = "clock running" if run else "clock stopped"
        Q = lambda c, run=run: per(lambda x: x["run"] == run and sk(x) and c(x))
        tell(f"{w}: skaters' meetings", Q(lambda x: True))
        tell(f"{w}: with a hit counted", Q(lambda x: x["hit"] is not None))
        tell(f"{w}: hits of 32 or more", Q(lambda x: x["power"] >= 32))
        for d in (14, 12, 10, 8):
            tell(f"{w}: gone through without a hit, nearer than {d}", Q(lambda x, d=d: x["through"] and x["hit"] is None and x["near"] < d))
        tell(f"{w}: ... one of them bursting, nearer than 14", Q(lambda x: x["burst"] and x["through"] and x["hit"] is None and x["near"] < 14))
        tell(f"{w}: meetings with one bursting", Q(lambda x: x["burst"]))
        tell(f"{w}: skater and goalie, meetings", per(lambda x, run=run: x["run"] == run and x["goalie"] and not x["locked"]))
        tell(f"{w}: skater and goalie, a hit", per(lambda x, run=run: x["run"] == run and x["goalie"] and not x["locked"] and x["hit"] is not None))
        tell(f"{w}: skater and goalie, gone through, nearer than 12", per(lambda x, run=run: x["run"] == run and x["goalie"] and not x["locked"] and x["through"] and x["hit"] is None and x["near"] < 12))
    for k in ("running", "running, at a goalie", "stopped", "stopped, at a goalie"):
        tell(f"falls: {k}", lambda R, k=k: sum(r["falls"].get(k, 0) for r in R) / len(R))
    print("hits (skaters, clock running): centres at the first hit 10th / median / 90th; closing speed at the meeting, median; frames from within 16 to the hit, mean")
    for r in roms:
        H = [x for g in by[r] for x in g["meet"] if x["run"] and sk(x) and x["hit"] is not None]
        print(f"  {r}: {len(H)} hits, {np.percentile([x['first'] for x in H], (10, 50, 90)).round(1)}, {np.median([x['close'] for x in H]):.0f}, {np.mean([x['hit'] for x in H]):.2f}")


def placed(rom, out, places, only=None):
    import lowload
    import snes_60fps_cvc as C
    lowload.gentle()
    e, m, L = G.started(rom, 5)
    rng = random.Random(7)
    states, f = [], 0
    while len(states) < places and f < 200000:
        if f % 60 == 0:
            C.computer_only(m)
            if m.w(CLOCK) < 60 and m.w(CLOCKSTOP) == 0:
                m.setw(CLOCK, 250)
        e.run(1)
        f += 1
        if f % 60 or m.w(CLOCKSTOP) or m.w(0x15D8) & 0x801:
            continue
        b = Frame(m, L)
        free = [k for k in range(12) if b.pos[k] > 0 and not m.w(LOCK + 2 * k) and b.ok(k) and m.w(PUCKC) != 2 * k]
        H, V = [k for k in free if k < 6], [k for k in free if k > 5]
        gk = [k for k in range(6, 12) if b.pos[k] == 0]
        if H and V and gk and abs(b.y[gk[0]]) > 200:
            states.append((bytes(e.serialize()), rng.choice(H), rng.choice(V), gk[0], rng.randrange(1 << 30)))
    log = open(out, "a")
    for n, (st, h, v, gk, sd) in enumerate(states):
        for stopped in (0, 1):
            for what in ("A", "Y", "B", "-", "goalie"):
                for way in ("standing", "coming", "away") if what != "goalie" else ("standing",):
                    for off in (0, 5, 10, 14):
                        if only and way != only:
                            continue
                        r2 = random.Random(f"{sd} {what} {way} {off}")           # the same place on every ROM
                        e.unserialize(st)
                        b = Frame(m, L)
                        own = [k for k in range(6, 12) if b.pos[k] > 0 and not m.w(LOCK + 2 * k) and b.ok(k) and m.w(PUCKC) != 2 * k]
                        for _ in range(400):
                            if way == "standing" and what != "goalie":         # where he is: checkplcoll goes by Ylist, which only a move brings up to date, so a standing man put somewhere else isn't met
                                v = r2.choice(own)
                                tx, ty, d = b.x[v], b.y[v], r2.randrange(8)
                            elif what == "goalie":
                                tx, ty = b.x[gk], b.y[gk]
                                d = r2.choice([3, 4, 5] if ty < 0 else [7, 0, 1])
                            else:
                                tx, ty, d = r2.randint(-70, 70), r2.randint(-170, 170), r2.randrange(8)
                            dist = r2.randint(30, 60)
                            side = r2.choice((-1, 1)) * off
                            ux, uy = D8[d]
                            sx, sy = round(tx - dist * ux + side * uy), round(ty - dist * uy - side * ux)
                            t = gk if what == "goalie" else v
                            if abs(sx) < 100 and abs(sy) < 235 and all(min(math.hypot(b.x[k] - tx, b.y[k] - ty), math.hypot(b.x[k] - sx, b.y[k] - sy)) > 45 for k in range(12) if k not in (h, t) and b.pos[k] >= 0):
                                break
                        else:
                            continue
                        speed = r2.choice((4000, 7000, 10000))
                        sets = [(h, sx, sy, speed, d)]
                        if what != "goalie":
                            sets.append((v, tx, ty, {"standing": 0, "coming": -7000, "away": 4000}[way], d if way == "away" else (d + 4) % 8))
                        for k, px, py, sp, fc in sets:
                            for a, val in ((X, px), (Y, py), (VX, round(sp * ux)), (VY, round(sp * uy)), (FACE, fc)):
                                m.setw(a + 2 * k, val & 0xFFFF)
                        m.setw(0x1C84, 1); m.setw(0x19D0, 1); m.setw(0x19F6, 0); m.setw(0x19EC, 2 * h); m.setw(PAD + 2 * h, 0)
                        m.setw(PFLAGS + 2 * h, m.w(PFLAGS + 2 * h) | 8)
                        m.setw(0x792, r2.randrange(1, 65536)); m.setw(0x794, r2.randrange(1, 65536))
                        press = r2.choice((2, 5, 8)) if what == "A" else max(2, round((dist - 22) * 4096 / max(3000, speed + (7000 if way == "coming" else -4000 if way == "away" else 0))))
                        press = min(press, 40)
                        M, a, pens, acts, t = Meetings(), Frame(m, L), [], [], gk if what == "goalie" else v
                        fell = held = 0
                        near = 999.0
                        for q in range(75):
                            if stopped:
                                m.setw(CLOCKSTOP, 1)
                            e.run(1, hold=KEYS[d] + ([what] if what in "AYB" and press <= q < press + 4 else []))
                            b = Frame(m, L)
                            M.step(a, b, q, not stopped)
                            near = min(near, math.hypot(b.x[h] - b.x[t], b.y[h] - b.y[t]))
                            if b.spa[h] != a.spa[h]:
                                acts.append([q, f"{b.spa[h]:04X}"])
                            fell |= (b.spa[t] in B.FALLS) | 2 * (b.spa[h] in B.FALLS)
                            held |= b.spa[h] in HELD
                            a = b
                            for x in words(m, PENBUF, 8):
                                if not x:
                                    break
                                if x >> 8 & 0x7F in (2 * h, h) and [x & 0xFF, x >> 8] not in pens:
                                    pens.append([x & 0xFF, x >> 8])
                        mine = [x for x in M.done + [dict(v_, through=0, len=0, fell=0) for v_ in M.on.values()] if x["i"] == h and x["j"] == t]
                        log.write(json.dumps(dict(rom=Path(rom).name, n=n, stopped=stopped, what=what, way=way, off=off, speed=speed, dist=dist, near=round(near, 1), fell=int(fell), held=int(held), acts=acts, pens=pens,
                                                  hit=int(any(x["hit"] is not None for x in mine)), power=max([x["power"] for x in mine], default=0), through=int(any(x["through"] and x["hit"] is None and x["near"] < 14 for x in mine)), met=int(bool(mine)))) + "\n")
        log.flush()
        lowload.breathe()
    print(Path(rom).name, "places", len(states), flush=True)


def placed_report(files):
    by = defaultdict(list)
    for fn in files:
        for x in open(fn):
            r = json.loads(x)
            by[r["rom"]].append(r)
    roms = sorted(by, key=lambda r: (r != "retail.sfc", len(r)))
    for r in roms:
        print(r, len(by[r]))
    act = {"A": {f"{x:04X}" for x in B.CHECKS}, "Y": {f"{x:04X}" for x in HELD}}
    print("per 100 tries: came within 16 / a hit counted / gone through without one (nearer than 14) / the button's contact (A a check, Y a hold or hook) / the other man fell / the Home skater fell / a penalty on him")
    for stopped in (0, 1):
        for what in ("A", "Y", "B", "-", "goalie"):
            for way in (("standing", "coming", "away") if what != "goalie" else ("standing",)):
                print(f"{'stopped' if stopped else 'running'} {what:7}{way:9}" + " | ".join(
                    (lambda q: f"{len(q):4}: " + " ".join(f"{100 * sum(map(bool, v)) / max(1, len(q)):4.0f}" for v in (
                        [x["met"] for x in q], [x["hit"] for x in q], [x["through"] for x in q], [any(y[1] in act.get(what, ()) for y in x["acts"]) for x in q], [x["fell"] & 1 for x in q], [x["fell"] & 2 for x in q], [x["pens"] for x in q])))
                    ([x for x in by[r] if (x["stopped"], x["what"], x["way"]) == (stopped, what, way)]) for r in roms))


if __name__ == "__main__":
    a = sys.argv
    if a[1] == "natural":
        natural(a[2], Path(a[3]), int(a[4]), int(a[5]))
    elif a[1] == "kept":
        kept(a[2], Path(a[3]), int(a[4]), int(a[5]))
    elif a[1] == "placed":
        placed(a[2], Path(a[3]), int(a[4]), a[5] if len(a) > 5 else None)
    elif a[1] == "natural-report":
        natural_report(a[2:])
    else:
        placed_report(a[2:])
