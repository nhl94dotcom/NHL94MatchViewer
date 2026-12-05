"""The line change box after a penalty shot (SNES, 2026-12-04: a World Cup game between people, line changes on, had no box at the faceoff after a penalty shot goal).
puckfaceoff skips the box while `penshot | penshotlive`; SetupPenaltyShot sets penshotlive ($1E9D) and only puckfaceoff's .9 clears it, so the faceoff after the shot
(penshot $1E9B already cleared by EndPenaltyShotPlay) skipped it too. NOSE4Web's fix "Line changes after a penalty shot" tests penshot alone there.

Computer games with pad 1 left on the Home team and never pressed (the box opens only for a team with a pad, and waits its time out), line changes On. A penalty shot
is called as the game does (the shooter in $1E8D, $24 for a defender in the penalty buffer, the delayed-penalty flag): `home` a Home carrier is fouled (pad 1's idle
shooter), `away` an Away carrier (pad 1's idle goalie). Every second try the puck is put into the net by hand 90 frames into the shot (a goal). Pad 1 passes (B) now
and then while waiting for a carrier or the whistle, or its skater may keep the puck for good. Logged per shot: whether Home's box (tmflags bit 3)
opened at the faceoff before the shot, during it, and at the faceoff after it (and, as a control, how many times it opened at the ordinary
faceoffs while waiting for the next carrier); goal or not; penshotlive at the faceoff after; both lines before and after.
python snes_penshot_lines_check.py ROM OUT.jsonl TRIES [SEED]"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fights_4on4_check as F  # noqa: E402
import lowload  # noqa: E402

PENSHOT, PSLIVE, PSACTIVE, SHOOTER, GMODE, TMFLAGS = 0x1E9B, 0x1E9D, 0x163A, 0x1E8D, 0x15D4, 0x17DE


class Pad1Home(F.SN):
    """The harness's SNES game with pad 1 kept on the Home team (the boot leaves it there)."""
    def cpu(s):
        pass


def box(m):
    return bool(m.w(TMFLAGS) & 8), bool(m.w(TMFLAGS + 2) & 8)


HELD = {"n": 0}


def nudge(g, f):
    """Pad 1 passes (B, 4 frames) once its own skater has held the puck 4 s (real) with the clock running: left alone with it he can keep it for good (seen on
    the SA-1 original)."""
    m = g.m
    mine = F.s16(m.w(0xAD9)) == F.s16(m.w(0x19EC))
    HELD["n"] = HELD["n"] + 1 if mine and g.run_() else 0
    if HELD["n"] > 240:
        HELD["n"] = -4 if HELD["n"] > 244 else HELD["n"]
        return ["B"]
    return []


def live_pens(g):
    """The penalty buffer without the void ($34) that PenGoalStuff leaves at its head after some goals (a penalty shot goal among them): in the original game it
    stays there to the game's end (every recording looked at, 2026-12-04), and play goes on."""
    return [p for p in g.penbuf() if p[0] != 0x34]


def main(rom, out, tries, seed=1):
    lowload.gentle()
    log = open(out, "a")
    g = Pad1Home(rom, seed, True)
    m = g.m
    s16 = F.s16
    assert m.w(0x19D0) and not m.w(0x19D2), "pad 1 isn't on the Home team alone"
    m.setw(0x344E, 0)          # newperiod: the boot's opening faceoff ran with line changes off, so it was never cleared (puckfaceoff .3); a game set up with them on clears it there
    for n in range(tries):
        for side in ("home", "away"):
            ok, seen, was = False, 0, False
            for f in range(30000):                                          # a carrier of that side in play
                if f % 60 == 0:
                    if g.clock() < 60 and g.run_():
                        g.set_clock(250)
                    if g.gsp() > 1:
                        m.setw(0x1630, 0)
                g.e.run(1, hold=["START"] if not g.run_() and f % 400 > 394 and not any(box(m)) else nudge(g, f))
                now = box(m)[0]
                seen += now and not was
                was = now
                c = s16(m.w(0xAD9))
                if g.run_() and 0 <= c < 24 and (c >= 12) == (side == "away") and g.pos(c // 2) > 0 and f > 300 and not live_pens(g) and not m.w(PENSHOT):
                    ok = True
                    break
            if not ok:
                log.write(json.dumps(dict(rom=Path(rom).name, side=side, note="no carrier")) + "\n")
                continue
            shooter = m.w(0xAD9)
            d = next(k for k in (range(6, 12) if side == "home" else range(0, 6)) if g.pos(k) > 0)
            m.setw(SHOOTER, shooter)
            g.call([d], 0x24)
            m.setw(GMODE, m.w(GMODE) | 8)
            r = dict(rom=Path(rom).name, side=side, lines_before=[g.line(0), g.line(1)], box_before=False, box_during=False, box_after=False, goal=None, boxes_at_other_faceoffs=seen)
            phase, sc0, after_f = "wait", g.score(), None
            score_it, put = n % 2 == 1, None
            r["forced_goal"] = score_it
            for f in range(15000):
                if f % 60 == 0 and g.clock() < 30 and g.run_():
                    g.set_clock(250)
                g.e.run(1, hold=["START"] if f > 600 and f % 400 > 394 and not m.w(PSACTIVE) and not g.run_() and not any(box(m)) and phase != "after"
                        else nudge(g, f) if phase == "wait" else [])
                if phase == "during" and score_it and put is None and f >= r["frames_to_shot"] + 90:
                    put = g.goal(0 if side == "away" else 1, True)
                b = box(m)[0]
                if phase == "wait" and m.w(PENSHOT):
                    phase = "before"
                if phase == "before":
                    r["box_before"] |= b
                    if m.w(PSACTIVE) and m.w(PSLIVE):
                        phase, r["frames_to_shot"] = "during", f
                elif phase == "during":
                    r["box_during"] |= b
                    if not m.w(PENSHOT):
                        phase, after_f = "after", f
                        r["goal"] = g.score() != sc0
                        r["pslive_at_end"] = m.w(PSLIVE)
                elif phase == "after":
                    r["box_after"] |= b
                    if g.run_() and f > after_f + 120:
                        r["lines_after"] = [g.line(0), g.line(1)]
                        r["pslive_after_faceoff"] = m.w(PSLIVE)
                        r["frames_after"] = f - after_f
                        break
            r["phase_reached"] = phase
            log.write(json.dumps(r) + "\n")
            log.flush()
            print(json.dumps(r), flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else 1)
