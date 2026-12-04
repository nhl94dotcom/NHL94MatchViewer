"""How SNES dekes get set up: the second before, not the release (snes_deke_study.py has that).  2026-12-05, the user.

  python analysis/snes_deke_setup.py WHO.json FOLDER_OR_FILE ...          WHO.json (private): {match: [home, away]}

Every deke (the converter's move) by a person, looked at 1.0 s (real) before the release, or when he got the puck if that was later: how far out and off the middle he was, his speed and how straight at the net he skated, which way he then
went (toward the middle and through it, toward it, or away), how long he had had the puck, how he came by it, where the other person's skater was, the nearest opponent; and at the release who had the goalie.
Scored and xG by band, the library and the Site Games folder apart; then by person.  A deke is only one once a shot was taken: tries that were broken up on the way are in slot_approach.py."""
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

B36 = "0123456789abcdefghijklmnopqrstuvwxyz"


def band(v, e, fmt="{}-{}"):
    return next((fmt.format(a, b) for a, b in zip(e, e[1:]) if a <= v < b), f"{e[-1]}+")


def main(args):
    who, D = json.loads(Path(args[0]).read_text()), []
    for fn in files(args[1:]):
        if not use(fn, "snes"):
            continue
        m = json.loads(load_js_object(fn))
        if m.get("system") != "snes":
            continue
        t = np.array(m["t"], float) / 1000
        N = len(t)
        pos, own, ctrl, role = np.array(m["pos"], float).reshape(N, K, 2), np.array(m["owner"]), np.array(m["ctrl"]), m["role"]
        for s in m["shotList"]:
            f, tm = s["f"], s["team"]
            if s.get("move") != "deke" or not s.get("human") or s["result"] == "blocked" or f < 100 or f >= N:
                continue
            k = next((k for k in range(tm * 6, tm * 6 + 6) if B36.find(m["roster"][f * K + k]) == s["idx"] and role[f * K + k] != "x"), None)
            e = own_end(m, f, 1 - tm)
            if k is None or e is None:
                continue
            g = f - 2
            while g > 0 and own[g] == k and t[f] - t[g] < 10:
                g -= 1
            held = float(t[f] - t[g])
            a = max(int(np.searchsorted(t, t[f] - 1.0)), g + 1)
            if t[f] - t[a] < 0.25:
                a = int(np.searchsorted(t, t[f] - 0.25))
            X, d = pos[:, k, 0], lambda i, j: NET - e * pos[i, j, 1]
            v = (pos[a + 10, k] - pos[a, k]) / max(1e-3, t[a + 10] - t[a])
            sp = math.hypot(*v)
            at = np.array([-X[a], e * NET - pos[a, k, 1]])
            off = math.degrees(math.acos(max(-1, min(1, float(v @ at) / max(1e-6, sp * math.hypot(*at))))))
            opp = [j for j in range((1 - tm) * 6, (1 - tm) * 6 + 6) if role[a * K + j] not in "x0"]
            hum = [j for j in opp if (ctrl[a] >> j) & 1]
            place = "none (he has the goalie)"
            if hum:
                q = pos[a, hum[0]] - pos[a, k]
                L = math.hypot(*q)
                an = math.degrees(math.acos(max(-1, min(1, float(q @ at) / max(1e-6, L * math.hypot(*at))))))
                place = "far (80+)" if L >= 80 else "ahead" if an < 50 else "behind" if an > 110 else "beside"
            sx = 1 if X[a] >= 0 else -1
            moved = -sx * (X[f] - X[a])
            passed = any(p["team"] == tm and p["result"] == "completed" and g - 130 < p["f"] <= g + 2 for p in m["passes"])
            w = who.get(m["name"]) or who.get(fn.stem) or [None, None]
            D.append(dict(name=fn.stem, new="Site" in str(fn), who=w[tm], goal=s["result"] == "goal", xg=s.get("xg") or 0, goff=s.get("gOff") or 0, **{
                "out from the goal line, a second before": band(d(a, k), [0, 50, 75, 100, 130]), "off the middle then": band(abs(X[a]), [0, 15, 30, 50, 80]), "his speed then": band(sp, [0, 50, 80, 110, 140]),
                "heading, degrees off straight at the net": band(off, [0, 15, 30, 60]), "then went": "through the middle" if sx * X[f] < -5 else "toward the middle (10+)" if moved >= 10 else "away from it (10+)" if moved <= -10 else "straight (within 10)",
                "side he came from": "left" if X[a] * e < 0 else "right", "had the puck for, s (real)": band(held, [0, 0.6, 1.2, 2.0, 3.5]), "came by it": "a pass" if passed else "his own",
                "the other person's skater then": place, "nearest opponent then": band(min([150.0] + [math.hypot(*(pos[a, j] - pos[a, k])) for j in opp]), [0, 25, 40, 60]), "goalie at the release": "a person's" if s.get("gctl") == "human" else "the computer's",
                "out at the release": band(d(f, k), [-30, 35, 50, 65]), "the entry": ("middle" if abs(X[a]) < 30 else "wide") + (", in toward the net" if off < 30 else ", across it")}))
    mean = lambda v: float(np.mean(v)) if len(v) else float("nan")
    A, B = [x for x in D if not x["new"]], [x for x in D if x["new"]]
    print(f"{len(D)} dekes, library {len(A)} ({100 * mean([x['goal'] for x in A]):.0f}% scored), fresh {len(B)} ({100 * mean([x['goal'] for x in B]):.0f}%)\nall: number, scored % (+- standard error), xG %, goalie 10+ off the line % | library: number, scored | fresh: number, scored | the user: number, share %, scored | L87: number, share %, scored | others share %")
    U, G, O = [x for x in D if x["who"] == "U"], [x for x in D if x["who"] == "L87"], [x for x in D if x["who"] not in ("U", "L87")]
    for fac in [k for k in D[0] if k not in ("name", "new", "who", "goal", "xg", "goff")]:
        print(f" {fac}")
        order = lambda v: (float(v.split("-")[0].rstrip("+")) if v[:1].isdigit() else -1 if v.startswith("-") else 0, v)
        for v in sorted({x[fac] for x in D}, key=order):
            z = [x for x in D if x[fac] == v]
            p = mean([x["goal"] for x in z])
            c = lambda q: f"{sum(x[fac] == v for x in q):3} {100 * mean([x['goal'] for x in q if x[fac] == v]):3.0f}"
            h = lambda q: f"{sum(x[fac] == v for x in q):3} {100 * mean([x[fac] == v for x in q]):3.0f}% {100 * mean([x['goal'] for x in q if x[fac] == v]):3.0f}"
            print(f"   {v:28}{len(z):4} {100 * p:3.0f} +-{100 * math.sqrt(p * (1 - p) / len(z)):2.0f}  {100 * mean([x['xg'] for x in z]):3.0f}  {100 * mean([x['goff'] >= 10 for x in z]):3.0f} | {c(A)} | {c(B)} | {h(U)} | {h(G)} | {100 * mean([x[fac] == v for x in O]):3.0f}%")


if __name__ == "__main__":
    main(sys.argv[1:])
