"""NOSE4Web's long power play fix (Genesis, 2026-12-02), played. A fighter hurt in chaos's fight patch has $1000 in his
tmpdst word (kept off the ice, not counted against his team). When his penalty isn't paired with another, the game's own
countdown (updatepentime_ut) runs on past $1000 to $0FFF: a counted penalty of 4,095 game seconds. The fix: fights paired by
their number ($1228C), bit 12 counted down on its own to $1000 ($12900), GetLowestPen skipping words of $1000 and more
($12A42), a power-play goal passing over hurt players ($12874).

Once a game second (and at each stoppage): both teams' counts (tmap), box lists (roster index: word), how many are on the
ice, and the power play clock as drawn in the score box (pixels, read by digit shapes learnt from a single minor).

  natural MODE  computer games, Fighting On; fights wanted (ratings 14) while nobody is in the box, in play (MODE play) or only
                while the clock is stopped (whistle), then off until both boxes are empty. Use a *_hurt copy ($20081E NOPed) for
                losers always hurt.
  forced        penalties put in PenBuf from states in play ($C3A4: penalty, object), every ROM from its own states: the cases
                in CASES, for both teams. A hurt player is made by $112C in his word, as the patch does.

python gen_long_power_play_check.py natural play|whistle ROM OUT.json FRAMES SEED
python gen_long_power_play_check.py forced ROM OUT.json [CASE ...]
python gen_long_power_play_check.py report OUT.json ..."""
import json
import sys
from pathlib import Path

import gen_ot_check as G
import lowload
from emu import Emu

OPTPEN, OPTLINE, PERLEN, SEEDA, OPTFIGHT = 0xD056, 0xD058, 0xD050, 0xD066, 0xDF00
CONT1, CONT2, CLOCK, GSP, GMODE, SCREEN, SF2 = 0xC328, 0xC32A, 0xC468, 0xC466, 0xC2EA, 0xFFF7, 0xC2EE
BASE, SZ, PUCK, PENSUM, PENBUF = 0xB04A, 0x80, 0xB74A, 0xC5DC, 0xC3A4
TEAM, SCORE = (0xC6CE, 0xCA32), (0xC6DA, 0xCA3E)
MINOR, ROUGH, FIGHT, FIGHTW = 0x1E, 0x12, 0x26, 0x28


def s16(v):
    return v - 0x10000 if v & 0x8000 else v


class Game:
    def __init__(self, rom, seed, out, shots=True):
        self.e = e = Emu(rom)
        self.shots = shots
        G.to_setup(e, Path(out).parent)
        e.setw(OPTPEN, 2)
        e.setw(OPTLINE, 1)
        e.setw(PERLEN, 2)                   # 20-minute periods: long stretches without a period end
        e.setw(OPTFIGHT, 1)
        assert G.into_play(e), "never reached play"
        self.teams = tuple(e.b(a) for a in G.TEAMS)
        e.setl(SEEDA, (0x2545F491 * (seed + 1)) & 0xFFFFFFFF or 1)
        self.f = 0
        self.want = None                    # None: leave the fight ratings alone
        self.cpu()

    def rec(self, k):
        return BASE + SZ * k

    def pos(self, k):
        return s16(self.e.w(self.rec(k) + 0x34))

    def running(self):
        return not self.e.b(GMODE) & 1 and self.e.b(SCREEN) == 0

    def cpu(self):
        e = self.e
        e.setw(CONT1, 0)
        e.setw(CONT2, 0)
        for k in range(12):
            e.setb(self.rec(k) + 0x62, e.b(self.rec(k) + 0x62) & ~8)

    def step(self, n=1, hold=()):
        e = self.e
        for _ in range(n):
            if e.w(CONT1):
                self.cpu()
            if self.want is not None:
                for k in range(12):
                    e.setb(self.rec(k) + 0x74, 14 if self.want else 0)
            e.run(1, hold=list(hold))
            self.f += 1

    def pens(self):
        e = self.e
        return [(e.w(PENSUM + 2 + 4 * i), e.b(PENSUM + 4 + 4 * i), e.b(PENSUM + 5 + 4 * i)) for i in range(min(e.w(PENSUM) // 4, 60))]

    def team(self, t):
        a, e = TEAM[t], self.e
        box = []
        for j in range(25):
            p = e.b(a + 0x9A + j)
            if p & 0x80:
                break
            box.append((p // 2, e.w(a + 0x66 + p)))
        held = {i: e.w(a + 0x66 + 2 * i) for i in range(26) if 0 <= s16(e.w(a + 0x66 + 2 * i))}
        return dict(tmap=e.w(a + 0x24), box=box, held=held, ice=sum(self.pos(k) >= 0 for k in range(6 * t, 6 * t + 6)))

    def look(self):
        e = self.e
        r = dict(f=self.f, clock=e.w(CLOCK), run=self.running(), t=[self.team(0), self.team(1)], pens=len(self.pens()),
                 score=[e.w(a) for a in SCORE], pp=e.w(SF2))
        if self.shots:
            r["px"] = self.pp_pixels()
        return r

    def pp_pixels(self):
        """The power play line of the score box, cells 2-8 of row $1A, as bit strings (bright pixels)."""
        e = self.e
        if not e.frame:
            return None
        data, w, h, pitch = e.frame
        out = []
        for cx in range(1, 9):
            bits = ""
            for y in range(208, 216):
                for x in range(cx * 8, cx * 8 + 8):
                    at = y * pitch + x * (pitch // w if pitch // w in (2, 4) else 2)
                    v = data[at] | data[at + 1] << 8
                    bits += "1" if (v >> 11) > 20 and (v >> 5 & 63) > 40 else "0"
            out.append(f"{int(bits, 2):016x}")
        return out


def natural(mode, rom, out, frames, seed):
    g = Game(rom, seed, out)
    e = g.e
    log, last, still, wait = [], None, 0, 0
    while g.f < frames:
        empty = not g.team(0)["box"] and not g.team(1)["box"] and not any(e.w(PENBUF + 2 * i) for i in range(4))
        wait = wait + 1 if empty else 0
        st = e.b(GMODE) & 1
        g.want = empty and wait > 300 and (bool(st) if mode == "whistle" else not st)
        e.want_frame = True
        g.step(1, ["START"] if still >= 400 and g.f % 60 < 4 else ())
        c = e.w(CLOCK)
        key = (c, g.running(), len(g.pens()))
        if e.b(SCREEN) == 0 and tuple(e.b(a) for a in G.TEAMS) == g.teams and key != last:
            log.append(g.look())
        still = still + 1 if c == (last or [None])[0] else 0
        last = key
        if e.w(GSP) >= 3:
            break
        if g.f % 1200 == 0:
            lowload.breathe()
    Path(out).write_text(json.dumps(dict(rom=Path(rom).name, mode=mode, seed=seed, frames=g.f, pens=g.pens(), log=log)))
    print(Path(rom).name, mode, seed, "frames", g.f, "penalties", len(g.pens()), flush=True)


# each case: the penalties (which side: 0 the case's team, 1 the other; which of its skaters on the ice; the number; hurt),
# then later events: (game seconds after the restart, the same list) and a goal by the other side ("goal", seconds)
CASES = {
    "minor": dict(p=[(0, 0, MINOR, 0)]),
    "two": dict(p=[(0, 0, MINOR, 0), (0, 1, MINOR, 0)]),
    "three": dict(p=[(0, 0, MINOR, 0), (0, 1, MINOR, 0), (0, 2, MINOR, 0)]),
    "each": dict(p=[(0, 0, MINOR, 0), (1, 0, MINOR, 0)]),
    "rough": dict(p=[(0, 0, ROUGH, 0)]),
    "rough_each": dict(p=[(0, 0, ROUGH, 0), (1, 0, ROUGH, 0)]),
    "second_same": dict(p=[(0, 0, MINOR, 0)], later=(40, [(0, 0, MINOR, 0)])),
    "second_other": dict(p=[(0, 0, MINOR, 0)], later=(40, [(1, 0, MINOR, 0)])),
    "second_rough": dict(p=[(0, 0, MINOR, 0)], later=(40, [(0, 0, ROUGH, 0)])),
    "goal": dict(p=[(0, 0, MINOR, 0), (0, 1, MINOR, 0)], goal=15),
    "fight": dict(p=[(0, 0, FIGHT, 0), (1, 0, FIGHTW, 0)]),
    "fight_hurt": dict(p=[(0, 0, FIGHT, 1), (1, 0, FIGHTW, 0)]),
    "fight_rough": dict(p=[(0, 0, FIGHT, 1), (1, 0, FIGHTW, 0), (1, 1, ROUGH, 0)]),
    "rough_fight": dict(p=[(1, 1, ROUGH, 0), (0, 0, FIGHT, 1), (1, 0, FIGHTW, 0)]),
    "rough_fight2": dict(p=[(0, 1, ROUGH, 0), (0, 0, FIGHT, 1), (1, 0, FIGHTW, 0)]),
    "hurt_minor": dict(p=[(0, 0, MINOR, 1)]),
    "hurt_minor_fight": dict(p=[(0, 0, MINOR, 1), (0, 0, FIGHT, 0), (1, 0, FIGHTW, 0)]),
    "fight_hurt_minor": dict(p=[(0, 0, FIGHT, 1), (1, 0, FIGHTW, 0), (0, 0, MINOR, 0)]),
    "hurt_then_minor": dict(p=[(0, 1, MINOR, 0), (0, 0, MINOR, 1)]),        # the last is logged first: the hurt one leads the list
    "goal_hurt_first": dict(p=[(0, 1, MINOR, 0), (0, 0, MINOR, 1)], goal=15),
    "goal_hurt_first2": dict(p=[(0, 2, MINOR, 0), (0, 1, MINOR, 0), (0, 0, MINOR, 1)], goal=15),
    "hurt_on_pp_team": dict(p=[(0, 1, MINOR, 0), (0, 2, MINOR, 0), (1, 1, MINOR, 0), (1, 0, MINOR, 1)]),
    "hurt_on_pp_team3": dict(p=[(0, 0, MINOR, 0), (0, 1, MINOR, 0), (0, 2, MINOR, 0), (1, 1, MINOR, 0), (1, 0, MINOR, 1)]),
    "hurt_on_pp_team_ctl": dict(p=[(0, 1, MINOR, 0), (0, 2, MINOR, 0), (1, 1, MINOR, 0)]),
}


def call(g, side, pens):
    """The penalties into PenBuf (objects on the ice, in the order given)."""
    e, who = g.e, []
    at = next(i for i in range(30) if e.w(PENBUF + 2 * i) == 0)
    for i, (s, n, code, hurt) in enumerate(pens):
        t = side ^ s
        sk = [k for k in range(6 * t, 6 * t + 6) if 1 <= g.pos(k) <= 5]
        k = sk[n]
        idx = e.b(g.rec(k) + 0x66)
        if hurt:
            e.setw(TEAM[t] + 0x66 + 2 * idx, 0x112C)
        e.setw(PENBUF + 2 * (at + i), code << 8 | k)
        who.append(dict(team=t, idx=idx, code=code, hurt=hurt))
        e.setb(0xC300, e.b(0xC300) | 2 << t)
    return who


def force_goal(g, side):
    """The goal the other side scores on `side`: the puck into the net `side` defends (its goalie's)."""
    e = g.e
    gk = next((k for k in range(6 * side, 6 * side + 6) if g.pos(k) == 0), None)
    y = 258 if gk is not None and s16(e.w(g.rec(gk) + 0x14)) > 0 else -258
    for k in range(12):
        if g.pos(k) == 0:
            e.setw(g.rec(k), 120)
            e.setw(g.rec(k) + 0x14, (-200 if y > 0 else 200) & 0xFFFF)
    for a, v in ((0, 3), (0x14, y), (0x18, 0), (0x28, 0), (0x2A, 6000 if y > 0 else -6000), (0x5E, 0)):
        e.setw(PUCK + a, v & 0xFFFF)
    e.setb(PUCK + 0x60, 0xFF)


def forced(rom, out, names):
    g = Game(rom, 5, out)
    e = g.e
    g.want = False
    while not g.running():
        g.step()
    base = []
    for wait in (400, 700):
        g.step(wait)
        while not g.running():
            g.step()
        base.append(e.serialize())
    res = []
    for name in names or CASES:
        c = CASES[name]
        for bi, b in enumerate(base):
            for side in (0, 1):
                e.unserialize(b)
                g.f = 0
                g.step(7)
                before = g.look()
                who = call(g, side, c["p"])
                log, last, t_run, later, goal, idle = [], None, 0, c.get("later"), c.get("goal"), 0
                second, n_calls = None, 0
                while g.f < 16000:
                    e.want_frame = True
                    g.step()
                    k = e.w(CLOCK)
                    key = (k, g.running(), len(g.pens()))
                    if key == last:
                        continue
                    if last and g.running() and k != last[0]:
                        t_run += bool(log and len(g.pens()) > before["pens"])
                        if later and t_run >= later[0] and len(g.pens()) >= before["pens"] + len(c["p"]):
                            second = call(g, side, later[1])
                            later = None
                        if goal and t_run >= goal:
                            force_goal(g, side)
                            goal = None
                    last = key
                    r = g.look()
                    log.append(r)
                    done = not any(q["box"] for q in r["t"]) and r["pens"] > before["pens"] and not later and not e.w(PENBUF)
                    idle = idle + 1 if done else 0
                    if idle > 12:
                        break
                res.append(dict(case=name, base=bi, side=side, who=who, second=second, before=before, log=log, pens=g.pens(), frames=g.f))
                print(Path(rom).stem, name, bi, side, "frames", g.f, flush=True)
                lowload.breathe()
    Path(out).write_text(json.dumps(dict(rom=Path(rom).name, forced=res)))


GLYPH = {"7cc6c6c6c6c67c00": "0", "1838181818183c00": "1", "7cc6061c70c0fe00": "2", "7c86063c06867c00": "3", "1c3c6cccfe0c1e00": "4",
         "fec60c1830307800": "7", "7cc6c67cc6c67c00": "8", "7cc6c67e06867c00": "9", "0008000000080000": ":"}


def shown(px):
    """The power play time drawn, in seconds (None: no time drawn). The game draws an hour or more 10 minutes low (67:41 as 57:41)."""
    if not px or "0008000000080000" not in px:
        return None
    i = px.index("0008000000080000")
    d = [GLYPH.get(px[j]) for j in (i - 1, i + 1, i + 2)]
    tens = GLYPH.get(px[i - 2], "0") if i >= 2 else "0"
    return None if None in d else int(tens) * 600 + int(d[0]) * 60 + int(d[1]) * 10 + int(d[2])


def learn(logs):
    """The shapes of 5 and 6 from a single minor's own countdown."""
    for log in logs:
        for r in log:
            b = [q["box"] for q in r["t"]]
            one = b[0] + b[1]
            if r["run"] and len(one) == 1 and one[0][1] < 0x800 and r["px"] and "0008000000080000" in r["px"]:
                i, v = r["px"].index("0008000000080000"), one[0][1]
                for j, c in ((i - 1, v // 60), (i + 1, v % 60 // 10), (i + 2, v % 10)):
                    if c in (5, 6):
                        GLYPH.setdefault(r["px"][j], str(c))


def counted(q):
    return [v for _, v in q["box"] if 0 < v < 0x1000]


def till_even(r):
    """Game seconds until the two counts are level, played on from the box lists (the first two counted times run)."""
    b = [counted(q) for q in r["t"]]
    for n in range(1, 5000):
        for t in (0, 1):
            b[t] = [v - (i < 2) for i, v in enumerate(b[t])]
            b[t] = [v for v in b[t] if v > 0]
        if min(len(b[0]), 2) == min(len(b[1]), 2):
            return n
    return None


def fmt(r):
    return (f"{r['clock'] // 60}:{r['clock'] % 60:02d} {'run ' if r['run'] else 'stop'} " + " | ".join(
        f"{q['tmap']} (ice {q['ice']}) " + " ".join(f"#{i}:{v:04X}" for i, v in q["box"]) for q in r["t"]) + f"  clock shown {shown(r.get('px'))}")


def problems(log):
    """Seconds of play (the clock running on both sides of the sample) against the rules."""
    out = []
    settled = 0                             # the penalty timer and the clock keep their own phase: skip 3 s after a stoppage
    for p, r in zip(log, log[1:]):
        settled = settled + 1 if p["run"] and r["run"] and r["clock"] == p["clock"] - 1 and p["pens"] == r["pens"] else 0
        if settled < 3:
            continue
        for t in (0, 1):
            q, b = r["t"][t], p["t"][t]
            want = 6 - min(2, len(counted(q)))
            if q["tmap"] != want:
                out.append(("count", t, fmt(r)))
            if any(0x600 < (v & 0xFFF) for _, v in q["box"]):
                out.append(("long word", t, fmt(r)))
            run = 0
            now = dict(q["box"])
            for i, v in b["box"]:
                if [x for x, _ in b["box"]].count(i) > 1:
                    continue
                own = v >= 0x1000
                run += not own
                exp = v - 1 if own or run <= 2 else v
                if own and v & 0xFFF == 0:
                    exp = None
                if not own and exp == 0:
                    exp = None
                got = now.get(i)
                if got is None and v & 0xFFF > 2 or got is not None and abs(got - (v - 1 if exp is None else exp)) > 1:     # a tick may fall either side of the sample
                    out.append(("countdown", t, f"#{i} {v:04X} -> {now.get(i)} wanted {exp}; " + fmt(r)))
        s, n = shown(r.get("px")), len(counted(r["t"][0])) != len(counted(r["t"][1]))
        uneven = min(2, len(counted(r["t"][0]))) != min(2, len(counted(r["t"][1])))
        if uneven and s is not None and p["t"][0]["tmap"] == r["t"][0]["tmap"] and p["t"][1]["tmap"] == r["t"][1]["tmap"]:
            w = till_even(r)
            if w is None or abs(w - s) > 1:
                out.append(("clock", None, f"shown {s}, level in {w}: " + fmt(r)))
        if s is not None and not uneven and shown(p.get("px")) is not None and min(2, len(counted(p["t"][0]))) == min(2, len(counted(p["t"][1]))):
            out.append(("clock at even strength", None, fmt(r)))
    return out


def report(files):
    D = [json.loads(Path(f).read_text()) for f in files]
    for d in D:
        learn([c["log"] for c in d["forced"]] if "forced" in d else [d["log"]])
    for f, d in zip(files, D):
        runs = [(f"{c['case']:20s} state {c['base']} side {c['side']}", c["log"], c) for c in d["forced"]] if "forced" in d else [("natural", d["log"], d)]
        print("=====", Path(f).parent.name, d["rom"], d.get("mode", ""), d.get("seed", ""))
        for name, log, c in runs:
            pr = problems(log)
            kinds = {}
            for k, t, x in pr:
                kinds.setdefault(k, []).append(x)
            ended = {}
            for a, b in zip(log, log[1:]):
                for t in (0, 1):
                    nb = {i for i, _ in b["t"][t]["box"]}
                    for i, v in a["t"][t]["box"]:
                        if i not in nb:
                            ended.setdefault(f"{v:04X}->{b['t'][t]['held'].get(str(i), b['t'][t]['held'].get(i, -1)):X}", []).append(b["clock"])
            codes = [f"{x[1] & 0x7F:02X}{'v' if x[1] & 0x80 else 'h'}" for x in c["pens"]]
            print(f"{name} pens {' '.join(codes)[:200]} ended {({k: len(v) for k, v in ended.items()})} "
                  f"lowest counts {min((r['t'][0]['tmap'] for r in log), default=0)}/{min((r['t'][1]['tmap'] for r in log), default=0)} "
                  f"problems {({k: len(v) for k, v in kinds.items()})}")
            for k, v in kinds.items():
                print("      ", k, v[0])


if __name__ == "__main__":
    lowload.gentle()
    a = sys.argv[1:]
    if a[0] == "natural":
        natural(a[1], a[2], a[3], int(a[4]), int(a[5]))
    elif a[0] == "forced":
        forced(a[1], a[2], a[3:])
    elif a[0] == "report":
        report(a[1:])
