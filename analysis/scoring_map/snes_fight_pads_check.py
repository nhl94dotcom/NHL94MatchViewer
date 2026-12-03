"""NOSE4Web's SNES fights: a fighter stays with the pad that has him (2026-12-03, F_givepad $A0:C56A; McMarkis's 6bad7565). Computer games with a multitap in
port 2 and every skater's fighting rating 14 until a fight starts; the moment a few frames before it is kept, then played again on any ROM with people's pads
laid on the skaters (cont1team, c1playernum, playerpad, the person flag), so each arrangement is the same fight:
  tap      pads 1 and 3 Home, 2 and 4 Away; the fighters are pad 3's and pad 4's
  two-home / two-away   pads 1 and 2 both on one team, the fighter there is pad 2's (the other team the computer's)
  one-each pads 1 and 2, one a team, both on other skaters
Through the fight each pad in turn presses punch, punch, grab; logged: who has each fighter, which pad's presses start a move, and play again after it.

python snes_fight_pads_check.py find ROM OUT.pkl [FIGHTS]
python snes_fight_pads_check.py run STATES.pkl ROM ..."""
import pickle
import sys
from collections import Counter, deque
from pathlib import Path

import lowload
import menu_shots
import snes_60fps_cvc as cvc
import snes_momentum_blocks_check as B
from snes_momentum_blocks_check import CLOCK, CLOCKSTOP, FIGHTER, FIGHTING, o
from snes_60fps_cvc import CONT1TEAM, PADSIDE, PLAYERPAD, C1PLAYER, TEAMPADS, PFLAGS

POSITION, SPA, AIP, TAP = 0x0F43, 0x11A3, 0x1163 + 0x00, 0x1A0C
XPOS, YPOS, PUCKC = 0x0D55, 0x0DB7, 0x0AD9


def emulator(rom, _make=menu_shots.emulator):
    e = _make(rom)
    e.lib.retro_set_controller_port_device(1, 0x101)       # Snes9x: a multitap in port 2
    return e


def find(rom, out, want):
    lowload.gentle()
    menu_shots.emulator = emulator
    e, m = B.boot(rom, 0)
    print("multitap seen by the game ($1A0C):", hex(m.w(TAP)))
    ring, got, f = deque(maxlen=12), [], 0
    while len(got) < want and f < 60 * 60 * 25:
        if f % 60 == 0:
            cvc.computer_only(m)
            for k in range(12):
                if m.w(POSITION + o(k)) != 0:
                    m.setw(FIGHTING + o(k), 14)
            lowload.breathe()
        if f % 4 == 0:
            ring.append(e.serialize())
        e.run(1, hold=["START"] if f % 900 < 4 and m.w(CLOCKSTOP) else [])
        f += 1
        on = [k for k in range(12) if m.w(PFLAGS + o(k)) & FIGHTER]
        if len(on) == 2:
            got.append(dict(state=ring[-3], who=on, clock=m.w(CLOCK), stopped=m.w(CLOCKSTOP)))
            print("fight", on, "clock", m.w(CLOCK), "frame", f, flush=True)
            for _ in range(80):
                e.run(60, hold=[])
                if not any(m.w(PFLAGS + o(k)) & FIGHTER for k in range(12)) and not m.w(CLOCKSTOP):
                    break
            ring.clear()
            for _ in range(12):
                e.run(1)
                ring.append(e.serialize())
    pickle.dump(got, open(out, "wb"))
    print(len(got), "fights in", f, "frames")


def lay(m, pads):
    """pads: {pad index 0-3: (team 0 / 1, skater)}"""
    cvc.computer_only(m)
    for p, (team, k) in pads.items():
        m.setw(CONT1TEAM + 2 * p, team + 1)
        m.setw(PADSIDE + 2 * p, 2 * team)
        m.setw(C1PLAYER + 2 * p, o(k))
        m.setw(PLAYERPAD + o(k), 2 * p)
        m.setw(PFLAGS + o(k), m.w(PFLAGS + o(k)) | 8)
    for t in (0, 1):
        m.setw(TEAMPADS + 2 * t, sum(a[0] == t for a in pads.values()))


def who_has(m):
    return {p + 1: (m.w(C1PLAYER + 2 * p) // 2 if m.w(C1PLAYER + 2 * p) < 24 else None) for p in range(4) if m.w(CONT1TEAM + 2 * p)}


def holds(n, b):
    return dict(zip(("hold", "hold2", "hold3", "hold4"), [([b] if i == n and b else []) for i in range(4)]))


def play(e, m, st, name):
    home, away = sorted(st["who"])
    free = lambda t, f: next(k for k in (range(6) if t == 0 else range(6, 12)) if k != f and 0 < m.w(POSITION + o(k)) < 6)
    e.unserialize(st["state"])
    h2, a2 = free(0, home), free(1, away)
    pads = {"tap": {0: (0, h2), 1: (1, a2), 2: (0, home), 3: (1, away)}, "two-home": {0: (0, h2), 1: (0, home)}, "two-away": {0: (1, a2), 1: (1, away)},
            "one-each": {0: (0, h2), 1: (1, a2)}}[name]
    cvc.computer_only(m)                                    # the fight's frame, then the pads laid on 2 frames before it (laid on earlier, the
    f0 = 0                                                  # game itself moves a pad to a mate who gets the puck)
    while sum(bool(m.w(PFLAGS + o(k)) & FIGHTER) for k in range(12)) < 2 and f0 < 120:
        e.run(1)
        f0 += 1
    e.unserialize(st["state"])
    cvc.computer_only(m)
    e.run(max(0, f0 - 3))
    lay(m, pads)
    first = who_has(m)
    start = None
    for f in range(120):
        e.run(1)
        if sum(bool(m.w(PFLAGS + o(k)) & FIGHTER) for k in range(12)) == 2:
            start = f
            break
    if start is None:
        return None
    ids = [k for k in range(12) if m.w(PFLAGS + o(k)) & FIGHTER]
    e.run(2)
    at_start = who_has(m)
    owner = {k: [p for p, j in at_start.items() if j == k] for k in ids}
    back = {k: (m.w(PLAYERPAD + o(k)) // 2 + 1 if m.w(PLAYERPAD + o(k)) < 10 else None) for k in ids}
    kept, until = {k: 0 for k in ids}, {k: 0 for k in ids}
    changes, moves, prev, last = [], Counter(), at_start, {k: m.w(SPA + o(k)) for k in ids}
    f = 0
    while any(m.w(PFLAGS + o(k)) & FIGHTER for k in ids) and f < 4000:
        n = (f // 20) % 4
        b = ("A", "B", "Y")[(f // 80) % 3]
        pressing = f % 20 < 4 and n in pads
        e.run(1, **(holds(n, b) if pressing else {}))
        f += 1
        for k in ids:
            if m.w(PFLAGS + o(k)) & FIGHTER:
                until[k] = f
                kept[k] += m.w(PLAYERPAD + o(k)) == (2 * (back[k] - 1) if back[k] else 0xFFFF)
            s = m.w(SPA + o(k))
            if s != last[k] and s in (0xC032, 0xC076, 0xC0A8) and pressing:
                moves[f"pad {n + 1} {b}: skater {k} {({0xC032: 'grab', 0xC076: 'high', 0xC0A8: 'low'})[s]}"] += 1
            last[k] = s
        w = who_has(m)
        if w != prev and len(changes) < 6:
            changes.append((f, w))
            prev = w
    # play again
    again = None
    for i in range(60):
        c = m.w(CLOCK)
        e.run(60)
        if m.w(CLOCKSTOP) == 0 and m.w(CLOCK) != c:
            again = i
            break
        if i % 6 == 5:
            e.run(4, hold=["START"])
    e.run(60)
    w = who_has(m)
    ok = {}
    for p in pads:                                          # each pad moves its own skater
        s0 = e.serialize()
        k = w[p + 1]
        ends = []
        for d in ("LEFT", "RIGHT"):
            e.unserialize(s0)
            for _ in range(40):
                e.run(1, **holds(p, d))
            ends.append(m.w(XPOS + o(k)) if k is not None else 0)
        e.unserialize(s0)
        sx = [x - 65536 if x > 32767 else x for x in ends]
        ok[p + 1] = sx[1] - sx[0]
    flag = all(k is not None and m.w(PFLAGS + o(k)) & 8 and m.w(PLAYERPAD + o(k)) == 2 * (p - 1) for p, k in w.items())
    e.run(1800)
    return dict(fighters=ids, before=first, at_start=at_start, has=owner, playerpad=back, kept=kept, until=until, frames=f, changes=changes, moves=dict(moves), again=again, after=w, flags_ok=flag, distinct=len(set(w.values())) == len(w),
                right_minus_left=ok, person_flags=sorted(k for k in range(12) if m.w(PFLAGS + o(k)) & 8), clock=m.w(CLOCK))


def run(states, roms):
    lowload.gentle()
    S = pickle.load(open(states, "rb"))
    rom = roms[0]
    e = emulator(rom)
    m = cvc.Mem(e, rom)
    e.run(5)
    print("==", Path(rom).name)
    for name in ("tap", "two-home", "two-away", "one-each"):
        for i, st in enumerate(S):
            r = play(e, m, st, name)
            if r is None:
                print(f" {name} fight {i}: no fight with these pads")
                continue
            h = [f"{k}: pad {r['playerpad'][k] or '-'} (all {r['kept'][k]} of {r['until'][k]} frames)" for k in r["fighters"]]
            good = r["again"] is not None and r["flags_ok"] and r["distinct"] and all(v > 5 for v in r["right_minus_left"].values())
            print(f" {name} fight {i}: pads before {r['before']}, in the fight {r['at_start']}; fighters {h}; moves {r['moves']}; play again, every pad its own skater who answers it: {'yes' if good else ('NO', r['again'], r['after'], r['right_minus_left'])}", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "find":
        find(sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 3)
    else:
        import subprocess
        if len(sys.argv) > 4:
            for r_ in sys.argv[3:]:
                subprocess.run([sys.executable, __file__, "run", sys.argv[2], r_], check=True)
        else:
            run(sys.argv[2], sys.argv[3:])
