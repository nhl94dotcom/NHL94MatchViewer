"""Two follow-ups to skill_traits.py (both systems, --snes for the SNES; 2026-12-04): what came before a shot with the goalie off his line, and what a carrier did as a defender closed in.

  python analysis/skill_moves.py OUT.jsonl FOLDER_OR_FILE ... [--snes]          events, a line each
  python analysis/skill_moves.py report OUT.jsonl [--fresh=TEXT,TEXT] [--who=FILE]

shot: how the shooter came by the puck (SNES: a deke, the converter's `move`, whatever came before it; one-timed; a pass, shot within 0.6 s (real); a pass, later; his own carry), how far the puck went sideways in the 1.5 s (real) before, whether it crossed the
  middle, how far out, his nearest opponent, the goalie off the line (gOff), a person in net, xG, goal.  Penalty shots and the clock's last 5 seconds of a period are left out.
press: an opponent comes within 30 units (10 ft) of a person's carrier who had nobody within 30 for 0.3 s: where he came from (ahead, beside or behind, by the way the carrier skates), and what the
  carrier did in the next 0.4 s (real): passed, shot, lost it; or, still with it then, had turned 45 degrees or more, kept straight on or stood. Then: did his team have the puck 2 s later, and xG for less
  against in the 15 game seconds after (both from the 0.4 s mark for those who still had it). What followed, not what each choice is worth from the same spot."""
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
    xg = lambda s: 0 if s["result"] == "blocked" else s.get("xg") or 0
    near = lambda f, tm, x, y: min([(math.hypot(pos[f, k, 0] - x, pos[f, k, 1] - y), k) for k in range(tm * 6, tm * 6 + 6) if role[f * K + k] not in "x0"] or [(150.0, -1)])
    out = []
    for s in shots:
        f, tm = s["f"], s["team"]
        e = own_end(m, f, 1 - tm)
        if e is None or not live[f] or clock[f] < 5 or s.get("gOff") is None or s["result"] == "blocked":
            continue
        o, g = own[max(0, f - 2)], f - 2
        while g > 0 and own[g] == o and f - g < 600:
            g -= 1
        held = t[f] - t[g]
        passed = any(p["team"] == tm and p["result"] in ("completed", "one-timer") and g - 130 < p["f"] <= g + 2 for p in m["passes"])
        how = "deke" if m.get("system") == "snes" and s.get("move") == "deke" else "one-timer" if s["kind"] == "one-timer" else "pass, within 0.6 s" if passed and held < 0.6 else "pass, later" if passed else "his own carry"
        a = int(np.searchsorted(t, t[f] - 1.5))
        w = P[a:f + 1, 0]
        out.append(dict(ev="shot", source=source, name=name, team=tm, how=how, held=round(float(held), 2), side=round(float(np.ptp(w))), cross=bool(w.min() < -12 and w.max() > 12), out=round(abs(NET * e - s["y"])), wide=round(abs(s["x"])),
                        opp=round(min(100, near(f, 1 - tm, s["x"], s["y"])[0])), goff=s["gOff"], person=s.get("gctl") not in ("cpu", None), xg=round(xg(s), 3), goal=s["result"] == "goal"))
    for tm in (0, 1):
        f, last = 40, -999
        while f < N - 130:
            o = own[f]
            if not live[f] or o < 0 or o // 6 != tm or not (ctrl[f] >> o) & 1 or role[f * K + o] == "0" or (own[f - 18:f] != o).any():
                f += 1
                continue
            d, k = near(f, 1 - tm, *pos[f, o])
            if d >= 30 or f - last < 60 or any(near(g, 1 - tm, *pos[g, o])[0] < 30 for g in (f - 1, f - 6, f - 12, f - 18)):
                f += 1
                continue
            last = f
            e = own_end(m, f, 1 - tm)
            v = pos[f, o] - pos[f - 12, o]
            q = pos[f, k] - pos[f, o]
            sp = math.hypot(*v)
            ang = math.degrees(math.acos(max(-1, min(1, float(v @ q) / max(1e-6, sp * math.hypot(*q)))))) if sp > 3 else 90
            g, act = f, None
            while act is None and g < N - 2 and t[g] - t[f] < 1.2:
                g += 1
                if own[g] != o:
                    act = "pass" if any(p["team"] == tm and abs(p["f"] - g) <= 3 for p in m["passes"]) else "shot" if any(s["team"] == tm and abs(s["f"] - g) <= 4 for s in shots) else "knocked off"
                elif not live[g]:
                    act = "whistle"
            end = act
            L = int(np.searchsorted(t, t[f] + 0.4))                      # judged from 0.4 s on: a man must keep the puck a moment to turn at all, so whoever lost it sooner is apart
            if g <= L:
                act = {"pass": "pass inside 0.4 s", "shot": "shot inside 0.4 s", "knocked off": "lost it inside 0.4 s"}.get(act, act)
            elif act != "whistle":
                u = pos[L, o] - pos[L - 12, o]
                h = abs((math.degrees(math.atan2(u[1], u[0]) - math.atan2(v[1], v[0])) + 180) % 360 - 180) if math.hypot(*u) > 3 and sp > 3 else None
                act = "still had it: stood" if h is None else "still had it: turned 45+" if h >= 45 else "still had it: straight"
            if act != "whistle" and e is not None:
                b0 = f if g <= L else L
                h = int(min(N - 1, np.searchsorted(t, t[b0] + 2)))
                c = h
                while c > f and own[c] < 0:
                    c -= 1
                net = [sum(xg(s) for s in shots if s["team"] == z and 0 <= t[s["f"]] - t[b0] <= 6 and per[s["f"]] == per[f]) for z in (tm, 1 - tm)]
                y = abs(NET * e - pos[f, o, 1])
                out.append(dict(ev="press", source=source, name=name, team=tm, act=act, end=end or "kept", from_="ahead" if ang < 50 else "behind" if ang > 130 else "beside", zone="att" if y < 180 else "own" if y > 356 else "neu",
                                kept=bool(own[c] // 6 == tm) if own[c] >= 0 else False, xgf=round(net[0], 3), xga=round(net[1], 3), slow=sp / 0.2 < 60))
            f += 1
    return out


def report(args):
    fresh = [x for a in args if a.startswith("--fresh=") for x in a[8:].split(",")]
    who = json.loads(Path(next(a[6:] for a in args if a.startswith("--who="))).read_text()) if any(a.startswith("--who=") for a in args) else {}
    E = [json.loads(x) for a in args if not a.startswith("--") for x in open(a)]
    for e in E:
        e["new"], e["who"] = any(x in e["source"] for x in fresh), (who.get(e["name"]) or [None, None])[e["team"]]
    S, Q = [e for e in E if e["ev"] == "shot"], [e for e in E if e["ev"] == "press"]
    m = lambda v: float(np.mean(v)) if len(v) else float("nan")

    def shots(label, f, keys, rows=S):
        print(f"\n{label}:  shots, share of all | goalie off the line, mean; 10 or more | xG | scored || the same in the fresh games")
        for k in keys:
            c = []
            for new in (False, True):
                a = [e for e in rows if e["new"] == new]
                z = [e for e in a if f(e) == k]
                c.append(f"{len(z):5} {100 * len(z) / max(1, len(a)):4.0f}% | {m([e['goff'] for e in z]):5.1f} {100 * m([e['goff'] >= 10 for e in z]):4.0f}% | {m([e['xg'] for e in z]):.2f} | {100 * m([e['goal'] for e in z]):3.0f}%")
            print(f"  {str(k):28}" + "  ||  ".join(c))
    B = lambda e, k, ed: next((f"{a}-{b}" for a, b in zip(ed, ed[1:]) if a <= e[k] < b), "more")
    bands = lambda ed: [f"{a}-{b}" for a, b in zip(ed, ed[1:])]
    HOW = (["deke"] if any(e.get("how") == "deke" for e in S) else []) + ["one-timer", "pass, within 0.6 s", "pass, later", "his own carry"]
    shots("how he came by it", lambda e: e["how"], HOW)
    ed = [0, 25, 50, 80, 120, 400]
    shots("the puck's sideways travel in the 1.5 s before (units, 3 a foot)", lambda e: B(e, "side", ed), bands(ed))
    shots("the puck crossed the middle in the 1.5 s before", lambda e: e["cross"], [True, False])
    ed2 = [0, 50, 80, 110, 160, 400]
    shots("out from the goal line", lambda e: B(e, "out", ed2), bands(ed2))
    shots("within 110 out: how, and crossed the middle", lambda e: (e["how"], e["cross"]), [(h, c) for h in HOW for c in (True, False)], [e for e in S if e["out"] < 110])
    shots("within 110 out, his own carry: seconds he had it", lambda e: B(e, "held", [0, 1, 2, 3, 5, 30]), bands([0, 1, 2, 3, 5, 30]), [e for e in S if e["out"] < 110 and e["how"] == "his own carry"])
    shots("a person in net", lambda e: e["person"], [True, False])
    for new in (False, True):
        a = [e for e in S if e["new"] == new]
        X = np.array([[1, e["how"] == "one-timer", e["how"] == "pass, within 0.6 s", e["how"] == "pass, later", e["cross"], min(e["side"], 150) / 50, min(e["out"], 250) / 50, min(e["wide"], 120) / 50, e["person"], min(e["opp"], 60) / 30] for e in a], float)
        y = np.array([min(e["goff"], 40) for e in a])
        w = np.linalg.lstsq(X, y, rcond=None)[0]
        se = np.sqrt(np.diag(np.linalg.inv(X.T @ X)) * ((y - X @ w) ** 2).sum() / (len(y) - 10))
        print(f"goalie off the line, all at once ({'fresh' if new else 'library'}):", ", ".join(f"{n} {c:+.1f}+-{s:.1f}" for n, c, s in zip(("-", "one-timer", "quick after a pass", "later after a pass", "crossed", "sideways per 50", "out per 50", "wide per 50", "person", "open per 30"), w, se) if n != "-"))

    def press(label, f, keys, rows=Q):
        print(f"\n{label}:  times, share | his team has it 2 s later | xG for, against, net (15 game s) || fresh")
        for k in keys:
            c = []
            for new in (False, True):
                a = [e for e in rows if e["new"] == new]
                z = [e for e in a if f(e) == k]
                net = [e["xgf"] - e["xga"] for e in z]
                c.append(f"{len(z):5} {100 * len(z) / max(1, len(a)):4.0f}% | {100 * m([e['kept'] for e in z]):4.0f}% | {m([e['xgf'] for e in z]):.3f} {m([e['xga'] for e in z]):.3f} {m(net):+.3f}+-{np.std(net) / max(1, len(net)) ** .5:.3f}")
            print(f"  {str(k):22}" + "  ||  ".join(c))
    ACT = ["pass inside 0.4 s", "shot inside 0.4 s", "lost it inside 0.4 s", "still had it: turned 45+", "still had it: straight", "still had it: stood"]
    press("a defender closes in: what he did", lambda e: e["act"], ACT)
    for z in ("own", "neu", "att"):
        press(f"... {z} zone", lambda e: e["act"], ACT, [e for e in Q if e["zone"] == z])
    for z in ("ahead", "beside", "behind"):
        press(f"... the defender from {z}", lambda e: e["act"], ACT, [e for e in Q if e["from_"] == z])
    print("\nby person:  shots | (SNES: deke /) one-timer / quick / later / own carry | crossed | goalie 10+ off | within 110 out | scored || pressed | passed, shot, lost it inside 0.4 s / turned, straight, stood | has it 2 s later: all, after a pass, turned, straight | net xG")
    W = defaultdict(lambda: ([], []))
    for e in E:
        if e["who"]:
            W[e["who"]][e["ev"] == "press"].append(e)
    pc = lambda v: f"{100 * m(v):3.0f}"
    for w, (a, b) in W.items():
        if len({e["name"] for e in b}) < 3:
            continue
        print(f"  {w:7}{len(a):4} | " + " ".join(pc([e["how"] == h for e in a]) for h in HOW) + f" | {pc([e['cross'] for e in a])} | {pc([e['goff'] >= 10 for e in a])} | {pc([e['out'] < 110 for e in a])} | {pc([e['goal'] for e in a])} || {len(b):4} | "
              + " ".join(pc([e["act"] == h for e in b]) for h in ACT) + f" | {pc([e['kept'] for e in b])} " + " ".join(pc([e["kept"] for e in b if e["act"] == h]) for h in (ACT[0], ACT[3], ACT[4])) + f" | {m([e['xgf'] - e['xga'] for e in b]):+.3f}")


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
