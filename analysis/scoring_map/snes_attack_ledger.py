"""How a SNES bot's attacks end, whole games on the SA-1 build (2026-12-25, for the ROM bot's offence): every carry over their blue line and what
came of it, every attempt at the net with where it left from, how it was set up, where the goalie was and whether he was under a pad.

python snes_attack_ledger.py play ROM OUT.jsonl GAME ATTACKER OPPONENT
  ATTACKER: a brain.py file, - (the repository's) or site (the website's SNES Bot 9), on pad 2 (home in odd games)
  OPPONENT on pad 1: huntN (a hard checker, snes_hard_checker.py, its pad N frames late), cpu (the computer), bot (the repository's ROM bot), gkN (its goalie's moves N frames late) or lagN (the same bot, its pad N frames late: 12 = 0.2 s real, a person's reaction)
python snes_attack_ledger.py report OUT.jsonl ...
python snes_attack_ledger.py chances ROM OUT.jsonl GAME MINUTES cpu|bot|gkN NAME=BRAIN[,CONSTANT=VALUE...] ...     at each chance in a game (the first brain's
  carrier 55 to 150 out, coming in, nobody within 15) the same moment is played out 200 frames by every version, three dice each; states in memory only.
  gkN: the bot, its goalie's moves N frames late. LIB=n: the goals followed from the file NHL94_SNES_LIB<n> (as goals_kept.json)
python snes_attack_ledger.py chances_report OUT.jsonl ..."""
import json
import os
import sys
import time
from collections import Counter, defaultdict, deque

import numpy as np

import lowload
import snes_bot_run as R
import snes_rom_bot_check as K
import snes_rom_bot_twin as T
import snes_view as V
from snes_60fps_cvc import CLOCK, CLOCKSTOP, PADSIDE, TEAMPADS

FRAMES = int(os.environ.get("NHL94_CHANCE_FRAMES", 200))      # a chance played out this long (450 with goals for less against: 200 flatter quick shots)
DICE = int(os.environ.get("NHL94_CHANCE_DICE", 3))
GOALIE_ONLY = os.environ.get("NHL94_CHANCE_GOALIE")          # the moments the bot's goalie gets the puck, instead: goals, shots and who has it next
STOP = os.environ.get("NHL94_CHANCE_STOP")                   # a file: once it is there the run ends (every finished moment is kept)
RUNS_ONLY = os.environ.get("NHL94_CHANCE_RUNS")              # only clean runs at the goal (where his own deke or a followed goal is chosen)
NET, KIND = 264, {0: "one-timer", 1: "wrist", 2: "deke", 3: "slapshot", 4: "followed goal"}


def play(rom, out, n, one, two):
    lowload.gentle()
    n = int(n)
    e, m = K.begin(rom, n, second=True, team1=1 + n % 2)
    if not (m.w(TEAMPADS) and m.w(TEAMPADS + 2)):
        sys.exit(f"game {n}: a pad has no team")
    t = m.w(R.CONT1TEAM + 2) - 1
    site = one == "site"
    a = R.SnesBot(t, R.VERSION) if site else brain(t, n, one)       # BRAIN,NAME=VALUE...: its constants changed
    ev = []
    if not site:
        acts = []                                        # every shot begun and every pass, on goal or not: (frame, what, out, x)
        a.event = lambda k: (ev.append(k), acts.append((a.frame, min(4, k), a.out, a.ax)))
        was_pass = a.pass_to
        a.pass_to = lambda k, rel: (acts.append((a.frame, "relief pass" if rel else "one-timer pass", a.out, a.ax)), was_pass(k, rel))[1]
    b = None if two == "cpu" else T.new(1 - t, n * 91 + 7)
    if two.startswith("hunt"):
        import snes_hard_checker
        snes_hard_checker.make(b)
    late = deque([[]] * (int(two[3:]) if two.startswith("lag") else int(two[4:]) if two.startswith("hunt") else int(two[2:]) if two.startswith("gk") else 0))      # lagN: the whole pad late; gkN: the goalie's moves
    per = lambda q, base=R.GOALS_P: sum(m.w(base + 4 * p + 2 * q) for p in range(3))
    mine, theirs = range(6 * t, 6 * t + 6), range(6 - 6 * t, 12 - 6 * t)
    goals, shots, tries, ents = [0, 0], 0, [], []
    was, got, now, still, last, frames = 24, 0, None, 0, None, 0
    lost, carried, downs, down = Counter(), 0, 0, [0] * 12
    for f in range(150000):
        h1, h2 = [], []
        if b is None:
            K.alone(m)
        fl = m.w(R.SFLAGS)
        live = not fl & 0x801 and (m.w(CLOCKSTOP) == 0 or fl & 0x100)
        if live:
            frames += 1
            if site:
                h2 = list(a.step(m))
            else:
                T.fill(a, m, t)
                a.ticks = min(7, max(1, m.w(V.TIMESTEP)))
                o = a.step()
                h2 = [q for w, q in T.first.SnesRomBot.NAMES if o & w]
            if b is not None:
                T.fill(b, m, 1 - t)
                b.ticks = min(7, max(1, m.w(V.TIMESTEP)))
                o = b.step()
                h1 = [q for w, q in T.first.SnesRomBot.NAMES if o & w]
                mind = two[:2] != "gk" or T.in_net(b)
                late.append(h1 if mind else [])
                was_h = late.popleft()
                h1 = was_h if mind else h1
        e.run(1, hold=h1, hold2=h2)
        c = m.w(V.PUCKC)
        if live:
            if was < 24 and was // 2 in mine and m.w(V.POSITION + was):
                carried += 1
                if c != was and a.phase != getattr(a, "PASS", 2) and a.phase not in (a.SHOT, a.WRIST, a.SLAP, a.DUMP, a.PRESS):       # gone, and no pass or shot of his
                    px, py = V.sw(m, V.XPOS + was), V.sw(m, V.YPOS + was)
                    if any(abs(V.sw(m, V.XPOS + 2 * k) - px) + abs(V.sw(m, V.YPOS + 2 * k) - py) < 40 for k in theirs):
                        y = (1 if V.sw(m, V.YPOS + 2 * next(k for k in theirs if m.w(V.POSITION + 2 * k) == 0)) > 0 else -1) * py if any(m.w(V.POSITION + 2 * k) == 0 for k in theirs) else 0
                        lost["def" if y < -89 else "neu" if y <= 89 else "att"] += 1
        gk = next((k for k in theirs if m.w(V.POSITION + 2 * k) == 0), None)
        if gk is not None and live:
            s = 1 if V.sw(m, V.YPOS + 2 * gk) > 0 else -1
            if c < 24 and c != was and c // 2 in mine:       # one of ours has it now
                got = f
            if c < 24 and c // 2 in mine and m.w(V.POSITION + c):
                y, x = s * V.sw(m, V.YPOS + c), s * V.sw(m, V.XPOS + c)
                if y > 89 and now is None:
                    now = dict(f=f, x=x, end=None)
                    ents.append(now)
                if now:
                    now.update(deep=max(now.get("deep", 0), y), lx=x, ly=y)
                if y < 60:
                    if now:
                        now["end"] = now["end"] or "carried out"
                    now = None
            elif c < 24 and now:
                now["end"] = now["end"] or ("goalie" if c // 2 == gk else "lost")
                now["len"] = f - now["f"]
                now = None
            if c >= 24:                                      # loose: on its way to the net?
                vx, vy = s * V.sw(m, V.XVEL + 28) / 4096, s * V.sw(m, V.YVEL + 28) / 4096
                x, y = s * V.sw(m, V.XPOS + 28), s * V.sw(m, V.YPOS + 28)
                fresh = was < 24 and was // 2 in mine or was >= 24 and play.v is not None and abs(vx - play.v[0]) + abs(vy - play.v[1]) > 1.2 and any(
                    abs(s * V.sw(m, V.XPOS + 2 * k) - x) + abs(s * V.sw(m, V.YPOS + 2 * k) - y) < 40 for k in mine)
                if fresh and vy > 1.2 and 0 < NET - y < 200 and abs(x + vx * (NET - y) / vy) < 34:
                    gx, gy = s * V.sw(m, V.XPOS + 2 * gk), s * V.sw(m, V.YPOS + 2 * gk)
                    L = ((NET - y) ** 2 + x * x) ** 0.5
                    k = min(4, ev[-1]) if ev else None
                    if not tries or f - tries[-1]["f"] > 25:
                        tries.append(dict(f=f, out=round(NET - y), x=round(x), vx=round(vx, 2), vy=round(vy, 2), direct=was >= 24, held=f - got if was < 24 else None,
                                          kind=k, off=round(abs(gx * (NET - y) + (gy - y) * x) / max(1, L)), gx=round(gx), gout=round(NET - gy), pad=int(bool(m.w(V.FLAGS + 2 * gk) & 8)), goal=0))
                        if now:
                            now["end"] = now["end"] or "shot"
                play.v = vx, vy
            else:
                play.v = None
        elif not live:
            if now:
                now["end"] = now["end"] or "whistle"
            now, play.v = None, None
        ev[:] = ev[-1:]
        was = c
        for q in (0, 1):
            g = per(q)
            if g > goals[q] and q == t and tries and f - tries[-1]["f"] < 150:
                tries[-1]["goal"] = 1
            goals[q] = g
        if f % 60 == 0:
            q = m.w(CLOCK), m.w(R.GSP)
            still = still + 1 if q == last else 0
            last = q
            if still >= 25:
                if b is None:
                    m.setw(R.CONT1TEAM, 1 + n % 2)
                    m.setw(PADSIDE, 0)
                e.run(4, hold=["START"])
                still = 0
        if m.w(CLOCK) > 300:
            m.setw(CLOCK, 300)
        if m.w(R.GSP) >= 3:
            break
        if f % 4 == 0:
            lowload.breathe()
    with open(out, "a") as h:
        h.write(json.dumps(dict(game=n, one=one.replace("\\", "/").split("/")[-1], two=two, goals=[goals[t], goals[1 - t]], shots=[per(t, R.SHOTS_P), per(1 - t, R.SHOTS_P)],
                                acts=[] if site else acts, off=dict(lost), carried=carried, tries=tries, entries=ents, frames=frames, done=m.w(R.GSP) >= 3)) + "\n")


play.v = None


def brain(t, n, text):
    file, *sets = text.split(",")
    b = T.new(t, n * 77 + 5, brain=None if file == "-" else file)
    for z in sets:
        w, v = z.split("=")
        assert hasattr(b, w) or w == "LIB", w
        setattr(b, w, int(v))
    if getattr(b, "LIB", 0):                         # only the goals listed in the file NHL94_SNES_KEEP<LIB>
        b.LIBRARY = T.snes_rom_bot_plays.Library(**json.load(open(os.environ[f"NHL94_SNES_LIB{b.LIB}"])))
        b.LISTS = b.LIBRARY.slices
    b.log_ = []
    b.event = lambda k: b.log_.append(100 + b.LIBRARY.goal[b.nn_at] if k == 100 else k)
    return b


def chances(rom, out, n, minutes, two, *names):
    lowload.gentle()
    n, end = int(n), time.time() + 60 * float(minutes)
    e, m = K.begin(rom, n, second=True, team1=1 + n % 2)
    if not (m.w(TEAMPADS) and m.w(TEAMPADS + 2)):
        sys.exit(f"game {n}: a pad has no team")
    t = m.w(R.CONT1TEAM + 2) - 1
    kinds = []
    for q in names:
        name, _, text = q.partition("=")
        kinds.append((name, None if text == "site" else brain(t, n, text)))
    main_ = kinds[0][1]
    other = None if two == "cpu" else T.new(1 - t, n * 91 + 7)
    slow = int(two[2:]) if two.startswith("gk") else 0       # gkN: the bot, its goalie's moves N frames late, as a person's eyes and hands are
    wants = deque([0] * slow)
    per = lambda q, base=R.GOALS_P: sum(m.w(base + 4 * p + 2 * q) for p in range(3))
    live = lambda: not m.w(R.SFLAGS) & 0x801 and (m.w(CLOCKSTOP) == 0 or m.w(R.SFLAGS) & 0x100)
    keep = lambda b: {a: v for a, v in vars(b).items() if a.islower() and isinstance(v, int) and not a.startswith("_")} if b else {}

    def back(b, was):
        for a, v in was.items():
            if hasattr(b, a):
                setattr(b, a, v)

    def frame(b):
        nonlocal wants
        h1, h2 = [], []
        if two == "cpu":
            K.alone(m)
        if live():
            for h, q, side in ((h2, b, t), (h1, other, 1 - t)):
                if q is None:
                    continue
                if isinstance(q, R.SnesBot):
                    h.extend(q.step(m))
                    continue
                T.fill(q, m, side)
                q.ticks = min(7, max(1, m.w(V.TIMESTEP)))
                o = q.step()
                if slow and q is other:
                    wants.append(o if T.in_net(q) else 0)
                    was = wants.popleft()
                    o = was if T.in_net(q) else o
                h.extend(y for w, y in T.first.SnesRomBot.NAMES if o & w)
        e.run(1, hold=h1, hold2=h2)
    f, last, still, clock = 0, -9999, 0, None
    with open(out, "a") as h:
        while time.time() < end and m.w(R.GSP) < 3 and not (STOP and os.path.exists(STOP)):
            frame(main_)
            f += 1
            if m.w(CLOCK) > 300:
                m.setw(CLOCK, 300)
            if f % 60 == 0:
                q = m.w(CLOCK)
                still = still + 1 if q == clock else 0
                clock = q
                if still >= 25:
                    if two == "cpu":
                        m.setw(R.CONT1TEAM, 1 + n % 2)
                        m.setw(PADSIDE, 0)
                    e.run(4, hold=["START"])
                    still = 0
            if f % 4 == 0:
                lowload.breathe()
            b = main_
            c = m.w(V.PUCKC)
            if GOALIE_ONLY and not (live() and f - last >= 150 and c < 24 and c // 12 == t and m.w(V.POSITION + c) == 0 and b.owner != c // 2 and not b.ps):
                continue
            if RUNS_ONLY and not (live() and f - last >= 150 and b.owner == b.me >= 0 and b.brk and not b.ps and b.alone()):
                continue
            if not GOALIE_ONLY and (not live() or f - last < 150 or b.owner != b.me or b.me < 0 or b.phase != b.CARRY or not 55 <= b.out <= 150 or b.near < 15 or b.vya < 77):
                continue
            last = f
            st, mind, om, wm = e.serialize(), keep(b), keep(other), list(wants)
            row = dict(game=n, f=f, two=two, out=b.out, ax=b.ax, near=b.near, res={})
            for name, q in kinds:
                for seed in range(1, DICE + 1):
                    e.unserialize(st)
                    if q is None:
                        a = R.SnesBot(t, R.VERSION)
                    else:
                        a = q
                        back(a, mind)
                        a.log_.clear()
                        if RUNS_ONLY:                    # on a clean run: each version chooses again, by its own dice
                            a.brk, a.seed = 0, a.seed ^ 977 * seed & 0xFFFF
                    back(other, om)
                    wants = deque(wm)
                    m.setw(R.SEED, 7001 * seed + f & 0xFFFF | 1)
                    m.setw(R.SEED + 2, 9001 * seed + 3 * f & 0xFFFF | 1)
                    g = per(t), per(1 - t)
                    shots, first = (per(t, R.SHOTS_P), per(1 - t, R.SHOTS_P)), None
                    for i in range(FRAMES):
                        frame(a)
                        now = m.w(V.PUCKC)
                        if first is None and now < 24 and now != c:
                            first = [int(now // 12 == t), i]
                        if (per(t), per(1 - t)) != g:
                            break
                    row["res"].setdefault(name, []).append((per(t) - g[0], per(1 - t) - g[1], a.log_[:3] if q else [])
                                                             + ((per(t, R.SHOTS_P) - shots[0], per(1 - t, R.SHOTS_P) - shots[1], first) if GOALIE_ONLY else ()))
                    lowload.breathe()
            h.write(json.dumps(row) + "\n")
            h.flush()
            e.unserialize(st)
            back(main_, mind)
            back(other, om)
            wants = deque(wm)


def chances_report(*files):
    rows = [json.loads(x) for p in files for x in open(p)]
    for two in sorted({r["two"] for r in rows}):
        v = [r for r in rows if r["two"] == two]
        names = list(v[0]["res"])
        print(f"{len(v)} chances in {len({r['game'] for r in v})} games against {two}")
        rate = lambda r, k: sum(q[0] for q in r["res"][k]) / len(r["res"][k])
        for k in names:
            d = [rate(r, k) - rate(r, names[0]) for r in v]
            mean = sum(d) / len(d)
            se = (sum((x - mean) ** 2 for x in d) / max(1, len(d) - 1) / len(d)) ** 0.5
            c, w = Counter(), Counter()
            for r in v:
                for q in r["res"][k]:
                    kind = KIND[min(4, q[2][0])] if q[2] else "none"
                    c[kind] += 1
                    w[kind] += q[0]
            print(f"  {k}: a goal {100 * sum(rate(r, k) for r in v) / len(v):.1f}%, against the first {100 * mean:+.1f} +- {100 * se:.1f}; "
                  f"first shot: {', '.join(f'{a} {w[a]}/{x}' for a, x in c.most_common())}")


def kind_of(q):
    if q["direct"]:
        return "one-timer / tip" if q["kind"] in (0, None) else "rebound or other"
    if q["kind"] is not None:
        return KIND[q["kind"]]
    return "carried"


def report(*files):
    by = defaultdict(list)
    for p in files:
        for line in open(p):
            r = json.loads(line)
            by[r["two"], r["one"]].append(r)
    for (two, one), v in sorted(by.items()):
        n = len(v)
        mg = [r["goals"][0] - r["goals"][1] for r in v]
        mean = sum(mg) / n
        se = (sum((x - mean) ** 2 for x in mg) / max(1, n - 1) / n) ** 0.5
        ents, tries = [q for r in v for q in r["entries"]], [q for r in v for q in r["tries"]]
        print(f"\n{one} against {two}: {n} games, goals {sum(r['goals'][0] for r in v) / n:.2f}-{sum(r['goals'][1] for r in v) / n:.2f} (margin {mean:+.2f} +- {se:.2f}), "
              f"shots {sum(r['shots'][0] for r in v) / n:.1f}-{sum(r['shots'][1] for r in v) / n:.1f}, entries {len(ents) / n:.1f}, attempts {len(tries) / n:.1f}")
        c = Counter(q["end"] for q in ents)
        print("  entries ended:", ", ".join(f"{k} {100 * x / len(ents):.0f}%" for k, x in c.most_common()))
        lost = [q for q in ents if q["end"] == "lost" and "ly" in q]
        print("  lost at, out from the net:", dict(sorted(Counter(min(4, (NET - q["ly"]) // 40) * 40 for q in lost).items())))
        g = defaultdict(list)
        for q in tries:
            g[kind_of(q)].append(q)
            g[f"  out {min(3, q['out'] // 40) * 40}+, goalie off his line by {'20+' if q['off'] >= 20 else '10+' if q['off'] >= 10 else 'under 10'}"].append(q)
        for k, w in sorted(g.items(), key=lambda q: (q[0][0] == " ", q[0] if q[0][0] == " " else -len(q[1]))):
            print(f"  {k}: {len(w) / n:.1f} a game, {sum(q['goal'] for q in w)} of {len(w)} in ({100 * sum(q['goal'] for q in w) / len(w):.0f}%), goalie on a pad {100 * sum(q['pad'] for q in w) / len(w):.0f}%")


if __name__ == "__main__":
    dict(play=play, report=report, chances=chances, chances_report=chances_report)[sys.argv[1]](*sys.argv[2:])
