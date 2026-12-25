"""The screens of a finished release ROM, photographed for a look (both systems; the ROM bot's Christmas release, 2026-12-25): the pause list and each of its pages
from play, then the 3rd period ended with a goal between the teams: the stars, the menu after the game and each of its pages. tie: the 3rd ended
level, overtime ended level, and the shootout, pad 1 shooting now and then.

python release_screens.py ROM OUT_FOLDER pause|end|tie [GAME]      the sheets land in OUT_FOLDER (Genesis: a copy by rom_bot_patch.py probe, its .sym beside it)"""
import sys
from pathlib import Path

import lowload


class Genesis:
    size, period, clock, goals = (320, 224), 0xC466, 0xC468, (0xC6DA, 0xCA3E)

    def __init__(self, rom, out, game):
        import rom_bot_check as K
        self.e, _ = K.begin(rom, game, out / "setup", 1)
        self.w, self.setw, self.back = self.e.w, self.e.setw, "START"


class Snes:
    size, period, clock, goals = (256, 224), None, None, (0x178E, 0x1790)

    def __init__(self, rom, out, game):
        import snes_bot_run as R
        import snes_rom_bot_check as K
        self.e, m = K.begin(rom, game)
        self.period, self.clock, self.w, self.setw, self.back = R.GSP, R.CLOCK, m.w, m.setw, "START"


def main(rom, out, part, game="7"):
    from PIL import Image
    lowload.gentle()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    g = (Genesis if rom.endswith(".bin") else Snes)(rom, out, int(game))
    e, shots = g.e, []

    def press(b, wait=40):
        e.run(4, hold=[b])
        e.run(wait)

    def shot():
        p = out / "_one.png"
        e.screenshot(p)
        shots.append(Image.open(p).convert("RGB").resize(g.size))

    def pages(items):
        """Each item of the list on the screen opened from the state, two looks at it (a second one scrolled down)."""
        st = e.serialize()
        for k in range(items):
            e.unserialize(st)
            for _ in range(k):
                press("DOWN", 16)
            shot()
            press("A" if g.size[0] == 256 else "C", 150)
            shot()
            for _ in range(12):
                press("DOWN", 10)
            e.run(60)
            shot()
            press(g.back, 120)
            shot()
        e.unserialize(st)

    def sheet(name, wide=8):
        w, h = g.size
        s = Image.new("RGB", (w * wide, h * -(-len(shots) // wide)))
        for i, x in enumerate(shots):
            s.paste(x, (w * (i % wide), h * (i // wide)))
        s.save(out / f"{name}.png")
        shots.clear()

    e.run(2400)
    if part == "pause":
        press("START", 120)
        pages(18)
        sheet("pause")
        press("START", 300)
        shot()
        sheet("after_pause")
    elif part == "tie":
        g.setw(g.goals[0], 1), g.setw(g.goals[1], 1)
        g.setw(g.period, 2)
        g.setw(g.clock, 6)
        last, still = None, 0
        for k in range(1, 1600):                     # 10 frames each; START at a menu, C or B (a shot) now and then when nothing else moves
            c = (g.w(g.period), g.w(g.clock))
            still, last = (still + 1 if c == last else 0), c
            if c[0] == 3 and c[1] > 20:
                g.setw(g.clock, 6)
                g.setw(g.goals[0], 1), g.setw(g.goals[1], 1)
            b = "START" if still and still % 60 == 40 else ("C" if g.size[0] == 320 else "A") if still > 200 and still % 37 == 0 else "UP"
            e.run(6, hold=[b] if still else [])
            e.run(4)
            if k % 20 == 0:
                shot()
        sheet("tie", 10)
    else:
        g.setw(g.period, 2)
        g.setw(g.goals[0], g.w(g.goals[0]) + 1)
        g.setw(g.clock, 6)
        for k in range(16):                          # to the end and the screens that come by themselves
            e.run(150)
            shot()
        sheet("end")
        press("START", 300)                          # the QR code's screen goes: the menu after the game
        shot()
        sheet("menu")
        pages(16)
        sheet("end_pages")
    print("done", rom[-20:], part, "period", g.w(g.period), "clock", g.w(g.clock), flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
