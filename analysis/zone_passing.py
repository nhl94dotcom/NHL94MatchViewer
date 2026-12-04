"""Passing too much in the attacking zone? (both systems, --snes for the SNES; 2026-12-04, the user: "it feels like I'm passing too much in the opposing zone").

  python analysis/zone_passing.py OUT.jsonl FOLDER_OR_FILE ... [--snes]          a line per spell
  python analysis/zone_passing.py report OUT.jsonl [--who=FILE]

A spell: a person's team has the puck in the attacking zone (within 180 units of the goal line) until the other side has it, the puck leaves the zone, play stops or the team shoots (so a rebound starts a new spell).
Loose pucks in between belong to the spell.  n: passes tried in it (a one-timer's pass counts).  end: shot (xG, goal), picked off (the last thing was a pass that went to the other side), lost (any other way), out
(left the zone with it or loose), stopped.  steps: at each time a man gets the puck (the start, then after each completed pass) what he did next: shot, pass, lost, other, and the rest of the spell's xG.
lead: the team's goals less the other's at the start."""
import json
import sys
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
    P = np.array(m["puck"], float).reshape(N, 3)
    own, clock, per = np.array(m["owner"]), np.array(m["clock"]), np.array(m["period"])
    live = np.zeros(N, bool)
    live[33:-33] = (clock[66:] != clock[:-66]) & (per[66:] == per[:-66])
    shots = sorted((s for s in m["shotList"] if s["team"] in (0, 1) and s["f"] < N), key=lambda s: s["f"])
    goals = [(g["f"], g["team"]) for g in m["goals"]]
    out = []
    for tm in (0, 1):
        ps = [p for p in m["passes"] if p["team"] == tm and p["f"] < N]
        mine = [s for s in shots if s["team"] == tm]
        f = 40
        while f < N - 40:
            if not live[f] or own[f] < 0 or own[f] // 6 != tm:
                f += 1
                continue
            e = own_end(m, f, 1 - tm)
            d = lambda i: NET - e * P[i, 1]
            if e is None or d(f) >= 180 or m["role"][f * K + own[f]] == "0":
                f += 1
                continue
            g, end = f, None
            nxt = next((s for s in mine if s["f"] >= f - 2), None)
            while g < N - 2:
                g += 1
                if nxt is not None and g >= nxt["f"]:
                    end = "shot"
                elif not live[g]:
                    end = "stopped"
                elif own[g] >= 0 and own[g] // 6 != tm:
                    end = "lost"
                elif d(g) > 188:
                    end = "out"
                if end:
                    break
            q = [p for p in ps if f - 1 <= p["f"] <= g + 2 and p["result"] != "pass shot"]
            if end == "lost" and q and q[-1]["result"] not in ("completed", "one-timer"):
                end = "picked off"
            x = 0 if end != "shot" or nxt["result"] == "blocked" else nxt.get("xg") or 0
            steps, at = [], f
            for p in q:
                steps.append(["pass", p["result"] in ("completed", "one-timer"), round(float(t[p["f"]] - t[at]), 2)])
                at = p["f"]
            steps.append([end if end in ("shot", "lost") else "other", end == "shot", round(float(t[g] - t[at]), 2)])
            sc = [sum(1 for a, b in goals if b == z and a < f) for z in (tm, 1 - tm)]
            after = sum((0 if s["result"] == "blocked" else s.get("xg") or 0) for s in shots if s["team"] == 1 - tm and 0 <= t[min(N - 1, s["f"])] - t[g] <= 6 and per[s["f"]] == per[g])
            if t[g] - t[f] > 0.1:
                out.append(dict(source=source, name=name, team=tm, n=len(q), done=sum(p["result"] in ("completed", "one-timer") for p in q), end=end, sec=round(float(t[g] - t[f]), 2), xg=round(x, 3), goal=bool(end == "shot" and nxt["result"] == "goal"),
                                kind=nxt["kind"] if end == "shot" else None, against=round(after, 3), lead=sc[0] - sc[1], period=int(per[f]), steps=steps))
            f = g + 1
    score = [sum(b == z for _, b in goals) for z in (0, 1)]
    for o in out:
        o["final"] = score[o["team"]] - score[1 - o["team"]]
    return out


def report(args):
    who = json.loads(Path(next(a[6:] for a in args if a.startswith("--who="))).read_text()) if any(a.startswith("--who=") for a in args) else {}
    E = [json.loads(x) for a in args if not a.startswith("--") for x in open(a)]
    for e in E:
        e["who"] = (who.get(e["name"]) or [None, None])[e["team"]]
    rng = np.random.default_rng(0)
    m = lambda v: float(np.mean(v)) if len(v) else float("nan")

    def boot(z, f, n=600):
        G = {}
        for e in z:
            G.setdefault(e["name"], []).append(e)
        g = list(G.values())
        v = [f([e for i in rng.integers(0, len(g), len(g)) for e in g[i]]) for _ in range(n)]
        return np.nanpercentile(v, [2.5, 97.5])

    def line(label, z):
        if len(z) < 15:
            return print(f"  {label:30}{len(z):5}")
        net = lambda q: m([e["xg"] - e["against"] for e in q])
        lo, hi = boot(z, net, 300)
        sh = [e for e in z if e["end"] == "shot"]
        print(f"  {label:30}{len(z):5} | " + " ".join(f"{100 * m([e['end'] == k for e in z]):3.0f}" for k in ("shot", "picked off", "lost", "out", "stopped")) + f" | {m([e['xg'] for e in sh]):.2f} {100 * m([e['goal'] for e in z]):4.1f} | {m([e['xg'] for e in z]):.3f} {m([e['against'] for e in z]):.3f} "
              f"{net(z):+.3f} ({lo:+.3f} to {hi:+.3f}) | {m([e['n'] for e in z]):.2f} {m([e['sec'] for e in z]):.1f} {60 * sum(e['n'] for e in z) / sum(e['sec'] for e in z):.1f} {60 * sum(e['xg'] for e in z) / sum(e['sec'] for e in z):.2f}")
    print("times | shot, picked off, lost, out, stopped (%) | xG a shot, goals per 100 spells | xG a spell, against in the 15 game s after, net (95%) | passes a spell, seconds (real), passes a minute, xG a minute in the zone")
    sets = [("everyone", E)] + ([("the user", [e for e in E if e["who"] == "U"]), ("everyone else", [e for e in E if e["who"] != "U"])] if who else [])
    for title, Z in sets:
        print(f"\n== {title}, {len({e['name'] for e in Z})} games")
        line("all", Z)
        for k in range(4):
            line(f"{k} passes" if k < 3 else "3 or more", [e for e in Z if (e["n"] == k if k < 3 else e["n"] >= 3)])
        print("  from each time a man gets it (0: the spell's start, 1: after one completed pass ...): he shot / passed / lost it / other; a pass got there; the rest of the spell: ends in a shot, xG")
        for k in range(5):
            a = [(e, e["steps"][k]) for e in Z if len(e["steps"]) > k and all(s[0] == "pass" and s[1] for s in e["steps"][:k])]
            if len(a) >= 15:
                print(f"    {k}: {len(a):5} | " + " / ".join(f"{100 * m([s[0] == x for _, s in a]):.0f}" for x in ("shot", "pass", "lost", "other")) + f" | {100 * m([s[1] for _, s in a if s[0] == 'pass']):.0f}% | {100 * m([e['end'] == 'shot' for e, _ in a]):.0f}% {m([e['xg'] for e, _ in a]):.3f}"
                      f" || when he passed {m([e['xg'] for e, s in a if s[0] == 'pass']):.3f}, when he didn't {m([e['xg'] for e, s in a if s[0] != 'pass']):.3f}")
        print("  passed (again) less didn't, those who one-timed it left out (that was settled by the pass before): xG the rest of the spell; net of xG against after it (95%, whole games drawn)")
        for k in range(3):
            a = [e for e in Z if len(e["steps"]) > k and all(s[0] == "pass" and s[1] for s in e["steps"][:k]) and not (k and len(e["steps"]) == k + 1 and e["kind"] == "one-timer")]
            for lab, v in (("xG", lambda e: e["xg"]), ("net", lambda e: e["xg"] - e["against"])):
                f = lambda q: m([v(e) for e in q if e["steps"][k][0] == "pass"]) - m([v(e) for e in q if e["steps"][k][0] != "pass"])
                lo, hi = boot(a, f)
                print(f"    after {k} passes, {lab:4} passed {m([v(e) for e in a if e['steps'][k][0] == 'pass']):.3f} ({sum(e['steps'][k][0] == 'pass' for e in a)})  didn't {m([v(e) for e in a if e['steps'][k][0] != 'pass']):.3f} ({sum(e['steps'][k][0] != 'pass' for e in a)})  difference {f(a):+.3f} ({lo:+.3f} to {hi:+.3f})")
        if title != "everyone":
            for lab, f in (("won", lambda e: e["final"] > 0), ("lost the game", lambda e: e["final"] < 0), ("won, score within one", lambda e: e["final"] > 0 and abs(e["lead"]) <= 1), ("lost, score within one", lambda e: e["final"] < 0 and abs(e["lead"]) <= 1),
                           ("leading", lambda e: e["lead"] > 0), ("tied", lambda e: e["lead"] == 0), ("behind", lambda e: e["lead"] < 0)):
                line(lab, [e for e in Z if f(e)])
        if title == "the user":
            G = {}
            for e in Z:
                G.setdefault(e["name"], []).append(e)
            for lab, f in (("passes a spell", lambda q: m([e["n"] for e in q])), ("share of spells with 3 or more", lambda q: m([e["n"] >= 3 for e in q])), ("share with none", lambda q: m([e["n"] == 0 for e in q])), ("spells ending picked off", lambda q: m([e["end"] == "picked off" for e in q])),
                           ("spells ending in a shot", lambda q: m([e["end"] == "shot" for e in q])), ("xG a spell", lambda q: m([e["xg"] for e in q]))):
                w, l = [np.array([f(q) for q in G.values() if (q[0]["final"] > 0) == s]) for s in (True, False)]
                d = [rng.choice(w, len(w)).mean() - rng.choice(l, len(l)).mean() for _ in range(3000)]
                print(f"  game by game: {lab:32} won {w.mean():.3f} ({len(w)})  lost {l.mean():.3f} ({len(l)})  difference {w.mean() - l.mean():+.3f} ({np.percentile(d, 2.5):+.3f} to {np.percentile(d, 97.5):+.3f})")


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
