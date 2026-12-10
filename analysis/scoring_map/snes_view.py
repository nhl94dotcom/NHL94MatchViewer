"""The SNES game as bot.py sees the Genesis one (2026-12-09, the SNES bot's reader; docs/BOT_PLAN.md item 8). bot.py's
read() turns the Genesis object records into one dict per object (x, y, z, vx, vy, pos, flags, face, left, anim, shp)
and the carrier; read(e) here makes the same from the SNES's word arrays (tools/systems/snes.py names them), so the
system-free parts of the bot (geometry, lanes, who is open) can run on either.

Positions are in the Genesis units already (nets at +-268). Velocities: the SNES keeps XVEL / YVEL per object
($0EC3 / $0EE3) in its own scale; VSCALE turns them into units a frame (bot.py's vx / vy, the Genesis speed / 4096),
measured by `check` against the positions' own change. The SNES game step covers 1-3 frames (timestep $0ADB), so the
bot decides once a step and counts time in game steps (snes_rom_probe.py).

  python snes_view.py check ROM OUT     (a computer game from power-on: velocity scale, carrier, person flags, hands)"""
import sys
from pathlib import Path

XPOS, YPOS, XVEL, YVEL = 0x0D55, 0x0DB7, 0x0EC3, 0x0EE3
FRAME, ATTR, POSITION, FACING, ANIM, FLAGS = 0x0D97, 0x0E03, 0x0F43, 0x1163, 0x11A3, 0x1283
SHOTSPD = 0x1363                     # working Shot Power (word array, setplayer)
PUCK, PUCKZ, PUCKC = 14, 0x0DF9, 0x0AD9   # puckc: the carrier's object x 2, negative loose ($0AE7 is PadControlObj, not the carrier)
TIMESTEP = 0x0ADB
VSCALE = 1 / 4096                    # XVEL units -> units a frame: the Genesis scale (check: 1/2014 on a 2-frame step)


def sw(e, a):
    v = e.w(a)
    return v - 0x10000 if v & 0x8000 else v


def read(e):
    """{object: dict as bot.py's read()} for 0-11 and the puck (14), and the carrier (0-11) or None."""
    P = {}
    for k in list(range(12)) + [PUCK]:
        i = 2 * k
        P[k] = dict(x=sw(e, XPOS + i), y=sw(e, YPOS + i), z=sw(e, PUCKZ) if k == PUCK else 0,
                    vx=sw(e, XVEL + i) * VSCALE, vy=sw(e, YVEL + i) * VSCALE,
                    pos=e.w(POSITION + i) & 0xFF, flags=e.w(FLAGS + i) & 0xFF, face=e.w(FACING + i) & 7,
                    left=0 if e.w(ATTR + i) & 0x0800 else 1, anim=e.w(ANIM + i), shp=e.w(SHOTSPD + i) & 0xFF)
    c = e.w(PUCKC)
    return P, (c // 2 if c < 24 else None)


def check(rom, out):
    import lowload
    import menu_shots as M
    from snes_60fps_cvc import CLOCK, CLOCKSTOP, Mem, computer_only
    out.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    e = M.emulator(rom)
    m = Mem(e, rom)
    M.play(e, "w1800 START w240" if m.sa1 else "w1500 START w240 START w240", out)
    M.play(e, "START w240 START w200 w2400", out)
    for _ in range(15):
        c = m.w(CLOCK)
        e.run(240)
        if m.w(CLOCK) != c and m.w(CLOCKSTOP) == 0:
            break
        e.run(4, hold=["START"])
        e.run(60)
    computer_only(m)
    ratio, carriers, persons, hands, steps = [], {}, set(), {}, 0
    last = None
    for f in range(3000):
        e.run(1)
        ts = m.w(TIMESTEP)
        P, c = read(m)
        carriers[c] = carriers.get(c, 0) + 1
        for k in range(12):
            if P[k]["flags"] & 8:
                persons.add(k)
            hands.setdefault(k, P[k]["left"])
        if last is not None:
            for k in range(12):
                dx, dy = P[k]["x"] - last[k]["x"], P[k]["y"] - last[k]["y"]
                raw = (sw(m, XVEL + 2 * k), sw(m, YVEL + 2 * k))
                if abs(raw[0]) > 300 and dx:           # moving: units this frame per raw velocity unit
                    ratio.append(dx / raw[0])
                if abs(raw[1]) > 300 and dy:
                    ratio.append(dy / raw[1])
        last = P
        steps += 1
        if f % 4 == 0:
            lowload.breathe()
    import statistics
    print(f"{Path(rom).name}: {steps} frames")
    print(f"  position change per frame / raw velocity: median {statistics.median(ratio):.6f} (1/{1 / statistics.median(ratio):.0f}), "
          f"quartiles {statistics.quantiles(ratio, n=4)}, {len(ratio)} samples")
    print("  carrier counts", dict(sorted(carriers.items(), key=lambda kv: (kv[0] is None, kv[0] or 0))))
    print("  person-flagged objects (computer only: expect none)", sorted(persons))
    print("  left-handed by the attribute bit (1 left)", hands)


if __name__ == "__main__":
    if sys.argv[1] == "check":
        check(sys.argv[2], Path(sys.argv[3]))
