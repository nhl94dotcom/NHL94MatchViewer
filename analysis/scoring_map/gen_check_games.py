"""Whole games of the Genesis ROM bot's twin with settings changed, against a hard checker (2026-12-28; the SNES's: snes_hard_checker.py): it
skates to where the carrier will be and presses C, as people check the bots.

python gen_check_games.py play OUT.jsonl GAME cpu|huntN|gkN [CONSTANT=VALUE,...]    huntN: the checker, its whole pad N frames late; gkN: the bot, its goalie late
python gen_check_games.py report FOLDER       (files NAME_FOE_GAME.jsonl)"""
import importlib.util
import json
import sys
import time
from collections import Counter, defaultdict, deque
from pathlib import Path


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name("rom_bot_brain.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def checker(W):
    """The brain with a defence that only goes for the carrier's body."""
    class Hunter(W.Brain):
        def defence(self):
            o, sk, m = self.owner, self.sk, self.m
            if o not in self.theirs or sk[o].pos == W.G or m.pos == W.G:
                return super().defence()
            c = sk[o]
            d = W.hyp(c.x - m.x, c.y - m.y)
            near = min([999] + [W.hyp(sk[k].x - c.x, sk[k].y - c.y) for k in self.mine if k != self.me and not self.off(sk[k])])
            T = min(24, d * 256 // (W.hyp(m.vx, m.vy) + 200))
            tx, ty = c.x + (T * c.vx >> 8), c.y + (T * c.vy >> 8)
            ty += 6 if -self.s * W.NET > c.y else -6            # a little to his own net's side
            a = self.go(tx - m.x, ty - m.y)
            if near + 40 < d and self.frame % 20 == 0:
                a |= W.B
            elif d < 55 and self.frame % 12 == 0 and (c.x - m.x) * (m.vx - c.vx) + (c.y - m.y) * (m.vy - c.vy) > 100 * d:
                a |= W.C
            return a
    return Hunter


def play(path, game, foe, sets=""):
    import bot_run as R
    import lowload
    from bot_level_test import Quiet
    from emu import Emu
    from paths import WORK
    lowload.gentle()
    side, seed = game % 2, game // 2
    W, F = load("brain_us"), load("brain_them")
    for z in filter(None, sets.split(",")):
        k, v = z.split("=")
        assert hasattr(W, k), k
        setattr(W, k, int(v))
    us, them = W.RomBot(side), F.RomBot(1 - side) if foe != "cpu" else None
    late = deque([[]] * int(foe.lstrip("huntgk") or 0)) if them else None
    c = Counter()
    acts, state = [], dict(was=None, phase=0)

    class Us:
        log = us.log

        def step(self, e):
            b, n = us.brain, len(us.log)
            out = us.step(e)
            b = us.brain
            o = e.sw(0xB7AA)
            w = state["was"]
            live = not e.b(0xFFF7)
            for z in us.log[n:]:
                if z["ev"] == "shot":
                    state["shot"] = us.frame
            now = e.w(0xCA3E if side else 0xC6DA)
            if now > state.get("goals", now) and acts and us.frame - acts[-1][3] < 90:
                acts[-1][4] = 1
            state["goals"] = now
            if live and w is not None and o != w and us.frame - state.get("shot", -99) > 25 and state["phase"] not in (W.PASS, W.SHOT, W.WRIST, W.SLAP, W.DUMP, W.EA, W.EA2, W.SWING):
                q = b.sk[w]                                  # gone, and no pass or shot of his
                if any(b.sk[k].pos != W.OFF and W.hyp(b.sk[k].x - q.x, b.sk[k].y - q.y) < 30 for k in b.theirs):
                    y = b.s * q.y if hasattr(b, "s") else 0
                    c["off def" if y < -89 else "off neu" if y <= 89 else "off att"] += 1
            if live and b.me >= 0 and o == b.me and b.sk[o].pos != W.G:
                c["carried"] += 1
            if state.get("pass") and o >= 0 and o != state["pass"][1]:     # who has the puck next
                c[state["pass"][0] + (" kept" if o in b.mine else " lost")] += 1
                state["pass"] = None
            if b.phase == W.PASS and state["phase"] != W.PASS:
                state["pass"] = ("pressed" if getattr(b, "why", 0) else "relief" if b.relief else "across", b.passer)
                b.why = 0
                c["relief" if b.relief else "one-timer pass"] += 1
            state["was"] = o if o == getattr(b, "me", -1) and b.sk[o].pos not in (W.G, W.OFF) else None
            state["phase"] = b.phase
            if o in b.mine:
                state["y"], state["had"] = b.s * b.sk[o].y if hasattr(b, "s") else 0, True
                c["entries"] += state["y"] > 89 and not state.get("in")
                state["in"] = state["y"] > 89
            elif o in b.theirs:
                state["in"] = False
            for z in us.log[n:]:
                if z["ev"] == "shot":
                    acts.append([z["kind"], b.out, abs(b.ax), us.frame, 0])
            return out

        def __getattr__(self, k):
            return getattr(us, k)

    class Them:
        log = []

        def step(self, e):
            if foe.startswith("hunt") and them.brain is None:
                them.brain = checker(F)(1 - side, e.w(0xD068) | 1)
                them.brain.events = []
            h = them.step(e)
            if foe.startswith("gk") and them.brain.frame not in (them.brain.gk_on, them.brain.gk_take):
                late.append([])
                late.popleft()
                return h
            late.append(h)
            return late.popleft()

        def __getattr__(self, k):
            return getattr(them, k)

    own = R.Bot
    R.Bot = lambda team, v: Quiet(Us() if team == side else Them())
    if foe == "cpu":
        side_ok = side == 0                                  # bot_run has the bot at home against the computer
        assert side_ok, "even games against the computer"
    e, t = Emu(R.RETAIL), time.time()
    r = R.play(e, (WORK / f"bot_start_{seed % 16:02d}.state").read_bytes(), 0x9E3779B1 * (seed + 1) & 0xFFFFFFFF, home=R.VERSION, away=None if foe == "cpu" else R.VERSION)
    R.Bot = own
    row = dict(game=game, foe=foe, sets=sets, ok=r["frames"] < R.MAX_FRAMES, gf=r["score"][side], ga=r["score"][1 - side], sf=r["shots"][side], sa=r["shots"][1 - side],
               pen=r["penalties"][side], drawn=r["penalties"][1 - side], secs=round(time.time() - t), counts=dict(c), acts=acts)
    Path(path).write_text(json.dumps(row) + "\n")


def report(folder):
    G = defaultdict(lambda: defaultdict(list))
    for f in sorted(Path(folder).glob("*.jsonl")):
        name, foe, _ = f.stem.split("_")
        G[foe][name].append(json.loads(f.read_text()))
    for foe, D in G.items():
        print(f"== against {foe}")
        for name in sorted(D, key=lambda k: (k != "now", k)):
            R = D[name]
            n = len(R)
            k = lambda q: sum(r["counts"].get(q, 0) for r in R) / n
            d = [r["gf"] - r["ga"] for r in R]
            m = sum(d) / n
            off = [k("off " + z) for z in ("def", "neu", "att")]
            sh, gl = Counter(a[0] + (" wide" if a[2] >= 45 else "") for r in R for a in r["acts"]), Counter(a[0] + (" wide" if a[2] >= 45 else "") for r in R for a in r["acts"] if a[4])
            wide = sum(a[2] >= 45 and a[1] < 110 for r in R for a in r["acts"])
            print(f"  {name:8s}{n:2d} games {sum(r['gf'] for r in R) / n:5.2f}-{sum(r['ga'] for r in R) / n:4.2f}, margin {m:+.2f} +- {(sum((x - m) ** 2 for x in d) / max(1, n - 1) / n) ** .5:.2f}"
                  f" | shots {sum(r['sf'] for r in R) / n:.1f}-{sum(r['sa'] for r in R) / n:.1f} | taken off the puck {sum(off):.1f} (own end, middle, theirs {off[0]:.1f} {off[1]:.1f} {off[2]:.1f}),"
                  f" {sum(off) / max(.01, k('carried') / 3600):.1f} a minute carried | one-timer passes {k('one-timer pass'):.1f}, others {k('relief'):.1f} | entries {k('entries'):.1f}"
                  f" | next puck ours: " + ", ".join(f"{z} {100 * k(z + ' kept') / max(.01, k(z + ' kept') + k(z + ' lost')):.0f}% of {k(z + ' kept') + k(z + ' lost'):.0f}" for z in ("across", "relief", "pressed")) +
                  f" | wide shots {wide / n:.1f} | penalties {sum(r['pen'] for r in R) / n:.1f}, drawn {sum(r['drawn'] for r in R) / n:.1f} | {sum(r['secs'] for r in R) / n:.0f} s"
                  f"\n           goals / shots by kind: " + ", ".join(f"{a} {gl[a]}/{b}" for a, b in sh.most_common()))


if __name__ == "__main__":
    if sys.argv[1] == "play":
        play(sys.argv[2], int(sys.argv[3]), *sys.argv[4:])
    else:
        report(sys.argv[2])
