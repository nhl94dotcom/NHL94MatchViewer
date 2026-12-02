"""NOSE4Web's "never fewer than three skaters" on NHL '95 (Genesis) and its SNES 3-on-3 overtime (2026-12-02; NHL '94's
test is gen_skaters_check.py). NHL '95: setpersonel's second loop ($83754, or the 3-on-3 code's copy) stops after the
team's six objects, releasepl ($89640) leaves when tmap is 6. SNES: a team's overtime count no longer loses its boxed
players.

count ROM OUT                 (NHL '95) a scratch copy whose substitute write at $8376E is counted in free RAM: $F904 all,
                              $F900 outside the team's six objects, $F908 over a taken object
model                         the two NHL '95 searches and the SNES one over every state of six objects
games ROM OUT.jsonl N [ot|reg] [FIRST]   computer games; every few seconds of play 1-3 skaters of one team are called
                              (through the penalty buffer), each new box time set to 8-75 s; at every restart and every
                              second in play: the players on the ice against tmap, positions, doubles, the box
force ROM OUT.jsonl [ot|reg] [PNGDIR]    two, three or four of a team called, one or two a whistle: the restart with them
                              all in the box, the substitutes' movement, then the times set short (two: the same second) and the returns
guard ROM OUT                 (SNES) a scratch copy whose releasepl leaves when tmap is 6, as the Genesis fix does
full ROM OUT.jsonl            releasepl with tmap 6 and the team full: a bench player put in the box list with 3 s left
report JSONL ...              sums

A .bin is NHL '95, .smc / .sfc SNES. Penalties On (no offsides), line changes on, the computer on both sides."""
import json
import random
import struct
import sys
from collections import Counter
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lowload  # noqa: E402

s16 = lambda v: v - 65536 if v & 0x8000 else v
CODE = bytes.fromhex("4A280061" "6B04" "5278F908" "117440060060" "2F00" "3008" "906A0022" "6506" "0C400300" "650C"
                     "5278F900" "31C8F902" "31CAF906" "5278F904" "201F" "4E75")


def count(src, dst):
    b, at = bytearray(Path(src).read_bytes()), 0x1FF000
    assert b[0x8376E:0x83774] == bytes.fromhex("117440060060") and set(b[at:at + len(CODE)]) == {255}
    b[at:at + len(CODE)] = CODE
    b[0x8376E:0x83774] = b"\x4e\xb9" + struct.pack(">I", at)
    Path(dst).write_bytes(b)


class G95:
    HOOK, WHISTLE, ROLL = 0x1E, 0x0A, None

    def __init__(self, rom, seed, ot):
        import gen95_3on3_check as T
        self.T, self.e = T, T.Emu(rom)
        e = self.e
        T.F.to_setup(e)
        for o, v in ((3, 0), (6, 2), (7, 0)):                        # 5 minutes, penalties but off-sides, line changes
            e.setb(T.F.ROW + o, v)
        e.run(6, hold=["START"]); e.run(300); e.run(6, hold=["START"]); e.run(1860)
        for _ in range(6):
            e.run(6, hold=["START"]); e.run(300)
        e.setl(T.SEED, (0x2545F491 * (seed + 1)) & 0xFFFFFFFF or 1)
        for a in range(0xF900, 0xF90A, 2):
            e.setw(a, 0)
        self.sm = (T.TEAMS[0], T.TEAMS[1])
        if ot:
            e.setw(T.GSP, 2); self.level(); e.setw(T.CLOCK, 2)

    def level(self):
        for a in self.T.SCORE:
            self.e.setw(a, 0)

    gsp = lambda s: s.e.w(s.T.GSP)
    clock = lambda s: s.e.w(s.T.CLOCK)
    run_ = lambda s: not s.T.stopped(s.e) and s.clock() > 0
    cpu = lambda s: s.T.cpu(s.e)
    pos = lambda s, k: s16(s.e.w(s.T.G.rec(k) + 0x34))
    idx = lambda s, k: s.e.b(s.T.G.rec(k) + 0x66)
    xy = lambda s, k: (s16(s.e.w(s.T.G.rec(k))), s16(s.e.w(s.T.G.rec(k) + 0x14)))
    tmap = lambda s, t: s.e.w(s.sm[t] + 0x24)
    settmap = lambda s, t, v: s.e.setw(s.sm[t] + 0x24, v)
    goalie = lambda s, t: s16(s.e.w(s.sm[t] + 0x26))
    dst = lambda s, t, i: s.e.w(s.sm[t] + 0x68 + 2 * i)
    setdst = lambda s, t, i, v: s.e.setw(s.sm[t] + 0x68 + 2 * i, v)
    counters = lambda s: [s.e.w(a) for a in (0xF900, 0xF904, 0xF908)]
    seed = lambda s, v: s.e.setl(s.T.SEED, v & 0xFFFFFFFF or 1)

    def boxlist(s, t):
        out = []
        for j in range(26):
            v = s.e.b(s.sm[t] + 0x9C + j)
            if v & 0x80:
                break
            out.append(v // 2)
        return out

    def setboxlist(s, t, L):
        for j, v in enumerate(L):
            s.e.setb(s.sm[t] + 0x9C + j, 2 * v)
        s.e.setb(s.sm[t] + 0x9C + len(L), 0xFF)

    def call(s, ks, code=None):
        for i, k in enumerate(ks):
            s.e.setw(s.T.F.PENBUF + 2 * i, (code or s.HOOK) << 8 | k)
        s.e.setw(s.T.F.PENBUF + 2 * len(ks), 0)
        if not code:
            s.e.setb(0xBF06, s.e.b(0xBF06) | 2 << (ks[0] >= 6))      # sflags9: a penalty pending


class SN:
    HOOK, WHISTLE = 0x20, 0x0A

    def __init__(self, rom, seed, ot):
        import snes_3on3_ot_check as T
        self.T = T
        d = Path(rom).parent / "_boot"
        d.mkdir(exist_ok=True)
        self.e, self.m = T.boot(rom, 0, d)
        m = self.m
        assert m is not None, "never reached play"
        m.setw(T.OPTPEN, 2); m.setw(T.OPTLINE, 1); m.setw(T.PLAYMODE, 0)
        self.seed(0x9E377F4A * (seed + 1))
        if ot:
            m.setw(T.GSP, 2); self.level(); m.setw(T.CLOCK, 2)

    def level(self):
        for p in range(4):
            self.m.setw(self.T.GOALS_P + 4 * p, 0); self.m.setw(self.T.GOALS_P + 4 * p + 2, 0)

    gsp = lambda s: s.m.w(s.T.GSP)
    clock = lambda s: s.m.w(s.T.CLOCK)
    run_ = lambda s: s.m.w(s.T.STOPPED) == 0 and s.clock() > 0
    cpu = lambda s: s.T.cvc.computer_only(s.m)
    pos = lambda s, k: s16(s.m.w(0x0F43 + 2 * k))
    idx = lambda s, k: s.m.w(0x12A3 + 2 * k) & 0xFF
    xy = lambda s, k: (s16(s.m.w(0x0D55 + 2 * k)), s16(s.m.w(0x0DB7 + 2 * k)))
    tmap = lambda s, t: s.m.w(0x17A6 + 2 * t)
    settmap = lambda s, t, v: s.m.setw(0x17A6 + 2 * t, v)
    goalie = lambda s, t: s16(s.m.w(0x17AA + 2 * t))
    dst = lambda s, t, i: s.m.w(0x1852 + 0x34 * t + 2 * i)
    setdst = lambda s, t, i, v: s.m.setw(0x1852 + 0x34 * t + 2 * i, v)
    counters = lambda s: [0, 0, 0]

    def seed(s, v):
        s.m.setw(0x792, v & 0xFFFF or 1); s.m.setw(0x794, v >> 16 & 0xFFFF or 1)

    def lb(s, a, v=None):
        w = s.m.w(a)
        if v is None:
            return w & 0xFF
        s.m.setw(a, w & 0xFF00 | v)

    def boxlist(s, t):
        out = []
        for j in range(26):
            v = s.lb(0x18BA + 0x1A * t + j)
            if v & 0x80:
                break
            out.append(v // 2)
        return out

    def setboxlist(s, t, L):
        for j, v in enumerate(L):
            s.lb(0x18BA + 0x1A * t + j, 2 * v)
        s.lb(0x18BA + 0x1A * t + len(L), 0xFF)

    def call(s, ks, code=None):
        for i, k in enumerate(ks):
            s.m.setw(0x15DE + 2 * i, k << 8 | (code or s.HOOK))
        s.m.setw(0x15DE + 2 * len(ks), 0)


def state(g, t):
    R = range(6 * t, 6 * t + 6)
    on = [(k, g.pos(k), g.idx(k)) for k in R if g.pos(k) >= 0]
    box = {i: g.dst(t, i) & 0x7FF for i in range(26) if 0 < s16(g.dst(t, i)) and g.dst(t, i) & 0x7FF}
    return dict(tmap=g.tmap(t), goalie=g.goalie(t), on=on, box=box, list=g.boxlist(t), objs=[(g.idx(k), g.pos(k)) for k in R])


def both(g):
    return dict(clock=g.clock(), gsp=g.gsp(), cnt=g.counters(), teams=[state(g, 0), state(g, 1)])


def faults(s):
    out = []
    for t, q in enumerate(s["teams"]):
        n, ps, who = len(q["on"]), [o[1] for o in q["on"]], [o[2] for o in q["on"]]
        sk = n - (0 in ps)
        if n != q["tmap"]:
            out.append(f"on {n - q['tmap']:+d}")
        if sk < 3:
            out.append(f"{sk} skaters")
        if sk > 5 + (q["goalie"] < 0):
            out.append(f"{sk} skaters")
        if len(set(who)) < n or (q["goalie"] >= 0 and len(set(ps)) < n):
            out.append("double")
        if any(w in {int(x) for x in q["box"]} for w in who):
            out.append("boxed on ice")
        if q["goalie"] >= 0 and 0 not in ps:
            out.append("no goalie")
    return out


def wait(g, f, n, press=True):
    for i in range(n):
        if f():
            return True
        if i % 60 == 0:
            g.cpu()
        g.e.run(1, hold=["START"] if press and i % 400 > 394 and i > 400 and not g.run_() else [])
    return False


def make(rom, seed=0, ot=False):
    g = (G95 if str(rom).lower().endswith(".bin") else SN)(str(rom), seed, ot)
    if ot:
        assert wait(g, lambda: g.gsp() == 3 and g.run_(), 40000), "no overtime"
    else:
        assert wait(g, g.run_, 9000), "no play"
    g.e.run(60)
    return g


def games(rom, out, n, ot, first=0):
    for seed in range(first, first + n):
        g, rnd = make(rom, seed, ot), random.Random(seed)
        R = dict(rom=Path(rom).stem, mode="games", ot=ot, seed=seed, restarts=[], play=Counter(), bad=[], calls=0, frames=0)
        end, per = (4, 3) if ot else (3, 0)
        was, last, next_call, team, known = True, None, g.clock() - 4, rnd.randrange(2), [set(), set()]
        idle = 0
        while R["frames"] < 60 * 60 * 14 and len(R["restarts"]) < 60:
            if R["frames"] % 60 == 0:
                g.cpu(); g.level()
            if g.gsp() >= end or g.gsp() < per:
                break
            run = g.run_()
            g.e.run(1, hold=["START"] if not run and idle % 500 > 493 else [])
            R["frames"] += 1
            idle = 0 if run else idle + 1
            if ot and run and g.clock() < 20:                       # overtime kept going: its length isn't the question
                (g.e.setw if isinstance(g, G95) else g.m.setw)(g.T.CLOCK, 200)
                next_call = 195
            for t in (0, 1):
                L = set(g.boxlist(t))
                if not run:
                    for i in L - known[t]:
                        if g.dst(t, i) & 0x7FF and s16(g.dst(t, i)) > 0:
                            g.setdst(t, i, g.dst(t, i) & 0xF800 | rnd.randrange(8, 76))
                known[t] = L
            if run and not was:
                g.e.run(10); R["frames"] += 10
                if not g.run_():
                    was = False
                    continue
                s = both(g); f = faults(s)
                R["restarts"].append([[q["tmap"], len(q["on"]), len(q["list"]), sum(o[1] > 0 for o in q["on"]), sorted(o[1] for o in q["on"])] for q in s["teams"]] + [f, s["cnt"]])
                if f:
                    R["bad"].append(dict(at="restart", f=f, s=s))
                last = None
            was = run
            if run and g.clock() != last:
                last = g.clock()
                s = both(g); f = faults(s)
                R["play"][" / ".join(f) or "right"] += 1
                if f and len(R["bad"]) < 40:
                    R["bad"].append(dict(at="play", f=f, s=s))
                if last <= next_call or next_call - last < -100:
                    if rnd.random() < .25:
                        team = 1 - team
                    sk = [k for k in range(6 * team, 6 * team + 6) if 1 <= g.pos(k) <= 5]
                    if len(g.boxlist(team)) < 6 and sk:
                        g.call(rnd.sample(sk, min(len(sk), rnd.choice((1, 1, 2, 2, 3)))))
                        R["calls"] += 1
                    next_call = last - rnd.randrange(5, 14)
        R["end"] = both(g)["cnt"]
        with open(out, "a") as fh:
            fh.write(json.dumps(R) + "\n")
        print(R["rom"], seed, "restarts", len(R["restarts"]), "with a fault", sum(bool(r[2]) for r in R["restarts"]), dict(R["play"]), "calls", R["calls"], "counters", R["end"], flush=True)
        lowload.breathe()


def force(rom, out, ot, png=None):
    for seed in range(3, 15):                                        # a start whose overtime lasts through the four bases
        g, bases = make(rom, seed, ot), []
        for k in range(4):
            wait(g, g.run_, 9000); g.e.run(40 + 50 * k if ot else 150 + 90 * k); wait(g, g.run_, 9000)
            if g.gsp() != (3 if ot else 0):
                break
            bases.append(bytes(g.e.serialize()))
        if len(bases) == 4:
            break
    assert len(bases) == 4, "no overtime long enough"
    for n, times in ((2, (7, 7)), (3, (7, 7, 6)), (4, (9, 9, 6, 6)), (3, (14, 6, 8))):   # the last: the second served before the first
        for t in (0, 1):
            for b, st in enumerate(bases):
                g.e.unserialize(st); g.cpu(); g.seed(0x2545F491 * (b * 7 + t + n + 1))
                row = dict(rom=Path(rom).stem, mode="force", ot=ot, n=n, times=times, team=t, base=b, called=[], restarts=[])
                while len(row["called"]) < n:
                    sk = [k for k in range(6 * t, 6 * t + 6) if 1 <= g.pos(k) <= 5][:min(2, n - len(row["called"]))]
                    who = [g.idx(k) for k in sk]
                    g.level(); g.call(sk)
                    if not wait(g, lambda: not g.run_(), 3000) or not wait(g, g.run_, 9000):
                        row["stuck"] = True
                        break
                    g.e.run(10); row["called"] += who
                    s = both(g); row["restarts"].append(dict(s=s, f=faults(s)))
                if row.get("stuck") or sorted(g.boxlist(t)) != sorted(row["called"]):
                    row["other"] = g.boxlist(t)
                s = both(g)
                kk = [o[0] for o in s["teams"][t]["on"] if o[1] > 0]
                who = {k: g.idx(k) for k in kk}
                p0, far = {k: g.xy(k) for k in kk}, Counter()
                for i, p in enumerate(g.boxlist(t)):
                    if i < len(times) and "other" not in row:
                        g.setdst(t, p, g.dst(t, p) & 0xF800 | times[i])
                if png:
                    g.e.want_frame = True; g.e.run(1); g.e.want_frame = False
                    g.e.screenshot(Path(png) / f"{Path(rom).stem}_{'ot' if ot else 'reg'}_{n}_{t}_{b}.png")
                row["secs"], last = [], None
                for f in range(4000):
                    if not g.run_() or len(row["secs"]) > max(times) + sum(times[2:]) + 3:
                        break
                    g.e.run(1)
                    if f < 150:
                        for k in kk:
                            far[k] = max(far[k], abs(g.xy(k)[0] - p0[k][0]) + abs(g.xy(k)[1] - p0[k][1]))
                    if g.clock() != last:
                        last = g.clock(); s = both(g)
                        row["secs"].append([s["teams"][t]["tmap"], len(s["teams"][t]["on"]), len(s["teams"][t]["list"]), s["teams"][1 - t]["tmap"], len(s["teams"][1 - t]["on"]), faults(s)])
                row["moved"] = {str(who[k]): far[k] for k in kk}
                row["served_on_ice"] = [p in [g.idx(k) for k in range(6 * t, 6 * t + 6) if g.pos(k) >= 0] for p in row["called"]]
                row["left"] = g.boxlist(t)
                if g.run_():
                    g.call([next(k for k in range(6 * (1 - t), 6 * (1 - t) + 6) if g.pos(k) > 0)], g.WHISTLE)
                    wait(g, lambda: not g.run_(), 1500)
                row["resumed"] = wait(g, g.run_, 9000); g.e.run(10)
                s = both(g); row["next"] = dict(s=s, f=faults(s))
                with open(out, "a") as fh:
                    fh.write(json.dumps(row) + "\n")
                r = row["restarts"][-1]["s"]["teams"][t] if row["restarts"] else {}
                print(row["rom"], "ot" if ot else "reg", n, t, b, "restart tmap", r.get("tmap"), "on", len(r.get("on", [])), "box", len(r.get("list", [])), "faults", row["restarts"][-1]["f"] if row["restarts"] else "-",
                      "secs", [x[:3] for x in row["secs"]][::4], "next", row["next"]["f"], row.get("other", ""), flush=True)
                lowload.breathe()


def full(rom, out, png=None):
    g = make(rom, 5, False)
    for trial in range(12):
        t = trial % 2
        ok = wait(g, lambda: g.run_() and all(g.tmap(u) == 6 and len(state(g, u)["on"]) == 6 for u in (0, 1)) and g.clock() > 30, 30000)
        if not ok:
            break
        g.e.run(40 + 29 * trial)
        if not g.run_() or len(state(g, t)["on"]) != 6 or g.boxlist(t):
            continue
        on = {g.idx(k) for k in range(6 * t, 6 * t + 6)}
        p = next(i for i in range(6 + trial % 5, 25) if s16(g.dst(t, i)) < 0 and i not in on and g.dst(t, i) == 0xFFFE)
        g.setboxlist(t, [p]); g.setdst(t, p, 3)
        objs = lambda: [(g.idx(k), g.pos(k)) for k in range(16)]
        b4 = objs()
        done = wait(g, lambda: not 0 < s16(g.dst(t, p)) or not g.run_(), 600, False)
        g.e.run(3); af = objs()
        row = dict(rom=Path(rom).stem, mode="full", team=t, player=p, done=done, run=g.run_(), tmap=[g.tmap(0), g.tmap(1)], on=[len(state(g, u)["on"]) for u in (0, 1)],
                   changed=[(k, x, y) for k, (x, y) in enumerate(zip(b4, af)) if x != y])
        g.e.run(60)
        if png and max(row["tmap"]) > 6 or png and trial == 0:
            g.e.want_frame = True; g.e.run(1); g.e.want_frame = False
            g.e.screenshot(Path(png) / f"full_{Path(rom).stem}_{trial}.png")
        g.e.run(140)
        wait(g, lambda: not g.run_(), 20000); row["resumed"] = wait(g, g.run_, 12000); g.e.run(10)
        s = both(g); row["next"] = dict(f=faults(s), tmap=[q["tmap"] for q in s["teams"]], on=[len(q["on"]) for q in s["teams"]], dst=s16(g.dst(t, p)))
        with open(out, "a") as fh:
            fh.write(json.dumps(row) + "\n")
        print(json.dumps(row), flush=True)
        lowload.breathe()


def guard(src, dst):
    """A scratch SNES build whose releasepl leaves when tmap is 6, as NOSE4Web's Genesis fix does: its first 5 bytes
    become jsr + 2 nops to free room in the same bank."""
    import re
    H = bytes.fromhex
    b = bytearray(Path(src).read_bytes())
    loop = H("A20000B5") + b"." + re.escape(H("48E8E8E01000D0F6"))
    pat = H("86") + b"(.)" + loop + H("A6") + rb"\1" + H("86") + rb"\1" + loop + H("A6") + rb"\1" + H("A4") + b"(.)" + H("BE") + b".." + H("CACAE8E8BD") + b".." + H("10F9A5") + b"." + H("4A85") + b"." + H("A4") + rb"\2" + H("B9") + b"(..)"
    m = re.search(pat, bytes(b), re.S)
    x, a2, tmap, at = m[1], m[2], m[3], 0xF7C40
    code = H("A4") + a2 + H("B9") + tmap + H("C90600B00686") + x + H("A2000060686B")
    assert set(b[at:at + len(code)]) == {255} and at >> 15 == m.start() >> 15
    b[at:at + len(code)] = code
    b[m.start():m.start() + 5] = H("20") + struct.pack("<H", 0x8000 | at & 0x7FFF) + H("EAEA")
    Path(dst).write_bytes(b)
    print(Path(dst).name, hex(m.start()), hex(at), code.hex())


def model():
    def old95(taken, ice):                                           # 68000: dbmi / dbpl on one counter, objects past 5 are "outside"
        d3, k, a0 = 5, -1, None
        while True:
            while True:
                k += 1
                if k > 5:
                    return "outside"
                if not taken[k]:
                    a0 = k
                    break
                d3 -= 1
                if d3 == -1:
                    break
            if ice[k]:
                return a0
            d3 -= 1
            if d3 == -1:
                return a0

    def new95(taken, ice):
        a0 = None
        for k in range(6):
            if not taken[k]:
                a0 = k
                if ice[k]:
                    break
        return a0

    def snes(taken, ice):                                            # signed counter (bpl), the taken sixth falls out to the position test
        d3, k, a0 = 5, -1, None
        while True:
            while True:
                k += 1
                if k > 5:
                    return "outside"
                if not taken[k]:
                    a0 = k
                    break
                d3 -= 1
                if d3 < 0:
                    break
            if ice[k]:
                return a0
            d3 -= 1
            if d3 < 0:
                return a0
    C = Counter()
    for taken in product((0, 1), repeat=6):
        if all(taken):
            continue
        for ice in product((0, 1), repeat=6):
            o, w, s = old95(taken, ice), new95(taken, ice), snes(taken, ice)
            C["states"] += 1
            C["old 95 outside"] += o == "outside"
            C["old 95 inside, new differs"] += o not in ("outside", w)
            C["snes outside"] += s == "outside"
            C["snes taken object"] += s != "outside" and (s is None or bool(taken[s]))
            C["snes differs from new 95"] += s != w
    print(dict(C))


def report(paths):
    by = {}
    for p in paths:
        for l in open(p):
            r = json.loads(l)
            by.setdefault((r["rom"], r["mode"], r.get("ot")), []).append(r)
    for (rom, mode, ot), rs in sorted(by.items(), key=str):
        print(f"== {rom} {mode} {'overtime' if ot else 'regulation'}: {len(rs)}")
        if mode == "games":
            T = [q for r in rs for x in r["restarts"] for q in x[:2]]
            print("  team restarts", len(T), "on - tmap", dict(Counter(q[1] - q[0] for q in T)), "skaters", dict(sorted(Counter(q[3] for q in T).items())), "in the box", dict(sorted(Counter(q[2] for q in T).items())))
            C = Counter(q[3] for q in T if q[2] >= 3)
            print("  skaters with three or more in the box", dict(sorted(C.items())))
            print("  faults at restarts", dict(Counter(y for r in rs for x in r["restarts"] for y in x[2])), "seconds in play", dict(sum((Counter(r["play"]) for r in rs), Counter())))
            print("  written outside / all / over a taken one", [sum(r["end"][i] for r in rs) for i in range(3)])
        elif mode == "force":
            for n in sorted({(r["n"], tuple(r["times"])) for r in rs}):
                q = [r for r in rs if (r["n"], tuple(r["times"])) == n]
                cl = [r for r in q if "other" not in r]
                print("  ", n, len(q), "cases,", len(cl), "with just those boxed; restart (tmap, on, box, other tmap, other on)",
                      dict(Counter((len(x["list"]), x["tmap"], len(x["on"]), y["tmap"], len(y["on"])) for r in cl for x, y in [(r["restarts"][-1]["s"]["teams"][r["team"]], r["restarts"][-1]["s"]["teams"][1 - r["team"]])])),
                      "faults", dict(Counter(f for r in q for x in r["restarts"] for f in x["f"])), "in play", dict(Counter(f for r in q for x in r["secs"] for f in x[5])),
                      "most on", max((x[1] for r in q for x in r["secs"]), default=0), "next restart", dict(Counter(f for r in q for f in r["next"]["f"])), "resumed", sum(r["resumed"] for r in q),
                      "back on the ice", Counter(x for r in cl for x in r["served_on_ice"]), "least moved", min((v for r in q for v in r["moved"].values()), default=None))
        else:
            print("  tmap / on after", dict(Counter((r["tmap"][r["team"]], r["on"][r["team"]], "other side changed" if any((k >= 6) != bool(r["team"]) for k, _, _ in r["changed"]) else "") for r in rs)), "next", dict(Counter(f for r in rs for f in r["next"]["f"])), "resumed", sum(r["resumed"] for r in rs))


if __name__ == "__main__":
    a = sys.argv[1:]
    lowload.gentle()
    if a[0] == "guard":
        guard(a[1], a[2])
    elif a[0] == "count":
        count(a[1], a[2])
    elif a[0] == "model":
        model()
    elif a[0] == "games":
        games(a[1], a[2], int(a[3]), "ot" in a[4:], int(a[5]) if len(a) > 5 else 0)
    elif a[0] == "force":
        force(a[1], a[2], "ot" in a[3:], a[4] if len(a) > 4 else None)
    elif a[0] == "full":
        full(a[1], a[2], a[3] if len(a) > 3 else None)
    else:
        report(a[1:])
