"""The Genesis ROM bot's goalie against an attack from behind the net (2026-12-28, after a top player's games: he slides past his post and skates
into the side of the net). The bot's twin plays itself on the unchanged game; the attacking side takes the puck in, goes behind the net, skates
side to side there a while, then comes out at a post to shoot or passes to a mate in front. At each moment its carrier crosses the goal line the
same moment is played out by every version of the goalie, on the same dice; states in memory only. The bot is at home in even games.

python gen_behind_net.py play OUT.jsonl GAME MINUTES NAME=CONSTANT=VALUE,... ...     (rom_bot_brain.py's constants; NAME= alone: as it is)
python gen_behind_net.py report OUT.jsonl ...
NHL94_RUSHES=1: ordinary rushes instead, so that the goalie is no worse there; NHL94_RUSHES=150,230: from this far out.
NHL94_WEAVE=1: he stays behind the net, side to side; `nets` instead of `report`: each net on its own, with the puck behind the line: how far the goalie
is from where the puck's side has him, how much of the time he is up against the net, and how long he takes from post to post."""
import copy
import json
import os
import random
import sys
import time
from pathlib import Path

import bot_run as R
import lowload
from emu import Emu
from gen_attack_chances import load
from paths import WORK

GOALS, SEEDS, LENGTH, NET = (0xC6DA, 0xCA3E), (1, 2, 3), 300, 264
BEHIND = not os.environ.get("NHL94_RUSHES")            # NHL94_RUSHES=1: the bot's own attack, from its rushes 60 to 120 out
FROM = tuple(map(int, os.environ.get("NHL94_RUSHES", "").split(","))) if "," in os.environ.get("NHL94_RUSHES", "") else (60, 120)
WEAVE = bool(os.environ.get("NHL94_WEAVE"))
BRAIN = Path(__file__).with_name("rom_bot_brain.py")


def attacker(W):
    class Behind(W.Brain):
        """The brain, but in the zone he goes behind the net and attacks from there."""
        wrap = None

        def carry(self):
            ax, ay, s = self.ax, self.ay, self.s
            if ay < 100 or self.ps:
                self.wrap = None
                return super().carry()
            if self.wrap is None:                    # the side he goes in by, turns behind the net, what he does then
                self.wrap = [1 if ax > 0 else -1, 99 if WEAVE else self.rnd() % 4, self.rnd() < 128]
            side, turns, passes = self.wrap
            if ay < 270 and turns >= 0 and not self.t_behind(ay):
                x, y = side * 62, 284                # to the corner of the net, wide of it
                return self.to(x - ax, y - ay)
            if turns > 0:                            # behind it, side to side
                if side * ax < -34:
                    self.wrap[0], self.wrap[1] = -side, turns - 1
                return self.to(-side * 60 - ax, 284 - ay)
            if turns == 0:
                self.wrap[1], self.wrap[0] = -1, 1 if ax > 0 else -1
            if passes:
                k = self.front()
                if k >= 0:
                    self.wrap = None
                    return self.pass_to(k)
            side = self.wrap[0]
            if side * ax < 34 and ay > 250:          # out from behind, round the post
                return self.to(side * 60 - ax, 280 - ay)
            if ay > 246:
                return self.to(side * 34 - ax, 236 - ay)
            self.wrap = None
            self.set(W.WRIST)
            return -1

        def t_behind(self, ay):
            return ay >= 270

        def to(self, dx, dy):
            return self.view(W.dir8(dx, dy))

        def front(self):
            best, room = -1, 25
            for k in self.mine:
                q = self.sk[k]
                if k != self.me and not self.off(q) and abs(q.x) < 60 and 20 < NET - self.s * q.y < 110:
                    r = min([99] + [W.hyp(self.sk[o].x - q.x, self.sk[o].y - q.y) for o in self.theirs if not self.off(self.sk[o])])
                    if r > room:
                        best, room = k, r
            return best
    return Behind


def play(path, game, minutes, *versions):
    lowload.gentle()
    end, t = time.time() + 60 * minutes, game % 2    # t: the side whose goalie is tried
    W, F = load(BRAIN, "brain_goalie"), load(BRAIN, "brain_attack")
    sets = {}
    for v in versions:
        name, _, z = v.partition("=")
        sets[name] = {k: int(x) for k, x in (q.split("=") for q in filter(None, z.split(",")))}
        assert all(hasattr(W, k) for k in sets[name])
    base = {k: getattr(W, k) for z in sets.values() for k in z}
    e = Emu(R.RETAIL)
    e.unserialize((WORK / f"bot_start_{game // 2 % 16:02d}.state").read_bytes())
    e.setl(0xD066, 0x9E3779B1 * (game + 1) & 0xFFFFFFFF | 1)
    ours, foe = W.RomBot(t), F.RomBot(1 - t)
    foe.brain = (attacker(F) if BEHIND else F.Brain)(1 - t, 77 + game)
    foe.brain.events = []

    def frame(a, b):
        e.setw(0xC328 + 2 * t, 1 + t)
        e.setw(0xC328 + 2 * (1 - t), 2 - t)
        pads = [[], []]
        pads[t], pads[1 - t] = a.step(e), b.step(e)
        e.run(1, hold=pads[0], hold2=pads[1])
        return pads[t]
    f, last, still, loops = 0, -999, 0, None
    with open(path, "a") as out:
        while time.time() < end:
            frame(ours, foe)
            f += 1
            if e.w(0xC468) < 60:
                e.setw(0xC468, 280)
            if f % 60 == 0:
                q = (e.w(0xC468), e.sw(0xB04A + 14 * 128), e.sw(0xB04A + 14 * 128 + 20))
                still = still + 1 if q == loops else 0
                loops = q
                if still >= 10:                      # a page waits for a button
                    e.run(4, hold=["START"])
                    still = 0
            if f % 4 == 0:
                lowload.breathe()
            b = foe.brain
            if not hasattr(b, "me") or not hasattr(b, "s"):
                continue
            if e.b(0xFFF7) or e.w(0xC2EA) & 0x0D0D or f - last < 200 or b.owner != b.me or b.me < 0 or b.ps or b.sk[b.me].pos == 0 or not (b.s * b.m.y >= 258 if BEHIND else FROM[0] <= NET - b.s * b.m.y <= FROM[1] and b.s * b.m.vy > 51):
                continue
            last, st, res = f, e.serialize(), {}
            for name, z in sets.items():
                for k, v in {**base, **z}.items():
                    setattr(W, k, v)
                for s in SEEDS:
                    e.unserialize(st)
                    e.setl(0xD066, random.Random(f"{game}/{f}/{s}").getrandbits(32) | 1)
                    o, u = copy.deepcopy(foe), copy.deepcopy(ours)
                    o.brain.seed = random.Random(f"{game}/{f}/{s}/a").getrandbits(16)
                    net, lag, seen, touch, cross, side, since = 0, 0, 0, 0, [], 0, 0
                    g, n, out_, stuck, past, held = [e.w(a) for a in GOALS], 0, 0, 0, 0, 0
                    for i in range(LENGTH):
                        h = frame(u, o)
                        d = u.brain
                        if getattr(d, "me", -1) >= 0 and hasattr(d, "m") and d.m.pos == 0 and d.owner != d.me:
                            sn, m = 1 if d.m.y > 0 else -1, d.m
                            depth = NET - sn * m.y
                            n += 1
                            if sn * d.pk.y > 262 and i >= 20:          # the puck behind the line: his place by its side
                                net, seen = sn, seen + 1
                                miss = abs(max(-11, min(11, d.pk.x)) - m.x)
                                lag += miss
                                at = 0xB04A + 128 * (12 if (e.sw(0xB04A + 128 * 12 + 20) > 0) == (sn > 0) else 13)     # the net: an oval to a player, 32 by 11
                                dx, dy = m.x - e.sw(at), m.y - e.sw(at + 20)
                                touch += dx * dx / 1024 + dy * dy / 121 <= 1.15
                                if abs(d.pk.x) > 8:                    # the puck gone over to the other side: how long till he is there
                                    q = 1 if d.pk.x > 0 else -1
                                    if side and q != side:
                                        since = i
                                    side = q
                                    if since and miss <= 4:
                                        cross.append(i - since)
                                        since = 0
                            past += depth < 0        # behind the goal line
                            beside = abs(m.x) > 18 and depth < 6
                            out_ += beside           # outside his post, at the line or behind it
                            stuck += beside and bool(h) and W.hyp(m.vx, m.vy) < 40        # pushing and not moving
                        lost = d.owner in d.mine
                        held = held + 1 if lost else 0
                        if [e.w(a) for a in GOALS] != g or e.b(0xFFF7) or held > 30:
                            break
                    res.setdefault(name, []).append((e.w(GOALS[1 - t]) - g[1 - t], n, past, out_, stuck, i, net, lag, seen, touch, cross))
                    lowload.breathe()
            for k, v in base.items():
                setattr(W, k, v)
            out.write(json.dumps(dict(game=game, f=f, res=res)) + "\n")
            out.flush()
            e.unserialize(st)


def report(files):
    v = [json.loads(x) for p in files for x in open(p)]
    names = list(v[0]["res"])
    print(f"{len(v)} attacks from behind the net, {len(SEEDS)} dice each")
    for name in names:
        q = [x for r in v for x in r["res"][name]]
        n = sum(x[1] for x in q) or 1
        d = [sum(x[0] for x in r["res"][name]) / len(SEEDS) - sum(x[0] for x in r["res"][names[0]]) / len(SEEDS) for r in v]
        m = sum(d) / len(d)
        sd = (sum((x - m) ** 2 for x in d) / max(1, len(d) - 1) / len(d)) ** .5
        print(f"  {name:16s} goals against {100 * sum(x[0] for x in q) / len(q):5.1f} in 100 ({100 * m:+.1f} +- {100 * sd:.1f}) | the bot has him {n / len(q):.0f} frames; behind the line {100 * sum(x[2] for x in q) / n:.1f}%,"
              f" outside his post {100 * sum(x[3] for x in q) / n:.1f}%, pushing at the net {100 * sum(x[4] for x in q) / n:.1f}% | attacks with 15+ frames of that {100 * sum(x[4] >= 15 for x in q) / len(q):.1f}%")


def nets(files):
    v = [json.loads(x) for p in files for x in open(p)]
    for net, what in ((1, "top net"), (-1, "bottom net")):
        for name in v[0]["res"]:
            q = [x for r in v for x in r["res"][name] if x[6] == net]
            n = sum(x[8] for x in q) or 1
            c = sorted(z for x in q for z in x[10]) or [0]
            print(f"{what:11s}{name:9s} {len(q):4d} stretches, {n} frames with the puck behind the line: {sum(x[7] for x in q) / n:4.1f} from his place, at the net itself {100 * sum(x[9] for x in q) / n:4.1f}% of them,"
                  f" outside his post {100 * sum(x[3] for x in q) / max(1, sum(x[1] for x in q)):.1f}%, goals {100 * sum(x[0] for x in q) / max(1, len(q)):.1f} in 100 | over to the other post {len(c)} times, in {sum(c) / len(c):.1f} frames, half within {c[len(c) // 2]}, one in ten over {c[len(c) * 9 // 10]}")


if __name__ == "__main__":
    if sys.argv[1] == "play":
        play(sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), *sys.argv[5:])
    else:
        dict(report=report, nets=nets)[sys.argv[1]](sys.argv[2:])
