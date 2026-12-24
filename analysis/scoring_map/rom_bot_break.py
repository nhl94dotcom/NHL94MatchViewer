"""Free runs at the goal (docs/ROM_BOT_PLAN.md, ROM Bot 2; the user, 2026-12-24: given free runs, ROM Bot 1 looked for the
one-timer and scored on no deke). The same made-up free runs for every version of rom_bot_brain.py: a skater of the bot's with
the puck near the attacking blue line, nobody of the other side near or ahead but the goalie, a teammate or two coming up with him.
Goalies: cpu (the game's), bot (the ROM bot's own goalie play on pad 2, taken with B), late (the same, its presses
12 frames, 0.2 s real, late: nearer a person's reactions).

NHL94_BREAK=L- (R-, L+, R+): every shooter of that hand, up that side (- the left, seen going up); NHL94_BREAK_LONG=1:
starts from further back too. NHL94_BREAK_WIDE=1: up his forehand's wing from the neutral zone. NHL94_BREAK_HAND=L or R: the shooter's hand.
NHL94_BREAK_AWAY=1: the bot visiting, so at the bottom net, as it always is in the ROM (the harness: the top net). NHL94_BREAK_SESSION=1: ten runs in a row by one bot, which remembers its stopped dekes as in a game.

python rom_bot_break.py play cpu|bot|late FIRST N OUT.jsonl      (NHL94_ROMBOT=1 for ROM Bot 1's rules)
python rom_bot_break.py play:ROM cpu|bot|late FIRST N OUT.jsonl  (the bot in the ROM itself presses, visiting; a build with the
  timing probe and its .sym. The harness decides on every frame, the ROM once a game loop)
python rom_bot_break.py report OUT.jsonl ..."""
import json
import os
import random
import sys
from collections import Counter
from pathlib import Path

import lowload
from emu import Emu
from harness import PUCKC, rec
from paths import WORK


FORCE, LONG = os.environ.get("NHL94_BREAK", ""), os.environ.get("NHL94_BREAK_LONG")
SESSION, WIDE, AWAY, HAND = (os.environ.get("NHL94_BREAK_" + k) for k in ("SESSION", "WIDE", "AWAY", "HAND"))


def place(e, k, x, y, vx, vy):
    for off, v in ((0, x), (0x14, y), (0x1C, x), (0x20, y), (0x28, vx), (0x2A, vy)):
        e.setw(rec(k) + off, round(v) & 0xFFFF)


def play(goalie, first, n, path, rom=None):
    import bot_run as R
    import rom_bot_brain as W
    lowload.gentle()
    out, stops, pad2 = open(path, "a"), 0, bool(rom or AWAY)          # the bot on pad 2, visiting: the bottom net
    base = 6 if pad2 else 0
    foes = range(6 - base, 12 - base)
    if rom:
        import rom_bot_check as K
        e, starts = None, {}
        for g in {i % 4 for i in range(first, first + n)}:
            if e is None:
                e, _ = K.begin(rom, g, Path(path).parent / "setup" / Path(path).stem, 1)
                e.run(400)
            else:
                e.run(700)
            for _ in range(3000):                       # in play, no whistle or call waiting, a skater with the puck
                e.run(1, hold=["START"] if e.b(0xFFF7) and _ % 90 < 4 else [])
                if not e.b(0xFFF7) and not e.w(0xC2EA) & 0x0D0D and e.w(PUCKC) < 12:
                    break
            starts[g] = e.serialize()
    else:
        e = Emu(R.RETAIL)
    for i in range(first, first + n):
        r = random.Random(i)
        e.unserialize(starts[i % 4] if rom else (WORK / f"bot_start_{i % 16:02d}.state").read_bytes())
        e.setl(0xD066, r.getrandbits(32) | 1)
        e.run(1)
        for _ in range(600):                            # into play: the faceoff over
            if e.w(PUCKC) < 12 and e.b(0xFFF7) == 0:
                break
            e.run(1, hold=["B"] if _ % 8 < 2 else [])
        for _ in range(40):
            e.run(1)
        opp = next(k for k in foes if e.b(rec(k) + 0x35) == 0)
        s = 1 if e.sw(rec(opp) + 0x14) > 0 else -1
        me = r.choice([k for k in range(base, base + 6) if e.b(rec(k) + 0x35) in (3, 4, 5)])
        x, y, side = r.uniform(-60, 60), r.uniform(-40 if LONG else 40, 85), r.choice((-1, 1))
        if HAND:
            a, b = e.b(rec(me) + 0x76), e.b(rec(me) + 4)
            e.setb(rec(me) + 0x76, a | 1 if HAND == "L" else a & ~1)
            e.setb(rec(me) + 4, b & ~8 if HAND == "L" else b | 8)
            if rom:                                     # the reader comes round to him only every 12th loop
                w = K.RB + 76 + 12 * me + 11
                e.setb(w, e.b(w) & 0x7F | (0x80 if HAND == "L" else 0))
        if WIDE:                                        # up his own wing: a right-hander's left
            x, y = (1 if e.b(rec(me) + 0x76) & 1 else -1) * s * r.uniform(60, 108), r.uniform(-60, 40)
        if FORCE:                                       # e.g. L-: a left-hander coming up the left (seen going up)
            h, a, b = FORCE[0] == "L", e.b(rec(me) + 0x76), e.b(rec(me) + 4)
            e.setb(rec(me) + 0x76, a | 1 if h else a & ~1)
            e.setb(rec(me) + 4, b & ~8 if h else b | 8)
            x = s * r.uniform(28, 60) * (1 if FORCE[1] == "+" else -1)
        mates = [k for k in range(base, base + 6) if k != me and e.b(rec(k) + 0x35) not in (0, 255)]
        for j, k in enumerate(mates):                   # one or two with him, the others back
            if j == 0 or j == 1 and i % 2:
                sd = side if j == 0 else -side
                place(e, k, max(-110, min(110, x + s * sd * r.uniform(50, 90))), s * (y + r.uniform(-30, 25)), 0, s * 6500)
            else:
                place(e, k, r.uniform(-60, 60), s * r.uniform(-120, -20), 0, s * 4000)
        for k in foes:
            if k != opp and e.b(rec(k) + 0x35) != 255:
                place(e, k, r.uniform(-90, 90), s * (y - r.uniform(60, 130)), 0, s * 5500)
        place(e, me, x, s * y, r.uniform(-1500, 1500), s * r.uniform(5500, 7500))
        e.setb(rec(me) + 0x55, 0 if s > 0 else 4)
        for k in range(12):
            f = e.b(rec(k) + 0x62)
            e.setb(rec(k) + 0x62, f | 8 if k == me else f & ~8)
        e.setw(0xC322 if pad2 else 0xC320, me)
        e.setw(PUCKC, me)
        e.setw(rec(14) + 0x60, me)
        for a, b in ((0xC328, 1 if goalie != "cpu" else 0), (0xC32A, 2)) if pad2 else ((0xC328, 1), (0xC32A, 0 if goalie == "cpu" else 2)):
            e.setw(a, b)
        away = None
        if goalie != "cpu":
            k = next(k for k in foes if e.b(rec(k) + 0x35) == 4)
            e.setb(rec(k) + 0x62, e.b(rec(k) + 0x62) | 8)
            e.setw(0xC320 if pad2 else 0xC322, k)
            away = W.RomBot(0 if pad2 else 1)
        own = 0xCA3E if pad2 else 0xC6DA
        bot, wait, score = None if rom else W.RomBot(1 if pad2 else 0), [[]] * (12 if goalie == "late" else 0), e.w(own)
        if rom:                                         # the ROM's bot starts afresh, its dice from the run
            e.setb(K.BREAK, 0)
            e.setb(K.AT["Phase"][0], 0)
            e.setb(K.AT["Ea"][0], 0)
            e.setw(K.AT["Seed"][0], r.getrandbits(16) | 1)
            shots, was, brk = [], 0, 0
        if SESSION and bot:
            stops = stops if i % 10 else 0
            bot.brain = W.Brain(1 if pad2 else 0, e.w(0xD068) | 1)     # (as RomBot's first step makes it)
            bot.brain.events, bot.brain.stops = [], stops
        lost, passed, had, res, mode, at = 0, 0, 0, None, 0, None
        for f in range(420):
            hold = bot.step(e) if bot else []
            hold2 = []
            if away:
                wait.append(away.step(e))
                hold2 = wait.pop(0)
            if rom:
                e.run(1, hold=hold2)
                q = K.state(e)
                mode = max(mode, abs(q["brk"]))
                if q["phase"] != was:
                    if q["phase"] == W.SHOT:
                        shots.append({W.SWING: "deke", W.WRIST: "wrist", W.PASS: "pass", W.SLAP: "slap", W.DUMP: "dump", W.EA: "ea", W.EA2: "ea follow"}.get(was, "other"))
                    passed += q["phase"] == W.PASS
                    if q["phase"] == W.PASS:
                        shots.append("pass")
                    was = q["phase"]
            else:
                mode = max(mode, abs(bot.brain.brk))
            if bot and at is None and hasattr(bot.brain, "ay") and bot.brain.ay >= 126:      # at the deke's line
                b, sg = bot.brain, -1 if bot.brain.brk < 0 else 1
                at = [sg * b.ax, sg * b.vxa, b.vya]
            if bot:
                passed += bot.brain.phase == W.PASS and bot.brain.t <= 1
                e.run(1, hold=hold2 if pad2 else hold, hold2=hold if pad2 else hold2)
            if e.w(own) != score:
                res = "goal"
                break
            c = e.sw(PUCKC)
            if f == 3:
                had = c == me
            lost = lost + 1 if c in foes else 0
            if lost > 15:
                res = "saved" if c == opp and (bot.log if bot else shots) else "lost"
                break
            if e.b(0xFFF7) or e.w(0xC2EA) & 0x0D0D:
                res = "whistle"
                break
        before = bot.brain.stops if bot else 0
        if bot and SESSION and bot.brain.deked:
            bot.brain.deke_over(res == "goal")
        if bot:
            stops = bot.brain.stops
            shots = [q["kind"] for q in bot.log if q["ev"] == "shot"]
        out.write(json.dumps(dict(i=i, v=Path(rom).parent.name + "/" + Path(rom).stem if rom else W.VERSION, goalie=goalie, had=had, res=res or "time", first=shots[0] if shots else None, shots=shots, passed=passed, mode=mode, at=at,
                                  left=e.b(rec(me) + 0x76) & 1, x=round(s * x), f=f, stops=before, net=s)) + "\n")
        out.flush()
        if i % 10 == 9:
            lowload.breathe()


def report(files):
    by = {}
    for f in files:
        for q in map(json.loads, open(f)):
            by.setdefault((q["goalie"], q["v"]), {})[q["i"]] = q
    for k, v in sorted(by.items(), key=str):
        v = [q for q in v.values() if q["had"]]
        g, n = sum(q["res"] == "goal" for q in v), len(v)
        print(f"goalie {k[0]:4s} ROM Bot {k[1]}: {n} runs, goals {g} ({100 * g / n:.0f}% +- {100 * (g / n * (1 - g / n) / n) ** .5:.0f}); "
              f"passed on {sum(q['passed'] > 0 for q in v)}; first shot (goals of runs):",
              ", ".join(f"{a} {sum(q['res'] == 'goal' for q in v if q['first'] == a)} of {c}" for a, c in Counter(q["first"] for q in v).most_common()))
        if any(q.get("stops") for q in v):
            print("      by dekes stopped before:", ", ".join(f"{s}: {sum(q['first'] == 'deke' for q in w)} dekes, {sum(q['res'] == 'goal' for q in w)} goals of {len(w)}"
                  for s in range(4) for w in [[q for q in v if q["stops"] == s]] if w))
        for kind in ("deke", "pass", "wrist"):
            d = [q for q in v if q["first"] == kind]
            print(f"      {kind:5s} goals of shots by hand and the side he started on:", {f"{'left' if h else 'right'}-hander, {'right' if x else 'left'}":
                  "%d/%d" % (sum(q["res"] == "goal" for q in w), len(w)) for h in (0, 1) for x in (0, 1)
                  for w in [[q for q in d if q["left"] == h and (q["x"] > 0) == bool(x)]]})


if __name__ == "__main__":
    a = sys.argv
    if a[1][:4] == "play":
        play(a[2], int(a[3]), int(a[4]), a[5], a[1][5:] or None)
    else:
        report(a[2:])
