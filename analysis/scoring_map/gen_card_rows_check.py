"""PIM and Checks on a skater's Player Card, and the team card's line title (NOSE4Web's Genesis builds of 2026-12-02: the last
printsmall of PrintGoalsAssists, $FAD78, goes to code that adds rows $16 and $17; PIM from the team struct's +$102, Checks +$11C; on a
bodychecks build, where +$102 holds the checks given, Checks from there only; "Starting Line" $FA97A -> "Checking Line").

  ROM OUT [GAMES]   from power-on (a saved state leaves out the save memory, and the cards then crash, in the original too): teams 0 and 1,
                    penalties on, computer against computer. Every rise of a player's checks is compared with a count of our own (the
                    team's checks, +$10, and who is mid-check), penalty minutes with the penalty summary's entries. Then the game is
                    paused and every card of both teams opened by the pad (A the other team, RIGHT the next card), with the counts as they
                    are and twice with others put in the struct; card_SET_TEAM_N.png and seen.json {card: player shown, his counts}

  read OUT ...      the digits on every card against the struct: one number, one picture, in both rows and on every build; nothing on
                    the goalies' and team cards

python gen_card_rows_check.py ROM OUT [SECONDS] | read OUT ..."""
import json
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image

import gen_ot_check as G
import gen_round2_check as R
import lowload
from emu import Emu
from goal_frames import grab

ITEM, TEAM = 0xCF20, (0xC6CE, 0xCA32)
STATS = 5                    # Player Stats in the pause menu
INDEX, VIS, PLAYER = 0xD4F4, 0xD4F6, 0xD52E
PIM, CHK, TMCHK = 0x102, 0x11C, 0x10
PENS, OPTPEN, OPTLINE = 0xC5DC, 0xD056, 0xD058


def pic(e):
    e.want_frame = True
    e.run(1)
    e.want_frame = False
    return np.asarray(grab(e).convert("RGB")).copy()


def press(e, b, wait=70):
    e.run(4, hold=[b])
    e.run(wait)


def counts(e):
    return [[[e.b(t + a + p) for p in range(26)] for a in (PIM, CHK)] for t in TEAM]


def read(dirs):
    numbers, n, bad, kinds = {}, 0, [], {}
    for d in map(Path, dirs):
        seen = json.loads((d / "seen.json").read_text())
        white = {c["file"]: np.asarray(Image.open(d / (c["file"] + ".png")).convert("RGB")).astype(int).min(axis=2) > 200 for c in seen}
        goalie = white[next(c["file"] for c in seen if c["index"] == 1)][160:168, 168:216]        # "Saves": each list starts with a goalie
        for c in seen:
            h = white[c["file"]]
            kind = "team" if not h[160:168, 168:216].any() else "goalie" if np.array_equal(h[160:168, 168:216], goalie) else "skater"
            kinds[(d.name, kind)] = kinds.get((d.name, kind), 0) + 1
            rows = [h[y:y + 8, 232:256] for y in (176, 184)]
            words = [h[y:y + 8, 166:232] for y in (176, 184)]
            if kind != "skater":
                if any(r.any() for r in rows + words):
                    bad.append((d.name, c["file"], kind, "something in the new rows"))
                continue
            want = [c["pim"], c["chk"]] if words[1].any() else [c["pim"]]   # the bodychecks build: checks given at +$102, one row
            for r, v in zip(rows, want):
                n += 1
                if numbers.setdefault(np.packbits(r).tobytes(), v) != v:
                    bad.append((d.name, c["file"], v, "read as", numbers[np.packbits(r).tobytes()]))
    vals = sorted(numbers.values())
    print(kinds)
    print(f"{n} numbers read, {len(numbers)} different pictures for {len(set(vals))} different values: {vals}")
    print("PROBLEMS", len(bad), bad[:10])


def main():
    if sys.argv[1] == "read":
        return read(sys.argv[2:])
    rom, out, secs = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 900
    out.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    e = Emu(rom)
    G.to_setup(e, out)
    e.run(60)
    e.setw(R.TEAM1, 0)
    e.setw(R.TEAM2, 1)
    R.to_mode(e, 4)
    for _ in range(5):
        if e.w(G.PLAYMODE) == 0:
            break
        R.press(e, "RIGHT")
    e.setw(OPTPEN, 2)
    e.setw(OPTLINE, 1)
    e.setw(G.PERLEN, 1)
    assert G.into_play(e)
    played, f, last = 0, 0, e.w(G.CLOCK)
    log = []
    was, team = counts(e), [e.w(t + TMCHK) for t in TEAM]
    while played < secs and f < 60 * 60 * 30:
        if f % 60 == 0:
            e.setw(R.CONT1, 0)
            e.setw(R.CONT2, 0)
            for k in range(12):
                e.setb(R.BASE + R.SZ * k + 0x62, e.b(R.BASE + R.SZ * k + 0x62) & ~8)
        e.run(1, hold=["START"] if e.b(G.SCREEN) and f % 300 < 4 else [])
        f += 1
        if f % 3600 == 0:
            lowload.breathe()
        if e.b(G.SCREEN) == 0 and G.ours(e):
            now, tn = counts(e), [e.w(t + TMCHK) for t in TEAM]
            if now != was or tn != team:
                for t in range(2):
                    for a, name in enumerate(("+102", "+11C")):
                        for p in range(26):
                            d = now[t][a][p] - was[t][a][p]
                            if d:
                                anim = [e.w(R.BASE + R.SZ * k + 0x58) for k in range(6 * t, 6 * t + 6) if e.b(R.BASE + R.SZ * k + 0x66) == p]
                                log.append((name, t, p, d, tn[t] - team[t], anim))
                was, team = now, tn
            c = e.w(G.CLOCK)
            if 0 < last - c < 5:
                played += last - c
            last = c
    pens = e.w(PENS)
    print("played", played, "game seconds; penalties", pens // 4, "team checks", team, flush=True)
    for t in range(2):
        print("team", t, "+102 sum", sum(was[t][0]), "+11C sum", sum(was[t][1]), "team checks", team[t])
    for name in ("+102", "+11C"):
        w = [x for x in log if x[0] == name]
        print(name, "rises", len(w), "by", sorted({x[3] for x in w}), "with the team's checks at the same frame", sum(x[4] > 0 for x in w),
              "animations", {hex(a): sum(a in x[5] for x in w) for x in w for a in x[5]})
    print("penalty summary:", [(e.w(PENS + 2 + i), e.b(PENS + 4 + i), e.b(PENS + 5 + i)) for i in range(0, min(pens, 240), 4)])
    for _ in range(200):                                              # paused in live play
        if e.b(G.SCREEN) == 0 and e.w(G.CLOCK) > 20:
            break
        e.run(60, hold=[])
        e.run(4, hold=["START"])
    e.setw(R.CONT1, 1)
    e.run(30)
    for _ in range(6):
        if e.b(G.SCREEN) == 80:
            break
        e.run(4, hold=["START"])
        e.run(120)
    print("paused: screen", e.b(G.SCREEN), flush=True)
    base, seen = e.serialize(), []
    for k in range(3):
        e.unserialize(base)
        e.run(5)
        random.seed(k)
        if k:
            for t in TEAM:
                for p in range(26):
                    e.setb(t + PIM + p, random.choice([0, 2, 4, 7, 10, 15, 29, 36, 48, 99]))
                    e.setb(t + CHK + p, random.choice([0, 1, 3, 5, 8, 12, 20, 31, 46, 57, 99]))
        for _ in range(20):
            press(e, "DOWN", 20)
        for _ in range(20):
            if e.w(ITEM) == 12:
                break
            press(e, "UP", 20)
        press(e, "C", 260)
        c = counts(e)
        for side in range(2):
            for i in range(27):
                Image.fromarray(pic(e)).save(out / f"card_{k}_{side}_{i:02d}.png")
                v, pl, ix = e.w(VIS), e.w(PLAYER), e.w(INDEX)
                seen.append(dict(file=f"card_{k}_{side}_{i:02d}", vis=v, player=pl, index=ix, pim=c[v][0][pl % 26], chk=c[v][1][pl % 26]))
                press(e, "RIGHT")
            press(e, "A", 120)
        for _ in range(30):                                           # back from the first skater to a goalie
            if e.w(INDEX) == 3:
                break
            press(e, "RIGHT")
        for i in range(4):
            Image.fromarray(pic(e)).save(out / f"back_{k}_{i}.png")
            press(e, "LEFT")
        e.run(4, hold=["START"])
        e.run(200)
        for _ in range(20):
            press(e, "UP", 20)
        for _ in range(20):
            if e.w(ITEM) == STATS:
                break
            press(e, "DOWN", 20)
        press(e, "C", 260)
        for i in range(6):
            Image.fromarray(pic(e)).save(out / f"stats_{k}_{i}.png")
            press(e, "RIGHT", 120)
        print("set", k, [(s["vis"], s["index"], s["player"], s["pim"], s["chk"]) for s in seen[-54:][:5]], flush=True)
    (out / "seen.json").write_text(json.dumps(seen))


if __name__ == "__main__":
    main()
