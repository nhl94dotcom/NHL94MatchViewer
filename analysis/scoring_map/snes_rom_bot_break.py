"""Free runs at the goal on the SNES, to find the ROM bot a deke that suits the SNES game (docs/ROM_BOT_PLAN.md step 8, version 2; 2026-12-24).
A bot's skater (pad 2) with the puck at game speed from the neutral zone, nobody of the other side near but the game's own goalie, on the SA-1 build
(its original, no bot in it). The move: a lane, a drift, the d-pad snapped back across, A some frames later, the aim held to the shot:
  x0 the lane (- the side he comes in on), o0 out where the drift starts, dd its direction (0 up, 1 up and across, 2 across), o1 out where he snaps back,
  ds that direction (6 back across, 7 up and back), d frames from there to A, a frames A is held, da the direction held after.
Every setting is tried from the same starts (paired); the best go on to more, and at last to starts none was chosen on.

python snes_rom_bot_break.py search ROM OUT.jsonl WORKER WORKERS MINUTES [--bot-goalie]     (one emulator a process; all share OUT's settings by their number)
python snes_rom_bot_break.py play ROM OUT.jsonl FIRST N NAME=JSON_SETTING|brain ... [--bot-goalie]     the same starts for named settings, or the bot's own brain
python snes_rom_bot_break.py games ROM OUT.jsonl GAME BRAIN_A cpu|BRAIN_B     a whole game, brain.py files (- the one in the repository) on pad 2 and pad 1:
  each deke and what came of it, each rush at a net and whether its goalie was taken, and when
python snes_rom_bot_break.py moments ROM OUT.jsonl GAME MINUTES cpu|bot NAME=BRAIN[,CONSTANT=VALUE...] ...     the free runs of real games (the first brain playing),
  each played out from the same moment by every version, states in memory only; "straight" as a version's last word: no deke, the bot's other play
  --goalie=gkN in search and play: the bot's goalie N frames late, both nets, and in search shapes with a second cut (d2 frames of ds2); play's NAME=brain,CONSTANT=VALUE,straight
python snes_rom_bot_break.py report OUT.jsonl ... [TOP]"""
import json
import os
import random
import sys
import time
from collections import defaultdict, deque

import lowload
import snes_bot_run as R
import snes_rom_bot_check as K
import snes_rom_bot_twin as T
import snes_view as V
from snes_60fps_cvc import CLOCK, CLOCKSTOP, PADSIDE, PFLAGS, PLAYERPAD, TEAMPADS

NET, PUCKC, PADOBJ = 264, 0x0AD9, 0x0AE7
XF, YF = None, None
DIRS = (("UP",), ("UP", "RIGHT"), ("RIGHT",), ("DOWN", "RIGHT"), ("DOWN",), ("DOWN", "LEFT"), ("LEFT",), ("UP", "LEFT"))


class Rig:
    def __init__(self, rom, seed=70, goalie=None, nets=1):
        """goalie: None the game's own; "bot" the bot's goalie play on pad 1 (or a dict of brain.py's names to change in it); "gkN" the same, his moves N frames
        late (12 = 0.2 s real), as a person's are. nets: 2 half of the starts from period 2, at the other net."""
        lowload.gentle()
        self.goalie, self.lag = goalie, int(goalie[2:]) if isinstance(goalie, str) and goalie.startswith("gk") else 0
        self.e, self.m = e, m = K.begin(rom, seed, second=True, team1=int(os.environ.get("NHL94_BREAK_TEAM1") or 0) or None)      # 2: the bot at home, so the other net
        self.t = m.w(R.CONT1TEAM + 2) - 1            # the bot's team
        self.states = []
        rng, f, still, clock = random.Random(seed), 0, 0, None
        while len(self.states) < 8 and f < 60000:    # moments of open play, in memory only
            if nets == 2 and len(self.states) >= 4 and (m.w(R.GSP) == 0 or m.w(CLOCKSTOP)):      # the rest from period 2 (it counts as begun in the intermission)
                if m.w(R.GSP) == 0 and m.w(CLOCK) > 3 and not m.w(CLOCKSTOP):
                    m.setw(CLOCK, 3)
                if f % 60 == 0:
                    still = still + 1 if m.w(CLOCK) == clock else 0
                    clock = m.w(CLOCK)
                    if still >= 25:                  # the intermission
                        e.run(4, hold=["START"])
                        still = 0
                e.run(1)
                f += 1
                continue
            if not goalie:
                K.alone(m)
            e.run(1)
            f += 1
            if m.w(CLOCK) < 60:
                m.setw(CLOCK, 250)
            if f % 200 == 0 and not m.w(CLOCKSTOP) and not m.w(R.SFLAGS) & 0x901 and self.ready():
                self.states.append(e.serialize())
        self.rng = rng
        if nets == 2 and len(self.states) < 8:
            raise SystemExit(f"only {len(self.states)} of 8 starting moments")

    def ready(self):
        m, t = self.m, self.t
        pos = [m.w(V.POSITION + 2 * k) & 0xFF for k in range(12)]
        return all(sorted(pos[6 * s:6 * s + 6]) == [0, 1, 2, 3, 4, 5] for s in (0, 1)) and not any(m.w(0x1283 + 2 * k) & 0x20 for k in range(12))

    def start(self, n):
        """Start n: always the same skater, place, speed and dice."""
        e, m, t = self.e, self.m, self.t
        r = random.Random(7919 * n + 5)
        e.unserialize(self.states[n % len(self.states)])
        mine, theirs = range(6 * t, 6 * t + 6), range(6 - 6 * t, 12 - 6 * t)
        gi = next(k for k in theirs if m.w(V.POSITION + 2 * k) == 0)
        s = 1 if V.sw(m, V.YPOS + 2 * gi) > 0 else -1
        skaters = [k for k in mine if m.w(V.POSITION + 2 * k)]
        me = r.choice(skaters)
        def put(k, x, y, vx=0.0, vy=0.0):
            for a, v in ((V.XPOS, x), (V.YPOS, y), (V.XVEL, vx * 4096), (V.YVEL, vy * 4096)):
                m.setw(a + 2 * k, round(v) & 0xFFFF)
        out, ax = r.uniform(170, 215), r.uniform(-75, 75)
        x, y = s * ax, s * (NET - out)
        put(me, x, y, r.uniform(-0.5, 0.5), s * r.uniform(1.5, 2.4))
        m.setw(V.FACING + 2 * me, 0 if s > 0 else 4)
        put(V.PUCK, x + r.uniform(-4, 4), y + s * 9, 0, s * 2)
        for i, k in enumerate(q for q in skaters if q != me):
            put(k, r.uniform(-90, 90), y - s * r.uniform(60, 130))
        for k in theirs:
            if k != gi:
                put(k, r.uniform(-90, 90), y - s * r.uniform(90, 160))
        put(gi, r.uniform(-4, 4), s * (NET - 14))
        for k in mine:
            m.setw(PLAYERPAD + 2 * k, 0xFFFF)
            m.setw(PFLAGS + 2 * k, m.w(PFLAGS + 2 * k) & ~8)
        m.setw(PLAYERPAD + 2 * me, 2)
        m.setw(PFLAGS + 2 * me, m.w(PFLAGS + 2 * me) | 8)
        m.setw(K.C1PLAYER + 2, 2 * me)
        if self.goalie:                              # pad 1 on the nearest of the others, as a chaser would be
            q = min((k for k in theirs if k != gi), key=lambda k: abs(V.sw(m, V.YPOS + 2 * k) - y))
            for k in theirs:
                m.setw(PLAYERPAD + 2 * k, 0xFFFF)
                m.setw(PFLAGS + 2 * k, m.w(PFLAGS + 2 * k) & ~8)
            m.setw(PLAYERPAD + 2 * q, 0)
            m.setw(PFLAGS + 2 * q, m.w(PFLAGS + 2 * q) | 8)
            m.setw(K.C1PLAYER, 2 * q)
        for a in (PUCKC, PADOBJ):
            m.setw(a, 2 * me)
        m.setw(CLOCK, 250)
        m.setw(R.SEED, r.getrandbits(16) | 1)
        m.setw(R.SEED + 2, r.getrandbits(16) | 1)
        self.me, self.gi, self.s, self.mir = me, gi, s, -1 if ax > 0 else 1      # mirrored so that he comes in on -
        self.left = 0 if m.w(V.ATTR + 2 * me) & 0x800 else 1

    def run(self, move, trace=None):
        """Plays the start out: goal, shot (out, across, the goalie off the line), lost."""
        e, m, me, gi, s, t = self.e, self.m, self.me, self.gi, self.s, self.t
        per = lambda: sum(m.w(R.GOALS_P + 4 * p + 2 * t) for p in range(3))
        g0, stage, n, shot, twin, took = per(), "lane", 0, None, None, False
        sets = move.split(",")[1:] if isinstance(move, str) else []
        if isinstance(move, str):                    # brain[,NAME=VALUE][,straight]: its own play; straight: never its deke
            twin = T.new(t, m.w(R.SEED) or 1)
            for z in sets:
                if "=" in z:
                    a_, v_ = z.split("=")
                    assert hasattr(twin, a_), a_
                    setattr(twin, a_, int(v_))
        wants = deque([[]] * self.lag)
        keeper = T.new(1 - t, m.w(R.SEED + 2) or 1) if self.goalie else None
        if isinstance(self.goalie, dict):
            for a_, v_ in self.goalie.items():
                setattr(keeper, a_, v_)
        for f in range(330):
            x, y = V.sw(m, V.XPOS + 2 * me), V.sw(m, V.YPOS + 2 * me)
            out, ax, vx = NET - s * y, self.mir * s * x, self.mir * s * V.sw(m, V.XVEL + 2 * me) / 4096
            mine, a = m.w(PUCKC) == 2 * me, 0
            if twin:
                T.fill(twin, m, t)
                if "straight" in sets and twin.brk != 3:
                    twin.brk = 3
                o = twin.step()
                hold = [n_ for b_, n_ in T.first.SnesRomBot.NAMES if o & b_]
                a = o & 32
            else:
                n += 1
                if stage == "lane" and out <= move["o0"]:
                    stage, n = "drift", 0
                if stage == "drift" and out <= move["o1"]:
                    stage, n = "snap", 0
                if stage == "snap" and n >= move["d"]:
                    stage, n = "cut" if "d2" in move else "press", 0
                if stage == "cut" and n >= move["d2"]:       # a second cut, the other way
                    stage, n = "press", 0
                if stage == "press" and n >= move["a"]:
                    stage, n = "aim", 0
                if stage == "lane":
                    want = (move["x0"] - ax) * 0.06
                    d = 1 if vx < want - 0.12 else 7 if vx > want + 0.12 else 0
                else:
                    d = move[{"drift": "dd", "snap": "ds", "cut": "ds2", "press": "ds2" if "d2" in move else "ds", "aim": "da"}[stage]]
                a = stage == "press"
                d = d if self.mir * s > 0 or d in (0, 4) else 8 - d              # his across to the screen's, then up to the net's end
                d = d if s > 0 else (4 - d) % 8
                hold = list(DIRS[d]) + (["A"] if a else [])
            if trace is not None:
                trace.append((f, stage, round(out), round(ax), round(self.mir * s * (V.sw(m, V.XPOS + 28) - x)), round(self.mir * s * V.sw(m, V.XPOS + 2 * gi)), m.w(PUCKC), hold))
            if a and mine and shot is None:
                shot = [round(out), round(ax)]
            h1 = []
            if keeper:
                T.fill(keeper, m, 1 - t)
                o = keeper.step()
                h1 = [n_ for b_, n_ in T.first.SnesRomBot.NAMES if o & b_]
                if self.lag:
                    mind = T.in_net(keeper)
                    wants.append(h1 if mind else [])
                    was = wants.popleft()
                    h1 = was if mind else h1
            took = took or bool(m.w(PFLAGS + 2 * gi) & 8)
            e.run(1, hold=h1, hold2=hold)
            if per() > g0:
                return dict(goal=1, shot=shot, f=f, took=int(took))
            c = m.w(PUCKC)
            if c < 24 and c != 2 * me or m.w(CLOCKSTOP):
                for _ in range(20):                  # (a goal counts a few frames after the whistle)
                    e.run(1)
                return dict(goal=int(per() > g0), shot=shot, f=f, took=int(took))
        return dict(goal=int(per() > g0), shot=shot, f=330, took=int(took))


def setting(i):
    r = random.Random(104729 * i + 3)
    o0 = r.randint(80, 150)
    return dict(x0=r.choice((-60, -45, -30, -20, -10, 0, 15)), o0=o0, dd=r.choice((0, 1, 1, 2)), o1=r.randint(50, min(110, o0 - 2)), ds=r.choice((6, 6, 7)),
                d=r.randint(1, 22), a=r.choice((2, 4, 6, 8, 12)), da=r.choice((6, 6, 7, 0, 1, 2)))


def setting2(i):
    """For a goalie who plays: half of them with a second cut (back the way he drifted), the snap later and longer too."""
    r = random.Random(15485863 * i + 11)
    mv = setting(i)
    mv["o1"], mv["d"], mv["a"] = r.randint(35, min(110, mv["o0"] - 2)), r.randint(1, 34), r.choice((1, 2, 2, 4, 6, 8, 12))
    if i // 6 % 2:                                   # (workers share the numbers out by 6: each gets both kinds)
        mv.update(ds2=r.choice((2, 2, 1)), d2=r.randint(1, 26), da=r.choice((2, 2, 1, 0, 7, 6)), d=r.randint(3, 26))
    return mv


def search(rom, out, w, ws, minutes, keep=None):
    """Each worker its own settings; those doing well go on to more starts."""
    end, late = time.time() + 60 * minutes, isinstance(keep, str) and keep.startswith("gk")
    g = Rig(rom, goalie=keep, nets=2 if late else 1)
    i = w
    with open(out, "a") as h:
        while time.time() < end:
            mv, got, n = (setting2 if late else setting)(i), 0, 0
            for goal in (12, 36, 120):               # out early: under 1 of 12, under 9 of 36
                while n < goal and time.time() < end:
                    g.start(n)
                    got += g.run(mv)["goal"]
                    n += 1
                lowload.breathe()
                if got * 4 < n * (0.7 if n < 13 else 1.0) and not (keep and got * 12 >= n * (2 if late and n > 12 else 1)):       # (the bot's goalie: 1 of 12 is worth a look; the late one: then 6 of 36)
                    break
            h.write(json.dumps(dict(i=i, n=n, goals=got, move=mv)) + "\n")
            h.flush()
            i += ws


def goalie_of(a):
    return "bot" if "--bot-goalie" in a else next((q[9:] for q in a if q.startswith("--goalie=")), None)


def play(rom, out, first, n, names):
    keep = goalie_of(names)
    names = [q for q in names if q[0] != "-"]
    g = Rig(rom, goalie=keep, nets=2 if keep and keep != "bot" else 1)
    with open(out, "a") as h:
        for q in names:
            name, _, js = q.partition("=")
            for k in range(first, first + n):
                g.start(k)
                r = g.run(json.loads(js) if js[:1] == "{" else js or "brain")
                h.write(json.dumps(dict(name=name + (f" / {'bot' if keep == 'bot' else keep} goalie" if keep else ""), k=k, left=g.left, s=g.s, side=g.mir, **r)) + "\n")
                if k % 5 == 0:
                    lowload.breathe()


def games(rom, out, n, one, two):
    """Pad 2 brain one, pad 1 the computer or brain two; odd games the other way round for home and away."""
    lowload.gentle()
    e, m = K.begin(rom, n, second=True, team1=1 + n % 2)
    if not (m.w(TEAMPADS) and m.w(TEAMPADS + 2)):    # (game numbers over 45 or so: the longer wait at the title loses pad 2 its team)
        sys.exit(f"game {n}: a pad has no team")
    t2 = m.w(R.CONT1TEAM + 2) - 1
    who = {t2: T.new(t2, n * 77 + 5, brain=None if one == "-" else one)}
    if two != "cpu":
        who[1 - t2] = T.new(1 - t2, n * 91 + 7, brain=None if two == "-" else two)
    per = lambda b, t: sum(m.w(b + 4 * p + 2 * t) for p in range(3))
    ev = {t: [] for t in who}
    for t, b in who.items():
        b.event = lambda k, t=t: ev[t].append(k)
    goals, dekes, rushes, now, still, last = [0, 0], [], [], {}, 0, None
    for f in range(150000):
        hold = {t2: [], 1 - t2: []}
        if two == "cpu":
            K.alone(m)
        fl = m.w(R.SFLAGS)
        if not fl & 0x801 and (m.w(CLOCKSTOP) == 0 or fl & 0x100):
            for t, b in who.items():
                T.fill(b, m, t)
                b.ticks = min(7, max(1, m.w(V.TIMESTEP)))
                o = b.step()
                hold[t] = [n_ for b_, n_ in T.first.SnesRomBot.NAMES if o & b_]
                for k in ev[t]:
                    if k == 2:
                        dekes.append(dict(t=t, f=f, out=b.out, ax=b.ax, goal=0))
                ev[t].clear()
                gk = next((k for k in range(6 * t, 6 * t + 6) if m.w(V.POSITION + 2 * k) == 0), None)       # a rush: their carrier within 120 of our net
                c = b.owner
                if gk is not None and 0 <= c and c // 6 != t:
                    ny = NET if V.sw(m, V.YPOS + 2 * gk) > 0 else -NET
                    if abs(ny - b.Y[c]) <= 120 and abs(b.X[c]) <= 70:
                        if t not in now:
                            now[t] = dict(t=t, f=f, taken=None, wait=b.gk_wait, me=b.me, goal=0)
                            rushes.append(now[t])
                        if now[t]["taken"] is None and b.me == gk:
                            now[t]["taken"] = f - now[t]["f"]
                    else:
                        now.pop(t, None)
                elif c >= 0:
                    now.pop(t, None)
        else:
            now.clear()
        e.run(1, hold=hold[1 - t2], hold2=hold[t2])
        for t in (0, 1):
            g = per(R.GOALS_P, t)
            if g > goals[t]:
                for q in dekes[-3:]:
                    if q["t"] == t and f - q["f"] < 90:
                        q["goal"] = 1
                q = next((q for q in reversed(rushes) if q["t"] == 1 - t and f - q["f"] < 400), None)
                if q:
                    q["goal"] = 1
            goals[t] = g
        if f % 60 == 0:
            q = m.w(CLOCK), m.w(R.GSP)
            still = still + 1 if q == last else 0
            last = q
            if still >= 25:
                if two == "cpu":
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
    shots = [per(R.SHOTS_P, t) for t in (0, 1)]
    with open(out, "a") as h:
        h.write(json.dumps(dict(game=n, one=one, two=two, team=t2, goals=goals, shots=shots, dekes=dekes, rushes=rushes, frames=f, done=m.w(R.GSP) >= 3)) + "\n")


def moments(rom, out, n, minutes, two, *names):
    lowload.gentle()
    end = time.time() + 60 * minutes
    e, m = K.begin(rom, n, second=True, team1=1 + n % 2)
    if not (m.w(TEAMPADS) and m.w(TEAMPADS + 2)):
        sys.exit(f"game {n}: a pad has no team")
    t2 = m.w(R.CONT1TEAM + 2) - 1
    kinds = []
    for q in names:
        name, _, js = q.partition("=")
        file, *sets = js.split(",")
        if file == "site":                           # the website's bot (SNES Bot 9), begun afresh at each moment
            kinds.append((name, None, False))
            continue
        b = T.new(t2, n * 77 + 5, brain=None if file == "-" else file)
        straight = "straight" in sets
        for z in sets:
            if "=" in z:
                a, v = z.split("=")
                assert hasattr(b, a), a
                setattr(b, a, int(v))
        b.event = lambda k, q=b: setattr(q, "shots_", getattr(q, "shots_", []) + [k])
        kinds.append((name, b, straight))
    words_ = [a for a, v in vars(kinds[0][1]).items() if a.islower() and isinstance(v, int) and not a.startswith("_")]
    main_ = kinds[0][1]
    other = T.new(1 - t2, n * 91 + 7)
    per = lambda t: sum(m.w(R.GOALS_P + 4 * p + 2 * t) for p in range(3))
    live = lambda: not m.w(R.SFLAGS) & 0x801 and (m.w(CLOCKSTOP) == 0 or m.w(R.SFLAGS) & 0x100)

    def frame(b):
        h = [], []
        if two == "cpu":
            K.alone(m)
        if live():
            for i, (q, t) in enumerate(((b, t2),) if two == "cpu" else ((b, t2), (other, 1 - t2))):
                if isinstance(q, R.SnesBot):
                    h[i].extend(q.step(m))
                    continue
                T.fill(q, m, t)
                q.ticks = min(7, max(1, m.w(V.TIMESTEP)))
                o = q.step()
                h[i].extend(n_ for b_, n_ in T.first.SnesRomBot.NAMES if o & b_)
        e.run(1, hold=h[1], hold2=h[0])
    keep = lambda b: {a: getattr(b, a) for a in words_ if hasattr(b, a)}
    f, last, armed, still, clock = 0, -9999, True, 0, None
    with open(out, "a") as h:
        while time.time() < end and m.w(R.GSP) < 3 and f < 150000:
            was = main_.brk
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
            if not live() or main_.owner != main_.me or main_.brk in (0, was) or f - last < 90 or was in (1, -1, 3):
                continue
            last = f                                 # a free run begins (or the bot chose not to deke on it: brk 3)
            st, mind, om = e.serialize(), keep(main_), keep(other)
            side_ = -1 if main_.ax > 0 else 1
            row = dict(game=n, f=f, two=two, out=main_.out, ax=side_ * main_.ax, vx=side_ * main_.vxa, vy=main_.vya, near=main_.near, res={})
            for name, b, straight in kinds:
                for seed in (1, 2, 3):
                    e.unserialize(st)
                    if site := name == "site":
                        b = R.SnesBot(t2, R.VERSION)
                    else:
                        for a, v in mind.items():
                            setattr(b, a, v)
                        b.brk, b.shots_ = 3 if straight else side_, []
                    for a, v in om.items():
                        setattr(other, a, v)
                    m.setw(R.SEED, 7001 * seed + f & 0xFFFF | 1)
                    m.setw(R.SEED + 2, 9001 * seed + 3 * f & 0xFFFF | 1)
                    g, x, why = (per(t2), per(1 - t2)), None, None
                    for i in range(300):
                        wb = (0, 0) if site else (b.brk, b.phase)
                        frame(b)
                        if wb[0] in (1, -1) and wb[1] == 1 and why is None and (b.brk != wb[0] or b.phase != 1):      # what ended the run
                            why = dict(brk=b.brk, phase=b.phase, i=i, out=b.out, ax=side_ * b.ax, vy=b.vya, near=b.near, ahead=int(b.ahead), mine=int(b.owner == b.me))
                        if not site and x is None and 2 in b.shots_:
                            gk = b.gi
                            x = dict(i=i, out=b.out, ax=side_ * b.ax, vx=side_ * b.vxa, vy=b.vya, near=b.near, puck=side_ * b.s * (b.px - b.mx), g=side_ * b.s * b.X[gk], gout=NET - b.s * b.Y[gk])
                        if per(t2) > g[0] or per(1 - t2) > g[1]:
                            break
                    row["res"].setdefault(name, []).append(dict(goal=int(per(t2) > g[0]), against=int(per(1 - t2) > g[1]), shot=x, why=why, kinds=[] if site else b.shots_[:3], shots=[x_["ev"] + ":" + str(x_.get("kind")) for x_ in b.log][:6] if site else []))
                lowload.breathe()
            h.write(json.dumps(row) + "\n")
            h.flush()
            e.unserialize(st)
            for a, v in mind.items():
                setattr(main_, a, v)
            for a, v in om.items():
                setattr(other, a, v)


def moments_report(rows):
    names = list(rows[0]["res"])
    for two in sorted({r["two"] for r in rows}):
        v = [r for r in rows if r["two"] == two]
        print(f"{len(v)} free runs against {two}")
        base = [sum(q["goal"] for q in r["res"][names[0]]) / 3 for r in v]
        for k in names:
            g = [sum(q["goal"] for q in r["res"][k]) / 3 for r in v]
            d = [a - b for a, b in zip(g, base)]
            mean = sum(d) / len(d)
            se = (sum((x - mean) ** 2 for x in d) / max(1, len(d) - 1) / len(d)) ** 0.5
            s = [q for r in v for q in r["res"][k] if q["shot"]]
            print(f"  {k}: a goal {100 * sum(g) / len(g):.0f}%, against the first {100 * mean:+.0f} +- {100 * se:.0f}; got to the deke {len(s)} of {3 * len(v)}, of those {sum(q['goal'] for q in s)} goals; "
                  f"goals against {sum(q['against'] for r in v for q in r['res'][k])}")


def games_report(rows):
    by = defaultdict(list)
    for r in rows:
        by[r["one"].replace("\\", "/").split("/")[-1], r["two"].replace("\\", "/").split("/")[-1]].append(r)
    for (one, two), v in by.items():
        mg = [r["goals"][r["team"]] - r["goals"][1 - r["team"]] for r in v]
        mean = sum(mg) / len(mg)
        se = (sum((x - mean) ** 2 for x in mg) / max(1, len(mg) - 1) / len(mg)) ** 0.5
        print(f"{one} against {two}: {len(v)} games, margin {mean:+.2f} +- {se:.2f}, won {sum(x > 0 for x in mg)} lost {sum(x < 0 for x in mg)}; goals for "
              f"{sum(r['goals'][r['team']] for r in v) / len(v):.2f} against {sum(r['goals'][1 - r['team']] for r in v) / len(v):.2f}")
        for name, side in ((one, 0), (two, 1)):
            if name == "cpu":
                continue
            d = [q for r in v for q in r["dekes"] if (q["t"] == r["team"]) == (side == 0)]
            u = [q for r in v for q in r["rushes"] if (q["t"] == r["team"]) == (side == 0)]
            took = [q for q in u if q["taken"] is not None]
            print(f"   {name}: dekes {sum(q['goal'] for q in d)} of {len(d)}; rushes at its net {len(u)}, goalie taken in {len(took)} (within 5 frames {sum(q['taken'] <= 5 for q in took)}, "
                  f"later {sum(q['taken'] > 5 for q in took)}), goals then {sum(q['goal'] for q in took)}; not taken {len(u) - len(took)}, goals {sum(q['goal'] for q in u if q['taken'] is None)}, "
                  f"while giving up on it {sum(q['wait'] > 0 for q in u)}")


def report(files):
    top = int(files.pop()) if files[-1].isdigit() else 15
    rows = [json.loads(l) for f in files for l in open(f)]
    if rows and "res" in rows[0]:
        return moments_report(rows)
    if rows and "rushes" in rows[0]:
        return games_report(rows)
    a = [r for r in rows if "move" in r]
    if a:
        print(len(a), "settings,", sum(r["n"] for r in a), "runs")
        for r in sorted(a, key=lambda r: -(r["goals"] + 2) / (r["n"] + 12))[:top]:
            print(f"{r['goals']:3d} of {r['n']:3d}", r["i"], json.dumps(r["move"]))
    d = defaultdict(list)
    for r in rows:
        if "name" in r:
            d[r["name"]].append(r)
    for k, v in d.items():
        p = sum(r["goal"] for r in v) / len(v)
        sh = [r["shot"] for r in v if r["shot"]]
        by = lambda key: {x: f"{sum(r['goal'] for r in v if r[key] == x)}/{sum(r[key] == x for r in v)}" for x in sorted({r[key] for r in v})}
        print(f"{k}: {sum(r['goal'] for r in v)} of {len(v)} = {100 * p:.0f}% +- {100 * (p * (1 - p) / len(v)) ** 0.5:.0f}; pressed A in {len(sh)}, out "
              f"{sum(q[0] for q in sh) / max(1, len(sh)):.0f}; left-handed {by('left')} net {by('s')} side {by('side')}; goalie taken in {sum(r.get('took', 0) for r in v)}")


if __name__ == "__main__":
    c, a = sys.argv[1], sys.argv[2:]
    if c == "search":
        search(a[0], a[1], int(a[2]), int(a[3]), float(a[4]), goalie_of(a))
    elif c == "moments":
        moments(a[0], a[1], int(a[2]), float(a[3]), *a[4:])
    elif c == "games":
        games(a[0], a[1], int(a[2]), a[3], a[4])
    elif c == "play":
        play(a[0], a[1], int(a[2]), int(a[3]), a[4:])
    else:
        report(a)
