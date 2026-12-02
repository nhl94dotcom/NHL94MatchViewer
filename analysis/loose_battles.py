"""Loose pucks with more skaters around them than the other side: how often they were won (2026-12-02, the user: "I had the
majority of skaters in the immediate vicinity of a loose puck, especially after I landed a check on his puck carrier, and I
didn't come away with the puck"), Genesis. A loose puck: nobody's for at least 0.1 s (real) in play; not a shot or a pass on its
way (one starting within 0.3 s (real) of the puck coming loose), not a faceoff. After a check: a check on the carrier counted
within 0.4 s (real) before it came loose, so the side "after a check" is the checker's.
Who was near: skaters on their feet (no fall animation), goalies left out, within R of the puck 0.2 s (real) after it came loose.
Who won it: the side that next held it 0.5 s (real) or more (a touch knocked away again goes on), within 6 s (real); a whistle or
the goalie first is counted apart. Both sides measured the same way, and against every other recorded people's game.

python analysis/loose_battles.py TEAM TEAM <match> ...   [--r=60]"""
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
import export_match as X  # noqa: E402
from share_game import load_js_object  # noqa: E402

K = 12
MATCHES = Path.home() / "Documents" / "NHL94 Viewer" / "matches"
R = next((float(a[4:]) for a in sys.argv if a.startswith("--r=")), 60.0)


def battles(m):
    t, own, A, P, N = m["t"], m["owner"], m["anim"], m["puck"], len(m["t"])
    act = X.actions(m)
    down = set().union(*(act[k] for k in ("fall", "down", "injured", "knocked") if k in act))
    anim = lambda i, k: A[(i * K + k) * 4:(i * K + k) * 4 + 4]
    pos = lambda i, k: (m["pos"][(i * K + k) * 2], m["pos"][(i * K + k) * 2 + 1])
    ice = lambda i, k: m["role"][i * K + k] not in "0x"
    gone = [s["f"] for s in m["shotList"]] + [p["f"] for p in m["passes"]]
    hits = [h for h in m["hits"] if h.get("onCarrier")]
    out, i = [], 1
    while i < N - 1:
        if not (0 <= own[i - 1] < K and own[i] < 0):
            i += 1
            continue
        j = i
        while j < N and own[j] < 0 and t[j] - t[i] < 6000 and t[j] - t[j - 1] < 400:
            j += 1
        last = own[i - 1]
        if j >= N or t[j] - t[i] < 100 or m["clock"][i] == 0 or any(abs(t[i] - t[f]) <= 300 for f in gone if abs(f - i) < 60):
            i = max(j, i + 1)
            continue
        h = next((h for h in hits if -100 <= t[i] - t[h["f"]] <= 400), None)
        if h and h["team"] == last // 6:
            h = None
        z = i
        while t[z] - t[i] < 200:
            z += 1
        p = (P[3 * z], P[3 * z + 1])
        d = sorted((math.dist(pos(z, k), p), k) for k in range(K) if ice(z, k) and anim(z, k) not in down)
        near = [sum(1 for x, k in d if x <= R and k // 6 == s) for s in (0, 1)]
        # who holds it next
        q, won, touch, how = i, None, None, "nobody"
        while q < N and t[q] - t[i] < 6000:
            if t[q] - t[q - 1] > 400 or m["clock"][q] == 0:
                how = "stopped"
                break
            k = own[q]
            if 0 <= k < K:
                touch = k if touch is None else touch
                e = q
                while e < N - 1 and own[e] == k and t[e] - t[q] < 500:
                    e += 1
                if t[e] - t[q] >= 500 or any(q <= f <= e + 2 for f in gone):
                    won = k
                    how = "goalie" if m["role"][q * K + k] == "0" else "skater"
                    break
                q = e
            q += 1
        out.append(dict(f=i, period=m["period"][i] + 1, clock=m["clock"][i], lost=last // 6, check=h["team"] if h else None,
                        by=h["by"] if h else None, near=near, first=d[0][1] if d else None, gap=(d[1][0] - d[0][0]) if len(d) > 1 else 0,
                        near_d=[min((x for x, k in d if k // 6 == s), default=999) for s in (0, 1)], won=None if won is None else won // 6, how=how,
                        touch=None if touch is None else touch // 6, secs=(t[q] - t[i]) / 1000 if q < N else 0,
                        person=None if won is None else bool(m["ctrl"][max(0, q - 1)] >> won & 1), again=won == last, z=z,
                        speed=math.hypot(m["puckV"][2 * z], m["puckV"][2 * z + 1]) if "puckV" in m else 0))
        i = max(q, i + 1)
    return out


def tally(B, side, pick):
    """Won / decided for `side` in the battles `pick` takes."""
    D = [b for b in B if b["won"] is not None and pick(b, side)]
    return sum(b["won"] == side for b in D), len(D)


PICKS = {
    "all loose pucks": lambda b, s: True,
    "more of his skaters near": lambda b, s: b["near"][s] > b["near"][1 - s],
    "  by one": lambda b, s: b["near"][s] - b["near"][1 - s] == 1,
    "  by two or more": lambda b, s: b["near"][s] - b["near"][1 - s] >= 2,
    "same number near": lambda b, s: b["near"][s] == b["near"][1 - s],
    "fewer near": lambda b, s: b["near"][s] < b["near"][1 - s],
    "after his check on the carrier": lambda b, s: b["check"] == s,
    "  and more of his near": lambda b, s: b["check"] == s and b["near"][s] > b["near"][1 - s],
    "  and not more near": lambda b, s: b["check"] == s and b["near"][s] <= b["near"][1 - s],
    "no check, more of his near": lambda b, s: b["check"] is None and b["near"][s] > b["near"][1 - s],
    "his man the nearest": lambda b, s: b["near_d"][s] < b["near_d"][1 - s],
    "more near, his man the nearest": lambda b, s: b["near"][s] > b["near"][1 - s] and b["near_d"][s] < b["near_d"][1 - s],
    "more near, the other's man the nearest": lambda b, s: b["near"][s] > b["near"][1 - s] and b["near_d"][s] > b["near_d"][1 - s],
}


def main():
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    teams, names = a[:2], a[2:]
    S = {x: [] for x in teams}
    for n in names:
        m = json.loads(load_js_object(MATCHES / f"{n}.js"))
        B = battles(m)
        for x in teams:
            S[x].append((m, m["abbr"].index(x), B))
    base = []
    for p in sorted(MATCHES.glob("20*.js")):
        if p.stem in names:
            continue
        sp = p.parent / f"{p.stem}.summary.json"
        sm = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
        m = json.loads(load_js_object(p))
        if m.get("system") != "genesis" or sm.get("bot") or {m.get("padTeam"), m.get("pad2Team")} != {0, 1}:
            continue
        base.append(battles(m))
    print(f"near = within {R:.0f}; other people's games: {len(base)}")
    for lab, pick in PICKS.items():
        g = [tally(B, s, pick) for B in base for s in (0, 1)]
        bw, bn = sum(x[0] for x in g), sum(x[1] for x in g)
        line = f"{lab:40s} other games {bw}/{bn} = {bw / max(bn, 1):.0%}"
        for x in teams:
            r = [tally(B, s, pick) for _, s, B in S[x]]
            w, n = sum(v[0] for v in r), sum(v[1] for v in r)
            line += f" | {x} {w}/{n} = {w / max(n, 1):.0%} (others' rate: {n * bw / max(bn, 1):.1f})"
        print(line)
    for x in teams:
        L = [(g, m, s, b) for g, (m, s, B) in enumerate(S[x], 1) for b in B if b["won"] == 1 - s and b["near"][s] > b["near"][1 - s]]
        print(f"\n{x}: lost with more near: {len(L)}; won by: {dict(Counter(b['how'] + (', the person' if b['person'] else ', the computer') for *_, b in L))}; "
              f"the man who lost it again: {sum(b['again'] for *_, b in L)}; {x}'s man the nearest: {sum(b['near_d'][s] < b['near_d'][1 - s] for _, _, s, b in L)}; "
              f"touched first by {x}: {sum(b['touch'] == s for _, _, s, b in L)}; after its check: {sum(b['check'] == s for _, _, s, b in L)}")
        for g, m, s, b in L:
            t = m["t"]
            gl = [q for q in m["goals"] if q["team"] != s and 0 < t[q["f"]] - t[b["f"]] <= 7000]
            sh = [q for q in m["shotList"] if q["team"] != s and 0 < t[q["f"]] - t[b["f"]] <= 5000]
            print(f"   G{g} P{b['period']} {b['clock'] // 60}:{b['clock'] % 60:02d} near {b['near'][s]}-{b['near'][1 - s]} nearest {b['near_d'][s]:.0f} / {b['near_d'][1 - s]:.0f} "
                  f"{'after his check' if b['check'] == s else ''} {'the same man again' if b['again'] else ''} {b['secs']:.1f} s{' SHOT' if sh else ''}{' GOAL' if gl else ''}")


if __name__ == "__main__":
    main()
