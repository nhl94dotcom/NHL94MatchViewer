"""NOSE4Web's Practice play mode on the SNES (2026-12-30; NHL '94 Genesis's: gen_practice_check.py). Play Mode's value stays 4 (Shootout); $5052 at $7E:EFF8 (SA-1 BW-RAM
$40:A008) makes it Practice, the next word keeps the Line Changes setting ($5060 + it). PlayShootout's loop then never leaves the home team's turns, rounds 1-5 over and over,
the visitors' goalie the pad's.

Everything by the pads from power-on (hold = pad 1, hold2 = pad 2).

  menu ROM OUT                 Play Mode through every value both ways, twice; the option and marker words, a picture of each name
  play ROM OUT PADS [N]        PADS home|away|both|none: Practice, N attempts (default 12), every other one put in: the team, the round, the shooter against the list, the goalie's pad,
                               and where LEFT and RIGHT on the goalie's pad take him from the same moment; then Exit Game: Game Setup, the marker, Line Changes (set to 1 before)
                               and a Regular Season game from there
  after ROM OUT [plain] [--pattern=GG-/G--]   a Practice left, then Shootout to its end with a set pattern of goals; plain: no Practice first
  season ROM OUT [plain]       a Practice left, then a Regular Season game tied late, overtime, its shootout to the end
  long ROM OUT GOALS [retail]  goals on every attempt: score, period goals, team and player stats after each; the pause menu's pages at the end. retail: Shootout mode, the same
  attempts ROM OUT home|away|none N practice|shootout   attempts really played, how far the goalie moved, goals
  lines ROM OUT                Line Changes 0 / 1 / 2 kept through a Practice and a Shootout left by Exit Game
  goalie ROM OUT               a goalie's pad: the pause menu's goalie line switched and back, who the pad moves
  replays ROM OUT              goals in Practice: no goal replay, the season-shootout mark off
  nopads ROM OUT               no pad on a team, nothing pressed
  watch ROM OUT                $A5 in the two words during a whole computer game with every pause page opened, then a shootout: any change

python snes_practice_check.py MODE ..."""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lowload  # noqa: E402
import menu_shots as MS  # noqa: E402
from snes_60fps_cvc import Mem  # noqa: E402

PLAYMODE, OPTPEN, OPTLINE, OPTGOALIE, OPTNOP = 0x34BC, 0x34C4, 0x34C6, 0x34C8, 0x34CA
SOMODE, ROUND, DECIDER, BATEAM, BASKTR, GM1, GM2 = 0x1D81, 0x1D85, 0x1D89, 0x1E91, 0x1E93, 0x1C90, 0x1C92
SFLAGS, STOPPED, PADS, PPAD, PSITEM, CURITEM, PMENU, HSH, ASH = 0x15D8, 0x15D6, 0x1C84, 0x19D4, 0x0D15, 0x1DB9, 0x1EB7, 0x1D71, 0x1D79
X, Y, Z, VX, VY, VZ, POS, PNUM, PUCKC, PFLAGS = 0x0D55, 0x0DB7, 0x0DF9, 0x0EDF, 0x0EFF, 0x0E01, 0x0F43, 0x12A3, 0x0AD9, 0x1283
s16 = lambda v: v - 0x10000 if v & 0x8000 else v


class P:
    def __init__(self, rom, out):
        self.rom, self.out, self.n = str(rom), out, 0
        out.mkdir(parents=True, exist_ok=True)
        self.e = MS.emulator(str(rom))
        self.m = Mem(self.e, str(rom))
        self.buf, self.o = (self.m.bw, 0xA008) if self.m.sa1 else (self.e.ram, 0xEFF8)
        for wait in ("w1500", "START w300", "START w300", "START w300"):             # some builds start at Game Setup: is it up yet?
            MS.play(self.e, wait, out)
            self.tap("RIGHT")
            if self.w(PLAYMODE) == 1:
                break
        self.tap("LEFT")

    w = lambda s, a: s.m.w(a)
    score = lambda s: [s.m.w(0x178E), s.m.w(0x1790)]
    pos = lambda s, k: s16(s.m.w(POS + 2 * k))

    def mark(self):
        b, o = self.buf, self.o
        return f"{b[o] | b[o + 1] << 8:04X} {b[o + 2] | b[o + 3] << 8:04X}"

    def tap(self, b, w=26, pad=1):
        self.e.run(5, **{"hold" if pad == 1 else "hold2": [b]})
        self.e.run(w)

    def pic(self, name):
        self.e.screenshot(self.out / f"{self.n:03d}_{name}.png")
        self.n += 1

    def name(self):
        return "Practice" if self.w(PLAYMODE) == 4 and self.mark().startswith("5052") else {0: "Regular Season", 1: "Continue", 2: "New Playoffs", 3: "Playoffs/7", 4: "Shootout"}.get(self.w(PLAYMODE), "?")

    def choose(self, want):
        for _ in range(12):
            if self.name() == want:
                return True
            self.tap("RIGHT")
        return False

    def sides(self, want):
        """The Player Select screen: pads 1 and 2 moved until cont1team / cont2team are `want` (0 none, 1 home, 2 visitors)."""
        for pad in (1, 2):
            for _ in range(6):
                v = self.w(PADS + 2 * (pad - 1))
                if v == want[pad - 1]:
                    break
                order = (2, 0, 1)
                self.tap("RIGHT" if order.index(want[pad - 1]) > order.index(v) else "LEFT", 20, pad)
        return [self.w(PADS + 2 * i) for i in range(5)]

    def paused(self):
        return bool(self.w(SFLAGS) & 1)

    def attempt(self):
        return bool(self.w(SOMODE) & 0xFF) and not self.paused() and s16(self.w(PUCKC)) >= 0 and not self.w(STOPPED)

    def start(self, want):
        """From Game Setup into the shootout menu; the pads on their sides."""
        self.tap("START", 200)
        got = self.sides(want)
        self.pic("sides")
        self.tap("START", 60)
        for _ in range(1500):
            if self.w(SOMODE) & 0xFF and self.w(SFLAGS) & 0x400:
                break
            self.e.run(1)
        self.e.run(60)
        self.pic("opening_menu")
        return got

    def go(self, limit=4000, pad=1):
        """Until an attempt is on (the menus passed with B / START when nothing moves)."""
        for f in range(limit):
            if self.attempt():
                return f
            self.e.run(1, **({"hold" if pad == 1 else "hold2": ["B" if f % 400 < 200 else "START"]} if f % 200 in range(60, 68) and (self.w(SFLAGS) & 0x401) else {}))
        return None

    def force(self, limit=700):
        """The shooter past the middle, the puck then put in; True when the score counts it. The frames until then."""
        m, s0 = self.m, sum(self.score())
        for f in range(limit):
            y = s16(m.w(Y + 2 * 14))
            if not self.attempt():
                break
            if abs(y) > 90 or f > 150:
                break
            self.e.run(1, hold=["UP" if self.w(BATEAM) == 0 else "DOWN"])
        d = 1 if s16(m.w(Y + 2 * 14)) > 0 else -1
        for q in range(200):
            if q % 30 < 2:
                m.setw(PUCKC, 0xFFFF)
                m.setw(0x0AE7, 0xFFFF)
                for a, v in ((X + 28, 0), (Y + 28, d * 262), (Z, 0), (VZ, 0), (VX, 0), (VY, d * 3000)):
                    m.setw(a, v & 0xFFFF)
                for k in range(12):
                    if self.pos(k) == 0:
                        m.setw(X + 2 * k, 120)
            self.e.run(1)
            if sum(self.score()) != s0:
                return True
        return False

    def over(self, limit=2500):
        """Until this attempt is done (the next one's menu / start, or the shootout's end)."""
        for f in range(limit):
            if not self.attempt() and self.w(PUCKC) and f > 5 and (self.w(STOPPED) or self.paused() or not self.w(SOMODE) & 0xFF):
                return f
            self.e.run(1)
        return None

    def leave(self, up=0, pad=1):
        """START in an attempt, Exit Game (`up` lines above the last), Yes."""
        for _ in range(4):
            self.tap("START", 90, pad)
            if self.paused():
                break
        p = self.paused()
        self.pic("pause_menu")
        for _ in range(25):
            i = self.w(PSITEM)
            self.tap("DOWN", 16, pad)
            if self.w(PSITEM) == i:
                break
        for _ in range(up):
            self.tap("UP", 16, pad)
        self.pic("exit_line")
        self.m.setw(CURITEM, 0x55)
        self.tap("B", 60, pad)
        asked = self.w(CURITEM) != 0x55
        self.tap("DOWN", 30, pad)
        self.pic("exit_prompt")
        self.tap("B", 500, pad)
        self.pic("left")
        return dict(paused=p, asked=asked, name=self.name(), mark=self.mark(), line=self.w(OPTLINE), somode=self.w(SOMODE))


def menu(rom, out):
    p = P(rom, out)
    p.pic("start")
    rows = [("start", p.w(PLAYMODE), p.mark(), p.name())]
    for b in ["RIGHT"] * 12 + ["LEFT"] * 12:
        p.tap(b)
        p.pic(b)
        rows.append((b, p.w(PLAYMODE), p.mark(), p.name(), p.w(OPTLINE), p.w(OPTGOALIE), p.w(OPTPEN)))
    for r in rows:
        print(r)


def key(p):
    return p.w(ROUND), p.w(BATEAM)


def nxt(p, old, limit=5000, pad=1):
    """Until the next attempt is on: its key, or None (the shootout over, or nothing for `limit` frames)."""
    for f in range(limit):
        if not p.w(SOMODE) & 0xFF:
            return None
        if key(p) != old and p.attempt():
            return key(p)
        hold = ["B" if f % 400 < 200 else "START"] if f % 200 in range(60, 68) and p.w(SFLAGS) & 0x400 else []
        p.e.run(1, **{"hold" if pad == 1 else "hold2": hold})
    return None


def who(p):
    """The shooter's and the goalie's object, and who a pad moves: the same moment played with LEFT and with RIGHT, by pad."""
    m, t = p.m, p.w(BATEAM)
    sh = p.w(PUCKC) // (1 if p.w(PUCKC) < 12 else 2)
    ks = [k for k in range(12) if p.pos(k) >= 0]
    st = p.e.serialize()
    moved = {}
    for pad in (1, 2):
        at = []
        for b in ("LEFT", "RIGHT"):
            p.e.unserialize(st)
            p.e.run(45, **{"hold" if pad == 1 else "hold2": [b]})
            at.append({k: s16(m.w(X + 2 * k)) for k in ks})
        moved[pad] = [("H" if k < 6 else "V") + ("goalie" if p.pos(k) == 0 else "skater") for k in ks if abs(at[1][k] - at[0][k]) > 6]
    p.e.unserialize(st)
    lst = [p.m.at(a)[0][p.m.at(a)[1] + p.w(ROUND) % 6] - 1 if p.w(ROUND) < 6 else None for a in (HSH, ASH)]
    return dict(on=[("H" if k < 6 else "V") + str(p.pos(k)) for k in ks], shooter=m.w(PNUM + 2 * sh) & 0xFF, listed=lst[t // 2], moved=moved)


def scripted(p, pad, limit=1500):
    """An attempt played: a pad's shooter skates in and shoots (A held a moment), or whoever has it plays on. Frames, goal."""
    k0, s0 = key(p), sum(p.score())
    y0 = s16(p.w(Y + 28))
    for f in range(limit):
        if sum(p.score()) != s0:
            return f, True
        if key(p) != k0 or not p.w(SOMODE) & 0xFF or (f > 60 and p.w(STOPPED)):
            return f, False
        hold = []
        if pad:
            y = s16(p.w(Y + 28))
            hold = ["UP"] if y < 175 else ["A", "RIGHT" if f // 40 % 2 else "LEFT"]
            if y >= 175 and f % 30 > 20:
                hold = []
        p.e.run(1, **{"hold2" if pad == 2 else "hold": hold})
    return limit, None


def quit_to_setup(p, up, pad=1):
    r = p.leave(up, pad)
    if r["asked"] and r["somode"] == 0 and p.w(SOMODE) == 0:
        p.e.run(200)
    return r


def practice(p, pads, line, forced=()):
    p.m.setw(OPTLINE, line)
    p.m.setw(OPTGOALIE, 0)
    ok = p.choose("Practice")
    p.pic("practice")
    got = p.start(pads)
    return ok, got


def play(rom, out, sides, n, up):
    pads = dict(home=(1, 0), away=(2, 0), both=(1, 2), none=(0, 0))[sides]
    p = P(rom, out)
    print("chosen", *practice(p, pads, 1), "mark", p.mark(), flush=True)
    k, tried = (None, None), Counter()
    for i in range(n):
        k = nxt(p, k)
        if k is None:
            print("NO ATTEMPT", p.w(SOMODE), hex(p.w(SFLAGS)), key(p))
            p.pic("stuck")
            return
        p.e.run(20)
        w = who(p)
        if i in (0, 5):
            p.pic("attempt")
        s0 = p.score()
        if i % 2 and sides != "none" and "natural" not in sys.argv:
            res = ("put in", p.force())
        else:
            res = scripted(p, 1 if sides in ("home", "both") else 0)
        tried[str(res[1])] += 1
        print(i + 1, "round", k[0], "team", k[1], "decider", p.w(DECIDER), "goalie flags", p.w(GM1), p.w(GM2), w, "->", res, s0, p.score(), "mark", p.mark(), flush=True)
    print("results", dict(tried))
    nxt(p, k)
    r = quit_to_setup(p, up)
    print("left:", r, flush=True)
    p.choose("Regular Season")
    p.pic("regular")
    into_play(p, (1, 0))
    p.pic("regular_game")
    print("regular game: playmode", p.w(PLAYMODE), "line changes", p.w(OPTLINE), "goalie flags", p.w(GM1), p.w(GM2), "somode", p.w(SOMODE), "clock", p.w(0x1632), "mark", p.mark())


def into_play(p, pads):
    p.tap("START", 200)
    p.sides(pads)
    for f in range(9000):
        c = p.w(0x1632)
        p.e.run(1, hold=(["B"] if p.w(SFLAGS) & 0x400 else ["START"]) if f % 240 < 8 else [])
        if p.w(0x1632) != c and not p.w(STOPPED) and not p.paused() and 0 < p.w(0x1632) < c and f > 300:
            return f
    return None


PATTERN = {2: "GG---", 0: "GG---G"}                  # by team and round: level after five (or three) rounds, the home team wins in the sixth


def shootout(p, limit=30):
    for x in sys.argv:
        if x.startswith("--pattern="):            # visitors/home, by round
            PATTERN[2], PATTERN[0] = x[10:].split("/")
    k, rows = (None, None), []
    for i in range(limit):
        k = nxt(p, k)
        if k is None:
            break
        p.e.run(20)
        pt = PATTERN[k[1]]
        want = k[0] <= len(pt) and pt[k[0] - 1] == "G"
        if want:
            got = p.force()
        else:
            m, s0 = p.m, sum(p.score())
            for f in range(120):
                p.e.run(1)
            m.setw(PUCKC, 0xFFFF)
            m.setw(0x0AE7, 0xFFFF)
            d = 1 if s16(m.w(Y + 28)) >= 0 else -1
            for a, v in ((X + 28, 90), (Y + 28, d * 255), (Z, 0), (VZ, 0), (VX, 3000), (VY, 0)):
                m.setw(a, v & 0xFFFF)
            for f in range(900):
                p.e.run(1)
                if p.w(STOPPED) or key(p) != k or not p.w(SOMODE) & 0xFF:
                    break
            got = sum(p.score()) != s0
        rows.append((k[0], "V" if k[1] else "H", "G" if got else "-", p.w(DECIDER), p.score()))
    return rows


def after(rom, out, plain, up):
    p = P(rom, out)
    if not plain:
        practice(p, (1, 0), 1)
        k = nxt(p, (None, None))
        p.e.run(20)
        p.force()
        nxt(p, k)
        print("left:", quit_to_setup(p, up))
    p.m.setw(OPTLINE, 1)
    p.m.setw(OPTGOALIE, 0)
    print("chosen", p.choose("Shootout"), "mark", p.mark())
    p.pic("shootout")
    p.start((1, 0))
    rows = shootout(p)
    print("attempts", len(rows))
    for r in rows:
        print("  ", *r)
    p.e.run(400)
    p.pic("end")
    print("end somode", p.w(SOMODE), "score", p.score(), "mode", p.name(), "line changes", p.w(OPTLINE), "goalie flags", p.w(GM1), p.w(GM2), "mark", p.mark())


def season(rom, out, plain, up):
    p = P(rom, out)
    m = p.m
    if not plain:
        practice(p, (1, 0), 1)
        k = nxt(p, (None, None))
        p.e.run(20)
        p.force()
        nxt(p, k)
        print("left:", quit_to_setup(p, up))
    p.choose("Regular Season")
    print("in play after", into_play(p, (1, 0)))
    p.e.run(200)
    for a in tuple(0x177E + 2 * i for i in range(8)):
        m.setw(a, 0)
    for a, v in ((0x178E, 2), (0x1790, 2), (0x177E, 2), (0x1780, 2), (0x1630, 2), (0x1632, 3)):
        m.setw(a, v)
    ot = False
    for f in range(16000):
        if p.w(SOMODE) & 0xFF or p.w(0x1630) >= 4:
            break
        if p.w(0x1630) == 3 and not ot and not p.w(STOPPED) and p.w(0x1632) > 10:
            m.setw(0x1632, 3)
            ot = True
        p.e.run(1, hold=["START"] if f % 900 < 6 and f > 900 and p.w(STOPPED) else [])
    print("overtime", ot, "shootout", p.w(SOMODE), "period", p.w(0x1630), p.score(), "mark", p.mark(), flush=True)
    rows = shootout(p, 40)
    print("attempts", len(rows))
    for r in rows:
        print("  ", *r)
    p.e.run(700)
    p.pic("end")
    print("end somode", p.w(SOMODE), "period", p.w(0x1630), "score", p.score(), "line changes", p.w(OPTLINE), "mark", p.mark(), "$7E:F0F0", p.e.ram[0xF0F0])


def long(rom, out, n, plain, up):
    """Goals on every attempt; the bytes that first change after a third of them (a counter or list running on into something else)."""
    import numpy as np
    p = P(rom, out)
    m = p.m
    if plain:
        p.m.setw(OPTGOALIE, 0)
        p.choose("Shootout")
        p.start((1, 0))
    else:
        practice(p, (1, 0), 1)
    look = lambda: np.concatenate([np.frombuffer(bytes(p.e.ram[:0x20000]), np.uint8)] + ([np.frombuffer(bytes(m.bw), np.uint8)] if m.sa1 else []))
    k, base, ch, first, goals, bad = (None, None), None, None, {}, 0, []
    for i in range(n):
        k = nxt(p, k)
        if k is None:
            print("STOPPED at", i, p.w(SOMODE), hex(p.w(SFLAGS)))
            p.pic("stuck")
            break
        if not plain and k != (i % 5 + 1, 0):
            bad.append((i, k))
        now = look()
        if base is None:
            base, ch = now, np.zeros(len(now), bool)
        new = (now != base) & ~ch
        ch |= new
        if i > n // 3:
            for a in np.nonzero(new)[0]:
                first[int(a)] = (i, int(base[a]), int(now[a]))
        goals += p.force()
        if i in (9, 98, 99, 100, n - 1):
            p.e.run(120)
            p.pic(f"goal{i + 1}")
            print(i + 1, "score", p.score(), "period goals", [m.w(0x177E + 2 * j) for j in range(8)], "shots", [m.w(0x177A), m.w(0x177C)], "scoring list length", m.w(0x313A), m.w(0x313C), flush=True)
        if i % 10 == 9:
            lowload.breathe()
    print("attempts", n, "goals", goals, "score", p.score(), "rounds out of turn", bad, "mark", p.mark())
    print("bytes first changed late:", " ".join(f"{a:05X}@{i}:{x:02X}>{y:02X}" for a, (i, x, y) in sorted(first.items())))
    nxt(p, k)
    st = p.e.serialize()
    for _ in range(3):
        p.tap("START", 90)
        if p.paused():
            break
    p.pic("pause")
    base = p.e.serialize()
    for item in range(12):
        p.e.unserialize(base)
        for _ in range(item):
            p.tap("DOWN", 16)
        if item and p.w(PSITEM) == last:
            break
        last = p.w(PSITEM)
        p.tap("B", 200)
        p.pic(f"item{item}")
    p.e.unserialize(st)
    print("left:", quit_to_setup(p, up))


def watch(rom, out, up):
    p = P(rom, out)
    seen = []

    def step(n, what, hold=()):
        for _ in range(n):
            p.e.run(1, hold=list(hold))
            if p.mark() != "A5A5 A5A5":
                seen.append((what, p.mark(), p.w(0x1630), p.w(0x1632), p.w(PLAYMODE)))
                fill()

    def fill():
        for j in range(4):
            p.buf[p.o + j] = 0xA5
    print("in play after", into_play(p, (1, 0)))
    fill()
    step(300, "play")
    base = p.e.serialize()
    for item in range(16):
        p.e.unserialize(base)
        step(5, "pause", ["START"])
        step(90, "pause")
        for _ in range(item):
            step(5, "pause", ["DOWN"])
            step(12, "pause")
        if item and p.w(PSITEM) == last:
            break
        last = p.w(PSITEM)
        for b in ("B", "DOWN", "B", "START", "B"):
            step(5, f"item {item} {b}", [b])
            step(120, f"item {item} {b}")
    print("items", item)
    p.e.unserialize(base)
    for f in range(200000):
        if p.w(0x1630) >= 4:
            break
        if p.w(0x1632) > 90 and p.w(0x1632) < 0x8000:
            p.m.setw(0x1632, 90)
        step(1, "game", ["START"] if f % 600 < 6 and p.w(STOPPED) else [])
        if f % 3600 == 0:
            lowload.breathe()
    print("game over at", f, p.score(), "period", p.w(0x1630))
    step(1500, "end")
    print("changes", len(seen), seen[:12])


def attempts(rom, out, sides, n, mode):
    """Attempts really played in Practice or Shootout mode (the home team's only): a pad-1 shooter who skates in and shoots, or a pad-1 goalie who follows the puck; how far each
    goalie moved, goals, how each attempt ended."""
    pads = dict(home=(1, 0), away=(2, 0), none=(0, 0))[sides]
    p = P(rom, out)
    m = p.m
    if mode == "practice":
        practice(p, pads, 0)
    else:
        m.setw(OPTGOALIE, 1 if sides == "away" else 0)
        p.choose("Shootout")
        p.start(pads)
    k, rows = (None, None), []
    while len(rows) < n:
        if sides == "none":                       # nothing pressed at all
            for f in range(6000):
                if key(p) != k and p.attempt():
                    break
                p.e.run(1)
            k = key(p) if f < 5999 else None
        else:
            k = nxt(p, k)
        if k is None:
            print("no attempt", p.w(SOMODE), hex(p.w(SFLAGS)))
            break
        g = next(i for i in range(6, 12) if p.pos(i) == 0) if k[1] == 0 else None
        s0, far, last, f = sum(p.score()), 0, None, 0
        for f in range(1500):
            if sum(p.score()) != s0 or key(p) != k or (f > 60 and p.w(STOPPED)) or not p.w(SOMODE) & 0xFF:
                break
            hold = []
            if g is not None:
                x, y = s16(m.w(X + 2 * g)), s16(m.w(Y + 28))
                far += abs(x - last) if last is not None else 0
                last = x
                if sides == "home":
                    hold = ["UP"] if y < 175 else ["A", "RIGHT" if f // 40 % 2 else "LEFT"] if f % 30 <= 20 else []
                elif sides == "away":
                    px = s16(m.w(X + 28))
                    hold = ["RIGHT"] if px > x + 3 else ["LEFT"] if px < x - 3 else []
            p.e.run(1, hold=hold)
        if g is not None:
            rows.append((k[0], far, f, sum(p.score()) != s0))
    print(mode, sides, "goals", sum(r[3] for r in rows), "of", len(rows), "goalie moved", [r[1] for r in rows], "frames", [r[2] for r in rows], "goal", "".join("G" if r[3] else "-" for r in rows), "mark", p.mark())


def replays(rom, out, up):
    """Six Practice goals: frames of replay (sflags $0800) and the season-shootout mark ($7E:F0F0, which locks Exit Shootout and turns the injured-shooter skip on)."""
    p = P(rom, out)
    practice(p, (1, 0), 0)
    k, seen, lock, run = (None, None), 0, Counter(), p.e.run

    def each(n, **kw):                            # every frame looked at, whoever runs it
        nonlocal seen
        for _ in range(n):
            run(1, **kw)
            seen += bool(p.w(SFLAGS) & 0x800)
            lock[p.e.ram[0xF0F0]] += 1
    p.e.run = each
    for _ in range(7):
        k = nxt(p, k)
        p.e.run(20)
        p.force()
    print("goals", p.score(), "replay frames", seen, "$7E:F0F0", dict(lock), "goal mark", hex(p.buf[p.o - 4] | p.buf[p.o - 3] << 8))


def goalie(rom, out, up):
    """Pad 1 on the visitors: the pause menu's goalie line switched and switched back, an attempt or two after each; who LEFT / RIGHT moves."""
    p = P(rom, out)
    practice(p, (2, 0), 0)
    k = nxt(p, (None, None))
    p.e.run(20)
    print("start", p.w(GM2), who(p)["moved"][1])
    for turn in range(2):
        for _ in range(3):
            p.tap("START", 90)
            if p.paused():
                break
        for _ in range(12):                       # to the line that switches it
            st, v = p.e.serialize(), p.w(GM2)
            p.tap("B", 40)
            if p.w(GM2) != v and p.paused():
                break
            p.e.unserialize(st)
            p.tap("DOWN", 16)
        p.pic(f"switched{turn}")
        for _ in range(12):
            p.tap("UP", 12)
        p.tap("B", 60)
        print("switched", p.w(GM2), "paused", p.paused(), "same attempt", who(p)["moved"][1] if p.attempt() else None)
        for _ in range(2):
            p.force()
            k = nxt(p, k)
            p.e.run(20)
            print("  next attempt", k, p.w(GM2), who(p)["moved"][1])


def nopads(rom, out):
    """No pad on either team, nothing pressed: Practice (Shootout on a ROM without it)."""
    p = P(rom, out)
    ok = p.choose("Practice") or p.choose("Shootout")
    p.start((0, 0))
    print(p.name(), end=": ")
    last = None
    for f in range(12000):
        now = (p.w(SOMODE), p.w(ROUND), p.w(BATEAM), *p.score())
        if now != last:
            print(f, now, end="; ")
            last = now
        p.e.run(1)
    p.pic("end")
    print("end flags", hex(p.w(SFLAGS)))


def lines(rom, out, up):
    """Line Changes 0, 1, 2 before a Practice and before a Shootout left by Exit Game: what it is afterwards."""
    p = P(rom, out)
    for mode in ("Practice", "Shootout"):
        for v in (0, 1, 2):
            p.choose("Regular Season")
            p.m.setw(OPTLINE, v)
            p.choose(mode)
            p.start((1, 0))
            nxt(p, (None, None))
            p.e.run(30)
            r = quit_to_setup(p, up)
            print(mode, "line changes", v, "->", r["line"], r["name"], r["mark"])


def main():
    lowload.gentle()
    a = sys.argv[1:]
    up = int(next((x[5:] for x in a if x.startswith("--up=")), 0))
    a = [x for x in a if not x.startswith("--")]
    rom, out = a[1], Path(a[2])
    if a[0] == "menu":
        menu(rom, out)
    elif a[0] == "play":
        play(rom, out, a[3], int(a[4]) if len(a) > 4 else 12, up)
    elif a[0] == "attempts":
        attempts(rom, out, a[3], int(a[4]), a[5])
    elif a[0] == "replays":
        replays(rom, out, up)
    elif a[0] == "goalie":
        goalie(rom, out, up)
    elif a[0] == "nopads":
        nopads(rom, out)
    elif a[0] == "lines":
        lines(rom, out, up)
    elif a[0] == "after":
        after(rom, out, "plain" in a, up)
    elif a[0] == "season":
        season(rom, out, "plain" in a, up)
    elif a[0] == "long":
        long(rom, out, int(a[3]), "retail" in a, up)
    elif a[0] == "watch":
        watch(rom, out, up)


if __name__ == "__main__":
    main()
