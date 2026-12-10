"""NOSE4Web's Genesis Fights page in Player Stats (2026-12-10: fights_base.bin, fights_page.bin,
fights_page_all_pages.bin, retail NHL '94 with fighting on). The page counts each player's fighting majors in the
Penalty Summary ($C5DC: a word of bytes used, then 4 bytes a penalty: period << 14 | seconds, team $80 | rule code,
roster index) when it is shown: Fighting ($26) and Fighting * ($28, the winner's); nothing else.

  play ROM OUT [SECONDS] [PLAYMODE]   gen_toi_page_check's paused computer game (PLAYMODE 2: playoffs)
  pages ROM OUT STATE [--case=NAME]   from STATE: the Penalty Summary as played, or replaced by a CASE (below); then
                                      Player Stats (pause item 5, C): every page RIGHT (a screenshot each), A (the
                                      other team), back LEFT through the pages (a screenshot each); the summary written
                                      is listed in OUT/summary.json
  resume ROM OUT STATE [SECONDS]      from a state stopped at the pre-game menu: C, played on, paused
  speed ROM OUT STATE PAGES           the summary filled to 59 entries (the case's entries, then Roughing to the end);
                                      Player Stats, RIGHT PAGES times, then each further RIGHT timed: the frames from
                                      the press until the screen stops changing (30 frames alike), and the same with an
                                      empty summary

Cases: "mix" (fights for both teams, a player with 3, one with 2 draws, one winner, an instigator with his fight, and
penalties that must not count: Roughing $12 / $1A, Instigator $2A alone, Misconduct $0A, Game Misconduct $14, a
penalty-shot code $2E) and "goalie" (mix plus a fight for each team's roster place 0, the starting goalie).

python gen_fights_page_check.py play|pages|speed ..."""
import hashlib
import json
import sys
from pathlib import Path

import gen_ot_check as G
import gen_toi_page_check as T
import lowload
from emu import Emu

ITEM, PENSUM = 0xCF20, 0xC5DC
FIGHT, FIGHT_W, INSTIG, ROUGH, ROUGH2, MISC, GMISC, PSHOT = 0x26, 0x28, 0x2A, 0x12, 0x1A, 0x0A, 0x14, 0x2E

# (team 0 Home / 1 Away, rule code, roster index); the expected FGT follows from the codes
MIX = [
    (0, FIGHT, 5), (1, FIGHT, 9),            # a draw: both Fighting
    (0, FIGHT_W, 5), (1, FIGHT, 10),         # Home 5 wins
    (0, ROUGH, 5),                           # not a fight
    (1, INSTIG, 12), (1, FIGHT, 12), (0, FIGHT_W, 7),   # an instigator and his fight
    (0, FIGHT, 5), (1, FIGHT_W, 9),          # Home 5's third, Away 9's second (a win)
    (0, MISC, 8), (0, INSTIG, 8),            # Home 8: no fight
    (1, ROUGH2, 11), (1, MISC, 11), (1, GMISC, 11), (1, PSHOT, 11),   # Away 11: no fight
    (0, ROUGH, 3), (1, ROUGH, 3),
]
CASES = {"mix": MIX, "goalie": MIX + [(0, FIGHT, 0), (1, FIGHT, 0)]}


def expected(entries):
    out = {}
    for t, c, i in entries:
        out.setdefault(f"{'home' if t == 0 else 'away'} {i}", 0)
        out[f"{'home' if t == 0 else 'away'} {i}"] += c in (FIGHT, FIGHT_W)
    return out


def read_summary(e):
    n = min(e.w(PENSUM) // 4, 60)
    rows = []
    for k in range(n):
        a = PENSUM + 2 + 4 * k
        c = e.b(a + 2)
        rows.append(dict(time=e.w(a), team=c >> 7, code=c & 0x7F, idx=e.b(a + 3)))
    return rows


def write_summary(e, entries):
    for k, (t, c, i) in enumerate(entries):
        a = PENSUM + 2 + 4 * k
        period, secs = 1, 20 + 10 * k
        e.setw(a, (period << 14) | secs)
        e.setb(a + 2, (0x80 if t else 0) | c)
        e.setb(a + 3, i)
    e.setw(PENSUM, 4 * len(entries))


def to_item(e, n):
    for _ in range(30):
        if e.w(ITEM) == n:
            return True
        G.press(e, "DOWN")
    return False


def pages(rom, out, state, case=None):
    out.mkdir(parents=True, exist_ok=True)
    e = Emu(rom)
    e.unserialize(Path(state).read_bytes())
    if case:
        write_summary(e, CASES[case])
    rows = read_summary(e)
    (out / "summary.json").write_text(json.dumps(dict(case=case, rows=rows,
                                                      expected=expected([(r["team"], r["code"], r["idx"]) for r in rows])), indent=1))
    e.screenshot(out / "paused.png")
    if not to_item(e, 5):
        raise SystemExit("no Player Stats item")
    G.press(e, "C")
    e.run(240)
    e.screenshot(out / "p00.png")
    for k in range(1, 12):
        G.press(e, "RIGHT")
        e.run(90)
        e.screenshot(out / f"p{k:02d}.png")
    G.press(e, "A")
    e.run(120)
    e.screenshot(out / "q00_other.png")
    for k in range(1, 12):
        G.press(e, "LEFT")
        e.run(90)
        e.screenshot(out / f"q{k:02d}_other.png")
    print("pages", out, len(rows), "entries", flush=True)


def settle(e, limit=600, press=None):
    """Frames from the press (`press` held its first 4 frames) until the screen stops changing for 30 frames in a row
    (the count to the last change)."""
    last, same, f, changed = None, 0, 0, 0
    e.want_frame = True
    e.run(1)
    last = hashlib.md5(e.frame[0]).digest()
    while f < limit:
        e.want_frame = True
        e.run(1, hold=[press] if press and f < 4 else [])
        e.want_frame = False
        f += 1
        h = hashlib.md5(e.frame[0]).digest()
        if h == last:
            same += 1
            if same >= 30:
                return changed
        else:
            same, changed, last = 0, f, h
    return None


def speed(rom, out, state, n_pages):
    out.mkdir(parents=True, exist_ok=True)
    res = {}
    for label, entries in (("full", (MIX + [(k % 2, ROUGH, 3 + k % 15) for k in range(59)])[:59]), ("empty", [])):
        e = Emu(rom)
        e.unserialize(Path(state).read_bytes())
        write_summary(e, entries)
        if not to_item(e, 5):
            raise SystemExit("no Player Stats item")
        G.press(e, "C")
        e.run(240)
        times = []
        for k in range(1, 12):
            times.append(settle(e, press="RIGHT"))
            e.screenshot(out / f"{label}_p{k:02d}.png")
        res[label] = times
        print(label, "frames to settle after each RIGHT (page 1, 2 ...):", times, flush=True)
    (out / "speed.json").write_text(json.dumps(res))


def resume(rom, out, state, seconds):
    """gen_toi_page_check's play sometimes stops at the pre-game menu ("Start Game"): from that state, C starts the
    game; played on as the computer's for SECONDS of game clock, then paused at live play (OUT/paused.state)."""
    e = Emu(rom)
    e.unserialize(Path(state).read_bytes())
    G.press(e, "C")
    frame = 0
    while e.w(T.CLOCK) == 300 and frame < 60 * 120:
        T.computer_only(e)
        e.run(4, hold=["C"] if frame % 120 == 0 else [])
        frame += 4
    start = e.w(T.CLOCK)
    while start - e.w(T.CLOCK) < seconds and frame < 60 * 60 * 20:
        if frame % 60 == 0:
            T.computer_only(e)
        e.run(4)
        frame += 4
    for _ in range(600):
        if e.b(T.SCREEN) == 0:
            break
        e.run(4)
    e.run(4, hold=["START"])
    e.run(60)
    out.mkdir(parents=True, exist_ok=True)
    (out / "paused.state").write_bytes(e.serialize())
    e.screenshot(out / "paused.png")
    print("clock", e.w(T.CLOCK), "period", e.w(T.GSP), flush=True)


def main():
    lowload.gentle()
    cmd, rom, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    if cmd == "play":
        out.mkdir(parents=True, exist_ok=True)
        T.play(rom, out, int(sys.argv[4]) if len(sys.argv) > 4 else 500, int(sys.argv[5]) if len(sys.argv) > 5 else 0)
    elif cmd == "pages":
        case = next((a.split("=", 1)[1] for a in sys.argv[5:] if a.startswith("--case=")), None)
        pages(rom, out, sys.argv[4], case)
    elif cmd == "resume":
        resume(rom, out, sys.argv[4], int(sys.argv[5]) if len(sys.argv) > 5 else 500)
    elif cmd == "speed":
        speed(rom, out, sys.argv[4], int(sys.argv[5]))


if __name__ == "__main__":
    main()
