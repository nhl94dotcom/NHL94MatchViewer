"""The Genesis ROM bot's race for a loose puck, with and without C for the burst (rom_bot_brain.py's CHASE). The bot's twin plays itself (or the
computer) on the unchanged game; whenever a skater of his sets off for a loose puck 35 or more away, the same moment is played out 360 frames by every
version, on the same dice (states in memory only): who has the puck next and when, who has it after 6 s (real), goals, knockdowns.

python gen_loose_race.py play OUT.jsonl GAME MINUTES bot|cpu NAME=CONSTANT=VALUE,... ...     (rom_bot_brain.py's constants; the first: as it is)
python gen_loose_race.py report OUT.jsonl ..."""
import copy
import json
import random
import sys
import time
from pathlib import Path

import bot_run as R
import lowload
from emu import Emu
from gen_attack_chances import load
from paths import WORK

GOALS, PUCK, DICE, LONG = (0xC6DA, 0xCA3E), 0xB04A + 14 * 128, (1, 2), 360
BRAIN = Path(__file__).with_name("rom_bot_brain.py")


def play(path, game, minutes, foe, *versions):
    lowload.gentle()
    end, t = time.time() + 60 * minutes, game % 2
    e = Emu(R.RETAIL)
    e.unserialize((WORK / f"bot_start_{game // 2 % 16:02d}.state").read_bytes())
    e.setl(0xD066, 0x9E3779B1 * (game + 1) & 0xFFFFFFFF | 1)
    mods = {}
    for v in versions:
        name, _, z = v.partition("=")
        mods[name] = M = load(BRAIN, "race_" + name)
        for k, x in (q.split("=") for q in filter(None, z.split(","))):
            assert hasattr(M, k), k
            setattr(M, k, int(x))
    F = load(BRAIN, "race_them")
    F.CHASE = 0
    first = next(iter(mods.values()))
    own = first.Brain.loose

    def loose(self):
        self.looked = self.frame
        return own(self)
    first.Brain.loose = loose
    me, them = first.RomBot(t), F.RomBot(1 - t) if foe == "bot" else None

    def frame(a, d):
        e.setw(0xC328 + 2 * t, 1 + t)
        e.setw(0xC328 + 2 * (1 - t), 2 - t if d else 0)
        pads = [[], []]
        pads[t] = a.step(e)
        if d:
            pads[1 - t] = d.step(e)
        e.run(1, hold=pads[0], hold2=pads[1])
        return "C" in pads[t]
    f = still = 0
    last, loops = -99, None
    with open(path, "a") as out:
        while time.time() < end:
            frame(me, them)
            f += 1
            if e.w(0xC468) < 60:
                e.setw(0xC468, 280)
            if f % 60 == 0:
                q = (e.w(0xC468), e.sw(PUCK), e.sw(PUCK + 20))
                still = still + 1 if q == loops else 0
                loops = q
                if still >= 10:                            # a page waits for a button
                    e.run(4, hold=["START"])
                    still = 0
            if f % 4 == 0:
                lowload.breathe()
            b = me.brain
            if e.b(0xFFF7) or e.w(0xC2EA) & 0x0D0D or f - last < 60 or getattr(b, "looked", -1) != b.frame or b.me < 0 or b.m.pos == 0 or b.ps:
                continue
            far = first.hyp(b.pk.x - b.m.x, b.pk.y - b.m.y)
            if far < 40:
                continue
            last, st, g = f, e.serialize(), [e.w(a) for a in GOALS]
            foes = [first.hyp(b.sk[o].x - b.pk.x, b.sk[o].y - b.pk.y) for o in b.theirs if not b.off(b.sk[o])]
            row = dict(game=game, f=f, foe=foe, far=far, theirs=min(foes + [999]), res={})
            for n, M in mods.items():
                for sd in DICE:
                    e.unserialize(st)
                    e.setl(0xD066, random.Random(f"{game}/{f}/{sd}").getrandbits(32) | 1)
                    a2, d2 = M.RomBot(t), copy.deepcopy(them)
                    a2.brain = M.Brain(t, 1)
                    a2.brain.__dict__.update({k: copy.deepcopy(v) for k, v in vars(b).items()})
                    a2.brain.events = []
                    won = when = None
                    c = had = ours = 0
                    for i in range(LONG):
                        c += frame(a2, d2)
                        o = e.sw(0xB7AA)
                        if o >= 0 and won is None:
                            won, when = int(o // 6 == t), i
                        if i >= 60 and o >= 0:
                            had += 1
                            ours += o // 6 == t
                        if [e.w(a) for a in GOALS] != g:
                            break
                    row["res"].setdefault(n, []).append([won, when, c, ours / max(1, had), e.w(GOALS[t]) - g[t] - e.w(GOALS[1 - t]) + g[1 - t]])
                    lowload.breathe()
            out.write(json.dumps(row) + "\n")
            out.flush()
            e.unserialize(st)


def report(files):
    rows = [json.loads(x) for p in files for x in open(p)]
    for foe in ("bot", "cpu"):
        G = [r for r in rows if r["foe"] == foe]
        for what, A in (("all", G), ("theirs nearer", [r for r in G if r["theirs"] < r["far"]]), ("he is nearer", [r for r in G if r["theirs"] >= r["far"]])):
            if len(A) < 5:
                continue
            print(f"against {foe}, {what}: {len(A)} loose pucks, {len(DICE)} dice each")
            names = list(A[0]["res"])
            for n in names:
                def col(i, s=1, z=0):
                    q = [sum((x[i] if x[i] is not None else z) for x in r["res"][n]) / len(DICE) for r in A]
                    w = [a - sum((x[i] if x[i] is not None else z) for x in r["res"][names[0]]) / len(DICE) for a, r in zip(q, A)]
                    m = sum(w) / len(w)
                    return f"{s * sum(q) / len(q):6.1f} ({s * m:+5.1f} +- {s * (sum((x - m) ** 2 for x in w) / max(1, len(w) - 1) / len(w)) ** .5:.1f})"
                print(f"  {n:8s} his side has it next {col(0, 100, .5)} in 100, after {col(1, 1, LONG)} frames; share of the puck after 1 s (real) {col(3, 100)}; goals {col(4, 100)} in 100; C {col(2)}")


if __name__ == "__main__":
    if sys.argv[1] == "play":
        play(sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), *sys.argv[5:])
    else:
        report(sys.argv[2:])
