"""How much time the Genesis game's loop takes, and whether a build made faster still plays the same (2026-12-24, the
user: make the game run more efficiently without changing how it plays). For pairs of ROMs built from the Genesis
disassembly with its perfprobe mod, one with the change tried and one without (the same addresses otherwise): `node
tools/build.js --mods perfprobe` and `--mods perfprobe,speed`. The probe leaves each game loop's start, end of logic
and finish (Vcount and the beam's line) at $FFE532.

time ROM OUT.jsonl GAME: one computer game (cvc_record's settings, matchup and seed): for each loop in play the frames
  it took (1, or more when late), the logic's and the vertical blank code's raster lines, and what was going on.
  (short after GAME: the loops' totals only, for many games)
compare FOLDER ROM_A ROM_B: the short files of the same games on two ROMs: every team stat a game, paired.
report FILE ...: late loops, spare time and what goes with late loops, by ROM.
hv ROM OUT_ROM: a copy whose game code reads OldVcount (still for a whole loop) where it read the beam's position or
  Vcount for its dice, so that code that is only faster must play exactly the same, and which logs every skater and
  the puck (place, speed, picture, animation) at each loop's end in a ring at $FFE700.
states ROM OUT.pkl GAME: (hv copies) a game on ROM; every 600 frames of play the state kept, and every loop's log.
same ROM IN.pkl: the other ROM from each of those states, the same 600 frames: the first loop that differs, and
  whether the two had taken a different number of frames by then (one late, the other not)."""
import json
import pickle
import sys
import zlib
from collections import Counter, defaultdict
from pathlib import Path

import gen_ot_check as G
import lowload
from cvc_record import teams_for
from emu import Emu

PROBE = 0xDEF2 + 0x640
VCOUNT, SCREEN, GMODE, GSP = None, 0xFFF7, 0xC2EA, 0xC466
WINDOW = 600
STATS = dict(goals=0xC, shots=0, power_plays=4, power_play_goals=2, penalties=6, penalty_minutes=8, zone_time=0xA,
             faceoffs=0xE, checks=0x10, passes=0x12, passes_completed=0x14, breakaways=0x358, breakaway_goals=0x35A,
             one_timers=0x35C, one_timer_goals=0x35E, penalty_shots=0x360)      # the team stat blocks


def line(hv):
    v = hv >> 8                                     # the V counter runs 0-$EA, then $E5-$FF: 262 lines a frame
    return v if v <= 0xEA else v - 0xE5 + 235


def at(vcount, hv):
    """A moment in raster lines: Vcount goes up at the end of the vertical blank code, which begins at line 224, so
    the lines are counted from 224 (the loop's own code never runs between that and the count)."""
    return vcount * 262 + (line(hv) - 224) % 262


def start(rom, game, folder):
    folder.mkdir(parents=True, exist_ok=True)
    e = Emu(rom)
    e.run(600)
    for _ in range(3):                              # the modded builds' boot pages
        e.run(4, hold=["START"])
        e.run(150)
    G.to_setup(e, folder)
    h, a = teams_for(game)
    for addr, v in ((0xC330, h), (0xC332, a), (0xD050, 0), (0xD056, 2), (0xD058, 1)):
        e.setw(addr, v)
    assert G.into_play(e), "never got into play"
    e.setl(0xD066, (0x2545F491 * (game + 1)) & 0xFFFFFFFF or 1)
    return e


def frames(e):
    """The game run on to its end, a frame at a time: yields the frame number."""
    f, still, last = 0, 0, None
    while f < 60 * 60 * 60 and e.w(GSP) < 4:
        if f % 60 == 0:
            e.setw(0xC328, 0)
            e.setw(0xC32A, 0)
            for k in range(12):
                a = 0xB04A + 0x80 * k + 0x62
                e.setb(a, e.b(a) & ~8)
            c = e.w(0xC468)
            still, last = (still + 1 if c == last else 0), c
        e.run(1, hold=["START"] if still >= 8 and f % 60 < 4 else [])
        f += 1
        if f % WINDOW == 0:
            lowload.breathe()
        yield f


def scene(e):
    """What is going on: the puck's distance from the nearer net, skaters within 40 of the puck, loose or carried."""
    px, py = e.sw(0xB04A + 0x80 * 14), e.sw(0xB04A + 0x80 * 14 + 0x14)
    near = sum(abs(e.sw(r) - px) < 40 and abs(e.sw(r + 0x14) - py) < 40 for r in range(0xB04A, 0xB04A + 0x600, 0x80)
               if e.b(r + 0x35) != 0xFF)
    return round(264 - abs(py)), near, int(e.w(0xB7AA) < 12)


def time(rom, out, game, keep=""):
    lowload.gentle()
    e = start(rom, game, Path(out).parent / "setup" / Path(out).stem)
    loops, n0, old = [], e.w(PROBE + 6), [0] * 14
    vs0 = end0 = None
    for f in frames(e):
        n = e.w(PROBE + 6)
        if n == n0:
            continue
        step, n0 = (n - n0) & 0xFFFF, n
        vs, ve, he, _, hs, _, _, vb, hb = (e.w(PROBE + o) for o in range(0, 18, 2))
        now = [e.w(0xB04A + 0x80 * k + 6) for k in range(14)]
        new = sum(x != y for x, y in zip(now, old))
        old = now
        if step == 1 and vs0 is not None and not e.b(SCREEN) and not e.b(GMODE) & 1:
            # idle: from the last loop's end to the next blank when this one had to wait for it, and from the logic's
            # end to the next blank when the last drawing list was still untaken (setvideo's wait)
            idle = ((end0 >> 32) + 1) * 262 - (end0 & 0xFFFFFFFF) if vs > end0 >> 32 else 0
            if vb == end0 >> 32:
                idle += (vb + 1) * 262 - at(vb, hb)
            loops.append(((vs - vs0) & 0xFFFF, at(vs, hs) - vs * 262 if vs > end0 >> 32 else -1, idle,
                          at(ve, he) - at(vs, hs), new, *scene(e)))
        vs0, end0 = vs, ve << 32 | at(ve, he)
    stats = {k: [e.w(0xC6CE + o), e.w(0xCA32 + o)] for k, o in STATS.items()}
    if keep == "short":                             # many games: the totals, not every loop
        loops = dict(n=len(loops), late=sum(1 < x[0] < 6 for x in loops), idle=sum(x[2] for x in loops),
                     time=sum(x[0] for x in loops), busy=sum(x[2] == 0 for x in loops))
    Path(out).write_text(json.dumps(dict(rom=Path(rom).stem, game=game, frames=f, loops=loops, **stats)))
    print(Path(rom).stem, game, "goals", stats["goals"], "shots", stats["shots"], flush=True)


def report(files):
    by = defaultdict(list)
    for x in files:
        r = json.loads(Path(x).read_text())
        by[r["rom"]].append(r)
    q = lambda v, p: sorted(v)[int(p * (len(v) - 1))]
    for rom, rs in by.items():
        L = [x for r in rs for x in r["loops"] if 1 <= x[0] < 6]
        late = [x for x in L if x[0] >= 2]
        print(f"== {rom}: {len(rs)} games, {len(L)} loops in play, late {100 * len(late) / len(L):.2f}%"
              f" (by game {[round(100 * sum(x[0] > 1 for x in r['loops']) / len(r['loops']), 1) for r in rs]})")
        print("   frames a loop:", dict(sorted(Counter(x[0] for x in L).items())))
        print(f"   processor busy {100 * (1 - sum(x[2] for x in L) / sum(262 * x[0] for x in L)):.1f}% of the time;"
              f" loops with no wait at all {100 * sum(x[2] == 0 for x in L) / len(L):.1f}%")
        for name, i in (("blank code (seen when the loop waited for it)", 1), ("spare lines a loop", 2), ("start to finish", 3)):
            v = [x[i] for x in L if x[i] >= 0]
            print(f"   {name}: lines mean {sum(v) / len(v):.0f}, median {q(v, .5)}, 10% {q(v, .1)}, 90% {q(v, .9)}, 99% {q(v, .99)}")
        for name, i, cuts in (("new sprite pictures", 4, (0, 2, 4, 6, 99)), ("from the goal line", 5, (0, 60, 120, 176, 999)),
                              ("skaters by the puck", 6, (0, 1, 2, 3, 4, 99))):
            row = []
            for lo, hi in zip((-99,) + cuts, cuts):
                g = [x for x in L if lo < x[i] <= hi]
                if g:
                    row.append(f"<={hi}: {100 * sum(x[0] > 1 for x in g) / len(g):.1f}% of {len(g)}")
            print(f"   late by {name}:", "; ".join(row))
        n = len(rs)
        print("   a game: goals %.1f, shots %.1f, checks %.1f" % tuple(sum(sum(r[k]) for r in rs) / n for k in ("goals", "shots", "checks")))


def compare(folder, a, b):
    """The same games (matchup and seed) on two ROMs: each stat a game, both teams together, and the paired difference
    with its standard error."""
    A, B = ({(r := json.loads(f.read_text()))["game"]: r for f in Path(folder).glob("*.json") if f.stem.rsplit("_", 1)[0] == x}
            for x in (a, b))
    both = sorted(set(A) & set(B))
    n = len(both)
    for x, R in ((a, A), (b, B)):
        L = [R[g]["loops"] for g in both]
        s = lambda k: sum(q[k] for q in L)
        print(f"{x}: {n} games, {s('n')} loops, late {100 * s('late') / s('n'):.2f}%, busy {100 * (1 - s('idle') / 262 / s('time')):.1f}%,"
              f" no spare time {100 * s('busy') / s('n'):.1f}%")
    sd = lambda v: (sum((x - sum(v) / len(v)) ** 2 for x in v) / (len(v) - 1)) ** .5
    rows = [(k, lambda r, k=k: sum(r[k])) for k in STATS] + [("home_less_away_goals", lambda r: r["goals"][0] - r["goals"][1]),
           ("frames_of_play", lambda r: r["loops"]["time"])]
    for k, f in rows:
        va, vb = [f(A[g]) for g in both], [f(B[g]) for g in both]
        d = [y - x for x, y in zip(va, vb)]
        se = sd(d) / n ** .5
        m = sum(d) / n
        print(f"{k:22s} {sum(va) / n:9.2f} {sum(vb) / n:9.2f}   {m:+8.2f} +- {se:.2f}   {m / se if se else 0:+.1f} se")


def hv(rom, out):
    b = bytearray(Path(rom).read_bytes())
    k = b.find(bytes.fromhex("9E78B040"))           # DoGameFrame: move.w (Vcount).w,d7 / sub.w (OldVcount $B040).w,d7
    assert b[k - 4:k] == bytes.fromhex("3E38B03E") and b.find(bytes.fromhex("9E78B040"), k + 1) < 0
    i, n = 0, 0
    while (i := b.find(b"\x00\xC0\x00\x08", i)) >= 0:
        if i % 2 == 0 and b[i - 2:i].hex() in ("3039", "3239", "3439", "1039"):
            b[i:i + 4] = b"\xff\xff\xb0\x40"
            n += 1
        i += 2
    v = 0
    for bit in range(8):                             # btst #bit,(Vcount+1).w: every other frame's work
        old = bytes((0x08, 0x38, 0, bit, 0xB0, 0x3F))
        while (i := b.find(old)) >= 0:
            b[i + 5] = 0x41
            v += 1
    # the log, called where the probe's PerfAfterVideo began (move.w (HVcount).l,(probe_hv).w, 8 bytes)
    site, at_ = bytes.fromhex("31F900C00008E536"), 0x170000
    assert b.count(site) == 1 and set(b[at_:at_ + 0x100]) == {0xFF}
    i = b.find(site)
    b[i:i + 8] = bytes.fromhex("4EB900170000" "4E71")
    stub = bytes.fromhex("48E7C0C0" "3038E538" "0240000F" "E148" "43F8E700" "D2C0" "41F8B04A" "720F"
                         "22D0" "22E80014" "22E80028" "32E80006" "32E80058" "41E80080" "51C9FFE8"
                         "3338B040" "4CDF0303") + site + b"\x4e\x75"
    b[at_:at_ + len(stub)] = stub
    Path(out).write_bytes(b)
    print(Path(out).name, n, "reads of the beam and", v, "tests of Vcount now read OldVcount")


def ring(e, n0, n):
    """The loops logged after loop n0, to n: {loop: (OldVcount, the log)}."""
    out = {}
    for k in range(n0 + 1, n + 1):
        a = 0xE700 + 256 * ((k - 1) & 15)
        raw = bytes(e.ram[a:a + 256])
        out[k] = raw[254] | raw[255] << 8, zlib.crc32(raw[:254])
    return out


def pads_off(e):
    e.setw(0xC328, 0)
    e.setw(0xC32A, 0)
    for j in range(12):
        a = 0xB04A + 0x80 * j + 0x62
        e.setb(a, e.b(a) & ~8)


def states(rom, out, game):
    lowload.gentle()
    e = start(rom, game, Path(out).parent / "setup" / Path(out).stem)
    keep, cur, n0 = [], None, 0
    for f in frames(e):
        if cur:
            n = e.w(PROBE + 6)
            cur["log"].update(ring(e, n0, n))
            n0 = n
            cur["live"] &= not e.b(SCREEN)
        if f % WINDOW == 0:
            if cur and cur["live"]:
                keep.append(cur)
            n0 = e.w(PROBE + 6)
            cur = dict(frame=f, state=zlib.compress(e.serialize(), 1), n0=n0, log={}, live=True)
        if len(keep) >= 40:
            break
    pickle.dump(keep, open(out, "wb"))
    print(Path(out).name, len(keep), "windows,", Path(out).stat().st_size // 1024, "KB", flush=True)


def same(rom, src):
    lowload.gentle()
    keep = pickle.load(open(src, "rb"))
    e = Emu(rom)
    e.run(60)
    tot = Counter()
    for c in keep:
        e.unserialize(zlib.decompress(c["state"]))
        n0, log = c["n0"], {}
        for k in range(WINDOW):
            if (c["frame"] + k) % 60 == 0:
                pads_off(e)
            e.run(1)
            n = e.w(PROBE + 6)
            log.update(ring(e, n0, n))
            n0 = n
        both = sorted(set(log) & set(c["log"]))
        bad = next((k for k in both if log[k] != c["log"][k]), None)
        tot["loops the same"] += len(both) if bad is None else both.index(bad)
        if bad is None:
            tot["windows the same to the end"] += 1
        elif log[bad][0] != c["log"][bad][0]:
            tot["windows apart from a loop one was late in"] += 1
        else:
            tot["windows apart with the timing still the same"] += 1
            print("   timing the same, play not:", c["frame"], "loop", both.index(bad), flush=True)
        lowload.breathe()
    print(Path(src).name, dict(tot), flush=True)


if __name__ == "__main__":
    a = sys.argv
    if a[1] == "time":
        time(a[2], a[3], int(a[4]), *a[5:6])
    elif a[1] == "compare":
        compare(*a[2:5])
    elif a[1] == "report":
        report(a[2:])
    elif a[1] == "hv":
        hv(a[2], a[3])
    elif a[1] == "states":
        states(a[2], a[3], int(a[4]))
    elif a[1] == "same":
        same(a[2], a[3])
