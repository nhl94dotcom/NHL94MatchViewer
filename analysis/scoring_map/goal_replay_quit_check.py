"""NOSE4Web's Replay after a goal: a game quit during a goal's celebration, then another started (2026-12-30). The goal's mark is in memory a new game doesn't clear: does it bring
a replay where there should be none? NHL '94 (marks at $FFFD00), NHL '95 ($FFF820) and the SNES ($7E:EFF4, SA-1 BW-RAM $40:A004).

A one-player game is started from Game Setup by the pad, one goal put in, the game left through the pause menu's last item 200 frames later (NHL '94 has no such
item in play: the console's reset, or with --demo a computer game left by a button), and from Game Setup:
  game       a regular game: a whistle at 0-0 (the clock run out in it on none: an offside / a puck over the glass, else a goalie's hold), then on to the next drop
  first      a regular game whose first whistle is its first goal: that goal's own replay, once
  shootout   Shootout mode, the first attempts all goals
  practice   Practice (NHL '94 builds that have it, NHL '95), goals
Each: the mark when play starts, every replay (frame, the score, a shootout or Practice on or not), pictures of the first.

python goal_replay_quit_check.py 94|95|snes ROM OUT game|first|shootout|practice [--goals=N goals before quitting] [--demo] [--up=N: Exit Game is N lines above the list's last]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lowload  # noqa: E402


class G94:
    BTN, PRACTICE = "C", 5

    def __init__(self, rom, out):
        import fights_4on4_check as F
        import gen_goal_replay_check as R
        import gen_practice_check as P
        from emu import Emu
        self.F, self.P = F, P
        e = self.e = Emu(rom)
        g = self.g = F.G94.__new__(F.G94)
        g.e, g.sm = e, (0xC6CE, 0xCA32)
        P.to_setup(e)
        P.set_players(e, 1)
        e.setw(0xD056, 0)                                                         # penalties off
        self.R = R

    mark = lambda s: [f"{s.e.w(0xFD00):04X}"]
    replaying = lambda s: s.R.replaying(s.e)
    paused = lambda s: bool(s.e.b(0xC2EC) & 1)
    so = lambda s: bool(s.e.b(0xC2FA) & 1)
    live = lambda s: s.g.run_() and not s.paused() and not s.e.b(0xC2EA) & 0x10
    attempt = lambda s: bool(s.e.b(0xC2F2) & 4) and not s.paused()

    def mode(self, name):
        want = {"shootout": 4, "practice": 5}.get(name, 0)
        ok = self.P.goto_mode(self.e, want)
        return ok, self.e.w(0xD048)

    def so_goal(self):
        s0 = self.g.score()
        for q in range(200):
            if q % 30 < 2:
                self.P.force_goal(self.e, self.e.w(0xD594))
            self.e.run(1)
            if self.g.score() != s0:
                return True
        return False


class G95:
    BTN, DOWNS, PRACTICE = "C", 6, 2

    def __init__(self, rom, out):
        import gen95_goal_replay_check as R
        self.g = R.Game(rom, 2, True)
        self.e, self.R = self.g.e, R
        self.e.run(300)

    mark = lambda s: [f"{v:04X}" for v in s.g.mark()]
    replaying = lambda s: s.g.replaying()
    paused = lambda s: s.g.paused()
    so = lambda s: bool(s.e.b(0xBF00) & 1)
    live = lambda s: s.g.run_() and not s.paused()

    def attempt(self):                                                            # the shooter has the puck
        return self.so() and not self.paused() and bool(self.e.b(0xBEF8) & 4) and self.e.b(0xAC62 + 0x80 * 14 + 0x60) == 0

    def mode(self, name):
        self.e.setb(0xD282, {"shootout": 0xC, "practice": 2}.get(name, 0))
        self.e.run(30)
        return True, self.e.b(0xD282)

    def so_goal(self):
        e, s0 = self.e, self.g.score()
        p = 0xAC62 + 0x80 * 14
        for q in range(200):
            y = self.R.s16(e.w(p + 0x14))
            if q % 30 < 2:
                y = 1 if not e.w(0xD1A0) else -1
                for sgn in ((y, -y) if q < 100 else (-y, y))[:1]:
                    for k in (5, 11):
                        e.setw(0xAC62 + 0x80 * k, 120)
                    for a, v in ((0, 0), (0x14, sgn * 245), (0x18, 0), (0x28, 0), (0x2A, sgn * 3000), (0x2C, 0), (0x5E, 0)):
                        e.setw(p + a, v & 0xFFFF)
                    e.setb(p + 0x60, 0xFF)
            e.run(1)
            if self.g.score() != s0:
                return True
        return False


class SNES:
    BTN, DOWNS, PRACTICE = "B", 25, None

    def __init__(self, rom, out):
        import snes_goal_replay_check as R
        self.g = R.Game(rom, 1, False, True)
        self.e, self.m, self.R = self.g.e, self.g.m, R
        self.e.run(300)

    mark = lambda s: [f"{v:04X}" for v in s.g.marks()]
    replaying = lambda s: s.g.replaying()
    paused = lambda s: bool(s.m.w(0x15D8) & 1)
    so = lambda s: bool(s.m.w(0x1D81) & 0xFF)
    live = lambda s: s.g.run_() and not s.paused()

    def attempt(self):                                                            # the shooter has the puck
        return self.so() and not self.paused() and self.R.s16(self.m.w(0x0AD9)) >= 0 and not self.m.w(0x15D6)

    def mode(self, name):
        want = {"shootout": 4}.get(name, 0)
        for _ in range(8):
            if self.m.w(0x34BC) == want:
                break
            self.e.run(4, hold=["RIGHT"])
            self.e.run(30)
        return self.m.w(0x34BC) == want, self.m.w(0x34BC)

    def so_goal(self):
        """The shooter on his way in; the puck then taken off him past the goalie."""
        m, e, s0 = self.m, self.e, self.g.score()
        for _ in range(900):
            y = self.R.s16(m.w(0x0DD3))
            if abs(y) > 100:
                break
            e.run(1, hold=["UP" if y >= 0 else "DOWN"])
        d = 1 if self.R.s16(m.w(0x0DD3)) > 0 else -1
        for q in range(200):
            if q % 30 < 2:
                m.setw(0x0AD9, 0xFFFF)
                m.setw(0x0AE7, 0xFFFF)
                for a, v in ((0x0D71, 0), (0x0DD3, d * 262), (0x0DF9, 0), (0x0E01, 0), (0x0EDF, 0), (0x0EFF, d * 3000)):
                    m.setw(a, v & 0xFFFF)
                for k in range(12):                                                  # the goalies out of the way
                    if self.g.pos(k) == 0:
                        m.setw(0x0D55 + 2 * k, 120)
            e.run(1)
            if self.g.score() != s0:
                return True
        return False


def shot(q, side):
    """The puck into the net `side` defends."""
    g, s0 = q.g, q.g.score()
    for f in range(150):
        if f % 60 < 2:
            g.goal(side, f == 0)
        q.e.run(1)
        if g.score() != s0:
            return True
    return False


def tap(q, b, w):
    q.e.run(4, hold=[b])
    q.e.run(w)


def into_play(q, want_so, limit=9000, first=False):
    """START (and the menu's button) until play, or an attempt, is on. first: from Game Setup, whose memory still says what the last game was: START alone for 700 frames."""
    for f in range(limit):
        if (not first or f > 700) and (q.attempt() if want_so else q.live()):
            return f
        k = f % 400
        hold = ["START"] if k % 200 < 4 and (first and f < 700 or k < 4 or not want_so) else [q.BTN] if 200 <= k < 206 and (q.paused() or want_so) and not (first and f < 700) else []
        q.e.run(1, hold=hold)
    return None


def main():
    lowload.gentle()
    kind, rom, out, case = sys.argv[1], sys.argv[2], Path(sys.argv[3]), sys.argv[4]
    goals = int(next((a.split("=")[1] for a in sys.argv if a.startswith("--goals=")), 1))
    out.mkdir(parents=True, exist_ok=True)
    q = dict(zip(("94", "95", "snes"), (G94, G95, SNES)))[kind](rom, out)
    e, name = q.e, f"{Path(rom).stem} {case}"
    demo = "--demo" in sys.argv
    if kind == "94":
        if demo:
            q.P.set_players(e, 0)
        assert into_play(q, False, first=True) is not None
        e.run(120)
    for i in range(goals):
        for _ in range(4000):
            if q.live():
                break
            e.run(1)
        assert shot(q, i % 2), "no goal"
        if i < goals - 1:
            e.run(1200)
    e.run(200)
    m0, m1, p = q.mark(), None, None
    if kind == "94":                                                              # NHL '94's pause menu in play has no Exit Game: the console's reset, or a demo left by a button
        if demo:
            assert q.g.score() != [0, 0]
            for _ in range(10):
                tap(q, "C", 20)
            e.run(400)
        else:
            e.lib.retro_reset()
        m1 = q.mark()
        q.P.to_setup(e)
        e.screenshot(out / f"{case}_left.png")
        ok = q.mode(case)
        q.P.set_players(e, 1)
        e.setw(0xD056, 0)
    else:
        for _ in range(4):
            tap(q, "START", 150)
            if q.paused():
                break
        p, m1 = q.paused(), q.mark()
        for _ in range(q.DOWNS):
            tap(q, "DOWN", 24)
        for _ in range(int(next((a.split("=")[1] for a in sys.argv if a.startswith("--up=")), 0))):
            tap(q, "UP", 24)
        e.screenshot(out / f"{case}_menu.png")
        tap(q, q.BTN, 100)
        if kind == "snes":
            tap(q, "DOWN", 30)
            tap(q, "B", 120)
        e.run(400)
        e.screenshot(out / f"{case}_left.png")
    print(f"{name}: goal at {q.g.score()}, mark {m0}, paused {p} mark {m1}; at Game Setup {q.mark()}", flush=True)
    special = case in ("shootout", "practice")
    if kind != "94":
        ok = q.mode(case)
    f = into_play(q, special and not (kind == "95" and case == "practice"), first=True)
    e.screenshot(out / f"{case}_new.png")
    print(f"   mode {ok}, in play after {f} frames, shootout {q.so()}, score {q.g.score()}, mark {q.mark()}", flush=True)
    log, w = [], dict(on=False, n=0, f=0)
    run = e.run

    def one(n=1, **kw):
        for _ in range(n):
            run(1, **kw)
            w["f"] += 1
            on = q.replaying()
            if on and not w["on"]:
                w["n"] += 1
                w["t"] = w["f"]
                log.append(("replay", w["f"], "score", q.g.score()))
            if on and w["f"] == w["t"] + 90 and w["n"] == 1:
                e.screenshot(out / f"{case}_replay.png")
            if w["on"] and not on:
                log.append(("over", w["f"]))
            w["on"] = on
    e.run = one
    if case == "game":
        e.run(200)
        g = q.g
        s = g.score()
        if kind == "snes":
            g.set_clock(0, 0)
        elif kind == "94":
            e.setw(0xC468, 1)
        else:
            g.set_clock(0, 1)
        for t in range(400):                                                       # the period run out: the first stoppage
            if not q.live():
                break
            e.run(1)
        log.append(("stopped", w["f"], g.score(), q.mark()))
        t = into_play(q, False, 14000)
        log.append(("play", w["f"], "period", g.gsp() + 1, g.score(), q.mark()))
        assert s == [0, 0]
    elif case == "first":
        log.append(("goal", shot(q, 0), w["f"]))
        e.run(200)
        into_play(q, False)
        log.append(("play", w["f"], q.g.score(), q.mark()))
        e.run(300)
        log.append(("second goal", shot(q, 1), w["f"]))
        e.run(200)
        into_play(q, False)
        log.append(("play", w["f"], q.g.score(), q.mark()))
    else:
        for i in range(4):
            e.run(40)
            ok = q.so_goal() if q.so() or kind == "94" else shot(q, i % 2)
            log.append(("attempt" if q.so() else "goal", i + 1, "goal" if ok else "NO GOAL", w["f"], q.g.score(), q.mark()))
            e.run(120)
            if into_play(q, q.so() or kind == "94") is None:
                log.append("no next attempt")
                break
    e.screenshot(out / f"{case}_end.png")
    print("   replays", w["n"], log, flush=True)


if __name__ == "__main__":
    main()
