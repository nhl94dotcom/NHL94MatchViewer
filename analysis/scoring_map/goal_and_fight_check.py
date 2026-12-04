"""A goal at the same moment as a penalty or a fight (2026-12-03: a goal in the step a fight was called froze the SNES game for good; NOSE4Web's fix). NHL '94 on both systems and
NHL '95, by fights_4on4_check's systems. Computer games, the puck put into a net by hand.

waiting ROM OUT.jsonl [N]   from N moments of play: minors called (written into the penalty buffer) D frames before a goal by the home or the visiting team: on the home team then the
        visitors, the visitors then the home team, on one team only, none
fight ROM OUT.jsonl [N] [FIRSTSEED]    N fights called in play: each goes back 1-24 frames and is played again with the puck put into a net, either end, so that the goal falls near the
        fight's call. A row a try: frames from the fight's call to the goal, whether the fighters fought (a winner, or their fight words), when play went on
report OUT.jsonl ...
Stuck: the clock stopped LIMIT frames (over 5 minutes real) with no play in between, START pressed now and then, as a person would."""
import json
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path

import lowload
from fights_4on4_check import SN, system

LIMIT = 9000


def follow(g, f0, n=LIMIT):
    """After the goal: frames until play goes on (None: never), the codes seen in the buffer."""
    seen, idle = Counter(), 0
    for f in range(n):
        if f % 60 == 0:
            g.cpu()
            g.want(False, None)
        g.e.run(1, hold=["START"] if idle > 2400 and idle % 600 > 594 else [])
        run = g.run_()
        idle = 0 if run else idle + 1
        for c, k in g.penbuf():
            seen[c] += 1
        if run and f > 30:
            return f, seen
    return None, seen


def waiting(rom, out, n):
    g = system(rom)(rom, 3, False)
    f = got = 0
    while got < n and f < 200000:
        if f % 60 == 0:
            g.cpu()
            g.want(False, None)
            if g.clock() < 60 and g.run_():
                g.set_clock(250)
        g.e.run(1)
        f += 1
        if f % 600 or not g.run_() or g.penbuf() or g.boxlist(0) or g.boxlist(1) or g.gsp() > 2:
            continue
        at = bytes(g.e.serialize())
        got += 1
        for side in (0, 1):                                                  # the side scored on
            g.e.unserialize(at)
            s0, when = g.score(), None
            for q in range(120):                                             # when the goal comes with nothing called
                if q % 60 < 2:
                    g.goal(side, q == 0)
                g.e.run(1)
                if g.score() != s0:
                    when = q
                    break
            if when is None:
                continue
            for order in ((), (0,), (1,), (0, 1), (1, 0)):
                for d in (1, 4) if order else (1,):
                    if when - d < 0:
                        continue
                    g.e.unserialize(at)
                    for q in range(when + 40):
                        if q % 60 < 2 and g.score() == s0:
                            g.goal(side, q == 0)
                        if q == when - d:
                            for t in order:
                                g.call([next(k for k in range(6 * t, 6 * t + 6) if 1 <= g.pos(k) <= 5)])
                        g.e.run(1)
                        if g.score() != s0:
                            break
                    if g.score() == s0:
                        continue
                    buf = g.penbuf()
                    on, seen = follow(g, 0)
                    row = dict(mode="waiting", rom=Path(rom).name, moment=got, scored_on=side, scorer=1 - side, order=order, d=d, buffer=buf, play_on=on, box=[len(g.boxlist(0)), len(g.boxlist(1))], tmap=[g.tmap(0), g.tmap(1)])
                    with open(out, "a") as fh:
                        fh.write(json.dumps(row) + "\n")
        g.e.unserialize(at)
        lowload.breathe()


def fight(rom, out, n, seed):
    got = 0
    while got < n and seed < 60:
        g = system(rom)(rom, seed, False)
        ring, f = deque(maxlen=26), 0
        while got < n and f < 90000 and g.gsp() < 3:
            if f % 60 == 0:
                g.cpu()
                if g.clock() < 60 and g.run_():
                    g.set_clock(250)
            g.want(not g.boxlist(0) and not g.boxlist(1), False)
            if g.run_():
                ring.append((f, bytes(g.e.serialize())))
            was = g.run_()
            g.e.run(1)
            f += 1
            p = g.penbuf()
            if not (was and any(c == g.FIGHT for c, _ in p) and len(ring) == 26):
                if not was:
                    ring.clear()
                continue
            got += 1
            there, spot = bytes(g.e.serialize()), [g.xy(k) for c, k in p if c == g.FIGHT and k < 12]
            for side in (0, 1):
                hits = Counter()
                for back, (f1, st) in enumerate(reversed(ring), 1):
                    g.e.unserialize(st)
                    g.want(True, False)
                    s0, tf, tg = g.score(), None, None
                    for q in range(60):
                        if q < 2 and g.score() == s0:
                            g.goal(side, q == 0)
                        g.e.run(1)
                        b = g.penbuf()
                        if tf is None and any(c == g.FIGHT for c, _ in b):
                            tf = q
                        if tg is None and g.score() != s0:
                            tg, buf = q, b
                        if tg is not None and (tf is not None or q > tg + 3):
                            break
                    if tg is None:
                        continue
                    gap = None if tf is None else tg - tf
                    if hits[gap] >= 2:                                    # two tries of a kind a fight and side are enough
                        continue
                    hits[gap] += 1
                    fl = 0
                    on, seen = follow(g, 0)
                    row = dict(mode="fight", rom=Path(rom).name, seed=seed, fight=got, spot=spot, scored_on=side, back=back, gap=gap, buffer=buf, won=seen[g.WIN] > 0, play_on=on,
                               box=[len(g.boxlist(0)), len(g.boxlist(1))], tmap=[g.tmap(0), g.tmap(1)])
                    with open(out, "a") as fh:
                        fh.write(json.dumps(row) + "\n")
            g.e.unserialize(there)
            g.want(False, None)
            for t in range(6000):                                            # the fight itself, then on
                g.e.run(1)
                if t % 60 == 0:
                    g.cpu()
                if g.run_() and t > 60:
                    break
            for t in (0, 1):
                for i in g.boxlist(t):
                    g.setdst(t, i, g.dst(t, i) & 0xF800 | 4)
            ring.clear()
            lowload.breathe()
        seed += 1


def report(paths):
    rows = [json.loads(l) for p in paths for l in open(p)]
    by = defaultdict(list)
    for r in rows:
        key = (r["rom"], "penalties on " + (" then ".join("the scorer's team" if t == r["scorer"] else "the team scored on" for t in r["order"]) or "nobody")) if r["mode"] == "waiting" else \
            (r["rom"], "no fight called" if r["gap"] is None else "goal in the fight's frame" if r["gap"] == 0 else "goal after the fight's call" if r["gap"] > 0 else "goal before the fight's call")
        by[key].append(r)
    for k, v in sorted(by.items()):
        on = sorted(r["play_on"] for r in v if r["play_on"] is not None)
        print(f"{k[0]:42} {k[1]:62} {len(v):4} tries, STUCK {sum(r['play_on'] is None for r in v):3}; play on after {on[0] if on else '-'}-{on[-1] if on else '-'} frames"
              + (f"; a fight with a winner {sum(r['won'] for r in v)}; fighters in the box after {sum(sum(r['box']) >= 2 for r in v)}" if v[0]["mode"] == "fight" else ""))


if __name__ == "__main__":
    if sys.argv[1] == "report":
        report(sys.argv[2:])
    else:
        lowload.gentle()
        n = int(sys.argv[4]) if len(sys.argv) > 4 else 6
        waiting(sys.argv[2], sys.argv[3], n) if sys.argv[1] == "waiting" else fight(sys.argv[2], sys.argv[3], n, int(sys.argv[5]) if len(sys.argv) > 5 else 0)
