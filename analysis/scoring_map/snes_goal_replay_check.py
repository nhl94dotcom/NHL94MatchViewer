"""NOSE4Web's "Replay after a goal" on the SNES (2026-12-30). Three hooks: Goal marks the goal ($4752; retail and LoROM 2 MB $7E:EFF4, SA-1 BW-RAM $40:A004)
with the score to come (+2); InProgress_exit (the stoppage's penalties done, the puck faceoff next) turns a mark whose score still stands into $4753 and holds the exit
back one step; Gameloop's jsl demoread plays the last 264 frames of the replay buffer once in the vertical view, any new button on any pad ending it.

Goals are forced (the puck put into a net: fights_4on4_check.SN.goal) from saved moments of computer games on the ORIGINAL ROM, played on from the same moment on the
original and on the build, a process each.

states ROM OUT                 the moments: just after the first faceoff, in the middle of period 1 (computer only; `person`: pad 1 on the home team as the menus leave it)
cases ROM STATES OUT [CASE ..] each case below from its moment. While the game plays, every replay record's picture (all 16 objects' places) is logged by its address; in
        the replay every frame's objects are compared with the record shown. Kept: the mark, the replay's start and length, how long before the goal it began and
        whether the goal was in it, what is in memory at the next faceoff's drop, video memory and colours 60 frames after it, music, loudness, pictures
compare OUT_A OUT_B            the original's case files against the build's: memory at the drop, word by word
skip ROM OUT                   pad 1 on the home team, a multitap in port 2: every button on pads 1-5 during the replay, directions, a button held from before it, presses
                               in the celebration just before it; the frames from the press to the end, what follows
pause ROM OUT                  pad 1's pause during the celebration, before the replay (resumed; or Instant Replay watched first), and Instant Replay after the next faceoff
penshot ROM STATES OUT         a penalty shot's goal: no mark, no replay
fight ROM OUT SEED [N]         (2 MB builds) N fights called in play, each again with a goal up to 20 frames before the call or just after
late ROM OUT SEED [STOPS]      (2 MB builds, Fighting: After Whistle) late_fight_check's stoppages, each from a goal, a pad's skater checking until a fight starts: goal, fight, replay, drop
lines ROM OUT | highlights ROM OUT | shootout ROM OUT GMGM...      line changes on; other games' highlights in a playoff game; Shootout mode
from ROM STATE                 a stuck moment `fight` kept, played on (the original ROM too)
bot ROM OUT SEED GOALS         the ROM bot on pad 2, pad 1 idle: does it ever cut a replay short
season ROM OUT                 (season shootout builds) a game tied by a last-second goal, overtime, its shootout with goals: replays in and outside it, the end
games ROM OUT SEED             a whole computer game: every goal and replay, the option's words every frame, the game's stats against its goal list
watch ROM OUT SEED             the same on the ORIGINAL ROM with $A5 in the option's words: does the game ever write there

python snes_goal_replay_check.py MODE ..."""
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fights_4on4_check as F  # noqa: E402
import lowload  # noqa: E402

RECBPR, REPLAYDELAY, SFLAGS, GMODE, HOR, MUSIC, BRIGHT = 0x0D1F, 0x0CA9, 0x15D8, 0x15D4, 0x15DA, 0x07F3, 0x0AD3
SIZE, FIRST, END = 0x7A, 0x577E, 0xE676                                       # replaystart $7E577E, replayend $7EE676
XPOS, YPOS, ROST, POSN, PNUM = 0x0D55, 0x0DB7, 0x13C3, 0x0F43, 0x12A3
A4 = 0x99
STATS = (0x15DE, 0x1D53)
s16 = F.s16


class Game(F.SN):
    person = False

    def __init__(self, rom, seed=1, lines=False, person=False):
        self.person = person
        super().__init__(rom, seed, lines)
        from snes_qr_check import Sound
        self.rom, m = str(rom), self.m
        self.snd = Sound(self.e)
        import ctypes as C
        L = self.e.lib
        self.vr = (C.c_ubyte * L.retro_get_memory_size(3)).from_address(L.retro_get_memory_data(3))
        self.mark = (m.bw, 0xA004) if m.sa1 else (self.e.ram, 0xEFF4)

    def cpu(self):
        if not self.person:
            super().cpu()

    def marks(self):
        b, o = self.mark
        return b[o] | b[o + 1] << 8, b[o + 2] | b[o + 3] << 8

    def replaying(self):
        return bool(self.m.w(SFLAGS) & 0x800)

    def rec(self):
        return self.m.w(RECBPR)

    def dt(self, r):
        return self.e.ram[r + 108]                                             # 80 bytes of objects, 18 of rosters, 2 heights, 8 of sounds

    def places(self):
        return [(self.m.w(a + 2 * k) + 2048) % 4096 - 2048 for k in range(16) for a in (XPOS, YPOS)]

    def stored(self, r):
        """The 16 objects' places in the record at r (5 bytes each: x low, y high / x high, y low, frame ...)."""
        b, out = bytes(self.e.ram[r:r + 80]), []
        for k in range(16):
            x, hh, y = b[5 * k:5 * k + 3]
            for lo, hi in ((x, hh & 15), (y, hh >> 4)):
                v = lo | hi << 8
                out.append(v - 4096 if v & 0x800 else v)
        return out


def before(r):
    return END - SIZE if r <= FIRST else r - SIZE


def after(r):
    return FIRST if r + SIZE >= END else r + SIZE


def snapshot(g):
    m = g.m
    return dict(stats={hex(a): m.w(a) for a in range(*STATS, 2)}, score=g.score(), gsp=g.gsp(), clock=g.clock(), spots=[g.xy(k) for k in range(15)],
                who=[(m.w(POSN + 2 * k), m.w(ROST + 2 * k), m.w(PNUM + 2 * k)) for k in range(12)],
                box=[F.secs(g, t) for t in (0, 1)], tmap=[g.tmap(0), g.tmap(1)], hor=m.w(HOR), sflags=m.w(SFLAGS), gmode=m.w(GMODE), view=(m.w(0xCEB), m.w(0xD37)))


def follow(g, out, tag, limit=9000, press=None, stop_at_drop=True, shots=True, more=60, until=None):
    """From the frame a goal counted: on until play goes on (then `more` frames), or `limit`. press(f, since_replay_began or None) -> (hold, hold2, tap)."""
    e, m = g.e, g.m
    r = dict(case=tag, mark=g.marks(), delay=m.w(REPLAYDELAY), score=g.score(), gsp=g.gsp(), clock=g.clock(), replays=[], music=m.w(MUSIC))
    goal_rec, cur, idle, drop, seen, music, rms, last = g.rec(), None, 0, None, [], [], [], None
    g.snd.take()
    for f in range(limit):
        if f % 60 == 0:
            g.cpu()
            if hasattr(g, "keep"):
                g.keep()
        kw = press(f, None if cur is None else f - cur["start"]) if press else {}
        if not kw and idle > 2400 and idle % 600 > 594:
            kw = dict(hold=["START"])
        e.run(1, **kw)
        rms.append(g.snd.take() or 0)
        on = g.replaying()
        if m.w(MUSIC) != (music[-1][1] if music else None):
            music.append((f, m.w(MUSIC)))
        if on and cur is None:
            cur = dict(start=f, end=None, frames=0, bad=0, before=0, after=0, goal_shown=False, hor_before=last[1] if last else None, view_before=last[0] if last else None,
                       first=None, paused=m.w(SFLAGS) & 1, rec=g.rec(), gmhl=bool(m.w(GMODE) & 16))
            seen, ring = [], {}
            for x in range(FIRST, END, SIZE):
                ring.setdefault(tuple(g.stored(x)), []).append(x)
        if on:
            hit = ring.get(tuple(g.places()))
            if hit:                                                            # a whole record on the screen (the same picture twice: the next one along)
                shown = min(hit, key=lambda x: (x - seen[-1]) % (END - FIRST)) if seen else hit[0]
                if not seen or seen[-1] != shown:
                    seen.append(shown)
            else:
                cur["bad"] += 1
            if shots and (f - cur["start"]) in (20, 120, 200, 250):
                e.screenshot(out / f"{tag}_r{len(r['replays'])}_{f - cur['start']:03d}.png")
        elif cur is not None:
            n = (END - FIRST) // SIZE
            since = (g.rec() - goal_rec) // SIZE % n                            # records made after the goal's
            at = [since - (g.rec() - x) // SIZE % n for x in seen]              # places from the goal's record: up to 299 back from the newest
            turn = at.index(min(at)) if at else 0                               # the forward pass is the run after the furthest step back
            fw = at[turn:]
            total = lambda lo, hi: sum(g.dt(FIRST + ((goal_rec - FIRST) // SIZE + v) % n * SIZE) for v in range(lo, hi))
            cur.update(end=f, frames=f - cur["start"], records=len(fw), first=fw[0] if fw else None, final=max(fw) if fw else None, goal_shown=bool(fw) and fw[0] <= 0 <= max(fw),
                       lead=total(fw[0], 0) if fw else None, tail=total(0, max(fw) + 1) if fw else None, in_order=all(0 < b - a < 4 for a, b in zip(fw, fw[1:-1])), hor_after=m.w(HOR), view_after=(m.w(0xCEB), m.w(0xD37)))
            r["replays"].append(cur)
            cur = None
            if shots:
                e.screenshot(out / f"{tag}_after{len(r['replays'])}.png")
        last = ((m.w(0xCEB), m.w(0xD37)), m.w(HOR))
        idle = 0 if g.run_() else idle + 1
        if until and until(f):
            r["until"] = f
            break
        if drop is None and g.run_() and f > 30:
            drop = f
            r["at_drop"] = snapshot(g)
            if stop_at_drop:
                for _ in range(more):
                    e.run(1)
                    rms.append(g.snd.take() or 0)
                r["vram"] = bytes(g.vr).hex() if False else None
                np.save(out / f"{tag}_vram.npy", np.frombuffer(bytes(g.vr), np.uint8))
                e.screenshot(out / f"{tag}_play.png")
                break
    r.update(drop=drop, mark_end=g.marks(), music=music, frames=f + 1, music_end=m.w(MUSIC))
    q = r["replays"][0] if r["replays"] else None
    if q:
        mean = lambda a, b: round(float(np.mean(rms[a:b])), 1) if b > a else None
        r["loud"] = dict(before=mean(max(0, q["start"] - 60), q["start"]), during=mean(q["start"] + 30, q["end"] - 30), after=mean(q["end"] + 30, q["end"] + 90), end=mean(max(0, len(rms) - 40), len(rms)))
    r["rms"] = [int(x) for x in rms[::10]]
    return r


def shoot(g, side, n=150):
    """The puck put into the net `side` defends: frames until the goal counted."""
    s0 = g.score()
    for q in range(n):
        if q % 60 < 2:
            g.goal(side, q == 0)
        g.e.run(1)
        if g.score() != s0:
            return q
    return None


def skaters(g, t):
    return [k for k in range(6 * t, 6 * t + 6) if 1 <= g.pos(k) <= 5]


def to_play(g, n=4000):
    F.wait(g, lambda: not g.run_(), n)
    return F.wait(g, g.run_, n)


def states(rom, out, person):
    out.mkdir(parents=True, exist_ok=True)
    g = Game(rom, 1, False, person)
    pre = "p" if person else ""
    assert F.wait(g, g.run_, 3000)
    (out / f"{pre}now.state").write_bytes(bytes(g.e.serialize()))
    g.set_clock(2, 0)                                                         # the first period run out, then the second's first frames of play
    F.wait(g, lambda: g.gsp() == 1 and g.run_(), 12000)
    print("second period", g.gsp(), g.clock(), g.run_())
    (out / f"{pre}start2.state").write_bytes(bytes(g.e.serialize()))
    for i in range(3):
        n = 0
        while n < 700 + 200 * i:
            g.cpu()
            g.e.run(1, hold=["START"] if not g.run_() and n % 400 > 394 else [])
            n += 1
        assert F.wait(g, lambda: g.run_() and not g.penbuf() and not g.boxlist(0) and not g.boxlist(1), 9000)
        (out / f"{pre}mid{i}.state").write_bytes(bytes(g.e.serialize()))
        print(pre, "mid", i, g.gsp(), g.clock(), g.score(), g.tmap(0), g.tmap(1))


CASES = ["early0", "early1", "start2", "goal0", "goal1", "goal0b", "goal1b", "again", "last0", "last1", "end3", "ot", "delayed0", "delayed1", "both", "pp", "sh", "two", "goalie"]


def cases(rom, st, out, names):
    out.mkdir(parents=True, exist_ok=True)
    g = Game(rom, 1)
    load = lambda n: g.e.unserialize((st / f"{n}.state").read_bytes())
    for c in names or CASES:
        load({"early0": "now", "early1": "now", "start2": "start2", "goal0b": "mid1", "goal1b": "mid2"}.get(c, "mid0"))
        side, kw, note = int(c[-1]) if c[-1] in "01" else 0, {}, {}
        g.level((2, 1))
        if c == "end3":
            g.set_clock(2, 2)
        if c in ("last0", "last1"):
            g.set_clock(2, 0)
        if c == "ot":
            g.level()
            g.set_clock(200, 3)
        if c in ("last0", "last1", "end3", "ot"):
            period = g.gsp()
            hl = []

            def gone(f, box=[0]):
                hl.append(int(g.m.w(GMODE) & 16 > 0))
                box[0] = box[0] + 1 if g.gsp() != period else 0
                return box[0] > 2400
            kw = dict(limit=12000, stop_at_drop=False, until=gone)
        if c in ("pp", "sh", "two"):                                          # one (or a man each side) already in the box
            for t in ((1,) if c == "pp" else (0,) if c == "sh" else (0, 1)):
                g.call(skaters(g, t)[:1])
            to_play(g)
            note["boxes"] = [F.secs(g, 0), F.secs(g, 1)]
            side = 1
        if c in ("delayed0", "delayed1", "both"):
            for t in (0, 1) if c == "both" else (side,):
                g.call(skaters(g, t)[:1])
            g.m.setw(GMODE, g.m.w(GMODE) | 8)
        if c == "goalie":                                                     # their goalie pulled in the stoppage before
            side = 1
        q = shoot(g, side)
        if q is None:
            print(c, "NO GOAL", flush=True)
            continue
        if c == "again":                                                      # a second goal as soon as play goes on
            first = follow(g, out, "again_first", shots=False, more=0)
            q = shoot(g, 1)
            note["first"] = dict(replays=first["replays"], drop=first["drop"])
        r = follow(g, out, c, **kw)
        r.update(goal_after=q, **note)
        if kw:
            r["highlights"] = sum(hl)
        (out / f"{c}.json").write_text(json.dumps(r))
        R = [(x["start"], x["frames"], x["records"], x["lead"], x["tail"], x["first"], x["final"], x["goal_shown"], x["in_order"], x["bad"], "hl" if x["gmhl"] else "") for x in r["replays"]]
        print(f"{c}: mark {hex(r['mark'][0])} replays {R} drop {r['drop']} gsp {r['gsp']}->{g.gsp()} score {g.score()} end mark {r['mark_end']} loud {r.get('loud')} music {r['music'][:6]}", flush=True)
        lowload.breathe()


PADS = ("hold", "hold2", "hold3", "hold4", "hold5")


def five_pads():
    """emu.Emu with a multitap in port 2 (Snes9x) and a fifth pad."""
    import emu
    import menu_shots
    make, plain, run = menu_shots.emulator, emu.Emu._state, emu.Emu.run
    held5 = set()

    def state(self, port, device, index, id_):
        return int(id_ in held5) if port == 4 and device & 255 == 1 else plain(self, port, device, index, id_)

    def run5(self, n=1, hold5=(), **kw):
        held5.clear()
        held5.update(self.PAD[b] for b in hold5)
        run(self, n, **kw)
    emu.Emu._state, emu.Emu.run = state, run5

    def emulator(rom):
        e = make(rom)
        e.lib.retro_set_controller_port_device(1, 0x101)
        return e
    menu_shots.emulator = emulator


def at_goal(g, side=0, wait=500):
    for _ in range(wait):
        g.e.run(1)
    F.wait(g, lambda: g.run_() and not g.penbuf(), 4000)
    assert shoot(g, side) is not None


def skip(rom, out):
    out.mkdir(parents=True, exist_ok=True)
    five_pads()
    g = Game(rom, 1, False, True)
    e, m = g.e, g.m
    print("multitap seen", hex(m.w(0x1A0C)), "pads' teams", [m.w(0x1C84 + 2 * k) for k in range(5)])
    at_goal(g)
    keep = []
    while not g.replaying():                                                  # to 40 frames before the replay
        keep = keep[-39:] + [e.serialize()]
        e.run(1)
        assert len(keep) < 60
    st, lead, rows = keep[0], len(keep), []

    def trial(name, press, look=420):
        e.unserialize(st)
        start = end = None
        for f in range(lead + 420):
            on = g.replaying()
            if on and start is None:
                start = f
            if start is not None and not on:
                end = f - start
                break
            e.run(1, **press(f - lead))
        paused = drop = again = 0
        for f in range(900):
            e.run(1, **press(end + f if end else 0))
            paused += m.w(SFLAGS) & 1
            again += g.replaying()
            if g.run_():
                drop = f
                break
        r = dict(name=name, end=end, paused_frames=paused, again=again, drop=drop, mark=g.marks()[0])
        rows.append(r)
        print(r, flush=True)
    tap = lambda pad, b, at, n=4: lambda f: {PADS[pad]: [b]} if at <= f < at + n else {}
    trial("nothing", lambda f: {})
    for b in ("A", "B", "X", "Y", "L", "R", "START", "SELECT", "UP", "LEFT"):
        trial(f"pad1 {b}", tap(0, b, 120))
    for p in range(1, 5):
        for b in ("B", "START"):
            trial(f"pad{p + 1} {b}", tap(p, b, 120))
    trial("pad1 B 1 frame", tap(0, "B", 120, 1))
    trial("pad1 B at 5 (the fade)", tap(0, "B", 5))
    trial("pad1 B at 25 (the fade)", tap(0, "B", 25))
    trial("pad1 B at 70", tap(0, "B", 70))
    trial("pad1 B in its last frames", tap(0, "B", rows[0]["end"] - 3))
    trial("held B from before", lambda f: dict(hold=["B"]) if f >= -30 else {})
    trial("held B, then A too", lambda f: dict(hold=["B"] + (["A"] if 120 <= f < 124 else [])) if f >= -30 else {})
    trial("held B, let go", lambda f: dict(hold=["B"]) if -30 <= f < 100 else {})
    trial("B tapped 10 before", tap(0, "B", -10))
    for n in (20, 60):                                                       # still down as the skip's fade ends: the game pauses on START held
        trial(f"pad1 START for {n}", tap(0, "START", 120, n))
    trial("mashing B all the way", lambda f: dict(hold=["B"]) if f % 8 < 4 else {})
    (out / "skip.json").write_text(json.dumps(rows))


def pause(rom, out):
    out.mkdir(parents=True, exist_ok=True)
    g = Game(rom, 1, False, True)
    e, m = g.e, g.m
    at_goal(g)
    for _ in range(150):
        e.run(1)
    st = e.serialize()

    def tap(b, w):
        e.run(4, hold=[b])
        e.run(w)

    def watch():                                                             # Instant Replay from the pause menu: played, left with START
        for _ in range(6):
            if m.w(0x0D15) == 1:
                break
            tap("DOWN", 20)
        tap("A", 300)
        on = g.replaying()
        for _ in range(3):
            tap("B", 60)
        e.screenshot(out / f"{name}_instant.png")
        tap("START", 300)
        return on, g.replaying()
    for name in ("plain", "paused", "instant", "later"):
        e.unserialize(st)
        note = {}
        if name in ("paused", "instant"):
            tap("START", 200)
            note["paused"] = m.w(SFLAGS) & 1
            if name == "instant":
                note["instant"] = watch()
            for _ in range(5):
                if not m.w(SFLAGS) & 1:
                    break
                tap("START", 120)
            note["resumed"] = not m.w(SFLAGS) & 1
        r = follow(g, out, "pause_" + name)
        if name == "later":
            for _ in range(200):
                e.run(1)
            tap("START", 200)
            note["paused"], note["instant"] = m.w(SFLAGS) & 1, watch()
            c = g.clock()
            for _ in range(5):
                if not m.w(SFLAGS) & 1:
                    break
                tap("START", 120)
            e.run(200)
            note["clock goes on"] = [c, g.clock()]
        print(name, note, "replays", [(x["start"], x["frames"], x["goal_shown"], x["lead"], x["tail"]) for x in r["replays"]], "drop", r["drop"], r["score"], r["mark_end"], flush=True)
        (out / f"pause_{name}.json").write_text(json.dumps(r))


def penshot(rom, st, out):
    out.mkdir(parents=True, exist_ok=True)
    g = Game(rom, 1)
    e, m = g.e, g.m
    for n in range(4):
        e.unserialize((st / f"mid{n % 3}.state").read_bytes())
        F.wait(g, lambda: g.run_() and 0 <= s16(m.w(0xAD9)) < 24 and g.pos(m.w(0xAD9) // 2) > 0 and (m.w(0xAD9) >= 12) == (n % 2 == 1), 9000)
        sh = m.w(0xAD9)
        t = int(sh >= 12)
        m.setw(0x1E8D, sh)
        g.call([skaters(g, 1 - t)[0]], 0x24)
        m.setw(GMODE, m.w(GMODE) | 8)
        ok = F.wait(g, lambda: m.w(0x163A) and s16(m.w(0xAD9)) == sh and g.run_() | 1, 9000)
        e.run(60)
        s0, seen, q = g.score(), 0, None
        for f in range(400):
            if f % 60 < 2 and g.score() == s0 and m.w(0x163A):
                g.goal(1 - t, f == 0)
            e.run(1)
            if g.score() != s0:
                q = f
                break
        r = follow(g, out, f"penshot{n}")
        print(f"penalty shot {n}: team {t}, live {ok}, goal {q}, score {s0} -> {g.score()}, mark {r['mark']}, replays {len(r['replays'])}, drop {r['drop']}", flush=True)
        (out / f"penshot{n}.json").write_text(json.dumps(dict(r, goal=q)))


def fight(rom, out, seed, n):
    from collections import deque
    out.mkdir(parents=True, exist_ok=True)
    g, got, f, ring = Game(rom, seed), 0, 0, deque(maxlen=26)
    while got < n and f < 60000:
        if f % 60 == 0:
            g.cpu()
            if g.clock() < 60 and g.run_():
                g.set_clock(250)
        g.want(not g.boxlist(0) and not g.boxlist(1), False)
        ring.append(bytes(g.e.serialize())) if g.run_() else ring.clear()
        was = g.run_()
        g.e.run(1)
        f += 1
        if not (was and any(c == g.FIGHT for c, _ in g.penbuf()) and len(ring) == 26):
            continue
        got += 1
        there = bytes(g.e.serialize())
        for side, back in ((0, 24), (1, 14), (0, 13), (1, 12), (0, 11), (1, 10), (0, 9)):
            g.e.unserialize(ring[26 - back])
            g.want(True, False)
            s0, tf, tg = g.score(), None, None
            for q in range(80):
                if q < 2 and g.score() == s0:
                    g.goal(side, q == 0)
                g.e.run(1)
                if tf is None and any(c == g.FIGHT for c, _ in g.penbuf()):
                    tf = q
                if tg is None and g.score() != s0:
                    tg = q
                    break
            if tg is None:
                print(f"fight {got} side {side} back {back}: no goal (the whistle first)", flush=True)
                continue
            g.keep = lambda: g.want(False, None)
            fought, here = [0], bytes(g.e.serialize())

            def look(k, since):
                fought[0] += g.fighting()
                return {}
            r = follow(g, out, f"fight{seed}_{got}_{side}{back}", press=look)
            r.update(gap=None if tf is None else tg - tf, fought=fought[0])
            (out / f"{r['case']}.json").write_text(json.dumps(r))
            if r["drop"] is None:                                             # stuck: the goal's moment kept, to play on the original (`from`)
                (out / f"{r['case']}.state").write_bytes(here)
            print(f"fight {got} side {side} back {back}: goal {tg} fight {tf} fought {fought[0]} frames, mark {hex(r['mark'][0])} replays {[(x['start'], x['frames'], x['goal_shown'], x['lead'], x['tail'], x['hor_before'], x['hor_after']) for x in r['replays']]} "
                  f"drop {r['drop']} box {r.get('at_drop', {}).get('box')} tmap {r.get('at_drop', {}).get('tmap')} end {r['mark_end']}", flush=True)
        del g.keep
        g.e.unserialize(there)
        g.want(False, None)
        F.wait(g, lambda: g.run_() and not g.fighting(), 6000)
        for t in (0, 1):
            for i in g.boxlist(t):
                g.setdst(t, i, g.dst(t, i) & 0xF800 | 4)
        ring.clear()
        lowload.breathe()


def play_from(rom, state):
    """A kept moment played on: when play goes on, the penalty buffer, whether anyone still fights."""
    g = Game(rom, 1)
    g.e.unserialize(Path(state).read_bytes())
    seen = [(0, g.penbuf(), g.score(), g.fighting())]
    for f in range(9000):
        if f % 60 == 0:
            g.cpu()
            g.want(False, None)
        g.e.run(1, hold=["START"] if f > 2400 and f % 600 > 594 else [])
        now = (g.penbuf(), g.score(), g.fighting())
        if now != seen[-1][1:]:
            seen.append((f, *now))
        if g.run_() and f > 30:
            break
    print(Path(rom).name, Path(state).name, "play goes on" if g.run_() else "STUCK", f, seen[:8])


def late(rom, out, seed, stops):
    import late_fight_check as L
    out.mkdir(parents=True, exist_ok=True)
    ev, box = [], {}
    init = L.Game.__init__

    def started(self, *a):
        init(self, *a)
        g, e, run = self.g, self.e, self.e.run
        was = dict(score=g.score(), fight=False, on=False, play=True, f=0, made=0, delay=0, rec=0, seen=0, ring=None, shot=0)

        def one(n=1, **kw):
            for _ in range(n):
                run(1, **kw)
                was["f"] += 1
                now = dict(score=g.score(), fight=g.fighting(), on=bool(g.m.w(SFLAGS) & 0x800), play=g.run_())
                r, delay = g.m.w(RECBPR), g.m.w(REPLAYDELAY)
                was["made"] += (r - was["rec"]) // SIZE % 300 if r != was["rec"] else 0            # records made since the goal
                if sum(now["score"]) == sum(was["score"]) + 1:
                    ev.append((was["f"], "GOAL"))
                    was.update(made=0, goal=r)
                elif delay != was["delay"] and delay > was["delay"] or was["delay"] > delay == 0:
                    ev.append((was["f"], "delay", was["delay"], delay))
                if now["on"] and not was["on"]:
                    ring = {tuple(Game.stored(g, x)): x for x in range(FIRST, END, SIZE)}
                    was.update(ring=ring, seen=0, shot=was["f"], pics=was.get("pics", 0) + 1)
                if now["on"]:
                    was["seen"] |= was["made"] < 299 and was["ring"].get(tuple(Game.places(g))) == was.get("goal")
                    if was["f"] - was["shot"] in (100, 200) and was["pics"] < 6:
                        e.screenshot(out / f"late{seed}_{was['pics']}_{was['f'] - was['shot']}.png")
                for k, a, z in (("fight", "fight", "fight over"), ("on", "REPLAY", "replay over"), ("play", "play", "stopped")):
                    if now[k] != was[k]:
                        ev.append((was["f"], a if now[k] else z) + (([len(F.secs(g, t)) for t in (0, 1)], [g.tmap(0), g.tmap(1)], [sum(g.pos(q) >= 0 for q in range(6 * t, 6 * t + 6)) for t in (0, 1)]) if k == "play" and now[k]
                                  else (was["made"], g.m.w(HOR)) if k == "on" and now[k] else (bool(was["seen"]),) if k == "on" else ()))
                was.update(now, rec=r, delay=delay)
        e.run = one
    L.Game.__init__ = started
    L.play(rom, str(out / f"late{seed}.jsonl"), seed, ["goal"], ["near", "both"], ["after", f"stops={stops}"])
    rows, cur = [], None
    for x in ev:
        if x[1] == "GOAL":
            cur = dict(goal=x[0], ev=[])
            rows.append(cur)
        elif cur and not cur.get("play") and x[1] != "stopped":
            cur["ev"].append((x[0] - cur["goal"],) + tuple(x[1:]))
            cur["play"] = x[1] == "play"
    (out / f"late{seed}.json").write_text(json.dumps(rows))
    kinds = Counter(("fight" if any(y[1] == "fight" for y in r["ev"]) else "no fight", "goal shown" if any(y[1:3] == ("replay over", True) for y in r["ev"]) else "GOAL NOT SHOWN") for r in rows)
    print(Path(rom).name, "seed", seed, "goals", len(rows), dict(kinds), flush=True)
    for r in rows[:6]:
        print("  ", r["ev"])


def bot(rom, out, seed, goals):
    """The ROM bot (pad 2's words are its own): goals for each side with pad 1 idle; every replay's length, and what the pads' new-press words held while it played."""
    import snes_rom_bot_check as K
    out.mkdir(parents=True, exist_ok=True)
    g = Game.__new__(Game)
    e, m = K.begin(rom, seed)
    g.rom, g.e, g.m, g.person, g.fi, g.mark = str(rom), e, m, True, 0xE74E, (m.bw, 0xA004)
    from snes_qr_check import Sound
    g.snd = Sound(e)
    import ctypes as C
    g.vr = (C.c_ubyte * e.lib.retro_get_memory_size(3)).from_address(e.lib.retro_get_memory_data(3))
    print("controllers' teams", [m.w(0x1C84 + 2 * k) for k in range(5)])
    rows = []
    for n in range(goals):
        play_new = Counter()
        for _ in range(300):
            e.run(1)
            play_new[m.w(0xAB8 + 2) != 0] += 1
        F.wait(g, lambda: g.run_() and not g.penbuf(), 6000)
        if g.clock() < 40:
            g.set_clock(200)
        if shoot(g, n % 2) is None:
            continue
        held = [Counter(), Counter()]

        def look(f, since):
            if since is not None and since > 3:
                for q in (0, 1):
                    held[q][hex(m.w(0xAB8 + 2 * q))] += 1
            return {}
        r = follow(g, out, f"bot{seed}_{n}", press=look, shots=n == 0)
        rows.append((n % 2, [(x["start"], x["frames"], x["goal_shown"]) for x in r["replays"]], r["drop"], r["mark_end"], play_new[True], [dict(h) for h in held]))
        print(rows[-1], flush=True)
    (out / f"bot{seed}.json").write_text(json.dumps(rows))


def lines(rom, out):
    """Line changes on, pad 1 a person's (no presses): goals for each side from the same moment on any ROM, to compare the next faceoff's line-ups (compare)."""
    out.mkdir(parents=True, exist_ok=True)
    g = Game(rom, 1, True, True)
    for _ in range(600):
        g.e.run(1)
    F.wait(g, lambda: g.run_() and not g.penbuf(), 4000)
    st = g.e.serialize()
    for c, side, pick in (("lines0", 0, None), ("lines1", 1, None), ("lines0down", 0, "DOWN"), ("lines1up", 1, "UP")):
        g.e.unserialize(st)
        if shoot(g, side) is None:
            print(c, "NO GOAL")
            continue
        r = follow(g, out, c, press=(lambda f, since: dict(hold=[pick]) if not g.replaying() and f > 380 and f % 20 < 4 else {}) if pick else None)
        (out / f"{c}.json").write_text(json.dumps(r))
        print(c, [(x["start"], x["frames"], x["goal_shown"]) for x in r["replays"]], r["drop"], r["at_drop"]["who"] if "at_drop" in r else None, flush=True)


def highlights(rom, out):
    """A playoff game in memory (the SNES plays other games' highlights only then), its periods cut short, a goal of ours in each: in the highlights, any goal, mark, replay."""
    g = Game(rom, 1)
    g.m.setw(0x34BC, 2)
    m, e = g.m, g.e
    b, o = g.mark
    hl = Counter()
    still = was = 0
    ours = replays = 0
    s0, on0, per = g.score(), False, -1
    out.mkdir(parents=True, exist_ok=True)
    f = 0
    while f < 90000 and g.gsp() < 3:
        if f % 60 == 0:
            g.cpu()
        if g.gsp() != per and g.run_() and not m.w(GMODE) & 16:
            per = g.gsp()
            g.set_clock(20)
            ours += shoot(g, per % 2) is not None
            s0 = g.score()
        still = 0 if g.run_() else still + 1
        e.run(1, hold=["START"] if still > 9000 and f % 150 < 4 else [])
        f += 1
        h, on = bool(m.w(GMODE) & 16), g.replaying()
        hl["frames"] += h
        hl["began"] += h and not was
        hl["score changes"] += h and bool(was) and g.score() != s0
        hl["marked"] += h and bool(b[o])
        hl["replay"] += h and on
        replays += on and not on0 and not h
        if h and hl["frames"] in (200, 600):
            e.screenshot(out / f"hl{hl['frames']}.png")
        s0, was, on0 = g.score(), h, on
    print(f"{Path(rom).name}: {f} frames, period {g.gsp()}, our goals {ours}, their replays {replays}, highlights {dict(hl)}, score {g.score()}", flush=True)


def shootout(rom, out, results, poke=False):
    """Shootout mode by snes_shootout_mode_check, results forced: marks and replays counted every frame."""
    import menu_shots
    import snes_shootout_mode_check as SM
    make, n = menu_shots.emulator, Counter()

    def emulator(r):
        from snes_60fps_cvc import Mem
        e = make(r)
        m, run = Mem(e, r), e.run
        b, o = (m.bw, 0xA004) if m.sa1 else (e.ram, 0xEFF4)
        w = dict(s=0)

        def one(k=1, **kw):
            for _ in range(k):
                run(1, **kw)
                n["frames in a shootout"] += bool(m.w(0x1D81))
                n["replay"] += bool(m.w(SFLAGS) & 0x800)
                n["marked"] += bool(b[o] | b[o + 1])
                s = m.w(0x178E) + m.w(0x1790)
                n["goals"] += bool(m.w(0x1D81)) and s == w["s"] + 1
                w["s"] = s
                if poke and not m.w(0x1D81):                                  # a menu whose Play Mode line is elsewhere: set in memory
                    m.setw(0x34BC, 4)
        e.run = one
        return e
    menu_shots.emulator = emulator
    sys.argv = ["x", rom, str(out), "--results=" + results, "--pad"]
    SM.main()
    print(Path(rom).name, "shootout mode:", dict(n))


def season(rom, out):
    """(season shootout builds) A regular season game, pad 1 at home: a goal ties it 2-2 in period 3's last seconds, overtime runs out, then its shootout with both first
    attempts and the home team's later ones put in: replays outside and in the shootout, how it ends."""
    out.mkdir(parents=True, exist_ok=True)
    g = Game(rom, 1, False, True)
    e, m = g.e, g.m
    for _ in range(600):
        e.run(1)
    F.wait(g, lambda: g.run_() and not g.penbuf(), 4000)
    m.setw(0x34BC, 0)
    for a in (0x178E, 0x1790) + tuple(0x177E + 2 * i for i in range(8)):
        m.setw(a, 0)
    for a, v in ((0x178E, 1), (0x1790, 2), (0x177E, 1), (0x1780, 2), (0x1630, 2), (0x1632, 6)):
        m.setw(a, v)
    print("tying goal", shoot(g, 1), g.score(), "mark", [hex(v) for v in g.marks()], flush=True)
    log, so, on, ot, at, done, over, f, menu, still, last = [], False, False, False, None, None, None, 0, False, 0, None
    count, tries, prev = Counter(), 0, g.score()
    while f < 60000:
        hold, s = [], bool(m.w(0x1D81) & 0xFF)
        if s != so:
            log.append((f, "shootout" if s else "shootout over", g.score(), [hex(v) for v in g.marks()], "gsp", g.gsp()))
            so = s
        r = g.replaying()
        if r and not on:
            count["in the shootout" if s else "outside"] += 1
            log.append((f, "REPLAY", g.score(), "in the shootout" if s else ""))
        on = r
        if s:
            count["marked frames in the shootout"] += g.marks()[0] != 0
            if not menu and m.w(SFLAGS) & 0x400:
                for _ in range(30):
                    e.run(1)
                e.run(8, hold=["B"])
                menu = True
            t = m.w(GMODE)
            if t != at:
                at, tries, done = t, tries + 1, False
            y, held = s16(m.w(0x0DD3)), s16(m.w(0x0AD9)) >= 0
            if held and not done and not m.w(SFLAGS) & 1:
                if abs(y) <= 100:
                    hold = ["UP" if y >= 0 else "DOWN"] if t == 0 else []
                elif tries <= 2 or t == 0:
                    d = 1 if y > 0 else -1
                    m.setw(0x0AD9, 0xFFFF)
                    m.setw(0x0AE7, 0xFFFF)
                    for a, v in ((0x0D71, 0), (0x0DD3, d * 262), (0x0DF9, 0), (0x0E01, 0), (0x0EDF, 0), (0x0EFF, d * 3000)):
                        m.setw(a, v & 0xFFFF)
                    for k in range(12):
                        if g.pos(k) == 0:
                            m.setw(0x0D55 + 2 * k, 120)
                    done = True
        elif g.gsp() == 3 and not ot and g.run_() and 10 < g.clock():
            m.setw(0x1632, 3)
            ot = True
            log.append((f, "overtime", g.score()))
        if g.score() != prev:
            log.append((f, "score", g.score(), "attempt" if s else "", tries if s else ""))
            count["shootout goals"] += s and sum(g.score()) == sum(prev) + 1
            prev = g.score()
        c = g.clock()
        still = 0 if c != last or s or r else still + 1
        last = c
        if still > 900:
            hold, still = ["START"], still if still < 906 else 0
        e.run(1, hold=hold)
        f += 1
        if g.gsp() >= 4 and over is None:
            over = f
            log.append((f, "game over", g.score()))
        if over and f - over in (300, 900):
            e.screenshot(out / f"season_{f - over}.png")
        if over and f - over > 1200:
            break
    print(Path(rom).name, dict(count), "attempts", tries, "end", g.gsp(), g.score(), flush=True)
    for x in log:
        print("  ", x)


def games(rom, out, seed, original=False):
    out.mkdir(parents=True, exist_ok=True)
    g = Game(rom, seed)
    e, m = g.e, g.m
    if g.clock() > 300:
        g.set_clock(300)
    b, o = g.mark
    if original:
        for k in range(4):
            b[o + k] = 0xA5
    vals, goals, reps, cur, s0, idle, hl_goals, wrote, over = Counter(), [], [], None, g.score(), 0, 0, 0, 0
    last, top, seen = bytes(b[o:o + 4]), 0, []
    pgs = lambda: [sum(m.w(0x177E + 4 * p + 2 * t) for p in range(4)) for t in (0, 1)]
    kept = (g.score(), pgs())
    for f in range(150000):
        if not m.w(GMODE) & 16:
            if g.gsp() != (seen[-1][1] if seen else None):
                seen.append((f, g.gsp(), g.score(), m.w(0x1D81)))
            if g.gsp() < top:                                                  # back at the menus or a new game: over
                break
            top = max(top, g.gsp())
            if f % 30 == 0:
                kept = (g.score(), pgs())
        if f % 60 == 0:
            g.cpu()
            if f % 1200 == 0:
                lowload.breathe()
            if g.gsp() in (1, 2) and g.clock() > 300:
                g.set_clock(300)
        e.run(1, hold=["START"] if idle > 2400 and idle % 600 > 594 and over < 5 else [])
        now = bytes(b[o:o + 4])
        if now != last:
            wrote += 1
            vals[(now[0] | now[1] << 8, now[2] | now[3] << 8)] += 1
            last = now
        hl, on = m.w(GMODE) & 16, g.replaying()
        if g.score() != s0:
            if not hl and sum(g.score()) == sum(s0) + 1:
                goals.append(dict(f=f, gsp=g.gsp(), clock=g.clock(), score=g.score(), marked=now[:2] == b"\x52\x47", pen=m.w(0x163A)))
            hl_goals += bool(hl)
            s0 = g.score()
        if on and cur is None:
            cur = [f, None, bool(hl), len(goals)]
        if not on and cur:
            cur[1] = f - cur[0]
            reps.append(cur)
            cur = None
        idle = 0 if g.run_() else idle + 1
        over = over + 1 if g.gsp() == 4 or (idle and g.gsp() == 3 and g.score()[0] != g.score()[1]) else 0
        if over > 1500:
            break
    n = m.w(0x30F4) if m.w(0x30F4) < 700 else None
    end, pg = kept
    r = dict(rom=Path(rom).name, seed=seed, frames=f, gsp=top, score=end, periods=seen, period_goals=pg, goals=goals, replays=reps, highlight_score_changes=hl_goals, words=[(list(k), v) for k, v in vals.items()], writes=wrote, summary=n)
    (out / f"game{seed}{'o' if original else ''}.json").write_text(json.dumps(r))
    each = Counter(x[3] for x in reps)
    print(f"{Path(rom).name} game {seed}: {f} frames, period {top}, {end}, period goals {pg}, goals {len(goals)} (marked {sum(x['marked'] for x in goals)}, penalty shots {sum(x['pen'] > 0 for x in goals)}), "
          f"replays {len(reps)} of {sorted({x[1] for x in reps})[:1]}-{sorted({x[1] for x in reps})[-1:]} frames, one a goal {all(v == 1 for v in each.values())}, in highlights {sum(x[2] for x in reps)}, "
          f"score changes in highlights {hl_goals}, the words written {wrote} times: {[(hex(k[0]), k[1]) for k in vals][:14]}", flush=True)


def compare(a, b):
    tot = 0
    for p in sorted(a.glob("*.json")):
        if not (b / p.name).exists():
            print(p.stem, "missing")
            continue
        x, y = json.loads(p.read_text()), json.loads((b / p.name).read_text())
        d = []
        if x.get("at_drop") and y.get("at_drop"):
            u, v = x["at_drop"], y["at_drop"]
            d = [(k, u[k], v[k]) for k in u if k != "stats" and u[k] != v[k]] + [(k, u["stats"][k], v["stats"][k]) for k in u["stats"] if u["stats"][k] != v["stats"][k]]
        f = [q / f"{p.stem}_vram.npy" for q in (a, b)]
        vr = None
        if all(q.exists() for q in f):
            s, t = map(np.load, f)
            w = np.nonzero(s != t)[0]
            vr = Counter(int(i) >> 12 for i in w)
        late = (y["drop"] or 0) - (x["drop"] or 0)
        print(f"{p.stem}: drop {x['drop']} / {y['drop']} (+{late}), replay {[r['frames'] for r in y['replays']]}, {len(d)} differences {d[:14]} vram by 4K {dict(vr) if vr else vr}")
        tot += len(d)
    print("total", tot)


def main():
    lowload.gentle()
    a = sys.argv[1:]
    if a[0] == "states":
        states(a[1], Path(a[2]), "person" in a)
    elif a[0] == "cases":
        cases(a[1], Path(a[2]), Path(a[3]), a[4:])
    elif a[0] == "skip":
        skip(a[1], Path(a[2]))
    elif a[0] == "pause":
        pause(a[1], Path(a[2]))
    elif a[0] == "penshot":
        penshot(a[1], Path(a[2]), Path(a[3]))
    elif a[0] == "fight":
        fight(a[1], Path(a[2]), int(a[3]), int(a[4]) if len(a) > 4 else 2)
    elif a[0] == "lines":
        lines(a[1], Path(a[2]))
    elif a[0] == "highlights":
        highlights(a[1], Path(a[2]))
    elif a[0] == "shootout":
        shootout(a[1], Path(a[2]), a[3], "poke" in a)
    elif a[0] == "from":
        play_from(a[1], a[2])
    elif a[0] == "bot":
        bot(a[1], Path(a[2]), int(a[3]), int(a[4]))
    elif a[0] == "late":
        late(a[1], Path(a[2]), int(a[3]), int(a[4]) if len(a) > 4 else 12)
    elif a[0] == "season":
        season(a[1], Path(a[2]))
    elif a[0] in ("games", "watch"):
        games(a[1], Path(a[2]), int(a[3]), a[0] == "watch")
    elif a[0] == "compare":
        compare(Path(a[1]), Path(a[2]))


if __name__ == "__main__":
    main()
