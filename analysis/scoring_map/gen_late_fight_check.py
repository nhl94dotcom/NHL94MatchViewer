"""NOSE4Web's "Late checks start fights" (Genesis, 2026-12-01): the same player's second late check on the same opponent
in one stoppage starts a fight. Their hook (CCStart's two impact stores at $13D0A -> jsr) keeps a table of pairs at
$FFF064-$F07B (checker id, victim id, count; id = roster index | team bit $40) with a turn byte at $F07C, cleared at the
drop (Endfaceoff $FE40) and at period start (StartPer $7866).

Power-on to Game Setup, penalties On except offsides, 5-minute periods; pad 1 on the home team (the boot's), the rest
computer. In play the pads are idle; whenever the clock stops, a pad's skater skates at its target and presses C within
30 until the faceoff line-up (puck on puckfaceoff2) or a fight. Modes:
  pair    pad 1 at one visiting skater (a penalized one if the whistle left one, else the nearest), kept by roster
  two     pad 2 also on the home team: pad 1 hits the target once, then pad 2 hits him (twice if it can)
  both    pad 1 and pad 2 each at their own visitor at once (a second fight while one is on)
  goalie  pad 1 at the visiting goalie
  idle    nobody checks (ordinary fights only, with --force14)
Options: --lines (line changes On), --ends (each period's clock set to 0:25 at its first frame of play, so the period-end
whistles come quickly, the game's final whistle among them), --force14 (every skater's fight rating 14 while the clock
runs: ordinary fights in play).

Logged per stoppage: why it stopped (gmode, the period and clock), the puck's assignments in order, every late hit
landed (a skater's impact set to $100: who on whom, the puck's assignment, the table after it), each table change, each
fight (who, both animation words, pflags2, frames from the whistle, the penalties added), whether the table was clear
at the drop, how long play took to resume (a stoppage over 3000 frames is marked stuck); per period start, the table.
Penalties are read from the summary (PenSum: code $26 fighting, $28 fighting * (winner), $2A instigator).

python gen_late_fight_check.py ROM OUT.json FRAMES SEED MODE [--lines] [--ends] [--force14] [--force14-always]
    [--optfight=HEX] [--fight-off] [--mark=victim|checker] [--pen-off] [--perlen=N]

--goal-every=S (2026-12-21, NOSE4Web's automatic goal replay): every S seconds of running clock the puck is put into a
net (the two ends in turn), so goal stoppages come often; each stoppage also logs the frames with a replay up (sflags2
bit 3) and the score before and after, and the pads hold nothing while a replay is up (a press would end it).

--perlen=N: the period length option (0 5 min, 1 10, 2 20). Always logged (2026-12-09, fightMisconduct with late checks):
boxlog, each box word's change other than a second's count-down (frame, period, clock, stopped, team, roster index, old,
new), and marklog, each change of fightMisconduct's marks $FFF7B0-$FFF7EF.

For the GLHL builds (2026-12-01, chaos's fight tool: the Fighting choice at $FFDF00, checkfight's clock test gone):
--optfight=DF00 reads (and with --fight-off sets to 0 at Game Setup) that word instead of $FFF080; --force14-always
keeps every fight rating 14 through stoppages too (ordinary fights after the whistle); --mark=victim|checker sets the
one-fight-a-game bit ($FFF754 + idx / 8, bit idx & 7, idx = roster index + $20 for the visitors) of pad 1's target or of
pad 1's skater at each stoppage, as if he had fought (no late fight may start). --pen-off: Penalties Off (OptPen 0)
instead of On Except Off-sides (2), for the instigator choice of 2026-12-01."""
import json
import os
import sys
from pathlib import Path

import gen_ot_check as G
import lowload
from emu import Emu

OPTPEN, OPTLINE, PERLEN, SEEDA, OPTFIGHT = 0xD056, 0xD058, 0xD050, 0xD066, 0xF080
CONT1, CONT2, C1P, C2P, GSP, CLOCK, GMODE, SCREEN = 0xC328, 0xC32A, 0xC320, 0xC322, 0xC466, 0xC468, 0xC2EA, 0xFFF7
BASE, SZ, PUCK, PENSUM, TABLE = 0xB04A, 0x80, 0xB74A, 0xC5DC, 0xF064
PEN_NAMES = {0x26: "fighting", 0x28: "fighting*", 0x2A: "instigator", 0x0A: "misconduct", 0x14: "game misconduct"}
MIS_MARKS = 0xF7B0                     # fightMisconduct's marks (2026-12-09), $40 bytes


def s16(v):
    return v - 0x10000 if v & 0x8000 else v


MARKS = 0xF754


class Run:
    def __init__(self, rom, seed, mode, lines, ends, force, optfight=OPTFIGHT, fight_off=False, force_always=False,
                 mark=None, pen_off=False, optpen=None, perlen=0, goal_every=0):
        self.e = e = Emu(rom)
        self.mode, self.ends, self.force = mode, ends, force
        self.force_always, self.mark, self.optaddr = force_always, mark, optfight
        G.to_setup(e, Path(sys.argv[2]).parent)
        e.setw(OPTPEN, optpen if optpen is not None else 0 if pen_off else 2)   # optpen 1: offsides too
        self.optpen = e.w(OPTPEN)
        e.setw(OPTLINE, 0 if lines else 1)
        e.setw(PERLEN, perlen)
        self.optfight_menu = e.w(optfight)
        if fight_off:
            e.setw(optfight, 0)
        assert G.into_play(e), "never reached play"
        self.teams = tuple(e.b(a) for a in G.TEAMS)     # an intermission highlight of another game has its own
        e.setl(SEEDA, (0x2545F491 * (seed + 1)) & 0xFFFFFFFF or 1)
        if mode in ("two", "both"):
            e.setw(CONT2, 1)
        self.optfight = e.w(optfight)
        self.goal_every = goal_every

    def set_mark(self, k):
        idx = self.e.b(self.rec(k) + 0x66) + (0x20 if self.e.b(self.rec(k) + 0x62) & 0x40 else 0)
        a = MARKS + (idx >> 3)
        self.e.setb(a, self.e.b(a) | (1 << (idx & 7)))

    # --- reading
    def rec(self, k):
        return BASE + SZ * k

    def key(self, k):
        return (self.e.b(self.rec(k) + 0x62) & 0x40) | self.e.b(self.rec(k) + 0x66)

    def pos(self, k):
        return self.e.b(self.rec(k) + 0x35)

    def xy(self, k):
        return s16(self.e.w(self.rec(k))), s16(self.e.w(self.rec(k) + 0x14))

    def find(self, key):
        return next((k for k in range(12) if self.key(k) == key and self.pos(k) != 0xFF), None)

    def puck_ass(self):
        return self.e.b(PUCK + 0x38 + self.e.w(PUCK + 0x36))

    def table(self):
        return [self.e.b(TABLE + i) for i in range(25)]

    def pensum(self):
        n = self.e.w(PENSUM) // 4
        out = []
        for i in range(min(n, 60)):
            at = PENSUM + 2 + 4 * i
            c = self.e.b(at + 2)
            out.append(dict(code=c & 0x7F, team=c >> 7, idx=self.e.b(at + 3)))
        return out

    def pad_rec(self, pad):
        v = s16(self.e.w(C1P if pad == 1 else C2P))
        return v if 0 <= v < 12 else None

    def who(self, k):
        return dict(slot=k, key=self.key(k), pos=self.pos(k), anim=f"{self.e.w(self.rec(k) + 0x58):04X}",
                    pflags2=self.e.b(self.rec(k) + 0x63))

    def mates(self):
        """Each record's side of the instigator search at $2004F0: (its +$34 word, pflags2, roster index)."""
        return [(s16(self.e.w(self.rec(k) + 0x34)), self.e.b(self.rec(k) + 0x63), self.e.b(self.rec(k) + 0x66)) for k in range(12)]

    def team_state(self, t):
        """A team's count and who fills it (2026-12-02, the three-skater fix): tmap, the goalie word, the records with a
        position (slot, position, roster index, pflags2), the box (roster index: tmpdst word) and gen_skaters_check's
        counters of substitutes written outside the team's six objects / over a taken one ($F200 / $F208)."""
        a, e = (0xC6CE, 0xCA32)[t], self.e
        on = [(k, s16(e.w(self.rec(k) + 0x34)), e.b(self.rec(k) + 0x66), e.b(self.rec(k) + 0x63)) for k in range(6 * t, 6 * t + 6)
              if s16(e.w(self.rec(k) + 0x34)) >= 0]
        return dict(tmap=e.w(a + 0x24), goalie=s16(e.w(a + 0x26)), on=on, box={i: e.w(a + 0x66 + 2 * i) for i in range(26) if 0 < s16(e.w(a + 0x66 + 2 * i))},
                    objs=[(e.b(self.rec(k) + 0x66), e.b(self.rec(k) + 0x63)) for k in range(6 * t, 6 * t + 6)])

    # --- driving
    def steer(self, me, tg, hold):
        (mx, my), (tx, ty) = self.xy(me), self.xy(tg)
        dx, dy = tx - mx, ty - my
        vx, vy = s16(self.e.w(self.rec(me) + 0x28)) / 4096, s16(self.e.w(self.rec(me) + 0x2A)) / 4096
        ax, ay = dx - 12 * vx, dy - 12 * vy             # where he'll be in 12 frames: brake when overshooting
        if ax > 6: hold.append("RIGHT")
        if ax < -6: hold.append("LEFT")
        if ay > 6: hold.append("UP")
        if ay < -6: hold.append("DOWN")
        if dx * dx + dy * dy < 900 and self.f % 12 < 4:
            hold.append("C")

    def nearest_visitor(self, me, exclude=()):
        mx, my = self.xy(me)
        c = [k for k in range(6, 12) if 1 <= self.pos(k) <= 5 and self.key(k) not in exclude]
        return min(c, key=lambda k: (self.xy(k)[0] - mx) ** 2 + (self.xy(k)[1] - my) ** 2, default=None)

    def give(self, pad, avoid=()):
        """Pad's skater: kept if a home skater, else the home skater nearest the puck (not one in `avoid`), as a B
        press would switch (c1playernum / c2playernum and the pflags joystick bit, as bot_scenario does)."""
        e = self.e
        k = self.pad_rec(pad)
        if k is not None and k < 6 and 1 <= self.pos(k) <= 5 and k not in avoid:
            return k
        px, py = s16(e.w(PUCK)), s16(e.w(PUCK + 0x14))
        c = [j for j in range(6) if 1 <= self.pos(j) <= 5 and j not in avoid]
        if not c:
            return k
        new = min(c, key=lambda j: (self.xy(j)[0] - px) ** 2 + (self.xy(j)[1] - py) ** 2)
        if k is not None:
            e.setb(self.rec(k) + 0x62, e.b(self.rec(k) + 0x62) & ~8)
        e.setb(self.rec(new) + 0x62, e.b(self.rec(new) + 0x62) | 8)
        e.setw(C1P if pad == 1 else C2P, new)
        return new

    def pick_targets(self, cur):
        p1 = self.give(1)
        if self.mode in ("two", "both"):
            self.give(2, avoid=(p1,))
        cur["pads"] = [self.pad_rec(1), self.pad_rec(2)]
        if p1 is None:
            return
        if self.mode == "goalie":
            g = next((k for k in range(6, 12) if self.pos(k) == 0), None)
            cur["t1"] = self.key(g) if g is not None else None
            return
        pen = [k for k in range(6, 12) if 1 <= self.pos(k) <= 5 and self.e.b(self.rec(k) + 0x63) & 0x10]
        t = pen[0] if pen and self.mode == "pair" else self.nearest_visitor(p1)
        cur["t1"] = self.key(t) if t is not None else None
        cur["t1_penalized"] = bool(pen and self.mode == "pair")
        if self.mode == "two":
            cur["t2"] = cur["t1"]
        if self.mode == "both":
            p2 = self.pad_rec(2)
            t2 = self.nearest_visitor(p2, exclude=(cur["t1"],)) if p2 is not None else None
            cur["t2"] = self.key(t2) if t2 is not None else None

    def force_goal(self):
        """The puck into a net (G94.goal's way): the goalie moved aside, the puck loose and sliding in."""
        e = self.e
        self.goal_side = 1 - getattr(self, "goal_side", 0)
        gk = next((k for k in range(6 * self.goal_side, 6 * self.goal_side + 6) if self.pos(k) == 0), None)
        if gk is None:
            return
        y = 245 if self.xy(gk)[1] > 0 else -245
        e.setw(self.rec(gk), 120)
        e.setw(self.rec(gk) + 0x14, (-200 if y > 0 else 200) & 0xFFFF)
        p = self.rec(14)
        for a, v in ((0, 3), (0x14, y), (0x18, 0), (0x28, 0), (0x2A, 6000 if y > 0 else -6000), (0x5E, 0)):
            e.setw(p + a, v & 0xFFFF)
        e.setb(p + 0x60, 0xFF)

    def go(self, FR):
        e = self.e
        stops, periods, cur, self.f, last_clock, still, gsp_seen, over = [], [], None, 0, None, 0, None, 0
        prev_tab, prev_imp, fights_seen, ends_done = self.table(), {}, set(), set()
        self.prev_mates, self.inplay, self.odd = self.mates(), {}, []
        boxlog, marklog = [], []
        words = lambda: [e.w((0xC6CE, 0xCA32)[t] + 0x66 + 2 * i) for t in (0, 1) for i in range(26)]
        prev_w, prev_m = words(), [e.b(MIS_MARKS + i) for i in range(0x40)]
        for a in range(0xF200, 0xF20A, 2):
            e.setw(a, 0)
        while self.f < FR:
            f = self.f
            st = e.b(GMODE) & 1
            play = e.b(SCREEN) == 0 and tuple(e.b(a) for a in G.TEAMS) == self.teams
            if self.force or self.force_always:
                for k in range(12):
                    e.setb(self.rec(k) + 0x74, 14 if self.force_always or not st else 0)
            g = e.w(GSP)
            if play and g != gsp_seen:
                periods.append(dict(f=f, period=g + 1, table_at_start=self.table(), clock=e.w(CLOCK), stopped=st))
                gsp_seen = g
            if self.ends and play and not st and e.w(CLOCK) > 25 and g not in ends_done:
                e.setw(CLOCK, 25)                     # the period's first running clock: 0:25 left
                ends_done.add(g)
                if g == 2:                            # period 3: home a goal up, so its end is the game's end
                    e.setw(0xC6DA, e.w(0xCA3E) + 1)
            hold, hold2 = [], []
            if play and not st:
                self.score_in_play = [e.w(0xC6DA), e.w(0xCA3E)]
            if self.goal_every and play and not st:
                self.run_frames = getattr(self, "run_frames", 0) + 1
                if self.run_frames % (self.goal_every * 24) < 3:
                    self.force_goal()
            if st and cur is None and play:
                cur = dict(f=f, period=g + 1, clock=e.w(CLOCK), gmode=e.b(GMODE), ass=[[self.puck_ass(), 0]], hits=[], table=[],
                           fights=[], pens_before=len(self.pensum()), p1_hits=0)
                self.pick_targets(cur)
                if self.mark and cur.get("t1") is not None:
                    k = self.find(cur["t1"]) if self.mark == "victim" else self.pad_rec(1)
                    if k is not None:
                        self.set_mark(k)
                        cur["marked"] = self.key(k)
                cur["marks"] = [e.b(MARKS + i) for i in range(8)]
                cur["score"] = getattr(self, "score_in_play", [e.w(0xC6DA), e.w(0xCA3E)])
                recno = lambda: (e.w(0xB036 + 2) & 0xFFFF) // 98
                cur["rec0"] = recno()
                cur["replay"] = 0
                cur["optfight"] = e.w(self.optaddr)
            if cur is not None:
                k_now = f - cur["f"]
                a = self.puck_ass()
                if a != cur["ass"][-1][0]:
                    cur["ass"].append([a, k_now])
                fighting = [k for k in range(12) if e.b(self.rec(k) + 0x63) & 1]
                active = play and a not in (0x1C,) and k_now < 1500 and self.mode != "idle"
                p1, p2 = self.pad_rec(1), self.pad_rec(2)
                if active and self.mode != "idle" and (p1 is None or p1 >= 6 or self.pos(p1) == 0):
                    p1 = self.give(1, avoid=(p2,))
                if active and self.mode in ("two", "both") and (p2 is None or p2 >= 6 or self.pos(p2) == 0):
                    p2 = self.give(2, avoid=(p1,))
                if os.environ.get("NHL94_FIGHT_LOG"):
                    sig = (len(fighting), bool(e.b(0xC2EE) & 8), bool(e.b(0xC2EC) & 0x80), e.b(SCREEN), bool(e.b(0xC2EC) & 1))
                    if sig != cur.get("sig"):
                        cur["sig"] = sig
                        rn = (e.w(0xB036 + 2) & 0xFFFF) // 98
                        print(f"   records since the stoppage began: {(rn - cur['rec0']) % 458}, drec {bool(e.b(0xC2EE) & 4)}")
                        print(f"   stop {len(stops) + 1} k {k_now}: fighting {sig[0]} replay {sig[1]} sfhor {sig[2]} screen {sig[3]} sfpz {sig[4]}", flush=True)
                shots = os.environ.get("NHL94_REPLAY_SHOTS")
                if shots and len(stops) < 6:
                    n = len(stops) + 1
                    if os.environ.get("NHL94_FIGHT_FILM") and n <= 2 and k_now % 20 == 0 and (fighting or cur.get("fights")) and k_now < 2000:
                        e.screenshot(Path(shots) / f"film{n}_{k_now:04d}_{len(fighting)}{'R' if e.b(0xC2EE) & 8 else ''}.png")
                    if e.b(0xC2EE) & 8 and cur["replay"] in (0, 60, 150, 220, 255) and fighting:
                        e.screenshot(Path(shots) / f"stop{n}_replay{cur['replay']}.png")
                    elif cur["replay"] and not e.b(0xC2EE) & 8 and cur.get("after_shots", 0) < int(os.environ.get("NHL94_REPLAY_AFTER", "4")) and k_now % 10 == 0:
                        cur["after_shots"] = cur.get("after_shots", 0) + 1
                        e.screenshot(Path(shots) / f"stop{n}_after{cur['after_shots']:02d}_{len(fighting)}.png")
                    elif fighting and not cur["replay"] and not cur.get("before_shot") and not e.b(0xC2EE) & 8:
                        cur["before_shot"] = True
                        e.screenshot(Path(shots) / f"stop{n}_fight_before_replay.png")
                if e.b(0xC2EE) & 8:
                    cur["replay"] += 1
                    active = False
                    if cur.get("replay_fighting") is None:
                        cur["replay_fighting"] = [self.who(k) for k in fighting]
                if active and p1 is not None and p1 not in fighting and cur.get("t1") is not None:
                    t = self.find(cur["t1"])
                    if t is not None and not (self.mode == "two" and cur["p1_hits"] >= 1):
                        self.steer(p1, t, hold)
                if active and p2 is not None and p2 not in fighting and cur.get("t2") is not None and self.mode in ("two", "both"):
                    t = self.find(cur["t2"])
                    if t is not None and (self.mode == "both" or cur["p1_hits"] >= 1):
                        self.steer(p2, t, hold2)
                # late hits: impact set to $100 this frame
                imp = {k: e.w(self.rec(k) + 0x32) for k in range(12)}
                new = [k for k in range(12) if imp[k] >= 0xF0 and imp[k] > prev_imp.get(k, 0) + 16]   # $100 less the frame's decay
                if new and play:
                    home = [k for k in new if k < 6]
                    away = [k for k in new if k >= 6]
                    tab = self.table()
                    hit = dict(at=k_now, ass=a, home=[self.who(k) for k in home], away=[self.who(k) for k in away],
                               table=bytes(tab).hex(), turn=tab[24], p1=p1, p2=p2,
                               sflags=e.b(0xC2EC), gmode2=e.b(0xC2FA), ba_ps=e.b(0xC2F2), puck_fight=e.b(PUCK + 0x63) & 1, gmode=e.b(GMODE))
                    if p1 in home:
                        cur["p1_hits"] += 1
                    cur["hits"].append(hit)
                prev_imp = imp
                tab = self.table()
                if tab != prev_tab:      # (the table is ours in any screen)
                    cur["table"].append([k_now, a, bytes(tab).hex()])
                fset = tuple(sorted(fighting))
                if fset and play and fset not in fights_seen:
                    fights_seen.add(fset)
                    cur["fights"].append(dict(at=k_now, clock_stopped=bool(st), ass=a, who=[self.who(k) for k in fighting],
                                              pad1=p1, pad2=p2, mates=self.prev_mates, npens=len(self.pensum()),
                                              fcounts={f'{0xF760 + j:04X}': e.b(0xF760 + j) for j in range(0x40) if e.b(0xF760 + j)}))
                if not fighting:
                    fights_seen.clear()
                if not st and k_now > 5 and play:
                    pens = self.pensum()[cur["pens_before"]:]
                    cur.update(fcounts={f'{0xF760 + j:04X}': e.b(0xF760 + j) for j in range(0x40) if e.b(0xF760 + j)}, teams=[self.team_state(0), self.team_state(1)], count=[e.w(a) for a in (0xF200, 0xF208, 0xF204)], skaters=[sum(1 <= self.pos(k) <= 6 for k in range(t, t + 6)) for t in (0, 6)], resumed_at=k_now, table_at_drop=bytes(self.table()).hex(), pens=[dict(p, name=PEN_NAMES.get(p["code"], hex(p["code"]))) for p in pens])
                    cur.pop("pens_before")
                    stops.append(cur)
                    cur["score_after"] = [e.w(0xC6DA), e.w(0xCA3E)]
                    print(json.dumps(dict(stop=len(stops), period=cur["period"], clock=cur["clock"], gmode=cur["gmode"],
                                          hits=len(cur["hits"]), fights=len(cur["fights"]), pens=[p["name"] for p in cur["pens"]],
                                          resumed=k_now, goal=cur["score"] != cur["score_after"], replay=cur["replay"],
                                          fight_at=[x["at"] for x in cur["fights"]], replay_fighting=cur.get("replay_fighting"))), flush=True)
                    cur = None
                    if stops[-1]["gmode"] & 0x40:      # the game's final whistle: done
                        break
                elif k_now > 3000 and not cur.get("stuck"):
                    cur["stuck"] = True
            prev_tab = self.table()
            self.prev_mates = self.mates()                 # as they stood before the frame a fight starts in
            e.run(1, hold=hold, hold2=hold2)
            self.f += 1
            w, m = words(), [e.b(MIS_MARKS + i) for i in range(0x40)]
            if w != prev_w or m != prev_m:
                where = dict(f=self.f, period=e.w(GSP) + 1, clock=e.w(CLOCK), stopped=bool(e.b(GMODE) & 1), screen=e.b(SCREEN))
                for j, (o, n) in enumerate(zip(prev_w, w)):
                    if o != n and not (o & 0x8000 == 0 and n == o - 1 and (o & 0x7FF) > 0):
                        boxlog.append(dict(where, team=j // 26, idx=j % 26, old=f"{o:04X}", new=f"{n:04X}"))
                if m != prev_m:
                    marklog.append(dict(where, changed={f"{MIS_MARKS + j:04X}": [prev_m[j], m[j]] for j in range(0x40) if m[j] != prev_m[j]}))
                prev_w, prev_m = w, m
            if cur is not None and cur["gmode"] & 0x40 and f - cur["f"] > 2400:
                break                                  # 100 s (real 40) after the game's final whistle
            if self.f % 60 == 0 and play and not st:            # in play, once a second: as many on the ice as tmap says?
                for t in (0, 1):
                    q = self.team_state(t)
                    n = len(q["on"])
                    self.inplay[f"{n - q['tmap']:+d}"] = self.inplay.get(f"{n - q['tmap']:+d}", 0) + 1
                    if n != q["tmap"] or n < 4 or len({o[1] for o in q["on"]}) < n or len({o[2] for o in q["on"]}) < n:
                        self.odd.append(dict(f=self.f, period=e.w(GSP) + 1, clock=e.w(CLOCK), team=t, **q))
            if self.f % 60 == 0:
                if self.f % 3600 == 0:
                    lowload.breathe()
                still = 0 if play and not e.b(0xC2EC) & 0x80 else still + 1   # off the ice, or the side-on screen (sfhor)
                if still > 30:                        # screens between periods and at the end wait for a press
                    e.run(4, hold=["START"])
                    self.f += 4
                    still = 0
                over = over + 1 if e.b(GMODE) & 0x40 and not play else 0
                if (play and e.w(GSP) >= 3) or over > 40:   # overtime, or 40 s off the ice after the game's end
                    break
        return dict(mode=self.mode, optfight=self.optfight, optfight_menu=self.optfight_menu, optpen=self.optpen, stops=stops,
                    periods=periods, open=cur, frames=self.f, final_pens=self.pensum(), inplay=self.inplay, odd=self.odd[:400],
                    optfight_end=e.w(self.optaddr), marks_end=[e.b(MARKS + i) for i in range(8)], boxlog=boxlog, marklog=marklog)


def main():
    rom, out, FR, seed, mode = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
    flags = set(sys.argv[6:])
    opt = next((int(x.split("=", 1)[1], 16) for x in flags if x.startswith("--optfight=")), OPTFIGHT)
    mark = next((x.split("=", 1)[1] for x in flags if x.startswith("--mark=")), None)
    lowload.gentle()
    out.parent.mkdir(parents=True, exist_ok=True)
    r = Run(rom, seed, mode, "--lines" in flags, "--ends" in flags, "--force14" in flags, optfight=opt,
            fight_off="--fight-off" in flags, force_always="--force14-always" in flags, mark=mark,
            pen_off="--pen-off" in flags, perlen=next((int(x.split("=", 1)[1]) for x in flags if x.startswith("--perlen=")), 0),
            goal_every=next((int(x.split("=", 1)[1]) for x in flags if x.startswith("--goal-every=")), 0))
    res = r.go(FR)
    res.update(rom=Path(rom).name, seed=seed, flags=sorted(flags))
    out.write_text(json.dumps(res, indent=0))


if __name__ == "__main__":
    main()
