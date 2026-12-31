"""NOSE4Web's pre-game songs and team rink colours on ROMs with more than 32 teams (Genesis NHL '94 and NHL '95, 2026-12-31): every home team in turn.

  play ROM OUT.json TEAM [TEAM ...]   for each home team, from Game Setup: the matchup screen held WAIT frames (the driver's songs every frame, the
        loudness of the second half), then on into play. NHL '94: the home team picked by the pad; colours 5 and 9 of palette line 0 in the video
        chip at the faceoff, on the side-on screen (the pause menu's: sflags bit 7) and back on the ice after it. NHL '95: the teams set in
        Game Setup's memory ($D283 / $D284: W18's menu offers 0-28 only), the songs only.
  report ORIGINAL.json BUILD.json ...  the teams grouped by what was heard and seen, the original's beside it
python gen_34_songs_colours_check.py ..."""
import json
import sys
from pathlib import Path

import numpy as np

import gen_ot_check as G
import lowload
from emu import Emu
from gen_midi_song_check import capture
from gen_pregame_song_check import Sys94, Sys95

WAIT = 1200
HOME94, SFLAGS = 0xC330, 0xC2EC


def matchup(e, s, buf, start):
    """START into the matchup screen, held WAIT frames: the songs heard in it, in order, and the second half's loudness."""
    songs = []
    start()
    for f in range(WAIT):
        if f == WAIT // 2:
            del buf[:]
        e.run(1)
        now = sorted({x for _, x, _ in s.playing(e) if x != "sfx"})
        if not songs or songs[-1][1] != now:
            songs.append((f, now))
    a = np.asarray(buf, dtype=np.float64)
    return dict(songs=songs, loud=round(float(np.sqrt(np.mean(a ** 2)))), home=e.w(s.HOME))


def colours(e):
    from gen_arena_colours_check import colours as c
    c = c(e)
    return [c["cram5"], c["cram9"], c["hor"]]


def nhl94(rom, teams, out):
    e = Emu(rom)
    s, buf = Sys94(Path(rom).read_bytes()), capture(e)
    G.to_setup(e, out.parent)
    G.press(e, "DOWN", 2)
    menu, rows = e.serialize(), []
    for t in teams:
        e.unserialize(menu)
        for _ in range(60):
            if e.w(s.OPT1) == t:
                break
            G.press(e, "RIGHT")
        r = dict(team=t, picked=e.w(s.OPT1) == t)
        e.run(40)
        r |= matchup(e, s, buf, lambda: e.run(4, hold=["START"]))
        r["play"] = G.into_play(e)
        r["faceoff"] = colours(e)
        for _ in range(6):                                  # the pause menu's side-on screen
            if e.b(SFLAGS) & 0x80 and e.b(G.SCREEN):
                break
            G.press(e, "START")
            e.run(120)
        r["side_on"] = colours(e)
        e.screenshot(out.with_name(f"{out.stem}_{t:02d}_side.png"))
        r["back"] = G.into_play(e) and colours(e)
        e.screenshot(out.with_name(f"{out.stem}_{t:02d}_play.png"))
        r["home_in_play"] = e.w(HOME94)
        rows.append(r)
        lowload.breathe()
    return rows


def nhl95(rom, teams, out):
    e = Emu(rom)
    s, buf = Sys95(), capture(e)
    e.run(1500)
    for _ in range(3):
        e.run(6, hold=["START"]), e.run(200)
    menu, rows = e.serialize(), []
    for t in teams:
        e.unserialize(menu)
        s.set_teams(e, t, 4 if t != 4 else 5)
        for b, w in (("DOWN", 24), ("UP", 60), ("START", 200)):     # to Controller Setup
            e.run(6, hold=[b]), e.run(w)
        r = dict(team=t, picked=True) | matchup(e, s, buf, lambda: e.run(6, hold=["START"]))
        e.screenshot(out.with_name(f"{out.stem}_{t:02d}_matchup.png"))
        r["play"] = False
        for _ in range(12):
            e.run(6, hold=["START"]), e.run(150)
            if s.in_play(e):
                r["play"] = True
                break
        rows.append(r)
        lowload.breathe()
    return rows


def key(r):
    return json.dumps([r["songs"][-1][1], r["loud"], r.get("faceoff"), r.get("side_on"), r.get("back"), r["play"], r["picked"], r["home"] == r["team"]])


def report(files):
    for f in files:
        rows, by = json.loads(Path(f).read_text()), {}
        for r in rows:
            by.setdefault(key(r), []).append(r)
        print(f"== {Path(f).stem}: {len(rows)} teams; last songs, loudness, colours 5 / 9 / side-on at the faceoff, side-on, back; play, picked, HomeTeam right")
        for k, v in by.items():
            print("  ", [r["team"] for r in v], k, "| songs from the matchup's start", v[0]["songs"][:5])


def main():
    if sys.argv[1] == "report":
        return report(sys.argv[2:])
    rom, out, teams = sys.argv[2], Path(sys.argv[3]), [int(x) for x in sys.argv[4:]]
    out.parent.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    rows = (nhl95 if b"'95" in Path(rom).read_bytes()[0x120:0x150] else nhl94)(rom, teams, out)
    out.write_text(json.dumps(rows))


if __name__ == "__main__":
    main()
