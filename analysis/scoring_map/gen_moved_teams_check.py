"""Teams moved to new numbers on a Genesis ROM of any size (2027-01-01, NOSE4Web's reversed 2025 Edition), against the ROM it was made from. The
moved ROM has its teams in reverse order, its first two menu choices too, so the same number of presses the other way round (LEFT for RIGHT) picks
the same teams at the same moment and everything after should be the same, frame by frame.

  tour ROM OUT HOME VISITOR [moved]   gen_34_teams_check's tour (every screen that shows the teams); HOME and VISITOR always numbered as on the
                       original; `gen_34_teams_check.py compare` puts two side by side
  game ROM OUT.json HOME VISITOR [moved]   a whole game, the computer on both sides, short periods: fed the same random numbers, every 20 frames the picture, the players on the
                       ice (roster place, working ratings, place), the songs in the sound driver and the sound heard
  goalsong ROM OUT.json HOME [HOME ...] [moved]   a goal by each home team: the songs heard after it
  games A.json B.json  the first difference of each kind
  playoff ROM OUT TEAM SEED GAMES [2|3] [moved]   New Playoffs (2 single games, 3 best of 7, the default) for TEAM, one draw (SEED), the tree and its pages photographed, GAMES games
                       played by the computer, Team 1 made to win each: the state after each, the tree after each, the save memory
  playoffs OUT_A OUT_B [same]   the two compared, team numbers turned round (`same`: as they are)
NHL94_ONE_START=1 and NHL94_CARD_LINE=11 for the 2025 Edition. python gen_moved_teams_check.py ..."""
import json
import sys
import zlib
from pathlib import Path

import gen_34_teams_check as T
import gen_ot_check as G
import gen_round2_check as R
import lowload
from emu import Emu

N = 32
MOVED = "moved" in sys.argv
turn = lambda t: N - 1 - t if MOVED else t


def pick(e, addr, team, out, name):
    key = "LEFT" if MOVED else "RIGHT"
    for _ in range(40):
        if e.w(addr) == team:
            break
        G.press(e, key)
    e.run(30)
    e.screenshot(out / f"{name}.png")
    return e.w(addr) == team


T.pick = pick


def same_numbers():
    """Every frame's random seed set from its number: both ROMs draw the same, whatever team numbers were tried before."""
    run, n = Emu.run, [0]

    def seeded(self, k=1, **kw):
        for _ in range(k):
            n[0] += 1
            self.setl(0xD066, (0x2545F491 * n[0]) & 0xFFFFFFFF or 1)
            run(self, 1, **kw)
    Emu.run = seeded


def tour(rom, out, home, visitor):
    same_numbers()
    Path(out).mkdir(parents=True, exist_ok=True)
    T.tour(rom, Path(out), turn(home), turn(visitor))


def songs_heard(e, rom):
    from gen_pregame_song_check import Sys94
    s = Sys94(Path(rom).read_bytes())
    return lambda: sorted({str(x) for _, x, _ in s.playing(e)})


def goalsong(rom, out, *homes):
    """Each home team's goal: the songs heard in the 2,400 frames after it, from the opening faceoff."""
    same_numbers()
    rows = []
    for h in map(int, homes):
        e = Emu(rom) if not rows else e
        if not rows:
            G.to_setup(e, Path(out).parent)
            menu, songs = e.serialize(), songs_heard(e, rom)
        e.unserialize(menu)
        ok = T.teams_by_pad(e, Path(out).parent, turn(h), turn(N - 1 - h))
        G.press(e, "UP", 3)
        ok.append(G.into_play(e))
        play, heard = e.serialize(), None
        for wait, y, vy in [(w, *v) for w in (30, 400, 700) for v in ((258, 6000), (-258, -6000))]:
            e.unserialize(play)
            e.run(wait)
            n = e.w(G.HMGOALS)
            r = next(k for k in range(1, 6) if e.b(0xB04A + 128 * k + 0x35) != 0xFF)
            e.setw(T.PUCK, 3), e.setw(T.PUCK + 0x14, y), e.setw(T.PUCK + 0x18, 0), e.setw(T.PUCK + 0x28, 0), e.setw(T.PUCK + 0x2A, vy)
            e.setb(T.PUCK + 0x60, 0xFF), e.setb(T.PUCK + 0x61, r), e.setw(T.PUCK + 0x5E, 0)
            e.run(60)
            if e.w(G.HMGOALS) != n:
                heard = []
                for _ in range(240):
                    e.run(10)
                    heard += [s for s in songs() if s != "sfx" and s not in heard]
                break
        rows.append(dict(team=h, ok=ok, home=e.w(R.HOMETEAM), songs=heard))
        lowload.breathe()
    Path(out).write_text(json.dumps(rows))
    print(rows, flush=True)


def frame(e):
    data, w, h, pitch = e.frame
    return bytes([w & 255]) + bytes(data)


def game(rom, out, home, visitor):
    from gen_midi_song_check import capture
    out = Path(out)
    pics = out.with_suffix("")
    pics.mkdir(parents=True, exist_ok=True)
    e = Emu(rom)
    buf, songs = capture(e), songs_heard(e, rom)
    G.to_setup(e, pics)
    ok = T.teams_by_pad(e, pics, turn(home), turn(visitor))
    G.press(e, "UP", 3)
    e.setw(R.PERLEN, 0)
    rows, f, still, last, over, ram = [], 0, 0, None, 0, None
    while f < 60000 and over < 900:
        if f % 60 == 0:
            e.setw(R.CONT1, 0), e.setw(R.CONT2, 0)
            for k in range(12):
                e.setb(R.BASE + R.SZ * k + 0x62, e.b(R.BASE + R.SZ * k + 0x62) & ~8)
            c = e.w(G.CLOCK)
            still, last = (still + 1 if c == last else 0), c
            if f % 1800 == 0:
                lowload.breathe()
        play = e.b(G.SCREEN) == 0
        ended = e.w(G.GSP) >= 3 and (e.w(G.HMGOALS) != e.w(G.AWGOALS) or e.w(G.GSP) > 3)
        over += ended
        hold = ["START"] if not ended and f > 1500 and ((not play and f % 90 < 4) or (play and still >= 8 and f % 60 < 2)) else ["START"] if f < 4 else []
        del buf[:]
        e.setl(0xD066, (0x2545F491 * (f + 1)) & 0xFFFFFFFF or 1)     # the same random numbers on both, whatever team numbers were drawn before
        e.want_frame = f % 20 == 0
        e.run(1, hold=hold)
        if f % 20 == 0:
            e.want_frame = False
            if play and ram is None and e.w(G.CLOCK) < 300:
                ram = f
                (pics / "ram.bin").write_bytes(bytes(e.b(a) for a in range(0xB000, 0x10000)))
            if f % 2400 == 0:
                from goal_frames import grab
                grab(e).save(pics / f"f{f:06d}.png")
            pic = zlib.crc32(frame(e))
            ice = zlib.crc32(bytes(e.b(R.BASE + R.SZ * k + o) for k in range(12) for o in (0, 1, 0x14, 0x15, 0x35, *range(0x66, 0x76))))
            rows.append([f, pic, ice, songs(), zlib.crc32(bytes(str(buf[:400]), "ascii")), e.w(G.GSP), e.w(G.CLOCK), e.w(G.HMGOALS), e.w(G.AWGOALS), int(play), [e.b(a) for a in G.TEAMS]])
        f += 1
    out.write_text(json.dumps(dict(rom=Path(rom).name, moved=MOVED, picked=ok, teams=[home, visitor], rows=rows)))
    print(Path(rom).name, home, visitor, "picked", ok, "frames", f, "score", e.w(G.HMGOALS), e.w(G.AWGOALS), flush=True)


def games(a, b):
    m = [(Path(x).with_suffix("") / "ram.bin").read_bytes() for x in (a, b)]
    at = [0xB000 + i for i, (p, q) in enumerate(zip(*m)) if p != q]
    a, b = (json.loads(Path(x).read_text()) for x in (a, b))
    kinds = dict(picture=1, ice=2, songs=3, sound=4, clock=6)
    x, y = a["rows"], b["rows"]
    res = []
    for k, i in kinds.items():
        d = [p[0] for p, q in zip(x, y) if p[i] != q[i]]
        live = [p[0] for p, q in zip(x, y) if p[i] != q[i] and p[9] and q[9] and p[10] == [a["teams"][0], a["teams"][1]]]
        res.append(f"{k} {len(d)}" + (f" (first {d[0]}, in this game's play {len(live)}{', first ' + str(live[0]) if live else ''})" if d else ""))
    print(a["teams"], "picked", a["picked"], b["picked"], "length", len(x), len(y), "score", x[-1][7:9], y[-1][7:9], "| differ:", "; ".join(res))
    print("   work RAM at the first play differs at", len(at), "bytes:", " ".join(f"{x:X}" for x in at[:80]))


def playoff(rom, out, team, seed, n, mode=3):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    data = Path(rom).read_bytes()
    e = Emu(rom)
    G.to_setup(e, out)
    e.run(120)
    e.setw(R.PERLEN, 0), e.setw(R.TEAM1, turn(team)), e.setw(R.TEAM2, turn((team + 1) % N))
    e.run(30)
    e.setl(0xD066, (0x2545F491 * (seed + 1) + team) & 0xFFFFFFFF or 1)
    ok = R.to_mode(e, mode)
    s = R.state(e)
    row = list(data[R.DRAWS + 16 * s["postarts"]:R.DRAWS + 16 * s["postarts"] + 16])
    print(Path(rom).name, "team", turn(team), "mode", ok, "draw", s["postarts"], "tree is the draw row", s["potree"][:16] == row, "Team 1 in its place", s["potree"][s["potreeteam"]] == turn(team), flush=True)
    (out / "state_0.json").write_text(json.dumps(s))
    menu = e.serialize()
    for k in range(4):                                       # the setup screen, then the tree and its pages
        e.screenshot(out / f"tree_setup_{k}.png")
        e.run(300)
    e.run(4, hold=["START"])
    for k in range(40):                                      # every 8 frames: blinking banners
        e.run(8)
        e.screenshot(out / f"tree_first_{k:02d}.png")
    for k, key in enumerate(("LEFT", "RIGHT", "RIGHT", "RIGHT")):
        e.run(4, hold=[key])
        for i in range(8):
            e.run(25)
            e.screenshot(out / f"tree_page_{k}{key[0]}_{i}.png")
    e.unserialize(menu)
    R.play_games(e, out, data, turn(team), True, "po", limit=n)
    for k in range(30):
        e.run(4, hold=["START"] if k % 3 == 2 else [])
        e.run(120)
        e.screenshot(out / f"after_{k:02d}.png")


def playoffs(a, b):
    same = "same" in sys.argv
    a, b, t = Path(a), Path(b), (lambda v: v if same else N - 1 - v if v < N else v)
    bad = []
    files = sorted(a.glob("state_*.json"), key=lambda p: int(p.stem[6:]))
    for p in files:
        x, y = json.loads(p.read_text()), json.loads((b / p.name).read_text()) if (b / p.name).exists() else {}
        for k in x:
            want = [t(v) for v in x[k]] if k == "potree" else t(x[k]) if k in ("team1", "team2") else x[k]
            if k == "series" and y:
                continue
            if want != y.get(k):
                bad.append((p.stem, k, x[k], y.get(k)))
    print(a.name, b.name, len(files), "states;", bad[:6] or "all the same")
    T.compare(a, b, a.parent / f"cmp_{a.name}_{b.name}")


def main():
    m, a = sys.argv[1], [x for x in sys.argv[2:] if x not in ("moved", "same")]
    lowload.gentle()
    if m in ("tour", "game"):
        {"tour": tour, "game": game}[m](a[0], a[1], int(a[2]), int(a[3]))
    elif m == "goalsong":
        goalsong(*a)
    elif m == "playoff":
        playoff(a[0], a[1], int(a[2]), *map(int, a[3:]))
    else:
        {"games": games, "playoffs": playoffs}[m](a[0], a[1])


if __name__ == "__main__":
    main()
