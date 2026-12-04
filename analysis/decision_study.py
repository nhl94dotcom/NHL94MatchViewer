"""What people's choices with the puck led to, both systems (2026-12-03): goalie passes by length, a goalie's pass or flip against a faceoff in
his own end, a long one-timer against keeping the puck, and how many passes to make before shooting.

Only games with a person on both sides and no bot (the summaries' humans / bot). Both teams count the same way.
- Value: expected goals for less against (blocked shots 0) in the next 15 and 25 game seconds of the same period, after the choice.
- A goalie's pass: its intended length is up ice to the teammate nearest the puck's line as it leaves (within 25 degrees, at least 5 ft off);
  with none, to where it was first touched. Lost: an opponent is the first to have it. Flips (SNES, Y) are counted apart.
- One-timer or keep: a pass in the attacking zone reached a teammate a given distance from the net; he one-timed it, or he had it on his stick.
  Value: the expected goals of the rest of the visit to the zone (1 - the product of the misses). A one-timer is only known to have been a choice
  when the swing happened, and a kept puck includes the men who weren't in a place to shoot: a comparison of what followed, not of the same man.
- A touch: one man's carry inside the zone, from getting the puck; what he did with it (passed, or kept it: shot or lost it), by his distance when he got it.
Ranges: 95%, resampling whole games. Durations in game seconds (24 frames, 0.4 s real).

python analysis/decision_study.py snes|genesis [MATCHES_FOLDER] [--team ABBR,ABBR] [--names FILE]     (NHL94_HOME's matches by default)
   --team: those teams' side only (a person's usual teams), and their opponents beside them"""
import json
import math
import os
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from share_game import load_js_object  # noqa: E402

D36 = "0123456789abcdefghijklmnopqrstuvwxyz"
FT = 178 / 528
WIN = (15, 25)
mean = lambda v: sum(v) / len(v) if v else float("nan")


def games(system, folder):
    for p in sorted(Path(folder).glob("*.summary.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        js = p.with_name(d["name"] + ".js")
        if d.get("system") == system and all(d.get("humans") or [0]) and not d.get("bot") and js.exists():
            yield d["name"], json.loads(load_js_object(js))


def measure(name, m):
    """The game's goalie plays, end faceoffs, receptions, visits and touches."""
    T, P, C, O, POS, PK, R, RO = (m[k] for k in ("t", "period", "clock", "owner", "pos", "puck", "role", "roster"))
    N, K = len(T), 12
    top = max(C)
    el = lambda f: P[f] * 10000 - C[f]
    xg = lambda s: 0 if s["result"] == "blocked" else s.get("xg") or 0
    gk = lambda t, f: next((k for k in range(t * 6, t * 6 + 6) if R[f * K + k] == "0"), None)
    shots = [s for s in m["shotList"] if s["team"] in (0, 1)]
    xy = lambda f, k: (POS[(f * K + k) * 2], POS[(f * K + k) * 2 + 1])
    out = defaultdict(list)

    def after(f, t, r):
        for w in WIN:
            q = [s for s in shots if s["f"] > f and P[s["f"]] == P[f] and el(s["f"]) - el(f) <= w]
            for n, tt in (("for", t), ("ag", 1 - t)):
                r[f"{n}{w}"] = sum(xg(s) for s in q if s["team"] == tt)
                r[f"{n}G{w}"] = sum(s["result"] == "goal" for s in q if s["team"] == tt)
        return r

    # ---- goalie passes and flips
    for kind, p in [("pass", p) for p in m.get("passes", [])] + [("flip", p) for p in m.get("flips", [])]:
        f, t = p["f"], p["team"]
        k = gk(t, f)
        if k is None or int(RO[f * K + k], 36) != p["idx"]:
            continue
        up = 1 if xy(f, k)[1] < 0 else -1
        h = f
        while h < N and P[h] == P[f] and PK[3 * h + 2] >= -100 and not 0 <= O[h] < 12:
            h += 1
        if h >= N or P[h] != P[f] or PK[3 * h + 2] < -100:
            got = "whistle"
        else:
            got = "us" if O[h] // 6 == t else "them"
        if any(s["team"] == t and s["kind"] == "one-timer" and f < s["f"] <= h for s in shots):
            got = "us"
        g = min(f + 5, h, N - 1)
        dx, dy = PK[3 * g] - PK[3 * f - 3], PK[3 * g + 1] - PK[3 * f - 2]
        best = None
        for j in range(t * 6, t * 6 + 6):
            if j == k or R[f * K + j] in "x0":
                continue
            x, y = xy(f, j)
            x, y = x - PK[3 * f - 3], y - PK[3 * f - 2]
            d = math.hypot(x, y)
            if d * FT < 5 or not (dx or dy):
                continue
            a = math.degrees(math.acos(max(-1, min(1, (x * dx + y * dy) / d / math.hypot(dx, dy)))))
            if a <= 25 and (best is None or a < best[0]):
                best = (a, y * up * FT)
        touch = (PK[3 * min(h, N - 1) + 1] - PK[3 * f - 2]) * up * FT if got != "whistle" else None
        near = min((math.dist(xy(f, j), xy(f, k)) * FT for j in range((1 - t) * 6, (1 - t) * 6 + 6) if R[f * K + j] not in "x0"), default=99)
        out["goalie"].append(after(f, t, dict(g=name, t=t, f=f, kind=kind, got=got, len=best[1] if best else touch, aimed=bool(best), touch=touch, near=near,
                                              away=got == "them" and PK[3 * h + 1] * up > -89)))
    # ---- faceoffs in an end (t: the team defending it)
    for e in m.get("faceoffs", []):
        if e.get("zone") in ("att", "def"):
            t = 0 if e["zone"] == "def" else 1
            out["faceoff"].append(after(e["f"] - 1, t, dict(g=name, t=t, f=e["f"], won=e["won"] == t)))
    # ---- visits to the attacking zone
    S = [s for s in shots if s["kind"] in ("shot", "one-timer", "pass shot")]
    for e in m.get("zoneEntries", []):
        t, a, b = e["team"], e["f"], e.get("end") or e["f"]
        if e["kind"] == "dumped":
            continue
        ss = [s for s in S if s["team"] == t and a <= s["f"] <= b + 30 and P[s["f"]] == P[a]]
        ps = [p for p in m["passes"] if p["team"] == t and a <= p["f"] <= b]
        rest = lambda f: 1 - math.prod(1 - xg(s) for s in ss if s["f"] >= f)
        first = ss[0] if ss else None
        net = 264 if PK[3 * b + 1] > 0 else -264
        if abs(PK[3 * b + 1]) < 60:
            net = 264 if PK[3 * min(a + 20, N - 1) + 1] > 0 else -264
        dist = lambda x, y: math.hypot(x, net - y) * FT
        c = after(b, 1 - t, {})                                                           # what the other team made of it after the visit
        odd = e.get("odd") or [0, 0]
        out["visit"].append(dict(g=name, t=t, n=sum(1 for p in ps if not first or p["f"] < first["f"]), att=bool(ss), x1=xg(first) if first else 0, tot=rest(a),
                                 goal=sum(s["result"] == "goal" for s in ss), back=c["for15"], backG=c["forG15"], odd=odd[0] > odd[1]))
        for s in ss:
            out["shot"].append(dict(g=name, t=t, type=s["type"], d=dist(s["x"], s["y"]), x=xg(s), goal=s["result"] == "goal"))
        for p in ps:
            if p.get("toZone") == "att" or abs(p["y1"]) > 89:
                d = dist(p["x1"], p["y1"])
                if p["result"] == "one-timer":
                    s = next((s for s in ss if s["kind"] == "one-timer" and abs(s["f"] - p["known"]) <= 3), None)
                    if s:
                        out["rec"].append(dict(g=name, t=t, how="one-timer", d=dist(s["x"], s["y"]), now=xg(s), rest=rest(p["known"] - 3), goal=any(q["result"] == "goal" for q in ss if q["f"] >= p["known"] - 3)))
                elif p["result"] == "completed":
                    out["rec"].append(dict(g=name, t=t, how="kept", d=d, now=0, rest=rest(p["known"]), goal=any(q["result"] == "goal" for q in ss if q["f"] >= p["known"])))
        f = a
        while f <= b:
            k = O[f]
            if not (0 <= k < 12 and k // 6 == t and R[f * K + k] != "0"):
                f += 1
                continue
            g0 = f
            while f <= b and O[f] == k:
                f += 1
            g1 = f - 1
            if T[g1] - T[g0] < 100:
                continue
            p = next((p for p in ps if abs(p["f"] - g1) <= 8), None)
            s = next((s for s in ss if abs(s["f"] - g1) <= 8), None)
            out["touch"].append(dict(g=name, t=t, how="pass" if p and not s else "kept", d=dist(PK[3 * g0], PK[3 * g0 + 1]), rest=rest(g0),
                                     goal=any(q["result"] == "goal" for q in ss if q["f"] >= g0)))
    return out


def ci(rows, stat, n=1500):
    """A 95% range of stat(rows), whole games resampled."""
    by = defaultdict(list)
    for r in rows:
        by[r["g"]].append(r)
    ks, rng, v = list(by), random.Random(1), []
    for _ in range(n):
        x = stat([r for k in rng.choices(ks, k=len(ks)) for r in by[k]])
        if x == x:
            v.append(x)
    v.sort()
    return (v[int(.025 * len(v))], v[int(.975 * len(v)) - 1]) if v else (float("nan"),) * 2


def diff(rows, a, b, val):
    q = lambda R: mean([val(r) for r in R if a(r)]) - mean([val(r) for r in R if b(r)])
    lo, hi = ci(rows, q)
    return f"{q(rows):+.3f} ({lo:+.3f} to {hi:+.3f})"


def report(A, label):
    print(f"\n## {label}: {len({r['g'] for r in A['visit']})} games")
    net = lambda w: (lambda r: r[f"for{w}"] - r[f"ag{w}"])
    G = A["goalie"]
    lost = lambda q: f"{sum(r['got'] == 'them' for r in q)} ({100 * mean([r['got'] == 'them' for r in q]):.0f}%)"

    def row(n, q):
        if q:
            print(f"| {n} | {len(q)} | {lost(q) if 'got' in q[0] else '-'} | " + " | ".join(
                f"{mean([r[f'for{w}'] for r in q]):.3f} / {mean([r[f'ag{w}'] for r in q]):.3f} | {mean([net(w)(r) for r in q]):+.3f} | {sum(r[f'forG{w}'] for r in q)}-{sum(r[f'agG{w}'] for r in q)}" for w in WIN) + " |")
    print("\n### Goalie passes\n\n| | Number | Lost | xG for / against, 15 game s | Net | Goals | 25 game s | Net | Goals |\n|---|---|---|---|---|---|---|---|---|")
    ps = [r for r in G if r["kind"] == "pass" and r["len"] is not None]
    bands = (("under 20 ft up ice", -999, 20), ("20-40", 20, 40), ("40-60", 40, 60), ("60 or more", 60, 999))
    row("all passes", ps)
    for n, lo, hi in bands:
        row(n, [r for r in ps if lo <= r["len"] < hi])
    for n, lo, hi in (("opponent within 15 ft", 0, 15), ("15-30 ft", 15, 30), ("30+ ft", 30, 999)):
        row(n, [r for r in ps if lo <= r["near"] < hi])
    for w in WIN:
        print(f"\n20-60 ft less under 20 ft, net xG in {w} game s: {diff(ps, lambda r: 20 <= r['len'] < 60, lambda r: r['len'] < 20, net(w))};  60+ less under 20: {diff(ps, lambda r: r['len'] >= 60, lambda r: r['len'] < 20, net(w))}")
    print("\n### The goalie's puck or a faceoff in his end\n\n| | Number | Lost | xG for / against, 15 game s | Net | Goals | 25 game s | Net | Goals |\n|---|---|---|---|---|---|---|---|---|")
    fl, fo = [r for r in G if r["kind"] == "flip"], A["faceoff"]
    row("flips", fl); row("flips lost", [r for r in fl if r["got"] == "them"]); row("passes and flips lost past his own blue line", [r for r in G if r["away"]])
    row("passes lost in his own end", [r for r in G if r["got"] == "them" and not r["away"]])
    row("faceoffs in the end defended", fo); row("... won", [r for r in fo if r["won"]]); row("... lost", [r for r in fo if not r["won"]])
    both = [dict(r, src="g") for r in G] + [dict(r, src="f") for r in fo]
    for w in WIN:
        print(f"\nany goalie pass or flip less a faceoff, net xG in {w} game s: {diff(both, lambda r: r['src'] == 'g', lambda r: r['src'] == 'f', net(w))}"
              + (f";  a flip less a faceoff: {diff(both, lambda r: r['src'] == 'g' and r['kind'] == 'flip', lambda r: r['src'] == 'f', net(w))}" if fl else ""))
    print("\n### A pass received in the attacking zone: one-timed or kept\n\n| Feet from the net | One-timed | xG of it | rest of the visit | led to a goal | Kept | rest of the visit | led to a goal | One-timed less kept |\n|---|---|---|---|---|---|---|---|---|")
    for n, lo, hi in (("under 20", 0, 20), ("20-27", 20, 27), ("27-34", 27, 34), ("34-45", 34, 45), ("45 or more", 45, 999)):
        q = [r for r in A["rec"] if lo <= r["d"] < hi]
        o, k = [r for r in q if r["how"] == "one-timer"], [r for r in q if r["how"] == "kept"]
        if o and k:
            print(f"| {n} | {len(o)} | {mean([r['now'] for r in o]):.3f} | {mean([r['rest'] for r in o]):.3f} | {100 * mean([r['goal'] for r in o]):.0f}% | {len(k)} | {mean([r['rest'] for r in k]):.3f} | {100 * mean([r['goal'] for r in k]):.0f}% | "
                  + diff(q, lambda r: r["how"] == "one-timer", lambda r: r["how"] == "kept", lambda r: r["rest"]) + " |")
    print("\n### Attempts by kind and distance (feet): number, goals, xG each\n")
    for ty in ("one-timer", "wrist shot", "slapshot"):
        print(f"- {ty}: " + "; ".join(f"{n}: {len(q)}, {sum(r['goal'] for r in q)} goals ({100 * mean([r['goal'] for r in q]):.0f}%), {mean([r['x'] for r in q]):.2f}" for n, lo, hi in (("<20", 0, 20), ("20-34", 20, 34), ("34+", 34, 999))
                                       for q in [[r for r in A["shot"] if r["type"] == ty and lo <= r["d"] < hi]] if q))
    print("\n### Passes before the first attempt, a visit to the zone\n\n| Passes | Visits | With an attempt | xG of the first attempt | xG a visit | Goals a visit | xG back within 15 game s | Net |\n|---|---|---|---|---|---|---|---|")
    V = A["visit"]
    for n, f in (("all", lambda n: True), ("0", lambda n: n == 0), ("1", lambda n: n == 1), ("2", lambda n: n == 2), ("3 or more", lambda n: n >= 3)):
        q = [r for r in V if f(r["n"])]
        if q:
            print(f"| {n} | {len(q)} | {100 * mean([r['att'] for r in q]):.0f}% | {mean([r['x1'] for r in q if r['att']]):.3f} | {mean([r['tot'] for r in q]):.3f} | {mean([r['goal'] for r in q]):.3f} | {mean([r['back'] for r in q]):.3f} | {mean([r['tot'] - r['back'] for r in q]):+.3f} |")
    print("\npasses a visit " + f"{mean([r['n'] for r in V]):.2f}; one or more passes less none, xG a visit: {diff(V, lambda r: r['n'] >= 1, lambda r: r['n'] == 0, lambda r: r['tot'])}"
          + f";  two or more less one: {diff(V, lambda r: r['n'] >= 2, lambda r: r['n'] == 1, lambda r: r['tot'])}")
    print(f"not odd-man entries only: one or more less none {diff([r for r in V if not r['odd']], lambda r: r['n'] >= 1, lambda r: r['n'] == 0, lambda r: r['tot'])}")
    print("\n### A man with the puck in the zone: he passed, or kept it (shot or lost it)\n\n| Feet from the net when he got it | Passed | rest of the visit | Kept | rest of the visit | Passed less kept |\n|---|---|---|---|---|---|")
    for n, lo, hi in (("all", 0, 999), ("under 20", 0, 20), ("20-34", 20, 34), ("34-50", 34, 50), ("50 or more", 50, 999)):
        q = [r for r in A["touch"] if lo <= r["d"] < hi]
        a, b = [r for r in q if r["how"] == "pass"], [r for r in q if r["how"] == "kept"]
        if a and b:
            print(f"| {n} | {len(a)} | {mean([r['rest'] for r in a]):.3f} | {len(b)} | {mean([r['rest'] for r in b]):.3f} | {diff(q, lambda r: r['how'] == 'pass', lambda r: r['how'] == 'kept', lambda r: r['rest'])} |")


def main():
    a = sys.argv[1:]
    system = a.pop(0)
    team = a.pop(a.index("--team") + 1).split(",") if "--team" in a else None
    a = [x for x in a if x != "--team"]
    folder = a[0] if a else Path(os.environ.get("NHL94_HOME") or ".") / "matches"
    A, ab = defaultdict(list), {}
    for name, m in games(system, folder):
        ab[name] = m["abbr"]
        for k, v in measure(name, m).items():
            A[k] += v
        print(name, file=sys.stderr)
    print("games:", len(ab), "| teams:", dict(Counter(x for v in ab.values() for x in v)))
    report(A, f"{system}, both sides")
    if team:
        for lab, f in ((f"{'/'.join(team)} only", True), ("their opponents", False)):
            report({k: [r for r in v if any(x in team for x in ab[r["g"]]) and (ab[r["g"]][r["t"]] in team) == f] for k, v in A.items()}, f"{system}, {lab}")


if __name__ == "__main__":
    main()
