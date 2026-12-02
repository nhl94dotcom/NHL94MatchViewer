"""xg_inputs_test's results summed: per way, the shots' and the teams' xG against the recording's, and which side is ahead.
python analysis/vision/nn/xg_inputs_report.py OUT.json ..."""
import json
import sys
from collections import defaultdict

import numpy as np

R = [r for p in sys.argv[1:] for r in json.load(open(p))]
WAYS = [k for k in R[0] if k not in ("game", "team", "kind", "result", "human", "stored", "got", "err")]
games = sorted({r["game"] for r in R})
print(len(R), "shots,", len(games), "games; stored against recomputed exact: mean difference", round(float(np.mean([abs(r["stored"] - r["exact"]) for r in R])), 4))
for k in ("spot", "goalie"):
    v = [r["err"][k] for r in R if r["err"][k] is not None]
    print(f"{k}: read for {len(v)}, off by median {np.median(v):.1f}, 90th {np.percentile(v, 90):.1f} units")
v = [r["err"]["speed"] for r in R if r["err"]["speed"]]
print(f"speed: read / recorded median {np.median(v):.2f}, 10th-90th {np.percentile(v, 10):.2f}-{np.percentile(v, 90):.2f} ({len(v)})")
SIDE = {0: 0, 8: 0, 4: 0, 1: 1, 2: 1, 3: 1, 5: -1, 6: -1, 7: -1}
H = [r for r in R if r["kind"] == "shot" and r["human"] and r["got"]["aim"] is not None]
for k, n in (("side_true", "recorded path"), ("side", "network's puck")):
    print(f"aim side right from the {n}: {sum(r['got'][k] == SIDE[r['got']['aim']] for r in H)} of {len(H)} (no flight {sum(r['got'][k] is None for r in H)})")
T = {w: defaultdict(float) for w in ["stored"] + WAYS}
for r in R:
    for w in T:
        T[w][r["game"], r["team"]] += r[w]
E = T["exact"]
print(f"{'way':11s} shot err  corr  team err mean / max  bias    margin err  wrong side (of games 0.5+ apart)")
for w in WAYS:
    a, b = np.array([r["exact"] for r in R]), np.array([r[w] for r in R])
    te = np.array([T[w][g, t] - E[g, t] for g in games for t in (0, 1)])
    mg = [(E[g, 0] - E[g, 1], T[w][g, 0] - T[w][g, 1]) for g in games]
    clear = [(x, y) for x, y in mg if abs(x) >= .5]
    print(f"{w:11s} {abs(a - b).mean():.3f}    {np.corrcoef(a, b)[0, 1]:.2f}  {abs(te).mean():.2f} / {abs(te).max():.2f}         {te.mean():+.2f}   "
          f"{np.mean([abs(x - y) for x, y in mg]):.2f}        {sum(x * y < 0 for x, y in clear)} of {len(clear)}")
print("per game, exact / ceiling / all net (home, away):")
for g in games:
    print("  ", g, "  ".join(f"{T[w][g, 0]:.2f}-{T[w][g, 1]:.2f}" for w in ("exact", "ceiling", "all net")))
