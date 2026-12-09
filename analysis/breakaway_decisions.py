"""People's breakaways and what they did (Genesis; 2026-12-09, for the bot's version 101: when do people pull out of a
deke?). A breakaway starts where the bot's ALONE92 test would pass: a person's carrier 60-200 out from the goal line,
within 80 of the middle, skating at the net, with no opposing skater within 45 nor within 90 ahead of him. It is
followed until the puck leaves him (at most 3 s (real)):

  finish   deke-like (a shot within 70 out with the puck moved 15+ across in the last 0.6 s (real): the swing),
           straight shot, pass, or lost
  defender the nearest opposing skater at the finish, and whether one closed to within 30 on the way
  goalie   how far he stood off his goal line at the finish (y), and the shot's gOff (off the puck's line to the net)
  width    the carrier's distance from the middle when he was 100 out (the angle of approach)

Prints each finish's share and goal rate by defender distance, goalie distance and width. Games: people's only
(skill_traits.use: no bot, both sides people, finished, from the start).

  python analysis/breakaway_decisions.py FOLDER_OR_FILE ...
"""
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


def breakaways(m):
    t = np.array(m["t"], float) / 1000
    N = len(t)
    pos, P = np.array(m["pos"], float).reshape(N, K, 2), np.array(m["puck"], float).reshape(N, 3)
    own, ctrl, clock, per, role = np.array(m["owner"]), np.array(m["ctrl"]), np.array(m["clock"]), np.array(m["period"]), m["role"]
    live = np.zeros(N, bool)
    live[33:-33] = (clock[66:] != clock[:-66]) & (per[66:] == per[:-66])
    skaters = lambda f, tm: [k for k in range(tm * 6, tm * 6 + 6) if role[f * K + k] not in "x0"]
    goalie = lambda f, tm: next((k for k in range(tm * 6, tm * 6 + 6) if role[f * K + k] == "0"), None)
    shots = {s["f"]: s for s in m["shotList"] if s["team"] in (0, 1)}
    out = []
    f = 40
    while f < N - 200:
        o = own[f]
        if not live[f] or o < 0 or o >= 12 or not (ctrl[f] >> o) & 1 or role[f * K + o] in "x0":
            f += 1
            continue
        tm = o // 6
        e = own_end(m, f, 1 - tm)
        if e is None:
            f += 1
            continue
        gy = NET * e
        x, y = pos[f, o]
        vy = (pos[f, o, 1] - pos[f - 6, o, 1]) * e            # toward the goal line: + (e is the end's sign)
        dist = abs(gy - y)
        if not (60 <= dist <= 200 and abs(x) < 80 and vy > 2):
            f += 1
            continue
        alone = True
        for k in skaters(f, 1 - tm):
            d = math.hypot(*(pos[f, k] - pos[f, o]))
            if d < 45 or ((pos[f, k, 1] - y) * e > 0 and d < 90):
                alone = False
                break
        if not alone:
            f += 1
            continue
        # follow him
        g, closed, width = f, False, None
        while g < N - 2 and own[g + 1] == o and t[g + 1] - t[f] < 3 and g + 1 not in shots:
            g += 1
            dd = min([math.hypot(*(pos[g, k] - pos[g, o])) for k in skaters(g, 1 - tm)] or [150])
            closed = closed or dd < 30
            if width is None and abs(gy - pos[g, o, 1]) <= 100:
                width = abs(pos[g, o, 0])
        end = g + 1
        if width is None:
            width = abs(pos[f, o, 0]) if dist <= 100 else None
        s = shots.get(end) or shots.get(end + 1) or shots.get(end - 1)
        dnear = min([math.hypot(*(pos[g, k] - pos[g, o])) for k in skaters(g, 1 - tm)] or [150])
        gk = goalie(g, 1 - tm)
        gout = abs(gy - pos[g, gk, 1]) if gk is not None else None
        out_at = abs(gy - pos[g, o, 1])
        if s is not None and s["team"] == tm:
            a = int(np.searchsorted(t, t[g] - 0.6))
            swing = float(np.ptp(P[a:g + 1, 0]))
            fin = "deke-like" if swing >= 15 and out_at <= 70 else "straight shot"
            goal = s["result"] == "goal"
            goff = s.get("gOff")
        else:
            passed = any(p["team"] == tm and abs(p["f"] - end) <= 3 for p in m["passes"])
            fin, goal, goff = ("pass" if passed else "lost"), False, None
        out.append(dict(fin=fin, goal=goal, d=dnear, closed=closed, gout=gout, goff=goff, width=width, out=out_at,
                        person_g=bool((ctrl[g] >> gk) & 1) if gk is not None else False))
        f = end + 60
    return out


def table(rows, key, bands, label):
    print(f"\n{label}")
    print("| band | breakaways | deke-like | straight shot | pass | lost | goals a breakaway | deke-like goals |")
    print("|---|---|---|---|---|---|---|---|")
    for lo, hi in bands:
        r = [x for x in rows if x[key] is not None and lo <= x[key] < hi]
        if not r:
            continue
        n = len(r)
        c = defaultdict(int)
        for x in r:
            c[x["fin"]] += 1
        dk = [x for x in r if x["fin"] == "deke-like"]
        print(f"| {lo}-{hi if hi < 999 else ''} | {n} | {c['deke-like'] / n:.0%} | {c['straight shot'] / n:.0%} | {c['pass'] / n:.0%} | "
              f"{c['lost'] / n:.0%} | {sum(x['goal'] for x in r) / n:.0%} | {sum(x['goal'] for x in dk)} / {len(dk)} |")


def main():
    rows, games = [], 0
    for fpath in files(sys.argv[1:]):
        if not use(fpath):
            continue
        m = json.loads(load_js_object(fpath))
        if m.get("system", "genesis") != "genesis":
            continue
        games += 1
        rows += breakaways(m)
    print(f"{games} people's Genesis games, {len(rows)} breakaways")
    table(rows, "d", [(0, 20), (20, 35), (35, 50), (50, 999)], "By the nearest defender at the finish (units)")
    table([dict(x, c=int(x["closed"])) for x in rows], "c", [(0, 1), (1, 2)], "A defender closed to within 30 on the way (0 no, 1 yes)")
    table(rows, "gout", [(0, 10), (10, 20), (20, 30), (30, 999)], "The goalie off his goal line at the finish (units)")
    table(rows, "width", [(0, 15), (15, 30), (30, 45), (45, 999)], "Width at 100 out (units from the middle)")
    table([x for x in rows if x["person_g"]], "gout", [(0, 10), (10, 20), (20, 30), (30, 999)], "Person in goal: the goalie off his line")


if __name__ == "__main__":
    main()
