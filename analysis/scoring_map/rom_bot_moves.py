"""A second move for the Genesis ROM bot against a goalie who plays (docs/ROM_BOT_PLAN.md): shapes of a deke that all begin as the
bot's own does (its lane, its gate, then across the goalie), played out from the same penalty-shot moments against goalies of several
kinds. The harness decides on every frame, the ROM once a game loop: a shape chosen here still has to be tried in the ROM.

A shape: D, how far from the goalie the drive across ends (the bot's own: 62); A frames back the other way (14); B frames across
again (0); the shot's side, r back (the bot's own) or o on across. C is held for 4 frames, as the bot does.
Goalies: idle; cpu (the game's); bot (the ROM bot's goalie play); late12, late18 (the same, 0.2 and 0.3 s real late);
person (rom only: 8 to 20 frames late, drawn for each attempt); sit (12 late, and only half as far across as the puck: a person who waits for the shot back).

python rom_bot_moves.py play FIRST N OUT.jsonl [D,A,B,r|o ...]     (no shapes: the whole grid)
python rom_bot_moves.py report OUT.jsonl ...
python rom_bot_moves.py shootout ROM GAME ATTEMPTS OUT.jsonl [D,A,B,r|o ...]     shapes at the bottom net, from Shootout mode's attempts
python rom_bot_moves.py rom ROM GOALIE GAME FRAMES OUT.jsonl     Shootout mode in a ROM with the bot (a test copy with the timing stubs):
  its attempts against that goalie on pad 1 (NHL94_ROMBOT_LEVEL: the ROM's level; NHL94_PERIOD=1: the period word held, so at the top net)
python rom_bot_moves.py attempts OUT.jsonl ..."""
import copy
import json
import os
import random
import sys

GOALIES = ("idle", "cpu", "bot", "late12", "late18", "sit")
LAG = {"late12": 12, "late18": 18, "sit": 12}
GRID = [(d, a, b, s) for d in (48, 62, 76, 95) for a, b, s in ((6, 0, "r"), (14, 0, "r"), (20, 0, "r"), (0, 0, "o"), (8, 8, "o"), (14, 14, "o"))]


class Keeper:
    W = None                                         # rom_bot_brain, set by play (a module can't be copied with him)

    def __init__(self, kind, team=1):
        self.kind, self.bot, self.wait = kind, self.W.RomBot(team), [[]] * (LAG.get(kind, 0) or (random.randint(8, 20) if kind == "person" else 0))

    def step(self, e):
        if self.kind in ("idle", "cpu"):
            return []
        W, b = self.W, self.bot
        if b.brain is None:
            b.brain = W.Brain(b.team, 1)
        block = W.read(e)
        if self.kind == "sit":
            block[1].x >>= 1
        h = b.brain.step(*block)
        self.wait.append([n for k, n in b.NAMES if h & k])
        return self.wait.pop(0)


def shoot(e, W, at, bot, keeper, shape, score, tail=20):
    """One shape from the state at, the bot's drive just begun: (goal, [goalie off the line, out] as C goes down)."""
    d, a, b, s = shape
    e.unserialize(at)
    kp, br, sc = copy.deepcopy(keeper), copy.deepcopy(bot.brain), e.w(score)
    t, last, dist = -1, 0, None
    for f in range(200 + tail):
        sk, pk, own, ps = W.read(e)
        br.sk, br.pk, br.m, br.g = sk, pk, sk[br.me], sk[br.gi]
        m, g = br.m, br.g
        br.vxa, ay = br.s * m.vx, br.s * m.y
        if t < 0 and W.hyp(m.x - g.x, m.y - g.y) <= d:
            t = 0
        if t < 0:
            h = br.side(1 if br.across() < 128 + ((ay - 140) * 177 >> 7) else 0)
        elif t < a:
            h = br.side(7)
        elif t < a + b:
            h = br.side(1)
        else:
            h = br.side(6 if s == "r" else 2) | (W.C if t < a + b + 4 else 0)
            if dist is None:                        # the goalie off the shooter's line, and the shooter from the net, as C goes down
                dist = [br.off_line(g)[0] // max(1, br.off_line(g)[1]), W.NET - ay]
        t += t >= 0
        pads = [n for k, n in bot.NAMES if h & k], kp.step(e)
        e.run(1, hold=pads[bot.team], hold2=pads[1 - bot.team])
        if e.w(score) != sc:
            return 1, dist
        last = last + 1 if not e.w(0xC2F2) & 0x0400 else 0
        if last > tail:
            break
    return 0, dist


def shootout(rom, game, n, path, shapes):
    """The same at the bottom net: from the visitors' attempts in Shootout mode, two people's pads (the ROM's own bot stands aside)."""
    from pathlib import Path

    import rom_bot_brain as W
    import rom_bot_check as K
    from harness import rec
    Keeper.W = W
    e, _ = K.begin(rom, game, Path(path).parent / "setup" / Path(path).stem, 4, PLAYMODE=4)
    assert not e.b(K.RB)
    out, br = open(path, "a"), K.Breaks(e)
    live = lambda: e.w(0xC2F2) & 0x0400 and 6 <= e.sw(0xB7AA) < 12 and e.b(rec(e.sw(0xB7AA)) + 0x35) and abs(e.sw(rec(14) + 0x14)) < 30
    for i in range(n):
        while not live():
            e.run(1, hold=br.hold())
        start = e.serialize()
        r = random.Random(100 * game + i)               # the attempts are all but alike: each its own dice, wait and drift aside
        seed, wait, drift, way = r.getrandbits(32) | 1, r.randint(0, 20), r.randint(0, 24), r.choice(("LEFT", "RIGHT"))
        for goalie in GOALIES:
            if goalie == "cpu":
                continue
            e.unserialize(start)
            e.setl(0xD066, seed)
            bot, keeper = W.RomBot(1), Keeper(goalie, 0)
            for f in range(wait + drift):
                e.run(1, hold=keeper.step(e), hold2=["DOWN", way] if f >= wait else [])
            for f in range(600):
                hold = bot.step(e)
                if bot.brain.phase == W.DRIVE or not e.w(0xC2F2) & 0x0400:
                    break
                e.run(1, hold=keeper.step(e), hold2=hold)
            if bot.brain.phase != W.DRIVE:
                out.write(json.dumps(dict(i=i, goalie=goalie, none=1)) + "\n")
                continue
            at = e.serialize()
            for shape in shapes:
                res, dist = shoot(e, W, at, bot, keeper, shape, 0xCA3E, 60)
                out.write(json.dumps(dict(i=[game, i], goalie=goalie, shape=shape, goal=res, at=dist)) + "\n")
            out.flush()
        e.unserialize(start)
        e.run(1)
        while e.w(0xC2F2) & 0x0400 and abs(e.sw(rec(14) + 0x14)) < 40:      # on to the next: this one skated off
            e.run(1, hold2=["DOWN"])


def shapes_of(words):
    return [(int(d), int(x), int(b), s) for d, x, b, s in (q.split(",") for q in words)] or GRID


def play(first, n, path, shapes):
    import lowload
    import ps_fixes_test as F
    import ps_table_test as P
    import rom_bot_brain as W
    from bot_scenario import LIVE_STATES, live_state
    from emu import Emu
    from paths import WORK
    lowload.gentle()
    Keeper.W = W
    e, out = Emu(str(WORK / "nhl94_retail.bin")), open(path, "a")
    bases = [live_state(e, j) for j in range(LIVE_STATES)]
    for i in range(first, first + n):
        r = random.Random(7000 + 31 * i)
        P.AWAY = False
        if F.award(e, bases[i % LIVE_STATES], r) is None:
            continue
        st, seed = e.serialize(), r.getrandbits(32) | 1
        for goalie in GOALIES:
            e.unserialize(st)
            e.setw(0xC328, 1)
            e.setw(0xC32A, 0 if goalie == "cpu" else 2)
            if F.run_until(e, lambda: e.w(P.BA_PS_FLAGS) & F.UNDERWAY, 3000) is None:
                continue
            e.setl(0xD066, seed)
            bot, keeper, sc = W.RomBot(0), Keeper(goalie), e.w(0xC6DA)
            for f in range(1200):                   # the bot's own way in, to the start of its drive across
                hold = bot.step(e)
                if bot.brain.phase == W.DRIVE or not e.w(P.BA_PS_FLAGS) & F.UNDERWAY:
                    break
                e.run(1, hold=hold, hold2=keeper.step(e))
            if bot.brain.phase != W.DRIVE:
                out.write(json.dumps(dict(i=i, goalie=goalie, none=1)) + "\n")
                continue
            at = e.serialize()
            for shape in shapes:
                res, dist = shoot(e, W, at, bot, keeper, shape, 0xC6DA)
                out.write(json.dumps(dict(i=i, goalie=goalie, shape=shape, goal=res, at=dist)) + "\n")
            out.flush()
            lowload.breathe()


def report(files):
    by, none = {}, {}
    for f in files:
        for q in map(json.loads, open(f)):
            if q.get("none"):
                none[q["goalie"]] = none.get(q["goalie"], 0) + 1
            else:
                by.setdefault(tuple(q["shape"]), {}).setdefault(q["goalie"], []).append(q["goal"])
    print("never got to the drive:", none)
    print("shape".ljust(18), *(g.rjust(8) for g in GOALIES), "  plays (bot, late12, late18, sit)")
    mean = {s: sum(sum(v[g]) / len(v[g]) for g in GOALIES[2:] if g in v) / 4 for s, v in by.items()}
    for s in sorted(by, key=mean.get, reverse=True):
        print(str(s).ljust(18), *((f"{100 * sum(by[s][g]) / len(by[s][g]):.0f}%" if g in by[s] else "-").rjust(8) for g in GOALIES),
              f"  {100 * mean[s]:.0f}%  n={len(by[s].get('bot', []))}")


def rom_play(rom, kind, game, frames, path):
    from pathlib import Path

    import rom_bot_brain as W
    import rom_bot_check as K
    from harness import rec
    Keeper.W = W
    e, _ = K.begin(rom, game, Path(path).parent / "setup" / Path(path).stem, 1, PLAYMODE=4)
    out, att, still, count, period = open(path, "a"), None, 0, 0, os.environ.get("NHL94_PERIOD")
    for f in range(frames):
        n0 = e.w(K.S.PROBE + 6)
        e.run(1, hold=att["kp"].step(e) if att else [])
        still = still + 1 if e.w(K.S.PROBE + 6) == n0 else 0
        if still >= 200:                                # a page waits for a button
            e.run(4, hold=["START"])
            still = 0
        if att is None and period is not None:
            e.setw(0xC466, int(period))
        loose, car = e.b(rec(14) + 0x60), e.b(rec(14) + 0x61)
        if att is None and not loose and 6 <= car < 12 and e.b(rec(car) + 0x35) and e.w(0xC2F2) & 0x0400 and abs(e.sw(rec(14) + 0x14)) < 30:      # (not a rebound after the attempt)
            random.seed(1000 * game + count)            # the attempts are all but alike: the goalie and the dice differ
            count += 1
            e.setl(0xD066, random.getrandbits(32) | 1)
            e.setw(K.AT["Seed"][0], random.getrandbits(16) | 1)
            att = dict(kp=Keeper(kind, 0), score=e.w(0xCA3E), f=f, end=0, late=None, shot=0, net=0)
        if att:
            att["net"] = att["net"] or (e.sw(rec(14) + 0x14) > 60) - (e.sw(rec(14) + 0x14) < -60)     # 1 the top net
            ph = e.b(K.AT["Phase"][0])
            if ph == W.SWING and att["late"] is None:
                att["late"] = int(e.w(K.AT["Seed"][0]) & 0x100 == 0)
            att["shot"] |= ph == W.SHOT
            att["end"] = att["end"] + 1 if loose or car < 6 else 0
            if att["end"] > 90 or f - att["f"] > 1400:
                for _ in range(200):                    # the goal counted
                    e.run(1)
                out.write(json.dumps(dict(rom=Path(rom).parent.name + "/" + Path(rom).stem, goalie=kind, game=game, goal=int(e.w(0xCA3E) > att["score"]), late=att["late"], net=att["net"],
                                          shot=int(att["shot"]))) + "\n")
                out.flush()
                att = None


def attempts(files):
    by = {}
    for q in (json.loads(x) for f in files for x in open(f)):
        by.setdefault((q["rom"], q["goalie"], {1: "top", -1: "bottom"}.get(q.get("net"), "?")), []).append(q)
    for k, v in sorted(by.items()):
        c = lambda w: f"{sum(q['goal'] for q in w)} of {len(w)}"
        print(f"{k[0]:16s} {k[1]:7s} {k[2]:6s} goals {c(v)} ({100 * sum(q['goal'] for q in v) / len(v):.0f}%); cut at 48 {c([q for q in v if q['late'] == 1])}, at 62 {c([q for q in v if q['late'] == 0])}, no deke {c([q for q in v if q['late'] is None])}")


if __name__ == "__main__":
    a = sys.argv
    if a[1] == "play":
        play(int(a[2]), int(a[3]), a[4], shapes_of(a[5:]))
    elif a[1] == "shootout":
        shootout(a[2], int(a[3]), int(a[4]), a[5], shapes_of(a[6:]))
    elif a[1] == "rom":
        rom_play(a[2], a[3], int(a[4]), int(a[5]), a[6])
    else:
        (attempts if a[1] == "attempts" else report)(a[2:])
