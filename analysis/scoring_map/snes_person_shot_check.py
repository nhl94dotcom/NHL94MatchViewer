"""A person's shot with the puck knocked loose for an instant in the wind-up (NOSE4Web's SNES shot fix, played on any build: 2026-12-03 on the World Cup ROM).
Pad 1 (the Home team, as the menus leave it) chases the puck until his skater carries it; from each such moment the same wind-up (A held) twice: left alone, and
with the puck made loose (puckc $FFFF) at a frame of the wind-up, so that he gathers it back through the ordinary pickup; then A let go. Fired: the puck goes loose with the
shooter's nopuck at 16 (doshot). In the original the gather clears the shot flag and letting go does nothing.

python snes_person_shot_check.py ROM OUT.jsonl MOMENTS [SEED]"""
import json
import random
import sys
from collections import Counter
from pathlib import Path

import lowload
import snes_b_nothing_trace as B
from snes_onetimer_hold_trace import layout_of

NOPUCK, SPANUM = 0x1203, 0x11C3


def main():
    rom, out, n = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3])
    seed = int(sys.argv[4]) if len(sys.argv) > 4 else 3
    import menu_shots as M
    from snes_60fps_cvc import CLOCK, CLOCKSTOP, SEED, Mem
    lowload.gentle()
    e = M.emulator(rom)
    m = Mem(e, rom)
    tmp = out.parent / "_boot"
    tmp.mkdir(exist_ok=True)
    M.play(e, "w1853 START w240" if m.sa1 else "w1553 START w240 START w240 DOWN*3 RIGHT*2 DOWN RIGHT*2 w30", tmp)
    M.play(e, "START w240 START w200 w2400", tmp)
    for _ in range(12):
        c = m.w(CLOCK)
        e.run(240)
        if m.w(CLOCK) != c and m.w(CLOCKSTOP) == 0:
            break
        e.run(4, hold=["START"])
        e.run(60)
    m.setw(SEED, (0x9E37 * (seed + 1)) & 0xFFFF or 1)
    m.setw(SEED + 2, (0x7F4A * (seed + 3)) & 0xFFFF or 1)
    B.SPA_BACK = layout_of(rom)[1]
    back = B.SPA_BACK
    rng, st = random.Random(seed), {}
    shots = lambda k: 0xED4A <= back(m.w(B.SPA + 2 * k)) < 0xEF6E

    def windup(at, knock, release):
        e.unserialize(at)
        k = m.w(B.C1) // 2
        begun, knocked, fired, gathered, spa = None, False, None, None, None
        for f in range(150):
            hold = ["A"] if begun is None and f < 8 or begun is not None and f - begun < release else []
            e.run(1, hold=hold)
            pc = m.w(B.PUCKC)
            if begun is None and shots(k):
                begun = f
            if begun is None and f > 12:
                return dict(result="no wind-up")
            if knock is not None and begun is not None and f - begun == knock and pc == 2 * k:
                m.setw(B.PUCKC, 0xFFFF)
                knocked = True
                continue
            if knocked and gathered is None:
                gathered = f - begun if pc == 2 * k else gathered
            if m.w(NOPUCK + 2 * k) == 16 and pc == 0xFFFF or m.w(NOPUCK + 2 * k) >= 14 and pc == 0xFFFF and f - (begun or 0) > 2 and fired is None and not knocked:
                return dict(result="fired", after=f - begun, gathered=gathered)
            if knocked and gathered is not None and pc == 0xFFFF and m.w(NOPUCK + 2 * k) >= 13:
                return dict(result="fired", after=f - begun, gathered=gathered)
            if begun is not None and not shots(k) and f - begun > release + 2:
                return dict(result="kept, no shot" if pc == 2 * k else "lost", after=f - begun, gathered=gathered)
        return dict(result="still swinging" if shots(k) else "kept, no shot" if pc == 2 * k else "lost", gathered=gathered)
    total, got, f, carried, last = {True: Counter(), False: Counter()}, 0, 0, 0, -999
    while got < n and f < 60 * 60 * 40:
        if f % 1800 == 0:
            lowload.breathe()
        if m.w(CLOCK) < 30 and m.w(CLOCKSTOP) == 0:
            m.setw(CLOCK, 250)
        s = B.snapshot(e)
        idle = e.w(CLOCKSTOP)
        e.run(1, hold=[] if idle or s["c1"] >= 12 else B.defend_input(e, s, rng, st) if s["puckc"] != 2 * s["c1"] else [])
        f += 1
        k = s["c1"]
        carried = carried + 1 if k < 6 and s["puckc"] == 2 * k and s["obj"][k]["pos"] > 0 and not s["obj"][k]["lock"] and not idle else 0
        if carried >= 12 and f - last > 200:
            at = bytes(e.serialize())
            knock, release = 2 + got % 6, 14 + got % 3 * 2
            for kn in (None, knock):
                r = windup(at, kn, release)
                r.update(rom=Path(rom).name, moment=got, knock=kn, release=release)
                total[kn is not None][r["result"]] += 1
                with open(out, "a") as fh:
                    fh.write(json.dumps(r) + "\n")
            e.unserialize(at)
            got, last = got + 1, f
    print(Path(rom).name, "moments", got, "left alone", dict(total[False]), "puck loose for an instant", dict(total[True]))


if __name__ == "__main__":
    main()
