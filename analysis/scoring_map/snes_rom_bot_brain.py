"""The SNES ROM bot's brain (docs/ROM_BOT_PLAN.md step 8): the Python twin the 65816 assembly is written from and checked against. It is
the Genesis ROM bot's brain (rom_bot_brain.py: the same block of numbers, whole numbers only) with the SNES's own rules on top, those of
SNES Bot 9 that a small bot keeps (snes_bot.py):

  - the pad: the Genesis's C is A (shoot, one-timer, burst); B is B; the goalie is taken with X (B gives a skater back)
  - no backhand from over 40 out: that press is dropped
  - the one-timer's d-pad held the way the pass is crossing, from the press to the strike
  - a wrist shot's or a dump-in's d-pad held 8 decisions past the release
  - their goalie in his crease: round him, never into him; off him once he has the puck covered
  - its goalie holds the puck up to 240 decisions while every lane is covered
  - no EA Special and no CB check (Genesis moves)

SnesRomBot is it at a pad of the harness (snes_bot_vs.py's option "rom"). It decides once a frame, as SA-1 builds do; a 30 frames a second
build would miss its one-frame presses.
NHL94_SROM="gk=0,deke=0,backhand=1,aim=0": rules off, for trials."""
import os

import rom_bot_brain as G
import snes_view as V
from rom_bot_brain import A, B, C, DOWN, LEFT, NET, PADS, RIGHT, UP, div, dir8, hyp

X = 128
DPAD = UP | DOWN | LEFT | RIGHT
PENSHOTLIVE, TMOT, TMSCORE = 0x1E9D, 0x17D6, 0x178E
RULES = dict(gk=1, deke=1, backhand=0, aim=1, ot=1, keep=1, dekehold=0)
RULES.update((k, int(v)) for k, _, v in (p.partition("=") for p in os.environ.get("NHL94_SROM", "").split(",") if p))


class SnesBrain(G.Brain):
    def __init__(self, team, seed=1, rules=None):
        super().__init__(team, seed)
        self.r = dict(RULES, **(rules or {}))
        self.aim_n = self.aim_d = 0                  # a shot's d-pad, held aim_n more decisions
        self.ot_n = self.ot_d = self.ot_was = self.ot_hit = 0     # a one-timer's
        self.a_was = 0                               # A was down at the last decision
        self.shot_now = 0

    # ---- the rules that differ

    def shot(self, kind):
        super().shot(kind)
        self.shot_now = kind in ("wrist", "dump") or kind == "deke" and self.r["dekehold"]

    def ea_room(self):
        return False

    def alone(self):
        return bool(self.r["deke"]) and super().alone()

    def goalie(self):
        a = super().goalie() if self.r["gk"] else -1
        return X if a == B and self.gk_take == self.frame else a

    def goalie_pass(self):
        a = super().goalie_pass()
        return 0 if a & B and self.t < 240 and not self.lane_clear else a

    @property
    def lane_clear(self):
        """Has any mate a clear lane from the goalie: what goalie_pass has just worked out."""
        m, sk = self.m, self.sk
        for k in self.mine:
            q = sk[k]
            if k == self.me or self.off(q):
                continue
            dx, dy = q.x - m.x, q.y - m.y
            L = hyp(dx, dy)
            if not any(not self.off(sk[o]) and (hyp(sk[o].x - q.x, sk[o].y - q.y) < 22 or hyp(sk[o].x - m.x, sk[o].y - m.y) < 22
                                                or self.on_path(sk[o], dx, dy, L, 22)) for o in self.theirs):
                return True
        return False

    # ---- the decision

    def step(self, sk, puck, carrier, ps, ticks=1):
        c_was, self.shot_now, self.m = self.c_left, 0, None
        out = super().step(sk, puck, carrier, ps, ticks)
        if self.m is None or not any(sk[k].flags & 8 for k in self.mine):
            return 0
        self.cb = 0                                  # no CB check
        if self.r["ot"]:
            out = self.one_timer(out, self.c_left == 3 and c_was != 3)
        if self.r["keep"]:
            out = self.keep_off(out)
        if out & C and not self.a_was and not self.r["backhand"] and self.owner == self.me and self.m.pos != G.G and self.backhand():
            out &= ~C
        self.a_was = out & C
        if self.shot_now and self.r["aim"]:
            self.aim_n, self.aim_d = 8, out & DPAD
        elif self.aim_n:
            self.aim_n -= 1
            out = out & ~DPAD | self.aim_d
        return out

    def one_timer(self, out, pressed):
        vx = self.pk.vx
        if pressed:
            self.ot_n = 0
            if abs(vx) > 77:
                self.ot_n, self.ot_d, self.ot_was, self.ot_hit = 41, RIGHT if vx > 0 else LEFT, self.pk.ots, 0
        if not self.ot_n:
            return out
        self.ot_n -= 1
        if self.pk.ots != self.ot_was and not self.ot_hit:
            self.ot_hit, self.ot_n = 1, 1            # struck: this decision and one more
        elif self.owner >= 0:
            self.ot_n = 0
            return out
        return out & ~DPAD | self.ot_d

    def backhand(self):
        """The net 34+ degrees to the side his stick isn't on, from over 40 out."""
        m = self.m
        ny = (NET if self.sk[self.gi].y > 0 else -NET) - m.y
        if abs(ny) <= 40:
            return False
        dx, dy, f = -m.x, ny, m.face
        fx, fy = (0, 1, 1, 1, 0, -1, -1, -1)[f], (1, 1, 0, -1, -1, -1, 0, 1)[f]
        ahead, right = dx * fx + dy * fy, dx * fy - dy * fx
        side = -right if m.left else right
        return side > 0 and (ahead <= 0 or side * 256 > ahead * 173)

    def keep_off(self, out):
        sk, m, pk = self.sk, self.m, self.pk
        g = next((k for k in self.theirs if sk[k].pos == G.G), -1)
        if g < 0 or m.pos == G.G:
            return out
        q = sk[g]
        if abs(q.x) > 40 or not 228 <= abs(q.y) <= 259:
            return out
        dx, dy = q.x - m.x, q.y - m.y
        d = hyp(dx, dy)
        if d < 60 and self.owner != self.me and (self.owner == g or self.owner < 0 and hyp(pk.x - q.x, pk.y - q.y) < 30):
            return PADS[dir8(-dx, -dy)]              # he has it covered: off him, nothing pressed
        if d >= 40:
            return out
        vx = (1 if out & RIGHT else 0) - (1 if out & LEFT else 0)
        vy = (1 if out & UP else 0) - (1 if out & DOWN else 0)
        if not vx and not vy:
            vx, vy = m.vx, m.vy
        if vx * dx + vy * dy <= 0:
            return out
        tx, ty = (-dy, dx) if dx * vy - dy * vx >= 0 else (dy, -dx)          # round him, the side nearer his way
        return out & ~DPAD | PADS[dir8(tx - (77 * dx >> 8), ty - (77 * dy >> 8))]


class SnesRomBot:
    NAMES = ((UP, "UP"), (DOWN, "DOWN"), (LEFT, "LEFT"), (RIGHT, "RIGHT"), (B, "B"), (C, "A"), (X, "X"))

    def __init__(self, team, version=None, rules=None):
        self.team, self.brain, self.log, self.frame, self.rules = team, None, [], 0, rules
        self.late, self.goals = [0] * G.LATE[G.LEVEL], 0

    def goal(self, e):
        g = e.w(TMSCORE + 2 * self.team)
        if g > self.goals:                           # ours: by the last shot's kind
            last = next((x for x in reversed(self.log) if x["ev"] == "shot"), None)
            self.log.append(dict(f=self.frame, ev="goal", kind=last["kind"] if last and self.frame - last["f"] < 240 else "other"))
        self.goals = g

    def step(self, e):
        if self.brain is None:
            self.brain = SnesBrain(self.team, e.w(0x0700) * 7 + 0x4d3 & 0xFFFF | 1, self.rules)
            self.brain.events = []
        self.frame += 1
        self.goal(e)
        self.late.append(self.brain.step(*read(e, self.team)))
        out = self.late.pop(0)
        self.log += [dict(f=self.frame, ev="shot", kind=k) for k in self.brain.events]
        self.brain.events.clear()
        return [n for b, n in self.NAMES if out & b]


def read(e, team):
    """The reader's block, from the harness's memory."""
    sk = []
    for k in range(12):
        i, q = 2 * k, G.Sk()
        q.k, q.x, q.y = k, V.sw(e, V.XPOS + i), V.sw(e, V.YPOS + i)
        q.vx, q.vy = V.sw(e, V.XVEL + i) >> 4, V.sw(e, V.YVEL + i) >> 4
        q.anim, q.pos, q.flags, q.face = e.w(V.ANIM + i), e.w(V.POSITION + i) & 0xFF, e.w(V.FLAGS + i) & 0xFF, e.w(V.FACING + i) & 7
        q.left, q.shp, q.wt = 0 if e.w(V.ATTR + i) & 0x0800 else 1, e.w(V.SHOTSPD + i) & 0xFF, 0
        sk.append(q)
    i, p = 2 * V.PUCK, type("Puck", (), {})()
    p.x, p.y, p.z = V.sw(e, V.XPOS + i), V.sw(e, V.YPOS + i), V.sw(e, V.PUCKZ)
    p.vx, p.vy, p.ots = V.sw(e, V.XVEL + i) >> 4, V.sw(e, V.YVEL + i) >> 4, e.w(TMOT + 2 * team)
    c = e.w(V.PUCKC)
    return sk, p, c // 2 if c < 24 else -1, bool(e.w(PENSHOTLIVE))
