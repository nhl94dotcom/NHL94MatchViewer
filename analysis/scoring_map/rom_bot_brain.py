"""ROM Bot 2's brain (docs/ROM_BOT_PLAN.md step 3): the Python twin of the assembly, GENS Bot 114's lean rules in whole
numbers as the 68000 has them: 16-bit words, 32-bit products, no roots, no angles, no lists. It sees only the block the
ROM's reader makes. Speeds are in 1/256 of a rink unit a frame (the game's speed word >> 4), chances in 1/256.

Left out of the lean rules: the scripted EA Special (a plan on 6% of the attacks) and the count of how a person's goalie
slides on slapshots. Rough distance everywhere: the longer side + 3/8 of the shorter (within 7%).

RomBot is the brain in the harness (rom_bot_trial.py's trial "brain")."""
import os

VERSION = int(os.environ.get("NHL94_ROMBOT", 4))        # 1: ROM Bot 1's rules, 3: people's goals not followed, for comparing
EA_P = int(os.environ.get("NHL94_EA_P", 160))          # of 256: a free run up his own wing is an EA Special (38 more a stopped deke)
EA_AT = (-84, 184, 181, 181)                         # both nets: a right-hander's release from his left, the way in (1/256)
EA_STAY = tuple(map(int, os.environ.get("NHL94_EA_STAY", "32,60").split(",")))     # an EA Special is dropped with one of them this near, or this near ahead
EA_TURN = (80, 105)                                  # how far before the spot he turns in: a left-hander, a right-hander
DEKE = tuple(map(int, os.environ.get("NHL94_DEKE", "62,14").split(",")))     # the deke: how far from the goalie he cuts back, the frames before the shot
PS_DEKES = ((48, 4), (62, 10))                         # the same on a penalty shot: the second half the time if a person has the goalie
# trials, off by default and not in the ROM (STUDY_NOTES "A night on the ROM bots' offence"); PRESS's last: 0 shoots, 1 on his forehand only, 2 a one-timer pass first, 3 the pass only, 4 the pass, then a shot only if shoot_ok
PRESS = tuple(map(int, os.environ.get("NHL94_PRESS", "0,0,0,0,0").split(",")))     # one of theirs this near, from .. to out, this wide: he passes or shoots
CUT_P = int(os.environ.get("NHL94_CUT_P", 96))          # of 256, a visit: the cross-crease cut, when he comes in on a wing with room
CUT_OUT, CUT_WIDE, CUT_ROOM, CUT_V, CUT_MID, CUT_HOLD, CUT_VIN = (95, 175), (35, 125), 30, 384, 50, 8, (128, 560)     # begun from .. to out, how wide, nobody this near; speed across; where he meets the middle; frames of C; speed in
PS_P = int(os.environ.get("NHL94_PS_P", 128))          # of 256, a visit: the pass shot (angryjay93's), B straight at the net, when it would go in just inside a post
PS_OUT, PS_AT, PS_LANE = (45, 100), (11, 19), 14     # from .. to out, how far off the middle it would cross, none of theirs this near its way
EAX_P, EAX_STAY = int(os.environ.get("NHL94_EAX_P", 128)), (18, 24)     # of 256, a carry: the EA Special up his wing with defenders about (angryjay93's too); dropped with one this near, or this near ahead
FAST = int(os.environ.get("NHL94_FAST", 70))           # one of theirs this near: he decides what to do next twice as soon
OPEN = (1, 15, 26, 30)                               # trial: goalie on his side needed, room, the draw, how far across
SLAP_P = int(os.environ.get("NHL94_SLAP_P", 115))      # of 256: a slot slapshot drawn (3: before the passes)
LEVEL = int(os.environ.get("NHL94_ROMBOT_LEVEL", 0))    # the ROM's word: 0 Expert, 1 Original (the game's own computer), 2 Easy, 3 Medium, 4 Hard
LATE = (0, 0, 8, 4, 2)                               # its buttons, decisions late, by level (as bot_level.py's 25, 50, 75)
GK_TRY = (256, 256, 64, 128, 192)                    # of 256: it takes its goalie against a rush
UP, DOWN, LEFT, RIGHT, B, C, A = 1, 2, 4, 8, 16, 32, 64
PADS = (UP, UP | RIGHT, RIGHT, DOWN | RIGHT, DOWN, DOWN | LEFT, LEFT, UP | LEFT)       # directions 0-7, 0 up, clockwise
NET = 264
NN_OUT, NN_ROOM, NN_KEEP = (40, 155), 15, 11            # people's goals followed: begun from .. to out, one of theirs no nearer; dropped with one this near
FREE, CARRY, PASS, SHOT, WRIST, SLAP, DRIVE, SWING, DUMP, GOALIE, EA, EA2, FOLLOW, PRESS_ON, CUT, PSHOT = range(16)          # what the carrier is at
G, OFF = 0, 255                                                                       # positions: goalie, off the ice
# a hold's length by a random 0-31: 16 x its half-life count, -log2(1 - (i + .5) / 32)
HOLD = (0, 1, 2, 3, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14, 15, 17, 18, 20, 22, 24, 26, 28, 31, 33, 37, 41, 45, 51, 59, 71, 96)


def hyp(x, y):
    x, y = abs(x), abs(y)
    return x + (3 * y >> 3) if x > y else y + (3 * x >> 3)


def dir8(dx, dy):
    """The nearest of the 8 directions: a diagonal when the shorter side is over tan 22.5 of the longer."""
    x, y = abs(dx), abs(dy)
    if 128 * min(x, y) > 53 * max(x, y):
        return (1 if dy > 0 else 3) if dx > 0 else (7 if dy > 0 else 5)
    if x > y:
        return 2 if dx > 0 else 6
    return 4 if dy < 0 else 0


def div(a, b):
    """divs: toward zero."""
    return int(abs(a) // abs(b)) * (1 if (a < 0) == (b < 0) else -1)


class Sk:
    __slots__ = ("x", "y", "vx", "vy", "anim", "pos", "flags", "face", "left", "shp", "wt", "k")

PR_P, PR_LO, PR_HI, PR_FAR, PR_OUT, EV_P, PR_ZONE, WIDE, PR_LANE = 0, 4, 16, 70, 60, 0, 999, 999, 0      # trial: of 256, the puck to a free mate (or a step aside) when a checker is this many frames away
GK_ROUND, GK_LPOST = 6, 8          # his goalie: beside the net, first out in front of its line by this much; at the post, steered by where he will be this many frames on

GK_OUT = int(os.environ.get("NHL94_GK_OUT", 150))      # he goes for his goalie with a carrier coming in this far out (it takes 17 frames of B)
GK_X = 1                           # a loose puck on its way in: he goes to where it will pass him
GK_PDEEP = 10                      # at the post: this far out in front of the line (4 rubbed on the net as he went across)
CHASE, CH_FAR, CH_EVERY = 1, 35, 30                    # a loose puck farther off than this: C for the burst, so often


class Brain:
    def __init__(self, team, seed=1):
        self.mine, self.theirs = (range(6), range(6, 12)) if team == 0 else (range(6, 12), range(6))
        self.seed, self.frame = seed & 0xFFFF, 1000
        self.phase, self.t = FREE, 0
        self.c_left = self.mate = self.passer = self.relief = 0
        self.lastx = self.lasty = self.stuck = 0
        self.hold = self.draws = self.shoot_ok = 0
        self.ps_seen = 0                             # the pass shot drawn, once a visit to the zone
        self.cut_seen = self.cut_side = self.cut_c = self.cut_f = 0
        self.open_shot = self.slap_aim = 0
        self.slap75 = -1                             # not drawn on this visit to the zone
        self.cycle = 0
        self.brk = 0                                 # a free run: 1 the deke up the left, -1 up the right, 3 the usual play
        self.level = LEVEL
        self.eax = 0                                 # 1 this EA Special was begun with defenders about, 2 drawn this carry, but no
        self.ea = self.ea_f = 0                      # 1 this free run is an EA Special, 2 its first shot has left (at ea_f)
        self.deked = self.stops = 0                  # a deke whose end isn't known yet; dekes stopped since the last goal by one (0-3)
        self.gk_on = self.gk_take = self.poke_seen = self.poked = self.back_c = self.switch_b = self.faceoff_f = 0
        self.gk_n = self.gk_wait = self.gk_b = self.b_down = self.poke_pick = self.cb_at = self.cb = self.waited = 0
        self.nn_at = self.nn_seq = 0                 # the recorded frame followed; the next of its goal's presses
        self.nn_hand = 1                             # 1 he shoots left, as every recorded shooter is turned to
        self.ev_f, self.ev_d = 0, 0
        self.why = 0
        self.events = None                           # the harness's only: shots by kind

    # ---- small things

    def rnd(self):
        self.seed = (self.seed * 25173 + 13849) & 0xFFFF
        return self.seed >> 8

    def since(self, f):
        return (self.frame - f) & 0xFFFF

    def go(self, dx, dy):
        return PADS[dir8(dx, dy)]

    def view(self, d):
        """A direction seen as attacking up the screen."""
        return PADS[d if self.s > 0 else d ^ 4]

    def shot(self, kind):
        self.phase, self.t = SHOT, 0
        if self.events is not None:
            self.events.append(kind)

    def set(self, phase):
        self.phase, self.t = phase, 0

    def off_line(self, q):
        """How far their goalie is off the line from the carrier to the net: (|cross|, the line's length)."""
        m = self.m
        ny = self.s * NET - m.y
        return abs((q.x - m.x) * ny + (q.y - m.y) * m.x), hyp(m.x, ny)

    def open(self, by=5):
        c, L = self.off_line(self.g)
        return c >= by * L

    def off(self, q):
        return q.pos == G or q.pos == OFF

    def on_path(self, o, dx, dy, L, wide):
        """Skater o within wide of the line from the carrier along (dx, dy), between its ends."""
        ox, oy = o.x - self.m.x, o.y - self.m.y
        d = ox * dx + oy * dy
        return 0 < d < L * L and abs(ox * dy - oy * dx) < wide * L

    # ---- the decision

    def step(self, sk, puck, carrier, ps, ticks=1):
        """ticks: the frames since the last decision, 1 to 7: the ROM decides once a game loop, and some loops come late."""
        if self.phase in (SWING, WRIST, SLAP):       # shots by frames, not decisions: a deke two or three late and he is past the net
            self.t += ticks - 1
        self.frame = (self.frame + 1) & 0xFFFF
        self.sk, self.pk = sk, puck
        self.owner = carrier if 0 <= carrier < 12 else -1
        me = next((k for k in self.mine if sk[k].flags & 8 and not (ps and sk[k].pos == OFF)), -1)
        if me < 0:
            return 0
        self.me, self.m = me, sk[me]
        m = self.m
        if ps and m.pos == G and self.owner != me:
            return self.net_front(14, NET if m.y > 0 else -NET)
        if not ps:
            a = self.goalie()
            if a >= 0:
                return a
        self.gi = next((k for k in self.theirs if sk[k].pos == G and sk[k].x > -200), self.theirs[-1])     # a shootout's parked records are goalies too, at x -240
        self.g = sk[self.gi]
        self.s = 1 if self.g.y > 0 else -1
        self.ps = ps
        if self.owner == me and m.pos == G:
            self.t = self.t + 1 if self.phase == GOALIE else 0
            self.phase = GOALIE
            return self.goalie_pass()
        if self.phase == GOALIE:
            self.set(FREE)
        if self.phase == SHOT and self.c_left > 0:
            self.c_left -= 1
            self.t += 1
            return C | self.view(0)
        if self.owner == me:
            if self.phase == SHOT and self.t < 15:
                self.t += 1
                return 0
            return self.offence()
        if self.phase == PASS and self.t < 70 and self.owner < 0:
            return self.pass_flies()
        if self.phase not in (FREE, SHOT):
            self.set(FREE)
        elif self.phase == SHOT and self.t > 90:
            self.phase = FREE
        self.t += 1
        return self.defence()

    def pass_flies(self):
        self.t += 1
        pk = self.pk
        r = self.m if self.me != self.passer else self.sk[self.mate]
        if self.relief:                              # no one-timer: at the puck
            return self.go(pk.x + (pk.vx >> 6) - r.x, pk.y + (pk.vy >> 6) - r.y)
        dx, dy = r.x - pk.x, r.y - pk.y
        d = hyp(dx, dy)
        close = div((pk.vx - r.vx) * dx + (pk.vy - r.vy) * dy, d or 1)
        if d < 24 or close > 77 and d << 8 < 23 * close:       # there within 23 frames: the C of the one-timer
            self.shot("pass")
            self.c_left = 3
        return self.view(0)

    # ---- the goalie taken against a carrier coming in (GK112)

    def goalie(self):
        sk, m, pk, me, owner = self.sk, self.m, self.pk, self.me, self.owner
        gk = next((k for k in self.mine if sk[k].pos == G), -1)
        if gk < 0:
            return -1
        ny = NET if sk[gk].y > 0 else -NET
        sn = 1 if ny > 0 else -1
        threat = False
        if owner in self.theirs:
            c = sk[owner]
            out, wide = abs(ny - c.y), abs(c.x)
            threat = out <= GK_OUT and wide <= 70 and sn * c.vy > 51 or out <= 80 and wide <= 100 \
                or me == gk and self.since(self.gk_on) == 1 and out <= GK_OUT + 20
        elif owner < 0 and me == gk:
            threat = hyp(pk.x, pk.y - ny) < 160
        if me == gk:
            if owner == me:
                return -1
            if threat:
                self.gk_on = self.frame
                return self.net_front(14, ny, post=True)
            self.gk_b ^= 1                           # let go of him: B until another skater is his
            return B if self.gk_b else 0
        if threat and not self.gk_wait:
            self.gk_n = self.gk_n + 1 if self.since(self.gk_take) == 1 else 1
            self.gk_take = self.frame
            if self.gk_n == 1 and self.level and self.rnd() >= GK_TRY[self.level]:
                self.gk_wait = 120                   # an easier level: not against this rush
                return -1
            if self.gk_n > 40:                       # B doesn't bring him: automatic goalies
                self.gk_wait = 3600
                return -1
            return B
        if self.gk_wait:
            self.gk_wait -= 1
        return -1

    def net_front(self, depth, ny, post=False):
        """The goalie between the puck and the net's middle, depth out."""
        m, pk = self.m, self.pk
        dx, dy = pk.x, pk.y - ny
        L = hyp(dx, dy) or 1
        d = min(depth, L >> 1)
        tx, ty = div(d * dx, L), ny + div(d * dy, L)
        sn, lead = 1 if ny > 0 else -1, 0
        if post and GK_X and self.owner < 0:
            v, far = sn * pk.vy, sn * (m.y - pk.y)       # the puck's speed in, how far to his depth
            if v > 512 and far > 0:
                x = pk.x + div(pk.vx * far, v)
                if abs(x) < 34:                      # at the net or just wide of it
                    return 0 if abs(x - m.x) <= 2 else PADS[2 if x > m.x else 6]
        if post and sn * (ny - pk.y) < 8:            # at or behind the goal line: the post
            tx, ty = max(-11, min(11, pk.x)), ny - sn * GK_PDEEP
            lead = GK_LPOST
        if GK_ROUND and abs(m.x) > 18 and sn * (ny - m.y) < GK_ROUND:       # beside the net: round the post, not into its side
            return self.go(0, -sn)
        tx, ty = tx - m.x - (lead * m.vx >> 8), ty - m.y - (lead * m.vy >> 8)
        return 0 if hyp(tx, ty) <= 2 else self.go(tx, ty)

    def goalie_pass(self):
        m, sk = self.m, self.sk
        if self.t == 0:
            self.waited = 0
        near = 999
        for o in self.theirs:
            if not self.off(sk[o]):
                near = min(near, hyp(sk[o].x - m.x, sk[o].y - m.y))
        if self.t < 45 and near >= 35:
            self.waited = self.t + 1
            return 0
        if self.t < self.waited or (self.t - self.waited) & 15 >= 3:
            return 0
        # the mate farthest up with a clear lane; none: the one with the most room
        best, far, roomy, most = -1, -999, -1, -1
        up = 1 if m.y < 0 else -1
        for k in self.mine:
            q = sk[k]
            if k == self.me or self.off(q):
                continue
            dx, dy = q.x - m.x, q.y - m.y
            L, clear, room = hyp(dx, dy), True, 999
            for o in self.theirs:
                a = sk[o]
                if self.off(a):
                    continue
                r = hyp(a.x - q.x, a.y - q.y)
                room = min(room, r)
                if r < 22 or hyp(a.x - m.x, a.y - m.y) < 22 or self.on_path(a, dx, dy, L, 22):
                    clear = False
            if clear and up * q.y > far:
                best, far = k, up * q.y
            if room > most:
                roomy, most = k, room
        k = best if best >= 0 else roomy
        if k < 0:
            return 0
        return B | self.go(sk[k].x - m.x, sk[k].y - m.y)

    # ---- with the puck

    def pass_to(self, k, relief=0):
        self.mate, self.relief, self.passer = k, relief, self.me
        self.set(PASS)
        q = self.sk[k]
        return B | self.go(q.x - self.m.x, q.y - self.m.y)

    def offence(self):
        m, g, s, sk = self.m, self.g, self.s, self.sk
        self.ax, self.ay = ax, ay = s * m.x, s * m.y
        self.vxa, self.vya = s * m.vx, s * m.vy
        self.out = out = NET - ay
        if self.phase in (CARRY, FREE, DRIVE) and not self.ps and 4 < out <= 150 and abs(ax) <= 15 + (230 * out >> 8) \
                and hyp(g.x, g.y - s * NET) >= 35 and self.open(25):
            self.set(WRIST)                          # an open net
            self.open_shot = 1
        if self.phase != WRIST:
            self.open_shot = 0
        if ay < 89:
            self.slap75 = -1
        if self.phase in (FREE, SHOT):
            self.set(CARRY)
            self.lastx, self.lasty, self.stuck = m.x, m.y, 0
            self.brk = 0
            if self.ea == 2 and self.since(self.ea_f) < 75 and out < 90 and ay < NET:
                self.set(EA2)                        # the follow-up, at once
            self.ea = self.eax = 0
        self.t += 1
        self.near, nk = 9999, self.gi
        for o in self.theirs:
            if o != self.gi and sk[o].pos != OFF:
                d = hyp(sk[o].x - m.x, sk[o].y - m.y)
                if d < self.near:
                    self.near, nk = d, o
        self.ahead = s * (sk[nk].y - m.y) > -5
        if (PR_P or EV_P) and not self.ps and out > PR_OUT and self.phase in (CARRY, FOLLOW, DRIVE):
            a = self.pressed()
            if a >= 0:
                return a
        if EAX_P and self.phase == CARRY and not self.eax and not self.ps and self.brk not in (1, -1) and self.ea_wing() and not self.alone():
            self.eax = 2
            if self.rnd() < EAX_P:
                self.ea, self.brk, self.eax = 1, -1 if m.left else 1, 1
        if self.phase == CARRY and VERSION > 1:
            if not self.alone():
                self.brk = 0
            elif not self.brk:
                self.brk = -1 if ax > 0 else 1
                if self.deked:                       # no faceoff since the last one: it didn't go in
                    self.deke_over(False)
                self.ea = 0
                if VERSION > 2 and self.ea_room() and self.rnd() < EA_P + 38 * self.stops:
                    self.ea, self.brk = 1, -1 if m.left else 1
                elif self.rnd() < 51 * (1 + self.stops) and not self.ps:     # not always the deke: 1 in 5, 4 in 5 after three stopped; always on a penalty shot
                    self.brk = 3
        if self.phase == CARRY and self.near < PRESS[0] and not self.ps and self.brk not in (1, -1) and PRESS[1] <= out < PRESS[2] and abs(ax) < PRESS[3] \
                and (PRESS[4] != 1 or self.forehand()):
            k = self.open_mate() if PRESS[4] >= 2 else -1
            if k >= 0:
                return self.pass_to(k)
            if PRESS[4] < 3 or PRESS[4] == 4 and self.shoot_ok:
                self.set(WRIST)                      # before the puck is taken off him
        if PS_P and not self.ps:
            a = self.pass_shot()
            if a >= 0:
                return a
        if CUT_P and not self.ps:
            a = self.cut_play()
            if a >= 0:
                return a
        if VERSION > 3 and not self.ps:
            a = self.follow()
            if a >= 0:
                return a
        if self.phase == CARRY:
            a = self.carry()
            if a >= 0:
                return a
        if self.phase == DRIVE:
            if hyp(m.x - g.x, m.y - g.y) > self.cut()[0]:
                return self.side(1 if self.across() < 128 + ((ay - 140) * 177 >> 7) else 0)
            self.set(SWING)
        if self.phase == SWING:                      # the deke: across, then the shot back
            lag = self.cut()[1]
            if self.t == lag and abs(ax) >= WIDE and not self.ps:
                self.set(CARRY)
                self.brk = 3
                return self.view(2 if ax < 0 else 6)
            if self.t < lag:
                return self.side(7)
            if self.t < lag + 4:
                return C | self.side(6)
            self.shot("deke")
            self.deked = 1
            return self.side(6)
        if self.phase == PASS:
            if self.me == self.mate or self.t > 4 + LATE[self.level]:   # it never left him, or it has arrived
                self.set(CARRY)
                return self.view(0)
            q = sk[self.mate]
            return (B if self.t < 3 else 0) | self.go(q.x - m.x, q.y - m.y)
        if self.phase == WRIST:
            return self.wrist()
        if self.phase == EA:                         # the first shot, aimed across: the rebound is the point
            if self.t < 4:
                return C | self.side(2)
            self.shot("ea")
            self.ea, self.ea_f = 2, self.frame
            return self.side(2)
        if self.phase == EA2:                        # the rebound, at once
            d = PADS[2 if m.x > 0 else 6]            # the post on his side
            if self.t < 4:
                return C | d
            self.shot("ea follow")
            return d
        if self.phase == DUMP:
            d = self.view(1 if ax < 0 else 7)
            if self.t < 4:
                return C | d
            self.shot("dump")
            return d
        if self.phase == SLAP:
            if self.t < 36:
                return C | PADS[self.slap_aim]
            self.shot("slap")
            return PADS[self.slap_aim]
        return 0

    def pressed(self):
        """A checker about to arrive: the puck to a mate who is free."""
        m = self.m
        if EV_P and self.since(self.ev_f) < 10:
            return PADS[self.ev_d]
        hit = None
        for o in self.theirs:
            q = self.sk[o]
            if o == self.gi or self.off(q):
                continue
            rx, ry = q.x - m.x, q.y - m.y
            d = hyp(rx, ry)
            if d >= PR_FAR or d == 0:
                continue
            c = rx * (m.vx - q.vx) + ry * (m.vy - q.vy)
            if c <= 307 * d:                         # closing at 1.2 a frame or more
                continue
            w = div(c, d)
            e = max(0, d - 18) << 8
            if PR_LO * w <= e < (PR_HI + 1) * w:
                hit = rx, ry
        if hit is None:
            return -1
        if self.rnd() < PR_P:
            k = self.open_mate() if self.ay > 89 else -1
            if k >= 0:
                return self.pass_to(k)
            k = self.relief_mate() if self.ay <= PR_ZONE else -1
            if k >= 0 and (not PR_LANE or self.lane(self.sk[k])):
                self.why = 1
                return self.pass_to(k, 1)
        if not EV_P:
            return -1
        x, y = -hit[1], hit[0]                       # square to his line
        if self.s * y < 0 or y == 0 and x * m.x > 0:
            x, y = -x, -y
        if abs(m.x) > 95 and x * m.x > 0:
            x, y = -x, -y
        if self.phase != CARRY:
            self.set(CARRY)
        self.ev_f, self.ev_d = self.frame, dir8(x, y)
        return PADS[self.ev_d]

    def cut(self):
        """The deke's numbers. The dice's last throw settles which: none is thrown during one."""
        return PS_DEKES[bool(self.g.flags & 8 and self.seed & 0x100)] if self.ps else DEKE

    def deke_over(self, goal):
        self.deked, self.stops = 0, 0 if goal else min(3, self.stops + 1)

    def side(self, d):
        """A direction of the deke, mirrored on a free run up the right."""
        return self.view(-d & 7 if self.brk < 0 else d)

    def across(self):
        return -self.vxa if self.brk < 0 else self.vxa

    def alone(self):
        """In on goal, none of them near or in the way but the goalie (92's ALONE92)."""
        m = self.m
        if not ((40 if self.ea == 1 else 60) <= self.out <= NET and abs(self.ax) < (125 if VERSION > 2 else 80) and self.vya > (0 if self.ea == 1 and self.eax == 1 else 102)):
            return False
        near, ahead = (EAX_STAY if self.eax == 1 else EA_STAY) if self.ea == 1 else (45, 90)
        for o in self.theirs:
            q = self.sk[o]
            if not self.off(q):
                d = hyp(q.x - m.x, q.y - m.y)
                if d < near or d < ahead and self.s * (q.y - m.y) > 0:
                    return False
        return True

    def ea_wing(self):
        """Coming in up his own wing, far enough out for the EA Special."""
        return self.ay > 30 and self.vya > 150 and self.near >= 20 and -120 < (-self.ax if self.m.left else self.ax) < -45 and self.ea_room()

    def ea_room(self):
        """Far enough out, on his own wing's side, to get onto the EA Special's line."""
        x, y = EA_AT[:2]
        return self.ay < y - EA_TURN[not self.m.left] + 20 and (-self.ax if self.m.left else self.ax) < -20

    def ea_run(self):
        """Up the wing, then in along the line; C at the spot (bot.py's version 8)."""
        x, y, ux, uy = EA_AT
        bx, vx, by, vy = -self.ax if self.brk < 0 else self.ax, self.across(), self.ay, self.vya
        dx, dy = bx - x, by - y
        a, off = (dx * ux + dy * uy) >> 8, (dy * ux - dx * uy) >> 8        # along the line (negative: before the spot), across it
        sp = hyp(vx, vy)
        if a > -((sp >> 6) + 2) and abs(off) < 24:
            self.set(EA)
            return -1
        if a > 0 or a > -12 and abs(off) >= 24:
            self.ea, self.brk = 0, 3                 # missed the line: the usual play
            return self.lane_in()
        if by < y - EA_TURN[not self.m.left]:
            wx, wy = max(-205, min(205, (-110 - bx) * 8)) - vx, 486 - vy
        else:
            wx = (435 * ux >> 8) + (5 * off * uy >> 8) - vx
            wy = (435 * uy >> 8) - (5 * off * ux >> 8) - vy
        if hyp(wx, wy) < 31:
            return 0
        d = dir8(wx, wy)
        d = {3: 2, 5: 6}.get(d, d)                   # never back down the ice: glide
        return 0 if d == 4 else self.side(d)

    def free_run(self):
        """No passing: to the deke's gate, (-45, 140) or mirrored."""
        off = (-self.ax if self.brk < 0 else self.ax) + 45
        if self.ay > 125 and abs(off) < 40 and -80 < self.across() < 282 and self.vya > 307:
            self.set(DRIVE)
            return -1
        return self.lane_in()

    def lane_in(self):
        """Up the lane at -55, that bends in to the gate at (-45, 140)."""
        ax, vxa = -self.ax if self.brk < 0 else self.ax, self.across()
        if self.ay < 40:
            return self.side(dir8(-55 - ax, 80))
        k = min(256, (self.ay - 40) * 771 >> 8)
        want = (k >> 1) + ((k * 10 >> 8) - 55 - ax) * 8
        return self.side(1 if vxa < want - 31 else 7 if vxa > want + 31 else 0)

    # ---- people's goals followed frame by frame (snes_rom_bot_plays.py): the d-pad of the recorded moment most like this one, and at a goal's shot its presses to the end

    def turn(self, v):
        return v if self.nn_hand > 0 else -v

    def way(self, w):
        return 0 if w & 8 else self.view(w & 7 if self.nn_hand > 0 else -w & 7)

    def follow(self):
        m, on = self.m, self.phase == FOLLOW
        if self.phase == PRESS_ON:
            return self.press()
        if on:
            if self.near < NN_KEEP:
                self.set(CARRY)
                return -1
        elif self.phase != CARRY or not NN_OUT[0] <= self.out <= NN_OUT[1] or self.near < NN_ROOM or self.vya < 77 or self.g.pos != G or self.brk in (1, -1):
            return -1                                # (its own deke and EA Special on a free run)
        from snes_rom_bot_plays import genesis
        L = genesis()
        self.nn_hand = 1 if m.left else -1
        byte = lambda v: max(1, min(255, v + 128))
        at, _ = L.find((max(0, min(127, self.out * 205 >> 8)), byte(self.turn(self.ax) * 205 >> 8), byte(self.turn(self.vxa) >> 4), byte(self.vya >> 4),
                        byte(self.turn(self.s * self.g.x) << 1), byte(self.turn(self.s * (self.pk.x - m.x)))), self.nn_at if on else -1, self.frame % L.slices)
        if at < 0:
            if on:
                self.set(CARRY)
            return -1
        self.nn_at = at
        if L.pad[at] & 128 and abs(self.ax) >= WIDE:
            if on:
                self.set(CARRY)
            return -1
        if L.pad[at] & 128:
            if self.events is not None:
                self.events.append("nn")
            self.nn_seq = L.seq(at)
            self.set(PRESS_ON)
            return self.press()
        if not on:
            self.set(FOLLOW)
        return self.way(L.pad[at])

    def press(self):
        from snes_rom_bot_plays import genesis
        w = genesis().press[self.nn_seq]
        self.nn_seq += 1
        if w & 128:
            self.set(SHOT)
        return self.way(w) | (C if w & 64 else 0)

    def wrist(self):
        m, g = self.m, self.g
        aim = (2 if self.s * g.x < 0 else 6) ^ (0 if self.s > 0 else 4)                 # the side he leaves
        if self.open(8):                             # he is off the line: the side of the line he isn't on
            ny = self.s * NET - m.y
            c = (g.x - m.x) * ny + (g.y - m.y) * m.x
            aim = 6 if (c > 0) == (ny > 0) and c else 2
        if self.open_shot:
            aim = 4
        if self.t < 4:
            return C | PADS[aim]
        self.shot("wrist")
        return PADS[aim]

    def carry(self):
        m, ax, ay, out = self.m, self.ax, self.ay, self.out
        if self.t % 30 == 0:                         # stuck: aside for a moment
            self.stuck = self.stuck + 1 if hyp(m.x - self.lastx, m.y - self.lasty) < 4 else 0
            self.lastx, self.lasty = m.x, m.y
        if self.stuck >= 2:
            if self.t % 30 == 29:
                self.stuck = 0
            return self.view(2 if ax < 0 else 6)
        if self.brk in (1, -1):
            if self.ea:
                return self.ea_run()
            if ay < 175:
                return self.free_run()
            self.brk = 3                             # past the gate: the usual play
        if VERSION > 2 and self.slot_slap():         # before he looks for a pass
            return -1
        if 60 <= out <= 100 and abs(ax) < 45:
            k = self.front_mate()
            if k >= 0:
                return self.pass_to(k)
        if 170 < ay < NET and abs(ax) >= 140:
            return self.view(dir8(-ax, max(0, 215 - ay) + 5))
        a = self.habits()
        if a >= 0:
            return a
        self.relief = 0
        if 170 < ay < NET - 10 and abs(ax) < 140 and self.shoot_ok and (self.open() or self.rnd() < 8):
            k = self.slot_shot(False)
            if k == PASS or k == SLAP:
                return -1                            # what it set goes on in this same decision
            if k == WRIST:
                self.set(WRIST)
                return -1
        else:
            k = 0
        dx = abs(ax + 45)
        if self.shoot_ok and 125 < ay < 175 and (dx < 16 and 51 < self.vxa < 230 and self.vya > 384
                                                 or dx < 26 and 0 < self.vxa < 282 and self.vya > 307):
            self.set(DRIVE)
            return -1
        if ay > 89:
            return self.zone()
        if ay < -250 and abs(ax) < 55:               # behind his own net
            return self.view(dir8((-80 if ax <= 0 else 80) - ax, 10))
        return self.lane_in()

    def hold_len(self):
        n = 74 if self.ay < -89 else 53 if self.ay > 89 else 94
        return max(8, n * HOLD[self.rnd() >> 3] >> 4)

    def habits(self):
        """People's carrying: nothing for a while, then a pass, a slapshot, a dump-in or the leave to shoot."""
        ax, ay, out, att = self.ax, self.ay, self.out, self.ay > 89
        if att and self.frame % 6 == 0 and self.rnd() < OPEN[2]:
            k = self.open_mate()
            if k >= 0:
                return self.pass_to(k)
        if self.t <= 1:
            self.hold, self.shoot_ok, self.draws = self.hold_len(), 0, 0
        if ay > 200 and abs(ax) < 40:
            self.shoot_ok = 1
        if self.near < FAST:                         # one of theirs near: his patience runs out twice as fast
            self.hold -= 1
        if self.t < self.hold:
            return -1
        self.hold = self.t + self.hold_len()
        if att:
            k = self.open_mate()
            if k >= 0:
                return self.pass_to(k)
        k = self.relief_mate()
        if k >= 0 and self.rnd() < (205 if ay < -89 else 141 if att else 179):
            return self.pass_to(k, 1)
        if ay > 90 and abs(ax) < 35 and 40 < out < (130 if self.m.shp >= 23 else 110):
            p = 23 if self.m.shp < 13 else 128       # by Shot Power
            if abs(self.m.vx) < 128:
                p = p * 85 >> 8
            if not self.open():
                p = p * 77 >> 8
            p = min(230, 2 * p) if self.forehand() else 0
            if self.rnd() < p:
                self.slap_aim = self.far_side()
                self.set(SLAP)
                return C | self.view(4)
        if 30 < ay <= 89 and self.near < 40 and self.ahead and self.rnd() < 128:
            self.set(DUMP)
            return C | self.view(1 if ax < 0 else 7)
        if att and not self.shoot_ok:
            self.draws += 1
            self.shoot_ok = int(self.rnd() < 102 or self.draws >= 2)
        return -1

    def pass_shot(self):
        """Facing the net, no mate ahead to pass to and the way clear: B straight at it, when the puck, with his drift, would cross just inside a post."""
        if self.phase == PSHOT:
            if self.t > 14:                          # it never left him
                self.set(CARRY)
                return -1
            return self.view(0) | (B if self.t < 3 else 0)
        if self.ay < 89:
            self.ps_seen = 0
            return -1
        m, s, out = self.m, self.s, self.out
        if self.ps_seen or self.phase not in (CARRY, FOLLOW) or not PS_OUT[0] <= out <= PS_OUT[1] or (m.face if s > 0 else m.face ^ 4) \
                or not PS_AT[0] <= abs(self.ax + div(self.vxa * (out - 10), 1200)) <= PS_AT[1]:
            return -1
        for k in list(self.mine) + list(self.theirs):
            q = self.sk[k]
            if k in (self.me, self.gi) or self.off(q):
                continue
            x, y = s * (q.x - m.x), s * (q.y - m.y)
            if y > 0 and (abs(x) < y + 10 if k in self.mine else y < out and abs(x - div(self.vxa * y, 1200)) < PS_LANE):
                return -1
        self.ps_seen = 1
        if self.rnd() >= PS_P:
            return -1
        self.set(PSHOT)
        if self.events is not None:
            self.events.append("passshot")
        return self.view(0) | B

    def cut_play(self):
        """The cross-crease cut: in from the wing, across the slot so that he meets the middle CUT_MID out, the wrist shot from there on, aimed level the way he moves."""
        ax, out = self.ax, self.out
        if self.phase != CUT:
            if self.ay < 89:
                self.cut_seen = 0
                return -1
            if self.cut_seen or self.phase not in (CARRY, FOLLOW) or self.brk in (1, -1) or not (CUT_OUT[0] <= out <= CUT_OUT[1] and CUT_WIDE[0] <= abs(ax) <= CUT_WIDE[1]) \
                    or self.near < CUT_ROOM or self.vya < 77 or self.g.pos != G:
                return -1
            self.cut_seen = 1                        # drawn once a visit to the zone
            if self.rnd() >= CUT_P:
                return -1
            self.cut_c, self.cut_side, self.cut_f = 0, 1 if ax > 0 else -1, self.frame
            self.set(CUT)
        sx = self.cut_side
        x, aim = ax * sx, 2 if -sx * self.s > 0 else 6               # still to go to the middle; the way he moves, on the screen
        if self.cut_c:
            self.cut_c += 1
            if self.cut_c <= CUT_HOLD:
                return C | PADS[aim]
            self.shot("cut")
            return PADS[aim]
        if out < 28 or self.since(self.cut_f) > 120:
            self.set(CARRY)
            return -1
        if x <= 0:
            self.cut_c = 1
            return C | PADS[aim]
        vin = max(CUT_VIN[0], min(CUT_VIN[1], div((out - CUT_MID) * CUT_V, max(8, x))))
        wx, wy = -sx * CUT_V - self.vxa, vin - self.vya
        return 0 if hyp(wx, wy) < 31 else self.view(dir8(wx, wy))

    def slot(self):
        return abs(self.ax) < 35 and 40 <= self.out <= 130

    def forehand(self):
        """Is the net on the stick's side of the way he faces?"""
        d = (dir8(-self.m.x, self.s * NET - self.m.y) - self.m.face) & 7
        return (d if self.m.left else -d & 7) < 4

    def far_side(self):
        side = -self.m.x if abs(self.m.x) >= 8 else self.m.vx or 1
        return 2 if side > 0 else 6

    def slot_slap(self):
        """A strong shooter's slapshot, skating across the slot on his forehand; drawn once a visit to the zone."""
        if abs(self.m.vx) < 128 or self.m.shp < 18 or self.out <= 40 or not self.slot() or not self.forehand():
            return False
        if self.slap75 < 0:
            self.slap75 = int(self.rnd() < SLAP_P)
        if self.slap75:
            self.set(SLAP)
            self.slap_aim = self.far_side()
        return bool(self.slap75)

    def slot_shot(self, passed):
        """In the slot: a one-timer pass, a strong shooter's slapshot, a wrist shot, or 0."""
        if not passed:
            k = self.open_mate()
            if k >= 0:
                self.pass_to(k)
                return PASS
        if self.slot_slap():
            return SLAP
        return WRIST if self.ay > 200 and abs(self.ax) < 40 and self.open() else 0

    def zone(self):
        """Nothing else to do in their zone: to the slot when the way is clear, else round the top of it."""
        ax, m, s, sk = self.ax, self.m, self.s, self.sk
        dx, dy = -m.x, s * NET - m.y
        L, clear = hyp(dx, dy), True
        for o in self.theirs:
            if not self.off(sk[o]) and self.on_path(sk[o], dx, dy, L, 30):
                clear = False
                break
        if clear:
            if self.out > 70:
                return self.view(dir8(-(ax * 102 >> 8), self.out - 62))
            k = self.open_mate()
            if k >= 0:
                return self.pass_to(k)
            k = self.slot_shot(True)
            if k == SLAP:
                return C | PADS[self.slap_aim]
            if k == WRIST:
                self.set(WRIST)
                return 0
        if not self.cycle or abs(ax - self.cycle * 55) < 20:
            self.cycle = -1 if ax >= 0 else 1
        return self.view(dir8(self.cycle * 55 - ax, self.out - 115))

    # ---- whom to pass to

    def crowded(self, q, room):
        for o in self.theirs:
            a = self.sk[o]
            if o != self.gi and a.pos != OFF and hyp(a.x - q.x, a.y - q.y) < room:
                return True
        return False

    def open_mate(self):
        """For a one-timer across the slot, with the goalie on the carrier's side."""
        m, s, gx = self.m, self.s, self.g.x
        if OPEN[0] and not gx * m.x > 0:
            return -1
        for k in self.mine:
            q = self.sk[k]
            if k == self.me or self.off(q):
                continue
            out = NET - s * q.y
            if not (30 < out < 120 and abs(q.x) < 60 and OPEN[3] < abs(q.x - m.x) < 130):
                continue
            dx, dy = q.x - m.x, q.y - m.y
            L = hyp(dx, dy)
            if L >= 170 or self.crowded(q, OPEN[1]):
                continue
            if not any(self.sk[o].pos != OFF and self.on_path(self.sk[o], dx, dy, L, 5) for o in self.theirs):
                return k
        return -1

    def front_mate(self):
        """In front of the net, from the high slot."""
        for k in self.mine:
            q = self.sk[k]
            if k == self.me or self.off(q):
                continue
            out = NET - self.s * q.y
            if 4 < out < 75 and abs(q.x) < 35 and out <= self.out - 15 and not self.crowded(q, 18) and self.lane(q):
                return k
        return -1

    def relief_mate(self):
        m, s, best = self.m, self.s, -1
        for k in self.mine:
            q = self.sk[k]
            if k == self.me or self.off(q):
                continue
            dx, dy = q.x - m.x, q.y - m.y
            L = hyp(dx, dy)
            if L >= 170 or s * dy < -30 or best >= 0 and s * q.y <= s * self.sk[best].y or self.crowded(q, 40):
                continue
            if not any(self.sk[o].pos != OFF and self.on_path(self.sk[o], dx, dy, L, 22) for o in self.theirs):
                best = k
        return best

    def lane(self, q):
        """A pass to where q will be, past every defender where he will be when it goes by him."""
        m = self.m
        T = 6 + (71 * hyp(q.x - m.x, q.y - m.y) >> 8)
        dx, dy = q.x + (T * q.vx >> 8) - m.x, q.y + (T * q.vy >> 8) - m.y
        L = hyp(dx, dy) or 1
        for o in self.theirs:
            a = self.sk[o]
            if o == self.gi or self.off(a):
                continue
            ox, oy = a.x - m.x, a.y - m.y
            for _ in range(2):
                f = 6 + (71 * max(0, min(L, div(ox * dx + oy * dy, L))) >> 8)
                ox, oy = a.x + (f * a.vx >> 8) - m.x, a.y + (f * a.vy >> 8) - m.y
            along = div(ox * dx + oy * dy, L)
            if 0 < along < L and abs(ox * dy - oy * dx) < (30 if along < 70 else 22) * L:
                return False
        return True

    # ---- without it

    def defence(self):
        m, pk, sk, s, me, owner = self.m, self.pk, self.sk, self.s, self.me, self.owner
        if owner < 0:
            d = hyp(pk.x - m.x, pk.y - m.y)
            if pk.z < 0:                             # in the referee's hand
                self.faceoff_f = self.frame
                if self.deked:                       # at centre ice: it went in
                    self.deke_over(abs(pk.x) < 20 and abs(pk.y) < 20)
                if d >= 40:
                    return 0
            if pk.z < 0 or abs(pk.vx) + abs(pk.vy) < 13 and self.since(self.faceoff_f) < 60 and d < 30:
                self.b_down ^= 1
                return (B if self.b_down else 0) | self.view(4)
            return self.loose()
        if owner in self.mine:
            return self.view(0)
        c = sk[owner]
        ny = -s * 268
        dx, dy = -c.x, ny - c.y
        L = hyp(dx, dy) or 1
        tx = c.x + div(14 * dx, L) + (6 * c.vx >> 8) - m.x         # 14 on the net's side of him, 6 frames on
        ty = c.y + div(14 * dy, L) + (6 * c.vy >> 8) - m.y
        cx, cy = c.x - m.x, c.y - m.y
        dc = hyp(cx, cy)
        if s * -cy > 10 and dc > 60:
            return self.behind(c, tx, ty)
        near = 999
        for k in self.mine:                          # the nearest of his mates to the carrier
            if k != me and not self.off(sk[k]):
                near = min(near, hyp(sk[k].x - c.x, sk[k].y - c.y))
        if m.pos == G:
            dc = 999
        if min(near, dc) + 25 < dc:
            a = self.off_puck(ny)
            if a >= 0:
                return a
        if dc < 120:
            a = self.boards(c, dc)
            if a >= 0:
                return a
        rate = cx * (m.vx - c.vx) + cy * (m.vy - c.vy)             # closing, times the distance
        out = 0
        if dc < 28:
            if self.since(self.poke_seen) > 30:
                self.poke_pick = int(self.rnd() < 154)
            self.poke_seen = self.frame
            sp = hyp(c.vx, c.vy)
            if self.poke_pick and 51 < sp < 410 and self.since(self.poked) > 60 \
                    and -(c.vx * cx + c.vy * cy) > 66 * (sp * dc >> 8):          # slow, and coming at him
                self.poked = self.frame
                return B | self.go(cx, cy)
        if dc < (70 if abs(c.x) > 95 or abs(c.y) > 250 else 60) and self.frame % 10 == 0 and rate > 205 * dc:
            out = C                                  # the check, now and then the B of a CB check on it
            self.cb_at = self.frame + 4 & 0xFFFF
            self.cb = int(self.rnd() < 77 and c.wt - m.wt < 16)
        if self.cb and self.cb_at == self.frame:
            return B
        if near + 50 < dc and self.frame % 20 == 0:
            out |= B
        return out | self.go(tx, ty)

    def behind(self, c, tx, ty):
        """The carrier is past him: a mate on the right side of the puck, or a burst back."""
        m, pk, sk, s = self.m, self.pk, self.sk, self.s
        sx, sy = pk.x + (pk.vx >> 4), pk.y + (pk.vy >> 4)
        d = hyp(m.x - sx, m.y - sy)
        if self.since(self.switch_b) >= 20:
            for k in self.mine:
                q = sk[k]
                if k != self.me and not self.off(q) and s * (q.y - c.y) <= 0 and hyp(q.x - sx, q.y - sy) + 10 < d:
                    self.switch_b = self.frame
                    return B
        sp = hyp(m.vx, m.vy)
        if sp > 128 and self.since(self.back_c) >= 60 and m.vx * tx + m.vy * ty > 181 * (sp * hyp(tx, ty) >> 8):
            self.back_c = self.frame
            return C | self.go(tx, ty)
        return self.go(tx, ty)

    def off_puck(self, ny):
        """A mate has the carrier: the nearest other opponent."""
        m, best, d = self.m, -1, 90
        for o in self.theirs:
            a = self.sk[o]
            if o != self.owner and not self.off(a) and abs(ny - a.y) <= 300:
                r = hyp(a.x - m.x, a.y - m.y)
                if r < d:
                    best, d = o, r
        if best < 0:
            return -1
        a = self.sk[best]
        r = self.boards(a, d)
        if r >= 0:
            return r
        hit = d < 55 and self.frame % 15 == 0 and (a.x - m.x) * (m.vx - a.vx) + (a.y - m.y) * (m.vy - a.vy) > 128 * d
        return (C if hit else 0) | self.go(a.x + (6 * a.vx >> 8) - m.x, a.y + (6 * a.vy >> 8) - m.y)

    def boards(self, a, d):
        """An opponent along the boards: from the inside, into them."""
        m = self.m
        if abs(a.x) < 95 or abs(a.y) > 260:
            return -1
        sx = 1 if a.x > 0 else -1
        tx, ty = a.x + (6 * a.vx >> 8) - m.x, a.y + (6 * a.vy >> 8) - m.y
        if sx * (a.x - m.x) >= 6:
            return (C if d < 50 and self.frame % 10 == 0 else 0) | self.go(tx, ty)
        return self.go(tx - sx * 30, ty)

    def loose(self):
        m, pk, sk, s = self.m, self.pk, self.sk, self.s
        tx, ty = pk.x + (pk.vx >> 5), pk.y + (pk.vy >> 5)          # 8 frames on
        mine = 999 if m.pos == G else hyp(m.x - tx, m.y - ty)
        near = 999
        for k in self.mine:
            if k != self.me and not self.off(sk[k]):
                near = min(near, hyp(sk[k].x - tx, sk[k].y - ty))
        ny = s * 262
        d = hyp(tx, ty - ny)
        if d < 32 and hyp(self.g.x - pk.x, self.g.y - pk.y) < 22:  # his goalie has it all but caught: not into him
            d = d or 1
            tx, ty = div(tx << 5, d), ny + div(ty - ny << 5, d)
        out = B if near + 50 < mine and self.frame % 20 == 0 else 0
        tx, ty = tx - m.x, ty - m.y
        if CHASE and not out and m.pos:                                      # a burst, when he is on his way there already
            gd, sp = hyp(tx, ty), hyp(m.vx, m.vy)
            if gd > CH_FAR and sp > 128 and self.since(self.back_c) >= CH_EVERY and m.vx * tx + m.vy * ty > 181 * (sp * gd >> 8):
                self.back_c = self.frame
                out = C
        return out | self.go(tx, ty)


class RomBot:
    """The brain at a pad of the harness: bot_run's Bot by its step(e) and log."""
    NAMES = ((UP, "UP"), (DOWN, "DOWN"), (LEFT, "LEFT"), (RIGHT, "RIGHT"), (B, "B"), (C, "C"), (A, "A"))

    def __init__(self, team, version=None):
        self.team, self.brain, self.log, self.frame = team, None, [], 0
        self.late = [0] * LATE[LEVEL]

    def step(self, e):
        if self.brain is None:
            self.brain = Brain(self.team, e.w(0xD068) | 1)
            self.brain.events = []
        self.frame += 1
        self.late.append(self.brain.step(*lead(read(e), self.team)))
        out = self.late.pop(0)
        for kind in self.brain.events:
            self.log.append(dict(f=self.frame, ev="shot", kind=kind))
        self.brain.events.clear()
        return [n for b, n in self.NAMES if out & b]


def lead(block, team, level=LEVEL):
    """RomBotLead: a penalty shot on an easier level: its shooter as he will be when the buttons land."""
    sk, puck, owner, ps = block
    if ps and LATE[level] and team * 6 <= owner < team * 6 + 6 and sk[owner].flags & 8:
        q = sk[owner]
        n = LATE[level] + (LATE[level] >> 2)         # his decisions come every frame or two
        q.x += q.vx * n >> 8
        q.y += q.vy * n >> 8
    return block


def read(e):
    """The reader's block, from the harness's memory."""
    sk = []
    for k in range(12):
        r, q = 0xB04A + 0x80 * k, Sk()
        q.k, q.x, q.y, q.vx, q.vy = k, e.sw(r), e.sw(r + 0x14), e.sw(r + 0x28) >> 4, e.sw(r + 0x2A) >> 4
        q.anim, q.pos, q.flags, q.face = e.w(r + 0x58), e.b(r + 0x35), e.b(r + 0x62), e.b(r + 0x55) & 7
        q.left, q.shp, q.wt = e.b(r + 0x76) & 1, e.b(r + 0x6C), e.b(r + 0x67)
        sk.append(q)
    r, p = 0xB04A + 0x80 * 14, type("Puck", (), {})()
    p.x, p.y, p.z, p.vx, p.vy = e.sw(r), e.sw(r + 0x14), e.sw(r + 0x18), e.sw(r + 0x28) >> 4, e.sw(r + 0x2A) >> 4
    return sk, p, e.sw(0xB7AA), bool(e.w(0xC2F2) & 0x0400)
