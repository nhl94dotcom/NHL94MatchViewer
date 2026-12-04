"""Keeping your own skater in the slot on defence: does it go with winning once the score is allowed for, and what follows when he leaves? (both systems, --snes for the SNES; 2026-12-04, the user)

  python analysis/slot_home.py OUT.jsonl FOLDER_OR_FILE ... [--snes]          a line per moment
  python analysis/slot_home.py report OUT.jsonl --who=FILE --person=U

A moment: every 0.25 s (real) the other team's skater has the puck within 180 units of the goal line a person defends and that person has a skater (not the goalie).  home: that skater is within 45 of the middle and 110 of the
goal line (skill_traits' slot).  went: home now, not home 0.5 s later, by skating out, by switching to another man, or to the goalie.  After: xG and goals against in the next 2.5 s (real); back: his team has the puck within 2.5 s with no goal first.
Won less lost is taken as it is, then with the score at the moment (ahead, tied, behind) and the puck's place held alike; its chance is by dealing the results to the games at random.
Home less not home, and went less stayed, are compared with the puck in the same place (4 bands out, 3 across) and the same distance from his skater to the puck for the latter; whole games drawn for the ranges."""
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
from export_match import own_end  # noqa: E402
from share_game import load_js_object  # noqa: E402
from skill_traits import K, NET, files, use  # noqa: E402


def events(m, source, name):
    t = np.array(m["t"], float) / 1000
    N = len(t)
    pos, P = np.array(m["pos"], float).reshape(N, K, 2), np.array(m["puck"], float).reshape(N, 3)
    own, ctrl, clock, per, role = np.array(m["owner"]), np.array(m["ctrl"]), np.array(m["clock"]), np.array(m["period"]), m["role"]
    live = np.zeros(N, bool)
    live[33:-33] = (clock[66:] != clock[:-66]) & (per[66:] == per[:-66])
    shots = [s for s in m["shotList"] if s["team"] in (0, 1) and s["f"] < N]
    goals = [(g["f"], g["team"]) for g in m["goals"]]
    fin = [sum(b == z for _, b in goals) for z in (0, 1)]

    def his(f, d):
        return next((k for k in range(d * 6, d * 6 + 6) if (ctrl[f] >> k) & 1 and role[f * K + k] != "x"), None)
    out, nxt = [], 0.0
    for f in range(40, N - 170):
        o = own[f]
        if t[f] < nxt or o < 0 or not live[f] or role[f * K + o] in "0x":
            continue
        d = int(1 - o // 6)
        e, k = own_end(m, f, d), his(f, d)
        if e is None or k is None or role[f * K + k] == "0":
            continue
        y = NET - e * P[f, 1]
        if not -20 < y < 180:
            continue
        nxt = t[f] + 0.25
        home = lambda i, j: bool(abs(pos[i, j, 0]) < 45 and NET - e * pos[i, j, 1] < 110)
        h, how = home(f, k), None
        if h:
            g = int(np.searchsorted(t, t[f] + 0.5))
            j = his(g, d)
            if j is not None and (role[g * K + j] == "0" or not home(g, j)):
                how = "goalie" if role[g * K + j] == "0" else "switched" if j != k else "skated out"
        sh = [s for s in shots if s["team"] == 1 - d and f <= s["f"] and t[s["f"]] - t[f] <= 2.5 and per[s["f"]] == per[f]]
        z = own[f:int(np.searchsorted(t, t[f] + 2.5))]
        q = np.flatnonzero((z >= 0) & (z // 6 == d))
        back = bool(len(q) and not any(s["result"] == "goal" and s["f"] < f + q[0] for s in sh))
        lead = sum(1 for a, b in goals if a < f and b == d) - sum(1 for a, b in goals if a < f and b != d)
        out.append(dict(source=source, name=name, team=d, opp=m["abbr"][1 - d], won=(fin[d] > fin[1 - d]) - (fin[d] < fin[1 - d]), lead=lead, period=int(per[f]), clock=int(clock[f]), back=back, home=h, how=how, x=round(abs(float(P[f, 0]))), d=round(float(y)),
                        far=round(math.hypot(*(pos[f, k] - P[f, :2]))), xg=round(sum(0 if s["result"] == "blocked" else s.get("xg") or 0 for s in sh), 3), goal=sum(s["result"] == "goal" for s in sh)))
    return out


def report(args):
    opt = lambda n: next((a[len(n) + 3:] for a in args if a.startswith(f"--{n}=")), None)
    who, person = json.loads(Path(opt("who")).read_text()), opt("person")
    E = [json.loads(x) for a in args if not a.startswith("--") for x in open(a)]
    rng = np.random.default_rng(0)
    m = lambda v: float(np.mean(v)) if len(v) else float("nan")
    for e in E:
        w = who.get(e["name"]) or [None, None]
        e["who"], e["opp"] = w[e["team"]], w[1 - e["team"]] or e["opp"]
        e["puck"] = (min(3, max(0, e["d"]) // 45), min(2, e["x"] // 40))
        e["sc"] = (e["lead"] > 0) - (e["lead"] < 0)

    def games(z):
        g = defaultdict(list)
        for e in z:
            g[(e["name"], e["team"])].append(e)
        return g

    def matched(z, yes, key, cell):
        """Mean of key where yes less where not, each cell weighted by its smaller count."""
        c = defaultdict(lambda: [0, 0.0, 0, 0.0])
        for e in z:
            q, i = c[cell(e)], 0 if yes(e) else 2
            q[i] += 1
            q[i + 1] += e[key]
        w = {k: min(v[0], v[2]) for k, v in c.items()}
        n = sum(w.values())
        return sum(w[k] * (v[1] / v[0] - v[3] / v[2]) for k, v in c.items() if w[k]) / n if n else float("nan")

    def ranged(z, f, n=400):
        g = list(games(z).values())
        v = [f([e for i in rng.integers(0, len(g), len(g)) for e in g[i]]) for _ in range(n)]
        return f"{f(z):+.3f} ({np.nanpercentile(v, 2.5):+.3f} to {np.nanpercentile(v, 97.5):+.3f})"
    U = [e for e in E if e["who"] == person and e["won"]]
    g = games(U)
    print(f"== {person}: {len(g)} games, {len(U)} moments.  His skater home (%), won / lost (moments)")
    for lab, f in (("all", lambda e: 1), ("ahead", lambda e: e["sc"] > 0), ("tied", lambda e: e["sc"] == 0), ("behind", lambda e: e["sc"] < 0), ("within one goal", lambda e: abs(e["lead"]) <= 1), ("period 1", lambda e: e["period"] == 0), ("period 2", lambda e: e["period"] == 1), ("period 3", lambda e: e["period"] == 2),
                   ("behind by two or more", lambda e: e["lead"] <= -2)):
        a, b = [e["home"] for e in U if f(e) and e["won"] > 0], [e["home"] for e in U if f(e) and e["won"] < 0]
        print(f"  {lab:24}{100 * m(a):4.0f} / {100 * m(b):3.0f}   ({len(a)}, {len(b)})")
    for lab, z, cell in (("as it is", U, lambda e: 0), ("the score alike", U, lambda e: e["sc"]), ("the score and the puck's place alike", U, lambda e: (e["sc"], e["puck"])), ("within one goal, the puck's place alike", [e for e in U if abs(e["lead"]) <= 1], lambda e: e["puck"]),
                         ("period 1, the puck's place alike", [e for e in U if e["period"] == 0], lambda e: e["puck"]), ("the opponent and the puck's place alike", U, lambda e: (e["opp"], e["puck"]))):
        f = lambda q: matched(q, lambda e: e["won"] > 0, "home", cell)
        real = f(z)
        G = list(games(z).values())
        res, nul = [q[0]["won"] for q in G], []
        for _ in range(600):
            for q, r in zip(G, rng.permutation(res)):
                for e in q:
                    e["w0"] = r
            nul.append(matched(z, lambda e: e["w0"] > 0, "home", cell))
        print(f"  won less lost, {lab:42}{real:+.3f}; results dealt at random give as much {100 * m(np.abs(nul) >= abs(real)):.1f}% of the time")
    T = defaultdict(lambda: ([], []))
    for q in g.values():
        T[q[0]["opp"]][0 if q[0]["won"] > 0 else 1].append(m([e["home"] for e in q]))
    print("  by opponent, home % (games won, lost): " + ", ".join(f"{k} {100 * m(a):.0f} ({len(a)}) / {100 * m(b):.0f} ({len(b)})" for k, (a, b) in T.items() if a and b))
    dates = sorted(g)
    v = np.array([m([e["home"] for e in g[k]]) for k in dates])
    print(f"  over time, the games in thirds: {', '.join(f'{100 * x.mean():.0f}%' for x in np.array_split(v, 3))};  won {', '.join(f'{sum(g[k][0]["won"] > 0 for k in x)} of {len(x)}' for x in np.array_split(np.array(dates, object), 3) for x in [[tuple(i) for i in x]])}")
    far = lambda e: (e["puck"], min(3, e["far"] // 30))
    print(f"\n== {person}, by the score: moments, home %, within 30 of the puck %, puck back in 2.5 s %, xG against | home less not home, the puck's place alike: puck back, xG against, goals against")
    late = lambda e: e["period"] >= 2 and e["clock"] < 150
    for lab, f in (("ahead", lambda e: e["lead"] > 0), ("tied", lambda e: e["lead"] == 0), ("behind by one", lambda e: e["lead"] == -1), ("behind by two or more", lambda e: e["lead"] <= -2), ("behind, periods 1 and 2", lambda e: e["lead"] < 0 and e["period"] < 2),
                   ("behind, period 3", lambda e: e["lead"] < 0 and e["period"] >= 2), ("behind, last 2:30", lambda e: e["lead"] < 0 and late(e)), ("not behind, last 2:30", lambda e: e["lead"] >= 0 and late(e))):
        z = [e for e in U if f(e)]
        if len(z) >= 100:
            print(f"  {lab:24}{len(z):5} {100 * m([e['home'] for e in z]):3.0f} {100 * m([e['far'] < 30 for e in z]):3.0f} {100 * m([e['back'] for e in z]):3.0f} {m([e['xg'] for e in z]):.3f} | " + "  ".join(ranged(z, lambda q: matched(q, lambda e: e["home"], k, lambda e: e["puck"]), 300) for k in ("back", "xg", "goal")))
    for title, z in ((person, U), ("everyone else", [e for e in E if e["who"] != person]), ("everyone", E)):
        print(f"\n== {title}: {len(z)} moments, home {100 * m([e['home'] for e in z]):.0f}%.  In the next 2.5 s: xG, goals against")
        print(f"  home {m([e['xg'] for e in z if e['home']]):.3f} {m([e['goal'] for e in z if e['home']]):.3f}   not home {m([e['xg'] for e in z if not e['home']]):.3f} {m([e['goal'] for e in z if not e['home']]):.3f}")
        for k in ("xg", "goal", "back"):
            print(f"  home less not, the puck in the same place, {k:4} {ranged(z, lambda q: matched(q, lambda e: e['home'], k, lambda e: e['puck']))};  his distance to the puck alike too {ranged(z, lambda q: matched(q, lambda e: e['home'], k, far))}")
        for lo, hi in ((0, 45), (45, 90), (90, 135), (135, 180)):
            q = [e for e in z if lo <= e["d"] < hi]
            print(f"    puck {lo}-{hi} out ({len(q)}, home {100 * m([e['home'] for e in q]):.0f}%): home less not, xG {ranged(q, lambda q: matched(q, lambda e: e['home'], 'xg', lambda e: e['puck']), 200)}")
        h = [e for e in z if e["home"]]
        print(f"  from home, 0.5 s later: " + ", ".join(f"{n} {100 * m([e['how'] == k for e in h]):.0f}%" for k, n in ((None, "still home"), ("skated out", "skated out"), ("switched", "switched to a man elsewhere"), ("goalie", "took the goalie"))))
        for how in ("skated out", "switched", "goalie"):
            q = [e for e in h if e["how"] in (None, how)]
            print(f"    {how:11} less stayed, the puck's place and distance alike: xG {ranged(q, lambda q: matched(q, lambda e: e['how'] == how, 'xg', far))}, goals {ranged(q, lambda q: matched(q, lambda e: e['how'] == how, 'goal', far))}")


if __name__ == "__main__":
    system = "snes" if "--snes" in sys.argv else "genesis"
    sys.argv = [a for a in sys.argv if a != "--snes"]
    if sys.argv[1] == "report":
        report(sys.argv[2:])
    else:
        with open(sys.argv[1], "w") as fh:
            for f in files(sys.argv[2:]):
                if use(f, system):
                    m = json.loads(load_js_object(f))
                    if m.get("system", "genesis") == system:
                        for e in events(m, f.parent.parent.name, f.stem):
                            fh.write(json.dumps(e) + "\n")
