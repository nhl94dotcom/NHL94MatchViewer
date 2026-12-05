"""Decisions in and around a team's own zone, and passes into the slot (2026-12-05, the user): people's games (both sides people, no bot), both systems.

  python analysis/defence_decisions.py [--snes] [--who=FILE --ratings=FILE] FOLDER_OR_FILE ...

A  Exits: a person's skater (not the goalie) gets the puck in his own zone. His first choice, kept it (carried) or passed it (the converter's pass list, the passer
   from the puck's owner just before), and what followed: out of the zone with the puck, out and then lost, lost in the zone, a whistle. By the nearest opponent
   skater when he got it. Net xG (his team's less the other's) in the next 25 game s.
B  Passes by a person into the slot of the net attacked (within 35 of the middle and 100, about 33 ft, of the goal line): from across the ice or not, by the
   defending skaters in the slot at the release. Got there (completed, one-timed, pass shot), one-timed, net xG in 15 game s.
C  The other team carrying the puck in a team's zone, every 15 samples (0.25 s real): where the defending person's skater was (controlling the goalie; within 30,
   10 ft, of the carrier; in the slot; goal-side of the carrier and within 60 of him across; elsewhere), with the carrier in the slot or not. xG against in the next
   7.5 game s (3 s real). Taking the goalie is mostly done when a shot is coming, so its row is not a choice's value.
D  With --who (private: {match: [home, away]}) and --ratings ({match: [home strength, away strength]}): each person's rates over his games (lost in the zone a
   share of exits, carried a share of exits, slot passes from across, slot passes one-timed, the share of defending time on the carrier and in the slot or
   goal-side), and each rate's rank correlation with strength over people with two or more games. Prints numbers only.
Ranges 95%, whole games drawn. What followed each choice, not what it is worth from the same spot: the choices weren't made at random."""
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
from export_match import own_end  # noqa: E402
from share_game import load_js_object  # noqa: E402
from skill_traits import files, spear, use  # noqa: E402

GL, BL = 264, 89
RNG = np.random.default_rng(1)


def ci(vals, gid):
    v, g = np.asarray(vals, float), np.asarray(gid)
    ug = np.unique(g)
    idx = {x: np.nonzero(g == x)[0] for x in ug}
    bs = [v[np.concatenate([idx[x] for x in RNG.choice(ug, len(ug))])].mean() for _ in range(300)]
    return (v.mean(), *np.percentile(bs, [2.5, 97.5]))


def game(m, gi, A, B, C, per_side):
    """Adds one game's moments to A, B and C, and its counts per team to per_side[team] (match_report.py's decisions section uses these)."""
    t = np.array(m["t"], float)
    N = len(t)
    pos = np.array(m["pos"], float).reshape(N, 12, 2)
    P = np.array(m["puck"], float).reshape(N, 3)
    own, ctrl, clock, per = (np.array(m[k]) for k in ("owner", "ctrl", "clock", "period"))
    role = np.array(list(m["role"])).reshape(N, 12)
    live = np.zeros(N, bool)
    h = 33
    live[h:-h] = (clock[2 * h:] != clock[:-2 * h]) & (per[2 * h:] == per[:-2 * h])
    ends = {p: own_end(m, int(np.nonzero(per == p)[0][len(np.nonzero(per == p)[0]) // 2]), 0) for p in np.unique(per)}
    e0 = np.array([ends[p] for p in per], float)
    E = np.stack([e0, -e0], 1)                                           # E[i, team]: +1 when the team defends the +Y end
    sh = [(t[s["f"]], s["team"], 0 if s["result"] == "blocked" else (s.get("xg") or 0)) for s in m["shotList"] if s["team"] in (0, 1)]
    st, stm, sx = (np.array([x[q] for x in sh]) for q in range(3)) if sh else (np.zeros(0),) * 3

    def net(i, team, win):
        w = (st > t[i]) & (st <= t[i] + win)
        return sx[w & (stm == team)].sum() - sx[w & (stm != team)].sum()

    side = lambda k: 0 if k < 6 else 1
    pf = defaultdict(list)
    for q in m["passes"]:
        pf[int(own[max(q["f"] - 3, 0)])].append(q["f"])
    i = 1
    while i < N:                                                         # A
        k = own[i]
        if live[i] and k >= 0 and k != own[i - 1] and role[i, k] not in ("0", "x") and (ctrl[i] >> k) & 1 and P[i, 1] * E[i, side(k)] > BL:
            T = side(k)
            e = E[i, T]
            o6 = slice((1 - T) * 6, (1 - T) * 6 + 6)
            dd = np.hypot(*(pos[i, o6] - pos[i, k]).T)
            dd[np.isin(role[i, o6], ("0", "x"))] = 999
            near = dd.min()
            res, j = "whistle", i
            while j < N - 1 and t[j] - t[i] < 15000:
                j += 1
                if not live[j]:
                    break
                o = own[j]
                if o >= 0 and side(o) != T:
                    res = "lost in the zone" if P[j, 1] * e > BL else "out, then lost"
                    break
                if P[j, 1] * e < BL and o >= 0:
                    res = "out with the puck"
                    break
            else:
                res = "still in"
            dec = "passed it" if any(i <= x <= j for x in pf[k]) else "kept it"
            band = "under 30" if near < 30 else "30-60" if near < 60 else "60 or more"
            v = net(i, T, 10000)
            for bb in (band, "all"):
                A[(bb, dec, res)].append((gi, v))
            per_side[T]["exits"] += 1
            per_side[T]["lost"] += res == "lost in the zone"
            per_side[T]["kept"] += dec == "kept it"
            per_side[T]["out_" + dec[:4]] += res == "out with the puck"
            per_side[T]["lost_" + dec[:4]] += res == "lost in the zone"
            while i < N - 1 and own[i] == k:
                i += 1
            continue
        i += 1
    for p in m["passes"]:                                                # B
        if not p.get("human") or p["zone"] != "att" or p["team"] not in (0, 1):
            continue
        T, i = p["team"], p["f"]
        s = -E[i, T]
        slot = lambda x, y: abs(x) <= 35 and 0 <= GL - s * y <= 100
        if not slot(p["x1"], p["y1"]):
            continue
        across = (p["x0"] * p["x1"] < 0 and abs(p["x0"] - p["x1"]) > 40) or (abs(p["x0"]) > 35 and p["x0"] * p["x1"] <= 0)
        nd = min(sum(1 for k in range((1 - T) * 6, (1 - T) * 6 + 6) if role[i, k] not in ("0", "x") and slot(*pos[i, k])), 2)
        ok = p["result"] in ("completed", "one-timer", "pass shot")
        B[("from across the ice" if across else "same side / straight", ["0", "1", "2+"][nd])].append((gi, net(i, T, 6000), ok, p["result"] == "one-timer"))
        per_side[T]["slot"] += 1
        per_side[T]["across"] += across
        per_side[T]["ot"] += p["result"] == "one-timer"
        per_side[T]["across_ok" if across else "same_ok"] += ok
    for i in range(0, N, 15):                                            # C
        k = own[i]
        if not live[i] or k < 0 or role[i, k] in ("0", "x"):
            continue
        D = 1 - side(k)
        e = E[i, D]
        if P[i, 1] * e <= BL:
            continue
        mine = [q for q in range(D * 6, D * 6 + 6) if (ctrl[i] >> q) & 1]
        if not mine:
            continue
        q, netp, cp = mine[0], np.array([0, e * GL]), pos[i, k]
        slot = lambda x, y: abs(x) <= 35 and 0 <= GL - e * y <= 100
        if role[i, q] == "0":
            where = "controlling the goalie"
        elif np.hypot(*(pos[i, q] - cp)) < 30:
            where = "on the carrier (within 10 ft)"
        elif slot(*pos[i, q]):
            where = "in the slot"
        elif np.hypot(*(pos[i, q] - netp)) < np.hypot(*(cp - netp)) and abs(pos[i, q, 0] - cp[0]) < 60:
            where = "goal-side of the carrier"
        else:
            where = "elsewhere (behind the play, wide)"
        cs = "carrier in the slot" if slot(*cp) else "carrier outside it"
        w = (st > t[i]) & (st <= t[i] + 3000) & (stm == side(k))
        C[(cs, where)].append((gi, sx[w].sum()))
        if cs == "carrier outside it" and where != "controlling the goalie":
            per_side[D]["dt"] += 1
            per_side[D]["chase"] += where.startswith("on the carrier")
            per_side[D]["home"] += where in ("in the slot", "goal-side of the carrier")
            per_side[D]["w_" + where.split()[0]] += 1


def main(args):
    system = "snes" if "--snes" in args else "genesis"
    opt = {a.split("=")[0]: a.split("=", 1)[1] for a in args if a.startswith("--") and "=" in a}
    who = json.loads(Path(opt["--who"]).read_text()) if "--who" in opt else {}
    rate = json.loads(Path(opt["--ratings"]).read_text()) if "--ratings" in opt else {}
    A, B, C = defaultdict(list), defaultdict(list), defaultdict(list)
    people = defaultdict(lambda: defaultdict(float))
    games = defaultdict(int)
    strength = defaultdict(list)
    gi = 0
    for fn in files([a for a in args if not a.startswith("--")]):
        if not use(fn, system):
            continue
        m = json.loads(load_js_object(fn))
        if m.get("system", "genesis") != system:
            continue
        gi += 1
        per_side = [defaultdict(float), defaultdict(float)]
        game(m, gi, A, B, C, per_side)
        for T in (0, 1):
            w = who.get(fn.stem)
            if w and w[T]:
                for key, v in per_side[T].items():
                    people[w[T]][key] += v
                games[w[T]] += 1
                r = rate.get(fn.stem)
                if r and r[T] is not None:
                    strength[w[T]].append(r[T])
    print(f"{system}: {gi} games")
    print("\nA. A person's skater gets the puck in his own zone: first choice, by the nearest opponent (units, 3 = 1 ft); net xG in 25 game s")
    for band in ("under 30", "30-60", "60 or more", "all"):
        print(f"  nearest opponent {band}")
        for dec in ("kept it", "passed it"):
            rows = {r: A[(band, dec, r)] for r in ("out with the puck", "out, then lost", "lost in the zone", "whistle", "still in")}
            allv = [x for v in rows.values() for x in v]
            if not allv:
                continue
            mn, lo, hi = ci([x[1] for x in allv], [x[0] for x in allv])
            print(f"    {dec:10} {len(allv):5}  net {mn:+.3f} ({lo:+.3f} to {hi:+.3f})  " + "  ".join(f"{r} {100 * len(v) / len(allv):.0f}%" for r, v in rows.items() if v))
    print("\nB. A person's passes into the slot in the attacking zone, by defending skaters in the slot at the release; net xG in 15 game s")
    for key in sorted(B):
        v = B[key]
        if len(v) >= 5:
            mn, lo, hi = ci([x[1] for x in v], [x[0] for x in v])
            print(f"  {key[0]:20} {key[1]:2} in the slot: {len(v):4}  got there {100 * np.mean([x[2] for x in v]):3.0f}%  one-timed {100 * np.mean([x[3] for x in v]):3.0f}%  net {mn:+.3f} ({lo:+.3f} to {hi:+.3f})")
    print("\nC. The other team carrying in a team's zone: the defending person's skater; share of the time and xG against in 7.5 game s")
    for cs in ("carrier outside it", "carrier in the slot"):
        tot = sum(len(v) for (a, _), v in C.items() if a == cs)
        for (a, w), v in sorted(C.items()):
            if a == cs and len(v) >= 20:
                mn, lo, hi = ci([x[1] for x in v], [x[0] for x in v])
                print(f"  {cs:19} {w:34} {100 * len(v) / tot:4.0f}%  {mn:.3f} ({lo:.3f} to {hi:.3f})")
    if people:
        print("\nD. Each person's rates (people with 2+ games and a strength); rank correlation with strength")
        rows = [(np.mean(strength[p]), d) for p, d in people.items() if games[p] >= 2 and strength[p]]
        rates = {"lost in the zone, of exits": lambda d: d["lost"] / max(d["exits"], 1),
                 "carried, of exits": lambda d: d["kept"] / max(d["exits"], 1),
                 "slot passes from across": lambda d: d["across"] / max(d["slot"], 1),
                 "slot passes one-timed": lambda d: d["ot"] / max(d["slot"], 1),
                 "defending: on the carrier": lambda d: d["chase"] / max(d["dt"], 1),
                 "defending: slot or goal-side": lambda d: d["home"] / max(d["dt"], 1)}
        print(f"  people: {len(rows)}; strengths " + ", ".join(f"{s:.0f}" for s, _ in sorted(rows, key=lambda x: x[0])))
        for name, f in rates.items():
            x = [s for s, _ in rows]
            y = [f(d) for _, d in rows]
            print(f"  {name:30} rank corr {spear(x, y):+.2f}   by strength: " + ", ".join(f"{100 * v:.0f}%" for _, v in sorted(zip(x, y))))


if __name__ == "__main__":
    main(sys.argv[1:])
