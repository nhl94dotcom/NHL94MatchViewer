"""How a controller was played (Genesis): the hands and the habits of one side of a game beside the other, and beside the people's recorded games
(2026-12-02, for a game site's own bot, which plays as controller 2). From the pad bytes and the positions of a match file:
- directions: share of play with none held, changes a second, how long one is held; buttons: how long B and C are held, presses a minute of play;
- what C meant without the puck: how far the nearest opponent was at the press, the share at the carrier, the share after the whistle;
- B without the puck: presses a minute, whether control moved to another skater within 0.25 s;
- steering without the puck (a skater): share of steering time within one of the eight directions of the puck, of where it will be in half
  a second, of his own goal;
- with the puck (a skater): how long he carries it, share of steering at the net he attacks, changes a second, what ended it
- the goalie: share of the time the other side has the puck in his end that the person has the goalie
Seconds here are real: these are the hands, not the game clock.
python analysis/bot_quirks.py MATCH.js [MATCH.js ...]      a table a game, home | away
python analysis/bot_quirks.py --people FOLDER [N]          the range over the people's sides of the Genesis games there (aggregates only)"""
import json
import math
import statistics as S
import sys
from collections import Counter
from pathlib import Path

DIRS = {1: (0, 1), 2: (0, -1), 4: (-1, 0), 8: (1, 0), 5: (-1, 1), 9: (1, 1), 6: (-1, -1), 10: (1, -1)}
B, C, A = 16, 32, 64


def load(p):
    s = Path(p).read_text(encoding="utf-8")
    return json.loads(s[s.index("{"):s.rindex("}") + 1])


def med(v, d=0):
    return round(S.median(v), d) if v else None


def spread(v):
    if len(v) < 5:
        return None
    a = S.quantiles(v, n=10)
    return f"{S.median(v):.0f} [{a[0]:.0f}-{a[8]:.0f}]"


def angle(dx, dy, ex, ey):
    a, b = math.hypot(dx, dy), math.hypot(ex, ey)
    return 180 if not a or not b else math.degrees(math.acos(max(-1, min(1, (dx * ex + dy * ey) / a / b))))


def side(m, team):
    pad = m["pad"] if m["padTeam"] == team else m["pad2"] if m.get("pad2Team", -1) == team else None
    if not pad:
        return None
    t, n, clock, ctrl, owner, pos, puck, per = m["t"], len(m["t"]), m["clock"], m["ctrl"], m["owner"], m["pos"], m["puck"], m["period"]
    mine = range(6) if team == 0 else range(6, 12)
    his = range(6, 12) if team == 0 else range(6)
    mask = 63 << (0 if team == 0 else 6)
    role = m["role"]
    # in play: the clock moves within half a second either side
    live, j0, j1 = [False] * n, 0, 0
    for i in range(n):
        while t[i] - t[j0] > 500:
            j0 += 1
        while j1 < n - 1 and t[j1] - t[i] < 500:
            j1 += 1
        live[i] = clock[j0] != clock[j1] and per[j0] == per[j1] and t[j1] - t[j0] < 1500
    P = lambda i, k: (pos[24 * i + 2 * k], pos[24 * i + 2 * k + 1])
    U = lambda i: (puck[3 * i], puck[3 * i + 1])
    who = []
    for c in ctrl:
        k = [q for q in mine if c >> q & 1]
        who.append(k[0] if k else -1)
    goalie = lambda i, k: role[12 * i + k] in "0G"
    r = {}
    dt = [min(60, t[i + 1] - t[i]) if i + 1 < n else 0 for i in range(n)]
    play = sum(d for d, l in zip(dt, live) if l) / 1000
    r["minutes of play"] = round(play / 60, 1)
    # directions
    none, holds, changes, st = 0, [], 0, 0
    for i in range(1, n):
        if live[i]:
            none += dt[i] if not pad[i] & 15 else 0
        if pad[i] & 15 != pad[i - 1] & 15:
            if live[i]:
                changes += 1
                if pad[i - 1] & 15:
                    holds.append(t[i] - t[st])
            st = i
    r["no direction held, % of play"] = round(100 * none / 1000 / play)
    r["direction changes a second"] = round(changes / play, 1)
    r["a direction held, ms"] = spread(holds)
    r["  under 60 ms, %"] = round(100 * sum(h < 60 for h in holds) / len(holds))
    r["  over 1 s, %"] = round(100 * sum(h > 1000 for h in holds) / len(holds), 1)
    # presses
    for name, bit in (("B", B), ("C", C), ("A", A)):
        down, lens, gaps, at = None, [], [], []
        for i in range(1, n):
            if pad[i] & bit and not pad[i - 1] & bit:
                if at:
                    gaps.append(t[i] - t[at[-1]])
                at.append(i)
                down = i
            elif not pad[i] & bit and pad[i - 1] & bit and down is not None:
                lens.append(t[i] - t[down])
        r[f"{name} presses in play, a minute"] = round(sum(live[i] for i in at) / play * 60, 1)
        r[f"{name} held, ms"] = spread(lens)
        r[f"{name} pressed again within 0.5 s: after, ms"] = spread([g for g in gaps if g < 500])
        if name == "B":
            b_at = at
        if name == "C":
            c_at = at
    r["B with the clock stopped, presses"] = sum(not live[i] for i in b_at)
    r["C with the clock stopped, presses"] = sum(not live[i] for i in c_at)
    has = lambda i: owner[i] in mine
    # C without the puck: how near
    near, car = [], 0
    for i in c_at:
        k = who[i]
        if k < 0 or not live[i] or has(i) or goalie(i, k):
            continue
        d = sorted((math.dist(P(i, k), P(i, q)), q) for q in his)
        near.append(d[0][0])
        car += d[0][1] == owner[i]
    r["C without the puck: presses"] = len(near)
    r["  nearest opponent, units"] = spread(near)
    r["  over 40 from anyone, %"] = round(100 * sum(d > 40 for d in near) / len(near)) if near else None
    r["  the nearest is the carrier, %"] = round(100 * car / len(near)) if near else None
    # B without the puck
    nb = sw = 0
    for i in b_at:
        if not live[i] or has(i) or who[i] < 0:
            continue
        nb += 1
        j = i
        while j < n - 1 and t[j] - t[i] < 250:
            j += 1
        sw += who[j] != who[i]
    r["B without the puck, a minute"] = round(nb / play * 60, 1)
    r["  moved to another skater, %"] = round(100 * sw / nb) if nb else None
    # steering without the puck
    tot = to_puck = to_lead = home = 0
    up = lambda i: 1 if (per[i] % 2 == 0) == (team == 0) else -1
    for i in range(0, n - 40):
        k = who[i]
        d = DIRS.get(pad[i] & 15)
        if not live[i] or k < 0 or d is None or has(i) or goalie(i, k):
            continue
        x, y = P(i, k)
        ux, uy = U(i)
        if math.hypot(ux - x, uy - y) < 25:
            continue
        j = i
        while j < n - 1 and t[j] - t[i] < 500:
            j += 1
        vx, vy = U(j)
        tot += 1
        to_puck += angle(*d, ux - x, uy - y) <= 23
        to_lead += angle(*d, vx - x, vy - y) <= 23
        home += angle(*d, -x, -up(i) * 256 - y) <= 23
    r["chasing: steering straight at the puck, %"] = round(100 * to_puck / tot)
    r["  at where it is half a second later, %"] = round(100 * to_lead / tot)
    r["  at his own goal, %"] = round(100 * home / tot)
    # carries by a skater he controls
    lens, net, steer, ch, ct, i = [], 0, 0, 0, 0, 0
    while i < n:
        k = owner[i]
        if k in mine and who[i] == k and live[i] and not goalie(i, k):
            j = i
            while j < n - 1 and owner[j] == k and who[j] == k and live[j]:
                d = DIRS.get(pad[j] & 15)
                if d:
                    x, y = P(j, k)
                    steer += 1
                    net += angle(*d, -x, up(j) * 256 - y) <= 23
                ch += j > i and pad[j] & 15 != pad[j - 1] & 15
                j += 1
            ct += t[j] - t[i]
            lens.append((t[j] - t[i]) / 1000)
            i = j
        i += 1
    r["carries"] = len(lens)
    r["  length, s: median"] = med(lens, 1)
    r["  over 4 s, %"] = round(100 * sum(x > 4 for x in lens) / len(lens)) if lens else None
    r["  steering at the net, %"] = round(100 * net / steer) if steer else None
    r["  direction changes a second"] = round(ch / ct * 1000, 1) if ct else None
    g = tot = 0
    for i in range(n):
        if live[i] and owner[i] in his and U(i)[1] * up(i) < -80:
            tot += dt[i]
            g += dt[i] if who[i] >= 0 and goalie(i, who[i]) else 0
    r["their puck in his end: he has the goalie, %"] = round(100 * g / tot) if tot else None
    # the faceoff: B or C presses in the 3 s before the puck is won, and when the last came
    cnt, last = [], []
    for f in m["faceoffs"]:
        i = j = f["f"]
        while j > 1 and t[i] - t[j] < 3000:
            j -= 1
        at = [t[i] - t[q] for q in range(j, i) if pad[q] & ~pad[q - 1] & (B | C)]
        cnt.append(len(at))
        if at:
            last.append(at[-1])
    r["faceoffs: presses before the puck is won"] = med(cnt)
    r["  the last one, ms before: standard deviation"] = round(S.pstdev(last)) if len(last) > 4 else None
    # the puck newly the other side's: the next change of direction
    react, was = [], None
    for i in range(1, n):
        if owner[i] < 0 or not live[i]:
            continue
        s_ = owner[i] in mine
        if was is not None and s_ != was:
            j = i
            while j < n - 1 and pad[j] & 15 == pad[i] & 15 and t[j] - t[i] < 1500:
                j += 1
            react.append(t[j] - t[i])
        was = s_
    r["possession changes: next direction change, ms"] = spread(react)
    r["  within 50 ms, %"] = round(100 * sum(x <= 50 for x in react) / len(react)) if react else None
    # a pass (B with the puck) followed by C: the one-timer's press
    gap = []
    for i in b_at:
        if live[i] and has(i):
            g_ = next((t[j] - t[i] for j in c_at if 0 < t[j] - t[i] < 1000), None)
            if g_ is not None:
                gap.append(g_)
    r["C after a pass, ms"] = spread(gap)
    r["  standard deviation"] = round(S.pstdev(gap)) if len(gap) > 3 else None
    # an opponent's C within 60 of his carrier: B within 0.15 s
    opp = m["pad"] if m["padTeam"] != team else m.get("pad2")
    if opp:
        ow = [next((k for k in his if c >> k & 1), -1) for c in ctrl]
        tot = quick = 0
        for i in range(1, n):
            if opp[i] & ~opp[i - 1] & C and owner[i] in mine and owner[i] == who[i] and ow[i] >= 0 and math.dist(P(i, owner[i]), P(i, ow[i])) < 60:
                tot += 1
                quick += any(0 <= t[j] - t[i] <= 150 for j in b_at)
        r["checked at with the puck: times"] = tot
        r["  B within 0.15 s, %"] = round(100 * quick / tot) if tot else None
    # bursts and shots' wind-ups: C held with the puck, 0.2 s or more
    wind = []
    for i in c_at:
        if has(i) and live[i]:
            j = i
            while j < n - 1 and pad[j] & C:
                j += 1
            if t[j] - t[i] >= 200:
                wind.append(t[j] - t[i])
    r["wind-ups (C held 0.2 s or more with the puck)"] = len(wind)
    r["  length, ms: median"] = med(wind)
    r["  standard deviation"] = round(S.pstdev(wind)) if len(wind) > 2 else None
    return r


def main():
    if sys.argv[1] == "--people":
        fs = [f for f in sorted(Path(sys.argv[2]).glob("20*.js"))]
        most = int(sys.argv[3]) if len(sys.argv) > 3 else 60
        rows, games = [], 0
        for f in reversed(fs):
            q = f.with_suffix("").with_suffix(".summary.json") if f.suffix == ".js" else None
            s = json.loads(q.read_text(encoding="utf-8")) if q and q.exists() else {}
            if s.get("system") != "genesis" or s.get("humans") != [True, True] or s.get("bot"):
                continue
            m = load(f)
            got = [side(m, x) for x in (0, 1)]
            del m
            if not all(got):
                continue
            rows += got
            games += 1
            if games >= most:
                break
        print(f"{games} games, {len(rows)} sides")
        for k in rows[0]:
            v = [x[k] for x in rows if x[k] is not None]
            v = [float(str(x).split()[0]) for x in v]
            if len(v) > 4:
                a = S.quantiles(v, n=10)
                print(f"{k:52} {S.median(v):7.1f}   10th-90th {a[0]:.1f}-{a[8]:.1f}   least {min(v):.1f} most {max(v):.1f}")
        return
    for f in sys.argv[1:]:
        m = load(f)
        a, b = side(m, 0), side(m, 1)
        print(f"\n{m['name']}: {'':30}{m['abbr'][0]:>16}{m['abbr'][1]:>16}")
        for k in (a or b):
            print(f"{k:52}{str(a[k] if a else '-'):>16}{str(b[k] if b else '-'):>16}")


if __name__ == "__main__":
    main()
