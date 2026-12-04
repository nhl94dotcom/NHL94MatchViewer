"""The B-check part of snes_fight_options_check.py (2026-12-03): a person's B-check from behind with penalties off and on, the same placed moments on every ROM.
Bcheck (checkcheck: the checker in the sweep check animation touches a man, who is in front of him) with penalties off rolls random(16 + the person's Checking - the other's
Agility) and does nothing under 12; NOSE4Web's change skips the roll, so he trips as with penalties on.

A computer game on the first ROM gives the moments: a Home skater without the puck, unlocked, is put 10 units behind a Visitor skater without the puck, facing his way, a little faster, and given
the sweep check, with pad 1 his. From the same state: penalties off / on; Checking and Agility (0, 15: the roll can't succeed), (8, 8), (15, 0); the checker a person or the computer
(no roll for him: the same everywhere); a control with no sweep check. Each ROM loads the first one's states (same code but for the changed bytes).
Tripped: the Visitor skater is locked in an animation he wasn't in within 12 frames. With penalties on the whole work RAM is also compared with the first ROM's 120 frames on.

python snes_fight_options_check.py bchecks OUT.jsonl MOMENTS ROM ROM ...   (one family: 1 MB, 2 MB or SA-1)"""
import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

import fights_4on4_check as F
import lowload
from snes_60fps_cvc import CLOCK, CLOCKSTOP

X, Y, VX, VY, FACE, SPA, NUM, CNT, AIP, LOCK = 0x0D55, 0x0DB7, 0x0EC3, 0x0EE3, 0x1163, 0x11A3, 0x11C3, 0x11E3, 0x1543, 0x14E3
PFLAGS, PUCKC, AGR, LEG, PAD = 0x1283, 0x0AD9, 0x1483, 0x12E3, 0x19D4
DIST = 10
D8 = [(0, 1), (.7, .7), (1, 0), (.7, -.7), (0, -1), (-.7, -.7), (-1, 0), (-.7, .7)]


def sweep_word(rom):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    from systems import snes_layout
    d = Path(rom).read_bytes()
    d = d[512:] if len(d) % 0x8000 == 512 else d
    return snes_layout.layout(d).rom_spa(0xF208)


def play(g, st, k, j, pen, rates, person, sweep, word):
    m, e = g.m, g.e
    e.unserialize(st)
    m.setw(g.T.OPTPEN, pen)
    f = m.w(FACE + 2 * j) & 7
    dx, dy = D8[f]
    for a, v in ((X, round(m.w(X + 2 * j) - DIST * dx)), (Y, round(m.w(Y + 2 * j) - DIST * dy)), (VX, round(F.s16(m.w(VX + 2 * j)) + 3000 * dx)), (VY, round(F.s16(m.w(VY + 2 * j)) + 3000 * dy)), (FACE, f), (AGR, rates[0])):
        m.setw(a + 2 * k, v & 0xFFFF)
    m.setw(LEG + 2 * j, rates[1])
    if person:
        m.setw(0x1C84, 1); m.setw(0x19D0, 1); m.setw(0x19F6, 0); m.setw(0x19EC, 2 * k); m.setw(PAD + 2 * k, 0)
        m.setw(PFLAGS + 2 * k, m.w(PFLAGS + 2 * k) | 8)
    if sweep:
        m.setw(SPA + 2 * k, word); m.setw(NUM + 2 * k, 0); m.setw(CNT + 2 * k, 0xFFFF); m.setw(AIP + 2 * k, word); m.setw(LOCK + 2 * k, 1)
    s0, fell = m.w(SPA + 2 * j), None
    pens = []
    for q in range(120 if pen else 12):
        e.run(1)
        if fell is None and q < 12 and m.w(LOCK + 2 * j) and m.w(SPA + 2 * j) != s0:
            fell = q + 1
        for x in g.penbuf():
            if x not in pens:
                pens.append(x)
    ram = bytes(e.ram[:0x20000]) if not m.sa1 else bytes(m.bw)
    return dict(fell=fell, spa=m.w(SPA + 2 * j), pens=pens, ram=hashlib.md5(ram).hexdigest() if pen else None)


def main(out, n, roms):
    lowload.gentle()
    g = F.SN(roms[0], 5, False)
    rng, states, f = random.Random(1), [], 0
    while len(states) < n and f < 60 * 60 * 20:
        if f % 60 == 0:
            g.cpu()
        if g.m.w(CLOCK) < 30 and g.m.w(CLOCKSTOP) == 0:
            g.m.setw(CLOCK, 250)
        g.e.run(1)
        f += 1
        if f % 90 or not g.run_():
            continue
        ok = lambda k: g.pos(k) > 0 and not g.m.w(LOCK + 2 * k) and g.m.w(PUCKC) != 2 * k and abs(F.s16(g.m.w(X + 2 * k))) < 90 and abs(F.s16(g.m.w(Y + 2 * k))) < 220
        H, V = [k for k in range(6) if ok(k)], [k for k in range(6, 12) if ok(k)]
        if H and V:
            states.append((bytes(g.e.serialize()), rng.choice(H), rng.choice(V)))
    ref = {}
    log = open(out, "a")
    for r in roms:
        if r != roms[0]:
            g = F.SN(r, 5, False)
        word, t = sweep_word(r), defaultdict(Counter)
        for i, (st, k, j) in enumerate(states):
            if i % 10 == 0:
                lowload.breathe()
            for pen in (0, 2):
                for rates in ((0, 15), (8, 8), (15, 0)):
                    for person, sweep in ((1, 1), (0, 1), (1, 0)):
                        x = play(g, st, k, j, pen, rates, person, sweep, word)
                        key = (i, pen, rates, person, sweep)
                        ref.setdefault(key, x)
                        x.update(rom=Path(r).stem, key=key, same=x["ram"] == ref[key]["ram"], samefall=x["fell"] == ref[key]["fell"])
                        log.write(json.dumps(x) + "\n")
                        lab = ("penalties on " if pen else "penalties off", "person" if person and sweep else "computer" if sweep else "no check", rates)
                        t[lab]["n"] += 1
                        t[lab]["tripped"] += x["fell"] is not None
                        t[lab]["called"] += bool(x["pens"])
                        t[lab]["as the first ROM"] += x["same"] if pen else x["samefall"]
        print(f"\n{Path(r).name}: sweep check {word:04X}, {len(states)} moments")
        for lab in sorted(t, key=str):
            print("  ", *lab, dict(t[lab]), flush=True)
