"""The SNES bot's presses, checked on the retail ROM (2026-12-09, the SNES bot's second step; docs/BOT_PLAN.md item 8
has the button table from the disassembly). Each trial starts from one placed moment in snes_harness's live state
(home on pad 1 attacking the top net): pad 1's skater with the puck, one teammate placed, the other skaters parked
off the play, the computer goalie in his net. Only pad 1's presses differ between trials; the game is deterministic.

  carry      a direction held: the puck stays on the stick, the skater goes that way
  tap        A or B held 1 frame at each frame of the game step (the game reads the pads once a step): seen or lost
  pass       B with the direction to the teammate (passes at the press), and B held with no direction (passes on the
             release): the frame the puck leaves, the receiver aimed at (passReceiverPlayerNum $0D07), who gets it
  shot       A held 1-16 frames: the frame the puck leaves, the shot speed (lastshotspeed $0BC5), the wind-up (SPAnum)
  onetimer   a pass to the teammate in the slot, then A at each delay after the pass leaves: the one-timer request
             ($0BAB), the swing ($1E89), a shot or goal without the receiver carrying it

Times are in frames and in game steps (timestep $0ADB frames a step). One gentle process.

python snes_press_check.py OUT      -> OUT/trials.jsonl and the summary printed"""
import json
import sys
from pathlib import Path

import snes_harness as H
from lowload import breathe, gentle

PADRAW1, PADNEW1, TIMESTEP = 0x0776, 0x0AB8, 0x0ADB
SPA, SPANUM, FACING, PFLAGS = 0x11A3, 0x11C3, 0x1163, 0x1283
PASSSPEED, LASTSHOT, PASSREC, ONETIMER, ONETIMERREQ = 0x0D05, 0x0BC5, 0x0D07, 0x1E89, 0x0BAB
C1PLAYER, CARRIER2, SHOTS_HOME = 0x19EC, 0x0AE7, 0x176A
ME, MATE = H.SHOOTER, 0            # home centre (pad 1) and the right wing (position $0F43: 5 RW; object 5 is the goalie)
DIR = H.DIRPAD


class Rig:
    def __init__(self, me_at, mate_at, settle=60):
        self.h = H.Harness()
        h, e = self.h, self.h.e
        e.unserialize(h.base)
        for _ in range(settle):
            self.hold_places(me_at, mate_at)
            e.setw(H.PUCKC, H.o(ME))
            e.run(1)
        self.start = e.serialize()

    def hold_places(self, me_at, mate_at):
        h = self.h
        h.put(ME, *me_at)
        h.put(MATE, *mate_at)
        for k in range(12):
            if k not in (ME, MATE, H.GOALIE):
                h.put(k, -100 + 18 * k, h.park_y)

    def park(self):
        h = self.h
        for k in range(12):
            if k not in (ME, MATE, H.GOALIE):
                h.put(k, -100 + 18 * k, h.park_y)

    def run(self, script, frames, pin_mate=False):
        """script(f) -> buttons held on frame f. Returns a list of per-frame records. pin_mate: the teammate kept where
        he was placed until the puck leaves the passer (the computer would skate him off the pass's line)."""
        h, e = self.h, self.h.e
        e.unserialize(self.start)
        out = []
        spot = (h.sw(H.XPOS + H.o(MATE)), h.sw(H.YPOS + H.o(MATE)))
        for f in range(frames):
            self.park()
            if pin_mate and h.sw(H.PUCKC) == H.o(ME):
                h.put(MATE, *spot)
            e.run(1, hold=script(f))
            out.append(dict(f=f, ts=e.w(TIMESTEP), raw=e.w(PADRAW1), new=e.w(PADNEW1), puckc=h.sw(H.PUCKC),
                            car2=h.sw(CARRIER2), spa=e.w(SPA + H.o(ME)), spanum=e.w(SPANUM + H.o(ME)),
                            mspa=e.w(SPA + H.o(MATE)), pspeed=e.w(PASSSPEED), last=e.w(LASTSHOT), rec=h.sw(PASSREC),
                            ot=e.w(ONETIMER), otreq=e.w(ONETIMERREQ), c1=e.w(C1PLAYER),
                            me=(h.sw(H.XPOS + H.o(ME)), h.sw(H.YPOS + H.o(ME))),
                            mate=(h.sw(H.XPOS + H.o(MATE)), h.sw(H.YPOS + H.o(MATE))), face=e.w(FACING + H.o(ME)) & 7,
                            puck=(h.sw(H.XPOS + H.o(H.PUCK)), h.sw(H.YPOS + H.o(H.PUCK))),
                            score=e.w(H.SCORE_HOME), shots=e.w(SHOTS_HOME)))
            if f % 4 == 0:
                breathe()
        return out


def first(rs, test):
    return next((r["f"] for r in rs if test(r)), None)


def released(rs):
    return first(rs, lambda r: r["puckc"] != H.o(ME))


def dir_to(dx, dy):
    import math
    return round(math.degrees(math.atan2(dx, dy)) / 45) % 8      # 0 up the screen (y up), clockwise


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    gentle()
    log = open(out / "trials.jsonl", "w")
    res = {}

    def keep(name, rs, **kw):
        log.write(json.dumps(dict(trial=name, **kw, frames=rs)) + "\n")

    # carry and taps: centre ice, the teammate off to the right
    rig = Rig((0, 40), (120, 60))
    e0 = rig.h.e
    e0.unserialize(rig.start)
    res["timestep"] = e0.w(TIMESTEP)
    res["carrier word"] = dict(puckc=rig.h.sw(H.PUCKC), carrier2=rig.h.sw(CARRIER2), me=ME)
    for d in (0, 2, 4, 6):
        rs = rig.run(lambda f: DIR[d], 60)
        kept = all(r["puckc"] == H.o(ME) for r in rs)
        dx, dy = rs[-1]["me"][0] - rs[0]["me"][0], rs[-1]["me"][1] - rs[0]["me"][1]
        res[f"carry dir {d}"] = dict(kept=kept, moved=(dx, dy), facing_end=e0.w(FACING + H.o(ME)) & 7)
        keep(f"carry{d}", rs)
    for b in ("A", "B"):
        for ph in range(4):
            rs = rig.run(lambda f, b=b, ph=ph: [b] if f == 20 + ph else [], 60)
            seen = first(rs, lambda r: r["new"] & (0x0080 if b == "A" else 0x8000))
            res[f"tap {b} 1 frame at +{ph}"] = dict(padnew_seen=seen, puck_left=released(rs),
                                                     spa_changed=first(rs[20:], lambda r: r["spa"] != rs[19]["spa"]))
            keep(f"tap{b}{ph}", rs)

    # passes: the teammate up and to the right
    rig = Rig((-60, 40), (40, 140))      # on the 45-degree line: the pass goes along one of 8 directions
    d = dir_to(40 - -60, 140 - 40)
    for turn in (0, 4, 8, 16, 24):            # the direction alone for `turn` frames, then B with it for 3
        rs = rig.run(lambda f, turn=turn: (["B"] + DIR[d]) if 10 + turn <= f < 13 + turn else DIR[d] if f >= 10 else [],
                     120, pin_mate=True)
        rel = released(rs)
        got = first(rs, lambda r: r["puckc"] == H.o(MATE))
        res[f"pass turn {turn} then B"] = dict(press=10 + turn, face_at_press=rs[9 + turn]["face"], want=d, left=rel,
                                               face_at_release=rs[rel]["face"] if rel is not None else None,
                                               mate_got=got, pspeed=rs[rel]["pspeed"] if rel is not None else None)
        keep(f"passturn{turn}", rs, d=d)
    for hold in (1, 2, 3):
        rs = rig.run(lambda f, hold=hold: (["B"] + DIR[d]) if 30 <= f < 30 + hold else DIR[d] if f >= 10 else [],
                     120, pin_mate=True)
        res[f"pass B held {hold} after turning"] = dict(left=released(rs), mate_got=first(rs, lambda r: r["puckc"] == H.o(MATE)))
    for hold in (4, 12, 30):
        rs = rig.run(lambda f, hold=hold: ["B"] if 10 <= f < 10 + hold else [], 150)
        rel = released(rs)
        res[f"pass B no dir held {hold}"] = dict(press=10, release=10 + hold, left=rel, aimed=rs[-1]["rec"],
                                                mate_got=first(rs, lambda r: r["puckc"] == H.o(MATE)))
        keep(f"passnodir{hold}", rs)

    # shots: from the high slot straight at the net
    rig = Rig((0, 160), (120, 40))
    for hold in (1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48):
        rs = rig.run(lambda f, hold=hold: ["A"] if 10 <= f < 10 + hold else [], 120)
        rel = released(rs)
        wind = [r["spanum"] for r in rs[10:rel + 1]] if rel is not None else None
        res[f"shot A held {hold}"] = dict(press=10, left=rel, after=None if rel is None else rel - 10,
                                          speed=rs[-1]["last"], pspeed_at_release=rs[rel]["pspeed"] if rel else None,
                                          spanum=wind, shots=rs[-1]["shots"] - rs[0]["shots"], goal=rs[-1]["score"] - rs[0]["score"])
        keep(f"shot{hold}", rs)

    # one-timers: across the slot to the teammate at its left
    rig = Rig((100, 190), (-30, 190))     # across the slot, straight left
    d = dir_to(-30 - 100, 0)
    pas = lambda f: (["B"] + DIR[d]) if 30 <= f < 33 else DIR[d] if f >= 10 else []     # turned 20 frames, B for 3
    base = rig.run(pas, 120, pin_mate=True)
    left = released(base)
    arrive = first(base, lambda r: r["puckc"] == H.o(MATE))
    res["onetimer pass alone"] = dict(left=left, mate_got=arrive, c1_after=base[-1]["c1"], aimed=base[-1]["rec"])
    keep("otpass", base, d=d)
    if left is not None:
        for delay in range(0, (arrive or left + 40) - left + 6, 2):
            a = left + delay
            rs = rig.run(lambda f, a=a: ["A"] if a <= f < a + 3 else pas(f) if f < left else [], 150, pin_mate=True)
            res[f"onetimer A at pass+{delay}"] = dict(
                otreq=first(rs, lambda r: r["otreq"]), swing=first(rs, lambda r: r["ot"]),
                mate_carried=first(rs, lambda r: r["puckc"] == H.o(MATE)),
                shots=rs[-1]["shots"] - rs[0]["shots"], goal=rs[-1]["score"] - rs[0]["score"], c1=rs[a]["c1"])
            keep(f"ot{delay}", rs, a=a)
    log.close()
    for k, v in res.items():
        print(k, v)
    (out / "summary.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
