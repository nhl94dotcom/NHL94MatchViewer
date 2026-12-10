"""The scripted bot on the SNES (2026-12-09, the SNES bot's first version; docs/BOT_PLAN.md item 8). bot.py's decisions
work on per-object dicts in the Genesis units (geometry, lanes, open teammates, the score of a chance); snes_view.read
makes the same dicts from the SNES's arrays, so the Genesis bot runs unchanged on top of it. What differs is the pad:

  - the buttons: Genesis C (shoot, one-timer, check burst) -> SNES A; B (pass, switch, poke) -> B; A (unused) -> Y.
    The SNES shot is powered by A's hold and aimed by the pad through the wind-up, as the Genesis slapshot by C's.
  - presses and releases of A / B / Y held MIN_HOLD frames or more: the SNES reads the pads once a game step (1-3 frames), and a
    1-frame press on a step's second frame is never seen (snes_press_check.py).

The SNES's own play, `lane=True` (LANE): the lane slapshot (SNES_SHOOTING 4.8: a full slapshot from 6-16 units to the
shooter's left of centre, 80-120 out, aimed at that side scores about 45% at the top net and 20% at the bottom with the
goalie set and the spot beside the net clear). It survives the shooter skating straight at the net at any speed, and
dies with any sideways speed (snes_lane_moving.py), so: carrying with room (no opponent within "near"; across from the
line no more than "reach" times the way left to the release line) between
"start" up the ice and the spot, he steers onto the lane line (x -10 at the top net, +10 at the bottom: a sideways
speed of the distance over "tau", at most "cross", kept within "band" by the forward diagonals), then skates
straight at the net with no sideways speed, and starts the wind-up (A held, the d-pad at the aimed side: Left at the
top net, Right at the bottom; the wind-up's frame 4 sends it) when his glide ("glide" units per unit of speed) will
take him to the release line ("at": 180 up the ice at the top net, 150 at the bottom). Given up with an opponent
within "close", after "give" frames, or past the release line without the line-up.

The one-timer's aim, `ot_aim=True` (2026-12-10): the SNES aims a one-timer by the d-pad held through the swing (the
Genesis aims it itself, so bot.py holds the pad at the net). From the A press until the strike the pad is held sideways,
the way the pass is crossing (away from the passer): in the one-timer study's slot set-ups (ot_run.py snes ratings, 60
set-ups, both nets) that aim scored 52-81% of struck one-timers from a pass 60 away, straight at the net 19-61%, and
back toward the passer 4-15% (STUDY_NOTES "The SNES bot's one-timer aim"). The default since 2026-12-10: 110 paired retail games,
one-timer goals +0.44 +- 0.12 a game, goals for +0.50 +- 0.20, goals against +0.08 +- 0.17.

Careful, `careful=True` (2026-12-10, a player's notes after games against it on the web page: it runs into the
goalie for interference, chases the puck into the net, and its goalie passes blindly): (1) with their goalie in his
crease (SNES checkint's: within 40 of the middle, 228-259 from centre) and our skater within CAREFUL "keep" of him, a
d-pad push toward him is turned to go round him (SNES_MECHANICS 8.2: any skater running into the goalie there falls and
is called 15-40% of the time); (2) the goalie passes only through a clear lane (bot.py 63's lane_mate), else holds the
puck, and after "hold" frames with no lane passes to the most open teammate as before; (3) the runner and the web page
press nothing while the clock is stopped except at a faceoff (after a goal the clock stops and the bot chased the puck
into the net).

SnesBot(team, version, lane, ot_aim, careful): version is bot.py's (the default bot.DEFAULT_VERSION). step(e) -> the SNES
buttons for pad 1."""
import math
import random

import bot
import snes_view
from bot import dir_to, pad

MIN_HOLD = 3
OT_HOLD, OT_VX = 40, 0.3         # the one-timer's aim: held at most 40 frames; only for a pass crossing at 0.3+ a frame
CAREFUL = {"keep": 40, "covered": 60, "near_puck": 30, "crease_x": 40, "crease_y": (228, 259), "hold": 240}
VEC = {"UP": (0, 1), "DOWN": (0, -1), "LEFT": (-1, 0), "RIGHT": (1, 0)}
TMOT = 0x17D6                    # tmOneTimers, Home word then Away: the game's own count rises at the strike
TMSCORE = 0x178E                 # goals, Home word then Away (bot.py reads the Genesis score words $C6DA / $CA3E)
GEN_TO_SNES = {"C": "A", "B": "B", "A": "Y"}
DIRS = {"UP", "DOWN", "LEFT", "RIGHT"}


LANE = {"x": 10, "at": {1: 180, -1: 150}, "start": -40, "line": 4, "vx": 0.2, "glide": 22, "near": 35, "close": 14,
        "give": 240, "cross": 1.0, "tau": 20, "band": 0.12, "reach": 0.5, "chance": 0.15, "shp": 12}
# "chance" / "shp" (2026-12-10, the user: the slapshot rarely, even where it works): a possession may try the lane only
# on a roll of "chance" (drawn once a possession, its own random stream so the bot's other draws stay paired) and only
# with working Shot Power "shp"+ (roster step 5; SCORING_SNES: below step 4 nothing scores, step 5 opens the best spot);
# a breakaway (bot.py 92's alone92) ends it for the deke. The first lane (every chance taken) scored 44 of 777 and took
# the breakaway dekes' place (83 goals to 27).


class _Score:
    """bot.py's score reads (Genesis $C6DA Home, $CA3E Away) answered from the SNES's goals; everything else as e."""
    def __init__(self, e):
        self.e = e

    def w(self, a):
        if a in (0xC6DA, 0xCA3E):
            return self.e.w(TMSCORE + (2 if a == 0xCA3E else 0))
        return self.e.w(a)


class SnesBot(bot.Bot):
    def __init__(self, team=0, version=None, lane=False, ot_aim=True, careful=True):
        super().__init__(team, version or bot.DEFAULT_VERSION)
        self.held = {}                           # button -> frames held (>0) or released (<0)
        self.lane = lane
        self.lane_rng, self.lane_ok = random.Random(4243 + team), False
        self.ot_aim = ot_aim
        self.careful = careful
        self.ot_hold = None                      # the one-timer's aim held: {"from": frame of the press, "d": 0-7}
        self.wind = None                         # frames of the lane wind-up so far (None: not winding)

    def offence(self, P, me, s, g):
        if self.lane:
            out = self.lane_shot(P, me, s)
            if out is not None:
                return out
        return super().offence(P, me, s, g)

    def lane_shot(self, P, me, s):
        m = P[me]
        lx, at = -s * LANE["x"], LANE["at"][s]
        ay, fwd, side = s * m["y"], s * m["vy"], m["vx"]
        near = min((math.hypot(P[k]["x"] - m["x"], P[k]["y"] - m["y"]) for k in self.theirs if P[k]["pos"] not in (0, 0xFF)), default=999)
        aim = 6 if s > 0 else 2
        ahead = 0 if s > 0 else 4                  # the d-pad straight at the net
        if self.phase == "lane":
            self.t += 1
            if self.wind is not None:
                self.wind += 1
                return ["C"] + pad(aim)            # held to the end: frame 4 of the wind-up shoots
            off = m["x"] - lx
            lined = abs(off) < LANE["line"] and abs(side) < LANE["vx"] and fwd > 0.3
            if near < LANE["close"] or self.t > LANE["give"] or ay > at - 4 or (self.v92 and self.alone92(P, me, s, s * m["x"], ay)):
                self.note("lane off", t=self.t, near=round(near), ay=round(ay), off=round(off), vx=round(side, 2))
                self.phase, self.t = "carry", 0
                return None
            if lined and ay + LANE["glide"] * fwd >= at:
                self.wind = 0
                self.note("lane shot", x=round(m["x"]), ay=round(ay), fwd=round(fwd, 2), vx=round(side, 2), near=round(near), t=self.t)
                return ["C"] + pad(aim)
            want = max(-LANE["cross"], min(LANE["cross"], -off / LANE["tau"]))     # the sideways speed for the line
            if abs(side - want) < LANE["band"]:
                return pad(ahead)
            right = side < want                     # push toward +x (screen right) or -x
            return pad((ahead + (1 if right == (s > 0) else -1)) % 8)
        new = self.frame - getattr(self, "lane_seen", -99) > 1         # a new possession: roll for it once
        self.lane_seen = self.frame
        if new:
            self.lane_ok = self.lane_rng.random() < LANE["chance"] and m["shp"] >= LANE["shp"]
        if not self.lane_ok:
            return None
        if self.phase in ("carry", "free", "shot") and LANE["start"] < ay < at - 50 and near > LANE["near"] \
                and abs(m["x"] - lx) < LANE["reach"] * (at - ay) \
                and not getattr(self, "bk92", False):
            self.phase, self.t, self.wind = "lane", 0, None
            self.note("lane start", x=round(m["x"]), ay=round(ay), near=round(near))
            return pad(ahead)
        return None

    def goalie_pass(self, P, me):
        """careful: bot.py's goalie pass, but no pass with every lane covered (63 then passed to the most open
        teammate) until CAREFUL "hold" frames have gone by."""
        out = super().goalie_pass(P, me)
        if self.careful and "B" in out and self.t < CAREFUL["hold"] and self.lane_mate(P, me) is None:
            if self.t % 60 == 0:
                self.note("goalie hold", t=self.t)
            return []
        return out

    def keep_off(self, want):
        """careful: the d-pad turned round their goalie in his crease when our skater is within "keep" of him."""
        P = self._P
        me = next((k for k in self.mine if P[k]["flags"] & 8), None)
        g = next((k for k in self.theirs if P[k]["pos"] == 0), None)
        if me is None or g is None or P[me]["pos"] == 0:
            return want
        q, m = P[g], P[me]
        if not (abs(q["x"]) <= CAREFUL["crease_x"] and CAREFUL["crease_y"][0] <= abs(q["y"]) <= CAREFUL["crease_y"][1]):
            return want
        dx, dy = q["x"] - m["x"], q["y"] - m["y"]
        pk = P[bot.PUCK]
        covered = self._owner == g or (self._owner is None and
                                        (pk["x"] - q["x"]) ** 2 + (pk["y"] - q["y"]) ** 2 < CAREFUL["near_puck"] ** 2)
        if covered and dx * dx + dy * dy < CAREFUL["covered"] ** 2 and self._owner != me:
            # 2026-12-10 trace: 7 of 9 interference calls came as the goalie covered the bot's shot and its skater
            # skated on at the puck (50 units to 16 in 30 frames), pressing A: off him, no shot or check
            if self.frame % 30 == 0:
                self.note("keep off", d=round((dx * dx + dy * dy) ** 0.5), covered=True)
            return set(pad(dir_to(-dx, -dy)))
        if dx * dx + dy * dy >= CAREFUL["keep"] ** 2:
            return want
        vx = sum(VEC[b][0] for b in want if b in VEC)
        vy = sum(VEC[b][1] for b in want if b in VEC)
        if not vx and not vy:
            vx, vy = m["vx"], m["vy"]                # gliding: his own motion
        if vx * dx + vy * dy <= 0:
            return want                              # not toward him
        t1, t2 = (-dy, dx), (dy, -dx)                # round him, the side nearer the way he was going
        tx, ty = t1 if t1[0] * vx + t1[1] * vy >= t2[0] * vx + t2[1] * vy else t2
        if self.frame % 30 == 0:
            self.note("keep off", d=round((dx * dx + dy * dy) ** 0.5))
        return {b for b in want if b not in DIRS} | set(pad(dir_to(tx - 0.3 * dx, ty - 0.3 * dy)))

    def read(self, e):
        P, owner = snes_view.read(e)
        self._P, self._owner = P, owner
        return P, owner

    def aim_one_timer(self, want, pressed, e):
        """The d-pad in `want` replaced by the one-timer's aim from the press (`pressed`: bot.py has just set the
        one-timer's C) until the strike (tmOneTimers rises; bot.py's own strike test never fires on the SNES), a
        skater has the puck, or OT_HOLD frames."""
        ots = e.w(TMOT + (2 if self.mine[0] else 0))
        if pressed:
            vx = self._P[bot.PUCK]["vx"]
            self.ot_hold = None
            if abs(vx) > OT_VX:
                self.ot_hold = {"from": self.frame, "d": dir_to(vx, 0), "ots": ots}
                self.note("ot aim", d=self.ot_hold["d"], vx=round(vx, 2))
        h = self.ot_hold
        if h is None:
            return want
        if ots != h["ots"] and "struck" not in h:
            h["struck"] = self.frame                 # held through the strike frame and one more
        if self.frame - h["from"] > OT_HOLD or self.frame > h.get("struck", 1e9) + 1 or self._owner is not None:
            self.ot_hold = None
            return want
        return {b for b in want if b not in DIRS} | set(pad(h["d"]))

    def step(self, e):
        if self.phase == "lane":
            P, owner = snes_view.read(e)
            me = next((k for k in self.mine if P[k]["flags"] & 8), None)
            if owner != me or me is None:                    # the shot has left (or the puck was lost)
                if self.wind is not None:
                    self.note("shot", kind="lane", wind=self.wind)
                else:
                    self.note("lane lost", t=self.t)
                    self.phase, self.t = "free", 0
                self.wind = None
        before = getattr(self, "c_left", 0)
        logged = len(self.log)
        want = {GEN_TO_SNES.get(b, b) for b in bot.Bot.step(self, _Score(e))}
        if self.ot_aim:
            want = self.aim_one_timer(want, getattr(self, "c_left", 0) == 3 and before != 3, e)
        if self.careful:
            want = self.keep_off(want)
        out = [b for b in want if b in DIRS]     # the d-pad as asked (held on, opposite directions would clash)
        for b in (set(self.held) | want) - DIRS:
            n = self.held.get(b, -MIN_HOLD)
            on = (b in want and (n > 0 or n <= -MIN_HOLD)) or (0 < n < MIN_HOLD)
            self.held[b] = (n + 1 if n > 0 else 1) if on else (n - 1 if n < 0 else -1)
            if on:
                out.append(b)
        for x in self.log[logged:]:              # the d-pad held as each shot leaves or a one-timer strikes (NOSE4Web's
            if x["ev"] in ("shot", "strike"):    # Up / Down study: the aim at each shot by end)
                x["pad"] = "+".join(sorted(b for b in out if b in DIRS)) or "-"
        return out
