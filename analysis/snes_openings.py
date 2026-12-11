"""How people score on the SNES, and what they do with an opening (2026-12-10, the user after a game against the SNES
bot: "many times it had an opening in on goal and it often would just flip a weak wrist shot at the goalie").

Every recorded SNES game with a person on a side (season summaries; bot games left out). Two tables:

1. People's attempts (unblocked shots by a person's side) by kind: the shot's `move` (the converter's: deke,
   cross-crease, in close, slot, farther) with one-timers and slapshots apart, and by distance out: attempts, goals,
   rate, xG.
2. Openings: a person carrying the puck (his pad's skater) 50-150 units out from the goal line he attacks, within 70 of
   the middle, no opposing skater within 35 of him and none between him and the net (nearer the goal line and within
   30 across of his line to the net's middle). Each opening is followed to the end of the possession: how far out it
   began, the nearest he got, what ended it (a shot by kind and from how far, a pass, the puck lost) and whether a
   goal came of it (by the possession's shot, or within 3 game seconds after it ended).

python analysis/snes_openings.py"""
import ast
import json
import math
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import xg  # noqa: E402

HOME = Path(os.environ.get("NHL94_HOME") or Path.home() / "Documents" / "NHL94 Viewer")
NET = 264
OPEN = {"out": (50, 150), "mid": 70, "near": 35, "lane": 30}


def val(v):
    if isinstance(v, str) and v[:1] in "[{TF0123456789-":
        try:
            return ast.literal_eval(v)
        except (ValueError, SyntaxError):
            return v
    return v


def load(p):
    t = p.read_text(encoding="utf-8")
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


def shot_kind(s):
    if s.get("type") == "one-timer" or s.get("kind") == "one-timer":
        return "one-timer"
    if s.get("type") == "slapshot":
        return "slapshot"
    return s.get("move") or "?"


def band(out):
    return "0-40" if out < 40 else "40-80" if out < 80 else "80-120" if out < 120 else "120+"


def main():
    s = (HOME / "matches" / "season.js").read_text(encoding="utf-8")
    games = {g["name"]: g for g in json.loads(s[s.index("{"):s.rindex("}") + 1])["games"]}
    K = defaultdict(lambda: [0, 0, 0.0])            # kind -> attempts, goals, xG
    B = defaultdict(lambda: [0, 0, 0.0])            # (wrist-type kind, band) -> ...
    opens, n = [], 0
    for p in sorted((HOME / "matches").glob("20*.js")):
        g = games.get(p.stem)
        if not g or g["system"] != "snes" or g.get("bot"):
            continue
        hum = val(g.get("humans"))
        if not isinstance(hum, list) or not any(hum):
            continue
        m = load(p)
        n += 1
        shots = [x for x in m["shotList"] if x.get("human") and x.get("result") != "blocked"
                 and x.get("kind") in ("shot", "one-timer", "pass shot")]
        for x in shots:
            out = abs((NET if xg.attacks_top(m, x["f"], x["team"]) else -NET) - x["y"])
            k = shot_kind(x)
            for key, D in ((k, K), ((("wrist" if x.get("type") == "wrist shot" else k), band(out)), B)):
                D[key][0] += 1
                D[key][1] += x["result"] == "goal"
                D[key][2] += x.get("xg") or 0
        # openings
        P, role, own, ctrl, T = m["pos"], m["role"], m["owner"], m["ctrl"], m["t"]
        goals_f = [q["f"] for q in m["goals"]]
        F = len(T)
        f = 0
        while f < F:
            k = own[f]
            if k is None or k < 0 or k > 11 or not hum[k // 6] or not (ctrl[f] >> k) & 1 or role[f * 12 + k] == "0":
                f += 1
                continue
            team = k // 6
            top = xg.attacks_top(m, f, team)
            sg = 1 if top else -1
            x0, y0 = P[(f * 12 + k) * 2], P[(f * 12 + k) * 2 + 1]
            out = NET - sg * y0
            ok = OPEN["out"][0] <= out <= OPEN["out"][1] and abs(x0) <= OPEN["mid"]
            if ok:
                L = math.hypot(x0, out) or 1
                for j in range((1 - team) * 6, (1 - team) * 6 + 6):
                    if role[f * 12 + j] in ("0", "x", "-") or not role[f * 12 + j].isdigit():
                        continue
                    xj, yj = P[(f * 12 + j) * 2], P[(f * 12 + j) * 2 + 1]
                    oj = NET - sg * yj
                    if math.hypot(xj - x0, yj - y0) < OPEN["near"]:
                        ok = False
                        break
                    if oj < out and oj > -10:              # nearer the goal line: off his line to the net?
                        across = abs((xj - x0) * out - (oj - out) * (0 - x0)) / L
                        if across < OPEN["lane"]:
                            ok = False
                            break
            if not ok:
                f += 1
                continue
            # an opening: follow the possession
            start, nearest, e = f, out, f
            while e + 1 < F and own[e + 1] == k:
                e += 1
                nearest = min(nearest, NET - sg * P[(e * 12 + k) * 2 + 1])
            shot = next((x for x in shots if start <= x["f"] <= e + 8 and x["team"] == team), None)
            if shot:
                so = abs((NET if top else -NET) - shot["y"])
                end = ("shot", shot_kind(shot) if shot.get("type") != "wrist shot" or shot.get("move") in ("deke", "cross-crease") else "wrist", so)
            elif any(q.get("f", -1) in range(e, e + 30) and q.get("team") == team for q in m["passes"]):
                end = ("pass", None, None)
            else:
                end = ("lost", None, None)
            gl = any(start <= gf <= e + 75 for gf in goals_f) and (shot is None or shot["result"] == "goal" or True)
            ours = any(start <= q["f"] <= e + 75 and q["team"] == team for q in m["goals"])
            opens.append(dict(game=p.stem, start=out, nearest=nearest, end=end, goal=ours,
                              shot_goal=bool(shot and shot["result"] == "goal"), xg=(shot or {}).get("xg")))
            f = e + 1
    print(f"{n} SNES games with a person\n")
    print("1. People's unblocked attempts by kind")
    print(f"   {'kind':14s} {'attempts':>8s} {'goals':>6s} {'rate':>6s} {'xG':>6s}")
    for k, (a, gl, x) in sorted(K.items(), key=lambda kv: -kv[1][1]):
        print(f"   {k:14s} {a:8d} {gl:6d} {100 * gl / a:5.1f}% {x:6.1f}")
    print("\n   by distance out (wrist = wrist shots not deke / cross-crease)")
    for k in sorted(B, key=lambda t: (t[0], ["0-40", "40-80", "80-120", "120+"].index(t[1]))):
        a, gl, x = B[k]
        if a >= 10:
            print(f"   {k[0]:14s} {k[1]:>7s} {a:6d} {gl:5d} {100 * gl / a:5.1f}%")
    print(f"\n2. Openings ({len(opens)}): a person's carrier {OPEN['out'][0]}-{OPEN['out'][1]} out, clear of defenders")
    by = defaultdict(list)
    for o in opens:
        by[(o["end"][0], o["end"][1])].append(o)
    print(f"   {'ended by':24s} {'n':>5s} {'share':>6s} {'goal from it':>12s} {'shot from (median out)':>24s} {'nearest (median)':>17s}")
    for k, L in sorted(by.items(), key=lambda kv: -len(kv[1])):
        so = sorted(o["end"][2] for o in L if o["end"][2] is not None)
        ne = sorted(o["nearest"] for o in L)
        print(f"   {k[0] + ' ' + (k[1] or ''):24s} {len(L):5d} {100 * len(L) / len(opens):5.1f}% "
              f"{100 * sum(o['goal'] for o in L) / len(L):11.1f}% {(so[len(so) // 2] if so else '-'):>24} {ne[len(ne) // 2]:>17}")
    print("\n   by where the opening began (out): share ending in a deke / a wrist shot, goals")
    for lo, hi in ((50, 80), (80, 110), (110, 151)):
        L = [o for o in opens if lo <= o["start"] < hi]
        if not L:
            continue
        c = Counter(o["end"][1] if o["end"][0] == "shot" else o["end"][0] for o in L)
        print(f"   {lo}-{hi}: {len(L)} openings; " + ", ".join(f"{k} {100 * v / len(L):.0f}%" for k, v in c.most_common())
              + f"; goal {100 * sum(o['goal'] for o in L) / len(L):.0f}%")
    w = [o for o in opens if o["end"][:2] == ("shot", "wrist")]
    if w:
        print("\n   openings ended by a wrist shot, by the shot's distance: goals")
        for lo, hi in ((0, 40), (40, 80), (80, 120), (120, 999)):
            L = [o for o in w if lo <= o["end"][2] < hi]
            if L:
                print(f"   {lo}-{hi} out: {len(L)} shots, {sum(o['shot_goal'] for o in L)} goals ({100 * sum(o['shot_goal'] for o in L) / len(L):.0f}%)")


if __name__ == "__main__":
    main()
