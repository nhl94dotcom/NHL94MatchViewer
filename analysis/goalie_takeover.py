"""Does taking the goalie over help? (both systems, --snes for the SNES; 2026-12-04, the user)

  python analysis/goalie_takeover.py OUT.jsonl FOLDER_OR_FILE ... [--snes]          a line per moment (ev "m") and per shot (ev "s")
  python analysis/goalie_takeover.py report OUT.jsonl [--who=FILE]

Moments: every 0.4 s (real) the attackers' skater has the puck within 180 units of the goal line the defending person guards.  in: that person has the goalie now.  take: he hasn't, and takes him in the next 0.4 s.
What followed: goals and xG against in the next 2.5 s (real), and net in 15 game seconds.  Compared with what a model expects from the same picture without him in net: it is fitted on the moments he stayed out (where the
puck, the carrier, his nearest opponents, the person's own skater, the open attackers and the goalie are), each game predicted from the other games.  It can't see what he saw coming, so part of any excess is that people take him when it looks bad.
Shots: goals against what a goalie-blind model (place, kind, deke, sideways travel, pressure, rebound; fitted on the shots at a computer's goalie, again across games) expects, by who had the goalie at the release and for how long."""
import json
import math
import sys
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
    xg = lambda s: 0 if s["result"] == "blocked" else s.get("xg") or 0
    inn = np.zeros((N, 2), bool)                          # the person of each team has his goalie
    gk = np.full((N, 2), -1)
    for f in range(N):
        for k in range(K):
            if role[f * K + k] == "0":
                gk[f, k // 6] = k
                inn[f, k // 6] = (ctrl[f] >> k) & 1
    out = []

    def held(f, d):
        g = f
        while g > 0 and inn[g, d] and t[f] - t[g] < 20:
            g -= 1
        return float(t[f] - t[g])
    nxt = 0.0
    for f in range(40, N - 260):
        o = own[f]
        if t[f] < nxt or o < 0 or not live[f] or role[f * K + o] in "0x":
            continue
        tm, d = int(o // 6), int(1 - o // 6)
        e, g = own_end(m, f, d), gk[f, d]
        mine = [k for k in range(d * 6, d * 6 + 6) if role[f * K + k] not in "0x"]
        me = [k for k in mine if (ctrl[f] >> k) & 1]
        if e is None or g < 0 or not (me or inn[f, d]):
            continue
        rel = lambda k: np.array([pos[f, k, 0], NET - e * pos[f, k, 1]])
        c = rel(o)
        if not -20 < c[1] < 180:
            continue
        nxt = t[f] + 0.4
        v = (pos[f, o] - pos[f - 12, o]) / max(1e-3, t[f] - t[f - 12])
        if c[0] < 0:
            v = v * (-1, 1)
        sgn = 1 if c[0] >= 0 else -1
        dist = lambda k: float(math.hypot(*(rel(k) - c)))
        ng = np.hypot(c[0], c[1])
        cpu = sorted(dist(k) for k in mine if k not in me)
        mates = [k for k in range(tm * 6, tm * 6 + 6) if k != o and role[f * K + k] not in "0x"]
        opn = [min([150.0] + [float(math.hypot(*(rel(k) - rel(j)))) for j in mine]) for k in mates if np.hypot(*rel(k)) < 130]
        a, b = int(np.searchsorted(t, t[f] + 0.4)), int(np.searchsorted(t, t[f] + 2.5))
        sh = [s for s in shots if s["team"] == tm and f <= s["f"] and t[s["f"]] - t[f] <= 2.5 and per[s["f"]] == per[f]]
        long_ = [sum(xg(s) for s in shots if s["team"] == z and 0 <= t[s["f"]] - t[f] <= 6 and per[s["f"]] == per[f]) for z in (tm, d)]
        G = rel(g)
        out.append(dict(ev="m", source=source, name=name, team=d, **{"in": bool(inn[f, d])}, take=bool(not inn[f, d] and inn[f:a, d].any()), held=round(held(f, d), 2) if inn[f, d] else 0,
                        z=[round(float(x), 2) for x in (c[0] * sgn, c[1], v[0], -e * v[1], min([150.0] + [dist(k) for k in me]), cpu[0] if cpu else 150, cpu[1] if len(cpu) > 1 else 150, sum(np.hypot(*rel(k)) < ng - 5 for k in mine),
                                                           max(opn, default=0), len(opn), G[0] * sgn, G[1], min(3, t[f] - t[max(0, f - 180)]) if (own[max(0, f - 180):f] == o).all() else 0)],
                        gone=bool((~inn[f:b, d]).all()), goal=sum(s["result"] == "goal" for s in sh), xg=round(sum(xg(s) for s in sh), 3), shots=len(sh), net=round(long_[1] - long_[0], 3)))
    for s in shots:
        f, tm = s["f"], s["team"]
        d = 1 - tm
        e = own_end(m, f, d)
        if e is None or f < 40 or not live[f] or s["result"] == "blocked" or gk[f, d] < 0 or s.get("gOff") is None:
            continue
        a = int(np.searchsorted(t, t[f] - 1.0))
        w = P[a:f + 1, 0]
        sgn = 1 if s["x"] >= 0 else -1
        near = min([100.0] + [math.hypot(pos[f, k, 0] - s["x"], pos[f, k, 1] - s["y"]) for k in range(d * 6, d * 6 + 6) if role[f * K + k] not in "0x"])
        h = bool(inn[max(0, f - 1), d])
        out.append(dict(ev="s", source=source, name=name, team=d, **{"in": h}, held=round(held(f - 1, d), 2) if h else 0, gtake="gTake" in s, goal=int(s["result"] == "goal"), xg=round(xg(s), 3), goff=s["gOff"], kind=s["kind"],
                        deke=s.get("move") == "deke", z=[abs(s["x"]), NET - e * s["y"], s["kind"] == "one-timer", s.get("move") == "deke", float(np.ptp(w)), sgn * float(w[0]), near, bool(s.get("rebound")), min(s.get("speed") or 0, 30000) / 1000]))
    return json.loads(json.dumps(out, default=float))


def report(args):
    who = json.loads(Path(next(a[6:] for a in args if a.startswith("--who="))).read_text()) if any(a.startswith("--who=") for a in args) else {}
    E = [json.loads(x) for a in args if not a.startswith("--") for x in open(a)]
    for e in E:
        e["who"] = (who.get(e["name"]) or [None, None])[e["team"]]
    rng = np.random.default_rng(0)

    def smooth(X, y, Xn, lam):
        """Ridge on the inputs, their squares and 300 random cosines of them (a smooth surface, near a Gaussian kernel's)."""
        mu, sd = X.mean(0), X.std(0) + 1e-9
        r = np.random.default_rng(1)
        W, b = r.normal(0, 0.35, (X.shape[1], 300)), r.uniform(0, 2 * np.pi, 300)

        def phi(A):
            A = np.clip((A - mu) / sd, -4, 4)
            return np.c_[A, A ** 2, np.cos(A @ W + b) * 0.6]
        F = phi(X)
        fm = F.mean(0)
        w = np.linalg.solve((F - fm).T @ (F - fm) + lam * np.eye(F.shape[1]), (F - fm).T @ (y - y.mean()))
        return y.mean() + (phi(Xn) - fm) @ w

    def expect(Z, fit, key, lam, folds=6):
        """What the model expects of every row of Z, fitted on the rows `fit` allows, each game predicted from others."""
        X, y = np.array([e["z"] for e in Z], float), np.array([e[key] for e in Z], float)
        names = sorted({e["name"] for e in Z})
        rng.shuffle(names)
        fo, p, ok = {n: i % folds for i, n in enumerate(names)}, np.zeros(len(Z)), np.array([fit(e) for e in Z])
        F = np.array([fo[e["name"]] for e in Z])
        for k in range(folds):
            tr = ok & (F != k)
            p[F == k] = smooth(X[tr], y[tr], X[F == k], lam)
        r2 = 1 - ((y - p)[ok] ** 2).sum() / ((y - y[ok].mean())[ok] ** 2).sum()
        print(f"model of {key}: {ok.sum()} rows, explains {100 * r2:.1f}% of the spread in games it wasn't fitted on")
        return p

    def row(label, z, cols):
        if len(z) < 20:
            return print(f"  {label:38}{len(z):6}")
        G = {}
        for i, e in enumerate(z):
            G.setdefault(e["name"], []).append(i)
        g = [np.array(x) for x in G.values()]
        n = np.array([len(x) for x in g])
        pick = rng.integers(0, len(g), (1000, len(g)))
        o = []
        for a, b in cols:
            A, B = np.array([e[a] for e in z], float), np.array([e[b] for e in z], float)
            D = np.array([(A - B)[x].sum() for x in g])
            lo, hi = np.percentile(D[pick].sum(1) / n[pick].sum(1), [2.5, 97.5])
            o.append(f"{A.mean():+.3f} expected {B.mean():+.3f}, {A.mean() - B.mean():+.3f} ({lo:+.3f} to {hi:+.3f})")
        print(f"  {label:38}{len(z):6} | " + " | ".join(o))
    M, S = [e for e in E if e["ev"] == "m"], [e for e in E if e["ev"] == "s"]
    for k in ("goal", "xg", "net"):
        for e, p in zip(M, expect(M, lambda e: not e["in"] and not e["take"], k, 1500)):
            e["e_" + k] = p
    for e, p in zip(S, expect(S, lambda e: not e["in"], "goal", 60)):
        e["e_goal"] = p
    C = [("goal", "e_goal"), ("xg", "e_xg"), ("net", "e_net")]
    groups = [("everyone", lambda e: True)] + ([("the user", lambda e: e["who"] == "U"), ("everyone else", lambda e: e["who"] != "U")] if who else [])
    for title, w in groups:
        Z, Q = [e for e in M if w(e)], [e for e in S if w(e)]
        print(f"\n== {title}: {len(Z)} moments, {len(Q)} shots against.  In net at {100 * np.mean([e['in'] for e in Z]):.0f}% of the moments, {100 * np.mean([e['in'] for e in Q]):.0f}% of the shots")
        print("moments: goals against in 2.5 s, xG against in 2.5 s, net xG in 15 game s; each against what is expected with him out of the net")
        row("out, and stays out 0.4 s", [e for e in Z if not e["in"] and not e["take"]], C)
        row("takes the goalie in the next 0.4 s", [e for e in Z if e["take"]], C)
        for a, b in ((0, 40), (40, 70), (70, 110), (110, 180)):
            row(f"... puck {a}-{b} out", [e for e in Z if e["take"] and a <= e["z"][1] < b], C)
        for a, b in ((0, 30), (30, 60), (60, 151)):
            row(f"... his skater {a}-{b} from the carrier", [e for e in Z if e["take"] and a <= e["z"][4] < b], C)
        row("in net", [e for e in Z if e["in"]], C)
        for a, b in ((0, 0.5), (0.5, 1.0), (1.0, 2.0), (2.0, 99)):
            row(f"... for {a}-{b} s", [e for e in Z if e["in"] and a <= e["held"] < b], C)
        print("shots: goals against what the place and kind of shot make likely against a computer's goalie")
        row("computer's goalie at the release", [e for e in Q if not e["in"]], C[:1])
        row("the person's", [e for e in Q if e["in"]], C[:1])
        for a, b in ((0, 0.25), (0.25, 0.5), (0.5, 1.0), (1.0, 2.0), (2.0, 99)):
            row(f"... had him {a}-{b} s", [e for e in Q if e["in"] and a <= e["held"] < b], C[:1])
        for lab, f in (("one-timer", lambda e: e["kind"] == "one-timer"), ("deke", lambda e: e["deke"]), ("other", lambda e: e["kind"] != "one-timer" and not e["deke"])):
            row(f"{lab}: computer's goalie", [e for e in Q if f(e) and not e["in"]], C[:1])
            row(f"{lab}: the person's", [e for e in Q if f(e) and e["in"]], C[:1])
            for a, b in ((0, 0.4), (0.4, 99)):
                row(f"{lab}: ... had him {a}-{b} s", [e for e in Q if f(e) and e["in"] and a <= e["held"] < b], C[:1])
            for h in (False, True):
                z = [e for e in Q if f(e) and e["in"] == h]
                if z:
                    g = [e["goff"] for e in z]
                    print(f"      {'person' if h else 'computer'}: off the line {np.mean(g):.1f} units at the release, 10 or more {100 * np.mean([x >= 10 for x in g]):.0f}%; scored {100 * np.mean([e['goal'] for e in z]):.0f}%, the xG model (which sees the goalie) {100 * np.mean([e['xg'] for e in z]):.0f}%")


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
