"""Does an NHL '94 Genesis ROM with the speed-up patched in (rom_speed_patch.py) play exactly as it did without? Scratch copies of both are played from
the same moments: the dice, which read the screen beam's position, read a word that holds still for a loop, and at the end of every game loop the game
itself adds up its work RAM: $FFB000-DFFF (the players, the puck, the game) every loop, and all of it to $FFFC00 in 32 parts, one a loop. The core's 68000
runs at twice its speed, so that a loop is hardly ever late: every loop's sum must be the same. `time` the late loops at the real speed.

states ROM OUT.pkl GAME cpu|two|one FRAMES     a game from power-on on the ROM without it (a scratch copy beside OUT), a state kept every 200 frames: cpu
  nobody on a pad; two people pressing at random; one person pressing at random (with the ROM bot in, the bot plays the other team).
windows ROM IN.pkl OUT.npz     200 frames from each of those states on a ROM: each loop's sum and its count of vertical blanks.
compare A.npz B.npz ...     pairs: windows the same to the end; parted at a loop that ran over a vertical blank (timing); other sums without that
  (a fault).
time ROM OUT.jsonl GAME cpu|two|one FRAMES     at the real speed: vertical blanks a game loop took, in play.
report OUT.jsonl ...     late loops by ROM and kind.
NHL94_ARENA_ADD=N: the arena animation's list address ($FFD6B6, kept in RAM) counts as N more in the sums, for a ROM whose code lies N bytes lower.
NHL94_CHECK_SET="d056=1,..." Game Setup words (hex address=value) set at the setup screen."""
import ctypes as C
import json
import os
import pickle
import sys
import zlib
from collections import defaultdict
from pathlib import Path

import numpy as np

import gen_ot_check as G
import lowload
from cvc_record import teams_for
from emu import Emu
from rom_bot_check import presses, symbols

LOG, COUNT = 0xFC00, 0xFCFE                          # the sums, in RAM no build uses (`windows` checks); from here on is not in them: above it the stack, down to $FFFDF8 at a period's break
SCREEN, GSP, CLOCK, GMODE, VCOUNT, OLD = 0xFFF7, 0xC466, 0xC468, 0xC2EA, 0xB03E, 0xB040
OPTNOP = 0xD04A
WINDOW = 200


class Var(C.Structure):
    _fields_ = [("key", C.c_char_p), ("value", C.c_char_p)]


class Fast(Emu):
    """The core with its 68000 at twice the speed (its most: any other number counts as 100%)."""
    def _env(self, cmd, data):
        if cmd & 0xFFFF == 15:                       # get a core option
            v = C.cast(data, C.POINTER(Var))[0]
            if v.key == b"genesis_plus_gx_overclock":
                C.cast(data, C.POINTER(Var))[0].value = b"200%"
                self.asked = True
                return True
            return False
        return super()._env(cmd, data)


def still_dice(rom, out):
    b = bytearray(Path(rom).read_bytes())
    i = n = 0
    left = []
    while (i := b.find(b"\x00\xC0\x00\x08", i)) >= 0:
        if i % 2 == 0:
            if b[i - 2:i].hex() in ("3039", "3239", "3439", "3639", "3a39", "1039", "1239"):
                b[i:i + 4] = b"\xff\xff" + OLD.to_bytes(2, "big")
                n += 1
            else:
                left.append(hex(i - 2))
        i += 2
    # the sum, on the way to setvideo at the end of a game loop
    sym = symbols(Path(__file__).home() / "NHL94_scoring_map" / "speed_patch_2026-12-25" / "out" / "speed.sym")
    jump = b"\x4e\xf9" + sym["setvideo"].to_bytes(4, "big")
    i = b.index(jump, sym["dogameframe"], sym["periodicevents"])
    at = (len(b) - 0xC0) & ~1
    while set(b[at:at + 0xC0]) not in ({255}, {0}):
        at -= 2
    b[i + 2:i + 6] = at.to_bytes(4, "big")
    w = lambda v: v.to_bytes(2, "big")
    add4 = "D098D098D098D098E798"                    # 4 x add.l (a0)+,d0 / rol.l #3,d0
    mark = lambda a: bytes.fromhex("11F8") + w(VCOUNT + 1) + w(a)            # the count of blanks when the loop ended, and when the sum did
    add = int(os.environ.get("NHL94_ARENA_ADD", 0)).to_bytes(4, "big")
    arena = lambda op: bytes.fromhex("4AB8D6B6 6708") + op + add + bytes.fromhex("D6B6")
    stub = bytes.fromhex("48E7C0C0") + arena(b"\x06\xb8") + mark(COUNT - 2) + (bytes.fromhex("4278EA0A4278EA0C") if b"ROMBOT94" in b else b"") \
        + bytes.fromhex("7000 41F8B000 323C") + w(0x3000 // 16 - 1) + bytes.fromhex(add4 + "51C9FFF4") \
        + bytes.fromhex("3238") + w(COUNT) + bytes.fromhex("0241001F C2FC07E0 41F9FFFF0000 D1C1 323C") + w(0x7E0 // 16 - 1) + bytes.fromhex(add4 + "51C9FFF4") \
        + mark(COUNT - 1) + bytes.fromhex("3238") + w(COUNT) + bytes.fromhex("0241000F E741 43F8") + w(LOG) + bytes.fromhex("33B8") + w(OLD) + bytes.fromhex("1000 33B8") + w(COUNT - 2) + bytes.fromhex("1002 23801004 5278") + w(COUNT) \
        + arena(b"\x04\xb8") + bytes.fromhex("4CDF0303") + jump
    assert len(stub) <= 0xC0
    b[at:at + len(stub)] = stub                      # (the ROM bot's log of the beam's line, $FFEA0A-0D, cleared first)
    Path(out).write_bytes(b)
    return n, left


def begin(e, game, kind):
    G.to_setup(e, Path(os.environ.get("TEMP", ".")))
    h, a = teams_for(game)
    want = {0xC330: h, 0xC332: a, 0xD050: 0, 0xD056: 2, 0xD058: 1, OPTNOP: dict(cpu=0, one=1, two=4)[kind]}
    want.update({int(k, 16): int(v) for k, v in (x.split("=") for x in os.environ.get("NHL94_CHECK_SET", "").split(",") if x)})
    for k, v in want.items():
        e.setw(k, v)
    ok = G.into_play(e)
    e.setl(0xD066, (0x2545F491 * (game + 1)) & 0xFFFFFFFF or 1)
    return ok


def drive(e, f, game, kind, st):
    """This frame's presses, and START when the clock and the game have stood still."""
    if f % 60 == 0:
        c = e.w(CLOCK), e.w(0xB04A), e.w(0xB04A + 0x14), e.w(0xBD1C)
        st[0], st[1] = (st[0] + 1 if c == st[1] else 0), c
        if kind == "cpu":
            for a in (0xC328, 0xC32A):
                e.setw(a, 0)
            for k in range(12):
                a = 0xB04A + 0x80 * k + 0x62
                e.setb(a, e.b(a) & ~8)
    if st[0] >= 6:
        return (["START"] if f % 60 < 4 else []), []
    h1, h2 = presses(game, f) if kind != "cpu" else ([], [])
    return h1, h2 if kind == "two" else []


def prepared(rom, out):
    copy = Path(out).with_suffix(".bin")
    n, left = still_dice(rom, copy)
    e = Fast(copy)
    assert getattr(e, "asked", False)
    return e, n, left


def states(rom, out, game, kind, frames):
    lowload.gentle()
    e, n, left = prepared(rom, out)
    ok = begin(e, int(game), kind)
    st, keep = [0, None], []
    for f in range(int(frames)):
        if f % WINDOW == 0:
            keep.append((f, zlib.compress(e.serialize(), 1)))
        h1, h2 = drive(e, f, int(game), kind, st)
        e.run(1, hold=h1, hold2=h2)
        if f % 40 == 0:
            lowload.breathe()
        if e.w(GSP) >= 4:
            break
    pickle.dump(dict(game=int(game), kind=kind, keep=keep), open(out, "wb"))
    print(Path(out).stem, "into play" if ok else "NOT into play", f"{len(keep)} states, period {e.w(GSP)}, goals {e.w(0xC6CE + 12)}-{e.w(0xCA32 + 12)}, "
          f"{n} dice reads held still, others at {left}", flush=True)


def windows(rom, src, out):
    lowload.gentle()
    e, *_ = prepared(rom, out)
    s = pickle.load(open(src, "rb"))
    e.run(60)
    rows = []
    for w, (f0, z) in enumerate(s["keep"]):
        e.unserialize(zlib.decompress(z))
        for a in range(0xFA00, LOG, 2):              # a build that used the log's place, or near it, would show here
            assert w or e.w(a) == 0, hex(a)
        e.setw(COUNT, 0)
        st, n0 = [0, None], 0
        for f in range(f0, f0 + WINDOW):
            h1, h2 = drive(e, f, s["game"], s["kind"], st)
            e.run(1, hold=h1, hold2=h2)
            n = e.w(COUNT)
            assert n - n0 <= 16
            for k in range(n0, n):
                a = LOG + 8 * (k & 15)
                rows.append((w, k, e.w(a), e.b(a + 2), e.b(a + 3), e.l(a + 4)))
            n0 = n
            if f % 40 == 0:
                lowload.breathe()
    np.savez_compressed(out, rows=np.array(rows, np.int64))


def compare(files):
    total = defaultdict(int)
    for a, b in zip(files[::2], files[1::2]):
        x, y = ({(int(r[0]), int(r[1])): tuple(map(int, r[2:])) for r in np.load(p)["rows"]} for p in (a, b))      # the loop's start, its end, the sum's end (blanks), the sum
        c, faults = defaultdict(int), []
        for w in sorted({w for w, _ in x}):
            u, v = ([q[z] for z in sorted(q) if z[0] == w] for q in (x, y))
            n = min(len(u), len(v))
            bad = [k for k in range(n) if u[k][3] != v[k][3]]
            timing = next((k for k in range(n) if u[k][:2] != v[k][:2]), n)      # the first loop that started or ended at another blank
            c["windows"] += 1
            c["loops"] += n
            over = lambda k: u[k][0] & 255 != u[k][1] or v[k][0] & 255 != v[k][1]       # a blank came inside the loop: what it changes depends on where
            cut = lambda k: u[k][1] != u[k][2] or v[k][1] != v[k][2]              # a blank came while the game was adding: that sum says nothing
            timing = min([timing] + [k for k in bad if over(k)])
            first = [k for k in bad if k < timing and not cut(k)]
            c["loops the same"] += min(timing, first[0] if first else n) - sum(k < timing and cut(k) for k in bad)
            c["sums cut by a blank"] += sum(k < timing and cut(k) for k in bad)
            if first:
                c["FAULT: other sums with the timing the same"] += 1
                faults.append((w, first[:4], timing, n))
            elif timing < n and bad and bad[-1] >= n - 2:
                c["parted at a loop that ran over a blank"] += 1
            else:
                c["the same to the end"] += 1
        for k, v in c.items():
            total[k] += v
        print(f"{Path(a).stem} / {Path(b).stem}:", dict(c), faults or "")
    print("all:", dict(total))


def time(rom, out, game, kind, frames):
    lowload.gentle()
    e = Emu(rom)
    ok = begin(e, int(game), kind)
    st, n, hist = [0, None], 0, defaultdict(int)
    old = e.w(OLD)
    for f in range(int(frames)):
        h1, h2 = drive(e, f, int(game), kind, st)
        e.run(1, hold=h1, hold2=h2)
        o = e.w(OLD)                                 # taken over from Vcount once a loop
        if o != old:
            if not e.b(SCREEN) and not e.b(GMODE) & 1 and st[0] == 0:
                hist[min(6, (o - old) & 0xFFFF)] += 1
            old = o
        if f % 40 == 0:
            lowload.breathe()
        if e.w(GSP) >= 4:
            break
    with open(out, "a") as h:
        h.write(json.dumps(dict(rom=Path(rom).stem, game=int(game), kind=kind, play=ok, loops=hist, goals=[e.w(0xC6CE + 12), e.w(0xCA32 + 12)])) + "\n")


def report(files):
    by = defaultdict(list)
    for f in files:
        for l in open(f):
            r = json.loads(l)
            by[r["kind"], r["rom"]].append(r)
    for k, v in sorted(by.items()):
        per = [100 * sum(n for q, n in r["loops"].items() if 2 <= int(q) < 6) / sum(n for q, n in r["loops"].items() if int(q) < 6) for r in v]
        tot = sum(n for r in v for q, n in r["loops"].items() if int(q) < 6)
        late = sum(n for r in v for q, n in r["loops"].items() if 2 <= int(q) < 6)
        print(f"{k[0]:4s} {k[1]:28s} {len(v)} games, {tot} loops, late {100 * late / tot:.2f}%  (by game {', '.join(f'{p:.1f}' for p in per)})", "" if all(r["play"] for r in v) else "NOT ALL IN PLAY")


if __name__ == "__main__":
    c, a = sys.argv[1], sys.argv[2:]
    dict(states=lambda: states(*a), windows=lambda: windows(*a), compare=lambda: compare(a), time=lambda: time(*a), report=lambda: report(a))[c]()
