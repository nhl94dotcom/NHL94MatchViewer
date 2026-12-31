"""The SNES team banners' names (TeamPlaceNames, file $E1649: a pointer a team, then the texts), every team on every screen that shows them
(NOSE4Web's 1987-88 ROM with "Minnesota" for "Dallas", 2026-12-31). The control is the same ROM with the original's names block put back, so the two
play the same frames and only a changed name may differ.

  play ROM OUT TEAM ...   each team at home against the team 9 on (so each is home once and visitor once), picked by the pad: OUT/TT_<screen>.png of
                       Game Setup, of the screen after every START (Player Select, the matchup ...) and of the pause's side-on screen in play
  bracket ROM OUT N    New Playoffs, the draw's screen after N different waits: OUT/b_NN.png and the 16 teams
  report CONTROL_OUT BUILD_OUT   each picture that differs: how many pixels, where
python snes_banner_names_check.py ..."""
import json
import sys
from pathlib import Path

import lowload
from snes_score_logo_check import CLOCK, Check

HOME, VIS, MODE = 0x34BE, 0x34C0, 0x34BC


def setup(rom, out):
    c = Check(str(rom), out)
    c.e.run(1500)
    for _ in range(2):
        tap(c.e, "START", 240)
    return c, c.e


def tap(e, b, wait):
    e.run(4, hold=[b])
    e.run(wait)


def until(e, addr, want, b="RIGHT"):
    for _ in range(45):
        if e.w(addr) == want:
            return True
        tap(e, b, 26)
    return False


def play(rom, out, teams):
    c, e = setup(rom, out)
    base, log = e.serialize(), []
    for t in teams:
        e.unserialize(base)
        v = (t + 9) % 28
        shot = lambda n: e.screenshot(out / f"{t:02d}_{n}.png")
        tap(e, "DOWN", 26)
        ok = until(e, HOME, t)
        tap(e, "DOWN", 26)
        ok &= until(e, VIS, v)
        e.run(120)
        shot("1setup")
        for k in range(16):                                   # a picture after every START: Player Select, the matchup, the side-on screen
            clock = e.w(CLOCK)
            tap(e, "START", 260)
            if not c.state()["hor"] and e.w(CLOCK) != clock and e.w(CLOCK) < 600:
                break
            shot(f"2start{k:02d}")
        for _ in range(6):
            tap(e, "START", 150)
            if c.state()["hor"] and c.state()["paused"]:
                break
        shot("5pause")
        log.append(dict(home=t, vis=v, picked=ok, **c.state()))
        print(log[-1], flush=True)
        lowload.breathe()


def bracket(rom, out, n):
    c, e = setup(rom, out)
    base = e.serialize()
    for k in range(n):
        e.unserialize(base)
        e.run(1 + 13 * k)
        until(e, MODE, 2)
        for i in range(5):
            tap(e, "START", 300)
            e.screenshot(out / f"b_{k:02d}_{i}.png")
        lowload.breathe()


def report(a, b):
    from PIL import Image, ImageChops
    a, b, same = Path(a), Path(b), 0
    for p in sorted(a.glob("*_*.png")):
        x, y = Image.open(p).convert("RGB"), Image.open(b / p.name).convert("RGB")
        d = ImageChops.difference(x, y).convert("L").point(lambda q: 255 if q else 0)
        if d.getbbox():
            print(p.stem, d.histogram()[255], "pixels", d.getbbox())
        else:
            same += 1
    print(same, "pictures the same;", len(list(a.glob("*_*.png"))), "and", len(list(b.glob("*_*.png"))), "in all")


def main():
    mode, a = sys.argv[1], sys.argv[2:]
    if mode == "report":
        return report(*a)
    out = Path(a[1])
    out.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    if mode == "play":
        play(a[0], out, [int(x) for x in a[2:]])
    else:
        bracket(a[0], out, int(a[2]))


if __name__ == "__main__":
    main()
