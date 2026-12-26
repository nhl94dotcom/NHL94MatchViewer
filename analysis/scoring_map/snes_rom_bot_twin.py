"""The SNES ROM bot's twin in the harness: romhacks/rombot94s/brain.py run as Python (py65816.py makes the ROM's code from the same file).

RomTwin(team).step(e): a pad for snes_bot_vs.py ("twin"). made_up(seed): one made-up decision after another, skaters moving about.
python snes_rom_bot_twin.py against [N] [SEED]    N made-up decisions, brain.py (checked: every word fits) against snes_rom_bot_brain.py"""
import os
import random
import sys
from pathlib import Path

import py65816
import snes_rom_bot_brain as first
import snes_rom_bot_plays
import snes_view as V

BRAIN = Path(os.environ.get("NHL94_SROM_BRAIN") or Path(__file__).resolve().parent / "romhacks" / "rombot94s" / "brain.py")     # (another version of it)
KINDS = ("pass", "wrist", "deke", "slap")
ARRAYS = dict(X=V.XPOS, Y=V.YPOS, POS=V.POSITION, FLAGS=V.FLAGS, ATTR=V.ATTR, FACE=V.FACING, SHP=V.SHOTSPD)


def new(team, seed=1, level=0, checked=False, brain=None):
    m = py65816.load(Path(brain or BRAIN), checked)
    if hasattr(m, "NN"):                             # people's goals to follow
        m.LIBRARY = snes_rom_bot_plays.library()
    m.reset()
    m.seed, m.frame, m.my0, m.level, m.ticks = py65816.s16(seed), 1000, 6 * team, level, 1
    return m


def in_net(b):
    """The decision just made by a ROM bot's brain (either system's) was its goalie's defending: taking him or moving him. (The phase GOALIE isn't: that
    is the goalie holding the puck; a "late goalie" by it, before 2026-12-26, was never late.)"""
    return b.frame in (b.gk_on, b.gk_take)


def fill(m, e, team):
    """The reader, from the harness's memory."""
    for n, a in ARRAYS.items():
        q = getattr(m, n)
        for k in range(15):
            q[k] = V.sw(e, a + 2 * k)
    for k in range(15):
        m.VX[k], m.VY[k] = V.sw(e, V.XVEL + 2 * k) >> 4, V.sw(e, V.YVEL + 2 * k) >> 4
    c = e.w(V.PUCKC)
    m.PZ, m.ots, m.ps, m.owner = V.sw(e, V.PUCKZ), V.sw(e, first.TMOT + 2 * team), int(bool(e.w(first.PENSHOTLIVE))), c // 2 if c < 24 else -1


class RomTwin(first.SnesRomBot):
    def step(self, e):
        if self.brain is None:
            self.brain = new(self.team, e.w(0x0700) * 7 + 0x4d3 & 0xFFFF | 1, first.G.LEVEL)
            self.brain.event = lambda k: self.log.append(dict(f=self.frame, ev="shot", kind=KINDS[k]))
        self.frame += 1
        self.goal(e)
        fill(self.brain, e, self.team)
        self.late.append(self.brain.step())
        out = self.late.pop(0)
        return [n for b, n in self.NAMES if out & b]


def made_up(rng):
    """Situations for ever: a carrier somewhere, everyone moving at random speeds for a while; (arrays, PZ, ots, ps, owner)."""
    ots = 0
    while True:
        x, y = [rng.randint(-125, 125) for _ in range(15)], [rng.randint(-270, 270) for _ in range(15)]
        up = rng.choice((1, -1))
        pos = [0, 1, 2, 3, 4, 5] * 2 + [-1, -1, -1]
        for k in (0, 6):
            x[k], y[k] = rng.randint(-20, 20), (up if k else -up) * rng.randint(225, 262)
        for k in range(1, 12):
            if k != 6 and rng.random() < 0.07:
                pos[k] = -1
        vx, vy = [rng.randint(-500, 500) for _ in range(15)], [rng.randint(-500, 500) for _ in range(15)]
        flags = [0] * 15
        for a in (0, 6):
            flags[a + rng.choice((0, 1, 2, 3, 4, 5, 5, 4, 3))] = 8
        owner = rng.choice((-1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11) + tuple(k for k in range(12) if flags[k]) * 4)
        attr, shp, face = [rng.choice((0, 0x800)) for _ in range(15)], [rng.randint(3, 30) for _ in range(15)], [rng.randint(0, 7) for _ in range(15)]
        ps, pz = int(rng.random() < 0.05), -5 if rng.random() < 0.05 else rng.randint(0, 20)
        fx, fy = [q * 256 for q in x], [q * 256 for q in y]
        for f in range(rng.randint(1, 120)):
            for k in range(15):
                if rng.random() < 0.04:
                    vx[k], vy[k], face[k] = rng.randint(-500, 500), rng.randint(-500, 500), rng.randint(0, 7)
                fx[k], fy[k] = max(-32000, min(32000, fx[k] + vx[k])), max(-71000, min(71000, fy[k] + vy[k]))
                x[k], y[k] = fx[k] >> 8, fy[k] >> 8
            if owner >= 0:
                x[14], y[14] = x[owner] + rng.randint(-9, 9), y[owner] + rng.randint(-9, 9)
            if rng.random() < 0.02:
                owner = rng.randint(-1, 11)
            if rng.random() < 0.02:
                ots += 1
            yield dict(X=x, Y=y, POS=pos, FLAGS=flags, ATTR=attr, FACE=face, SHP=shp, VX=vx, VY=vy), pz, ots, ps, owner


def against(n=20000, seed=1):
    rng = random.Random(seed)
    team, level = seed % 2, (0, 2, 3, 4)[seed // 2 % 4]
    first.G.LEVEL = level
    old = first.SnesBrain(team, 12345 + seed)
    old.level = level
    m = new(team, 12345 + seed, level, True)
    for i, (arr, pz, ots, ps, owner) in zip(range(n), made_up(rng)):
        sk = []
        for k in range(12):
            q = first.G.Sk()
            q.k, q.x, q.y, q.vx, q.vy = k, arr["X"][k], arr["Y"][k], arr["VX"][k], arr["VY"][k]
            q.pos, q.flags, q.face, q.shp, q.wt, q.anim = arr["POS"][k] & 255, arr["FLAGS"][k], arr["FACE"][k], arr["SHP"][k], 0, 0
            q.left = 0 if arr["ATTR"][k] & 0x800 else 1
            sk.append(q)
        p = type("P", (), dict(x=arr["X"][14], y=arr["Y"][14], z=pz, vx=arr["VX"][14], vy=arr["VY"][14], ots=ots))()
        for a, v in arr.items():
            getattr(m, a)[:15] = v
        m.PZ, m.ots, m.ps, m.owner, m.ticks = pz, ots, ps, owner, rng.choice((1, 1, 1, 2))
        if old.frame == 32700:                       # brain.py counts "every so often" on 15 bits, the first twin on 16
            old.frame = m.frame = 1000
        a, b = old.step(sk, p, owner, bool(ps), m.ticks), m.step()
        if old.cb_at == old.frame + 4 and old.seed == (m.seed * 25173 + 13849) & 0xFFFF:
            old.seed = m.seed & 0xFFFF               # the first twin still rolls for the Genesis's CB check
        if a != b or old.seed != m.seed & 0xFFFF or old.phase != m.phase or old.t != m.t:
            print(f"seed {seed} decision {i}: first twin {a} phase {old.phase} t {old.t}, brain.py {b} phase {m.phase} t {m.t}; seeds {old.seed} {m.seed & 0xFFFF}; "
                  f"owner {owner} me {m.me} team {team} ps {ps}")
            return 1
    print(f"seed {seed}: {n} decisions the same")
    return 0


if __name__ == "__main__":
    a = [int(x) for x in sys.argv[2:]]
    for s in range(a[1] if len(a) > 1 else 1, (a[1] if len(a) > 1 else 1) + 8):
        against(a[0] if a else 20000, s)
