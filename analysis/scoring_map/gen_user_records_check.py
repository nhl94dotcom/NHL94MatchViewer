"""NOSE4Web's User Records fix (Genesis, 2026-12-29): a game that finds no save memory ($D458 negative) keeps User Records Off, so its name entry
screen can't print junk as names. Copies of the ROMs whose header asks for no save memory (as gen_nosave_check.py's); every press by the pad.

  on ROM OUT                    down to Penalties, Up to User Records, turned On (Right, Left, Right with START 1-8 frames behind it, both at once),
                                START: does the name entry screen come up (its own vblank handler), pictures
  menu ROM OUT                  every line by Right and Left, going down and up again, in every Play Mode, and Players to Demo and back: the options
                                and the picture after each press
  menus OUT_A OUT_B             the two compared: only User Records may differ
  records ROM OUT               with save memory: User Records on, a name entered, a game played out (cut short): the save memory after it and after
                                a power-off, name log and records
  saves OUT_A OUT_B             the two compared byte by byte
python gen_user_records_check.py ..."""
import ctypes as C
import hashlib
import json
import random
import sys
from pathlib import Path

import gen_ot_check as G
import gen_playoff_totals_check as P
import lowload
from emu import Emu
from goal_frames import grab

VALID, OPTS, USER, NAMES = 0xD458, range(0xD048, 0xD05A, 2), 0xD054, 0xFB018
NAME = ("play mode", "players", "team 1", "team 2", "period length", "goalies", "User Records", "penalties", "line changes")


def handler(e):
    """The name entry screen's vblank handler and where the game keeps the one in use, from the routine's own code."""
    r = e._rom
    i = next(i for i in range(NAMES, NAMES + 40, 2) if r[i:i + 2] == b"\x21\xfc")
    return int.from_bytes(r[i + 2:i + 6], "big"), int.from_bytes(r[i + 6:i + 8], "big")


def press(e, b, wait=26):
    e.run(4, hold=[b] if isinstance(b, str) else b)
    e.run(wait)


def picture(e):
    e.want_frame = True
    e.run(1)
    e.want_frame = False
    return grab(e)


def setup(rom, out):
    e = Emu(rom)
    G.to_setup(e, out)
    print(f"save memory found: {e.sw(VALID) >= 0} (${e.w(VALID):04X}); User Records {'On' if e.w(USER) == 0 else 'Off'}", flush=True)
    return e


def to_penalties(e):
    """Six lines down: User Records is passed over without save memory. (No other option touched: Players on Demo puts User Records Off by itself.)"""
    for _ in range(6):
        press(e, "DOWN")
    a = [e.w(x) for x in OPTS]
    assert a[1] == 1, "Players is not One - Home"
    press(e, "RIGHT")
    b = [e.w(x) for x in OPTS]
    press(e, "LEFT")
    assert [k for k in range(9) if a[k] != b[k]] == [7], (a, b)
    return 6


def on(rom, out):
    e = setup(rom, out)
    vb, at = handler(e)
    n = to_penalties(e)
    picture(e).save(out / "penalties.png")
    press(e, "UP")
    picture(e).save(out / "user_records.png")
    base = e.serialize()
    for name, keys, gap in [("right", ["RIGHT"], 26), ("left", ["LEFT"], 26)] + [(f"right_start{g}", ["RIGHT"], g) for g in (1, 2, 4, 8)] + [("both", ["RIGHT", "START"], 1)]:
        e.unserialize(base)
        e.run(4, hold=keys)
        e.run(gap)
        v = e.w(USER)
        if gap == 26:
            picture(e).save(out / f"{name}_set.png")
        e.run(4, hold=["START"])
        shown, k = 0, 0
        for k in range(900):
            e.run(1)
            shown += int.from_bytes(bytes(e.b(at + j) for j in range(4)), "big") == vb
            if shown == 150:
                picture(e).save(out / f"{name}_names.png")
                break
        picture(e).save(out / f"{name}_after.png")
        print(f"  {name:14s} {n} lines down, Up: User Records {'ON' if v == 0 else 'Off'} | name entry screen {'CAME UP' if shown else 'never came up'} | screen {e.b(0xFFF7)}", flush=True)


def menu(rom, out):
    e = setup(rom, out)
    log = []

    def note(what):
        img = picture(e)
        log.append([what, [e.w(x) for x in OPTS], hashlib.md5(img.tobytes()).hexdigest()])

    def go(b, what):
        e.setl(0xD066, 0x12345679)                               # the playoffs' random draw: the same on both ROMs
        press(e, b)
        note(what + " " + b)
    note("start")

    def lines(what):
        for i in range(10):
            for b in ("RIGHT", "RIGHT", "LEFT", "LEFT", "LEFT", "RIGHT") if i else ():
                go(b, f"{what}, line {i}")
            go("DOWN", f"{what}, line {i}")
        for i in range(10):
            go("RIGHT", f"{what}, going up {i}") if i < 6 else None
            go("LEFT", f"{what}, going up {i}") if i < 6 else None
            go("UP", f"{what}, going up {i}")
        for _ in range(8):
            go("UP", f"{what}, to the top")
    def seek(i, want, b, what):
        """From the top line (Players: one down) until the option is what it should be."""
        for _ in range(14):
            press(e, "UP")
        if i:
            press(e, "DOWN")
        for _ in range(14):
            if e.w(OPTS[i]) == want:
                return
            go(b, what)
        raise SystemExit(f"{what}: never {want}")
    for m in range(6):                                           # Play Mode's every value and round to the first again
        lines(f"mode {e.w(OPTS[0])}")
        go("RIGHT", "Play Mode")
        lowload.breathe()
    seek(0, 4, "LEFT", "Play Mode to Shootout")
    go("RIGHT", "Play Mode, Shootout and on")
    go("LEFT", "Play Mode, back into Shootout")
    go("LEFT", "Play Mode, out the other way")
    lines("after Shootout")
    seek(0, 0, "RIGHT", "Play Mode to Regular Season")
    go("DOWN", "to Players")
    for b in ("RIGHT", "LEFT"):
        for _ in range(9):
            go(b, f"Players {e.w(OPTS[1])}")
    seek(1, 0, "LEFT", "Players to Demo")
    lines("Demo")
    seek(1, 1, "RIGHT", "Players, out of Demo")
    lines("after Demo")
    picture(e).save(out / "end.png")
    (out / "menu.json").write_text(json.dumps(log))
    print(f"{len(log)} presses; User Records On after {sum(r[1][6] == 0 for r in log)}; seen " +
          "; ".join(f"{NAME[i]} {sorted(set(r[1][i] for r in log))}" for i in (0, 1, 4, 5, 6, 7, 8)))


def menus(a, b):
    A, B = [json.loads((Path(p) / "menu.json").read_text()) for p in (a, b)]
    bad = [(x[0], NAME[i], x[1][i], y[1][i]) for x, y in zip(A, B) for i in range(9) if i != 6 and x[1][i] != y[1][i]]
    user = [(x[0], x[1][6], y[1][6]) for x, y in zip(A, B) if x[1][6] != y[1][6]]
    pics = [x[0] for x, y in zip(A, B) if x[1] == y[1] and x[2] != y[2]]
    print(f"{a} | {b}: {len(A)} / {len(B)} presses; other options different after {len(bad)}, User Records after {len(user)}, pictures with the same options different {len(pics)}")
    for z in (bad, user, pics):
        print("   ", z[:6])


def records(rom, out):
    e = setup(rom, out)
    vb, at = handler(e)
    press(e, "DOWN")
    for _ in range(9):                                           # one person, at home
        if e.w(OPTS[1]) == 1:
            break
        press(e, "RIGHT")
    print("players", e.w(OPTS[1]))
    for _ in range(9):
        a = e.w(USER)
        press(e, "DOWN")
        press(e, "RIGHT")
        if e.w(USER) != a:
            break
        press(e, "LEFT")
    print("User Records", "On" if e.w(USER) == 0 else "Off")
    picture(e).save(out / "on.png")
    s0 = P.save(e)
    press(e, "START", 200)
    up = int.from_bytes(bytes(e.b(at + j) for j in range(4)), "big") == vb
    picture(e).save(out / "names.png")
    for b, w in (("B", 60), ("RIGHT", 40), ("C", 40), ("RIGHT", 40), ("C", 40), ("START", 120)):
        press(e, b, w)
    picture(e).save(out / "named.png")
    print("name entry screen", "came up" if up else "NEVER CAME UP", flush=True)
    if not P.in_play(e):
        raise SystemExit("never reached play")
    s1 = P.save(e)
    _, ok = P.end_game(e, random.Random(7), win=True, inject=False)
    e.run(900)
    for _ in range(40):
        if e.b(0xFFF7) == 15:
            break
        press(e, "START", 200)
    s2 = P.save(e)
    picture(e).save(out / "after.png")
    e.lib.retro_reset()
    G.to_setup(e, out)
    s3 = P.save(e)
    for n, s in (("before", s0), ("named", s1), ("after", s2), ("reset", s3)):
        (out / f"{n}.sav").write_bytes(bytes(s))
    ch = [i for i in range(len(s0)) if s0[i] != s2[i]]
    print(f"game over {ok}, score {e.w(0xC6DA)}-{e.w(0xCA3E)}; bytes changed by the name {sum(a != b for a, b in zip(s0, s1))}, by it all {len(ch)}"
          f" (${ch[0]:X}-${ch[-1]:X})" if ch else "NOTHING SAVED", "| the same after the reset:", bytes(s2) == bytes(s3))


def saves(a, b):
    for n in ("before", "named", "after", "reset"):
        x, y = [(Path(p) / f"{n}.sav").read_bytes() for p in (a, b)]
        d = [i for i in range(len(x)) if x[i] != y[i]]
        print(f"  {n:7s} {'the same' if not d else f'{len(d)} bytes differ: ' + str([(hex(i), x[i], y[i]) for i in d[:16]])}")


if __name__ == "__main__":
    what, *a = sys.argv[1:]
    if what in ("menus", "saves"):
        globals()[what](*a)
    else:
        lowload.gentle()
        o = Path(a[1])
        o.mkdir(parents=True, exist_ok=True)
        globals()[what](a[0], o)
