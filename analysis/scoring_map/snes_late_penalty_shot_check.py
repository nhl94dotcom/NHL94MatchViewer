"""A penalty shot called in a period's last seconds (the SNES game, 2026-12-03: a site's game, NJ-VAN P3, had one "ended" before it began and a faceoff win counted
for nothing). The foul is delayed while the fouled team keeps the puck; at the horn the shot waits for the next period; PeriodOver resets BA_Sktr_SCnum ($1E8D, the
shooter) but not penshot ($1E9B), so the shot is set up with nobody given the puck, and the first man to take it ends it (puckglue, EndPenaltyShot).

Computer games; a moment with a skater carrying: the foul written as the game does (the shooter in $1E8D, $24 for a defender in the penalty buffer), with the clock at
LATE seconds (the horn comes first when the team keeps the puck) or at 100 (the control). Logged: the period the shot came in, the shooter and who had the puck as it
began, how many frames it lasted, the faceoff wins and penalty shots the game counted.
python snes_late_penalty_shot_check.py ROM OUT.jsonl TRIES"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fights_4on4_check as F  # noqa: E402
import lowload  # noqa: E402


def main(rom, out, tries):
    lowload.gentle()
    log = open(out, "a")
    g = F.SN(rom, 5, False)
    m = g.m
    s16 = F.s16
    for n in range(tries):
        for late in (True, False):
            ok = False
            for f in range(20000):                                          # a skater carrying in play
                if f % 60 == 0:
                    g.cpu()
                    if g.clock() < 60 and g.run_():
                        g.set_clock(250)
                    if g.gsp() > 1:
                        m.setw(0x1630, 0)
                g.e.run(1, hold=["START"] if not g.run_() and f % 400 > 394 else [])
                c = s16(m.w(0xAD9))
                if g.run_() and 0 <= c < 24 and g.pos(c // 2) > 0 and f > 300 and not g.penbuf():
                    ok = True
                    break
            if not ok:
                continue
            shooter, t = m.w(0xAD9), m.w(0xAD9) >= 12
            d = next(k for k in (range(0, 6) if t else range(6, 12)) if g.pos(k) > 0)
            g.set_clock(1 if late else 100)
            m.setw(0x1E8D, shooter)
            g.call([d], 0x24)
            m.setw(0x15D4, m.w(0x15D4) | 8)
            gsp0, r = g.gsp(), None
            count = lambda: [m.w(0x1792), m.w(0x1794)]
            seen = begun = None
            fo0 = count()
            for f in range(9000):
                if f % 60 == 0:
                    g.cpu()
                g.e.run(1, hold=["START"] if f > 600 and f % 400 > 394 and m.w(0x163A) == 0 else [])
                if begun is None and m.w(0x1E9B):
                    seen = seen or f
                    if m.w(0x163A):
                        begun, gsp1, clock1, sc, car, fo0 = f, g.gsp(), g.clock(), m.w(0x1E8D), m.w(0xAD9), count()
                if begun is not None and m.w(0x1E9B) == 0:
                    r = dict(frames=f - begun)
                    g.e.run(5)
                    break
            row = dict(rom=Path(rom).stem, n=n, late=late, gsp=gsp0, shooter=shooter)
            row.update(note="no penalty shot") if r is None else row.update(r, shot_period=gsp1, clock=clock1, shooter_at_start=sc, puck_at_start=car, faceoffs=[b - a for a, b in zip(fo0, count())])
            log.write(json.dumps(row) + "\n")
            log.flush()
            print(row, flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]))
