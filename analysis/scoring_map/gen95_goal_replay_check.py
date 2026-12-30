"""NOSE4Web's "Replay after a goal" on NHL '95 (2026-12-30; NHL '94's: gen_goal_replay_check.py, the SNES's: snes_goal_replay_check.py). Two hooks: Goal's normal
path marks the goal ($FFF820 = $4752, +2 the score to come) and stops recording 10 loops later; InProgress's exit plays the last 220 records once, any new
A / B / C / START ending it, then RestoreGameScreen as the pause menu does.

Goals are forced (the puck put into a net: fights_4on4_check.G95.goal) from saved moments of computer games. The control is the same build with its two hooks undone
(`control`), so the code sits at the same places and one saved moment plays on both.

control ROM OUT.bin            the build with the two hooks' original instructions put back
states ROM OUT                 (on the control) the first drop, the middle of period 1, twice more
cases ROM STATES OUT [CASE ..] each case below. In the replay every frame's 16 objects are looked up in the record buffer as it was at its start: the goal's record shown or
        not, the order, how long before and after it (each record's own frame count). Kept: the mark, start, length, the next drop's players, places, box, team stats, flags,
        colours and planes 60 frames on, songs, loudness, pictures, the lowest stack byte used above the mark's four
rest CONTROL OUT               the moment before each replay played on by the control, against the build after its replay: pictures
compare CONTROL_OUT OUT        case by case, the drops against each other
skip ROM OUT                   pad 1 a person's, EA's 4-Way Play plugged in: A / B / C / START on pads 1-4 (3-4 with the option off too), directions, held, tapped before, START held on
pause ROM OUT                  the pause menu in the celebration (resumed, Instant Replay watched) and after the next drop
penshot ROM STATES OUT | shootout ROM OUT GMGM.. [stale] | practice ROM OUT    goals there: any mark, any replay
late ROM OUT SEED STOPS        (fighting builds) late_fight_check's stoppages from goals: goal, fight, replay, drop
season ROM STATE OUT CASE      (season shootout builds) gen95_shootout_check's case, marks and replays counted
quit ROM STATES OUT            the game left from the pause menu right after a goal, another started: its first stoppages
stale ROM OUT 2|12             the same, then Practice (2) or Shootout mode (12): the kept mark there
organ ROM STATES OUT           (organ resume builds) a pause after the replay: the song before, in and after it
games ROM OUT SEED [playoff]   a whole computer game: goals, replays, stats adding up, every write to the option's words. watch: the same on an original, $A5 in the words

python gen95_goal_replay_check.py MODE ..."""
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fights_4on4_check as F  # noqa: E402
import lowload  # noqa: E402

GMODE, SFLAGS, SF2, BAPS, GMODE2, SF9 = 0xBEF0, 0xBEF2, 0xBEF4, 0xBEF8, 0xBF00, 0xBF06
MARK, RDELAY, RECB, GSP, CLOCK, SONG, FOURWAY, PLAYMODE = 0xF820, 0xDBB8, 0xAC4E, 0xC020, 0xC022, 0xCFD8, 0xCC4A, 0xCC4C
SIZE, NREC = 98, 0xAB80 // 98
HOOKS = ((0x8C382, "08380000bef0"), (0x894E0, "08b80006bef8"))
CASES = ("home", "away", "early0", "early1", "double", "last0", "last1", "end3", "ot", "delayed0", "delayed1", "both", "pp", "sh", "four")
s16 = F.s16


class Game(F.G95):
    def __init__(self, rom, seed=1, person=False, lines=False):
        self.person = person
        super().__init__(rom, seed, lines)
        self.rom = str(rom)
        from gen_qr_check import Sound
        self.snd = Sound(self.e)
        self.snd.on = True
        self.cpu()

    def cpu(self):
        if self.person:
            self.e.setw(0xBF4C, 1)
            self.e.setw(0xBF4E, 0)
        else:
            super().cpu()

    replaying = lambda s: bool(s.e.b(SF2) & 8)
    paused = lambda s: bool(s.e.b(SFLAGS) & 1)
    hl = lambda s: bool(s.e.b(GMODE) & 0x10)
    mark = lambda s: (s.e.w(MARK), s.e.w(MARK + 2))
    recn = lambda s: ((s.e.w(RECB) << 16 | s.e.w(RECB + 2)) & 0xFFFF) // SIZE

    def raw(self, a, n):
        return bytes(self.e.b(a + i) for i in range(n))

    def places(self):
        return tuple((s16(self.e.w(self.rec(k))), s16(self.e.w(self.rec(k) + 0x14))) for k in range(16))

    def records(self):
        m = np.frombuffer(self.e.ram, np.uint8)[np.arange(NREC * SIZE) ^ 1].reshape(NREC, SIZE)
        out = []
        for r in m:
            p = []
            for i in range(16):
                a, b = int(r[4 * i]) << 24 | int(r[4 * i + 1]) << 16 | int(r[4 * i + 2]) << 8 | int(r[4 * i + 3]), 0
                x, b = a & 0x1FF, a >> 9 & 0x3FF
                p.append((x - 0x200 if x & 0x100 else x, b - 0x400 if b & 0x200 else b))
            out.append((tuple(p), int(r[85])))
        return out


def snap(g):
    e = g.e
    return dict(who=[(g.pos(k), g.idx(k)) for k in range(12)], spots=[g.xy(k) for k in range(12)], score=g.score(), gsp=g.gsp(), clock=g.clock(), box=[g.boxlist(0), g.boxlist(1)],
                secs=[F.secs(g, 0), F.secs(g, 1)], tmap=[g.tmap(0), g.tmap(1)], pens=g.penbuf(), flags=g.raw(GMODE, 34).hex(), stats=g.raw(0xC288, 0x6CC).hex(),
                hpos=[s16(e.w(0xB936)), s16(e.w(0xB932))])


def picture(g, p):
    g.e.screenshot(p)


def follow(g, out, tag, press=None, until="drop", limit=12000, shots=True, on_end=None, states=False):
    """From the frame after a goal to the next drop (or the period after, or the game's end)."""
    from gen_goal_replay_check import planes
    e = g.e
    stack = [a for a in range(MARK + 4, 0xFC00) if e.b(a) == 0]
    for a in stack:
        e.setb(a, 0xA5)
    r = dict(case=tag, mark=list(g.mark()), delay=e.w(RDELAY), gsp=g.gsp(), clock=g.clock(), score=g.score(), replays=[], songs=[], drop=None, ev=[])
    goal, cur, song, idle, s0, last = g.recn(), None, None, 0, len(g.snd.rms), None
    f, before = 0, None
    while f < limit:
        kw = (press(f, None if cur is None else f - cur["start"]) if press else None) or {}
        if not kw and idle > 2400 and idle % 600 > 594:
            kw = dict(hold=["START"])
        if f % 60 == 0:
            g.cpu()
        if states and e.w(MARK) == 0x4752 and f > 280:
            before = e.serialize()
        e.run(1, **kw)
        f += 1
        on = g.replaying()
        w = e.w(SONG)
        if w != song:
            r["songs"].append((f, w))
            song = w
        if on and cur is None:
            recs, R = g.records(), g.recn()
            first = (R - 219) % NREC
            order = [(first + i) % NREC for i in range(220)]
            at = order.index(goal) if goal in order else None
            where = {}
            for i, k in enumerate(order):
                where.setdefault(recs[k][0], []).append(i)
            cur = dict(start=f, hl=g.hl(), after_goal=(R - goal) % NREC, seen=[], unknown=0, before_s=None if at is None else round(sum(recs[k][1] for k in order[:at]) / 60, 2),
                       after_s=None if at is None else round(sum(recs[k][1] for k in order[at:]) / 60, 2), at=at, a0=len(g.snd.rms))
        elif cur is not None and on:
            i = where.get(g.places())
            if i:
                cur["seen"].append(min(i, key=lambda v: abs(v - (cur["seen"][-1] if cur["seen"] else 0))))
            else:
                cur["unknown"] += 1
            if shots and f - cur["start"] in (40, 150, 215):
                picture(g, out / f"{tag}_r{f - cur['start']}.png")
        elif cur is not None:
            q = cur.pop("seen")
            if states and before:
                (out / f"{tag}_before.state").write_bytes(before)
                (out / f"{tag}_after.state").write_bytes(e.serialize())
            q = q[next((i for i, v in enumerate(q) if v == min(q)), 0):]          # the rewind to the start left out
            cur.update(frames=f - cur["start"], goal_shown=cur["at"] is not None and cur["at"] in q, shown=[min(q), max(q), len(set(q))] if q else None,
                       in_order=all(b >= a for a, b in zip(q, q[1:])), sound=round(float(np.mean(g.snd.rms[cur.pop("a0"):])), 1))
            r["replays"].append(cur)
            last, cur = f, None
            if on_end:
                on_end(f)
        if shots and last and f - last in (3, 50):
            picture(g, out / f"{tag}_a{f - last}.png")
        k = (g.gsp(), g.fighting(), bool(e.b(SFLAGS) & 0x80), g.hl(), g.paused())
        if not r["ev"] or r["ev"][-1][1] != k:
            r["ev"].append((f, k))
        run = g.run_() and not g.paused() and not g.hl()
        idle = 0 if run else idle + 1
        if f > 60 and run and not on and (until == "drop" or g.gsp() != r["gsp"]):
            r["drop"] = f
            r["at_drop"] = snap(g)
            e.run(60)
            p = planes(e)
            r["screen"] = {k: p[k].hex() if isinstance(p[k], bytes) else p[k] for k in ("a", "b", "win", "cram", "win_regs", "display")}
            if shots:
                picture(g, out / f"{tag}_play.png")
            break
        if g.gsp() >= 4 and not g.hl() and idle > 2300:
            r["over"] = f
            r["at_drop"] = snap(g)
            if shots:
                picture(g, out / f"{tag}_over.png")
            break
    r["loud"] = [round(float(np.mean(g.snd.rms[max(0, s0 - 120):s0] or [0])), 1), round(float(np.mean(g.snd.rms[-120:])), 1)]
    low = [a for a in stack if e.b(a) != 0xA5]
    r["stack_low"] = hex(min(low)) if low else None
    r["near_mark"] = [hex(a) for a in low if a < MARK + 0x40]
    r["mark_end"] = list(g.mark())
    for a in stack:                                                           # the marker taken out again
        if e.b(a) == 0xA5:
            e.setb(a, 0)
    return r


def shoot(g, side):
    s0 = g.score()
    for q in range(400):
        if q % 60 < 2:
            g.goal(side, q % 60 == 0)
        g.e.run(1)
        if g.score() != s0:
            return q
    return None


def play_on(g, n=6000, clear=True):
    return F.wait(g, lambda: g.run_() and not g.paused() and not (clear and g.penbuf()), n)


def skaters(g, t):
    return [k for k in range(6 * t, 6 * t + 6) if 1 <= g.pos(k) <= 5]


def penalize(g, t):
    """A minor served by a skater of team t."""
    n = len(g.boxlist(t))
    k = skaters(g, t)[0]
    g.call([k])
    g.e.run(2)
    g.e.setb(GMODE, g.e.b(GMODE) | 8)
    ok = F.wait(g, lambda: len(g.boxlist(t)) > n and g.run_() and not g.penbuf(), 6000)
    g.e.run(60)
    return ok


def control(rom, out):
    b = bytearray(Path(rom).read_bytes())
    for a, h in HOOKS:
        assert b[a:a + 2] == b"\x4e\xb9"
        b[a:a + 6] = bytes.fromhex(h)
    Path(out).write_bytes(b)


def states(rom, out):
    out.mkdir(parents=True, exist_ok=True)
    g = Game(rom, 1)
    e = g.e
    print("into play", g.run_(), g.gsp(), g.clock(), "fighting option", g.optfight)
    (out / "start.state").write_bytes(e.serialize())
    for n in range(3):
        for f in range(700):
            if f % 60 == 0:
                g.cpu()
            e.run(1)
        play_on(g)
        (out / f"mid{n}.state").write_bytes(e.serialize())
        print("mid", n, g.gsp(), g.clock(), g.score(), g.penbuf(), g.tmap(0), g.tmap(1))


def cases(rom, st, out, only):
    out.mkdir(parents=True, exist_ok=True)
    g = Game(rom, 1)
    e = g.e
    for c in only or CASES:
        e.unserialize((st / f"mid{CASES.index(c) % 3}.state").read_bytes())
        g.cpu()
        play_on(g)
        if c.startswith("early"):                                                # the first drop of period 2
            g.set_clock(2, 0)
            F.wait(g, lambda: g.gsp() == 1 and g.run_() and not g.paused(), 30000)
        side, until, pre, limit = int(c in ("home", "early1", "last1", "delayed1", "ot", "sh", "end3")), "drop", None, 12000
        if c.startswith("last"):
            g.set_clock(2, 0)
            until, limit = "next", 40000
        elif c == "end3":
            g.level((0, 0))
            g.set_clock(2, 2)
            until, limit = "next", 40000
        elif c == "ot":
            g.level((1, 1))
            g.set_clock(2, 2)
            for f in range(30000):
                if f % 60 == 0:
                    g.cpu()
                e.run(1, hold=["START"] if not g.run_() and f % 600 > 594 else [])
                if g.gsp() == 3 and g.run_() and g.clock() > 0 and not g.paused():
                    break
            print("overtime", g.gsp(), g.clock(), g.score())
            e.run(120)
            until, limit = "next", 40000
        elif c == "double":
            shoot(g, 1)
            F.wait(g, lambda: g.run_() and not g.replaying(), 9000)
            e.run(5)
        if c in ("both", "pp", "sh", "four"):
            ok = penalize(g, 1 if c != "sh" else 1)
            if c == "four":
                ok = penalize(g, 0)
            side = 1 if c in ("pp", "both") else 0 if c == "sh" else 0
            print(c, "served", ok, g.boxlist(0), g.boxlist(1), g.tmap(0), g.tmap(1))
        if c.startswith("delayed") or c == "both":                               # the whistle not blown yet: the other side has the puck
            t = 1 if c != "delayed0" else 0
            g.call([skaters(g, t)[1]])
            side = t
            pre = [g.penbuf(), g.tmap(0), g.tmap(1)]
        got = shoot(g, side)
        if got is None:
            print(c, "NO GOAL")
            continue
        r = follow(g, out, c, until=until, limit=limit, states=True)
        r["pre"] = pre
        (out / f"{c}.json").write_text(json.dumps(r))
        print(c, "goal", got, "mark", [hex(x) for x in r["mark"]], "delay", r["delay"], "replays", [{k: v for k, v in x.items()} for x in r["replays"]], "drop", r["drop"], "over", r.get("over"),
              "box", r.get("at_drop", {}).get("secs"), "stack", r["stack_low"], r["near_mark"], "songs", r["songs"][:8], "loud", r["loud"], "end", r["mark_end"], flush=True)


def compare(a, b):
    from gen_goal_replay_check import cells
    for p in sorted(a.glob("*.json")):
        if not (b / p.name).exists():
            print(p.stem, "MISSING")
            continue
        x, y = json.loads(p.read_text()), json.loads((b / p.name).read_text())
        u, v = x.get("at_drop"), y.get("at_drop")
        if not u or not v:
            print(p.stem, "no drop", x["drop"], y["drop"])
            continue
        d = [(k, u[k], v[k]) for k in u if k not in ("stats", "flags", "spots") and u[k] != v[k]]
        far = [max(abs(m[0] - n[0]), abs(m[1] - n[1])) for m, n in zip(u["spots"], v["spots"])]
        for k, base in (("stats", 0xC288), ("flags", 0xBEF0)):
            m, n = bytes.fromhex(u[k]), bytes.fromhex(v[k])
            d += [(f"{base + i:04X}", m[i], n[i]) for i in range(len(m)) if m[i] != n[i]]
        s = ""
        if x.get("screen") and y.get("screen"):
            q = {k: len(cells(bytes.fromhex(x["screen"][k]), bytes.fromhex(y["screen"][k]))) for k in ("a", "b", "win", "cram")}
            s = f"screen cells differing {q} window regs {x['screen']['win_regs']} {y['screen']['win_regs']}"
        n = y["replays"]
        print(f"{Path(b).name} {p.stem}: control replays {len(x['replays'])}, build {len(n)} goal shown {[z['goal_shown'] for z in n]} order {[z['in_order'] for z in n]} at {[z['start'] for z in n]} long {[z['frames'] for z in n]} "
              f"before/after {[(z['before_s'], z['after_s']) for z in n]}; drop {x['drop']} / {y['drop']}, places off by up to {max(far)}; {len(d)} differences {d[:9]}; {s}; songs {x['songs'][-3:]} / {y['songs'][-3:]}")


def rest(rom, st):
    """(The control) each case's moment just before its replay played on without one, against the build after its replay: the picture 40, 80 and 160 frames on, the nearest of 13
    neighbouring frames; pixels that differ."""
    from PIL import Image
    g = Game(rom, 1)
    e = g.e
    for p in sorted(Path(st).glob("*_before.state")):
        q = p.with_name(p.name.replace("_before", "_after"))
        im = {}
        for k, x in (("b", p), ("a", q)):
            e.unserialize(x.read_bytes())
            im[k] = []
            for _ in range(240):
                e.run(1)
                e.screenshot(p.parent / "_t.png")
                im[k].append(np.array(Image.open(p.parent / "_t.png").convert("RGB")).astype(int))
        res = []
        for n in (80, 120, 180):
            v = [(int((im["a"][n] != im["b"][m]).any(2).sum()), m - n) for m in range(n - 40, min(240, n + 41)) if im["a"][n].shape == im["b"][m].shape]
            res.append(min(v) if v else None)
        print(p.name[:-13], "fewest pixels that differ, frames apart:", res, flush=True)


def pads(g, e=None):
    e = e or g.e
    e.setw(0xBF4C, 1)
    e.setw(0xBF4E, 2)


def skip(rom, out):
    import emu
    make = emu.Emu
    emu.Emu = lambda r, **k: make(r, fourway=True)
    out.mkdir(parents=True, exist_ok=True)
    g = Game(rom, 2, True)
    e = g.e
    for _ in range(400):
        e.run(1)
    play_on(g)
    assert shoot(g, 1) is not None
    for _ in range(330):
        e.run(1)
    st, rows = e.serialize(), []

    def trial(name, press, fw=1):
        e.unserialize(st)
        e.setw(FOURWAY, fw)
        on = n = 0
        t0 = end = drop = paused = again = None
        for f in range(4000):
            r = g.replaying()
            since = -50 + f if t0 is None else f - t0
            e.run(1, **(press(since, t0 is not None) or {}))
            now = g.replaying()
            if now and not r:
                if t0 is None:
                    t0 = f
                else:
                    again = f - t0
            if r and not now and end is None:
                end = f - t0
            if end is not None and g.paused() and f - t0 - end > 60:
                paused = paused or f - t0 - end
            if end is not None and g.run_() and not g.paused():
                drop = f - t0 - end
                break
            if paused and f - t0 - end > paused + 200:
                break
        rows.append(dict(name=name, end=end, drop=drop, paused=paused, again=again, mark=g.mark()[0]))
        print(rows[-1], flush=True)
    key = lambda p: "hold" if p == 1 else f"hold{p}"
    tap = lambda p, b, at, n=4: lambda f, on: {key(p): [b]} if on and at <= f < at + n else {}
    trial("nothing", lambda f, on: {})
    for p in (1, 2, 3, 4):
        for b in ("A", "B", "C", "START"):
            trial(f"pad{p} {b}", tap(p, b, 120))
    for p in (3, 4):
        trial(f"pad{p} A, 4-Way Play off", tap(p, "A", 120), 0)
    for b in ("UP", "DOWN", "LEFT", "RIGHT"):
        trial(f"pad1 {b}", tap(1, b, 120, 20))
    trial("pad1 A for 1 frame", tap(1, "A", 120, 1))
    for at in (5, 25, 45, 70):
        trial(f"pad1 C at {at}", tap(1, "C", at))
    trial("C held from before", lambda f, on: dict(hold=["C"]) if f > -50 else {})
    trial("C held from before, A too", lambda f, on: dict(hold=["C", "A"] if on and 120 <= f < 124 else ["C"]))
    trial("C held, let go at 100", lambda f, on: dict(hold=["C"]) if not on or f < 100 else {})
    trial("C tapped in the celebration", lambda f, on: dict(hold=["C"]) if not on and -45 < f < -40 else {})
    for n in (10, 20, 30, 40, 50, 60, 90, 180):
        trial(f"START for {n}", tap(1, "START", 120, n))
    trial("mashing C", lambda f, on: dict(hold=["C"]) if f % 8 < 4 else {})
    (out / "skip.json").write_text(json.dumps(rows))


def menu(g, b, w=60):
    g.e.run(6, hold=[b])
    g.e.run(w)


def pause(rom, out):
    """START in the celebration, then RESUME; Instant Replay (the menu's second line) first; Instant Replay after the next drop."""
    out.mkdir(parents=True, exist_ok=True)
    g = Game(rom, 2, True)
    e = g.e
    for _ in range(400):
        e.run(1)
    play_on(g)
    base = e.serialize()

    def leave():
        for b in ("C", "START", "B", "C"):
            if not g.paused():
                break
            menu(g, b, 90)
        return not g.paused()

    def instant():
        menu(g, "DOWN", 30)
        menu(g, "C", 200)
        on = g.replaying()
        a = g.places()
        menu(g, "C", 60)
        e.screenshot(out / "instant.png")
        moved = a != g.places()
        menu(g, "START", 150)
        for _ in range(8):
            menu(g, "UP", 20)
        return on, moved, g.replaying()
    for case in ("plain", "paused", "instant", "later"):
        e.unserialize(base)
        shoot(g, 1)
        x = {}
        e.run(150)
        if case in ("paused", "instant"):
            menu(g, "START", 120)
            x["paused"] = g.paused()
            if case == "instant":
                x["instant"] = instant()
            x["resumed"] = leave()
        r = follow(g, out, f"pause_{case}", shots=False)
        if case == "later":
            for _ in range(200):
                e.run(1)
            for _ in range(8):
                menu(g, "START", 120)
                if g.paused():
                    break
            c = g.clock()
            x.update(paused=g.paused(), instant=instant(), resumed=leave())
            e.run(600)
            x["clock"] = (c, g.clock())
        print(case, x, "replays", [(z["start"], z["frames"], z["goal_shown"]) for z in r["replays"]], "drop", r["drop"], "mark", r["mark_end"], flush=True)


def tap(names=None):
    """Every Emu made from now on counts, frame by frame: marks set, replays that follow a mark, goals, writes to the option's words."""
    import emu
    make, n = emu.Emu, dict(marks=0, auto=0, replays=0, goals=0, so_goals=0, so_frames=0, hl_frames=0, words=[], practice=0)

    def new(*a, **k):
        e = make(*a, **k)
        run, w = e.run, dict(on=False, f=0, words=None, s=None, cleared=-999, so=None)

        def one(m=1, **kw):
            for _ in range(m):
                run(1, **kw)
                w["f"] += 1
                on, words = bool(e.b(SF2) & 8), (e.w(MARK), e.w(MARK + 2))
                if words != w["words"]:
                    if words[0] == 0x4752 and (w["words"] or (0,))[0] != 0x4752:
                        n["marks"] += 1
                    if w["words"] and w["words"][0] == 0x4752 and words[0] == 0:
                        w["cleared"] = w["f"]
                    n["words"].append((w["f"], *words))
                    w["words"] = words
                if on and not w["on"]:
                    n["replays"] += 1
                    n["auto"] += w["f"] - w["cleared"] < 90
                s = (e.w(0xC294), e.w(0xC5FA))
                n["goals"] += bool(w["s"]) and sum(s) == sum(w["s"]) + 1 and not e.b(GMODE) & 0x10
                n["so_frames"] += e.b(GMODE2) & 1
                n["practice"] += e.b(SF9) >> 7
                n["hl_frames"] += e.b(GMODE) >> 4 & 1
                w.update(on=on, s=s)
        e.run = one
        return e
    emu.Emu = new
    return n


def penshot(rom, st, out):
    import random
    import gen95_group1_fixes_check as P
    out.mkdir(parents=True, exist_ok=True)
    g = Game(rom, 1, True)
    e = g.e
    base, got = (st / "mid0.state").read_bytes(), 0
    for i in range(48):
        if i in (16, 32):
            base = (st / f"mid{i // 16}.state").read_bytes()
        e.unserialize(base)
        g.cpu()
        play_on(g)
        for _ in range(6000):                                                   # none is given with a player in the box (PBnum)
            if not e.b(0xC014) and g.run_():
                break
            e.run(1)
        b = e.serialize()
        if P.award(e, b, random.Random(5000 + 97 * i)) is None or P.run_until(e, lambda: e.w(P.BA_PS) & P.UNDERWAY, 3000) is None:
            continue
        e.run(60)
        side = 1 if e.w(P.BA_SKTR) < 6 else 0
        s0 = g.score()
        q = shoot(g, side)
        r = follow(g, out, f"penshot{i}", shots=got == 0)
        print(f"penalty shot {i}: shooter {e.w(P.BA_SKTR)}, goal {q}, {s0} -> {r['score']}, mark {hex(r['mark'][0])}, replays {len(r['replays'])}, drop {r['drop']}", flush=True)
        got += q is not None
        if got == 4:
            break


def shootout(rom, out, results, stale=False):
    """stale: the mark as a game quit at 1-0 leaves it, the first shootout goal then making the score the same."""
    n = tap()
    if stale:
        import emu
        make = emu.Emu

        def new(*a, **k):
            e = make(*a, **k)
            run, done = e.run, []

            def one(m=1, **kw):
                run(m, **kw)
                if not done and e.b(GMODE2) & 1:
                    done.append(1)
                    e.setw(MARK, 0x4752)
                    e.setw(MARK + 2, 1)
            e.run = one
            return e
        emu.Emu = new
    import gen95_shootout_mode_check as M
    log = M.run(rom, out, results, len(results))
    print(Path(rom).name, "Shootout mode:", log[-3:], {k: v if k != "words" else v[:6] for k, v in n.items()})


def practice(rom, out):
    """Practice (Game Setup's mode 2): pad 1 on its team, goals put in at the nets in turn."""
    n = tap()
    import gen95_lines95_check as L
    out.mkdir(parents=True, exist_ok=True)
    e = L.start(rom, 1, 2, 1, mode=2)
    g = Game.__new__(Game)
    g.e, g.sm, g.person, g.rom = e, (0xC288, 0xC5EE), True, str(rom)
    got = []
    for k in range(6):
        for f in range(3000):
            if g.run_() and not g.paused():
                break
            e.run(1, hold=["C"] if g.paused() and f % 120 < 6 else [])
        e.run(60)
        got.append((e.b(SF9) >> 7, shoot(g, k % 2), [hex(v) for v in g.mark()]))
        e.screenshot(out / f"practice{k}.png")
        e.run(900, hold=[])
    print(Path(rom).name, "Practice:", got, {k: v if k != "words" else v[:6] for k, v in n.items()})


def late(rom, out, seed, stops):
    n, ev = tap(), []
    import late_fight_check as L
    out.mkdir(parents=True, exist_ok=True)
    init = L.Game.__init__

    def started(self, *a):
        init(self, *a)
        g, e, run = self.g, self.e, self.e.run
        w = dict(score=g.score(), fight=False, on=False, play=True, f=0)

        def one(m=1, **kw):
            for _ in range(m):
                run(1, **({} if w["on"] else kw))                                    # late_fight_check's own START left out of the replay
                w["f"] += 1
                now = dict(score=g.score(), fight=bool(g.fighting()), on=bool(e.b(SF2) & 8), play=g.run_())
                if sum(now["score"]) == sum(w["score"]) + 1:
                    R = ((e.w(RECB) << 16 | e.w(RECB + 2)) & 0xFFFF) // SIZE
                    w.update(goal=R, rec=Game.records(g)[R][0])
                    ev.append((w["f"], "GOAL", g.gsp(), g.clock(), bool(e.b(BAPS) & 4), hex(e.w(MARK)), e.b(GMODE), e.b(GMODE2), g.penbuf()))
                if now["on"]:
                    if not w["on"]:
                        w["seen"] = 0
                        w["t"] = w["f"]
                    w["seen"] += Game.places(g) == w.get("rec")
                    if w["f"] - w["t"] in (100, 200) and len(ev) < 60:
                        ev.append((w["f"], "pic"))
                for k, a, z in (("fight", "fight", "fight over"), ("on", "REPLAY", "replay over"), ("play", "play", "stopped")):
                    if now[k] != w[k]:
                        ev.append((w["f"], a if now[k] else z) + ((w["seen"] > 0,) if k == "on" and not now[k] else ([F.secs(g, t) for t in (0, 1)], [g.tmap(0), g.tmap(1)], [sum(g.pos(q) >= 0 for q in range(6 * t, 6 * t + 6)) for t in (0, 1)]) if k == "play" and now[k] else ()))
                w.update(now)
        e.run = one
    L.Game.__init__ = started
    L.play(rom, str(out / f"late{seed}.jsonl"), seed, ["goal"], ["near", "both"], [f"stops={stops}"])
    rows, cur = [], None
    for x in ev:
        if x[1] == "GOAL":
            cur = dict(goal=x[0], at=x[2:], ev=[])
            rows.append(cur)
        elif cur and not cur.get("play") and x[1] not in ("stopped", "pic"):
            cur["ev"].append((x[0] - cur["goal"],) + tuple(x[1:]))
            cur["play"] = x[1] == "play"
    (out / f"late{seed}.json").write_text(json.dumps(rows))
    kinds = Counter(("fight" if any(y[1] == "fight" for y in r["ev"]) else "no fight", sum(y[1] == "REPLAY" for y in r["ev"]), next((y[2] for y in r["ev"] if y[1] == "replay over"), None)) for r in rows)
    print(Path(rom).name, "seed", seed, "goals", len(rows), "(fight?, replays, goal shown):", dict(kinds), "marks", n["marks"], "auto", n["auto"], flush=True)
    for r in rows[:7]:
        print("  ", r["at"], r["ev"])


def quit(rom, st, out):
    """Abort Game from the pause menu 100, 250 and 330 frames after a goal; a new game: at its first drop the mark, then its first stoppages (an icing called) and a goal straight
    from its opening faceoff."""
    n = tap()
    out.mkdir(parents=True, exist_ok=True)
    g = Game(rom, 2, True)
    e = g.e
    for _ in range(400):
        e.run(1)
    play_on(g)
    base = e.serialize()
    for at in (100, 250, 330):
        e.unserialize(base)
        shoot(g, 1)
        e.run(at)
        menu(g, "START", 120)
        x = dict(at=at, paused=g.paused(), mark=hex(g.mark()[0]))
        for _ in range(6):
            menu(g, "DOWN", 30)
        e.screenshot(out / f"quit{at}.png")
        menu(g, "C", 200)
        for _ in range(3):
            if not g.paused():
                break
            menu(g, "C", 200)
        n.update(marks=0, auto=0, replays=0, goals=0)
        last = None
        for f in range(12000):
            e.run(1, hold=["START"] if f % 240 < 2 else [])
            c = g.clock()
            if g.gsp() == 0 and last is not None and 0 < c < last and not g.paused() and f > 600 and g.score() == [0, 0]:
                break
            last = c
        g.cpu()
        x.update(new_game=(f, g.gsp(), g.clock(), g.score()), mark_then=hex(g.mark()[0]))
        s = e.serialize()
        k = skaters(g, 0)[0]
        g.call([k], 0x04)                                                       # a whistle: offsides / icing
        F.wait(g, lambda: not g.run_(), 600)
        stop = not g.run_()
        F.wait(g, lambda: g.run_() and not g.paused(), 6000)
        x.update(whistle=stop, replays_at_whistle=n["replays"], mark_after=hex(g.mark()[0]), score=g.score())
        e.unserialize(s)
        shoot(g, 0)
        r = follow(g, out, f"first_goal{at}")
        x["first_goal"] = [(z["start"], z["frames"], z["goal_shown"], z["shown"]) for z in r["replays"]]
        print(Path(rom).name, x, flush=True)


def stale(rom, out, mode):
    """A game quit at 1-0 in the celebration, then Game Setup's play mode set to Practice (2) or Shootout (12): is the first goal there replayed?"""
    n = tap()
    out.mkdir(parents=True, exist_ok=True)
    g = Game(rom, 2, True)
    e = g.e
    e.run(400)
    play_on(g)
    shoot(g, 1)
    e.run(250)
    menu(g, "START", 120)
    for _ in range(6):
        menu(g, "DOWN", 30)
    menu(g, "C", 200)
    n.update(marks=0, auto=0, replays=0, goals=0, words=[])
    shot = 0
    for f in range(8000):
        live = e.b(SF9) >> 7 or e.b(GMODE2) & 1
        if not live or f < 600:
            e.setb(0xD282, mode)
        e.run(1, hold=["START"] if f % 240 < 3 and not (live and f > 600 and not g.paused()) else [])
        if live and f > 600 and f % 300 == 0 and g.run_() and not g.paused() and shot < 3:
            m = [hex(v) for v in g.mark()]
            print("  mark", m, "goal", shoot(g, shot % 2), "score", g.score())
            shot += 1
        if shot == 3 and f % 300 == 299:
            break
    print(Path(rom).name, "mode", mode, {k: v for k, v in n.items() if k != "words"}, flush=True)


def organ(rom, st, out):
    """A goal whose song plays; after the replay a pause and RESUME: PlayingSong, its slot and place each way, and against the control of the same pause without the replay before it."""
    import gen95_organ_resume_check as O
    out.mkdir(parents=True, exist_ok=True)
    g = Game(rom, 2, True)
    e = g.e
    e.unserialize((st / "mid0.state").read_bytes())
    g.cpu()
    play_on(g)
    shoot(g, 1)
    song = lambda: (e.w(SONG), O.song_slot(e), O.fields(e, O.song_slot(e))["pos"] if O.song_slot(e) is not None else None)
    log, was, quiet = [], False, []
    for f in range(2500):
        e.run(1)
        on = g.replaying()
        if on != was:
            log.append((f, "replay" if on else "over", song()))
            was = on
        if on:
            quiet.append(g.snd.rms[-1])
        if len(log) == 2 and f > log[1][0] + 100 and not g.paused():
            break
    log.append(("loudness in the replay", round(float(np.mean(quiet)), 1), "least of any 30 frames", round(min(float(np.mean(quiet[i:i + 30])) for i in range(0, len(quiet) - 30, 10)), 1)))
    menu(g, "START", 120)
    log.append(("paused", g.paused(), song()))
    for b in ("C", "START", "B", "C"):
        if not g.paused():
            break
        menu(g, b, 90)
    a = song()
    e.run(120)
    log.append(("resumed", not g.paused(), a, song(), "loudness", round(float(np.mean(g.snd.rms[-100:])), 1)))
    print(Path(rom).name, *log, sep="\n   ", flush=True)


def season(rom, st, out, case):
    """gen95_shootout_check's case (tied season games into the shootout) with marks and replays counted."""
    n = tap()
    import gen95_shootout_check as M
    sys.argv = ["x", rom, str(st), str(out), case]
    M.main()
    print(Path(rom).name, case, {k: v if k != "words" else v[-12:] for k, v in n.items()})


def games(rom, out, seed, original=False, playoff=False):
    out.mkdir(parents=True, exist_ok=True)
    n = tap()
    g = Game(rom, seed)
    e = g.e
    if playoff:
        e.setw(PLAYMODE, 3)
    n.update(marks=0, auto=0, replays=0, goals=0, words=[], hl_frames=0)
    if original:
        e.setw(MARK, 0xA5A5)
        e.setw(MARK + 2, 0xA5A5)
    seen, goals, idle, kept, s = [], [], 0, None, g.score()
    pens = 0
    for f in range(120000):
        if f % 60 == 0:
            g.cpu()
            if f % 1200 == 0:
                lowload.breathe()
        if not g.hl():
            if g.gsp() != (seen[-1][1] if seen else None):
                seen.append((f, g.gsp(), g.score()))
            if g.score() != s:
                goals.append((f, g.gsp(), g.clock(), g.score(), g.mark()[0] == 0x4752, bool(e.b(BAPS) & 4)))
                s = g.score()
        e.run(1, hold=["START"] if idle > 2400 and idle % 600 > 594 else [])
        idle = 0 if g.run_() and not g.paused() else idle + 1
        if g.gsp() >= 4 and not g.hl():                                              # the game is over: a second and a half more
            pens += 1
            if pens > 90:
                break
    per = [[e.w(a + 0x344 + 2 * q) for q in range(4)] for a in g.sm]
    import gen95_stats_check as S
    tot = {k: [sum(S.arr(e, t, v)) for t in (0, 1)] for k, v in (("goals", S.GOALS), ("assists", S.ASSISTS), ("shots", S.SHOTS))}
    print("   the players' goals, assists, shots added up", tot, "goal summary", e.w(0xC02C) // 6, "team shots", [e.w(a) for a in g.sm])
    r = dict(rom=Path(rom).name, seed=seed, frames=f, periods=seen, goals=goals, score=g.score(), period_goals=per, counts={k: v for k, v in n.items() if k != "words"}, words=n["words"])
    (out / f"game{seed}{'o' if original else ''}{'p' if playoff else ''}.json").write_text(json.dumps(r))
    print(f"{r['rom']} seed {seed}: {f} frames, periods {[x[1] for x in seen]}, score {r['score']}, by period {per}, goals {len(goals)} marked {sum(x[4] for x in goals)} penalty shots {sum(x[5] for x in goals)}, "
          f"replays {n['auto']}, in all {n['replays']}, highlight frames {n['hl_frames']}, words {n['words'][:7] if original else len(n['words'])}", flush=True)


def main():
    a = sys.argv[1:]
    lowload.gentle()
    if a[0] == "control":
        control(a[1], a[2])
    elif a[0] == "states":
        states(a[1], Path(a[2]))
    elif a[0] == "cases":
        cases(a[1], Path(a[2]), Path(a[3]), a[4:])
    elif a[0] == "rest":
        rest(a[1], a[2])
    elif a[0] in ("skip", "pause", "practice"):
        globals()[a[0]](a[1], Path(a[2]))
    elif a[0] == "stale":
        stale(a[1], Path(a[2]), int(a[3]))
    elif a[0] in ("quit", "organ"):
        globals()[a[0]](a[1], Path(a[2]), Path(a[3]))
    elif a[0] == "season":
        season(a[1], Path(a[2]), Path(a[3]), a[4])
    elif a[0] == "penshot":
        penshot(a[1], Path(a[2]), Path(a[3]))
    elif a[0] == "shootout":
        shootout(a[1], Path(a[2]), a[3], "stale" in a)
    elif a[0] == "late":
        late(a[1], Path(a[2]), int(a[3]), int(a[4]))
    elif a[0] in ("games", "watch"):
        games(a[1], Path(a[2]), int(a[3]), a[0] == "watch", "playoff" in a)
    elif a[0] == "compare":
        compare(Path(a[1]), Path(a[2]))


if __name__ == "__main__":
    main()
