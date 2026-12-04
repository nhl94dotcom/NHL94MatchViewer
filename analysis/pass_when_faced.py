"""Which pass, with the other person's skater ahead of you in the attacking zone? (both systems, --snes for the SNES; 2026-12-05, the user)

  python analysis/pass_when_faced.py OUT.jsonl FOLDER_OR_FILE ... [--snes]
  python analysis/pass_when_faced.py report OUT.jsonl [--fresh=TEXT,TEXT] [--who=FILE]

Every pass by a person's skater within 180 units (60 ft) of the goal line attacked.  ahead: the other person's skater within 80 units and within 50 degrees of straight at the net from the passer (or of his heading, when he moves).
Meant for: the teammate nearest the puck's line as it leaves (within 25 degrees), so picked-off passes count by where they were going.  to: by where that man stood at the release
  slot (within 45 of the middle, 110 of the goal line); else back (30 or more farther out than the passer); else down (30 or more nearer the goal line); else across (level, 60 or more sideways); else short; nobody (no teammate on the line).
past: the line goes within 25 degrees of the other person's skater (past him) or not.  gap: the nearest opponent to the lane.  man: how far he was.
Then: got there (completed or one-timed), and xG for less against in the next 15 game seconds.  What followed, not what each pass is worth from the same spot."""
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
    own, ctrl, per, role = np.array(m["owner"]), np.array(m["ctrl"]), np.array(m["period"]), m["role"]
    shots = [s for s in m["shotList"] if s["team"] in (0, 1) and s["f"] < N]
    xg = lambda s: 0 if s["result"] == "blocked" else s.get("xg") or 0
    ang = lambda a, b: math.degrees(math.acos(max(-1, min(1, float(a @ b) / max(1e-6, math.hypot(*a) * math.hypot(*b))))))
    out = []
    for p in m["passes"]:
        f, tm = p["f"] - 1, p["team"]
        if not p.get("human") or p["result"] == "pass shot" or f < 30 or f + 400 >= N:
            continue
        o = own[f] if own[f] >= 0 else own[f - 1]
        if o < 0 or o // 6 != tm or role[f * K + o] == "0":
            continue
        e = own_end(m, f, 1 - tm)
        if e is None:
            continue
        dep = lambda q: NET - e * q[1]
        d = dep(P[f])
        if not -20 < d < 180:
            continue
        v, g = (pos[f, o] - pos[f - 12, o]) / max(1e-3, t[f] - t[f - 12]), p["f"] + 5
        line = P[g, :2] - P[g - 4, :2]
        if math.hypot(*line) < 2:
            continue
        opp = [k for k in range((1 - tm) * 6, (1 - tm) * 6 + 6) if role[f * K + k] not in "x0"]
        hum = [k for k in opp if (ctrl[f] >> k) & 1]
        at, man, where = np.array([0 - P[f, 0], e * NET - P[f, 1]]), 150.0, None
        if hum:
            q = pos[f, hum[0]] - pos[f, o]
            man = math.hypot(*q)
            where = "ahead" if ang(at, q) < 50 or (math.hypot(*v) > 40 and ang(v, q) < 50) else "elsewhere"
        best = None
        for k in range(tm * 6, tm * 6 + 6):
            if k == o or role[f * K + k] in "x0":
                continue
            q = pos[f, k] - P[f, :2]
            L = math.hypot(*q)
            a = ang(q, line)
            if L > 15 and a < 25 and (best is None or a + L / 40 < best[0]):
                best = (a + L / 40, k, L)
        rec = dict(to="nobody", length=None, gap=None, open=None)
        if best:
            _, k, L = best
            r, u = pos[f, k], (pos[f, k] - P[f, :2]) / L
            n = np.array([-u[1], u[0]])
            gap = min([60.0] + [abs((pos[f, j] - P[f, :2]) @ n) for j in opp if 0.05 * L < (pos[f, j] - P[f, :2]) @ u < 1.02 * L])
            dr = dep(r)
            to = "slot" if abs(r[0]) < 45 and 0 < dr < 110 else "back" if dr > d + 30 else "down" if dr < d - 30 else "across" if abs(r[0] - P[f, 0]) >= 60 else "short"
            rec = dict(to=to, length=round(L), gap=round(gap), open=round(min([150.0] + [math.hypot(*(pos[f, j] - r)) for j in opp])), other_side=bool(r[0] * P[f, 0] < 0))
        net = [sum(xg(s) for s in shots if s["team"] == z and 0 <= t[s["f"]] - t[f] <= 6 and per[s["f"]] == per[f]) for z in (tm, 1 - tm)]
        out.append(dict(source=source, name=name, team=tm, where=where, man=round(man), past=bool(hum and ang(line, pos[f, hum[0]] - P[f, :2]) < 25), d=round(float(d)), x=round(abs(float(P[f, 0]))), ok=p["result"] in ("completed", "one-timer"), one=p["result"] == "one-timer",
                        xgf=round(net[0], 3), xga=round(net[1], 3), **rec))
    return out


def report(args):
    fresh = [x for a in args if a.startswith("--fresh=") for x in a[8:].split(",")]
    who = json.loads(Path(next(a[6:] for a in args if a.startswith("--who="))).read_text()) if any(a.startswith("--who=") for a in args) else {}
    E = [json.loads(x) for a in args if not a.startswith("--") for x in open(a)]
    for e in E:
        e["new"], e["who"] = any(x in e["source"] for x in fresh), (who.get(e["name"]) or [None, None])[e["team"]]
    rng, m = np.random.default_rng(0), lambda v: float(np.mean(v)) if len(v) else float("nan")

    def row(lab, z, n_all):
        if len(z) < 12:
            return print(f"  {lab:34}{len(z):5}")
        g = defaultdict(list)
        for e in z:
            g[e["name"]].append((e["ok"], e["xgf"] - e["xga"]))
        s, n = np.array([np.sum(v, 0) for v in g.values()], float), np.array([len(v) for v in g.values()])
        i = rng.integers(0, len(n), (1500, len(n)))
        lo, hi = np.percentile(s[i].sum(1) / n[i].sum(1)[:, None], [2.5, 97.5], axis=0)
        print(f"  {lab:34}{len(z):5} {100 * len(z) / n_all:3.0f}% | {100 * m([e['ok'] for e in z]):3.0f} ({100 * lo[0]:.0f}-{100 * hi[0]:.0f}) | {100 * m([e['one'] for e in z]):3.0f} | {m([e['xgf'] for e in z]):.3f} {m([e['xga'] for e in z]):.3f} {m([e['xgf'] - e['xga'] for e in z]):+.3f} ({lo[1]:+.3f} to {hi[1]:+.3f})")
    TO = ["slot", "down", "across", "short", "back", "nobody"]
    A = [e for e in E if e["where"] == "ahead" and e["man"] < 80]
    sets = [("ahead within 80, everyone", A), ("the same, fresh games", [e for e in A if e["new"]]), ("not ahead or farther, everyone", [e for e in E if not (e["where"] == "ahead" and e["man"] < 80)])]
    if who:
        sets += [("ahead within 80, the user", [e for e in A if e["who"] == "U"]), ("ahead within 80, everyone else", [e for e in A if e["who"] != "U"])]
    print("passes, share | got there % (95%) | one-timed % | xG for, against, net in 15 game s (95%)")
    for title, Z in sets:
        print(f"\n== the other person's skater {title}: {len(Z)} passes")
        row("all", Z, len(Z))
        for k in TO:
            row(f"to: {k}", [e for e in Z if e["to"] == k], len(Z))
        if "everyone" in title and title.startswith("ahead") and "else" not in title:
            for s in (True, False):
                row(f"to the slot, {'from the other side' if s else 'same side'}", [e for e in Z if e["to"] == "slot" and e["other_side"] == s], len(Z))
            for k in TO[:-1]:
                for s in (True, False):
                    row(f"{k}, {'past him' if s else 'away from him'}", [e for e in Z if e["to"] == k and e["past"] == s], len(Z))
            for a, b in ((0, 25), (25, 40), (40, 60), (60, 80)):
                row(f"he was {a}-{b} away", [e for e in Z if a <= e["man"] < b], len(Z))
            Y = [e for e in Z if e["to"] != "nobody"]
            for a, b in ((0, 8), (8, 15), (15, 25), (25, 61)):
                row(f"nearest opponent {a}-{b} off the lane", [e for e in Y if a <= e["gap"] < b], len(Z))
            for a, b in ((0, 60), (60, 100), (100, 150), (150, 500)):
                row(f"length {a}-{b}", [e for e in Y if a <= e["length"] < b], len(Z))
            for a, b in ((0, 25), (25, 45), (45, 70), (70, 151)):
                row(f"receiver's nearest opponent {a}-{b}", [e for e in Y if a <= e["open"] < b], len(Z))
            for a, b in ((-20, 60), (60, 120), (120, 180)):
                for k in TO:
                    row(f"passer {a}-{b} out, to: {k}", [e for e in Z if e["to"] == k and a <= e["d"] < b], len(Z))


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
