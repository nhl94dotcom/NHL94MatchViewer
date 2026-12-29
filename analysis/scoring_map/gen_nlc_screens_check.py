"""NOSE4Web's NLC in Edit Lines and on the Team Roster (Genesis, 2026-12-29): the eighth line, "No Line Changes" (played when the line change box runs out
at even strength), shown left of PP1 / PP2, kept in RAM at $FFF840 (home) / $FFF848 (visitors).

  cursor ROM OUT OPTLINE        Edit Lines for each team: every place the cursor reaches by the four directions, the way back from every one to the
                                first, a picture of each line's column (OPTLINE 0 On, 1 Off, 2 Auto)
  edit ROM OUT TEAM CASE [IDLE] line changes On: a new player into every NLC place of team TEAM (1 home, 2 visitors) by the pad, then play on, both teams
                                on pads that never press; case well / hurt / box: who is on the ice at the end of each spell of play with NLC on, through
                                intermissions, or with an NLC player hurt or in the box; original: Set Original lines, edited again, a new game
  lines ROM OUT                 Save Team Line, another edit, Load Team Line, Set Original lines: all eight lines after each
  roster ROM OUT OPTLINE [edit] every page of Team Roster down and up again, both teams, each column: pictures (edit: after an NLC edit)
  free ROM OUT game|shootout|pause [plain]   $FFF840-$FFF84F watched every frame: every change but the option's own copying; plain: a ROM without the
                                option, the range filled with a pattern first
  highlights ROM OUT EDIT SKIP  line changes On; EDIT 0 or 1: both teams' NLC edited by the pad; two intermissions with other games' highlights, SKIP none,
                                START or C (pressed in each highlight); the eight lines before and after, and who plays when NLC is on
  pictures ROM OUT STATE        every frame of the first intermission, hashed, from one saved moment (as same): to compare with a build known to be right
  same ROM OUT STATE OPTLINE    a computer game played on from one saved moment (STATE: made by the first ROM), a hash a frame in OUT/hash.txt
python gen_nlc_screens_check.py MODE ..."""
import hashlib
import json
import random
import sys
from pathlib import Path

import gen_any_position_check as A
import gen_ot_check as G
import lowload
from emu import Emu

NLC, SPOT, OPTLINE, OPTPEN, PERLEN, CONT1, CONT2, TEAM = (0xF840, 0xF848), 0xD5B8, 0xD058, 0xD056, 0xD050, 0xC328, 0xC32A, (0xC6CE, 0xCA32)
SATT, ROWS, ROW, ITEM, PDST = 0xC018, 0xD5B6, 0xD5AE, 0xCF20, 0x66
PLACE = ("G", "LD", "RD", "LW", "C", "RW")
MOVES = ("UP", "DOWN", "LEFT", "RIGHT")


def press(e, b, wait=30):
    e.run(4, hold=[b])
    e.run(wait)


def boot(rom, out, optline=0, pads=(1, 0)):
    out.mkdir(parents=True, exist_ok=True)
    e = Emu(rom)
    G.to_setup(e, out)
    e.setw(PERLEN, 0)
    e.setw(OPTPEN, 2)
    e.setw(OPTLINE, optline)
    assert G.into_play(e), "never in play"
    G.OURS[:] = [tuple(e.b(x) for x in G.TEAMS)]
    e.setw(CONT1, pads[0])
    e.setw(CONT2, pads[1])
    return e


def pause(e, item):
    """The pause menu by pad 1, down to ITEM's number."""
    press(e, "START", 100)
    for _ in range(30):
        if e.w(ITEM) == item:
            break
        press(e, "DOWN", 20)
    press(e, "C", 240)


def leave(e, item=0):
    """Edit Lines' own menu: 0 back to the game's menu, others by their number."""
    press(e, "START", 120)
    for _ in range(10):
        if e.w(ITEM) == item:
            break
        press(e, "DOWN", 30)
    press(e, "C", 240)


def resume(e):
    """Out of the menus into play."""
    for k in range(40):
        c = e.w(G.CLOCK)
        e.run(60)
        if e.b(0xFFF7) == 0 and e.w(G.CLOCK) != c:
            return True
        press(e, "START", 60)
    return False


def lines(e, t):
    """All eight lines of team t (0 home), the players in places 1-5; the eighth is NLC's copy."""
    return [[e.b(TEAM[t] + 0x16A + 8 * k + i) for i in range(1, 6)] for k in range(7)] + [[e.b(NLC[t] + i) for i in range(1, 6)]]


def original(e, t):
    r = e._rom
    p = e.l(TEAM[t] + 0x1E)
    p += int.from_bytes(r[p + 6:p + 8], "big")
    return [list(r[p + 8 * k + 1:p + 8 * k + 6]) for k in range(8)]         # NLC first


def go(e, spot):
    """The cursor to a place by the shortest way seen (breadth first over the four directions)."""
    st, seen, todo = e.serialize(), {e.w(SPOT): []}, [e.w(SPOT)]
    while todo and spot not in seen:
        s = todo.pop(0)
        for d in MOVES:
            e.unserialize(st)
            for q in seen[s] + [d]:
                press(e, q, 12)
            t = e.w(SPOT)
            if t not in seen:
                seen[t] = seen[s] + [d]
                todo.append(t)
    e.unserialize(st)
    for q in seen.get(spot, []):
        press(e, q, 12)
    return e.w(SPOT) == spot


def cursor(rom, out, optline):
    e = boot(rom, out, int(optline))
    play = e.serialize()
    for t in (0, 1):
        e.unserialize(play)
        e.setw(CONT1, 1 + t)
        pause(e, 3)
        first = e.w(SPOT)
        seen, to, todo = {first: e.serialize()}, {}, [first]
        while todo:
            s = todo.pop(0)
            for d in MOVES:
                e.unserialize(seen[s])
                press(e, d, 12)
                q = e.w(SPOT)
                to[s, d] = q
                if q not in seen:
                    seen[q] = e.serialize()
                    todo.append(q)
        back = {first}
        for _ in range(60):
            back |= {s for (s, d), q in to.items() if q in back}
        cols = {}
        for s in sorted(seen):
            cols.setdefault(s // 8, []).append(PLACE[s % 8] if s % 8 < 6 else s % 8)
        print(f"{'home' if t == 0 else 'visitors'}: {len(seen)} places reached, back to the first from {len(back)}: {cols}")
        row, k = [first // 8], first
        for _ in range(12):
            k = to[k, "RIGHT"]
            row.append(k // 8)
        print("   Right from the first:", row, "| Left from the last:", end=" ")
        row = [k // 8]
        for _ in range(12):
            k = to[k, "LEFT"]
            row.append(k // 8)
        print(row)
        odd = [(s, d, q) for (s, d), q in to.items() if q != s and d in "LEFT RIGHT".split() and to[q, {"LEFT": "RIGHT", "RIGHT": "LEFT"}[d]] not in (s,) and abs(q % 8 - s % 8) > 0]
        print("   Right / Left that change the place:", odd[:12])
        for s in range(1, 6):                              # down and up through the columns
            pass
        dn, k = [first], first
        for _ in range(20):
            k = to[k, "DOWN"]
            dn.append(k)
        print("   Down from the first:", [f"{q // 8}{PLACE[q % 8] if q % 8 < 6 else q % 8}" for q in dn])
        up = []
        for _ in range(20):
            k = to[k, "UP"]
            up.append(k)
        print("   and Up:", [f"{q // 8}{PLACE[q % 8] if q % 8 < 6 else q % 8}" for q in up])
        for c in cols:
            s = min(q for q in seen if q // 8 == c)
            e.unserialize(seen[s])
            e.run(10)
            e.screenshot(out / f"opt{optline}_{t}_line{c}.png")
        (out / f"map{optline}_{t}.json").write_text(json.dumps([[s, d, q] for (s, d), q in to.items()]))


def fill(e, t, spots, rng):
    """New players into NLC's places, by C and the list."""
    for i in spots:
        assert go(e, 7 * 8 + i), ("place not reached", i)
        press(e, "C", 120)
        n = e.w(ROWS) + 1
        lst = [e.b(SATT + k) for k in range(n)]
        now = [e.b(NLC[t] + k) - 1 for k in range(1, 6)]
        new = [q for q in lst if q not in now and q + 1 not in original(e, t)[0]]
        want = lst.index(rng.choice(new or [q for q in lst if q not in now] or lst))
        for _ in range(40):
            if e.w(ROW) == want:
                break
            press(e, "DOWN" if e.w(ROW) < want else "UP", 14)
        press(e, "C", 120)


def edit(rom, out, team, case="well", idle=0, frames=30000):
    """case well: a new player in every place, the clock hurried through two intermissions; hurt: its centre out for the game; box: its left wing in the
    penalty box; original: Set Original lines at once, then edited again and a new game."""
    t = int(team) - 1
    e = boot(rom, out, 0, (1 + t, 2 - t))
    e.run(int(idle))
    rng = random.Random(3 + int(idle))
    o = original(e, 0), original(e, 1)
    if not all(lines(e, s) == o[s][1:] + o[s][:1] for s in (0, 1)):
        print("NOT the ROM's lines at the start", lines(e, 0), o[0])
    before = lines(e, 0), lines(e, 1)
    pause(e, 3)
    fill(e, t, range(1, 6), rng)
    after = lines(e, 0), lines(e, 1)
    print(f"team {team} {case}: NLC {before[t][7]} -> {after[t][7]}; its other lines the same {before[t][:7] == after[t][:7]}; the other team's eight the same {before[1 - t] == after[1 - t]}")
    if case == "original":
        leave(e, 1)
        print("  Set Original lines: all eight the ROM's", lines(e, t) == o[t][1:] + o[t][:1], "| the other team's", lines(e, 1 - t) == o[1 - t][1:] + o[1 - t][:1])
        fill(e, t, (2, 4), rng)
        print("  edited again:", lines(e, t)[7])
        leave(e)
        print("  in play again", resume(e), "still edited", lines(e, t)[7] != o[t][0])
        e.lib.retro_reset()
        G.to_setup(e, out)
        e.setw(OPTLINE, 0)
        assert G.into_play(e)
        print("  a new game: both the ROM's", [lines(e, s)[7] == original(e, s)[0] for s in (0, 1)])
        return
    leave(e)
    assert resume(e)
    base, still, last, live, spells, now, hl = 0xB04A, 0, None, 0, [], {}, 0
    gone = {"hurt": after[t][7][3], "box": after[t][7][2]}.get(case)
    for f in range(int(frames)):
        if f % 10 == 0:
            e.setw(CONT1, 1 + t)
            e.setw(CONT2, 2 - t)
            for k in range(12):
                e.setb(base + 128 * k + 0x62, e.b(base + 128 * k + 0x62) & ~8)
        if f % 1800 == 0:
            lowload.breathe()
        e.run(1)
        c, ids = e.w(G.CLOCK), G.ours(e)
        still = 0 if c != last else still + 1
        last = c
        hl += not ids
        if still and still % 1500 == 0:
            press(e, "START")
        if not ids or e.b(0xFFF7):
            continue
        if gone:
            e.setw(TEAM[t] + PDST + 2 * (gone - 1), 0xFFFC if case == "hurt" else 600)
        g = e.w(G.GSP)
        if c < 40:
            if case == "well" and g < 2:
                pass
            else:
                e.setw(G.CLOCK, 200)
        elif case == "well" and g < 2 and c > 45 and f > (g + 1) * int(frames) * .3:
            e.setw(G.CLOCK, 30)
        if still:                                           # a stoppage: the spell of play before it is over
            if still == 60:
                spells += now.values()
                now, live = {}, 0
            continue
        live += 1
        if live > 18:                                       # (once a game second) 18 after the drop the change is done
            for s in (0, 1):
                if e.b(TEAM[s] + 0x30) >> 5 & 1 and not e.w(TEAM[s] + 0x16) and e.w(TEAM[s] + 0x24) == 6 and e.sw(TEAM[s] + 0x26) >= 0:
                    who = {e.b(base + 128 * k + 0x35): e.b(base + 128 * k + 0x66) + 1 for k in range(6 * s, 6 * s + 6)}
                    now[s] = (g + 1, s, tuple(lines(e, s)[7]), tuple(who.get(p) for p in range(1, 6)),
                              {w: e.sw(TEAM[s] + PDST + 2 * (w - 1)) for w in lines(e, s)[7] if w not in who.values()})
        if lines(e, t)[7] != after[t][7]:
            print("  the edited NLC CHANGED:", lines(e, t)[7], "period", g + 1, "after", hl, "frames of other teams' highlights; put back")
            for s in (0, 1):
                for i, q in enumerate(after[s][7]):
                    e.setb(NLC[s] + 1 + i, q)
    for s in (0, 1):
        q = [x for x in spells if x[1] == s]
        ok = [x for x in q if x[2] == x[3]]
        sub = [x for x in q if x[2] != x[3] and s == t and gone and gone not in x[3] and all(a == b or a == gone for a, b in zip(x[2], x[3]))]
        rest = [x for x in q if x not in ok and x not in sub]
        print(f"  {'home' if s == 0 else 'visitors'}{' (edited)' if s == t else ''}: {len(q)} spells of play ended with NLC on, periods {sorted({x[0] for x in q})}: just its five {len(ok)}, "
              f"the missing player replaced and the rest right {len(sub)} {sorted({x[3] for x in sub})[:2]}, other {len(rest)} {rest[:3]}")
    print("  frames of other teams' highlights", hl, "| edited NLC kept", lines(e, t)[7] == after[t][7], "| the other's the ROM's", lines(e, 1 - t)[7] == o[1 - t][0])


def lines_(rom, out):
    e = boot(rom, out, 0)
    rng, o = random.Random(8), None
    pause(e, 3)
    o = original(e, 0)
    show = lambda what: print(f"  {what}: " + "; ".join(f"{n} {'orig' if q == w else q}" for n, q, w in zip(("Sc1", "Sc2", "Chk", "PP1", "PP2", "PK1", "PK2", "NLC"), lines(e, 0), o[1:] + o[:1])))
    show("start")

    def other(line, i):                                     # another player into a place of a normal line
        assert go(e, line * 8 + i)
        a = e.b(TEAM[0] + 0x16A + 8 * line + i)
        press(e, "C", 120)
        press(e, "DOWN" if e.w(ROW) < e.w(ROWS) else "UP", 20)
        press(e, "C", 120)
        return a != e.b(TEAM[0] + 0x16A + 8 * line + i)
    print("  changed:", [other(k, i) for k, i in ((0, 1), (1, 4), (2, 3), (3, 1), (4, 5), (5, 2), (6, 3))])
    fill(e, 0, (1, 4), rng)
    show("edited")
    a = lines(e, 0)
    leave(e, 2)
    e.screenshot(out / "saved.png")
    pause(e, 3)
    print("  after Save the lines are as edited:", lines(e, 0) == a, "| cursor", e.w(SPOT))
    leave(e, 1)
    show("Set Original")
    b = lines(e, 0)
    press(e, "START", 100)
    e.screenshot(out / "menu_load.png")
    for _ in range(10):
        if e.w(ITEM) == 3:
            break
        press(e, "DOWN", 30)
    press(e, "C", 240)
    c = lines(e, 0)
    show("Load")
    print("  loaded: the seven as saved", c[:7] == a[:7], "| NLC", "as saved" if c[7] == a[7] else "as before the load" if c[7] == b[7] else c[7])


def roster(rom, out, optline, how=""):
    e = boot(rom, out, int(optline))
    if how:
        pause(e, 3)
        fill(e, 0, (1, 3, 4), random.Random(5))
        print("NLC edited:", lines(e, 0)[7], "from", original(e, 0)[0])
        leave(e)
        resume(e)
    press(e, "START", 100)
    for _ in range(30):
        if e.w(ITEM) == 8:
            break
        press(e, "DOWN", 20)
    press(e, "C", 240)
    seen = {}
    for t in (0, 1):
        for _ in range(12):
            press(e, "UP", 90)
        names = []
        for way, b in (("down", "DOWN"), ("up", "UP")):
            for k in range(10):
                p = out / f"{'e' if how else ''}opt{optline}_{t}_{way}{k}.png"
                e.screenshot(p)
                h = hashlib.md5(p.read_bytes()).hexdigest()[:8]
                names.append((way, e.w(ROW) // 0x80, h))
                press(e, b, 90)
        d = {}
        for way, pg, h in names:
            d.setdefault(pg, set()).add(h)
        print("home" if t == 0 else "visitors", "pages", sorted(d), "the same picture going down and up:", all(len(v) == 1 for v in d.values()))
        for _ in range(12):
            press(e, "DOWN", 90)
        for k in range(16):
            press(e, "RIGHT", 30)
            if k in (0, 5):
                e.screenshot(out / f"{'e' if how else ''}opt{optline}_{t}_col{k}.png")
        last = e.w(0xD5AC)
        for k in range(20):
            press(e, "LEFT", 30)
        p = out / "back.png"
        e.screenshot(p)
        seen[t] = hashlib.md5(p.read_bytes()).hexdigest()[:8] in d[max(d)]
        print("   last page: columns by Right, back by Left: as before", seen[t])
        press(e, "A", 200)
    press(e, "START", 200)
    print("left the screen, in play again:", resume(e))


def free(rom, out, what, plain=""):
    """what: game (a computer game, hurried), shootout (Shootout mode), pause (every item of the pause menu with presses in it)."""
    e = Emu(rom)
    out.mkdir(parents=True, exist_ok=True)
    rng, hits, own = random.Random(1), [], 0
    read = lambda: bytes(e.b(0xF840 + i) for i in range(16))

    def pattern():
        for i in range(16):
            e.setb(0xF840 + i, rng.randrange(256))
        return read()

    def step(n, hold=(), tag=""):
        nonlocal want, own
        for _ in range(n):
            e.run(1, hold=list(hold))
            now = read()
            if now != want:
                line = lambda t: bytes([e._rom[(p := e.l(TEAM[t] + 0x1E)) + int.from_bytes(e._rom[p + 6:p + 8], "big") + i] for i in range(8)])
                if now in (line(0) + line(1), line(0) + want[8:], want[:8] + line(1)):
                    own += 1                                # the option's own copy
                else:
                    hits.append((tag, want.hex(), now.hex(), "period", e.w(G.GSP), "screen", e.b(0xFFF7)))
                want = now
    G.to_setup(e, out)
    e.setw(OPTLINE, 0)
    want = pattern()
    if what == "shootout":
        e.setw(0xD048, 4)
        for _ in range(4):
            step(4, ["START"], what)
            step(300, (), what)
        shots = 0
        for f in range(60 * 60 * 4):
            if f % 20 == 0:
                e.setw(CONT1, 0)
                e.setw(CONT2, 0)
            if f % 1800 == 0:
                lowload.breathe()
                e.screenshot(out / f"so{f // 1800}.png")
            step(1, ["START"] if f % 1500 < 4 and f > 9000 else (), what)
        print("play mode", e.w(0xD048), "goals", e.w(TEAM[0] + 0xC), e.w(TEAM[1] + 0xC), "period", e.w(G.GSP))
    else:
        assert G.into_play(e)
        want = pattern() if plain else read()
        still, last, over = 0, None, 0
        if what == "game":
            for f in range(60 * 60 * 10):
                if f % 20 == 0:
                    e.setw(CONT1, 0)
                    e.setw(CONT2, 0)
                if f % 1800 == 0:
                    lowload.breathe()
                c = e.w(G.CLOCK)
                still = 0 if c != last else still + 1
                last = c
                if still == 0 and 120 < c < 280 and e.w(G.GSP) < 3:
                    e.setw(G.CLOCK, 119)
                step(1, ["START"] if still % 1500 > 1495 else (), what)
                over += e.w(G.GSP) >= 4
                if over > 2500:
                    break
            print("ended in period state", e.w(G.GSP))
        else:
            step(4, ["START"], what)
            step(100, (), what)
            seen = set()
            for k in range(20):
                item, st = e.w(ITEM), e.serialize()
                seen.add(item)
                step(4, ["C"], f"item {item}")
                step(200, (), f"item {item}")
                for b in ("DOWN", "DOWN", "RIGHT", "RIGHT", "UP", "A", "LEFT"):
                    step(4, [b], f"item {item}")
                    step(50, (), f"item {item}")
                e.unserialize(st)
                want = read()
                step(4, ["DOWN"], "menu")
                step(30, (), "menu")
            print("items", sorted(seen))
    print(f"{what}: {own} times set to the teams' own ROM lines, {len(hits)} other changes {hits[:4]}")


def highlights(rom, out, edited, skip):
    e = boot(rom, out, 0, (1, 0))
    if edited == "1":
        for t in (0, 1):
            e.setw(CONT1, 1 + t)
            pause(e, 3)
            fill(e, t, range(1, 6), random.Random(5 + t))
            leave(e)
            assert resume(e)
    want, o = [lines(e, t) for t in (0, 1)], [original(e, t)[0] for t in (0, 1)]
    own = tuple(e.b(x) for x in G.TEAMS)
    print(Path(rom).name, "edited" if edited == "1" else "not edited", "skip", skip, "| NLC", [w[7] for w in want], "the ROM's", o)
    for period in (1, 2):
        e.setw(G.CLOCK, 4)
        clips, last, n, since, played, c0, bad = [], own, 0, 0, 0, None, 0
        for f in range(30000):
            if f % 20 == 0:
                e.setw(CONT1, 0)
                e.setw(CONT2, 0)
            now = tuple(e.b(x) for x in G.TEAMS)
            since = since + 1 if now == last else 0
            if now != last:
                clips.append([now, f, 0])
                last = now
            if clips:
                clips[-1][2] = f - clips[-1][1]
            other = now != own and e.b(0xFFF7) == 0
            e.run(1, hold=[skip] if skip != "none" and other and since % 150 > 144 else [])
            c = e.w(G.CLOCK)
            if e.w(G.GSP) == period and now == own:
                if c0 is not None and c == c0 - 1:
                    played += 1
                bad += [lines(e, t) for t in (0, 1)] != want
            c0 = c
            if played > 25:
                break
        print(f"  intermission {period}: highlights {[(q[0], q[2]) for q in clips if q[0] != own]}; then {played} game seconds of period {period + 1}: all eight lines of both as before {[lines(e, t) == want[t] for t in (0, 1)]}, frames they weren't {bad}, NLC {[lines(e, t)[7] for t in (0, 1)]}", flush=True)


def pictures(rom, out, state, frames=9000):
    st = Path(state)
    e = boot(rom, out, 0, (0, 0))
    e.setw(G.CLOCK, 4)
    if not st.exists():
        st.write_bytes(e.serialize())
    e.unserialize(st.read_bytes())
    own, rows, shots = tuple(e.b(x) for x in G.TEAMS), [], 0
    for f in range(int(frames)):
        e.want_frame = True
        e.run(1)
        now = tuple(e.b(x) for x in G.TEAMS)
        rows.append(f"{hashlib.md5(e.frame[0]).hexdigest()[:12] if e.frame else '-'} {now} {e.b(0xFFF7)}")
        if now != own and e.b(0xFFF7) == 0 and f % 200 == 0 and shots < 12:
            e.screenshot(out / f"hl_{shots:02d}.png")
            shots += 1
    (out / "pictures.txt").write_text("\n".join(rows))
    print("written", len(rows), "highlight frames", sum(str(own) not in q for q in rows), "period", e.w(G.GSP) + 1)


def same(rom, out, state, optline, frames=20000):
    """state: a file; written if it isn't there (this ROM's play at the first faceoff), else loaded, so that two ROMs play on from one moment."""
    st = Path(state)
    e = boot(rom, out, int(optline), (0, 0))
    if not st.exists():
        st.write_bytes(e.serialize())
    e.unserialize(st.read_bytes())
    for t in (0, 1):                                        # what the option's start of game does
        for i, q in enumerate(original(e, t)[0]):
            e.setb(NLC[t] + 1 + i, q)
    rows = []
    for f in range(int(frames)):
        if f % 1800 == 0:
            lowload.breathe()
        e.run(1)
        rows.append(hashlib.md5(bytes(e.b(a) for a in range(0xB04A, 0xB74A, 3)) + bytes(e.b(a) for a in range(0xC466, 0xCDA2, 5))).hexdigest()[:10])
    (out / "hash.txt").write_text("\n".join(rows))
    print("written", len(rows), "period", e.w(G.GSP) + 1, "clock", e.w(G.CLOCK))


if __name__ == "__main__":
    lowload.gentle()
    mode, rom, out, *a = sys.argv[1:]
    globals()[{"lines": "lines_"}.get(mode, mode)](rom, Path(out), *a)
