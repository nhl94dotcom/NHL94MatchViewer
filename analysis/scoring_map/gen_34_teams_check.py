"""NOSE4Web's builds of slapshot67's 34-team NHL '94 Genesis ROMs (2026-12-29), or any ROM with more teams than 28.

  tour ROM OUT HOME VISITOR   the two teams picked by the pad at Game Setup, then every screen that shows them, a picture each: the setup and its
                       cards, the matchup pages, the opening faceoff, every line of the pause menu, all 54 Player Cards, a goal by each side, the
                       period break, the game's end and the Stars of the Game; the players on the ice against the ROM's roster (log.json)
  compare OUT_A OUT_B DIR   the pictures of two tours side by side where they differ (DIR/*.png) and the counts
  save ROM OUT HOME VISITOR   User Records on, a name entered, two games played (cut short), the power off and on: the save memory after each:
                       which bytes changed, and whose they are in the original's layout (28 teams of 26 player records of 4 bytes, 28 crowd
                       records of 16, 8 user records of 16, the name log); the Record Holders and Player Cards pages after it
  tables ROM           the game's tables by team, read as the game reads them: what is there for the teams past 28
python gen_34_teams_check.py ..."""
import json
import os
import struct
import sys
from pathlib import Path

import gen_ot_check as G
import gen_playoff_totals_check as P
import gen_round2_check as R
import lowload
from emu import Emu
from gen_team_play_check import genesis, pick

ITEM, MATCHUP, USER, GMODE = 0xCF20, 0xD598, 0xD054, 0xC2EA
CARDS = int(os.environ.get("NHL94_CARD_LINE", 12))                    # the pause menu's Player Cards line: 11 in the 2025 Edition
PUCK, SIDE = 0xB04A + 14 * 0x80, (0xC6CE, 0xCA32)
PLAYER_RECORDS, CROWD, USERS, NAMES, LINES = 0, 0xB60, 0xD20, 0xDA0, 0x1EF6
RECORD_TABLE = 0xF9CA4                       # PlayerRecordOffsets: a word a team


def press(e, b, wait=26):
    e.run(4, hold=[b])
    e.run(wait)


def teams_by_pad(e, out, home, visitor):
    press(e, "DOWN")
    press(e, "DOWN")
    ok = [pick(e, R.TEAM1, home, out, "setup_home")]
    press(e, "DOWN")
    return ok + [pick(e, R.TEAM2, visitor, out, "setup_visitor")]


def start(rom, out, home, visitor):
    e = Emu(rom)
    G.to_setup(e, out)
    return e, teams_by_pad(e, out, home, visitor)


def paused(e):
    for _ in range(8):
        if e.b(G.SCREEN) == 80:
            return True
        press(e, "START", 120)
    return e.b(G.SCREEN) == 80


def to_item(e, it):
    for b in ("DOWN", "UP"):
        for _ in range(18):
            if e.w(ITEM) == it:
                return True
            press(e, b, 16)
    return e.w(ITEM) == it


def tour(rom, out, home, visitor):
    e, ok = start(rom, out, home, visitor)
    log = dict(rom=Path(rom).name, picked=ok, problems=[])
    for k in range(4):
        e.run(300)
        e.screenshot(out / f"setup_card_{k}.png")
    for _ in range(3):
        press(e, "UP")
    e.setw(R.PERLEN, 0)
    press(e, "START", 60)
    seen, last = [], None
    for f in range(400):
        m = e.w(MATCHUP)
        if m != last and m < 7:
            last = m
            e.run(150)
            e.screenshot(out / f"matchup_{m}.png")
            seen.append(m)
        e.run(15)
        if len(set(seen)) == 7 or e.b(G.SCREEN) == 0 and G.ours(e):
            break
    log["matchup_pages"] = seen
    if not G.into_play(e):
        raise SystemExit("never reached play")
    e.screenshot(out / "play.png")
    log["teams"] = [e.w(R.HOMETEAM), e.w(R.VISTEAM), e.b(0xC6F7), e.b(0xCA5B)]
    if log["teams"] != [home, visitor] * 2:
        log["problems"].append("the teams on the ice are not the ones picked")
    teams = genesis.read_teams(Path(rom))
    log["on_ice"] = [[teams[t]["players"][e.b(0xB04A + 128 * k + 0x66)]["name"] for k in range(6 * s, 6 * s + 6) if e.b(0xB04A + 128 * k + 0x35) != 0xFF]
                     for s, t in enumerate((home, visitor))]
    log["weights"] = [[e.b(0xB04A + 128 * k + 0x67) for k in range(6 * s, 6 * s + 6)] for s in (0, 1)]
    play = e.serialize()
    if not paused(e):
        log["problems"].append("no pause menu")
    e.screenshot(out / "pause.png")
    base, items = e.serialize(), []
    for _ in range(18):
        if e.w(ITEM) in items:
            break
        items.append(e.w(ITEM))
        press(e, "DOWN", 16)
    log["items"] = items
    for it in items:
        e.unserialize(base)
        e.run(2)
        if not to_item(e, it):
            log["problems"].append(f"pause line {it} not reached")
            continue
        press(e, "C", 260)
        e.screenshot(out / f"item_{it:02d}.png")
        press(e, "A" if it != CARDS else "RIGHT", 120)
        e.screenshot(out / f"item_{it:02d}_a.png")
        if it == CARDS:                                             # Player Cards: every card of both teams
            press(e, "LEFT", 90)
            for side in range(2):
                for i in range(27):
                    e.screenshot(out / f"card_{side}_{i:02d}.png")
                    press(e, "RIGHT", 70)
                press(e, "A", 120)
        press(e, "START", 200)
        lowload.breathe()
    for side in (0, 1):                                      # a goal each: the box, the names, the lamp
        for wait, y, vy in [(w, *v) for w in (30, 400, 700, 1000) for v in ((258, 6000), (-258, -6000))]:      # the goalie may be in the way
            e.unserialize(play)
            e.run(wait)
            before = e.w((G.HMGOALS, G.AWGOALS)[side])
            r = next((k for k in range(6 * side + 1, 6 * side + 6) if e.b(0xB04A + 128 * k + 0x35) != 0xFF))
            e.setw(PUCK, 3), e.setw(PUCK + 0x14, y), e.setw(PUCK + 0x18, 0), e.setw(PUCK + 0x28, 0), e.setw(PUCK + 0x2A, vy)
            e.setb(PUCK + 0x60, 0xFF), e.setb(PUCK + 0x61, r), e.setw(PUCK + 0x5E, 0)
            e.run(60)
            if e.w((G.HMGOALS, G.AWGOALS)[side]) != before:
                for k in range(8):
                    e.run(60)
                    e.screenshot(out / f"goal_{side}_{k}.png")
                break
        else:
            log["problems"].append(f"no goal could be forced for side {side}")
    lowload.breathe()
    e.unserialize(play)                                      # the period break
    e.setw(G.CLOCK, 2)
    for k in range(24):
        e.run(60)
        e.screenshot(out / f"break_{k:02d}.png")
    e.unserialize(play)                                      # the game's end, no presses
    e.setw(G.GSP, 2), e.setw(G.CLOCK, 3), e.setw(G.HMGOALS, 3), e.setw(G.AWGOALS, 1)
    for s in (0, 1):                                         # something for the stars: goals for some of each team's skaters
        for i, n in ((3, 2), (4, 1)) if s == 0 else ((5, 1),):
            e.setb(SIDE[s] + 0xB4 + i, n)
    end, stars = None, 0
    for k in range(75):                                      # a picture a second from the last seconds on: the horn, the stars, the menu
        e.run(59)
        end = k if end is None and e.w(G.GSP) == 4 else end
        stars += bool(e.w(GMODE) & 0x8000)
        e.screenshot(out / f"end_{k:02d}.png")
    log["ended"], log["stars_shown"] = end, stars
    if end is None:
        log["problems"].append("the game did not end")
    for k in range(6):
        press(e, "START", 200)
        e.screenshot(out / f"after_{k}.png")
    if not stars:
        log["problems"].append("the Stars of the Game never came")
    (out / "log.json").write_text(json.dumps(log, indent=1))
    print(json.dumps(log))


def compare(a, b, out):
    from PIL import Image, ImageChops

    def diff(p, q):
        x, y = (Image.open(z).convert("RGB") for z in (p, q))
        if x.size != y.size:
            return x.width * x.height, "other width"
        d = ImageChops.difference(x, y).convert("L").point(lambda v: 255 if v else 0)
        return d.histogram()[255], d.getbbox()

    a, b, out, rows = Path(a), Path(b), Path(out), []
    out.mkdir(parents=True, exist_ok=True)
    names = sorted({p.name for p in a.glob("*.png")} | {p.name for p in b.glob("*.png")})
    for n in names:
        if not (a / n).exists() or not (b / n).exists():
            rows.append((n[:-4], "only in " + ("the first" if (a / n).exists() else "the second")))
            continue
        k, box = diff(a / n, b / n)
        if k:
            rows.append((n[:-4], k, box))
            x, y = Image.open(a / n).convert("RGB"), Image.open(b / n).convert("RGB")
            s = Image.new("RGB", (x.width + y.width + 8, max(x.height, y.height)), "white")
            s.paste(x, (0, 0)), s.paste(y, (x.width + 8, 0))
            s.save(out / n)
    print(f"{a} | {b}: {len(names)} pictures, {len(names) - len(rows)} the same;", "; ".join(" ".join(map(str, r)) for r in rows))


def owner(i):
    """Whose byte of the save memory this is in the original's layout."""
    if i < CROWD:
        return f"player records of team {i // 104}"
    if i < USERS:
        return f"crowd record of team {(i - CROWD) // 16}"
    if i < NAMES:
        return f"user record {(i - USERS) // 16}"
    if i < NAMES + 0x80:
        return "name log"
    if LINES <= i < LINES + 0x100:
        return "lines and playoff"
    return "checksum" if i >= 0x1FFE else f"other (${i & ~0xFF:X})"


def changed(a, b):
    out = {}
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            out.setdefault(owner(i), []).append(i)
    return {k: len(v) for k, v in out.items()}


def save(rom, out, home, visitor):
    e = Emu(rom)
    G.to_setup(e, out)
    s, log = [P.save(e)], dict(rom=Path(rom).name, teams=[home, visitor], good=[P.good(P.save(e))])

    def setup():
        teams_by_pad(e, out, home, visitor)
        e.setw(R.PERLEN, 0), e.setw(USER, 0)
        e.run(30)

    setup()
    press(e, "START", 200)
    e.screenshot(out / "names.png")
    for b, w in (("B", 60), ("RIGHT", 40), ("C", 40), ("RIGHT", 40), ("C", 40), ("START", 120)):
        press(e, b, w)
    for g in (1, 2):
        if g == 2:
            e.lib.retro_reset()
            G.to_setup(e, out)
            s.append(P.save(e))
            log["kept through the power off"] = s[-1] == s[-2]
            setup()
        if not G.into_play(e):
            raise SystemExit("never reached play")
        if [e.w(R.HOMETEAM), e.w(R.VISTEAM)] != [home, visitor]:
            raise SystemExit("other teams on the ice")
        s.append(P.save(e))
        e.setw(G.GSP, 2), e.setw(G.CLOCK, 3), e.setw(G.HMGOALS, 3 + g), e.setw(G.AWGOALS, 1)
        for i in range(26):                                      # a goal count of its own for every place on both teams, and assists
            e.setb(SIDE[0] + 0xB4 + i, 1 + i % 5 + g), e.setb(SIDE[1] + 0xB4 + i, 1 + i % 4 + g)
        for f in range(9000):
            e.run(1)
            if e.w(G.GSP) == 4:
                break
        s0 = P.save(e)
        P.settle(e, s0)
        for _ in range(8):
            press(e, "START", 150)
        s.append(P.save(e))
        log[f"game {g}"] = changed(s[-2], s[-1])
        log["good"].append(P.good(s[-1]))
    log["users"] = [list(s[-1][USERS + 16 * k:USERS + 16 * k + 16]) for k in range(8)]
    e.lib.retro_reset()
    G.to_setup(e, out)
    log["kept at the end"] = P.save(e) == s[-1]
    setup()
    e.setw(USER, 1)
    G.into_play(e)
    paused(e)
    base = e.serialize()
    for it, name in ((CARDS, "cards"), (13, "records"), (11, "line11"), (14, "line14")):
        e.unserialize(base)
        e.run(2)
        if to_item(e, it):
            press(e, "C", 260)
            for k in range(4):
                e.screenshot(out / f"{name}_{k}.png")
                press(e, "RIGHT", 90)
    for k, x in enumerate(s):
        (out / f"save_{k}.bin").write_bytes(x)
    (out / "log.json").write_text(json.dumps(log, indent=1))
    print(json.dumps(log))


def tables(rom):
    d = Path(rom).read_bytes()
    w = lambda a: struct.unpack(">H", d[a:a + 2])[0]
    for t in range(28, 34):
        v = (w(RECORD_TABLE + 2 * t) * 4) & 0xFFFF
        v -= (v & 0x8000) << 1
        print(f"team {t}: player records at save byte {v:#x}", f"({owner(v)})" if 0 <= v < 0x2000 else "(outside the save memory)",
              f"| crowd record at {CROWD + 16 * t:#x} ({owner(CROWD + 16 * t)})")


def main():
    mode, a = sys.argv[1], sys.argv[2:]
    if mode == "compare":
        return compare(*a)
    if mode == "tables":
        return tables(a[0])
    out = Path(a[1])
    out.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    {"tour": tour, "save": save}[mode](a[0], out, int(a[2]), int(a[3]))


if __name__ == "__main__":
    main()
