"""Other games' scores from the league's teams only, on the SNES (NOSE4Web's builds of 2026-12-02; gen_other_scores_check.py is the
Genesis one). No hooks: every game the ticker passes is read from TickerNum ($0D31) as it counts down, the games of the Other Scores
list from listend ($1DC1, GetShifter's count), and the records they name (gst1 / gst2 $3528 / $3538, scores $3578 / $3588, period $3568,
flags $3598) are checked: both teams below TEAMS, not the same, no team twice among the games shown, neither of the two playing.

  play ROM OUT TEAMS MODE GAMES [flip] [demo] [home=N] [away=N] [boot=FRAMES]    MODE by the pad on the Game Setup's first line: 0 regular season, 2 new
        playoffs, 3 best of 7, 4 shootout. flip: the play mode taken all the way round first; demo: the attract demo is let run first.
        The computer on both sides, the clock cut to a few seconds; the intermissions waited through
  list ROM OUT BOOT    the pause menu's Other Scores opened in the first period (list.png, list2.png scrolled); BOOT the presses to
        Game Setup, "w1500 START w240 START w240" (1 MB), "w1800 START w240" (SA-1), "w900" (a build that starts there)
python snes_other_scores_check.py play ROM OUT TEAMS MODE GAMES ..."""
import sys
from pathlib import Path

import lowload
import menu_shots as M
from snes_60fps_cvc import CLOCK, CLOCKSTOP, GSP, Mem, computer_only

PLAYMODE, OPT1, OPT2, HOME, VIS, TICK, ROUND, GAMENUM = 0x34BC, 0x34BE, 0x34C0, 0x1C98, 0x1C9A, 0x0D31, 0x35D4, 0x35D6
GST1, GST2, PER, S1, S2, FLAGS = 0x3528, 0x3538, 0x3568, 0x3578, 0x3588, 0x3598
LISTEND, PSITEM, GOALS, DEMO, POTREE, POTEAM, BOS = 0x1DC1, 0x0D15, 0x178E, 0x0D2F, 0x34D2, 0x34F2, 0x0ACF
SHOOT = 0x1D81


def main():
    rom, out, teams, mode, games = sys.argv[2], Path(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6])
    opt = {a.split("=")[0]: int(a.split("=")[1]) for a in sys.argv if "=" in a}
    out.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    e = M.emulator(rom)
    m = Mem(e, rom)
    w = m.w
    sw = lambda a: (lambda v: v - 65536 if v & 0x8000 else v)(w(a))
    rec = lambda: [tuple(w(a + 2 * g) for a in (GST1, GST2, S1, S2, PER, FLAGS)) for g in range(8)]

    def st(tag, pic=True):
        if pic:
            e.screenshot(out / f"{tag}.png")
        print(f"{tag}: mode {w(PLAYMODE)} options {w(OPT1)}-{w(OPT2)} playing {w(HOME)}-{w(VIS)} round {w(ROUND)} gamenum {sw(GAMENUM)} ticker {sw(TICK)} "
              f"games {[r[:2] for r in rec()]}", flush=True)

    if "demo" in sys.argv:
        for k in range(400):
            e.run(60)
            if w(DEMO) or (w(CLOCK) and w(GSP) == 0 and w(CLOCKSTOP) == 0):
                break
        e.run(1500)
        st("demo")
        for _ in range(8):
            e.run(8, hold=["START"])
            e.run(240)
            e.screenshot(out / "after_demo.png")
            if not w(DEMO) and not w(CLOCK):
                break
    else:
        M.play(e, f"w{opt['boot']}" if "boot" in opt else "w1800 START w240" if m.sa1 else "w1500 START w240 START w240", out)
    st("menu")

    def press(b, n=26):
        e.run(4, hold=[b])
        e.run(n)

    def go(want, key):
        for _ in range(8):
            if w(PLAYMODE) == want:
                return
            press(key, 40)

    press("RIGHT", 40)                       # the menu takes its options over at the first change
    if "flip" in sys.argv:
        for want in (2, 3, 4, 0):
            go(want, "RIGHT")
            st(f"flip_{want}", False)
    go(mode, "LEFT" if mode in (0, 4) else "RIGHT")
    if mode in (0, 4):                        # the teams by the pad, as a player picks them (2nd and 3rd lines)
        for addr, want in ((OPT1, opt.get("home", 0)), (OPT2, opt.get("away", 1))):
            press("DOWN", 40)
            for _ in range(40):
                if w(addr) == want:
                    break
                press("RIGHT", 40)
    st("set")
    M.play(e, "START w240", out)
    st("select")
    M.play(e, "START w300", out)
    st("started")

    bad, shown, seen_teams, counts = [], 0, set(), {}
    f = still = quiet = done = ran = 0
    last, gsp, tick, last_rec, opened, cut = None, None, sw(TICK), rec(), None, 0
    mine = (w(HOME), w(VIS))
    while done < games and f < 60 * 60 * 40 * games:
        if mode != 4 and f % 30 == 0 and ran:
            computer_only(m)
        e.run(1)
        f += 1
        quiet += 1
        t = sw(TICK)
        if t != tick:
            if t < tick and tick - t <= 8:
                r, mine = rec(), (w(HOME), w(VIS))
                live = [g for g in range(8) if g <= tick and not r[g][5] & 6 and g != sw(GAMENUM)]
                for g in range(tick, t, -1):
                    if g not in live:
                        continue
                    quiet, shown = 0, shown + 1
                    a, b, x, y, p, fl = r[g]
                    seen_teams |= {a, b}
                    why = [s for s, c in (("a team outside the league", a >= teams or b >= teams), ("the same team twice", a == b),
                                          ("a team that is playing", bool({a, b} & set(mine)))) if c and (mode not in (2, 3) or s == "the same team twice")]
                    print(f"  f{f} P{w(GSP) + 1} ticker game {g}: {a}-{b} {x}-{y} period {p} (playing {mine[0]}-{mine[1]}, round {w(ROUND)})" + (" <- " + ", ".join(why) if why else ""), flush=True)
                    if why:
                        bad.append((f, g, a, b, why))
            elif t > tick:
                counts[(w(ROUND), t + 1)] = counts.get((w(ROUND), t + 1), 0) + 1
            tick = t
        if f % 60:
            continue
        c = (w(CLOCK), w(GSP))
        if last and c[0] < last[0] and w(CLOCKSTOP) == 0:
            ran = 1                            # in play: the computer on both sides from here
        still = still + 1 if c == last else 0
        last = c
        if f % 3600 == 0:
            lowload.breathe()
        r = rec()
        if r != last_rec:
            used = [x for q in r for x in q[:2] if q[0] != q[1]]
            print(f"  f{f} P{w(GSP) + 1} games now {[q[:5] for q in r if any(q[:5])]}" + (" <- a team twice" if len(set(used)) != len(used) and mode in (0, 4) else ""), flush=True)
            last_rec = r
        p = w(GSP)
        if p != gsp:
            print(f"f{f} period {p + 1} clock {w(CLOCK)} playing {w(HOME)}-{w(VIS)} {w(GOALS)}-{w(GOALS + 2)} round {w(ROUND)} mode {w(PLAYMODE)}", flush=True)
            if gsp is not None and (p < gsp or p >= 4):
                done += 1
            gsp, cut, opened = p, 0, None
        if still == 0 and w(CLOCK) > 30 and not w(SHOOT) & 0xFF:
            cut += 1
            if cut == 10:
                m.setw(CLOCK, 5)
                if mode in (2, 3) and p == 2 and w(GOALS) == w(GOALS + 2):
                    m.setw(GOALS, w(GOALS) + 1)
        if still >= 8 and quiet > 60 * 14:
            if opened != p:
                opened = p
                e.screenshot(out / f"wait_{done}_{p}.png")
            e.run(8, hold=["START"])
            still = 0
    print(f"RESULT {Path(rom).name} mode {mode}{' after a demo' if 'demo' in sys.argv else ''}{' modes round' if 'flip' in sys.argv else ''}: {done} games, ticker showed {shown}, "
          f"ticker started (round, games): {counts}, teams seen {sorted(seen_teams)}, PROBLEMS {len(bad)} {bad[:6]}")


def other_list():
    rom, out = sys.argv[2], Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    e = M.emulator(rom)
    m = Mem(e, rom)
    M.play(e, sys.argv[4], out)

    def press(b, n=40):
        e.run(4, hold=[b])
        e.run(n)

    press("RIGHT")
    press("LEFT")
    for addr, want in ((OPT1, 0), (OPT2, 1)):
        press("DOWN")
        for _ in range(40):
            if m.w(addr) == want:
                break
            press("RIGHT")
    for _ in range(24):                       # through the screens until the clock runs
        press("START", 180)
        if m.w(CLOCK) > 0 and not m.w(CLOCKSTOP):
            break
    e.run(900)
    press("START", 120)
    for _ in range(24):                       # the menu's last item; Other Scores is two above it
        item = m.w(PSITEM)
        press("DOWN", 30)
        if m.w(PSITEM) == item:
            break
    press("UP")
    press("UP")
    press("B", 200)
    e.screenshot(out / "list.png")
    press("DOWN", 90)
    e.screenshot(out / "list2.png")
    print(f"playing {m.w(HOME)}-{m.w(VIS)}, {m.w(LISTEND)} listed:", [tuple(m.w(a + 2 * g) for a in (GST1, GST2, S1, S2, PER)) for g in range(8)])


if __name__ == "__main__":
    other_list() if sys.argv[1] == "list" else main()
