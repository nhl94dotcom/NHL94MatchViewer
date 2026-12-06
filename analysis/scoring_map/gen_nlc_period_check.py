"""NOSE4Web's NLC on the NHL '94 Genesis (nhl94_nlc.bin F184D092, November 2026): does the first line change box of a
period run out to NLC? (2026-12-05, the question raised by the NHL '95 lines95 builds, where two period-start boxes
kept Sc1.) Game Setup in RAM: line changes On, penalties on, 5-minute periods; pad 1 on the home team, its skaters
and every other the computer's (pflags bit 3 cleared every 10 frames); the clock cut to 60 s once a period is under
way, so period starts come often. Each box: the puck record's line change timers (+$40 home, +$42 visitors: set by
StartFaceoffLineChange to $258 / $168, run down by UpdateFaceoffLineChangeTimer; an opening is the word jumping
there) as it opens, both teams' tmap (+$24) and tmline
(+$16), then tmline and the NLC flag (tmflags $30 bit 5) once play resumes. A stoppage is counted from play to play.
python gen_nlc_period_check.py ROM OUT [FRAMES] [SEED]"""
import json
import sys
from pathlib import Path

import gen_ot_check as G
import lowload
from emu import Emu

HM, TMSIZE = 0xC6CE, 0x364
PERLEN, OPTPEN, OPTLINE, SEED, CONT1, CONT2, GSP, CLOCK = 0xD050, 0xD056, 0xD058, 0xD066, 0xC328, 0xC32A, 0xC466, 0xC468
BASE, SZ = 0xB04A, 0x80
PUCK = BASE + 14 * SZ


def main():
    rom, out = sys.argv[1], Path(sys.argv[2])
    frames = int(sys.argv[3]) if len(sys.argv) > 3 else 60 * 60 * 25
    seed = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    out.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    e = Emu(rom)
    G.to_setup(e, Path(rom).parent)
    e.setw(PERLEN, 0)
    e.setw(OPTPEN, 2)
    e.setw(OPTLINE, 0)
    if not G.into_play(e):
        print("never reached play", flush=True)
        return
    e.setl(SEED, (0x2545F491 * seed) & 0xFFFFFFFF or 1)
    e.setw(CONT1, 1)
    e.setw(CONT2, 0)
    team = lambda t: HM + TMSIZE * t                                    # noqa: E731
    opened, rows, waiting, stoppage, playing_before, still, last = [None, None], [], [], 0, True, 0, None
    timers, prev, since_tick = [e.w(PUCK + 0x40), e.w(PUCK + 0x42)], [0, 0], 99
    for f in range(frames):
        if f % 10 == 0:
            for k in range(12):
                e.setb(BASE + SZ * k + 0x62, e.b(BASE + SZ * k + 0x62) & ~8)
            if f % 3600 == 0:
                lowload.breathe()
        e.run(1)
        c = e.w(CLOCK)
        prev_timers, timers = timers, [e.w(PUCK + 0x40), e.w(PUCK + 0x42)]
        boxes_open = any(o is not None for o in opened)
        since_tick = 0 if c != last else since_tick + 1                  # the clock ticks every 24 frames in play
        playing = since_tick < 40 and not boxes_open
        if playing and not playing_before:
            stoppage += 1
            for row in waiting:                                          # play resumed: the line the box left
                t = row["t"]
                row.update(line_after=e.w(team(t) + 0x16), nlc_after=e.b(team(t) + 0x30) >> 5 & 1)
                rows.append(row)
                print(json.dumps(row), flush=True)
            waiting = []
        playing_before = playing
        still = 0 if c != last else still + 1
        last = c
        if playing and since_tick == 0 and 60 < c < 280:
            e.setw(CLOCK, 60)
        if still and still % 900 == 0:
            G.press(e, "START")
        for t in (0, 1):
            tm = timers[t]
            prev[t] = prev_timers[t]
            top = (0x258, 0x168)[t]                                      # StartFaceoffLineChange: temp1 $258 home, temp2 $168 away
            if opened[t] is None and top - 40 <= tm <= top and not top - 40 <= prev[t] <= top and not playing:
                same = [r for r in rows + waiting if r["stoppage"] == stoppage and r["t"] == t]
                opened[t] = dict(t=t, f=f, stoppage=stoppage, nth=len(same) + 1, gsp=e.w(GSP), clock=c, timer=tm,
                                 other_timer=timers[1 - t], tmap=[e.w(team(0) + 0x24), e.w(team(1) + 0x24)],
                                 line_before=e.w(team(t) + 0x16), nlc_before=e.b(team(t) + 0x30) >> 5 & 1)
                (out / f"box_{f}_{'ha'[t]}.state").write_bytes(bytes(e.serialize()))
            elif opened[t] is not None and (tm == 0 or tm >= 0x8000):
                opened[t]["frames"] = f - opened[t]["f"]
                waiting.append(opened[t])
                opened[t] = None
    (out / "boxes.json").write_text(json.dumps(rows))
    print(f"{len(rows)} boxes", flush=True)


if __name__ == "__main__":
    main()
