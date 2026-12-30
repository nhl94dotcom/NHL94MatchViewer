"""NOSE4Web's playoff totals of the extra player stats (Genesis, 2026-12-28): two slots in save memory ($1C00, $1D40; $140 bytes each: a tag, a
long unused, 26 players of 12 bytes: giveaways, takeaways, blocked shots, fights (words), time on ice (a long)), the tag a hash of the game's own
packed playoff totals ($FFD0DC, $98 bytes). Every playoff game is cut short (its last seconds played with random counts put in for both teams),
so that whole playoffs go by quickly; "real" leaves the games as the computer plays them.

  playoff ROM OUT TEAM MODE GAMES SEED [real]   New Playoffs (MODE 2 single games, 3 best of seven) and on: after every game each player's totals
                             against the sum of the games' own counts, before the save, after it, and after a reset and Continue Playoffs; one
                             game in three through overtime, one lost now and then; saves kept (OUT/save_N.bin)
  resets ROM OUT SEED        a reset during a game, in the end-of-game menu and between games; the game played again: nothing counted twice
  newover ROM OUT SEED       a new playoff over an unfinished one (both modes), a reset during its first game and after it
  moved ROM_ON ROM_OFF OUT SEED   one save going from one ROM to the other and back
  power ROM OUT SEED         the power cut after each byte written to save memory by the end of a game, both saves (a scratch copy counts the
                             writes): the checksum good or not, what is lost, the raster line of each write
  rest ROM_ON ROM_OFF OUT SEED    the end of the same games on both ROMs: everything else in the save (records, lines, the playoff) the same
  postats ROM OUT SEED       (NHL94_SAVE a save) Playoff Stats' every column before a game and after its save, against the saved totals
  pages ROM_ON ROM_OFF OUT SEED   Player Stats on both ROMs from the same moments, picture by picture; Playoff Stats' pages, times past 99:59
python gen_playoff_totals_check.py ..."""
import ctypes as C
import json
import os
import random
import sys
from pathlib import Path

import gen_ot_check as G
import lowload
from emu import Emu
from gen_round2_check import BOSGAMES, GAMELEVEL, GSTRUCT, HOMETEAM, TEAM1, TEAM2, VISTEAM, WINBITS, POTREE, POTREETEAM, press, to_mode

SLOTS, SIZE, PACKED, SAVED = (0x1C00, 0x1D40), 0x140, 0xD0DC, 0x1F5C
KINDS = ("give", "take", "block", "fights", "toi")
STATS = (0xC6CE, 0xCA32)
ITEM, SORT, BOXP = 0xCF20, 0xD5AC, 0xC5DC
problems = []
STUCK = Path(".")           # pictures and states of games that never ended go to OUT
SAME = False              # games that add nothing to the game's own totals (no shot, goal, penalty or check: never in a real one)


def bad(*a):
    problems.append(" ".join(map(str, a)))
    print("  PROBLEM", *a, flush=True)


def mem(e):
    return (C.c_ubyte * 0x4000).from_address(e.lib.retro_get_memory_data(0))


def save(e):
    """The $2000 save bytes (the odd byte of every word)."""
    m = mem(e)
    return bytes(m[2 * i + 1] for i in range(0x2000))


def boot(rom, sav=None):
    e = Emu(rom)
    if sav:
        load(e, sav)
    return e


def load(e, sav):
    m = mem(e)
    for i, v in enumerate(sav):
        m[2 * i + 1] = v


def good(s):
    t = sum(s[:0x1FFE]) & 255
    return s[0x1FFF] == t and s[0x1FFE] == t ^ 255


def tag(data):
    h = 0x504F5431
    for i in range(0, 0x98, 4):
        h = ((h << 5 | h >> 27) + int.from_bytes(data[i:i + 4], "big")) & 0xFFFFFFFF
    return h | 1


def slot(s, packed):
    """The totals the ROM would show: the slot whose tag is this playoff's (None: no slot)."""
    for a in SLOTS:
        if int.from_bytes(s[a:a + 4], "big") == tag(packed):
            out = {}
            for i in range(26):
                p = a + 8 + 12 * i
                out[i] = [int.from_bytes(s[p + 2 * k:p + 2 * k + 2], "big") for k in range(4)] + [int.from_bytes(s[p + 8:p + 12], "big")]
            return out
    return None


def packed(e):
    return bytes(e.b(PACKED + i) for i in range(0x98))


def game_counts(e, side, fights):
    base, out = STATS[side], {}
    n, f = e.w(BOXP) // 4, {}
    for k in range(n):
        code, who = e.b(BOXP + 2 + 4 * k + 2), e.b(BOXP + 2 + 4 * k + 3)
        if code >> 7 == side and code & 0x7F in (0x26, 0x28):
            f[who] = f.get(who, 0) + 1
    for i in range(26):
        out[i] = [e.b(0xE810 + 0x40 * k + 0x20 * side + i) for k in range(3)] + [f.get(i, 0) if fights else 0, e.w(base + 0x136 + 2 * i)]
    return out


def add(a, b):
    return {i: [x + y for x, y in zip(a[i], b[i])] for i in range(26)}


NONE = {i: [0] * 5 for i in range(26)}


def compare(want, got, what):
    if got is None:
        return bad(what, "no slot for this playoff")
    d = [(i, KINDS[k], got[i][k], want[i][k]) for i in range(26) for k in range(5) if got[i][k] != want[i][k]]
    if d:
        bad(what, len(d), "totals wrong (place, stat, saved, right):", d[:6])
    return not d


def team(e):
    return e.b(POTREE + e.w(POTREETEAM))


def start(e, out, t, mode, seed):
    G.to_setup(e, out)
    e.run(120)
    e.setw(G.PERLEN, 0)
    if os.environ.get("NHL94_USERREC"):                  # User Records on, one person at home
        e.setw(0xD04A, 1), e.setw(0xD054, 0)
    if mode != 1:
        e.setw(TEAM1, t)
        e.setw(TEAM2, (t + 1) % 10)
        e.setl(0xD066, random.Random(seed).getrandbits(32) | 1)
    if not to_mode(e, mode) and mode != 1:
        bad("play mode", mode, "not reached")
    return e.w(G.PLAYMODE)


def in_play(e):
    for _ in range(150):
        e.run(4, hold=["START"])
        for _ in range(11):
            c = e.w(G.CLOCK)
            e.run(12)
            if e.w(G.CLOCK) == c - 1 and e.w(G.GSP) == 0 and G.ours(e):
                return True
    bad("never in play")
    return False


def end_game(e, rng, win=True, ot=False, inject=True, real=False):
    """Played to the frame its period counter says over; (the counts then, by side; the playoff team's side)."""
    side = 0 if e.w(HOMETEAM) == team(e) else 1
    pads = lambda: [e.setw(a, 0) for a in (0xC328, 0xC32A)] + [e.setb(0xB04A + 128 * k + 0x62, e.b(0xB04A + 128 * k + 0x62) & ~8) for k in range(12)]
    if inject:
        for s in (0, 1):
            for i in range(26):
                for k in range(3):
                    e.setb(0xE810 + 0x40 * k + 0x20 * s + i, rng.choice((0, 0, 1, 2, 5, 9, 250)))
                e.setw(STATS[s] + 0x136 + 2 * i, rng.randrange(0, 1500))
            for i in range(0x68 if not SAME else 0):         # the game's own per-player counts, which its totals are made of
                e.setb(STATS[s] + 0xB4 + i, rng.choice((0, 0, 0, 1, 2, 3)))
        n = e.w(BOXP) // 4                                  # fights in the Penalty Summary (and calls that are not fights)
        for k in range(n, n + 6):
            e.setw(BOXP + 2 + 4 * k, 0x0010 + k)
            e.setb(BOXP + 4 + 4 * k, (0x80 if k & 1 else 0) | rng.choice((0x26, 0x28, 0x26, 0x20)))
            e.setb(BOXP + 5 + 4 * k, rng.randrange(1, 20))
        e.setw(BOXP, 4 * (n + 6))
    goals = (G.HMGOALS, G.AWGOALS)
    if not real:
        e.setw(G.GSP, 2)
        e.setw(G.CLOCK, 4)
        for s in (0, 1):
            e.setw(goals[s], 2 if ot else 3 if (s == side) == win else 1)
    still, last, seen_ot = 0, None, False
    for f in range(60 * 60 * 60):
        if f % 60 == 0:
            pads()
            if real:
                lowload.breathe()
        c = (e.w(G.GSP), e.w(G.CLOCK))
        still, last = still + 1 if c == last else 0, c
        if ot and e.w(G.GSP) == 3 and 0 < e.w(G.CLOCK) < 300 and still < 30 and not seen_ot:
            seen_ot = True                               # a goal in overtime: the score changed, the clock run out
            e.setw(goals[side if win else 1 - side], 3)
            e.setw(G.CLOCK, 2)
        wait = still >= 150 and f % 150 < 4                  # screens that wait for a press (the screen byte flickers in play)
        before = e.w(G.GSP)
        if before != 4 and real and e.w(G.GSP) >= 2 and e.w(G.CLOCK) <= 4 and e.w(goals[side]) <= e.w(goals[1 - side]) and win:
            e.setw(goals[side], e.w(goals[1 - side]) + 1)
        e.run(1, hold=["START"] if wait else [])
        if e.w(G.GSP) == 4:
            if ot and not seen_ot:
                bad("meant for overtime, over without it")
            return side, True
    bad("the game never ended: period", e.w(G.GSP), "clock", e.w(G.CLOCK), "screen", e.b(G.SCREEN), "ROM checksum", bytes(e._rom[0x18E:0x190]).hex())
    n = len(list(STUCK.glob("stuck*.png")))
    e.screenshot(STUCK / f"stuck_{n}.png")
    (STUCK / f"stuck_{n}.state").write_bytes(e.serialize())
    return side, False


def settle(e, s0, frames=900):
    """On to the end-of-game menu without a press: until the save has been written and nothing changes."""
    last, n = None, 0
    for _ in range(frames // 10):
        e.run(10)
        s = save(e)
        n = n + 1 if s == last else 0
        last = s
        if n >= 25 and s != s0:
            break
    return last


def leave(e, before):
    """Out of the end-of-game menu by START until the game's own save (the password bits) has been written."""
    for k in range(60):
        e.run(4, hold=["START"])
        e.run(56)
        s = save(e)
        if s[0x1EF6:0x1FF6] != before[0x1EF6:0x1FF6]:
            e.run(120)
            return save(e)
    bad("the game's own save never came")
    return save(e)


def has_fights(rom):
    b = Path(rom).read_bytes()
    h = b.find(bytes.fromhex("203c504f5431"))
    return b[h + 0x7C + 3] == 3 if h > 0 else False


def one_game(e, rng, total, fights, what, **kw):
    s0 = save(e)
    side, ok = end_game(e, rng, **kw)
    counts = [game_counts(e, s, fights) for s in (0, 1)]
    s1 = settle(e, s0)
    after = [game_counts(e, s, fights) for s in (0, 1)]
    if after != counts:                              # counted a moment after the horn: the game's last word
        counts = after
    want = add(total, counts[side])
    if not good(s1):
        bad(what, "checksum wrong in the end-of-game menu")
    compare(want, slot(s1, packed(e)), what + ", end-of-game menu")
    old = slot(s1, s0[SAVED:SAVED + 0x98])
    return side, want, s0, s1, old


def playoff(rom, out, t, mode, games, seed, real=False):
    rng, fights, total = random.Random(seed), has_fights(rom), NONE
    e = boot(rom)
    start(e, out, t, mode, seed)
    sides, prev = [], None
    for g in range(1, games + 1):
        if not in_play(e):
            break
        ot, win = g % 3 == 2 and not real, mode == 2 or g % 4 != 1
        side, total, s0, s1, old = one_game(e, rng, total, fights, f"game {g}", win=win, ot=ot, inject=not real, real=real)
        sides.append("HV"[side])
        if g > 1 and old != prev:
            bad(f"game {g}: the old slot is gone before the game's own save")
        s2 = leave(e, s1)
        if not good(s2):
            bad(f"game {g}: checksum wrong after the game's own save")
        compare(total, slot(s2, s2[SAVED:SAVED + 0x98]) if any(s2[0x1F08:0x1F12]) or True else None, f"game {g}, after the save")
        (out / f"save_{g}.bin").write_bytes(s2)
        prev = total
        over = e.w(GAMELEVEL) == 4 or not any(s2[0x1F08:0x1F12])
        print(f"game {g}: {'home' if not side else 'visitors'}, {'overtime, ' if ot else ''}{'won' if win else 'lost'}; level {e.w(GAMELEVEL)}, mode {e.w(G.PLAYMODE)}; totals of place 5 {total[5]}{'; the playoff is over' if over else ''}", flush=True)
        if over:
            break
        e.lib.retro_reset()                              # power off and on, Continue Playoffs
        m = start(e, out, t, 1, seed)
        if m != 1:
            bad(f"game {g}: Continue Playoffs not offered (mode {m})")
            break
        compare(total, slot(save(e), packed(e)), f"game {g}, after a reset and Continue Playoffs")
    print("sides played:", "".join(sides), "| fights counted" if fights else "")


def resets(rom, out, seed):
    rng, fights = random.Random(seed), has_fights(rom)
    e = boot(rom)
    start(e, out, 4, 3, seed)
    in_play(e)
    _, total, _, s1, _ = one_game(e, rng, NONE, fights, "game 1", win=True)
    s2 = leave(e, s1)
    for name in ("during a game", "in the end-of-game menu", "between games"):
        e.lib.retro_reset()
        start(e, out, 4, 1, seed)
        in_play(e)
        e.run(600)
        if name == "in the end-of-game menu":
            s0 = save(e)
            end_game(e, rng, win=False)
            settle(e, s0)
        elif name == "between games":
            _, total, _, s1, _ = one_game(e, rng, total, fights, "the game played again", win=True)
            s2 = leave(e, s1)
        e.lib.retro_reset()
        start(e, out, 4, 1, seed)
        s = save(e)
        ok = compare(total, slot(s, packed(e)), f"reset {name}")
        if not good(s) or s[0x1EF6:0x1FF6] != s2[0x1EF6:0x1FF6]:
            bad(f"reset {name}: the save changed")
        print(f"reset {name}: {'the totals as before it' if ok else 'see above'}", flush=True)


def newover(rom, out, seed):
    rng, fights = random.Random(seed), has_fights(rom)
    e = boot(rom)
    start(e, out, 4, 3, seed)
    total = NONE
    for g in (1, 2):
        in_play(e)
        _, total, _, s1, _ = one_game(e, rng, total, fights, f"old playoff game {g}", win=True)
        s2 = leave(e, s1)
        e.lib.retro_reset()
        start(e, out, 4, 1, seed)
    for mode in (2, 3):
        e.lib.retro_reset()
        start(e, out, 7, mode, seed + mode)
        in_play(e)
        e.run(300)
        e.lib.retro_reset()                              # during its first game: the old one is still there
        start(e, out, 4, 1, seed)
        compare(total, slot(save(e), packed(e)), f"mode {mode}: reset in the new playoff's first game, the old one continued")
        e.lib.retro_reset()
        start(e, out, 7, mode, seed + mode)
        in_play(e)
        _, new, _, s1, _ = one_game(e, rng, NONE, fights, f"mode {mode}: the new playoff's first game", win=True)
        s2 = leave(e, s1)
        e.lib.retro_reset()
        start(e, out, 7, 1, seed)
        ok = compare(new, slot(save(e), packed(e)), f"mode {mode}: the new playoff continued")
        in_play(e)
        _, total, _, s1, _ = one_game(e, rng, new, fights, f"mode {mode}: its second game", win=True)
        leave(e, s1)
        print(f"mode {mode}: a new playoff over an old one {'right' if ok else 'WRONG'}", flush=True)


def moved(on, off, out, seed):
    """ON, ON, OFF, ON, ON: one emulator, the cartridge changed by loading the other ROM's bytes."""
    rng, fights, sav, total = random.Random(seed), has_fights(on), None, NONE
    e = Emu(on)

    def put(path):
        e.lib.retro_unload_game()
        import emu as M
        e._rom = Path(path).read_bytes()
        e._rombuf = C.create_string_buffer(e._rom, len(e._rom))
        info = M.GameInfo(str(path).encode(), C.cast(e._rombuf, C.c_void_p), len(e._rom), None)
        assert e.lib.retro_load_game(C.byref(info))
        e.ram = type(e.ram).from_address(e.lib.retro_get_memory_data(2))
    for g, rom in enumerate((on, on, off, on, on), 1):
        put(rom)
        if sav:
            load(e, sav)
        m = start(e, out, 4, 1 if sav else 3, seed)
        if sav and m != 1:
            bad(f"game {g}: Continue Playoffs not offered")
        shown = slot(save(e), packed(e))
        print(f"game {g} on {'the ROM with' if rom == on else 'the ROM without'}: before it the totals shown {'none' if shown is None else 'those of place 5 ' + str(shown[5])}; right would be {total[5]}", flush=True)
        in_play(e)
        s0 = save(e)
        side, _ = end_game(e, rng, win=g % 2 == 1)
        s1 = settle(e, s0)
        total = add(total, game_counts(e, side, fights))
        sav = leave(e, s1)
        if not good(sav):
            bad(f"game {g}: checksum")
        shown = slot(sav, sav[SAVED:SAVED + 0x98])
        print(f"   after it: saved {'none' if shown is None else shown[5]}; the whole playoff {total[5]}", flush=True)


def power(rom, out, seed):
    b = bytearray(Path(rom).read_bytes())
    w = int.from_bytes(b[0x1A1E6:0x1A1EA], "big") if b[0x1A1E4:0x1A1E6] == b"\x4e\xf9" else 0x1A1E4       # 3 MB ROMs: their own
    at = w + b[w:w + 0x60].find(bytes.fromhex("338200005440"))
    assert b[at:at + 6] == bytes.fromhex("338200005440")
    stub = 0x1FFF00                                  # below $200000: the save memory covers a bigger ROM from there
    while stub < len(b) and not (set(b[stub:stub + 0x60]) == {0xFF} or set(b[stub:stub + 0x60]) == {0}):
        stub -= 0x100
        assert stub > 0x100000, "no room"
    if stub >= len(b):
        stub = len(b) - 0x100
    assert set(b[stub:stub + 0x60]) <= {0xFF, 0}, "no room"
    cnt = int(sys.argv[5], 16) if len(sys.argv) > 5 else 0xFFEC00          # a long the game doesn't use: the writes left; the next: the HV counter
    code = bytes.fromhex("33820000") + bytes.fromhex("5440") + bytes.fromhex("53b9") + cnt.to_bytes(4, "big") + bytes.fromhex("6702") + bytes.fromhex("4e75") + \
        bytes.fromhex("33f900c00008") + (cnt + 4).to_bytes(4, "big") + bytes.fromhex("60fe")
    b[at:at + 6] = bytes.fromhex("4eb9") + stub.to_bytes(4, "big")
    b[stub:stub + len(code)] = code
    b[0x18E:0x190] = (sum(int.from_bytes(b[i:i + 2], "big") for i in range(0x200, len(b), 2)) & 0xFFFF).to_bytes(2, "big")
    print(f"stub at {stub:#x}, count at {cnt:#x}")
    p = out / "count.bin"
    p.write_bytes(b)
    rng, fights = random.Random(seed), has_fights(rom)
    e = boot(p)
    e.setl(cnt, 0)
    start(e, out, 4, 3, seed)
    in_play(e)
    if e.l(cnt) >> 24 not in (0, 0xFF):
        bad("the counter's place is used", hex(e.l(cnt)))
    _, t1, _, s1, _ = one_game(e, rng, NONE, fights, "game 1", win=True)
    s2 = leave(e, s1)
    e.lib.retro_reset()
    start(e, out, 4, 1, seed)
    in_play(e)
    end_game(e, rng, win=True)
    old = s2[SAVED:SAVED + 0x98]
    for name in ("the new totals", "the game's own save"):
        if name != "the new totals":
            settle(e, save(e))
        st, s0 = e.serialize(), save(e)

        def cut(k):
            e.unserialize(st)
            load(e, s0)                          # a state doesn't hold the save memory
            e.setl(cnt, k)
            for i in range(90):
                e.run(10, hold=["START"] if name != "the new totals" and i % 6 == 0 else [])
                if e.l(cnt) == 0:
                    return save(e), e.w(cnt + 4)
            return save(e), None
        rows, k = [], 1
        while k < 5000:
            s, hv = cut(k)
            if hv is None:
                break
            ow, nw = slot(s, old), slot(s, packed(e))
            rows.append((k, good(s), ow == t1, nw is not None, hv))
            k += 1 if name == "the new totals" or k < 40 else 1
        n = len(rows)
        print(f"{name}: {n} bytes written; checksum bad after {sum(not r[1] for r in rows)} of them; the old playoff's totals whole after {sum(r[2] for r in rows)}, "
              f"the new ones findable after {sum(r[3] for r in rows)}", flush=True)
        runs, cur = [], []
        for r in rows:
            if not r[1]:
                cur.append(r)
            elif cur:
                runs.append((cur, r))
                cur = []
        lines = [((b_[4] >> 8) - (a[0][4] >> 8)) % 262 for a, b_ in runs]
        print(f"   {len(runs)} stretches with a bad checksum, {min(map(lambda x: len(x[0]), runs), default=0)}-{max(map(lambda x: len(x[0]), runs), default=0)} bytes; raster lines each {sorted(lines)[:3]} .. {sorted(lines)[-3:]}")
        neither = [r[0] for r in rows if r[1] and not r[2] and not r[3]]
        if neither:
            bad(name, "a good save with neither playoff's totals after bytes", neither[:10])
        (out / f"power_{'new' if name == 'the new totals' else 'own'}.json").write_text(json.dumps(rows))
        e.unserialize(st)
        load(e, s0)
        e.setl(cnt, 0)


def frame(e):
    e.want_frame = True
    e.run(1)
    e.want_frame = False
    return e.frame[0]


def pick(e, n):
    for _ in range(40):
        if e.w(ITEM) == n:
            return True
        G.press(e, "DOWN" if e.w(ITEM) < n else "UP")
    bad("menu item", n, "never reached")
    return False


def walk(e, out, name, st, steps):
    """The page from a menu's open state: every press's settled picture, and the frames until the picture stood still."""
    e.unserialize(st)
    e.run(4, hold=["C"])
    pics, times = [], []
    for k, b in enumerate([None] + steps):
        if b:
            e.run(4, hold=[b])
        last, still, t = None, 0, 0
        while still < 40 and t < 400:
            f = frame(e)
            t += 1
            still = still + 1 if f == last else 0
            last = f
        pics.append(last)
        times.append((t - still + (4 if b else 0), e.w(SORT)))
        e.screenshot(out / f"{name}_{k:02d}_{b or 'open'}.png")
    return pics, times


def pages(on, off, out, seed):
    rng = random.Random(seed)
    e = boot(on)
    start(e, out, 4, 3, seed)
    in_play(e)
    steps = ["RIGHT"] * 12 + ["LEFT"] * 13 + ["RIGHT"] * 6 + ["DOWN"] * 12
    e.run(1200)
    for s in (0, 1):
        for i in range(26):
            for k in range(3):
                e.setb(0xE810 + 0x40 * k + 0x20 * s + i, rng.randrange(0, 30))
            e.setw(STATS[s] + 0x136 + 2 * i, rng.randrange(0, 6300))
    e.run(4, hold=["START"])
    e.run(60)
    items = []
    for _ in range(14):                              # Player Stats' place in the pause list: the item whose page sorts
        items.append(e.w(ITEM))
        G.press(e, "DOWN")
    print("pause menu items", items)
    want = int(sys.argv[6]) if len(sys.argv) > 6 else 5
    pick(e, want)
    st = e.serialize()
    a = walk(e, out, "game_on", st, steps)
    from emu import GameInfo
    e.lib.retro_unload_game()
    e._rom = Path(off).read_bytes()
    e._rombuf = C.create_string_buffer(e._rom, len(e._rom))
    info = GameInfo(str(off).encode(), C.cast(e._rombuf, C.c_void_p), len(e._rom), None)
    assert e.lib.retro_load_game(C.byref(info))
    e.ram = type(e.ram).from_address(e.lib.retro_get_memory_data(2))
    e.run(30)
    b = walk(e, out, "game_off", st, steps)
    diff = [k for k, (x, y) in enumerate(zip(a[0], b[0])) if x != y]
    print("Player Stats: pictures different on the two ROMs at steps", diff)
    print("   frames to settle, with:", a[1])
    print("   frames to settle, without:", b[1])


def unpack(s):
    """The playoff's own words from the password bits: draw, game, round, place in the tree, pads, WinBits, the 8 series' wins."""
    v, out = int.from_bytes(s[0x1F08:0x1F12], "big"), []
    for d in [5] * 16 + [0x4000, 8, 16, 4, 8, 32]:
        v, r = divmod(v, d)
        out.append(r)
    return out[::-1]


def swap(e, path):
    from emu import GameInfo
    e.lib.retro_unload_game()
    e._rom = Path(path).read_bytes()
    e._rombuf = C.create_string_buffer(e._rom, len(e._rom))
    info = GameInfo(str(path).encode(), C.cast(e._rombuf, C.c_void_p), len(e._rom), None)
    assert e.lib.retro_load_game(C.byref(info))
    e.ram = type(e.ram).from_address(e.lib.retro_get_memory_data(2))
    e.run(30)


def rest(on, off, out, seed):
    """The end of the same playoff games on both ROMs from the same states: the save memory outside the slots (records, saved lines, the
    playoff, the season's own) byte for byte the same."""
    rng = random.Random(seed)
    e = boot(on)
    m = mem(e)
    start(e, out, 4, 3, seed)
    for g in range(1, 4):
        s0, dice = save(e), rng.getrandbits(32)          # (never a state of one ROM on the other: their code may lie elsewhere)
        if g == 1:                                       # saved lines (any bytes): they must come through every game's end
            s = bytearray(s0)
            s[0x1E80:0x1F07] = random.Random(5).randbytes(0x87)
            s[0x1FFF] = sum(s[:0x1FFE]) & 255
            s[0x1FFE] = s[0x1FFF] ^ 255
            s0 = lines0 = bytes(s)
        got = []
        for rom in (off, on):
            swap(e, rom)
            load(e, s0)
            e.lib.retro_reset()
            start(e, out, 4, 1 if g > 1 else 3, seed)
            e.setl(0xD066, dice | 1)
            in_play(e)
            end_game(e, random.Random(dice), win=True)
            e.run(600)
            s1 = save(e)
            e.setl(0xD066, dice | 1)                          # the other series' results are rolled after this
            got.append(leave(e, s1))
        keep = [i for i in range(0x1FFE) if not 0x1C00 <= i < 0x1E80]
        d = [hex(i) for i in keep if got[0][i] != got[1][i]]
        ch = [i for i in keep if got[1][i] != s0[i]]
        if any(x[0x1E80:0x1F07] != lines0[0x1E80:0x1F07] for x in got):
            bad(f"game {g}: the saved lines changed", [sum(a != b for a, b in zip(x[0x1E80:0x1F07], lines0[0x1E80:0x1F07])) for x in got])
        same = [unpack(x) for x in got]
        mine = [(x[:5], x[6 + 2 * (x[3] >> (x[2] + 1)):][:2]) for x in same]
        if d and not any(x not in range(0x1F08, 0x1F12) for x in map(lambda h: int(h, 16), d)) and mine[0] == mine[1]:
            print(f"   (the other series' results rolled differently: {same})")
        elif d:
            bad(f"game {g}: save bytes outside the slots differ", d[:20])
        if any(got[0][i] != s0[i] for i in range(0x1C00, 0x1E80)):
            bad(f"game {g}: the ROM without the totals wrote in the slots")
        print(f"game {g}: {len(ch)} bytes of the rest changed by the game's end ({hex(min(ch))}-{hex(max(ch))}), the same on both ROMs: {not d}", flush=True)
        e.lib.retro_reset()
        start(e, out, 4, 1, seed)


def postats(rom, out, seed):
    """OUT's parent's save (NHL94_SAVE) continued: the Playoff Stats page from the menu before the game, in the end-of-game menu and by itself
    after the save; every column's picture and the five highest saved."""
    rng, fights = random.Random(seed), has_fights(rom)
    e = boot(rom, Path(os.environ["NHL94_SAVE"]).read_bytes())
    start(e, out, 4, 1, seed)
    total = slot(save(e), packed(e))
    names = ("give", "take", "block", *(("fights",) if fights else ()), "toi")
    for n in names:
        k = KINDS.index(n)
        top = sorted(((v[k], i) for i, v in total.items()), reverse=True)[:8]
        print("saved, highest:", n, [(f"{v // 60}:{v % 60:02d}" if n == "toi" else v, f"place {i}") for v, i in top])
    for _ in range(3):                                       # the tree, the scouting report, the menu
        e.run(4, hold=["START"])
        e.run(300)
    e.screenshot(out / "menu.png")
    pick(e, 4)
    st = e.serialize()
    cols = ["RIGHT"] * (9 if fights else 8)
    _, times = walk(e, out, "before", st, cols + ["LEFT"] * 11 + ["RIGHT"] * 6 + ["DOWN"] * 4)
    print("Playoff Stats before the game: frames to settle and the column", times)
    e.unserialize(st)
    in_play(e)
    s0 = save(e)
    side, _ = end_game(e, rng, win=True)
    s1 = settle(e, s0)
    new = add(total, game_counts(e, side, fights))
    compare(new, slot(s1, packed(e)), "end-of-game menu")
    for n in names:
        k = KINDS.index(n)
        top = sorted(((v[k], i) for i, v in new.items()), reverse=True)[:8]
        print("with this game:", n, [(f"{v // 60}:{v % 60:02d}" if n == "toi" else v, f"place {i}") for v, i in top])
    pick(e, 0)
    for _ in range(12):                                      # Exit Game: the save, then Playoff Stats by itself
        e.run(4, hold=["START"])
        e.run(150)
        if save(e)[0x1EF6:0x1FF6] != s1[0x1EF6:0x1FF6]:
            break
    compare(new, slot(save(e), packed(e)), "after the save")
    e.screenshot(out / "after_0.png")
    for k in range(9 if fights else 8):
        G.press(e, "RIGHT")
        e.screenshot(out / f"after_{k + 1}.png")


if __name__ == "__main__":
    m, a = sys.argv[1], sys.argv[2:]
    lowload.gentle()
    o = Path(a[2] if m in ("moved", "pages", "rest") else a[1])
    o.mkdir(parents=True, exist_ok=True)
    STUCK = o
    if m == "playoff":
        playoff(a[0], o, int(a[2]), int(a[3]), int(a[4]), int(a[5]), "real" in a)
    elif m in ("moved", "pages", "rest"):
        globals()[m](a[0], a[1], o, int(a[3]) if len(a) > 3 else 1)
    else:
        globals()[m](a[0], o, int(a[2]) if len(a) > 2 else 1)
    print("PROBLEMS " + str(len(problems)) if problems else "no problems")
