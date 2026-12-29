"""NOSE4Web's injury box fix (2026-12-28): the box ("Injury to:") drawn over an open line change menu at the top lost its right end when a line was
picked; the fix closes the top team's menu as the box comes. And its Record Holders fix for carts without save memory.

  play ROM OUT        both pads the ROM bot's twin, line changes on: in periods 1 and 2, for each team, its menu opened by holding A with the puck, the
                      injury countdown ($C3EC) set to run out meanwhile, then a line picked; the same moment without the menu gives the whole box.
                      Then: does the pad still move its skater, and do the menus open and close at the next face-off
  faceoff ROM OUT     the same with both teams' menus open at a face-off (countdown set there)
  fights ROM OUT N SEED   natural injuries from fights (every skater ready to fight), N frames: the menus left open until the box, then a line picked
  falls ROM OUT N SEED [hold]   ROM a scratch copy where every carrier's fall on his back is an injury ($1440E, $1441A, $14436 NOPed): what is open when
                      the box comes and how long it stays; hold: the carriers open the menu with A and nobody picks until the box is there
  records ROM OUT NAME    Record Holders from the pause menu, every page, then play on; filled: with seven people's made-up records in the save
python gen_injury_menu_check.py ..."""
import sys
from pathlib import Path

import gen_ot_check as G
import lowload
from gen_score_logo_check import MAP1COL, VMAP1, Watch

REC, CDOWN, WHO, TM, TMFLAGS, TMLINE = 0xB04A, 0xC3EC, 0xC470, (0xC6CE, 0xCA32), 0x30, 0x16
SF3, GMODE, C1P, CONT, SCREEN, SFLAGS, GSP, CLOCK, VALID, ITEM = 0xC2F0, 0xC2EA, 0xB000, (0xC328, 0xC32A), 0xFFF7, 0xC2EC, 0xC466, 0xC468, 0xD458, 0xCF20
OPTPEN, OPTLINE, PERLEN, SEED = 0xD056, 0xD058, 0xD050, 0xD066
BOX = [(c, r) for r in range(3, 8) for c in range(0xB, 0x1D)]          # the injury box's cells: from $B,3, $12 by 5
problems = []
DEBUG, FILLED = False, "filled" in sys.argv


class Game(Watch):
    hold_a = False                                        # the carrier opens the line change menu and nobody picks
    cpu = False                                           # both sides the computer's
    still = 0

    def __init__(self, rom, out):
        super().__init__(rom, out)
        import rom_bot_brain as W
        self.W, self.bots, self.idle, self.hot = W, [W.RomBot(0), W.RomBot(1)], False, False
        e = self.e
        if FILLED:                                        # seven people's records and names in the save memory, before the game first looks
            from gen_playoff_totals_check import load, save
            e.run(200)
            v = bytearray(save(e))
            for u in range(8):
                v[0xD20 + 16 * u:0xD20 + 16 * u + 16] = bytes([9 - u, 3 + u, 5 + u, 1 + u, 30 + 3 * u, 4 + u, 6 + u, 2 + u, 12 + u, 5 + u, 1 + u, 0, 0, 0, 0, 0])
                v[0xDA0 + 16 * u:0xDA0 + 16 * u + 16] = (b"PLAYER" + bytes([65 + u])).ljust(16, b"\0")
            v[0x1FFF] = sum(v[:0x1FFE]) & 255
            v[0x1FFE] = v[0x1FFF] ^ 255
            load(e, v)
            e.lib.retro_reset()
        G.to_setup(e, out)
        for a, v in ((OPTPEN, int(__import__("os").environ.get("NHL94_PEN", 2))), (OPTLINE, 0), (PERLEN, 0)):
            e.setw(a, v)
        assert G.into_play(e), "never reached play"

    def tick(self, hold=None, hold2=None):
        """One frame; the bots on the pads unless told."""
        e = self.e
        e.setw(CONT[0], 0 if self.cpu else 1)
        e.setw(CONT[1], 0 if self.cpu else 2)
        if self.cpu and self.frame % 60 == 0:
            for k in range(12):
                e.setb(REC + 0x80 * k + 0x62, e.b(REC + 0x80 * k + 0x62) & ~8)
        if self.hot:
            for k in range(12):
                e.setb(REC + 0x80 * k + 0x74, 14)
        pads = [[], []]
        if hold is None and not self.idle and not self.cpu and self.live():
            pads = [b.step(e) for b in self.bots]
            if self.hold_a:
                for t in (0, 1):
                    k = self.mine(t)
                    keep = [q for q in pads[t] if q not in "ABC"]
                    pads[t] = keep if self.menu(t) else keep + ["A"] if k >= 0 and e.sw(0xB7AA) == k and e.b(REC + 0x80 * k + 0x35) else pads[t]
        elif hold is None and not self.idle and (self.menu(0) or self.menu(1)) and self.frame % 40 < 4:
            pads = [["B"] if self.menu(0) else [], ["B"] if self.menu(1) else []]
        e.run(1, hold=hold if hold is not None else pads[0], hold2=hold2 if hold2 is not None else pads[1])
        self.frame += 1
        c = e.w(CLOCK), e.w(GSP)
        self.still = self.still + 1 if c == getattr(self, "clock", None) else 0
        self.clock = c
        if hold is None and not self.idle and self.still >= 150 and self.still % 240 == 0 and (e.b(SCREEN) not in (0, 0x80) or self.still >= 900 and not self.live()) and not self.menu(0) and not self.menu(1) and not self.fighting():
            e.run(4, hold=["START"])
        if self.frame % 8 == 0:
            lowload.breathe()

    def live(self):
        e = self.e
        return e.b(SCREEN) == 0 and not e.b(SFLAGS) & 0x81 and not e.b(GMODE) & 1

    def menu(self, t):
        return bool(self.e.b(TM[t] + TMFLAGS) & 2)

    def lcm(self):
        return [k for k in range(12) if self.e.b(REC + 0x80 * k + 0x63) & 8]

    def fighting(self):
        return any(self.e.b(REC + 0x80 * k + 0x63) & 1 for k in range(12))

    def top(self):
        """The team whose menu is at the top: home when gmode's bit 1 (reverse direction) is set."""
        return 0 if self.e.b(GMODE) & 2 else 1

    def cells(self):
        vr, _ = self.vram()
        m, sh = self.w(VMAP1), self.w(MAP1COL)
        return [self.cell(vr, m, c, r, sh) for c, r in BOX]

    def mine(self, t):
        return next((k for k in range(6 * t, 6 * t + 6) if self.e.b(REC + 0x80 * k + 0x62) & 8 and self.e.b(REC + 0x80 * k + 0x35) != 255), -1)

    def pads(self, t, b):
        return (b, []) if t == 0 else ([], b)


def say(ok, *a):
    print("  ok     " if ok else "  WRONG  ", *a, flush=True)
    if not ok:
        problems.append(a)


def controls(g, t):
    """The pad's skater after 60 frames of LEFT and of RIGHT from the same state."""
    st, x = g.e.serialize(), []
    for b in ("LEFT", "RIGHT"):
        g.e.unserialize(st)
        k = g.mine(t)
        for _ in range(60):
            g.tick(*g.pads(t, [b]))
        x.append(g.e.sw(REC + 0x80 * k) if k >= 0 else None)
    g.e.unserialize(st)
    return x


def next_faceoff(g, limit=60 * 60 * 6):
    """Played on to the next stoppage with menus: did they open, and close when a line was picked; does play go on."""
    opened, picked = set(), {}
    for f in range(limit):
        g.tick()
        if g.live():
            if opened and not any(g.menu(t) for t in (0, 1)) and f > 60:
                return opened, picked, True
            continue
        for t in (0, 1):
            if g.menu(t) and t not in opened:
                opened.add(t)
                for _ in range(30):
                    g.tick([], [])
                before = g.menu(t)
                if not before:                            # (closed meanwhile: by the bots' B, or the box)
                    print("   a menu closed by itself: team", t, "countdown", g.e.w(CDOWN), "lines", [g.e.w(TM[q] + TMLINE) for q in (0, 1)])
                g.e.screenshot(g.out / f"faceoff_{g.frame}_{t}.png")
                if DEBUG:
                    (g.out / f"faceoff_{g.frame}_{t}.state").write_bytes(g.e.serialize())
                for _ in range(4):
                    g.tick(*g.pads(t, ["B"]))
                for _ in range(20):
                    g.tick([], [])
                picked[t] = before and not g.menu(t)
    e = g.e
    e.screenshot(g.out / f"stuck_{g.frame}.png")
    (g.out / f"stuck_{g.frame}.state").write_bytes(e.serialize())
    print("   stuck: screen", e.b(SCREEN), "sflags", hex(e.w(SFLAGS)), "gmode", hex(e.w(GMODE)), "menus", g.menu(0), g.menu(1), "lcm", g.lcm(), "clock", e.w(CLOCK), "still", g.still, "fight", g.fighting(), "countdown", e.w(CDOWN))
    return opened, picked, False


def judge(g, t, tag, whole, fixed, both=False):
    """The menu(s) open now: the countdown runs out, the box comes, a line is picked."""
    e, top = g.e, g.top()
    e.setw(CDOWN, 2)
    was = [g.menu(0), g.menu(1)]
    at = None
    for f in range(200):
        g.tick([], [])
        if e.w(CDOWN) == 0 and at is None:
            at = f
        if at is not None and f == at + 6:
            break
    box = g.cells()
    now = [g.menu(0), g.menu(1)]
    if tag:
        e.screenshot(g.out / f"{tag}_box.png")
    st = e.serialize()
    for _ in range(4):
        g.tick(["B"] if now[0] or was[0] and t == 0 else [], ["B"] if now[1] or was[1] and t == 1 else [])
    for _ in range(12):
        g.tick([], [])
    after = g.cells()
    e.screenshot(g.out / f"{tag}_picked.png")
    n = lambda a: sum(x != y for x, y in zip(a, whole))
    return dict(was=was, now=now, top=top, box=n(box), after=n(after), left=[g.menu(0), g.menu(1)], lcm=g.lcm()), st


def play(rom, out):
    g = Game(rom, out)
    e = g.e
    fixed = g.e._rom[0x79F2:0x79F4] == b"\x4e\xb9"
    print("fix", "ON" if fixed else "OFF")
    for period in (0, 1):
        while e.w(GSP) < period:                          # on to the next period
            e.setw(CLOCK, 1)
            for f in range(5400):
                g.tick()
                if e.w(GSP) == period and g.live():
                    break
        for t in (0, 1):
            done = 0
            for f in range(60 * 60 * 8):
                g.tick()
                if e.w(CLOCK) < 40:
                    e.setw(CLOCK, 200)
                k = g.mine(t)
                if not g.live() or k < 0 or e.sw(0xB7AA) != k or e.b(REC + 0x80 * k + 0x35) == 0 or f % 10:
                    continue
                st = e.serialize()
                for _ in range(40):
                    g.tick(*g.pads(t, ["A"]))
                    if g.menu(t):
                        break
                ok = g.menu(t) and g.live()
                for _ in range(6):
                    g.tick([], [])
                if not ok or not g.live():
                    e.unserialize(st)
                    continue
                menu = e.serialize()
                e.unserialize(st)                         # the same moment, no menu: the whole box
                e.setw(WHO, 5 | (0x8000 if t else 0))
                e.setw(CDOWN, 2)
                for _ in range(200):
                    g.tick([], [])
                    if e.w(CDOWN) == 0:
                        break
                for _ in range(6):
                    g.tick([], [])
                whole = g.cells()
                if not g.live():
                    e.unserialize(st)
                    continue
                e.unserialize(menu)
                e.setw(WHO, 5 | (0x8000 if t else 0))
                tag = f"p{period + 1}_{'home' if t == 0 else 'away'}"
                r, _ = judge(g, t, tag, whole, fixed)
                is_top = r["top"] == t
                print(f"period {period + 1}, {'home' if t == 0 else 'visitors'} open the menu, at the {'top' if is_top else 'bottom'}: {r}")
                say(r["was"][t], "the menu was open")
                if is_top and fixed:
                    say(not r["now"][t], "the box closed the menu")
                    say(r["box"] == 0 and r["after"] == 0, "the box is whole, before and after the button")
                elif is_top:
                    say(r["after"] > 0, "without the fix the box is damaged once a line is picked:", r["after"], "cells")
                else:
                    say(r["now"][t], "the bottom menu stayed open")
                    say(r["box"] == 0 and r["after"] == 0, "the box is whole")
                say(not any(r["left"]) and not r["lcm"], "no menu left open")
                x = controls(g, t)
                say(None not in x and x[1] - x[0] > 20, "the pad moves the skater: left", x[0], "right", x[1])
                op, pk, on = next_faceoff(g)
                say(op == {0, 1} and all(pk.values()) and on, "at the next face-off: menus", sorted(op), "picked", pk, "play on", on)
                done = 1
                break
            say(done, "case found") if not done else None


def faceoff(rom, out):
    g = Game(rom, out)
    e = g.e
    fixed = g.e._rom[0x79F2:0x79F4] == b"\x4e\xb9"
    print("fix", "ON" if fixed else "OFF")
    n = 0
    for f in range(60 * 60 * 30):
        g.tick()
        if e.w(CLOCK) < 20 and e.w(GSP) >= 1:
            e.setw(CLOCK, 200)
        if g.live() or not (g.menu(0) and g.menu(1)) or e.b(SCREEN) or e.b(SFLAGS) & 0x81:
            continue
        for _ in range(20):
            g.tick([], [])
        st = e.serialize()
        for t in (0, 1):                                  # whole: only the box's own cells are compared, so the menus are closed first
            for _ in range(4):
                g.tick(*g.pads(t, ["B"]))
        for _ in range(12):
            g.tick([], [])
        e.setw(WHO, 5)
        e.setw(CDOWN, 2)
        for _ in range(200):
            g.tick([], [])
            if e.w(CDOWN) == 0:
                break
        for _ in range(6):
            g.tick([], [])
        whole = g.cells()
        e.unserialize(st)
        e.setw(WHO, 5)
        r, _ = judge(g, 0, f"faceoff{n}_p{e.w(GSP) + 1}", whole, fixed)
        after = e.serialize()
        e.unserialize(st)
        e.setw(WHO, 5)
        e.setw(CDOWN, 2)
        seen, lines0, closed = [], (e.w(TM[0] + TMLINE), e.w(TM[1] + TMLINE)), None
        for k in range(1200):                             # nobody picks
            g.tick([], [])
            if e.w(CDOWN) == 0 or e.w(CDOWN) > 0x8000:
                c = g.cells()
                frame_ = sum(1 for v in c if v & 0x7FF == 0x7FF)
                seen.append(c)
                if k < 400 and not g.menu(g.top()) and closed is None:
                    closed = len(seen)
            if len(seen) >= 240:
                break
        first = seen[0]
        print("   nobody picks: the box as first drawn stays", next((i for i, c in enumerate(seen) if sum(x != y for x, y in zip(c, first)) > 20), len(seen)), "frames; the top menu closed after", closed,
              "frames; lines", lines0, "->", (e.w(TM[0] + TMLINE), e.w(TM[1] + TMLINE)))
        e.unserialize(after)
        top = r["top"]
        print(f"face-off {n}, period {e.w(GSP) + 1}, {'home' if top == 0 else 'visitors'} at the top: {r}")
        if fixed:
            say(not r["now"][top] and r["now"][1 - top], "the top menu closed, the bottom one stayed")
        for _ in range(4000):
            g.tick()
            if g.live():
                break
        say(g.live() and not any((g.menu(0), g.menu(1))), "the face-off is held, play goes on")
        n += 1
        if n == 2:
            e.setw(CLOCK, 2)
        if n == 4:
            break
    say(n == 4, n, "face-offs")


def fights(rom, out, frames, seed):
    g = Game(rom, out)
    e, g.hot = g.e, True
    assert e._rom[0x200802:0x200806] == bytes.fromhex("0c780002")          # chaos's fights: the setting's own word
    e.setw(int.from_bytes(e._rom[0x200806:0x200808], "big"), 1)            # Fighting On
    e.setl(SEED, 0x2545F491 * seed & 0xFFFFFFFF | 1)
    fixed = g.e._rom[0x79F2:0x79F4] == b"\x4e\xb9"
    nf = was = hurt = 0
    last, n, prev, still, clock = -9999, 0, 0, 0, None
    for f in range(frames):
        fight = g.fighting()
        if fight and not was:
            nf += 1
        was, last = fight, f if fight else last
        c = e.w(CDOWN)
        waiting = 0 < c <= 5 and f - last < 3000
        if waiting and prev == 0:
            hurt += 1
        g.idle, g.cpu = waiting, not waiting              # the computer plays and fights; the pads come in for the face-off after an injury
        if waiting:                                       # nobody picks a line until the box is there
            m = [g.menu(0), g.menu(1)]
            g.tick([], [])
            if e.w(CDOWN) == 0:
                first, there = None, 0
                back = e.serialize()
                for q in range(600):                      # nobody picks: how long the box is there
                    c = g.cells()
                    first = first or c
                    if sum(x != y for x, y in zip(c, first)) > 20:
                        break
                    there += 1
                    g.tick([], [])
                print("   then the menus are", [g.menu(0), g.menu(1)])
                e.unserialize(back)
                print("   the box stays", there, "frames if nobody picks; screen", "face-off" if not g.live() else "play")
                for _ in range(6):
                    g.tick([], [])
                box, now, top = g.cells(), [g.menu(0), g.menu(1)], g.top()
                e.screenshot(out / f"fight{hurt}_box.png")
                for _ in range(4):
                    g.tick(["B"], ["B"])
                for _ in range(12):
                    g.tick([], [])
                after = g.cells()
                e.screenshot(out / f"fight{hurt}_picked.png")
                d = sum(x != y for x, y in zip(box, after))
                print(f"fight injury {hurt} at frame {f}, period {e.w(GSP) + 1}: menus before {m}, with the box {now}, top {'home' if top == 0 else 'visitors'}, cells changed by the pick {d}, left {[g.menu(0), g.menu(1)]}", flush=True)
                if m[top]:
                    n += 1
                    say(fixed and d == 0 and not now[top] or not fixed and d > 0, "the box", "whole" if d == 0 else "damaged")
                    on, g.idle = False, False
                    for _ in range(2400):
                        g.tick()
                        if g.live():
                            on = True
                            break
                    say(on, "play goes on")
        else:
            g.tick()
        prev = 1 if waiting else 0
        if e.w(CLOCK) < 20:
            e.setw(CLOCK, 280)
        if f == frames // 2 and e.w(GSP) == 0:
            e.setw(CLOCK, 21)
    print(f"{nf} fights, {hurt} injuries from them, {n} with the top menu open")


def falls(rom, out, frames, seed, hold=False):
    """A scratch copy where every carrier's fall onto his back is an injury: where the box comes, with which menus open, how long it stays."""
    from collections import Counter
    g = Game(rom, out)
    e = g.e
    e.setl(SEED, 0x2545F491 * seed & 0xFFFFFFFF | 1)
    C, was = Counter(), 0
    g.hold_a, fixed = hold, g.e._rom[0x79F2:0x79F4] == b"\x4e\xb9"
    for f in range(frames):
        c = e.w(CDOWN)
        waiting = 0 < c <= 5
        g.idle = waiting and not g.live()                 # nobody picks a line while the box is on its way
        m, live = [g.menu(0), g.menu(1)], g.live()
        if g.idle:
            g.tick([], [])
        else:
            g.tick()
        if waiting and e.w(CDOWN) == 0:
            back = e.serialize()
            g.tick([], [])
            first, there = g.cells(), 0
            for q in range(300):
                g.tick([], [])
                if sum(x != y for x, y in zip(g.cells(), first)) > 20:
                    break
                there += 1
            e.unserialize(back)
            if hold and m[g.top()]:                       # the box over the top menu: a line picked, then the face-off
                n = [g.menu(0), g.menu(1)]
                for _ in range(6):
                    g.tick([], [])
                box, tag = g.cells(), f"hold_{f}"
                n = [g.menu(0), g.menu(1)]
                e.screenshot(out / f"{tag}_box.png")
                for _ in range(4):
                    g.tick(["B"], ["B"])
                for _ in range(12):
                    g.tick([], [])
                d = sum(x != y for x, y in zip(g.cells(), box))
                e.screenshot(out / f"{tag}_picked.png")
                say(fixed and not n[g.top()] and d == 0 or not fixed and n[g.top()] and d > 0, "menu open at the top when the box came: open with the box", n, "cells changed by the pick", d)
                op, pk, on = next_faceoff(g)
                x = [controls(g, t) for t in (0, 1)]
                say(all(pk.values()) and on, "the face-off after it: menus", sorted(op), "picked", pk, "play on", on, "| the pads move", x)
                e.unserialize(back)
            k = ("play" if live else "stopped", "top menu open" if m[g.top()] else "bottom menu open" if any(m) else "no menu")
            C[k] += 1
            print(f"  frame {f} period {e.w(GSP) + 1}: {k}, the box stays {there} frames", flush=True)
            e.screenshot(out / f"fall_{f}.png")
        if e.w(CLOCK) < 20:
            e.setw(CLOCK, 280)
        if f == frames // 2 and e.w(GSP) == 0:
            e.setw(CLOCK, 21)
    print("boxes:", dict(C))


def records(rom, out, name):
    g = Game(rom, out)
    e = g.e
    save = e.w(VALID)
    print(name, "ValidSRAM", hex(save))
    for _ in range(120):
        g.tick()
    while not g.live():
        g.tick()

    def press(b, w=30):
        e.run(4, hold=[b])
        e.run(w)
    press("START", 60)
    item0, clock0 = e.w(ITEM), e.w(CLOCK)
    e.screenshot(out / f"{name}_pause.png")
    def to(item):
        for _ in range(40):
            if e.w(ITEM) == item:
                return
            press("DOWN" if e.w(ITEM) < item else "UP", 26)
    to(13)                                               # Record Holders
    e.screenshot(out / f"{name}_menu.png")
    at = e.w(ITEM)
    from goal_frames import grab

    def pic():
        e.want_frame = True
        e.run(1)
        e.want_frame = False
        return grab(e).tobytes()
    a = pic()
    press("C", 200)
    e.screenshot(out / f"{name}_opened.png")
    b = pic()
    print("  after C: the screen", "unchanged" if a == b else "changed", "| item", at, e.w(ITEM))
    for k in range(2):
        press("RIGHT", 60)
        e.screenshot(out / f"{name}_page{k + 2}.png")
    press("LEFT", 60)
    e.screenshot(out / f"{name}_back.png")
    if a != b:
        press("START", 200)
    i = e.w(ITEM)
    press("UP", 26)
    j = e.w(ITEM)
    e.screenshot(out / f"{name}_after.png")
    print("  the menu afterwards: item", i, "-> UP", j)
    to(0)                                                # Resume Game
    press("C", 120)
    c = e.w(CLOCK), e.b(SCREEN)
    e.run(180)
    say(e.b(SCREEN) == 0 and e.w(CLOCK) < c[0], "the game goes on: clock", clock0, c[0], e.w(CLOCK), "screen", e.b(SCREEN))
    e.screenshot(out / f"{name}_end.png")


if __name__ == "__main__":
    lowload.gentle()
    what, rom, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    if what == "fights":
        fights(rom, out, int(sys.argv[4]), int(sys.argv[5]))
    elif what == "falls":
        falls(rom, out, int(sys.argv[4]), int(sys.argv[5]), "hold" in sys.argv[6:])
    elif what == "records":
        records(rom, out, sys.argv[4])
    else:
        dict(play=play, faceoff=faceoff)[what](rom, out)
    print("problems:", len(problems))
