"""NOSE4Web's playoffs without save memory (Genesis, 2026-12-28): a game that finds none ($D458 negative) keeps its save copy in RAM ($D076, $100 bytes).
Copies of the ROM whose header asks for no save memory (ROMs over 2 MB: without the header's RA) play playoffs from New Playoffs on, each game cut
short, back to Game Setup by START, Play Mode turned to Regular Season and back to Continue Playoffs before the next.

  po ROM OUT MODE PLAN SEED     MODE 2 single games, 3 best of seven; PLAN the games by letter: W won, L lost, last letter repeated. After each game: the
                                bracket, round and series as they should follow from the ones before, and the same after Play Mode's turn. At the
                                end a new playoff: clean?  NHL94_POWER=1 (a ROM with save memory): power off and on between games
  other ROM OUT SEED            after two games: Game Setup left alone until a game starts by itself: is the RAM copy as it was
  season ROM OUT SEED           after two games: a computer-only game and a person's season game of other teams; is the playoff still there after each
  power ROM OUT SEED            after two games the power off and on, and the reset button: what is offered, then a new playoff's first game
python gen_nosave_check.py ..."""
import ctypes as C
import os
import random
import sys
from pathlib import Path

import gen_ot_check as G
import gen_playoff_totals_check as P
import gen_round2_check as R
import lowload

VALID, BUF = 0xD458, 0xD076
wrong = []


def say(ok, *a):
    print("  ok     " if ok else "  WRONG  ", *a, flush=True)
    if not ok:
        wrong.append(a)
    return ok


PLAYERS = 0xD04A


def buf(e):
    return bytes(e.b(BUF + i) for i in range(256))


def at_setup(e):
    return e.b(0xFFF7) == 15 and e.w(0xC2EA) == 0


def back(e, out, name):
    """From the end of a game to Game Setup, by START."""
    e.run(900)
    for k in range(60):
        if at_setup(e):
            e.run(120)
            if at_setup(e):
                e.screenshot(out / f"{name}.png")
                return True
        e.run(4, hold=["START"])
        e.run(200)
    e.screenshot(out / f"{name}_lost.png")
    return say(False, "Game Setup never came back")


def short(s):

    return f"mode {s['mode']} round {s['gamelevel'] + 1} teams {s['team1']}-{s['team2']} tree {s['potree']} series {[q[2:4] for q in s['series']]} win bits ${s['winbits']:04X}"


KEYS = ("bosgames", "gamelevel", "potreeteam", "winbits", "potree", "series", "team1", "team2")


def same(a, b):
    d = [k for k in KEYS if a[k] != b[k] and k != "series"]
    if [q[2:4] for q in a["series"]] != [q[2:4] for q in b["series"]]:
        d.append("series")
    x = [(g, i, a["series"][g][i], b["series"][g][i]) for g in range(8) for i in range(8) if a["series"][g][i] != b["series"][g][i]]
    if x and not d:
        print("   (series records' other words, before -> after:", x[:6], ")")
    return d


def level_at(lv):
    return sum(16 >> i for i in range(lv))             # where a round's slots start in the bracket


def follows(a, b, us, won, need):
    """Is b what a becomes when our team wins or loses one game: the rounds before kept, our series one further, or the next round."""
    p = []
    lv, slot = a["gamelevel"], a["potreeteam"]
    kept = level_at(lv) + (16 >> lv)
    if b["potree"][:kept] != a["potree"][:kept]:
        p.append("the bracket so far changed")
    mine = lambda s, n: max((q[2 + n] for q in s["series"]), default=0)
    if b["gamelevel"] == lv + 1:
        at = level_at(lv + 1)
        row, old = b["potree"][at:at + (16 >> lv + 1)], a["potree"][level_at(lv):kept]
        if us not in row:
            p.append("our team is not in the next round")
        if any(t not in old[2 * i:2 * i + 2] for i, t in enumerate(row)):
            p.append(f"next round {row} not from {old}")
        if not won:
            p.append("a round further after a loss")
    elif b["gamelevel"] != lv:
        p.append(f"round {lv + 1} -> {b['gamelevel'] + 1}")
    elif need == 1 and won and lv < 3:
        p.append("a single game won, the same round")
    return p


def ours(s, us):
    """Our series' wins: (us, them), by our place among the round's teams."""
    lv = s["gamelevel"]
    row = s["potree"][level_at(lv):level_at(lv) + (16 >> lv)]
    if us not in row or lv > 3:
        return (0, 0)
    i = row.index(us)
    q = s["series"][i >> 1]
    return (q[2 + (i & 1)], q[3 - (i & 1)])


def power(e, sav=None):
    """The cartridge out and in: work RAM gone."""
    import emu as M
    rom = e._rom
    e.lib.retro_unload_game()
    e._rombuf = C.create_string_buffer(rom, len(rom))
    info = M.GameInfo(str(Path(sys.argv[2])).encode(), C.cast(e._rombuf, C.c_void_p), len(rom), None)
    assert e.lib.retro_load_game(C.byref(info))
    e.ram = type(e.ram).from_address(e.lib.retro_get_memory_data(2))
    for i in range(0x10000):
        e.ram[i] = 0
    if sav:
        P.load(e, sav)


def begin(rom, out, mode, seed, team=4):
    e = P.boot(rom)
    P.start(e, out, team, mode, seed)
    s = R.state(e)
    print(f"no save memory: {e.sw(VALID) < 0} (${e.w(VALID):04X}); {short(s)}", flush=True)
    return e, s


def one(e, out, rng, won, name):
    if not P.in_play(e):
        return False
    h, v = e.w(R.HOMETEAM), e.w(R.VISTEAM)
    _, ok = P.end_game(e, rng, win=won, inject=False)
    return ok and back(e, out, name) and (h, v)


def turn(e):
    """Play Mode to Regular Season by the pad's way and back to Continue Playoffs."""
    e.setw(G.PLAYMODE, 0)
    e.run(30)
    R.press(e, "RIGHT")
    return e.w(G.PLAYMODE)


def clean(e, s, us, rom):
    row = list(rom[R.DRAWS + 16 * s["postarts"]:R.DRAWS + 16 * s["postarts"] + 16])
    return s["potree"][:16] == row and s["gamelevel"] == 0 and not any(q[2] or q[3] for q in s["series"]) and us in row


def po(rom, out, mode, plan, seed, team=4):
    e, s = begin(rom, out, mode, seed, team)
    say(s["potree"][s["potreeteam"]] == team, "our team is", team)
    us, rng, need = s["potree"][s["potreeteam"]], random.Random(seed), 1 if mode == 2 else 4
    for g in range(1, 30):
        won = plan[min(g, len(plan)) - 1] == "W"
        t = one(e, out, rng, won, f"g{g}_setup")
        if not t:
            break
        n = R.state(e)
        over = n["mode"] != 1
        w0, w1 = ours(s, us), ours(n, us)
        last = need == 1 or w0[0 if won else 1] == need - 1
        print(f"game {g} {'won' if won else 'lost'} (visitors {t[1]}, home {t[0]}): {short(n)}; our series {w0} -> {w1}{'; over' if over else ''}", flush=True)
        say(us in t, "our team played")
        if over:
            say(last and (not won or s["gamelevel"] == 3), "the playoff ended where it should")
            break
        p = follows(s, n, us, won, need)
        if not last and w1 != (w0[0] + won, w0[1] + (not won)):
            p.append("our series is not one game further")
        if last and not (won and n["gamelevel"] == s["gamelevel"] + 1):
            p.append("the series should be over")
        say(not p, "the playoff goes on right", *p)
        if os.environ.get("NHL94_POWER"):
            power(e, P.save(e))
            m = P.start(e, out, us, 1, seed)
        else:
            m = turn(e)
        q = R.state(e)
        d = same(n, q)
        if not say(m == 1 and not d, "Continue Playoffs chosen again: the same playoff", "" if m == 1 else f"(mode {m})", d, "" if not d else short(q)):
            break
        s = q
    e.screenshot(out / "over.png")
    m = turn(e)
    q = R.state(e)
    print("after it, Play Mode one step on from Regular Season:", m)
    if m == 1:
        say(False, "Continue Playoffs offered though the playoff is over (or lost)", short(q))
    R.to_mode(e, mode)
    q = R.state(e)
    say(q["mode"] == mode and clean(e, q, q["potree"][q["potreeteam"]], e._rom), "a new playoff is clean:", short(q))
    us2 = q["potree"][q["potreeteam"]]
    t = one(e, out, rng, True, "new_setup")
    n = R.state(e)
    p = follows(q, n, us2, True, need)
    say(t and n["mode"] == 1 and not p, "and its first game counts", *p, short(n))


def two(rom, out, seed):
    e, s = begin(rom, out, 3, seed)
    rng = random.Random(seed)
    for g in (1, 2):
        one(e, out, rng, g == 1, f"g{g}_setup")
    s = R.state(e)
    say(s["mode"] == 1, "two games in:", short(s))
    return e, s, rng


def other(rom, out, seed):
    e, s, rng = two(rom, out, seed)
    b0 = buf(e)
    seen, demo = [], 0
    for k in range(620):                                 # nobody presses (Game Setup waits 390 s): the title, the demo
        e.run(60)
        q = (e.b(0xFFF7), e.w(0xD062))
        playing = e.b(0xFFF7) == 0 and e.w(G.CLOCK) > 0 and e.w(0xC328) == 0 and e.w(0xC32A) == 0
        demo += playing
        if k % 40 == 0 and k > 380 or playing and demo == 20:
            e.screenshot(out / f"idle_{k}.png")
        if not seen or seen[-1][1] != q[0]:
            seen.append((k, q[0]))
        lowload.breathe()
        if demo > 20 and not playing:
            break
    print("left alone: screens by second", seen[:20], "| demo seconds", demo)
    say(demo > 15, "the demo ran")
    say(buf(e) == b0, "the copy in RAM is as before the demo")
    print("  (that game can only be left by the console's reset or by playing it out: it is the playoff's own next game)")


def season(rom, out, seed):
    """A playoff two games in; a computer-only game and a person's season game, both of other teams; the playoff again."""
    e, s, rng = two(rom, out, seed)
    b0 = buf(e)
    for demo in (True, False):
        turn(e)
        e.setw(G.PLAYMODE, 0)
        was = [e.w(a) for a in range(0xD040, 0xD062, 2)]
        R.press(e, "DOWN")
        for _ in range(8):                               # Players: Demo for the first game, One for the second
            if (e.w(PLAYERS) == 0) == demo and e.w(PLAYERS) < 2:
                break
            R.press(e, "RIGHT")
        print("   Players", e.w(PLAYERS), "words changed", [hex(0xD040 + 2 * i) for i, x in enumerate(was) if e.w(0xD040 + 2 * i) != x])
        R.press(e, "UP")
        e.setw(R.TEAM1, 7)
        e.setw(R.TEAM2, 12)
        e.run(30)
        e.screenshot(out / f"season_menu_{demo}.png")
        t = one(e, out, rng, True, f"season_setup_{demo}")
        say(bool(t), "a computer-only game" if demo else "a season game", t, "mode now", e.w(G.PLAYMODE))
        say(buf(e) == b0, "the copy in RAM is as before it")
        m = turn(e)
        q = R.state(e)
        say(m == 1 and not same(s, q), "after it: the same playoff", m, same(s, q), short(q))
    us = q["potree"][q["potreeteam"]]
    t = one(e, out, rng, True, "g3_setup")
    n = R.state(e)
    say(t and us in t and not follows(q, n, us, True, 4) and ours(n, us) == (ours(q, us)[0] + 1, ours(q, us)[1]), "its third game counts:", ours(q, us), "->", ours(n, us))


def off_on(rom, out, seed):
    e, s, rng = two(rom, out, seed)
    for name in ("the reset button", "power off and on"):
        if name == "the reset button":
            e.lib.retro_reset()
        else:
            power(e)
        G.to_setup(e, out)
        e.run(120)
        say(e.sw(VALID) < 0, name + ": still no save memory", hex(e.w(VALID)))
        q = R.state(e)
        e.screenshot(out / f"{name.split()[-1]}_setup.png")
        print("   Game Setup:", "mode", q["mode"], "teams", q["team1"], q["team2"], "copy", buf(e)[:0x60].hex())
        m = turn(e)
        q = R.state(e)
        e.screenshot(out / f"{name.split()[-1]}_mode.png")
        print("   Play Mode one step on:", m, short(q), "| the old playoff" if m == 1 and not same(s, q) else "")
        if name != "the reset button":
            say(m != 1, "no old playoff offered")
        say(q["team1"] < 28 and q["team2"] < 28, "the teams are teams")
    R.to_mode(e, 3)
    q = R.state(e)
    say(clean(e, q, q["potree"][q["potreeteam"]], e._rom), "a new playoff is clean", short(q))
    us = q["potree"][q["potreeteam"]]
    t = one(e, out, rng, True, "new_setup")
    n = R.state(e)
    say(t and not follows(q, n, us, True, 4) and ours(n, us) == (1, 0), "its first game counts", ours(n, us))


if __name__ == "__main__":
    lowload.gentle()
    what, rom, out, *a = sys.argv[1:]
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    P.STUCK = out
    if what == "po":
        po(rom, out, int(a[0]), a[1], int(a[2]), *map(int, a[3:]))
    elif what in ("other", "season"):
        dict(other=other, season=season)[what](rom, out, int(a[0]))
    else:
        off_on(rom, out, int(a[0]))
    print("wrong:", len(wrong) + len(P.problems), wrong, P.problems)
