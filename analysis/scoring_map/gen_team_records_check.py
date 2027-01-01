"""NOSE4Web's "User Records for every team" (Genesis, 2026-12-29): the game's save memory has records for 28 teams; teams 28-33 get the unused
bytes after the name log (player records $E20-$108F, crowd records $1090-$10EF), nothing else moves.

  games ROM OUT LAYOUT SEED H:V ... [--from=SAVE]   User Records on, a game for each pair (teams picked by the pad, its last seconds played with
                       random counts, users and crowd peak put in), a reset after each. The whole save after a game against UpdateRecords worked
                       out again in Python from the save before it and the counts; before the game every Player Card of both teams and the Crowd
                       Meter page, read from video memory, against the save. LAYOUT: new, or old (the original's addresses, past the end of the
                       table too). SAVE: a save to start from (from another ROM); the last one is left in OUT/last.sav
  names ROM OUT LAYOUT SEED   a save full of made-up records with users 1-7 in every place, a name replaced by the pad: every byte after it
  crowd ROM OUT LAYOUT H:LOUDEST ...   made-up crowd peaks, LOUDEST the highest (- = no peaks at all): the Crowd Meter page and Ron Barr's line
  same ROM OUT H:V [SAVE]   one long run (name entry, a whole game by the computer, cards, crowd page, a reset): sums of work RAM by page, the save
                       and the picture every 5 frames
                       (NHL94_OLD_NAME=1: a name from the log; replacing one takes longer with more teams, and the frames then differ)
  cards ROM OUT SEED [off] [nosave] [empty] H:V ...   a save full of made-up records (some places empty): all twelve Game Setup cards of each pair and
                       every Player Card, read from video memory against the save, PIM and Checks too where the ROM has them; off: User Records off; empty: no records yet;
                       nosave: a copy whose header asks for no save memory (names only on the setup cards; the pause line is tried)
  samecmp OUT_A OUT_B  two of them compared
python gen_team_records_check.py ..."""
import ctypes as C
import json
import os
import random
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

import gen_34_teams_check as T
import gen_ot_check as G
import gen_playoff_totals_check as P
import gen_round2_check as R
import lowload
from emu import Emu
from gen_score_logo_check import VRAM_AT
from gen_team_play_check import genesis

press = T.press
USER, HUSER, AUSER, HGOALIES, AGOALIES, PEAK, NAMESEL = 0xD054, 0xD042, 0xD044, 0xD448, 0xD44A, 0xC314, 0xD4EA
SIDE, CARD = (0xC6CE, 0xCA32), 0xD52E
USERS, NAMES = 0xD20, 0xDA0
PLAYERS = 1                                  # one person, at home: one name asked for
problems = []


def bad(*a):
    problems.append(" ".join(map(str, a)))
    if len(problems) < 40:
        print("  PROBLEM", *a, flush=True)


class Layout:
    def __init__(self, rom, kind):
        self.rom, self.new = Path(rom).read_bytes(), kind == "new"
        self.teams = genesis.read_teams(Path(rom))
        self.n = len(self.teams)

    def player(self, t):
        """The save byte of team t's first player record, or None outside the save memory."""
        if t < 28:
            return 104 * t
        if self.new:
            return 0xE20 + 104 * (t - 28)
        v = struct.unpack(">H", self.rom[0xF9CA4 + 2 * t:0xF9CA6 + 2 * t])[0] * 8 & 0xFFFF
        return v // 2 if v < 0x4000 else None

    def crowd(self, t):
        return 0x1090 + 16 * (t - 28) if self.new and t > 27 else 0xB60 + 16 * t

    def goalies(self, t):
        return sum(p["g"] for p in self.teams[t]["players"])


def ram(e):
    a = np.frombuffer((C.c_ubyte * 0x10000).from_address(e.lib.retro_get_memory_data(2)), np.uint8).copy()
    return a.reshape(-1, 2)[:, ::-1].tobytes()


s8 = lambda v: (v & 255) - (v & 128) * 2


def checksum(s):
    t = sum(s[:0x1FFE]) & 255
    s[0x1FFE], s[0x1FFF] = t ^ 255, t


def update(save, m, lay):
    """UpdateRecords on SAVE with work RAM M."""
    s = bytearray(save)
    w = lambda a: m[a] << 8 | m[a + 1]
    team, user = (w(R.HOMETEAM), w(R.VISTEAM)), (w(HUSER), w(AUSER))
    ng = [lay.goalies(t) for t in team]
    saves = lambda q, i: m[SIDE[q] + 0xE8 + i] - m[SIDE[q] + 0xB4 + i]
    for q in (0, 1):
        at = lay.player(team[q])
        for i in range(26):
            v = saves(q, i) if i < ng[q] else m[SIDE[q] + 0xB4 + i]
            if at is not None and s8(v) > s8(s[at + 4 * i]):
                s[at + 4 * i:at + 4 * i + 4] = bytes((v & 255, user[q] & 255, team[1 - q], user[1 - q] & 255))
    for q in (0, 1):
        at, goals = lay.crowd(team[q]), w(SIDE[q] + 0xC)
        who = bytes((user[q], team[1 - q], user[1 - q]))
        if s8(goals) > s8(s[at]):
            s[at:at + 4] = bytes((goals & 255,)) + who
        best = 0
        for i in range(ng[q]):
            best = max(best, s8(saves(q, i)))
        if best > s8(s[at + 4]):
            s[at + 4:at + 8] = bytes((best,)) + who
        if q == 0 and s[at + 8] < w(PEAK):
            s[at + 8:at + 12] = bytes((w(PEAK) & 255,)) + who
    for q in (0, 1):
        at, o = USERS + 16 * user[q], 1 - q
        mine, his = w(SIDE[q] + 0xC), w(SIDE[o] + 0xC)
        up = lambda k: s.__setitem__(slice(at + k, at + k + 2), ((s[at + k] << 8 | s[at + k + 1]) + 1).to_bytes(2, "big"))
        if (s[at + 10] << 8 | s[at + 11]) < 9000:
            up(10)
            up(8) if mine > his else up(12) if mine == his else None
        if mine > his:
            who = bytes((team[q], team[o], user[o]))
            if s8(mine) > s8(s[at]):
                s[at:at + 4] = bytes((mine & 255,)) + who
            v = w(SIDE[o]) - his
            if s8(v) > s8(s[at + 4]):
                s[at + 4:at + 8] = bytes((v & 255,)) + who
    checksum(s)
    return bytes(s)


def differ(want, got, what):
    d = [i for i in range(0x2000) if want[i] != got[i]]
    if d:
        bad(what, f"{len(d)} bytes other than worked out:", " ".join(f"${i:X}:{want[i]}/{got[i]}" for i in d[:12]))
    return not d


class Glyphs:
    """Cells of a text plane against the text they should hold: one tile a letter, one letter a tile."""
    def __init__(self):
        self.to, self.back, self.n = {}, {}, 0

    def check(self, tag, got, text):
        text = text.rstrip()
        self.n += 1
        if len(text) > len(got):
            text = text[:len(got)]
        want = [None if c == " " else c.replace("O", "0") for c in text] + [None] * (len(got) - len(text))
        for g, c in zip(got, want):
            if c is None:
                g, c = g, " "
                if g in self.back and self.back[g] != " ":
                    return bad(tag, repr(text), "shows", repr(self.read(got)))
                self.back[g] = " "
            elif self.to.setdefault(c, g) != g or self.back.setdefault(g, c) != c:
                return bad(tag, repr(text), "shows", repr(self.read(got)))

    def read(self, got):
        return "".join(self.back.get(g, "?") for g in got)


def cells(e, y, x0, x1, plane=0xC000):
    v = e.serialize()[VRAM_AT:VRAM_AT + 0x10000]
    return [(v[plane + 2 * (64 * y + x)] | v[plane + 2 * (64 * y + x) + 1] << 8) & 0x7FF for x in range(x0, x1)]


def user_name(save, u):
    return save[NAMES + 12 * u:NAMES + 12 * u + 12].replace(b"\0", b" ").decode("latin1").rstrip() if u else ""


def setup(e, out, home, visitor, user=0):
    G.to_setup(e, out)
    if os.environ.get("NHL94_SET_TEAMS"):                        # teams the menu doesn't offer
        real, on = type(e).run, []                               # put in every frame from the menu's START until play

        def run(n=1, **kw):
            for _ in range(n):
                if "START" in kw.get("hold", ()):
                    on.append(1)
                if on and (e.b(0xC6F7) != home or e.b(0xCA5B) != visitor or e.b(G.SCREEN)):
                    e.setw(R.HOMETEAM, home), e.setw(R.VISTEAM, visitor)
                real(e, 1, **kw)
        e.run = run
    elif not all(T.teams_by_pad(e, out, home, visitor)):
        raise SystemExit("teams not picked")
    e.setw(R.PERLEN, 0), e.setw(USER, user), e.setw(0xD056, 2), e.setw(0xD04A, PLAYERS)
    e.run(30)


def crowd_page(e, out, name):
    if not T.to_item(e, CROWDITEM):
        return bad("Crowd Meter line not reached")
    press(e, "C", 260)
    e.screenshot(out / f"{name}.png")
    r = [cells(e, y, 4, 34, p) for p in (0xC000,) for y in range(12, 26)]
    press(e, "START", 200)
    return r


CROWDITEM = int(os.environ.get("NHL94_CROWD_LINE", 10))
CARDITEM = int(os.environ.get("NHL94_CARD_LINE", 12))                # the pause menu's Player Cards line: 11 in the 2025 Edition
CROWD_ROWS = {}


def peaks(save, lay, home, top):
    a = save[lay.crowd(home) + 8] or 80
    return a, max(save[lay.crowd(t) + 8] or 80 for t in range(top))


def check_crowd(g, tag, page, save, lay, home, top):
    a, l = peaks(save, lay, home, top)
    for y, word, v in ((6, "Arena Record", a), (8, "League Record", l)):
        g.check((tag, word), page[y], f"{word:<24}{v:>3} dB")
    return a, l


def cards(e, out, g, save, lay, teams, tag, pictures, counts=None):
    """Every card of both teams against the save: a player's three record lines (rows 14-16), the team card's goals, saves and crowd (from
    rows 14, 18 and 22). NHL94_CARD_TEAM=8: the cards of slapshot67's ROMs, which look up that team's records whoever is on the card."""
    shown, other = 0, os.environ.get("NHL94_CARD_TEAM")

    def lines(r, unit):
        if not r[0]:
            return ["", "", ""]
        who, vs = user_name(save, r[1]), user_name(save, r[3])
        unit += "s" * (r[0] != 1 and unit[0] != "d") + " by" * (r[1] > 0 and unit[0] != "d")
        return [f"{r[0]} {unit}", f"{who} vs.", f"{vs} {lay.teams[r[2]]['abbr'] if r[2] < lay.n else '???'}"]

    if not T.to_item(e, CARDITEM):
        return bad("Player Cards line not reached")
    press(e, "C", 260)
    for q in (0, 1):
        t = teams[1 if e.w(0xD4F6) else 0]
        at, ct = lay.player(int(other) if other else t), lay.crowd(t)
        for k in range(len(lay.teams[t]["players"]) + 1):       # the team card first (it leaves the index of the last player card)
            c, i = k, e.w(CARD)
            if k and e.w(0xD4F4) != k:
                bad(tag, "team", t, "card", e.w(0xD4F4), "up, not", k)
            if c:
                todo = [(14, save[at + 4 * i:at + 4 * i + 4], "Save" if i < lay.goalies(t) else "Goal")] if at is not None else []
            else:
                todo = [(14, save[ct:ct + 4], "Goal"), (18, save[ct + 4:ct + 8], "Save"), (22, save[ct + 8:ct + 12], "dB Crowd Level")]
            if counts and c:
                skater = i >= lay.goalies(t)
                pim, chk = counts[teams.index(t)][i]
                g.check((tag, "team", t, "card", c, "PIM"), cells(e, 22, 21, 39), f"{'PIM':<9}{pim}" if skater else "")
                g.check((tag, "team", t, "card", c, "Checks"), cells(e, 23, 21, 39), f"{'Checks':<9}{chk}" if skater else "")
            for y, r, unit in todo:
                for j, text in enumerate(lines(r, unit)):
                    g.check((tag, "team", t, "card", c, "player", i if c else "-", "line", j), cells(e, y + j, 21, 39), text)
                shown += r[0] > 0
            if pictures and k in (0, 1, 4, 12):
                e.screenshot(out / f"{tag}_team{t}_{c:02d}.png")
            press(e, "RIGHT", 74)
        press(e, "A", 240)
    press(e, "START", 200)
    return shown


def finish(e, rng, count):
    """The last seconds with random counts; (save before, work RAM as the records were updated, save after)."""
    e.setw(G.GSP, 2), e.setw(G.CLOCK, 3)
    ug, ua = rng.sample(range(1, 8), 2)
    if rng.random() < .15:
        ua = 0
    goals = rng.choice(((3, 1), (1, 4), (6, 2), (2, 9)))
    for q in (0, 1):
        e.setw(SIDE[q] + 0xC, goals[q])
        e.setw(SIDE[q], goals[q] + rng.randrange(0, 60))
        for i in range(count[q]):                                # players who are not there crash the game's end
            e.setb(SIDE[q] + 0xB4 + i, rng.choice((0, 0, 1, 1, 2, 3, 4, 7)))
            e.setb(SIDE[q] + 0xE8 + i, rng.choice((4, 7, 12, 25, 33, 60)))
    e.setw(PEAK, rng.randrange(70, 140))
    e.setw(HUSER, ug), e.setw(AUSER, ua)
    s0, last, still = P.save(e), None, 0
    for f in range(12000):
        m = ram(e)
        e.run(1)
        s = P.save(e)
        if s != s0:
            break
        c = (e.w(G.GSP), e.w(G.CLOCK))
        still, last = still + 1 if c == last else 0, c
        if still > 400 and f % 150 == 0 and e.b(G.SCREEN):       # paused, or a screen that waits
            e.run(4, hold=["START"])
    else:
        bad("no save written, period", e.w(G.GSP), "clock", e.w(G.CLOCK))
        return s0, m, s0
    for _ in range(60):
        e.run(10)
        if P.save(e) == s and P.good(s):
            break
        s = P.save(e)
    return s0, m, P.save(e)


def named(e, save=None):
    """Names 1-7 for a save that has none (as the game writes them); a blank save memory is first cleared by the game itself."""
    if not save and not P.good(P.save(e)):
        e.run(900)
        assert P.good(P.save(e)), "the game did not clear the blank save memory"
    s = bytearray(save or P.save(e))
    if not any(s[NAMES + 12:NAMES + 96]):
        for k in range(1, 8):
            s[NAMES + 12 * k:NAMES + 12 * k + 12] = f"USER {'ABCDEFG'[k - 1] * (k % 4 + 1)}".encode().ljust(12, b"\0")
    checksum(s)
    P.load(e, bytes(s))
    return bytes(s)


def games(rom, out, kind, seed, pairs, start=None):
    lay, rng, g, gc, log = Layout(rom, kind), random.Random(seed), Glyphs(), Glyphs(), []
    e = Emu(rom)
    e.run(60)
    s = named(e, start)
    e.lib.retro_reset()
    for n, (h, v) in enumerate(pairs):
        setup(e, out, h, v)
        if P.save(e) != s:
            differ(s, P.save(e), f"game {n}: after the reset")
        ok = G.into_play(e)
        e.__dict__.pop("run", None)                              # NHL94_SET_TEAMS' writes end here
        e.screenshot(out / f"play{n}.png")
        if not ok:
            raise SystemExit("never reached play")
        if [e.w(R.HOMETEAM), e.w(R.VISTEAM)] != [h, v]:
            raise SystemExit("other teams")
        play = e.serialize()
        T.paused(e)
        shown = None if os.environ.get("NHL94_NO_CARDS") else cards(e, out, g, s, lay, (h, v), f"game{n}", True)
        T.paused(e)
        page = crowd_page(e, out, f"crowd{n}")
        crowd = check_crowd(gc, f"game{n}", page, s, lay, h, lay.n if lay.new else 28) if page else None
        differ(s, P.save(e), f"game {n}: after the cards")
        e.unserialize(play)
        P.load(e, s)
        s0, m, s1 = finish(e, rng, [min(26, len(lay.teams[t]["players"])) for t in (h, v)])
        want = update(s0, m, lay)
        if s1 == s0:
            bad(f"game {n} saved nothing")
        ok = differ(want, s1, f"game {n} ({h} v {v})")
        if not P.good(s1):
            bad(f"game {n}: checksum")
        ch = {}
        for i in range(0x1FFE):
            if s0[i] != s1[i]:
                ch[owner(i)] = ch.get(owner(i), 0) + 1
        (out / f"save_{n}.sav").write_bytes(s1)
        log.append(dict(home=h, visitor=v, as_worked_out=ok, card_records=shown, crowd=crowd, changed=ch))
        print(json.dumps(log[-1]), flush=True)
        s = s1
        e.lib.retro_reset()
        lowload.breathe()
    G.to_setup(e, out)
    differ(s, P.save(e), "after the last reset")
    (out / "last.sav").write_bytes(s)
    (out / "log.json").write_text(json.dumps(dict(rom=Path(rom).name, games=log, lines_read=g.n + gc.n, problems=problems), indent=1))
    print(f"{Path(rom).name} {kind}: {len(pairs)} games, {g.n + gc.n} lines read, {len(problems)} problems")


def owner(i):
    """Whose byte this is, the new places for teams 28-33 too."""
    if 0xE20 <= i < 0x1090:
        return f"player records of team {28 + (i - 0xE20) // 104}"
    if 0x1090 <= i < 0x10F0:
        return f"crowd record of team {28 + (i - 0x1090) // 16}"
    return T.owner(i)


def made_up(rng, n, canary=0x1BFF):
    """A save full of records: every value, user 0-7 and opponent at random, $10F0 on marked."""
    s = bytearray(0x2000)
    s[1:0x20] = bytes(0x1F)
    for a, k in ((0, 28 * 26), (0xE20, 6 * 26)):
        for i in range(k):
            s[a + 4 * i:a + 4 * i + 4] = bytes((rng.randrange(1, 60), rng.randrange(8), rng.randrange(n), rng.randrange(8)))
    for a, k in ((0xB60, 28), (0x1090, 6)):
        for i in range(k):
            for j in (0, 4, 8):
                s[a + 16 * i + j:a + 16 * i + j + 4] = bytes((rng.randrange(1, 60) + 60 * (j == 8), rng.randrange(8), rng.randrange(n), rng.randrange(8)))
    for u in range(1, 8):
        s[USERS + 16 * u:USERS + 16 * u + 16] = bytes(rng.randrange(1, 60) for _ in range(16))
        s[NAMES + 12 * u:NAMES + 12 * u + 12] = f"USER {'ABCDEFG'[u - 1] * (u % 4 + 1)}".encode().ljust(12, b"\0")
    for i in range(0x10F0, canary):
        s[i] = rng.randrange(256)
    checksum(s)
    return bytes(s)


def names(rom, out, kind, seed):
    lay, rng = Layout(rom, kind), random.Random(seed)
    e = Emu(rom)
    e.run(60)
    s = made_up(rng, lay.n)
    P.load(e, s)
    for u in rng.sample(range(1, 8), 3):
        e.lib.retro_reset()
        h, v = rng.sample(range(int(os.environ.get("NHL94_OFFERED", lay.n))), 2)
        setup(e, out, h, v)
        differ(s, P.save(e), "after the reset")
        press(e, "START", 200)
        for _ in range(u - 1):
            press(e, "DOWN", 30)
        if e.w(NAMESEL) != u:
            bad("slot", e.w(NAMESEL), "selected, not", u)
        e.screenshot(out / f"names_{u}_before.png")
        for b, w in (("B", 60), ("RIGHT", 40), ("RIGHT", 40)):
            press(e, b, w)
        e.screenshot(out / f"names_{u}_edit.png")
        press(e, "START", 240)
        got, want = P.save(e), bytearray(s)
        want[NAMES + 12 * u:NAMES + 12 * u + 12] = got[NAMES + 12 * u:NAMES + 12 * u + 12]
        if got[NAMES:NAMES + 96] == s[NAMES:NAMES + 96]:
            bad("the name did not change")
        n = [0, 0]
        for t in range(34 if lay.new else 28):
            for a, k in [(lay.player(t) + 4 * i, j) for i in range(26) for j in (1, 3)] + [(lay.crowd(t) + j, k) for j in (0, 4, 8) for k in (1, 3)]:
                if want[a + k] == u:
                    want[a + k] = 0
                    n[t > 27] += 1
        want[USERS + 16 * u:USERS + 16 * u + 16] = bytes(16)
        checksum(want)
        ok = differ(want, got, f"user {u} replaced")
        left = sum(got[(0xE20 if t > 27 else 0) + 104 * (t - 28 * (t > 27)) + 4 * i + j] == u for t in range(28, 34) for i in range(26) for j in (1, 3))
        print(f"{Path(rom).name} {kind}: user {u} replaced by {user_name(got, u)!r}: {n[0]} places of teams 0-27 and {n[1]} of 28-33 cleared, "
              f"as worked out {ok}; still in 28-33's player records {left}; checksum {P.good(got)}", flush=True)
        s = got
    e.lib.retro_reset()
    G.to_setup(e, out)
    differ(s, P.save(e), "after the last reset")


def crowd(rom, out, kind, cases):
    from scouting_text_check import Genesis, decode, follow
    lay, g, sysm = Layout(rom, kind), Glyphs(), Genesis(rom, Path(rom).read_bytes())
    e = Emu(rom)
    e.run(60)
    for n, (h, loud) in enumerate(cases):
        rng, s = random.Random(n), bytearray(named(e))
        for t in range(34):
            s[lay.crowd(t) + 8 if lay.new or t < 28 else 0x1098 + 16 * (t - 28)] = 0 if loud is None else 130 + n if t == loud else rng.randrange(82, 125)
        checksum(s)
        P.load(e, bytes(s))
        e.lib.retro_reset()
        setup(e, out, h, 1 if h != 1 else 2, 1)
        e.run(4, hold=["START"])
        kept, prev, still = [], None, 0
        for _ in range(700):
            e.run(6)
            try:
                grid, fb, _vr = sysm.read(e)
            except Exception:
                continue
            cur = decode(sysm, grid, fb)
            if cur == prev:
                still += 1
                if still > 110:
                    break
                continue
            still = 0
            k = follow(prev, cur) if prev else 0
            if k is None:
                k = len(prev)
            kept += prev[:k] if prev else []
            prev = cur
        text = " ".join(" ".join(kept + (prev or [])).split())
        i = text.find("crowd record")
        line = text[max(0, i - 40):i + 40] if i >= 0 else None
        e.screenshot(out / f"barr_{n}.png")
        if not G.into_play(e):
            raise SystemExit("never reached play")
        T.paused(e)
        page = crowd_page(e, out, f"crowd_{n}")
        a, l = check_crowd(g, f"case{n}", page, s, lay, h, lay.n if lay.new else 28)
        if line and f"record is {a} dB" not in line.replace("O", "0"):
            bad("Ron Barr says", line, "not", a)
        print(f"{Path(rom).name} {kind}: at home {h} ({lay.teams[h]['name']}), loudest {loud}: page arena {a}, league {l}; Ron Barr: {line!r}", flush=True)
    print(f"{len(problems)} problems, {g.n} lines read")


def same(rom, out, home, visitor, start=None):
    from goal_frames import grab
    e = Emu(rom)
    e.run(60)
    named(e, start)
    e.lib.retro_reset()
    rows, real = [], e.run
    e.want_frame = True

    def run(n=1, **kw):
        for _ in range(n):
            real(1, **kw)
            run.f += 1
            if run.f % 5 == 0:
                m = ram(e)
                rows.append([zlib.crc32(m[i:i + 256]) for i in range(0, 0x10000, 256)] + [zlib.crc32(P.save(e)), zlib.crc32(grab(e).tobytes()) if e.frame else 0])
                if run.f % 100 == 0:
                    (out / "ram.bin").write_bytes(m) if run.f == run.keep else None
    run.f, run.keep = 0, int(1e9)
    e.run = run
    setup(e, out, home, visitor)
    press(e, "START", 200)
    for b, w in (("DOWN", 60), ("START", 200)) if os.environ.get("NHL94_OLD_NAME") else (("B", 60), ("RIGHT", 40), ("RIGHT", 40), ("START", 200)):
        press(e, b, w)                                           # NHL94_OLD_NAME: a name in the log, nothing replaced
    named_at = run.f
    if not G.into_play(e):
        raise SystemExit("never reached play")
    T.paused(e)
    T.to_item(e, CARDITEM), press(e, "C", 260)
    for _ in range(6):
        press(e, "RIGHT", 74)
    press(e, "START", 200)
    T.paused(e)
    crowd_page(e, out, "crowd")
    press(e, "START", 120)
    e.setw(0xC328, 0), e.setw(0xC32A, 0)
    s0, last, still, over = P.save(e), None, 0, None
    for f in range(0, 90000, 4):
        c = (e.w(G.GSP), e.w(G.CLOCK))
        still, last = still + 1 if c == last else 0, c
        e.run(4, hold=["START"] if still > 90 and still % 40 == 0 else [])
        if f % 60 == 0:
            for k in range(12):
                a = 0xB04A + 128 * k + 0x62
                e.setb(a, e.b(a) & ~8)
        if f % 3600 == 0:
            lowload.breathe()
        if over is None and P.save(e) != s0:
            over = f
            score = (e.w(G.HMGOALS), e.w(G.AWGOALS))
        if over is not None and f > over + 1500:
            break
    e.lib.retro_reset()
    G.to_setup(e, out)
    s = P.save(e)
    np.save(out / "trace.npy", np.array(rows, dtype=np.uint32))
    (out / "last.sav").write_bytes(s)
    print(f"{Path(rom).name}: {run.f} frames, name at {named_at}, score {score if over is not None else 'never over'}, save good {P.good(s)}, crc {zlib.crc32(s):08X}")


def samecmp(a, b):
    x, y = (np.load(Path(p) / "trace.npy") for p in (a, b))
    n = min(len(x), len(y))
    d = x[:n] != y[:n]
    pages = {f"${256 * i:04X}": int(d[:, i].sum()) for i in range(256) if d[:, i].any()}
    print(f"{a} | {b}: {len(x)} and {len(y)} samples; save differs in {int(d[:, 256].sum())}, picture in {int(d[:, 257].sum())}; work RAM pages that differ (samples): {pages}",
          "first at frame", 5 * (int(np.argmax(d.any(axis=1))) + 1) if d.any() else "never",
          "| last save", "the same" if (Path(a) / "last.sav").read_bytes() == (Path(b) / "last.sav").read_bytes() else "DIFFERENT")


def setup_cards(e, g, save, lay, teams, tag):
    """The featured players' cards at Game Setup until all of both teams were up: the name, then record, holder and opponent. SAVE None: names only."""
    done, last, still, full, first = set(), None, 0, 0, (e.w(0xD446), e.w(0xD434), e.w(0xD442))
    for f in range(6000):
        e.run(1)
        k = (e.w(0xD446), e.w(0xD434), e.w(0xD442))
        still, last = still + 1 if k == last else 0, k
        first = None if k != first else first                    # the card from before the teams were picked is left out
        if still != 150 or first:
            continue
        t, i, x = k
        if k in done:
            break
        done.add(k)
        p = lay.teams[t]["players"][i]
        want = [f"{p['num']:>2} {p['name']}", "", "", "", ""]
        at = lay.player(t) + 4 * i
        r = save[at:at + 4] if save else b"\0"
        if r[0]:
            who, vs = user_name(save, r[1]), user_name(save, r[3])
            unit = ("save" if i < lay.goalies(t) else "goal") + "s" * (r[0] != 1)
            want[2:] = [f"Record {r[0]} {unit}"] + ([f"by {who}"] if who else []) + [f"vs. {vs} {lay.teams[r[2]]['abbr']}"] + ([] if who else [""])
            full += 1
        for j, text in enumerate(want):
            g.check((tag, "setup card, team", t, "player", i, "line", j), cells(e, 6 + j, x, x + 23, 0xE000), text)
    return len(done), full


def cards_mode(rom, out, seed, how, pairs):
    lay, g, gs, rng = Layout(rom, "new"), Glyphs(), Glyphs(), random.Random(seed)
    e = Emu(rom)
    e.run(60)
    for n, (h, v) in enumerate(pairs):
        s = None
        if "empty" in how:                                       # a save memory never used: the game sets it up itself
            for _ in range(40):
                if P.good(P.save(e)):
                    break
                e.run(60)
            s = P.save(e)
            if not P.good(s) or any(s[:0xD20:4]) or any(s[0xE20:0x10F0:4]):
                bad("the new save memory isn't set up, or holds records")
        elif "nosave" not in how:
            b = bytearray(made_up(rng, lay.n))
            for t in range(34):
                for i in range(26):
                    if rng.random() < .25:
                        b[lay.player(t) + 4 * i:lay.player(t) + 4 * i + 4] = bytes(4)
            for i in range(0x10F0, 0x1BFF):
                b[i] = 0
            checksum(b)
            s = bytes(b)
            P.load(e, s)
        e.lib.retro_reset()
        setup(e, out, h, v, int("off" in how or "nosave" in how))
        count, full = setup_cards(e, gs, s, lay, (h, v), f"pair{n}")
        e.screenshot(out / f"setup_{n}.png")
        if count < 12:
            bad(f"pair {n}: only {count} setup cards seen")
        if not G.into_play(e) or [e.w(R.HOMETEAM), e.w(R.VISTEAM)] != [h, v]:
            raise SystemExit("not in play with these teams")
        counts = [[(rng.randrange(100), rng.randrange(100)) for _ in range(26)] for _ in (0, 1)]
        for q in (0, 1):
            for i, (a, b) in enumerate(counts[q]):
                e.setb(SIDE[q] + 0x102 + i, a), e.setb(SIDE[q] + 0x11C + i, b)
        T.paused(e)
        if s is None:
            valid, clock = e.sw(0xD458), e.w(G.CLOCK)
            T.to_item(e, CARDITEM)
            press(e, "C", 260)
            e.screenshot(out / f"nosave_{n}.png")
            press(e, "RIGHT", 74)
            for _ in range(12):
                if e.b(G.SCREEN) == 0 and e.w(G.CLOCK) < clock:
                    break
                press(e, "START", 100)
            print(f"{Path(rom).name} {h}:{v}: save memory {'none' if valid < 0 else 'FOUND'}, {count} setup cards, back in play {e.w(G.CLOCK) < clock}", flush=True)
            if valid >= 0 or e.w(G.CLOCK) >= clock:
                bad("no save memory: not as it should be")
            continue
        shown = cards(e, out, g, s, lay, (h, v), f"pair{n}", True, counts if os.environ.get("NHL94_PIM") else None)
        differ(s, P.save(e), f"pair {n}: after the cards")
        clock = e.w(G.CLOCK)
        for _ in range(12):
            if e.b(G.SCREEN) == 0 and e.w(G.CLOCK) < clock:
                break
            press(e, "START", 100)
        if e.w(G.CLOCK) >= clock:
            bad(f"pair {n}: play did not go on")
        print(f"{Path(rom).name} {how} {h}:{v}: {count} setup cards ({full} with a record), {shown} records on Player Cards", flush=True)
        lowload.breathe()
    print(f"{Path(rom).name} {how}: {len(pairs)} pairs, {g.n + gs.n} lines read, {len(problems)} problems")


def main():
    mode, a = sys.argv[1], [x for x in sys.argv[2:] if not x.startswith("--from=")]
    if mode == "samecmp":
        return samecmp(*a)
    lowload.gentle()
    rom, out = a[0], Path(a[1])
    out.mkdir(parents=True, exist_ok=True)
    pair = lambda x: tuple(None if v == "-" else int(v) for v in x.split(":"))
    if mode == "games":
        src = next((Path(x[7:]).read_bytes() for x in sys.argv if x.startswith("--from=")), None)
        return games(rom, out, a[2], int(a[3]), [pair(x) for x in a[4:]], src)
    if mode == "cards":
        how = [x for x in a[3:] if x in ("off", "nosave", "empty")]
        return cards_mode(rom, out, int(a[2]), how, [pair(x) for x in a[3:] if x not in how])
    if mode == "names":
        return names(rom, out, a[2], int(a[3]))
    if mode == "crowd":
        return crowd(rom, out, a[2], [pair(x) for x in a[3:]])
    return same(rom, out, *pair(a[2]), Path(a[3]).read_bytes() if len(a) > 3 else None)


if __name__ == "__main__":
    main()
