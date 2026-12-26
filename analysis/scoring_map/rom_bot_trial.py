"""Could a console-sized bot still win? (2026-12-24, docs/ROM_BOT_PLAN.md step 1). bot.py's default version cut down to
what the ROM could run, in whole games in the harness, no ROM changes. A trial is a list of limits joined by "+":
  full      the bot as it is
  nolib     none of people's plays followed (goals frame by frame, EA Specials, one-timer passes)
  every2    a look at the game and a decision every second frame, the buttons held between (every3, every4 ...)
  int       whole-number maths: speeds to 1/256, distances by max + 3/8 min (within 7%), no square roots
  no-X      one rule off: goalie (GK112), chase (CHASE116), open (OPEN116), wise (WISE114), break (the breakaway deke, 92)
  bare      all of those off
  lean      nolib+int, of the rules only goalie and open
  small     nolib+every2+int
  brain     rom_bot_brain.py: the lean rules written again in whole numbers, as the ROM will have them (step 3)
gkN: the ROM bot with its goalie N frames late (Late). Each trial plays the full bot (the sides swapped every other game, a seed for each two) or the computer (the 16
matchups), with the league's settings and manual goalies, as bot_level_test does.

python rom_bot_trial.py play TRIAL bot|cpu|gkN FIRST GAMES OUT.jsonl     (one process; a line a game; games there are skipped)
python rom_bot_trial.py report OUT.jsonl ...
The counts: distances worked out a decision (mean, 99%, most), the brain's main cost."""
import json
import math
import statistics as S
import sys
import time
from collections import Counter
from pathlib import Path

import bot as B
import lowload

RULES = {"goalie": "gk112", "chase": "chase116", "open": "open116", "wise": "wise114", "break": "v92"}       # (bk109 only keeps the libraries off a breakaway)


class Maths:
    """bot.py's math module, with the rough distance while a trial bot with "int" decides, and its distances counted."""

    def __init__(self):
        self.rough, self.n = False, None

    def __getattr__(self, name):
        return getattr(math, name)

    def hypot(self, x, y):
        if self.n is not None:
            self.n += 1
        if not self.rough:
            return math.hypot(x, y)
        x, y = abs(x), abs(y)
        return max(x, y) + 3 * min(x, y) / 8


M = B.math = Maths()


class Trial:
    def __init__(self, bot, spec):
        self.bot, self.spec = bot, spec
        parts = set(spec.replace("small", "nolib+every2+int").replace("lean", "nolib+int+no-chase+no-break+no-wise").replace("bare", "+".join("no-" + k for k in RULES)).split("+")) - {"full"}
        self.every = next((int(p[5:]) for p in parts if p.startswith("every")), 1)
        self.rough = "int" in parts
        if "nolib" in parts:
            bot.nn105 = bot.otp_on = bot.ea110 = False
        for p in parts:
            if p.startswith("no-"):
                assert hasattr(bot, RULES[p[3:]]), p
                setattr(bot, RULES[p[3:]], False)
            else:
                assert p in ("nolib", "int") or p.startswith("every"), p
        self.k, self.held, self.seen, self.counts = 0, [], None, Counter()
        own = bot.read

        def read(e):
            if self.k % self.every == 0 or self.seen is None:
                P, owner = own(e)
                if self.rough:
                    for r in P.values():
                        r["vx"], r["vy"] = math.floor(r["vx"] * 256) / 256, math.floor(r["vy"] * 256) / 256
                self.seen = P, owner
            P, owner = self.seen
            return {k: dict(r) for k, r in P.items()}, owner
        bot.read = read

    def __getattr__(self, name):
        return getattr(self.bot, name)

    def step(self, e):
        # the bot's own clocks run every frame, as the ROM's can for nothing; the look and the answer are held
        M.rough, M.n = self.rough, 0
        try:
            out = list(self.bot.step(e))
        finally:
            M.rough, n, M.n = False, M.n, None
        if self.k % self.every == 0:
            self.held = out
            self.counts[n] += 1
        self.k += 1
        return self.held


class Whole:
    """rom_bot_brain.py, the ROM's own rules in whole numbers, in the bot's place."""

    def __init__(self, team):
        from rom_bot_brain import RomBot
        self.bot, self.counts = RomBot(team), Counter({0: 1})
        self.own, self.shots, self.score = 0xCA3E if team else 0xC6DA, [], None

    def step(self, e):
        """Each shot too: its kind, how far out it was let go, and 1 for a goal within 90 frames of it, no other shot between."""
        now, n = e.w(self.own), len(self.bot.log)
        if self.score is not None and now > self.score and self.shots and self.bot.frame - self.shots[-1][3] < 90:
            self.shots[-1][2] = 1
        self.score = now
        out = self.bot.step(e)
        self.shots += [[q["kind"], self.bot.brain.out, 0, q["f"]] for q in self.bot.log[n:] if q["ev"] == "shot"]
        return out

    def __getattr__(self, name):
        return getattr(self.bot, name)


class Late(Whole):
    """The ROM bot from the file NHL94_FOE_BRAIN (rom_bot_brain.py as committed, say), its goalie's moves some frames late, as a person's eyes and hands are."""

    def __init__(self, team, frames):
        import importlib.util
        import os
        from collections import deque
        spec = importlib.util.spec_from_file_location("foe_brain", os.environ["NHL94_FOE_BRAIN"])
        self.W = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.W)
        self.bot, self.counts, self.wants = self.W.RomBot(team), Counter({0: 1}), deque([[]] * frames)

    def step(self, e):
        h = self.bot.step(e)
        mind = self.bot.brain.frame in (self.bot.brain.gk_on, self.bot.brain.gk_take)      # defending (the phase GOALIE is the goalie with the puck)
        self.wants.append(h if mind else [])
        was = self.wants.popleft()
        return was if mind else h


def play(spec, foe, first, games, path):
    import bot_run as R
    from bot_level_test import Quiet
    from emu import Emu
    from paths import WORK
    lowload.gentle()
    path = Path(path)
    done = {json.loads(x)["game"] for x in path.read_text().splitlines()} if path.exists() else set()
    e, own = Emu(R.RETAIL), R.Bot
    for n in range(first, first + games):
        if n in done:
            continue
        seed, side = (n, 0) if foe == "cpu" else (n // 2, n % 2)
        made = []

        def make(team, v):
            b = own(team, v)
            if team != side:
                return Quiet(b if foe == "bot" else Late(team, int(foe[2:])))
            made.append(Trial(b, spec) if spec != "brain" else Whole(team))
            return Quiet(made[0])
        R.Bot = make
        t = time.time()
        r = R.play(e, (WORK / f"bot_start_{seed % 16:02d}.state").read_bytes(), 0x9E3779B1 * (seed + 1) & 0xFFFFFFFF,
                   home=R.VERSION, away=None if foe == "cpu" else R.VERSION)
        c = sorted(made[0].counts.elements())
        row = dict(trial=spec, foe=foe, game=n, ok=r["frames"] < R.MAX_FRAMES, gf=r["score"][side], ga=r["score"][1 - side],
                   sf=r["shots"][side], sa=r["shots"][1 - side], pen=r["penalties"][side], secs=round(time.time() - t),
                   dist=[round(S.mean(c), 1), c[int(.99 * (len(c) - 1))], c[-1]],
                   kinds=r["shot_kinds"] if side == 0 else None)
        if spec == "brain":
            row["taken"] = [q[:3] for q in made[0].shots]
        with open(path, "a") as out:
            out.write(json.dumps(row) + "\n")


def report(files):
    by = {}
    for f in files:
        for r in map(json.loads, open(f)):
            by.setdefault((r["foe"], r["trial"]), {})[r["game"]] = r
    for k in sorted(by):
        v = [r for r in by[k].values() if r["ok"]]
        d = [r["gf"] - r["ga"] for r in v]
        m = lambda q: S.mean(r[q] for r in v)
        print(f"against the {k[0]:3s} {k[1]:28s} {len(v):3d} games: goals {m('gf'):5.2f} - {m('ga'):.2f}, difference {S.mean(d):+.2f} +- "
              f"{S.stdev(d) / len(d) ** .5 if len(d) > 1 else 0:.2f}; shots {m('sf'):.1f} - {m('sa'):.1f}; penalties {m('pen'):.1f}; "
              f"won {sum(x > 0 for x in d)} lost {sum(x < 0 for x in d)}; distances a decision {S.mean(r['dist'][0] for r in v):.0f}, "
              f"99% {max(r['dist'][1] for r in v)}, most {max(r['dist'][2] for r in v)}; {m('secs'):.0f} s a game"
              + (f"; not finished {len(by[k]) - len(v)}" if len(v) < len(by[k]) else ""))
        taken = [q for r in v for q in r.get("taken", ())]
        if taken:
            print("      goals of shots, a game's number, how far out:", ", ".join(f"{a} {sum(q[2] for q in w)} of {len(w)} ({len(w) / len(v):.1f}; {S.median(q[1] for q in w):.0f})"
                  for a in sorted({q[0] for q in taken}) for w in [[q for q in taken if q[0] == a]]))


if __name__ == "__main__":
    a = sys.argv
    if a[1] == "play":
        play(a[2], a[3], int(a[4]), int(a[5]), a[6])
    else:
        report(a[2:])
