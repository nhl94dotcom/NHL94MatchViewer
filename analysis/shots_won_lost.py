"""Why one person's shots are better in the games he wins (both systems, --snes for the SNES; 2026-12-04, the user).

  python analysis/shots_won_lost.py WHO.json PERSON FOLDER_OR_FILE ... [--snes]          WHO.json (private): {match: [home, away]}; PERSON "U", or "" for everyone's sides

Every unblocked shot of his: what kind, how far out, how wide, how the play began (the converter's origin), the shooter's place and ratings, the nearest opponent, whether the puck crossed the middle, who had the goalie, and the score.
For each: its share of the shots in wins and losses, the xG of a shot, and the gap in xG a shot split in two: the mix (more of the poor kinds) and the rest (the same kind worth less), both at the mean of wins and losses.
By chance: his shots dealt out to his games at random (each game keeps its number of shots and the goals against), goals drawn from their xG, games sorted by the result: the gap that makes without any real difference.
The same gap against the same opponents: each opponent he both beat and lost to, weighted by the smaller number of games."""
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
band = lambda v, e: next((f"{a}-{b}" for a, b in zip(e, e[1:]) if a <= v < b), f"{e[-1]}+")


def main(args):
    system = "snes" if "--snes" in args else "genesis"
    args = [a for a in args if a != "--snes"]
    who, person = json.loads(Path(args[0]).read_text()), args[1]
    S, G = [], []
    for fn in files(args[2:]):
        if not use(fn, system):
            continue
        m = json.loads(load_js_object(fn))
        if m.get("system", "genesis") != system:
            continue
        w = who.get(m["name"]) or who.get(fn.stem) or [None, None]
        t, pos, P, per = np.array(m["t"], float) / 1000, np.array(m["pos"], float).reshape(-1, K, 2), np.array(m["puck"], float).reshape(-1, 3), m["period"]
        goals = [(g["f"], g["team"]) for g in m["goals"]]
        for tm in (0, 1):
            if person and w[tm] != person:
                continue
            gf, ga = sum(b == tm for _, b in goals), sum(b != tm for _, b in goals)
            if gf == ga:
                continue
            gid, game = len(G), dict(name=fn.stem, won=gf > ga, gf=gf, ga=ga, opp=w[1 - tm] or m["abbr"][1 - tm], xg=0, n=0)
            G.append(game)
            for s in m["shotList"]:
                f = s["f"]
                if s["team"] != tm or s["result"] == "blocked" or s.get("xg") is None or f < 100 or f >= len(t):
                    continue
                e = own_end(m, f, 1 - tm)
                if e is None:
                    continue
                k = next((k for k in range(tm * 6, tm * 6 + 6) if B36.find(m["roster"][f * K + k]) == s["idx"] and m["role"][f * K + k] != "x"), None)
                at = m["rosters"][tm][s["idx"]]["a"] if 0 <= s["idx"] < len(m["rosters"][tm]) else [3] * 14
                near = min([100.0] + [math.hypot(pos[f, j, 0] - s["x"], pos[f, j, 1] - s["y"]) for j in range((1 - tm) * 6, (1 - tm) * 6 + 6) if m["role"][f * K + j] not in "0x"])
                x = P[int(np.searchsorted(t, t[f] - 1.5)):f + 1, 0]
                lead = sum(1 for a, b in goals if a < f and b == tm) - sum(1 for a, b in goals if a < f and b != tm)
                out = NET - e * s["y"]
                r = m["role"][f * K + k] if k is not None else "?"
                kind = "deke" if s.get("move") == "deke" else "one-timer" if s["kind"] == "one-timer" else "other"
                S.append(dict(g=gid, won=game["won"], xg=s["xg"], goal=s["result"] == "goal", **{
                    "kind": kind, "out from the goal line": band(max(0, out), [0, 35, 50, 80, 110]), "off the middle": band(abs(s["x"]), [0, 20, 40, 70]), "how the play began": str(s.get("origin")),
                    "kind and distance": kind + (" under 50" if out < 50 else " 50-80" if out < 80 else " 80+"),
                    "shooter's place": {"1": "defenceman", "2": "defenceman", "3": "wing", "4": "centre", "5": "wing"}.get(r, "?"), "Shot Accuracy": band(at[9], [0, 3, 4, 5]), "Shot Power": band(at[5], [0, 3, 4, 5]),
                    "nearest opponent": band(near, [0, 20, 35, 60]), "crossed the middle": str(bool(x.min() < -12 and x.max() > 12)), "person in net": str(s.get("gctl") == "human"), "goalie off the line": band(s.get("gOff") or 0, [0, 5, 10, 15]),
                    "period": f"{min(3, per[f]) + 1}", "score": "ahead" if lead > 0 else "behind" if lead < 0 else "tied", "rebound": str(bool(s.get("rebound")))}))
                game["xg"] += s["xg"]
                game["n"] += 1
    G = [dict(g, id=i) for i, g in enumerate(G)]
    W, L = [s for s in S if s["won"]], [s for s in S if not s["won"]]
    mx = lambda q: float(np.mean([s["xg"] for s in q])) if q else 0.0
    rng = np.random.default_rng(0)
    gap = mx(W) - mx(L)
    by = defaultdict(list)
    for s in S:
        by[s["g"]].append(s)
    gw, gl = [g["id"] for g in G if g["won"] and g["n"]], [g["id"] for g in G if not g["won"] and g["n"]]
    b = [mx([s for i in rng.choice(gw, len(gw)) for s in by[i]]) - mx([s for i in rng.choice(gl, len(gl)) for s in by[i]]) for _ in range(1000)]
    print(f"{system}, {person or 'everyone'}: {len(gw)} won, {len(gl)} lost.  Shots {len(W)} ({len(W) / len(gw):.1f} a game) and {len(L)} ({len(L) / len(gl):.1f});  xG a shot {mx(W):.3f} and {mx(L):.3f}, gap {gap:+.3f} ({np.percentile(b, 2.5):+.3f} to {np.percentile(b, 97.5):+.3f})")
    print(f"goals {sum(s['goal'] for s in W)} on {sum(s['xg'] for s in W):.1f} xG won, {sum(s['goal'] for s in L)} on {sum(s['xg'] for s in L):.1f} lost")
    X, n = np.array([s["xg"] for s in S]), [(g["n"], g["ga"]) for g in G]
    nul = []
    for _ in range(3000):
        p, i, w, l = rng.permutation(X), 0, [], []
        for k, ga in n:
            q, i = p[i:i + k], i + k
            z = (rng.random(k) < np.clip(q, 0, 1)).sum()
            if z != ga:
                (w if z > ga else l).append(q)
        if w and l:
            nul.append(np.concatenate(w).mean() - np.concatenate(l).mean())
    print(f"the gap if his shots were dealt to his games at random: {np.mean(nul):+.3f} (95%: {np.percentile(nul, 2.5):+.3f} to {np.percentile(nul, 97.5):+.3f}); as large as the real one {100 * np.mean(np.array(nul) >= gap):.1f}% of the time")
    o = defaultdict(lambda: ([], []))
    for g in G:
        if g["n"]:
            o[g["opp"]][0 if g["won"] else 1].append(g["id"])
    both = {k: v for k, v in o.items() if v[0] and v[1]}
    if both:
        ws = {k: min(len(v[0]), len(v[1])) for k, v in both.items()}
        d = {k: mx([s for i in v[0] for s in by[i]]) - mx([s for i in v[1] for s in by[i]]) for k, v in both.items()}
        print(f"against the {len(both)} opponents he both beat and lost to ({sum(len(v[0]) for v in both.values())} won, {sum(len(v[1]) for v in both.values())} lost): gap {sum(ws[k] * d[k] for k in d) / sum(ws.values()):+.3f}; by opponent " + ", ".join(f"{k} {x:+.2f}" for k, x in d.items()))
    print("\nshare of shots won / lost (%) | xG a shot won / lost | scored won / lost (%)")
    for fac in [k for k in S[0] if k not in ("g", "won", "xg", "goal")]:
        mix = rest = 0
        rows = []
        for v in sorted({s[fac] for s in S}):
            a, c = [s for s in W if s[fac] == v], [s for s in L if s[fac] == v]
            pa, pc, xa, xc = len(a) / len(W), len(c) / len(L), mx(a) if a else mx(c), mx(c) if c else mx(a)
            mix += (pa - pc) * ((xa + xc) / 2 - mx(S))
            rest += (xa - xc) * (pa + pc) / 2
            sc = lambda q: 100 * np.mean([s["goal"] for s in q]) if q else float("nan")
            rows.append(f"    {v:22}{len(a):4} {len(c):4} | {100 * pa:3.0f} / {100 * pc:3.0f} | {xa:.2f} / {xc:.2f} | {sc(a):3.0f} / {sc(c):3.0f}")
        print(f"  {fac}: of the gap {gap:+.3f}, the mix {mix:+.3f}, the rest {rest:+.3f}")
        print("\n".join(rows))


if __name__ == "__main__":
    main(sys.argv[1:])
