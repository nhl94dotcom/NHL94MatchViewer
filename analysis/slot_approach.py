"""Carrying into the slot: which way in, and what became of it (both systems, --snes for the SNES; 2026-12-04, the user: "I do struggle to carry in the slot. I'm afraid to get knocked over").

  python analysis/slot_approach.py OUT.jsonl FOLDER_OR_FILE ... [--snes]          a line per approach
  python analysis/slot_approach.py report OUT.jsonl [--who=FILE]
  python analysis/slot_approach.py strength OUT.jsonl ZONE.jsonl --who=FILE --ratings=FILE --person=U          his approaches by the opponent's rating (ZONE: zone_passing.py's output, for his time with the puck in the zone)

An approach: a person's carrier in the attacking zone, outside the slot (within 45 units of the middle and 100 of the goal line; 3 units a foot), with it 0.25 s or more, whose speed (40 a second or more) puts him in
the slot within 0.5 s (real).  Judged from that moment, so those knocked over before they get there count too.  One per 1.5 s.
way: his heading against straight at the goal line: straight (under 30 degrees), diagonal (30-60), across (60-110), from low (over 110: out from the goal line).  lane: from the top, or from the side (45 or more off the middle).
man: the opponent the other person controls: how far, and ahead (under 50 degrees off the heading), beside or behind; cpu: the nearest other skater, the same.
end: what his carry came to, at most 2.5 s on: shot, pass, knocked down (a check landed on him), lost (poked, bumped or anything else), kept.  net: xG for less against in the next 15 game seconds."""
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

B36 = "0123456789abcdefghijklmnopqrstuvwxyz"


def events(m, source, name):
    t = np.array(m["t"], float) / 1000
    N = len(t)
    pos = np.array(m["pos"], float).reshape(N, K, 2)
    own, ctrl, clock, per, role = np.array(m["owner"]), np.array(m["ctrl"]), np.array(m["clock"]), np.array(m["period"]), m["role"]
    live = np.zeros(N, bool)
    live[33:-33] = (clock[66:] != clock[:-66]) & (per[66:] == per[:-66])
    shots = [s for s in m["shotList"] if s["team"] in (0, 1) and s["f"] < N]
    xg = lambda s: 0 if s["result"] == "blocked" else s.get("xg") or 0
    out, last = [], -9.0
    for f in range(40, N - 160):
        o = own[f]
        if o < 0 or not live[f] or t[f] - last < 1.5 or not (ctrl[f] >> o) & 1 or role[f * K + o] in "0x" or (own[f - 15:f] != o).any():
            continue
        tm = o // 6
        e = own_end(m, f, 1 - tm)
        if e is None:
            continue
        x, d = pos[f, o, 0], NET * 1.0 - e * pos[f, o, 1]
        if not 0 < d < 180 or (abs(x) < 45 and d < 100):
            continue
        v = (pos[f, o] - pos[f - 12, o]) / max(1e-3, t[f] - t[f - 12])
        sp = math.hypot(*v)
        if sp < 40:
            continue
        x1, d1 = x + 0.5 * v[0], d - 0.5 * e * v[1]
        if abs(x1) >= 45 or not 8 < d1 < 100:
            continue
        last = t[f]
        ang = math.degrees(math.acos(max(-1, min(1, e * v[1] / sp))))

        def man(ks):
            b = (150.0, None)
            for k in ks:
                q = pos[f, k] - pos[f, o]
                L = math.hypot(*q)
                if L < b[0]:
                    a = math.degrees(math.acos(max(-1, min(1, float(v @ q) / max(1e-6, sp * L)))))
                    b = (L, "ahead" if a < 50 else "behind" if a > 130 else "beside")
            return round(b[0]), b[1]
        opp = [k for k in range((1 - tm) * 6, (1 - tm) * 6 + 6) if role[f * K + k] not in "x0"]
        hum = [k for k in opp if (ctrl[f] >> k) & 1]
        g, reached = f, False
        while g < N - 2 and t[g] - t[f] < 2.5 and own[g] == o and live[g]:
            g += 1
            reached |= abs(pos[g, o, 0]) < 45 and 0 < NET - e * pos[g, o, 1] < 100
        who = B36.find(m["roster"][f * K + o])
        shot = next((s for s in shots if s["team"] == tm and abs(s["f"] - g) <= 4), None)
        if own[g] == o:
            end = "kept" if live[g] else "whistle"
        elif shot:
            end = "shot"
        elif any(p["team"] == tm and abs(p["f"] - g) <= 3 for p in m["passes"]):
            end = "pass"
        elif any(h["team"] == 1 - tm and h["on"] == who and -6 <= h["f"] - g <= 40 for h in m["hits"]):
            end = "knocked down"
        else:
            end = "lost"
        if end == "whistle":
            continue
        net = [sum(xg(s) for s in shots if s["team"] == z and 0 <= t[s["f"]] - t[f] <= 6 and per[s["f"]] == per[f]) for z in (tm, 1 - tm)]
        h, c = man(hum), man([k for k in opp if k not in hum])
        out.append(dict(source=source, name=name, team=int(tm), way="straight" if ang < 30 else "diagonal" if ang < 60 else "across" if ang < 110 else "from low", lane="side" if abs(x) >= 45 else "top", d=round(d), x=round(abs(x)), speed=round(sp),
                        man=h[0], man_at=h[1], cpu=c[0], cpu_at=c[1], end=end, reached=bool(reached), sec=round(float(t[g] - t[f]), 2), xg=round(xg(shot), 3) if end == "shot" else 0, goal=bool(end == "shot" and shot["result"] == "goal"),
                        xgf=round(net[0], 3), xga=round(net[1], 3)))
    return out


def report(args):
    who = json.loads(Path(next(a[6:] for a in args if a.startswith("--who="))).read_text()) if any(a.startswith("--who=") for a in args) else {}
    E = [json.loads(x) for a in args if not a.startswith("--") for x in open(a)]
    for e in E:
        e["who"] = (who.get(e["name"]) or [None, None])[e["team"]]
        e["bad"] = e["end"] in ("knocked down", "lost")
    m = lambda v: float(np.mean(v)) if len(v) else float("nan")
    rng = np.random.default_rng(0)

    def row(label, z):
        if len(z) < 12:
            return print(f"  {label:34}{len(z):5}")
        G = {}
        for e in z:
            G.setdefault(e["name"], []).append((e["bad"], e["xgf"] - e["xga"]))
        A = [np.array(g, float) for g in G.values()]
        n, s = np.array([len(a) for a in A]), np.array([a.sum(0) for a in A])
        i = rng.integers(0, len(A), (1000, len(A)))
        lo, hi = np.percentile(s[i].sum(1) / n[i].sum(1)[:, None], [2.5, 97.5], axis=0)
        pc = lambda k: f"{100 * m([e['end'] == k for e in z]):3.0f}"
        print(f"  {label:34}{len(z):5} | " + " ".join(pc(k) for k in ("knocked down", "lost", "pass", "shot", "kept")) + f" | {100 * m([e['bad'] for e in z]):3.0f} ({100 * lo[0]:.0f}-{100 * hi[0]:.0f}) | {m([e['xg'] for e in z if e['end'] == 'shot']):.2f} "
              f"{100 * m([e['goal'] for e in z]):3.0f} | {m([e['xgf'] - e['xga'] for e in z]):+.3f} ({lo[1]:+.3f} to {hi[1]:+.3f})")
    WAY = ["straight", "diagonal", "across", "from low"]
    near = lambda e: "man within 40" if e["man"] < 40 else "man 40-80" if e["man"] < 80 else "man 80+"
    for title, Z in [("everyone", E)] + ([("the user", [e for e in E if e["who"] == "U"]), ("everyone else", [e for e in E if e["who"] != "U"])] if who else []):
        print(f"\n== {title}: {len(Z)} approaches, {len({e['name'] for e in Z})} games.  times | knocked down, lost, pass, shot, kept (%) | puck gone (95%) | xG of the shots, goals per 100 approaches | net xG, 15 game s (95%)")
        row("all", Z)
        for w in WAY:
            row(w, [e for e in Z if e["way"] == w])
        for ln in ("top", "side"):
            for w in WAY:
                row(f"from the {ln}, {w}", [e for e in Z if e["way"] == w and e["lane"] == ln])
        for a, b in ((40, 70), (70, 90), (90, 110), (110, 300)):
            row(f"speed {a}-{b}", [e for e in Z if a <= e["speed"] < b])
        for n in ("man within 40", "man 40-80", "man 80+"):
            row(n, [e for e in Z if near(e) == n])
        for at in ("ahead", "beside", "behind"):
            row(f"man within 80, {at}", [e for e in Z if e["man"] < 80 and e["man_at"] == at])
        for at in ("ahead", "beside", "behind"):
            row(f"computer's man within 40, {at}", [e for e in Z if e["cpu"] < 40 and e["cpu_at"] == at])
        for w in WAY:
            for at in ("ahead", "beside", "behind"):
                row(f"{w}, man within 80 {at}", [e for e in Z if e["way"] == w and e["man"] < 80 and e["man_at"] == at])
            row(f"{w}, man 80+", [e for e in Z if e["way"] == w and e["man"] >= 80])
        for a, b in ((0, 0.4), (0.4, 0.8), (0.8, 1.4), (1.4, 3)):
            row(f"carry went on {a}-{b} s", [e for e in Z if a <= e["sec"] < b])


def strength(args):
    opt = lambda n: next(a[len(n) + 3:] for a in args if a.startswith(f"--{n}="))
    who, rate, person = json.loads(Path(opt("who")).read_text()), json.loads(Path(opt("ratings")).read_text()), opt("person")
    A, Z = [[json.loads(x) for x in open(a)] for a in args if not a.startswith("--")]
    mine = lambda e: (who.get(e["name"]) or [None, None])[e["team"]] == person and rate.get(e["name"]) and rate[e["name"]][1 - e["team"]]
    G = {}
    for i, q in enumerate((A, Z)):
        for e in q:
            if mine(e):
                G.setdefault(e["name"], (rate[e["name"]][1 - e["team"]], [], []))[1 + i].append(e)
    g = [v for v in G.values() if v[1] and v[2]]
    m, rng = lambda v: float(np.mean(v)) if len(v) else float("nan"), np.random.default_rng(0)
    M = {"time with the puck in the zone, real minutes": lambda a, z: sum(e["sec"] for e in z) / 60, "approaches a minute of it": lambda a, z: 60 * len(a) / sum(e["sec"] for e in z), "approaches a game": lambda a, z: len(a), "reached the slot": lambda a, z: m([e["reached"] for e in a]),
         "knocked down or lost it": lambda a, z: m([e["end"] in ("knocked down", "lost") for e in a]), "passed": lambda a, z: m([e["end"] == "pass" for e in a]), "shot": lambda a, z: m([e["end"] == "shot" for e in a]), "net xG an approach": lambda a, z: m([e["xgf"] - e["xga"] for e in a]),
         "their man within 80 and ahead": lambda a, z: m([e["man"] < 80 and e["man_at"] == "ahead" for e in a]), "passes a spell in the zone": lambda a, z: m([e["n"] for e in z]), "xG a spell": lambda a, z: m([e["xg"] for e in z])}
    rk = lambda v: np.argsort(np.argsort(v)).astype(float)
    r = np.array([x[0] for x in g])
    opp = sorted(set(r))
    cut = [(0, 72), (72, 100)]
    print(f"{person}: {len(g)} games against {len(opp)} rated opponents ({', '.join(f'{x:.0f}: {(r == x).sum()}' for x in opp)})\nmean a game: " + ", ".join(f"rated {a}-{b} ({((r >= a) & (r < b)).sum()})" for a, b in cut) + " | stronger less weaker (95%, whole opponents drawn) | rank correlation over opponents")
    for k, f in M.items():
        v = np.array([f(x[1], x[2]) for x in g])
        lo, hi = [v[(r >= a) & (r < b)] for a, b in cut]
        d = []
        for _ in range(2000):
            p = rng.choice(opp, len(opp))
            a, b = [v[r == x] for x in p if x < 72], [v[r == x] for x in p if x >= 72]
            if a and b:
                d.append(np.concatenate(b).mean() - np.concatenate(a).mean())
        print(f"  {k:44}{lo.mean():7.3f} {hi.mean():7.3f} | {hi.mean() - lo.mean():+.3f} ({np.percentile(d, 2.5):+.3f} to {np.percentile(d, 97.5):+.3f}) | {np.corrcoef(rk(np.array(opp)), rk(np.array([v[r == x].mean() for x in opp])))[0, 1]:+.2f}")


if __name__ == "__main__":
    system = "snes" if "--snes" in sys.argv else "genesis"
    sys.argv = [a for a in sys.argv if a != "--snes"]
    if sys.argv[1] == "report":
        report(sys.argv[2:])
    elif sys.argv[1] == "strength":
        strength(sys.argv[2:])
    else:
        with open(sys.argv[1], "w") as fh:
            for f in files(sys.argv[2:]):
                if use(f, system):
                    m = json.loads(load_js_object(f))
                    if m.get("system", "genesis") == system:
                        for e in events(m, f.parent.parent.name, f.stem):
                            fh.write(json.dumps(e) + "\n")
