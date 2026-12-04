"""Where the SNES computer goalie thinks the puck will cross his goal line (puckcross $0D17, set by pucknorm every 5 frames), and what he does about it, on
the retail game and the SA-1 builds (NOSE4Web and McMarkis, 2026-12-03: the SA-1's Mul16U left the low word of the product in A, pucknorm adds puckx to A,
so a puck moving right crossed far wide and the goalie made no save).

  cross OUT.json ROM ...      the same pucks on every ROM, put into live play one at a time (place, speed; loose, on the ice): the crossing x and frames the game
        works out at each end, against the first ROM's and against the sum done here
  games ROM OUT.jsonl FIRST LAST     whole computer games between the ROM's first two teams (LA at Montreal; snes_timing_check.start's settings, line changes Off
        (On with NHL94_LINES=on),
        no pad on either team), a line a game: every shot (sf2shot turning on) followed until it is stopped, with the puck, the crossing the goalie was given,
        his place and his save move; the game's own shots and goals
        (since 2026-12-03 also the shooter `by`, his wind-up `wind` in frames, `one` a one-timer, every skater's place `pl`, skaters a side; a game's power plays,
        penalty shots, frames with a goalie pulled / more skaters)
  gap OUT.jsonl ...    two ROMs' scoring split: shots by distance, side, type, rebounds, speeds, the goalie's place; power plays, penalty shots, pulled goalies
  report OUT.jsonl ...       per ROM: save moves on shots that reached the goalie, by the way the puck moved; save percentage, goals a game (+- by resampling games)"""
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "tools"), str(Path(__file__).resolve().parents[2] / "tools" / "systems")]
XPOS, YPOS, PUCKZ, PUCKVX, PUCKVY, PUCKVZ = 0x0D55, 0x0DB7, 0x0DF9, 0x0EDF, 0x0EFF, 0x0E01
PUCK, PUCKC, TEMP1, CROSS, SPA, POSITION, SFLAGS, SF2SHOT = 0x1C, 0x0AD9, 0x1003, 0x0D17, 0x11A3, 0x0F43, 0x15D8, 0x1000
PFGOAL = 0x14C3
SHOOTER, ONETIMER, PENSHOT = 0x0D29, 0x1E89, 0x163A
SIDE = 136
SAVES = {0xE1E2, 0xE214, 0xE246, 0xE278, 0xE2AA, 0xE2FC}       # filled from tools/systems/snes.SAVE_MOVES


def s16(v):
    return v - 0x10000 if v & 0x8000 else v


def crossing(x, y, vx, vy, end):
    """pucknorm's .16 done here: (x, frames) at the top (0) or bottom (1) goal line, or None when the puck isn't moving toward it."""
    d = (264 if end == 0 else -264) - y
    if vy == 0 or (vy ^ d) < 0:
        return None
    frames = abs(d) * 4096 // abs(vy)                       # d << 12 over the speed
    p = ((frames * 16) & 0xFFFF) * abs(vx)
    moved = p >> 16 if vx >= 0 else -(p >> 16) - 1 if p & 0xFFFF else -(p >> 16)
    return max(-SIDE, min(SIDE, x + moved)), frames


def started(rom, seed):
    import snes_timing_check as T
    import os
    keep, sys.argv = sys.argv, ["x", "games"] + ([] if os.environ.get("NHL94_LINES") == "on" else ["lines-off"])
    e, m, L = T.start(str(rom), seed, Path(rom).parent / "_menu", False)
    sys.argv = keep
    return e, m, L


def pucks(n=120):
    """n shots' starts for each end and way: from where people shoot, at wrist and slapshot speeds."""
    r = random.Random(94)
    out = []
    for end in (0, 1):
        for way in (-1, 1):
            for _ in range(n):
                x, d, speed = r.randint(-100, 100), r.randint(40, 200), r.randint(8000, 22000)
                tx = r.randint(-30, 30)                       # where it would cross, if the way allows
                if (tx - x) * way <= 0:
                    x = -x
                    tx = x + way * r.randint(5, 60) if (tx - x) * way <= 0 else tx
                k = speed / (d * d + (tx - x) ** 2) ** 0.5
                s = 1 if end == 0 else -1
                out.append((end, way, x, s * (264 - d), round((tx - x) * k), round(s * d * k)))
    return out


def cross(out, roms):
    import lowload
    import snes_60fps_cvc as C
    lowload.gentle()
    P, got = pucks(), {}
    for rom in roms:
        e, m, _ = started(rom, 3)
        f = 0
        while f < 6000 and not (m.w(C.CLOCKSTOP) == 0 and m.w(PUCKC) < 24 and abs(s16(m.w(YPOS + PUCK))) < 60 and f > 300):
            e.run(1)
            f += 1
        state, rows = e.serialize(), []
        for end, way, x, y, vx, vy in P:
            e.unserialize(state)
            m.setw(PUCKC, 0xFFFF)
            for a, v in ((XPOS + PUCK, x), (YPOS + PUCK, y), (PUCKZ, 0), (PUCKVX, vx), (PUCKVY, vy), (PUCKVZ, 0), (TEMP1 + PUCK, 0), (CROSS + 4 * end, 0x7ABC), (CROSS + 4 * end + 2, 0x7ABC)):
                m.setw(a, v & 0xFFFF)
            for k in range(1, 9):
                e.run(1)
                if m.w(CROSS + 4 * end) != 0x7ABC:
                    break
            rows.append([s16(m.w(CROSS + 4 * end)), s16(m.w(CROSS + 4 * end + 2)), k] + [s16(m.w(a)) for a in (XPOS + PUCK, YPOS + PUCK, PUCKVX, PUCKVY)])
        got[Path(rom).name] = rows
        lowload.breathe()
    Path(out).write_text(json.dumps(dict(pucks=P, got=got)))
    cross_report(out)


def cross_report(path):
    d = json.loads(Path(path).read_text())
    P, G = d["pucks"], d["got"]
    first = next(iter(G))
    for rom, rows in G.items():
        print(f"\n{rom}")
        for end in (0, 1):
            for way in (-1, 1):
                i = [k for k, p in enumerate(P) if p[0] == end and p[1] == way]
                sums = [crossing(*P[k][2:], end) for k in i]
                dx = [abs(rows[k][0] - c[0]) for k, c in zip(i, sums)]
                d0 = [abs(rows[k][0] - G[first][k][0]) for k in i]
                wide = sum(abs(rows[k][0]) == SIDE for k in i)
                miss = sum(abs(c[0]) <= 24 for c in sums)
                seen = sum(-25 <= rows[k][0] < 25 and abs(c[0]) <= 24 for k, c in zip(i, sums))
                print(f"  {'top' if end == 0 else 'bottom'} end, moving {'left ' if way < 0 else 'right'}: {len(i)} pucks; same x as {first}: {sum(v == 0 for v in d0)}, within 2: {sum(v <= 2 for v in d0)}, largest difference {max(d0)}; "
                      f"against the sum: within 2 {sum(v <= 2 for v in dx)}, largest {max(dx)}; at the boards {wide}; of {miss} heading at the net, seen as in the crease {seen}; "
                      f"same frames {sum(rows[k][1] == G[first][k][1] for k in i)}")


def games(rom, out, first, last):
    import subprocess
    if first != last:
        for n in range(first, last + 1):
            subprocess.run([sys.executable, __file__, "games", str(rom), str(out), str(n), str(n)], check=True)
        return
    import lowload
    from systems import snes
    import snes_60fps_cvc as C
    moves = {int(k, 16): v for k, v in snes.SAVE_MOVES.items()}
    e, m, L = started(rom, first)
    w = m.w
    goal, shot = (lambda: [w(0x178E), w(0x1790)]), (lambda: [sum(w(C.SHOTS_P + 4 * q + 2 * t) for q in range(4)) for t in (0, 1)])
    f = still = over = 0
    shots, cur, prev, live, person = [], None, w(SFLAGS) & SF2SHOT, 0, 0
    wind, SHOOT = [0] * 12, {int(x, 16) for x in snes.ACTIONS['shoot']}      # frames each skater has been in a shooting animation
    pulled, more, pshot = [0, 0], [0, 0], 0                    # running frames: a team without a goalie, with more skaters on the ice, a penalty shot
    last_goal, last_shot = goal(), shot()
    while f < 70000 and over < 120:
        e.run(1)
        f += 1
        run, per, clock = w(C.CLOCKSTOP) == 0, w(C.GSP), w(C.CLOCK)
        live += run
        person += run and any(w(0x1283 + 2 * k) & 8 for k in range(12))
        if run:
            pos = [w(POSITION + 2 * k) for k in range(12)]
            sk = [sum(1 <= p <= 5 for p in pos[6 * t:6 * t + 6]) for t in (0, 1)]
            ps = w(PENSHOT) != 0
            pshot += ps
            for t in (0, 1):
                pulled[t] += not ps and 0 not in pos[6 * t:6 * t + 6]
                more[t] += not ps and 0 in pos[:6] and 0 in pos[6:] and sk[t] > sk[1 - t]
        wind = [n + 1 if L.spa(w(SPA + 2 * k)) in SHOOT else 0 for k, n in enumerate(wind)]
        on = w(SFLAGS) & SF2SHOT
        if on and (not prev) and run:
            if cur:
                shots.append(cur)
            end = 0 if s16(w(PUCKVY)) > 0 else 1
            g = next((k for k in range(12) if w(POSITION + 2 * k) == 0 and (w(PFGOAL + 2 * k) != 0) == (end == 1)), None)      # the goalie at that end
            cur = dict(f=f, team=0 if g is None or g >= 6 else 1, end=end, per=per, clock=clock, goalie=g, g0=goal(), s0=shot(), rows=[], on=1,
                       by=w(SHOOTER) // 2, wind=wind[w(SHOOTER) // 2] if w(SHOOTER) < 24 else None, one=w(ONETIMER), ps=int(ps), sk=sk, pl=[[pos[k], s16(w(XPOS + 2 * k)), s16(w(YPOS + 2 * k)), L.spa(w(SPA + 2 * k))] for k in range(12)])
        if cur:
            g, end = cur["goalie"], cur["end"]
            spa = L.spa(w(SPA + 2 * g)) if g is not None else 0
            if len(cur["rows"]) < 150:
                cur["rows"].append([s16(w(a)) for a in (XPOS + PUCK, YPOS + PUCK, PUCKZ, PUCKVX, PUCKVY, CROSS + 4 * end, CROSS + 4 * end + 2)] + [w(PUCKC), int(bool(on))]
                                   + ([s16(w(XPOS + 2 * g)), s16(w(YPOS + 2 * g)), spa, moves.get(spa)] if g is not None else [None] * 4))
            cur["goal"], cur["counted"] = goal()[cur["team"]] > cur["g0"][cur["team"]], shot()[cur["team"]] > cur["s0"][cur["team"]]
            if f - cur["f"] > 150 or (not run and f - cur["f"] > 60):
                shots.append(cur)
                cur = None
        prev = on
        level = goal()[0] == goal()[1]
        over = over + 1 if not run and ((per == 2 and clock == 0 and not level) or (per > 2 and (clock == 0 or not level))) else 0
        if f % 300 == 0:
            C.computer_only(m)
            lowload.breathe()
        still = 0 if run else still + 1
        if still > (300 if clock == 0 else 1200):
            e.run(4, hold=["START"])
            still = 0
    if cur:
        shots.append(cur)
    row = dict(rom=Path(rom).name, seed=first, frames=f, live=live, person=person, end=[w(C.GSP), w(C.CLOCK)], goals=goal(), shots=shot(), pulled=pulled, more=more, pshot=pshot,
               **{k: [w(snes.STAT_ADDRESSES[k]), w(snes.STAT_ADDRESSES[k] + 2)] for k in ("ppGoals", "ppTries", "shGoals", "psTried", "psGoals", "penalties", "breakTried", "breakGoals", "oneTimerTried", "oneTimerGoals")},
               list=shots)
    with open(out, "a") as fh:
        fh.write(json.dumps(row) + "\n")
    print({k: v for k, v in row.items() if k != "list"}, "shots followed", len(shots), flush=True)


def flight(s):
    """A shot's flight: the rows until it was touched (the shot flag off) or carried, and what the goalie did by then and 6 frames on."""
    n = next((k for k, r in enumerate(s["rows"]) if k and (not r[8] or r[7] < 24)), len(s["rows"]))
    return s["rows"][:n], s["rows"][:n + 6]


def measure(s):
    air, ext = flight(s)
    if not air or s["goalie"] is None:
        return None
    r = air[0]
    true = crossing(r[0], r[1], r[3], r[4], s["end"])
    said = next((q[5] for q in air[5:8] if q[6] >= 0), None)         # the goalie's crossing once pucknorm has had its turn
    before = air[0][12]
    move = next((q[12] for q in ext if q[12]), None) if not before else None
    return dict(way=(r[3] > 0) - (r[3] < 0), true=true[0] if true else None, said=said, before=bool(before), move=move, counted=s["counted"], goal=s["goal"],
                near=min(abs((264 if s["end"] == 0 else -264) - q[1]) for q in ext), dist=abs((264 if s["end"] == 0 else -264) - r[1]), gx0=r[9], gx1=ext[-1][9], straight=abs(r[3]) < 1000)


def report(files):
    by = defaultdict(list)
    for p in files:
        for line in open(p):
            r = json.loads(line)
            by[r["rom"]].append(r)
    rng = random.Random(1)

    def pm(gs, f, n=400):
        v = []
        for _ in range(n):
            try:
                v.append(f([rng.choice(gs) for _ in gs]))
            except ZeroDivisionError:
                pass
        a = sum(v) / len(v)
        return (sum((x - a) ** 2 for x in v) / len(v)) ** 0.5
    for rom, gs in by.items():
        for g in gs:
            g["m"] = [x for x in map(measure, g["list"]) if x]
        saves = lambda G: 100 * (1 - sum(sum(g["goals"]) for g in G) / sum(sum(g["shots"]) for g in G))
        a_game = lambda k: (lambda G: sum(sum(g[k]) for g in G) / len(G))
        print(f"\n{rom}: {len(gs)} games, person on the ice {sum(g['person'] for g in gs)} frames; shots a game {a_game('shots')(gs):.1f} (+- {pm(gs, a_game('shots')):.1f}), goals a game "
              f"{a_game('goals')(gs):.2f} (+- {pm(gs, a_game('goals')):.2f}), save % {saves(gs):.1f} (+- {pm(gs, saves):.1f})")
        for label, way in (("left ", -1), ("right", 1)):
            pick = lambda G: [x for g in G for x in g["m"] if x["way"] == way and x["counted"] and not x["before"]]
            rate = lambda G: 100 * sum(bool(x["move"]) for x in pick(G)) / len(pick(G))
            aimed = lambda G: [x for g in G for x in g["m"] if x["way"] == way and not x["before"] and x["true"] is not None and abs(x["true"]) <= 24 and x["near"] <= 40]
            arate = lambda G: 100 * sum(bool(x["move"]) for x in aimed(G)) / len(aimed(G))
            sv = lambda G: 100 * (1 - sum(x["goal"] for g in G for x in g["m"] if x["way"] == way and x["counted"]) / sum(x["counted"] for g in G for x in g["m"] if x["way"] == way))
            said = [x for x in aimed(gs) if x["said"] is not None]
            need = [x for x in aimed(gs) if abs(x["true"] - x["gx0"]) >= 6]                 # the puck crosses 6 or more to his side
            went = sum((x["gx1"] - x["gx0"]) * (1 if x["true"] > x["gx0"] else -1) for x in need) / max(1, len(need))
            print(f"  moving {label}: counted shots {len(pick(gs))}, a save move on {rate(gs):.0f}% (+- {pm(gs, rate):.0f}); heading within 24 of the middle and arriving {len(aimed(gs))}, a save move on {arate(gs):.0f}% (+- {pm(gs, arate):.0f}); "
                  f"save % {sv(gs):.1f} (+- {pm(gs, sv):.1f}); the goalie's crossing within 8 of the true one {100 * sum(abs(x['said'] - x['true']) <= 8 for x in said) / max(1, len(said)):.0f}%, at the boards {100 * sum(abs(x['said']) == SIDE for x in said) / max(1, len(said)):.0f}% of {len(said)}; the {len(need)} crossing 6 or more to his side: he went {went:.1f} toward it")
        print("  goals by game", [sum(g["goals"]) for g in gs], "shots", [sum(g["shots"]) for g in gs])


def shot_row(s):
    """One followed shot that counted or went in, by the game's speed words (4096 = a unit a frame on every build: travel over a few frames misleads, the
    retail game moves the puck every second frame, the SA-1 builds every frame): distance out and off to the side, speed two frames after the release and as it met the goalie or the line, his place
    against the puck's line there."""
    air, ext = flight(s)
    if s["goalie"] is None or not (s["counted"] or s["goal"]) or len(air) < 2:
        return None
    sg = 1 if s["end"] == 0 else -1
    P = [(r[0], sg * r[1]) for r in air]
    def speed(k):
        return (air[k][3] ** 2 + air[k][4] ** 2) ** 0.5
    n = len(P)
    last = next((k for k in range(n) if P[k][1] >= 262), n - 1)
    r, gx, gy = air[0], air[last][9], sg * air[last][10]
    dy = P[last][1] - P[0][1]
    at = P[0][0] + (P[last][0] - P[0][0]) * (gy - P[0][1]) / dy if dy > 4 else None          # the puck's x level with the goalie
    sh = s.get("by")
    kind = None
    if sh is not None and sh < 12:
        w = s["pl"][sh][3]
        kind = "one-timer" if w in (0xEF6E, 0xF020) else ("slapshot" if s["wind"] >= 48 else "wrist shot") if w in (0xED4A, 0xEE5C) else "other"
    return dict(goal=s["goal"], counted=s["counted"], out=264 - P[0][1], side=abs(P[0][0]), v0=speed(min(n - 1, 2)), v1=speed(last), frames=last, gout=264 - sg * r[10], gx=abs(r[9]),
                off=None if at is None else abs(at - gx), before=bool(r[12]), move=bool(next((q[12] for q in ext if q[12]), None)), high=max(q[2] for q in air[:last + 1]), kind=kind, f=s["f"], team=s["team"],
                ps=s.get("ps"), sk=s.get("sk"))


def gap(files):
    """The scoring of two ROMs (the first file's ROM is the base) split into shots and what became of them."""
    import numpy as np
    by = defaultdict(dict)
    for p in files:
        for line in open(p):
            g = json.loads(line)
            g["m"] = [x for x in map(shot_row, g["list"]) if x]
            t = {}
            for x in g["m"]:                                              # a rebound: within 72 frames (1.2 s real) of the same team's last shot that counted
                x["rebound"], t[x["team"]] = x["f"] - t.get(x["team"], -999) <= 72, x["f"]
            g["list"] = None
            by[g["rom"]][g["seed"]] = g
    rng = np.random.default_rng(1)
    rows = []
    def line(label, f, fmt="{:.2f}"):
        v = []
        for G in by.values():
            G = list(G.values())
            a = f(G)
            b = [f([G[i] for i in rng.integers(0, len(G), len(G))]) for _ in range(300)]
            b = [x for x in b if x is not None]
            v.append((a, float(np.std(b)) if b else 0) if a is not None else None)
        t = "".join(f"{(fmt.format(x[0]) + ' +-' + fmt.format(x[1])) if x else '-':>18}" for x in v)
        d = f"{(v[1][0] - v[0][0]) / max(1e-9, (v[0][1] ** 2 + v[1][1] ** 2) ** 0.5):8.1f}" if len(v) > 1 and v[0] and v[1] else ""
        print(f"{label:46}{t}{d}")
    print(f"{'':46}" + "".join(f"{r[:16]:>18}" for r in by) + "   d / se")
    print(f"{'games':46}" + "".join(f"{len(G):>18}" for G in by.values()))
    a_game = lambda k: (lambda G: sum(sum(g[k]) for g in G) / len(G))
    line("goals a game", a_game("goals")); line("shots on goal a game", a_game("shots"), "{:.1f}")
    line("goals per shot on goal, %", lambda G: 100 * sum(sum(g["goals"]) for g in G) / sum(sum(g["shots"]) for g in G), "{:.1f}")
    line("goals from a followed shot, a game", lambda G: sum(x["goal"] for g in G for x in g["m"]) / len(G))
    line("live frames a game", lambda G: sum(g["live"] for g in G) / len(G), "{:.0f}")
    def share(label, c):
        pick = lambda G: [x for g in G for x in g["m"] if c(x)]
        line(label + ": shots a game", lambda G: len(pick(G)) / len(G), "{:.1f}")
        line(label + ": went in, %", lambda G: 100 * sum(x["goal"] for x in pick(G)) / len(pick(G)) if pick(G) else None, "{:.1f}")
    mean = lambda k, c=lambda x: True: (lambda G: (lambda v: sum(v) / len(v) if v else None)([x[k] for g in G for x in g["m"] if x[k] is not None and c(x)]))
    for a, b in ((-20, 40), (40, 80), (80, 120), (120, 180), (180, 600)):
        share(f"{a}-{b} out" if a > 0 else "under 40 out", lambda x: a <= x["out"] < b)
    share("30 or less to the side", lambda x: x["side"] <= 30); share("more than 30 to the side", lambda x: x["side"] > 30)
    share("rebound", lambda x: x["rebound"]); share("goalie already in a save move", lambda x: x["before"])
    for k, lab in (("out", "distance out"), ("side", "to the side"), ("v0", "speed at release"), ("v1", "speed on arrival"), ("frames", "frames in the air"), ("gout", "goalie out from his line at release"),
                   ("gx", "goalie off the middle at release"), ("off", "goalie off the puck's line as it arrives"), ("high", "puck's highest")):
        line("mean " + lab, mean(k), "{:.0f}" if k in ("v0", "v1") else "{:.1f}")
    line("made a save move, %", lambda G: 100 * mean("move", lambda x: not x["before"])(G), "{:.0f}")
    if all(any(x["kind"] for g in G.values() for x in g["m"]) for G in by.values()):
        for k in ("wrist shot", "slapshot", "one-timer", "other"):
            share(k, lambda x: x["kind"] == k)
        for k in ("ppTries", "ppGoals", "shGoals", "penalties", "psTried", "psGoals", "breakTried", "breakGoals", "oneTimerTried", "oneTimerGoals"):
            sub = lambda G, k=k: (lambda H: sum(sum(g[k]) for g in H) / len(H) if H else None)([g for g in G if k in g])
            line(k + " a game", sub)
        line("frames a goalie was pulled, a game", lambda G: (lambda H: sum(sum(g["pulled"]) for g in H) / len(H) if H else None)([g for g in G if "pulled" in g]), "{:.0f}")
        line("frames with more skaters, a game", lambda G: (lambda H: sum(sum(g["more"]) for g in H) / len(H) if H else None)([g for g in G if "more" in g]), "{:.0f}")


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "cross":
        cross(sys.argv[2], sys.argv[3:])
    elif mode == "cross-report":
        cross_report(sys.argv[2])
    elif mode == "games":
        games(sys.argv[2], Path(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]))
    elif mode == "gap":
        gap(sys.argv[2:])
    else:
        report(sys.argv[2:])
