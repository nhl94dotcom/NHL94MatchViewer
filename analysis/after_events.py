"""What follows a lost puck and a goal, for one person and everyone else (both systems, --snes for the SNES; 2026-12-05, the user).

  python analysis/after_events.py WHO.json PERSON FOLDER_OR_FILE ... [--snes]

Lost pucks: a skater of the person's team had the puck, and the next to have it is the other side's (play not stopped between).  By the zone he lost it in and how (a pass, or else): xG and goals against, and for, in the next 15 game seconds.
Goals: net xG a minute (game time) in the first 60 game seconds of play after his own goal and after the other side's, against the rest of his play; and the two 60 s windows before each, so a run of play isn't taken for its effect.  Ranges 95%, whole games drawn."""
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
from export_match import own_end  # noqa: E402
from share_game import load_js_object  # noqa: E402
from skill_traits import K, NET, files, use  # noqa: E402


def main(args):
    system = "snes" if "--snes" in args else "genesis"
    args = [a for a in args if a != "--snes"]
    who, person = json.loads(Path(args[0]).read_text()), args[1]
    L, W = [], []
    for fn in files(args[2:]):
        if not use(fn, system):
            continue
        m = json.loads(load_js_object(fn))
        if m.get("system", "genesis") != system:
            continue
        t = np.array(m["t"], float) / 1000
        N = len(t)
        P, own, clock, per = np.array(m["puck"], float).reshape(N, 3), np.array(m["owner"]), np.array(m["clock"], float), np.array(m["period"])
        live = np.zeros(N, bool)
        live[33:-33] = (clock[66:] != clock[:-66]) & (per[66:] == per[:-66])
        shots = [(s["f"], s["team"], 0 if s["result"] == "blocked" else s.get("xg") or 0, s["result"] == "goal") for s in m["shotList"] if s["team"] in (0, 1) and s["f"] < N]
        w = who.get(m["name"]) or who.get(fn.stem) or [None, None]
        ps = [(p["f"], p["team"]) for p in m["passes"]]
        last = -1
        for f in range(40, N - 5):
            if not live[f]:
                last = -1
                continue
            o = own[f]
            if o < 0:
                continue
            if last >= 0 and own[last] // 6 != o // 6 and m["role"][last * K + own[last]] != "0":
                tm = int(own[last] // 6)
                e = own_end(m, last, 1 - tm)
                if e is not None:
                    y = NET - e * P[last, 1]
                    aft = [s for s in shots if 0 <= t[s[0]] - t[f] <= 6 and per[s[0]] == per[f]]
                    L.append(dict(name=fn.stem, me=w[tm] == person, zone="att" if y < 180 else "own" if y > 356 else "neu", how="pass" if any(b == tm and last - 2 <= a <= f for a, b in ps) else "carry", xga=sum(s[2] for s in aft if s[1] != tm), ga=sum(s[3] for s in aft if s[1] != tm), xgf=sum(s[2] for s in aft if s[1] == tm)))
            last = f
        # play time on the game clock, seconds since the start
        T = np.zeros(N)
        T[1:] = np.cumsum(np.where((per[1:] == per[:-1]) & (clock[1:] < clock[:-1]) & (clock[:-1] - clock[1:] < 3), clock[:-1] - clock[1:], 0))
        gl = [(T[min(N - 1, g["f"])], g["team"]) for g in m["goals"]]
        sh = [(T[s[0]], s[1], s[2]) for s in shots]
        for tm in (0, 1):
            net = lambda a, b: sum(x if z == tm else -x for q, z, x in sh if a < q <= b)
            seen = np.zeros(int(T[-1]) + 2, bool)
            for q, z in gl:
                k = "he scored" if z == tm else "they scored"
                for lab, a, b in (("after", q + 1, q + 61), ("before", q - 63, q - 3)):
                    if a >= 0 and b <= T[-1]:
                        W.append(dict(name=fn.stem, me=w[tm] == person, k=f"{k}, {lab}", v=net(a, b)))
                        if lab == "after":
                            seen[int(a):int(b) + 1] = True
            for a in range(0, int(T[-1]) - 60, 60):
                if not seen[a:a + 60].any() and not any(a - 3 < q < a + 63 for q, _ in gl):
                    W.append(dict(name=fn.stem, me=w[tm] == person, k="no goal near", v=net(a, a + 60)))
    rng = np.random.default_rng(0)

    def ci(z, key):
        g = defaultdict(list)
        for e in z:
            g[e["name"]].append(e[key])
        if len(z) < 15:
            return f"{len(z):5}"
        s, n = np.array([sum(v) for v in g.values()], float), np.array([len(v) for v in g.values()])
        i = rng.integers(0, len(n), (1500, len(n)))
        lo, hi = np.percentile(s[i].sum(1) / n[i].sum(1), [2.5, 97.5])
        return f"{len(z):5} {s.sum() / n.sum():+.3f} ({lo:+.3f} to {hi:+.3f})"
    n = [len({e["name"] for e in L if e["me"] == x}) for x in (True, False)]
    print(f"######## {system}: {person} in {n[0]} games, everyone else in {n[1]}\nlost pucks: number, xG against in 15 game s (95%), goals against; xG for")
    for z in ("own", "neu", "att"):
        for h in ("pass", "carry"):
            for lab, me in ((person, True), ("else", False)):
                q = [e for e in L if e["zone"] == z and e["how"] == h and e["me"] == me]
                print(f"  {z} zone, {h:6}{lab:5}{ci(q, 'xga')}  {100 * np.mean([e['ga'] for e in q]):4.1f}%  {np.mean([e['xgf'] for e in q]):.3f}   a game {len(q) / (n[0] if me else sum(len({e['name'] for e in L}) for _ in (0, 1)) - n[0]):.1f}")
    print("net xG in 60 game seconds")
    for k in ("no goal near", "he scored, before", "he scored, after", "they scored, before", "they scored, after"):
        print(f"  {k:22}" + "   ".join(f"{lab} {ci([e for e in W if e['k'] == k and e['me'] == me], 'v')}" for lab, me in ((person, True), ("else", False))))


if __name__ == "__main__":
    main(sys.argv[1:])
