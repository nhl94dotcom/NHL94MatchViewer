"""Pucks lost on a defender's rub (2026-12-02, the user: "I coughed up the puck on defender rubs a lot more frequently than I
should have"), Genesis. A skater's carry that ends with no shot or pass, no check counted on him and no fall, and no poke or
hook near the puck, while an opposing skater is up against him or takes it with his stick: the converter's `bumps` (skater) and
`steals` (the game's own stick steal; a steal off a poke or hook is counted apart). Both teams measured the same way:
- how many, per 100 game s of skaters carrying the puck, and per 100 game s of it in contact (an opposing skater within TOUCH);
- who, in which zone, the side of him the defender was on, his speed, how long he had carried it, the person's skater or not;
- who had it next, and the shots and goals against within 12.5 game s;
- the same rates for each side of every recorded game with people on both sides (the bot's left out): where this set falls.

python analysis/rub_study.py TEAM TEAM <match> ...   (prints)"""
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
import export_match as X  # noqa: E402
from share_game import load_js_object  # noqa: E402

K, GS = 12, 2.5
TOUCH = 22
DIRS = [Path.home() / "Documents" / "NHL94 Viewer" / "matches"]


def load(name):
    p = DIRS[0] / f"{name}.js"
    return json.loads(load_js_object(p))


def measure(m):
    """Per side: carrying time, time in contact, and the losses."""
    t, own, A, P = m["t"], m["owner"], m["anim"], m["puck"]
    act = X.actions(m)
    sticks = act["poke"] | act["hook"]
    anim = lambda i, k: A[(i * K + k) * 4:(i * K + k) * 4 + 4]
    pos = lambda i, k: (m["pos"][(i * K + k) * 2], m["pos"][(i * K + k) * 2 + 1])
    rid = lambda i, k: (lambda v: v if v < 35 else -1)(int(m["roster"][i * K + k], 36))
    out = [dict(carry=0.0, touch=0.0, person=0.0, by=defaultdict(float), tby=defaultdict(float), rubs=[], pokes=0, hits=0, carries=0) for _ in (0, 1)]
    for i in range(1, len(t)):
        k, dt = own[i], t[i] - t[i - 1]
        if k < 0 or k > 11 or dt > 200 or m["clock"][i] == 0 or m["role"][i * K + k] in "0x":
            continue
        s, g = out[k // 6], dt / 1000 * GS
        s["carry"] += g
        s["by"][rid(i, k)] += g
        s["person"] += g * (m["ctrl"][i] >> k & 1)
        s["carries"] += own[i - 1] != k
        a = pos(i, k)
        lo = 6 * (1 - k // 6)
        if min((math.dist(a, pos(i, j)) for j in range(lo, lo + 6) if m["role"][i * K + j] not in "0x"), default=99) <= TOUCH:
            s["touch"] += g
            s["tby"][rid(i, k)] += g
    ev = {}
    for b in m.get("bumps", []):
        if b["kind"] == "skater":
            ev[b["f"]] = (b["team"], b["idx"], b["by"], "bump")
    for f, k in m.get("steals", []):
        q = f
        while q > max(0, f - 6) and not (0 <= own[q] < 12 and own[q] // 6 != k // 6):
            q -= 1
        c = own[q]
        if not (0 <= c < 12) or c // 6 == k // 6 or m["role"][q * K + c] in "0x" or m["role"][f * K + k] == "0":
            continue
        poke = any(anim(z, k) in sticks for z in range(max(0, f - 25), min(len(t), f + 3)))
        near = [z for z in ev if abs(z - f) <= 12]
        if poke:
            out[c // 6]["pokes"] += 1
            for z in near:
                del ev[z]
            continue
        for z in near:
            del ev[z]
        ev[q + 1] = (c // 6, rid(q, c), rid(f, k), "stick steal")
    for f, (team, who, by, how) in sorted(ev.items()):
        k = own[f - 1]
        if not 0 <= k < 12:
            continue
        j = next((j for j in range(12) if j // 6 != team and rid(f, j) == by), None)
        st = f - 1
        while st > 0 and own[st - 1] == k:
            st -= 1
        b = max(0, f - 13)
        vx, vy = pos(f - 1, k)[0] - pos(b, k)[0], pos(f - 1, k)[1] - pos(b, k)[1]
        sp = math.hypot(vx, vy) / max((t[f - 1] - t[b]) / 1000, .05)
        side = "?"
        if j is not None:
            dx, dy = pos(f - 1, j)[0] - pos(f - 1, k)[0], pos(f - 1, j)[1] - pos(f - 1, k)[1]
            c = (vx * dx + vy * dy) / max(math.hypot(vx, vy) * math.hypot(dx, dy), 1e-6)
            side = "standing" if sp < 15 else "ahead" if c > .7 else "behind" if c < -.3 else "beside"
        up = 1 if (m["period"][f] % 2 == 0) == (team == 0) else -1
        y = P[3 * f + 1] * up
        nxt = next((own[z] for z in range(f, min(len(t), f + 400)) if 0 <= own[z] < 12 and t[z] - t[f] > 60), -1)
        own_again = nxt // 6 == team if nxt >= 0 else None
        end = t[f] + 5000
        sh = [s for s in m["shotList"] if s["team"] != team and s["f"] > f and t[s["f"]] <= end]
        gl = [g for g in m["goals"] if g["team"] != team and g["f"] > f and t[g["f"]] <= end + 800]
        crowd = sum(1 for z in range(12) if z // 6 != team and m["role"][f * K + z] not in "0x" and math.dist(pos(f - 1, z), pos(f - 1, k)) <= 45)
        out[team]["rubs"].append(dict(f=f, period=m["period"][f] + 1, clock=m["clock"][f], who=who, by=by, how=how, held=(t[f] - t[st]) / 1000 * GS, speed=sp, side=side,
                                      zone="att" if y > 88 else "def" if y < -88 else "neu", person=bool(m["ctrl"][f - 1] >> k & 1), kept=own_again,
                                      shots=len(sh), xg=sum(s.get("xg") or 0 for s in sh), goal=len(gl), near=crowd, x=P[3 * f], y=y,
                                      bypad=bool(j is not None and m["ctrl"][f] >> j & 1)))
    return out


def name(m, t, i):
    r = m["rosters"][t]
    r = r if isinstance(r, list) else list(r.values())
    return r[i]["name"].split()[-1] if 0 <= i < len(r) and isinstance(r[i], dict) else str(i)


def main():
    teams, names = sys.argv[1:3], sys.argv[3:]
    S = {a: [] for a in teams}
    tag = {}
    for n in names:
        m = load(n)
        r = measure(m)
        for a in teams:
            t = m["abbr"].index(a)
            S[a].append((m, t, r[t]))
    print("per game: rubs lost to the other side / all rubs; per 100 game s carried")
    for a in teams:
        print(a, " ".join(f"{sum(x['kept'] is not True for x in r['rubs'])}/{len(r['rubs'])}" for _, _, r in S[a]))
        R = [x for _, _, r in S[a] for x in r["rubs"]]
        L = [x for x in R if x["kept"] is not True]
        carry, touch = sum(r["carry"] for *_, r in S[a]), sum(r["touch"] for *_, r in S[a])
        print(f"  carried {carry:.0f} game s ({sum(r['person'] for *_, r in S[a]) / carry:.0%} the person's skater), in contact {touch:.0f} ({touch / carry:.0%}), carries {sum(r['carries'] for *_, r in S[a])}; "
              f"rubs {len(R)} = {100 * len(R) / carry:.2f} per 100 carried, {100 * len(R) / touch:.2f} per 100 in contact; puck lost for good {len(L)}; stick steals off pokes {sum(r['pokes'] for *_, r in S[a])}")
        for key in ("how", "zone", "side", "person", "bypad", "near"):
            print("  ", key, dict(Counter(x[key] for x in R)))
        h = sorted(x["held"] for x in R)
        print("   held before, game s: median", round(h[len(h) // 2], 1), "over 5:", sum(x > 5 for x in h), "| after a loss: shots", sum(x["shots"] for x in L), "xG", round(sum(x["xg"] for x in L), 2), "goals", sum(x["goal"] for x in L))
        by, tb, lost, carr = Counter(), Counter(), Counter(), Counter()
        for m, t, r in S[a]:
            for i, v in r["by"].items():
                by[name(m, t, i)] += v
            for i, v in r["tby"].items():
                tb[name(m, t, i)] += v
            for x in r["rubs"]:
                lost[name(m, t, x["who"])] += 1
                carr[name(m, 1 - t, x["by"])] += 1
        print("   by carrier (rubs, game s carried, per 100, in contact share):", "; ".join(f"{p} {lost[p]}, {v:.0f}, {100 * lost[p] / v:.2f}, {tb[p] / v:.0%}" for p, v in by.most_common(7)))
        print("   taken by:", dict(carr.most_common(7)))
        for (m, t, r), g in zip(S[a], range(1, 9)):
            for x in r["rubs"]:
                if x["goal"]:
                    print(f"   GOAL: game {g} P{x['period']} {x['clock'] // 60}:{x['clock'] % 60:02d} {name(m, t, x['who'])} to {name(m, 1 - t, x['by'])} {x['how']} {x['zone']} {x['side']} held {x['held']:.1f} person {x['person']}")
    # the norm: every side of every recorded people's game (this set left out)
    rates = []
    for p in sorted(DIRS[0].glob("20*.js")):
        if p.stem in names:
            continue
        sm = json.loads((p.parent / f"{p.stem}.summary.json").read_text(encoding="utf-8")) if (p.parent / f"{p.stem}.summary.json").exists() else {}
        m = json.loads(load_js_object(p))
        if m.get("system") != "genesis" or sm.get("bot"):
            continue
        r = measure(m)
        if min(x["person"] for x in r) < 60:
            continue
        for s, t in zip(r, (0, 1)):
            rates.append((100 * len(s["rubs"]) / max(s["carry"], 1), s["touch"] / max(s["carry"], 1), 100 * len(s["rubs"]) / max(s["touch"], 1), len(s["rubs"]), p.stem, m["abbr"][t], 100 * sum(x["kept"] is not True for x in s["rubs"]) / s["carry"]))
    print("\nother recorded games' sides:", len(rates))
    for c, lab in ((0, "rubs per 100 carried"), (6, "lost for good per 100 carried"), (1, "share of carrying in contact"), (2, "rubs per 100 in contact"), (3, "rubs a game")):
        v = sorted(x[c] for x in rates)
        q = lambda f: v[int(f * (len(v) - 1))]
        line = f"{lab}: 10th {q(.1):.2f}, 25th {q(.25):.2f}, median {q(.5):.2f}, 75th {q(.75):.2f}, 90th {q(.9):.2f}, mean {sum(v) / len(v):.2f}; this set: "
        for a in teams:
            d = [(100 * len(r["rubs"]) / r["carry"], r["touch"] / r["carry"], 100 * len(r["rubs"]) / r["touch"], len(r["rubs"]), 0, 0, 100 * sum(x["kept"] is not True for x in r["rubs"]) / r["carry"])[c] for *_, r in S[a]]
            line += f"{a} " + " ".join(f"{x:.2f}" for x in d) + f" (mean {sum(d) / len(d):.2f}) "
        print(line)


if __name__ == "__main__":
    main()
