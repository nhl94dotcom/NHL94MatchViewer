"""4-on-4 overtime (2026-12-04, NOSE4Web's builds of NHL '94 Genesis, NHL '95, SNES and SA-1), played. The computer on both sides,
penalties On (no offsides), 5-minute periods, line changes on (or off), the third period run out level into overtime.

play ROM OUTDIR [--off] [--playoff] [--seed N] [CASE ...]   each case from the same overtime in play. Penalties are put in the game's own
     penalty buffer and the box times shortened at the whistle; every game second and every draw: the count (tmap, the goalie in it), the men on the
     ice and their positions, the box. CASE:
     open  four whistles at even strength          one0 one1  a minor (home, visitors), the return, then a whistle
     two0 two1  two at one whistle                 seq0 seq1  two, a whistle apart          each  one each, the same time    eachd  one each, 14 s apart
     twoone  two and one                           three0 three1  three of one team, one a whistle
     ps ps0 ps1  a penalty shot (even; with a minor of the home / visiting team running)
     long  a minor, the return, 220 s of play without a whistle of ours, four times over (--reg: in the third period instead)
     hfight  a minor, then a fight whose man of that team is hurt ($112C) or not, in turn; carryh / carryu the same from the third period
     hsolo   the fight alone, one man hurt or nobody; hplay  a man hurt in play ($FFFD / $FFFC) or a hurt fighter whose time is up ($1000), with a minor on his team
     ffight  fights put in the penalty buffer (with an instigator, with a minor)
     rand  12 minutes of play with 1-3 men called every few seconds        fight  fights (a ROM with them), each followed until the box is empty
     carry0 carry1 carry2 carryf  a minor (two; a fight) from the third period: its own third period, so its own overtime
report OUTDIR ...   the draws and seconds against the rule: 4 a side, one fewer for each man in the box (at most two counted), and where a team would be
     under three, three and one more for the other team; in play the count may only rise, by one a man let out. Counts exclude a pulled goalie's."""
import json
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fights_4on4_check as F  # noqa: E402
import lowload  # noqa: E402
import skaters_95_snes_check as K  # noqa: E402

s16 = F.s16
MODEAT = {"G94": 0xD048, "G95": 0xCC4C, "SN": 0x34BC}


class G95(F.G95):
    def __init__(self, rom, seed, lines):
        K.G95.__init__(self, rom, seed, False)
        self.e.setw(0xCC5C, 0 if lines else 1)


class G94(F.G94):
    def __init__(self, rom, seed, lines):
        import gen_ot_check as O
        from emu import Emu
        e = self.e = Emu(str(rom))
        d = Path(rom).parent / "_boot"
        d.mkdir(exist_ok=True)
        O.to_setup(e, d)
        for a, v in ((0xD056, 2), (0xD058, 0 if lines else 1), (0xD050, 0)) + (((0xF080, 1),) if len(Path(rom).read_bytes()) > 1 << 20 else ()):
            e.setw(a, v)
        assert O.into_play(e), "never reached play"
        e.setl(0xD066, (0x2545F491 * (seed + 1)) & 0xFFFFFFFF or 1)
        self.sm = (0xC6CE, 0xCA32)
        self.cpu()


def make(rom, seed, lines, mode):
    c = F.system(rom)
    g = {F.G94: G94, F.G95: G95, F.SN: F.SN}[c](rom, seed, lines)
    g.kind = c.__name__
    put(g, MODEAT[g.kind], mode)
    return g


def put(g, a, v):
    (g.m if g.kind == "SN" else g.e).setw(a, v)


def get(g, a):
    return (g.m if g.kind == "SN" else g.e).w(a)


def shot_state(g):
    """A penalty shot being set up or taken."""
    return bool(g.m.w(0x1E9B)) if g.kind == "SN" else bool(g.e.w(0xC2F2 if g.kind == "G94" else 0xBEF8) & 0x0C00)


def underway(g):
    return bool(g.m.w(0x1E9B) and g.tmap(0) == 1) if g.kind == "SN" else bool(g.e.w(0xC2F2 if g.kind == "G94" else 0xBEF8) & 0x0400)


def penalty_shot(g, t):
    """The team t's carrier (or any skater) fouled: a penalty shot for him."""
    sh = max((k for k in range(6 * t, 6 * t + 6) if 1 <= g.pos(k) <= 5), key=lambda k: g.pos(k) == 4)          # the centre, or any skater without one
    d = next(k for k in range(6 - 6 * t, 12 - 6 * t) if g.pos(k) > 0)
    if g.kind == "SN":
        g.m.setw(0x1E8D, 2 * sh)
        g.call([d], 0x24)
        g.m.setw(0x15D4, g.m.w(0x15D4) | 8)
    else:
        fl, sk = (0xC2F2, None) if g.kind == "G94" else (0xBEF8, 0xD00A)
        if sk is None:
            import ps_table_test as P
            fl, sk = P.BA_PS_FLAGS, P.BA_SKTR
        g.e.setw(sk, sh)
        g.e.setw(fl, g.e.w(fl) | 0x0800)
        g.call([d], 0x2E)
    return sh, d


def hurt_fight(r, rnd, t, hurt, times=None):
    """A fight in the penalty buffer between the two teams; the fighter of team t gets the hurt word first."""
    g = r.g
    r.until(lambda: g.run_() and not g.penbuf(), 9000)
    ks = [rnd.choice([k for k in range(6 * q, 6 * q + 6) if 1 <= g.pos(k) <= 5]) for q in (0, 1)]
    r.times = times or [rnd.randrange(30, 50) for _ in range(2)]
    if hurt:
        g.setdst(t, g.e.b(g.rec(ks[t]) + 0x66), 0x112C)
    g.call([ks[0]], g.FIGHT)
    g.call([ks[1]], g.WIN)


def snap(g):
    s = [F.look(g, 0), F.look(g, 1)]
    return dict(clock=g.clock(), gsp=g.gsp(), t=[dict(tmap=q["tmap"], gk=q["gk"], on=q["on"], box=[(i, v) for i, v in q["box"]]) for q in s])


def spots(g):
    px, py = g.xy(14)
    return [[g.pos(k), g.xy(k)[0] - px, g.xy(k)[1] - py, int(k >= 6)] for k in range(12) if g.pos(k) >= 0] + [["puck", px, py]]


class Run:
    def __init__(self, g, out, tag):
        self.g, self.out, self.tag = g, out, tag
        self.rows, self.draws, self.ev = [], [], []
        self.was, self.last, self.idle, self.f, self.times, self.known = g.run_(), None, 0, 0, [], [set(g.boxlist(0)), set(g.boxlist(1))]
        self.top_up = True
        self.px = None
        if g.kind == "G94":
            import gen_long_power_play_check as LP
            self.px = lambda: LP.Game.pp_pixels(g)
            g.e.want_frame = True

    def step(self):
        g = self.g
        if self.f % 60 == 0:
            g.cpu()
            g.level()
            if self.top_up and g.run_() and g.clock() < 30:
                g.set_clock(280)
        g.e.run(1, hold=["START"] if self.idle > 900 and self.idle % 400 > 394 else [])
        self.f += 1
        run = g.run_()
        self.idle = 0 if run else self.idle + 1
        for t in (0, 1):
            L = set(g.boxlist(t))
            for i in sorted(L - self.known[t]):
                v = g.dst(t, i)
                if self.times and s16(v) > 0 and v & 0x7FF:
                    g.setdst(t, i, v & 0xF800 | self.times.pop(0))
                self.ev.append(["in", self.f, g.clock(), t, i, f"{v:04X}"])
            for i in sorted(self.known[t] - L):
                self.ev.append(["out", self.f, g.clock(), t, i, run, None])
            self.known[t] = L
        for x in self.ev[-6:]:
            if x[0] == "out" and x[6] is None and self.f >= x[1] + 40:
                x[6] = x[4] in [o[0] for o in F.look(g, x[3])["on"]]
        if run and not self.was:
            d = snap(g)
            d.update(f=self.f, spots=spots(g), ps=shot_state(g), run10=None)
            self.draws.append(d)
        if run and self.draws and self.f == self.draws[-1]["f"] + 10:
            self.draws[-1]["after"] = snap(g)
        self.was = run
        if run and g.clock() != self.last:
            self.last = g.clock()
            r = snap(g)
            r["ps"] = shot_state(g)
            if self.px:
                r["px"] = self.px()
            self.rows.append(r)
        return run

    def until(self, test, n=9000):
        for _ in range(n):
            if test():
                return True
            self.step()
        return False

    def play(self, secs):
        n = len(self.rows)
        return self.until(lambda: len(self.rows) >= n + secs and self.g.run_(), 60 * 60 * 4)

    def whistle(self):
        """Out of play called (never behind a waiting penalty: put there by hand it hangs the original NHL '95 too); on to the next draw."""
        n = len(self.draws)
        for _ in range(6):
            self.until(lambda: len(self.draws) > n or self.g.run_() and not self.g.penbuf(), 9000)
            if len(self.draws) == n:
                self.g.call([next(k for k in range(12) if self.g.pos(k) > 0)], self.g.WHISTLE)
            if self.until(lambda: len(self.draws) > n, 4000):
                return self.until(lambda: self.f > self.draws[-1]["f"] + 12 and self.g.run_(), 4000)
        return False

    def pens(self, who, times):
        """who: (team, how many) pairs, called at once; to the draw that follows."""
        g = self.g
        self.until(lambda: g.run_() and not g.penbuf(), 9000)
        ks = []
        for t, n in who:
            ks += [k for k in range(6 * t, 6 * t + 6) if 1 <= g.pos(k) <= 5][:n]
        self.times = list(times)
        n0 = [len(g.boxlist(0)), len(g.boxlist(1))]
        want = [n0[t] + sum(n for tt, n in who if tt == t) for t in (0, 1)]
        for _ in range(4):
            self.until(lambda: g.run_() and not g.penbuf(), 9000)      # behind a penalty on the SNES's penalty screen it stops the game for good
            g.call(ks)
            if self.until(lambda: len(g.boxlist(0)) >= want[0] and len(g.boxlist(1)) >= want[1], 4000):
                break
        n = len(self.draws)
        self.until(lambda: len(self.draws) > n and self.f > self.draws[-1]["f"] + 12, 9000)

    def empty(self):
        self.until(lambda: not self.g.boxlist(0) and not self.g.boxlist(1), 60 * 60 * 5)

    def pic(self, name):
        self.g.e.screenshot(self.out / f"{self.tag}_{name}.png")
        self.g.e.want_frame = self.px is not None
        self.f += 1

    def pics(self, name, n=8, gap=90):
        for j in range(n):
            self.until(lambda f0=self.f: self.f >= f0 + gap, gap + 2)
            s = [self.g.boxlist(t) for t in (0, 1)]
            self.ev.append(["pic", name, j, self.g.clock(), [[self.g.dst(t, i) & 0x7FF for i in s[t]] for t in (0, 1)]])
            self.pic(f"{name}{j}")


def case_(r, c, rnd):
    g = r.g
    if c == "open":
        for _ in range(4):
            r.play(rnd.randrange(2, 12))
            r.whistle()
    elif c[:3] in ("one", "two", "seq") and c != "twoone":
        t = int(c[3])
        if c[:3] == "one":
            r.pens([(t, 1)], [45])
        elif c[:3] == "two":
            r.pens([(t, 2)], [40, 56])
        else:
            r.pens([(t, 1)], [50])
            r.play(6)
            r.pens([(t, 1)], [60])
        r.pics("pp")
        if c[:3] != "one":
            r.until(lambda: len(g.boxlist(t)) == 1, 60 * 60 * 3)
            r.play(4)
            r.whistle()
        r.empty()
        r.play(5)
        r.whistle()
        r.play(4)
    elif c in ("each", "eachd", "twoone"):
        r.pens([(0, 2 if c == "twoone" else 1), (1, 1)], [40, 40] if c == "each" else [30, 44] if c == "eachd" else [30, 60, 40])
        r.pics("box", 4)
        r.empty()
        r.play(5)
        r.whistle()
        r.play(4)
    elif c[:5] == "three":
        t = int(c[5])
        for v in (60, 75, 90):
            r.pens([(t, 1)], [v])
            r.play(3)
        r.pics("pp", 4)
        for n in (2, 1, 0):
            r.until(lambda: len(g.boxlist(t)) <= n, 60 * 60 * 4)
            r.play(3)
            r.whistle()
        r.play(3)
    elif c[:2] == "ps":
        if len(c) > 2:
            r.pens([(int(c[2]), 1)], [60])
        for t in (0, 1):
            r.play(4)
            r.until(lambda: g.run_() and not g.penbuf() and any(g.pos(k) == 4 for k in range(6 * t, 6 * t + 6)), 4000)
            b = snap(g)
            w = penalty_shot(g, t)
            ok = r.until(lambda: underway(g), 5000)
            low = snap(g)
            r.pic(f"shot{t}")
            r.until(lambda: not shot_state(g), 9000)
            r.until(lambda: g.run_() and g.tmap(0) > 1, 9000)
            r.until(lambda f0=r.f: r.f > f0 + 30, 40)
            r.ev.append(["ps", w, ok, b, low, snap(g)])
            if g.gsp() > 3:
                return
        r.play(4)
        r.empty()
        r.whistle()
    elif c == "rand":
        while len(r.rows) < 700 and g.gsp() == 3:
            r.play(rnd.randrange(2, 12))
            r.until(lambda: g.run_() and not g.penbuf(), 9000)
            t = rnd.randrange(2)
            r.times = [rnd.randrange(8, 76) for _ in range(12)]
            if len(g.boxlist(0)) + len(g.boxlist(1)) < 5 and len(g.boxlist(t)) < 3:
                sk = [k for k in range(6 * t, 6 * t + 6) if 1 <= g.pos(k) <= 5]
                n = rnd.choice((1, 1, 1, 2))
                g.call(rnd.sample(sk, min(n, len(sk))))
            else:
                g.call([next(k for k in range(12) if g.pos(k) > 0)], g.WHISTLE)
            r.until(lambda: not g.run_(), 1500)
    elif c == "long":
        for n in range(4):
            r.pens([(n % 2, 1)], [20])
            r.empty()
            r.play(220)
            r.whistle()
    elif c == "ffight":
        for n in range(12):
            r.until(lambda: g.run_() and not g.penbuf() and not g.boxlist(0) and not g.boxlist(1), 60 * 60 * 5)
            r.play(2)
            r.until(lambda: g.run_() and not g.penbuf(), 9000)
            a, b = [rnd.sample([k for k in range(6 * t, 6 * t + 6) if 1 <= g.pos(k) <= 5], 2) for t in (0, 1)]
            who = [(g.FIGHT, a[0]), (g.WIN, b[0])] + ([(g.INST, a[1])] if n % 3 == 1 else [(g.MINOR, b[1])] if n % 3 == 2 else [])
            r.times = [rnd.randrange(16, 60) for _ in range(4)]
            for j, (code, k) in enumerate(who):
                g.call([k], code)
            nd = len(r.draws)
            r.until(lambda: len(r.draws) > nd and r.f > r.draws[-1]["f"] + 12, 9000)
            r.ev.append(["ffight", r.f, who, snap(g)])
            if n % 2:
                r.play(3)
                r.whistle()
            r.empty()
            r.play(4)
            r.whistle()
    elif c == "hfight":
        # a team's minor in the box, then a fight; one of that team's men hurt in it every other time ($112C, as the fighting patch writes it)
        for n in range(8):
            r.until(lambda: g.run_() and not g.penbuf() and not g.boxlist(0) and not g.boxlist(1), 60 * 60 * 5)
            r.play(2)
            r.until(lambda: g.run_() and not g.penbuf(), 9000)
            t, hurt = n // 2 % 2, n % 2 == 0
            r.pens([(t, 1)], [60])
            hurt_fight(r, rnd, t, hurt)
            nd = len(r.draws)
            r.until(lambda: len(r.draws) > nd and r.f > r.draws[-1]["f"] + 12, 9000)
            r.ev.append(["hfight", r.f, [t, hurt], snap(g)])
            r.play(3)
            r.whistle()
            r.empty()
            r.play(4)
            r.whistle()
    elif c == "hsolo":
        # nobody in the box, then a fight with one man hurt (either team's) or nobody, in turn
        for n in range(8):
            r.until(lambda: g.run_() and not g.penbuf() and not g.boxlist(0) and not g.boxlist(1), 60 * 60 * 5)
            r.play(2)
            t, hurt = n // 2 % 2, n % 2 == 0
            hurt_fight(r, rnd, t, hurt)
            nd = len(r.draws)
            r.until(lambda: len(r.draws) > nd and r.f > r.draws[-1]["f"] + 12, 9000)
            r.ev.append(["hsolo", r.f, [t, hurt], snap(g)])
            r.play(3)
            r.whistle()
            r.empty()
            r.play(4)
            r.whistle()
    elif c == "hplay":
        # a man out: hurt in play for the period / the game ($FFFD / $FFFC) or a hurt fighter whose time is up ($1000), put on a bench man, and a minor on his team, then one on the other too
        for n in range(6):
            r.until(lambda: g.run_() and not g.penbuf() and not g.boxlist(0) and not g.boxlist(1), 60 * 60 * 5)
            r.play(2)
            t = n % 2
            on = [o[0] for o in F.look(g, t)["on"]]
            i = next(i for i in range(5, 20) if i not in on and g.dst(t, i) == 0xFFFE)
            g.setdst(t, i, (0xFFFD, 0x1000, 0xFFFC)[n % 3])
            r.pens([(t, 1)] + ([(1 - t, 1)] if n >= 4 else []), [40, 50])
            r.ev.append(["hplay", r.f, [t, i, f"{g.dst(t, i):04X}"], snap(g)])
            r.play(3)
            r.whistle()
            r.empty()
            r.play(4)
            r.whistle()
            r.ev.append(["hplay after", r.f, [t, i, f"{g.dst(t, i):04X}"], snap(g)])
            g.setdst(t, i, 0xFFFE)
    elif c == "fight":
        for n in range(5):
            buf = []

            def test():
                g.want(not buf, None)
                p = [x for x in g.penbuf() if x[0] in (g.FIGHT, g.WIN, g.INST)]
                if p and p not in buf:
                    buf.append(p)
                return bool(buf) and len(g.boxlist(0)) + len(g.boxlist(1)) > 0 and g.run_()
            r.times = [rnd.randrange(20, 70) for _ in range(6)]
            got = r.until(test, 60 * 60 * 25)
            g.want(False, None)
            r.ev.append(["fight", r.f, got, buf[-1:] and buf[-1], snap(g)])
            if not got:
                return
            if n < 2:
                r.pics(f"fight{n}_", 4)
            if n % 2:
                r.play(3)
                r.whistle()
            r.empty()
            r.play(4)
            r.whistle()
            r.play(3)


def to_ot(r, carry):
    g = r.g
    F.wait(g, g.run_, 9000)
    g.set_clock(200, 2)
    g.level()
    r.f = 0
    if carry in ("hurt", "unhurt"):
        r.pens([(1, 1)], [110])
        hurt_fight(r, random.Random(r.f), 1, carry == "hurt", [100, 100])
        r.until(lambda: len(g.boxlist(1)) > 1 and g.boxlist(0) and g.run_(), 9000)
    elif carry == "fight":
        r.until(lambda: g.run_() and not g.penbuf(), 9000)
        r.times = [100, 110]
        g.call([next(k for k in range(6) if g.pos(k) > 0)], g.FIGHT)
        g.call([next(k for k in range(6, 12) if g.pos(k) > 0)], g.WIN)
        r.until(lambda: g.boxlist(0) and g.boxlist(1) and g.run_(), 9000)
    elif carry:
        r.pens([carry], [100, 110])
    r.play(1)
    r.draws.clear()
    r.top_up = False
    g.set_clock(2)
    for i in range(60000):
        if g.gsp() == 3 and g.run_():
            r.top_up = True
            break
        if i % 60 == 0:
            g.cpu()
            g.level()
        r.step()
    return g.gsp() == 3


def play(rom, out, cases, lines, mode, seed, reg=False):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    name = Path(rom).stem
    sfx = f"{'on' if lines else 'off'}{'_po' if mode else ''}{'_reg' if reg else ''}_{seed}"
    log = out / f"{name}_{sfx}.jsonl"
    g = make(rom, seed, lines, mode)
    base0 = g.e.serialize()
    base = first = None
    for c in cases:
        carry = {"carry0": (0, 1), "carry1": (1, 1), "carry2": (0, 2), "carryf": "fight", "carryh": "hurt", "carryu": "unhurt"}.get(c)
        if carry or base is None:
            g.e.unserialize(base0)
            r = Run(g, out, f"{name}_{sfx}_{c}")
            if reg:
                r.until(g.run_, 9000)
                g.set_clock(250, 2)
                r.step()
                ok = True
            else:
                ok = to_ot(r, carry)
            r.rows.clear()
            r.draws[:-1] = []
            r.ev.append(["overtime", ok, g.gsp(), g.clock(), get(g, MODEAT[g.kind])])
            r.until(lambda: r.draws and r.f > r.draws[-1]["f"] + 12, 100)
            if ok:
                r.pic("draw")
            if carry:
                r.pics("pp", 6)
                r.empty()
                r.play(4)
                r.whistle()
            else:
                base, first = g.e.serialize(), r.draws[:]
        if not carry:
            g.e.unserialize(base)
            r = Run(g, out, f"{name}_{sfx}_{c}")
            r.draws = first[:] if c == "open" else []
            case_(r, c, random.Random(f"{c}{seed}"))
        with open(log, "a") as fh:
            fh.write(json.dumps(dict(reg=reg, rom=name, lines=lines, mode=mode, seed=seed, case=c, frames=r.f, gsp=g.gsp(), draws=r.draws, rows=r.rows, ev=r.ev)) + "\n")
        print(name, sfx, c, "frames", r.f, "draws", len(r.draws), "seconds", len(r.rows), "gsp", g.gsp(), flush=True)
        lowload.breathe()


def counted(q):
    return sum(1 for _, v in q["box"] if 0 < v < 0x8000 and v & 0x7FF and not v & 0x4000)


def rule(d, full=4):
    """Skaters a side at a draw."""
    n = [full - min(2, counted(q)) for q in d["t"]]
    up = max(0, 3 - min(n))
    return [x + up for x in n]


def faults(d, want=None):
    out = []
    for t, q in enumerate(d["t"]):
        who, ps = [x[0] for x in q["on"]], [x[1] for x in q["on"]]
        if len(who) != q["tmap"]:
            out.append("on the ice not the count")
        if q["gk"] >= 0 and 0 not in ps:
            out.append("no goalie")
        if q["gk"] >= 0 and len(set(ps)) < len(ps):
            out.append("two at one position")
        if len(set(who)) < len(who):
            out.append("the same man twice")
        if set(who) & {i for i, _ in q["box"]}:
            out.append("boxed man on the ice")
        if want and q["tmap"] - 1 != want[t]:
            out.append("not the rule")
    return sorted(set(out))


POSN = {0: "G", 1: "LD", 2: "RD", 3: "LW", 4: "C", 5: "RW", 6: "EA"}
men = lambda q: " ".join(sorted(POSN.get(x[1], "?") for x in q["on"] if x[1]))
boxes = lambda q: ",".join(str(v & 0x7FF) + ("c" if v & 0x4000 else "") for _, v in q["box"]) or "-"


def report(dirs):
    import gen_long_power_play_check as LP
    by = {}
    for d in dirs:
        for f in sorted(Path(d).glob("*.jsonl")):
            for x in open(f):
                r = json.loads(x)
                by.setdefault((r["rom"] + (" REGULATION" if r.get("reg") else ""), bool(r["mode"])), []).append(r)
    for (rom, po), R in by.items():
        full = 5 if po and "season" in rom or "REGULATION" in rom else 4
        D = [(r, d) for r in R for d in r["draws"] if d["t"][0]["tmap"] > 1]
        print()
        print(f"===== {rom}{' PLAYOFFS' if po else ''}: {len(R)} runs, {len(D)} draws, {sum(len(r['rows']) for r in R)} s of play; cases {dict(Counter(r['case'] for r in R))}")
        C, M, bad, play_, off = Counter(), Counter(), Counter(), Counter(), Counter()
        for r, d in D:
            w = rule(d, full)
            got = [q["tmap"] - 1 for q in d["t"]]
            C[f"box {counted(d['t'][0])}/{counted(d['t'][1])}: {got[0]} on {got[1]}" + ("" if w == got else f"  (rule {w[0]} on {w[1]})")] += 1
            for q in d["t"]:
                if q["gk"] >= 0:
                    M[men(q)] += 1
            for x in faults(d):
                bad[x] += 1
                if bad[x] <= 4:
                    print("   DRAW", r["case"], r["seed"], d["clock"], x, [(q["tmap"], q["gk"], men(q), boxes(q)) for q in d["t"]])
        for k, n in sorted(C.items()):
            print(f"   {k}: {n}")
        print("   men at the draws:", dict(M))
        print("   draws with a fault:", dict(bad))
        for r in R:
            for x in r["rows"]:
                if x["t"][0]["tmap"] == 1 or x.get("ps"):
                    play_["penalty shot"] += 1
                    continue
                f = faults(x)
                play_[" / ".join(f) or "right"] += 1
                if f:
                    off[tuple(f)] += 1
                    if off[tuple(f)] <= 4:
                        print("   PLAY", r["case"], r["seed"], x["clock"], f, [(q["tmap"], q["gk"], men(q), boxes(q)) for q in x["t"]])
        print("   seconds of play:", dict(play_))
        E = Counter()
        for r in R:
            for x in r["ev"]:
                if x[0] == "out":
                    E[("let out in play" if x[5] else "let out at a stoppage") + (", on the ice" if x[6] else ", not on the ice")] += 1
        print("   boxes:", dict(E))
        for r in R:
            if r["case"].startswith("carry") or r["case"] == "open":
                d = r["draws"][0] if r["draws"] else None
                if d:
                    print(f"   overtime opens ({r['case']}, seed {r['seed']}, lines {'on' if r['lines'] else 'off'}):", " v ".join(f"{men(q)} [{boxes(q)}]" for q in d["t"]), "spots", [(POSN[a], x, y) for a, x, y, t in d["spots"][:-1] if a and not t], [(POSN[a], x, y) for a, x, y, t in d["spots"][:-1] if a and t])
            for x in r["ev"]:
                if x[0] == "ps":
                    print(f"   penalty shot {r['case']}: set up {x[2]}", [[(q["tmap"], boxes(q)) for q in y["t"]] for y in x[3:]])
        G = [x for r in R for x in r["rows"] if x.get("px")]
        if G:
            for _ in range(2):
                for x in G:
                    one_ = [v for q in x["t"] for _, v in q["box"]]
                    if len(one_) == 1 and "0008000000080000" in x["px"] and x["px"].index("0008000000080000") < 6:
                        i, v = x["px"].index("0008000000080000"), one_[0] & 0x7FF
                        for j, c in ((i - 1, v // 60), (i + 1, v % 60 // 10), (i + 2, v % 10)):
                            if c in (5, 6):
                                LP.GLYPH.setdefault(x["px"][j], str(c))
            K_, ex = Counter(), []
            for r in R:
                prev, n = None, 0
                for x in r["rows"]:
                    key = [(q["tmap"], [i for i, _ in q["box"]]) for q in x["t"]]
                    n = n + 1 if key == prev else 0
                    prev = key
                    if n < 4 or not x.get("px"):
                        continue
                    row = [x["clock"]] + [(q["tmap"], len(q["on"]), [(i, v & 0x7FF, v >> 12) for i, v in q["box"]]) for q in x["t"]]
                    w, s_ = F.level(row), LP.shown(x["px"])
                    up = x["t"][0]["tmap"] != x["t"][1]["tmap"]
                    res = "none" if s_ is None else "right" if w is not None and abs(w - s_) <= 1 else "wrong"
                    K_[f"{'uneven' if up else 'even'}, boxes {counted(x['t'][0])}/{counted(x['t'][1])}, clock {res}"] += 1
                    if res == "wrong" and len(ex) < 12:
                        ex.append((r["case"], x["clock"], "shown", s_, "level in", w, row[1:]))
            print("   power play clock:", dict(sorted(K_.items())))
            for x in ex:
                print("      ", x)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "report":
        report(a[1:])
    if a[0] == "play":
        lowload.gentle()
        opt = [x for x in a if x.startswith("--")]
        seed = int(a[a.index("--seed") + 1]) if "--seed" in a else 0
        if "--seed" in a:
            del a[a.index("--seed"):a.index("--seed") + 2]
        a = [x for x in a if not x.startswith("--")]
        play(a[1], a[2], a[3:], "--off" not in opt, 2 if "--playoff" in opt else 0, seed, "--reg" in opt)
