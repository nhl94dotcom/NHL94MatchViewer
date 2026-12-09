"""A SNES ROM's game as the bot would see it (2026-12-09, the SNES bot's first step; docs/BOT_PLAN.md item 8): power-on
through the menus with START (snes_ot_goal_check.start's presses, the game's own default setup: one person, Home), then
for 20 game seconds of play (480 frames, gentle): the timestep $0ADB (frames a game step covers), the period and clock,
the pads' teams (cont1team $1C84 ...) and players (c1playernum $19EC ...), and each of the 16 objects' position $0F43,
person flag (pflags $1283 bit $0008), X / Y. Prints which objects ever move (the skaters on the ice) and a summary.

python snes_rom_probe.py ROM OUT"""
import sys
from pathlib import Path

import lowload
import menu_shots as M
from snes_60fps_cvc import CLOCK, CLOCKSTOP, GSP, Mem, CONT1TEAM, C1PLAYER, PFLAGS

TIMESTEP, POSITION, XPOS, YPOS, PERIOD = 0x0ADB, 0x0F43, 0x0D55, 0x0DB7, 0x1630


def main():
    rom, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    e = M.emulator(rom)
    m = Mem(e, rom)
    if m.sa1:
        M.play(e, "w1800 START w240", out)
    else:
        M.play(e, "w1500 START w240 START w240", out)
    M.play(e, "START w240 START w200 w2400", out)
    for _ in range(15):
        c = m.w(CLOCK)
        e.run(240)
        if m.w(CLOCK) != c and m.w(CLOCKSTOP) == 0:
            break
        e.run(4, hold=["START"])
        e.run(60)
    sw = lambda a: (lambda v: v - 0x10000 if v & 0x8000 else v)(m.w(a))
    first = {k: (sw(XPOS + 2 * k), sw(YPOS + 2 * k)) for k in range(16)}
    moved, steps, person = set(), {}, set()
    clock0 = m.w(CLOCK)
    for f in range(480):
        e.run(1)
        steps[m.w(TIMESTEP)] = steps.get(m.w(TIMESTEP), 0) + 1
        for k in range(16):
            if (sw(XPOS + 2 * k), sw(YPOS + 2 * k)) != first[k]:
                moved.add(k)
            if m.w(PFLAGS + 2 * k) & 8:
                person.add(k)
        if f % 4 == 0:
            lowload.breathe()
    print(f"{Path(rom).name}: period {m.w(PERIOD)}, clock {clock0} -> {m.w(CLOCK)} over 480 frames; timestep counts {steps}")
    print("  pads' teams", [m.w(CONT1TEAM + 2 * i) for i in range(5)], "players", [hex(m.w(C1PLAYER + 2 * i)) for i in range(5)])
    print("  objects that moved", sorted(moved), "person-controlled", sorted(person))
    print("  positions", {k: m.w(POSITION + 2 * k) for k in range(16)})
    e.screenshot(str(out / (Path(rom).stem + ".png"))) if hasattr(e, "screenshot") else None


if __name__ == "__main__":
    main()
