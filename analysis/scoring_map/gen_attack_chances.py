"""The Genesis bots' chances played out (2026-12-25, for the ROM bot's offence; the SNES's: snes_attack_ledger.py chances): in games by the ROM bot's
twin, at each chance (its carrier 55 to 150 out, coming in, nobody of theirs within 15) the same moment is played out 200 frames by every version, three
dice each, on the unchanged game; states in memory only. The bot is at home in even games, visiting in odd ones, so both nets.

python gen_attack_chances.py play OUT.jsonl GAME MINUTES cpu|gkN NAME=WHAT ...
  the other side: cpu, or gkN: the ROM bot, its goalie's moves N frames late (12 = 0.2 s real, a person's reaction)
  WHAT: rom (rom_bot_brain.py), rom,CONSTANT=VALUE,... (its module constants or a Brain attribute), a rom_bot_brain-like FILE.py, or a bot.py version, 114,
  with -nn (people's goals not followed), -otp, -ea (their one-timer passes, their EA Specials)
python gen_attack_chances.py report OUT.jsonl ..."""
import copy
import importlib.util
import json
import os
import random
import sys
import time
from collections import Counter, deque
from pathlib import Path

GOALS = 0xC6DA, 0xCA3E
SEEDS, LENGTH = (1, 2, 3), int(os.environ.get("NHL94_CHANCE_FRAMES", 200))
GAP = int(os.environ.get("NHL94_CHANCE_GAP", 150))       # frames between chances taken


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def follow(b, team):
    """The twin with people's goals followed as bot.py's version 105 does (its own dekes, shots and passes under way first)."""
    from bot import Bot
    import rom_bot_brain as W
    a = Bot(team, 105)

    def step(e):
        q, h = b.brain, b.step(e)
        P, owner = a.read(e)
        a.frame += 1
        busy = q.phase not in (W.CARRY, W.FREE) or q.brk in (1, -1) or q.ps
        if q.owner != q.me or q.me < 0 or q.sk[q.me].pos == 0 or a.phase == "carry" and busy:
            if a.phase == "nnp":
                a.phase = "carry"
            a.phase = "carry"
            return h
        out = a.nnplay105(P, q.me, q.s, q.gi)
        if out is None:
            a.phase = "carry"
            return h
        for z in a.log:
            if z["ev"] == "shot":
                b.log.append(dict(f=b.frame, ev="shot", kind="nn"))
        a.log.clear()
        q.phase, q.t = W.CARRY, 2                       # its own play waits
        return out
    return step, b.log


def maker(name, what):
    """A function of (team, the main brain) giving a fresh player for one play-out: (step(e) -> buttons, its list of shots)."""
    first, *sets = what.split(",")
    if first[:3].isdigit():
        from bot import Bot

        def make(team, mind):
            b = Bot(team, int(first[:3]))
            for off, names in (("-nn", ("nn105",)), ("-otp", ("otp_on",)), ("-ea", ("ea_on", "ea110"))):
                if off in first:
                    for a in names:
                        if hasattr(b, a):
                            setattr(b, a, False)
            return b.step, b.log
        return make
    W = load(Path(__file__).with_name("rom_bot_brain.py") if first == "rom" else first, "brain_" + name)
    for z in sets:
        k, v = z.split("=")
        assert hasattr(W, k), k
        setattr(W, k, type(getattr(W, k))(map(int, v.split("/"))) if isinstance(getattr(W, k), tuple) else int(v))

    def make(team, mind):
        b = W.RomBot(team)
        b.brain = W.Brain(team, 1)
        for k, v in vars(mind).items():
            if isinstance(v, int) and hasattr(b.brain, k):
                setattr(b.brain, k, v)
        b.brain.events = []
        return follow(b, team) if getattr(W, "NN", 0) else (b.step, b.log)
    return make


def play(path, game, minutes, foe, versions):
    import bot_run as R
    import lowload
    import rom_bot_brain as W
    from emu import Emu
    from paths import WORK
    lowload.gentle()
    end, t = time.time() + 60 * minutes, game % 2
    e, slow = Emu(R.RETAIL), int(foe[2:]) if foe != "cpu" else 0
    e.unserialize((WORK / f"bot_start_{game // 2 % 16:02d}.state").read_bytes())
    e.setl(0xD066, 0x9E3779B1 * (game + 1) & 0xFFFFFFFF | 1)
    makers = [(n, maker(n, w)) for n, w in versions]
    main, other, wants = W.RomBot(t), None if foe == "cpu" else W.RomBot(1 - t), deque([[]] * slow)

    def frame(step, other, wants):
        e.setw(0xC328 + 2 * t, 1 + t)
        e.setw(0xC328 + 2 * (1 - t), 0 if other is None else 2 - t)
        pads = [[], []]
        pads[t] = step(e)
        if other:
            h = other.step(e)
            mind = other.brain.frame in (other.brain.gk_on, other.brain.gk_take)      # defending (the phase GOALIE is the goalie with the puck)
            wants.append(h if mind else [])
            was = wants.popleft()
            pads[1 - t] = was if mind else h
        e.run(1, hold=pads[0], hold2=pads[1])
    f, last, still, loops = 0, -999, 0, None
    with open(path, "a") as out:
        while time.time() < end:
            frame(main.step, other, wants)
            f += 1
            if e.w(0xC468) < 60:
                e.setw(0xC468, 280)
            if f % 60 == 0:
                q = (e.w(0xC468), e.sw(0xB04A + 14 * 128), e.sw(0xB04A + 14 * 128 + 20))
                still = still + 1 if q == loops else 0
                loops = q
                if still >= 10:                         # a page waits for a button
                    e.run(4, hold=["START"])
                    still = 0
            if f % 4 == 0:
                lowload.breathe()
            b = main.brain
            if e.b(0xFFF7) or e.w(0xC2EA) & 0x0D0D or f - last < GAP or b.phase != W.CARRY or b.owner != b.me or not (55 if GAP > 100 else 25) <= b.out <= 150 or b.near < 15 or b.vya < 77 or b.ps:
                continue
            last, st = f, e.serialize()
            row = dict(game=game, f=f, foe=foe, out=b.out, ax=b.ax, near=b.near, left=b.m.left, brk=b.brk, vx=b.vxa, vy=b.vya, shp=b.m.shp, fore=int(b.forehand()), ahead=int(b.ahead),
                       off=b.off_line(b.g)[0] // max(1, b.off_line(b.g)[1]), gx=b.s * b.g.x, gout=W.NET - b.s * b.g.y, res={})
            for name, make in makers:
                for s in SEEDS:
                    e.unserialize(st)
                    e.setl(0xD066, random.Random(f"{game}/{f}/{s}").getrandbits(32) | 1)
                    step, log = make(t, b)
                    o, w = copy.deepcopy(other), deque(wants)
                    g = [e.w(a) for a in GOALS]
                    lost, fate, had = 0, "kept", None
                    for i in range(LENGTH):
                        frame(step, o, w)
                        c = e.sw(0xB7AA)
                        lost = lost + 1 if c in range(6 * (1 - t), 6 * (1 - t) + 6) else 0
                        if lost == 10 and fate == "kept":
                            fate = "goalie" if e.b(0xB04A + 128 * c + 0x35) == 0 else "lost"
                            had = [i, abs(e.sw(0xB04A + 128 * c + 20)), e.sw(0xB04A + 128 * c)]
                        if fate == "kept" and (e.b(0xFFF7) or e.w(0xC2EA) & 0x0D0D):
                            fate = "whistle"
                        if [e.w(a) for a in GOALS] != g:
                            break
                    row["res"].setdefault(name, []).append((e.w(GOALS[t]) - g[t], e.w(GOALS[1 - t]) - g[1 - t], [q.get("kind", "?") for q in log if q["ev"] == "shot"][:3], fate, had))
                    lowload.breathe()
            out.write(json.dumps(row) + "\n")
            out.flush()
            e.unserialize(st)


def report(files):
    rows = [json.loads(x) for p in files for x in open(p)]
    for foe in sorted({r["foe"] for r in rows}):
        v = [r for r in rows if r["foe"] == foe]
        base = next(iter(v[0]["res"]))
        print(f"against {foe}: {len(v)} chances, {len(SEEDS)} dice each")
        for name in v[0]["res"]:
            q = [r for r in v if name in r["res"]]
            rate = [sum(x[0] - x[1] for x in r["res"][name]) / len(SEEDS) for r in q]
            d = [a - sum(x[0] - x[1] for x in r["res"][base]) / len(SEEDS) for a, r in zip(rate, q)]
            n, m, md = len(q), sum(rate) / len(q), sum(d) / len(q)
            sd = (sum((x - md) ** 2 for x in d) / max(1, n - 1) / n) ** .5
            kinds, goals = Counter(), Counter()
            for r in q:
                for x in r["res"][name]:
                    k = x[2][0] if x[2] else "none"
                    kinds[k] += 1
                    goals[k] += x[0] > 0
            print(f"  {name:14s} goals for less against {100 * m:5.1f} in 100" + (f" ({100 * md:+.1f} +- {100 * sd:.1f})" if name != base else " " * 15), " first shot:",
                  ", ".join(f"{k} {goals[k]}/{c}" for k, c in kinds.most_common(7)),
                  "| no shot:", ", ".join(f"{k} {c}" for k, c in Counter(x[3] for r in q for x in r["res"][name] if not x[2] and not x[0]).most_common()))


if __name__ == "__main__":
    a = sys.argv
    if a[1] == "play":
        play(a[2], int(a[3]), float(a[4]), a[5], [q.partition("=")[::2] for q in a[6:]])
    else:
        report(a[2:])
