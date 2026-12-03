"""The SNES 60-frames-a-second timing fixes measured in computer games against the retail game (NOSE4Web's and McMarkis's fixes,
docs/STUDY_NOTES.md "60 fps timing fixes"; 2026-12-02). Retail runs most of its play at 2 frames a step (timestep $0ADB), the SA-1 builds at 1.

  play ROM OUT.json.gz FRAMES SEED [even]     a game, the computer on both sides, every frame written (retail addresses; Mem maps the SA-1 builds' low
        RAM): clock stopped, sflags, timestep, puck, and for objects 0-11 the animation (as retail's word), place, speed, position, impact,
        temp3, nopuck, picture, mirror. even: every skater given the same ratings (15, weight 7), so that ROMs with other rosters compare
  steals ROM OUT.jsonl FRAMES FIRST LAST [even]     stick steals counted exactly: games FIRST-LAST on a scratch copy of the ROM with a counter around
        puckstick's roll (every roll, and every roll that won the puck), a line a game
        lines-off (any mode): line changes Off instead of On
        overclock (any mode): the emulator's processor sped up (Snes9x's overclock_cycles at max): retail then runs at 1 frame a step
  steals-report OUT ...     rolls and steals a minute of play
  report RUN ...     per ROM: animation lengths, stick steals, checks, knockdowns, chase starts and penalties a minute of play (real), the puck's slide, the
        carried puck's distance and where it settles on the stick, energy lost on the ice
Minutes and seconds here are real time (the emulator's 60 frames a second), not the game clock's.
(The steals the report counts from the timers are far too few: puckstick's timer writes don't name the carrier. Use `steals`.)"""
import gzip
import json
import math
import statistics as S
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "systems"))

TIMESTEP, SFLAGS, SPA, IMPACT, TEMP3, PUCKZ = 0x0ADB, 0x15D8, 0x11A3, 0x0F23, 0x1043, 0x0DF9
NOPUCK, FRAME, ATTR = 0x1203, 0x0D97, 0x0E03
TMPDE, TMPDST, OPTLINE = 0x17EA, 0x1852, 0x34C6
RATINGS = (0x12E3, 0x1303, 0x1323, 0x1343, 0x1363, 0x1383, 0x13A3, 0x1403, 0x1423, 0x1443)
WEIGHT = 0x12C3
# the fields of an object's entry
O_SPA, O_X, O_Y, O_VX, O_VY, O_POS, O_IMP, O_T3, O_NP, O_FR, O_MIR = range(11)


def overclock():
    """Snes9x's own "Reduce Slowdown" option at its maximum (the core's default is off)."""
    import ctypes as CT
    import emu

    class Variable(CT.Structure):
        _fields_ = [("key", CT.c_char_p), ("value", CT.c_char_p)]
    plain = emu.Emu._env

    def env(self, cmd, data):
        if cmd & 0xFFFF == 15 and CT.cast(data, CT.POINTER(Variable))[0].key == b"snes9x_overclock_cycles":
            CT.cast(data, CT.POINTER(Variable))[0].value = b"max"
            return True
        return plain(self, cmd, data)
    emu.Emu._env = env


def start(rom, seed, tmp, even):
    if "overclock" in sys.argv:
        overclock()
    import lowload
    import menu_shots as M
    import snes_60fps_cvc as C
    import snes_layout
    from snes_assist_stick_test import POSITION, PUCK, PUCKC, XPOS, XVEL, YPOS, YVEL
    data = Path(rom).read_bytes()
    L = snes_layout.Layout(data[512:] if len(data) % 1024 == 512 else data)
    lowload.gentle()
    e = M.emulator(rom)
    m = C.Mem(e, rom)
    if m.sa1:
        M.play(e, f"w{1800 + 53 * seed} START w240", tmp)
    else:
        M.play(e, f"w{1500 + 53 * seed} START w240 START w240 DOWN*3 RIGHT*2 DOWN RIGHT*2 w30", tmp)
    m.setw(OPTLINE, 0 if "lines-off" in sys.argv else 1)
    M.play(e, "START w240 START w200 w2400", tmp)
    for _ in range(12):
        c = m.w(C.CLOCK)
        e.run(240)
        if m.w(C.CLOCK) != c and m.w(C.CLOCKSTOP) == 0:
            break
        e.run(4, hold=["START"])
        e.run(60)
    m.setw(C.OPTPEN, 2)
    C.computer_only(m)
    m.setw(C.SEED, (0x9E37 * (seed + 1)) & 0xFFFF or 1)
    m.setw(C.SEED + 2, (0x7F4A * (seed + 3)) & 0xFFFF or 1)
    return e, m, L


def even_ratings(m):
    from snes_assist_stick_test import POSITION
    for k in range(12):
        if m.w(POSITION + 2 * k) not in (0, 0xFFFF):
            m.setw(WEIGHT + 2 * k, 7)
            for a in RATINGS:
                m.setw(a + 2 * k, 15)


def play(rom, out, frames, seed, even):
    import lowload
    import snes_60fps_cvc as C
    from snes_assist_stick_test import POSITION, PUCK, PUCKC, XPOS, XVEL, YPOS, YVEL
    e, m, L = start(rom, seed, out.parent / "_menu", even)
    s16 = lambda v: v - 0x10000 if v & 0x8000 else v
    rows, pens, energy, still, seen = [], [], [], 0, set()
    for f in range(frames):
        if even and f % 10 == 0:
            even_ratings(m)
        e.run(1)
        rows.append([m.w(C.CLOCKSTOP), m.w(SFLAGS), m.w(TIMESTEP), s16(m.w(XPOS + 2 * PUCK)), s16(m.w(YPOS + 2 * PUCK)), s16(m.w(PUCKZ)),
                     s16(m.w(XVEL + 2 * PUCK)), s16(m.w(YVEL + 2 * PUCK)), m.w(PUCKC), m.w(C.CLOCK), m.w(C.GSP),
                     [[L.spa(m.w(SPA + 2 * k)), s16(m.w(XPOS + 2 * k)), s16(m.w(YPOS + 2 * k)), s16(m.w(XVEL + 2 * k)), s16(m.w(YVEL + 2 * k)),
                       m.w(POSITION + 2 * k), m.w(IMPACT + 2 * k), m.w(TEMP3 + 2 * k), m.w(NOPUCK + 2 * k), m.w(FRAME + 2 * k),
                       int(bool(m.w(ATTR + 2 * k) & 0x0800))] for k in range(12)]])
        if f % 10 == 0:
            now = set()
            for slot in range(0, 64, 2):
                buf, o = m.at(C.PEN_BUFFER + slot)
                if buf[o] and buf[o + 1] & 0x7F < 12:
                    now.add((slot, buf[o], buf[o + 1] & 0x7F))
            pens += [[f, c, k] for s, c, k in now - seen]
            seen = now
        if f % 60 == 0:
            energy.append([f, m.w(C.CLOCKSTOP), [[[m.w(TMPDE + 0x34 * t + 2 * s), m.w(TMPDST + 0x34 * t + 2 * s)] for s in range(26)] for t in (0, 1)]])
        if f % 300 == 0:
            C.computer_only(m)
            lowload.breathe()
        still = still + 1 if rows[-1][0] else 0
        if still > 1200:                                   # a break or a menu waiting
            e.run(4, hold=["START"])
            still = 0
    with gzip.open(out, "wt") as fh:
        json.dump(dict(rom=Path(rom).name, seed=seed, sa1=m.sa1, even=even, rows=rows, pens=pens, energy=energy), fh)
    print(out.name, len(rows), "rows", len(pens), "penalties", flush=True)


COUNT = 0xF800                           # the counter: work RAM $7E:F800, the SA-1 builds' BW-RAM $40:F800 (0 in an unpatched game)


def counting_rom(rom, to):
    """A copy of the ROM whose steal roll goes through a counter in bank $9B's free end."""
    import re
    d = bytearray(Path(rom).read_bytes())
    sa1 = d[0x7FD5] == 0x23
    hit = list(re.finditer(rb"\x18\x69\x24\x00(?:.{0,24}?)\x22(...)\xc9\x03\x00\xb0", bytes(d), re.S))
    assert len(hit) == 1
    at, at_code = hit[0].start(1) - 1, 0xDD800
    assert all(b == 0xFF for b in d[at_code:at_code + 48])
    b = 0x40 if sa1 else 0x7E
    lo, hi = COUNT & 0xFF, COUNT >> 8
    code = bytes(d[at:at + 4]) + bytes([0x48, 0xAF, lo, hi, b, 0x1A, 0x8F, lo, hi, b, 0xA3, 1, 0xC9, 3, 0, 0xB0, 9,
                                        0xAF, lo + 2, hi, b, 0x1A, 0x8F, lo + 2, hi, b, 0x68, 0x6B])
    d[at_code:at_code + len(code)] = code
    d[at:at + 4] = bytes([0x22, 0x00, 0xD8, 0x9B])
    Path(to).write_bytes(d)


def steals(rom, out, frames, first, last, even):
    import os
    import subprocess
    if first != last:                        # one emulator a process
        for n in range(first, last + 1):
            subprocess.run([sys.executable, __file__, "steals", rom, str(out), str(frames), str(n), str(n)] + [a for a in ("even", "lines-off", "overclock") if a in sys.argv], check=True)
        return
    import lowload
    import snes_60fps_cvc as C
    tmp = out.parent / f"_count_{Path(rom).stem}_{os.getpid()}.sfc"
    if "plain" in sys.argv:                  # the counter's address left alone? the game unpatched
        tmp.write_bytes(Path(rom).read_bytes())
    else:
        counting_rom(rom, tmp)
    e, m, _ = start(str(tmp), first, out.parent / "_menu", even)
    buf = m.bw if m.sa1 else e.ram
    word = lambda a: buf[a] | buf[a + 1] << 8
    r0, s0, live, still, seen = word(COUNT), word(COUNT + 2), 0, 0, set()
    for f in range(frames):
        if even and f % 10 == 0:
            even_ratings(m)
        e.run(1)
        stop = m.w(C.CLOCKSTOP)
        live += stop == 0 and not m.w(SFLAGS) & 0x801
        if f % 300 == 0:
            C.computer_only(m)
            seen.add(word(COUNT))
            lowload.breathe()
        still = still + 1 if stop else 0
        if still > 1200:
            e.run(4, hold=["START"])
            still = 0
    tmp.unlink()
    row = dict(rom=Path(rom).name, seed=first, even=even, play=live, rolls=word(COUNT) - r0, steals=word(COUNT + 2) - s0, plain="plain" in sys.argv, start=[r0, s0], values=len(seen))
    with open(out, "a") as fh:
        fh.write(json.dumps(row) + chr(10))
    print(row, flush=True)


def steals_report(files):
    by = defaultdict(list)
    for f in files:
        for l in open(f):
            r = json.loads(l)
            by[r["rom"] + (" (even ratings)" if r["even"] else "")].append(r)
    for k, v in by.items():
        mins, n, s = sum(r["play"] for r in v) / 3600, sum(r["rolls"] for r in v), sum(r["steals"] for r in v)
        print(f"{k}: {len(v)} games, {mins:.0f} minutes of play; rolls {n / mins:.1f} a minute; steals {s}, {s / mins:.2f} a minute (+- {math.sqrt(s) / mins:.2f}); won {100 * s / max(1, n):.1f}% of rolls; a game {[r['steals'] for r in v]}")


NAMES = {0xEC66: "pass", 0xF208: "sweep check", 0xF49C: "fall forward", 0xF54E: "fall back", 0xF6C0: "upended", 0xF7B2: "stumble",
         0xF600: "faceoff swing", 0xF62A: "reverse pull", 0xF196: "one-timer"}
PASSES = {0xEC66, 0xECD8}
CHECKS, FALLS = {0xF27A, 0xF2AC, 0xF2DE, 0xF310}, {0xF49C, 0xF54E, 0xF6C0}


def q(v, d=1):
    if len(v) < 4:
        return str([round(x, d) for x in v])
    a = S.quantiles(v, n=4)
    return f"{S.median(v):.{d}f} [{a[0]:.{d}f}-{a[2]:.{d}f}] n {len(v)}"


def report(files):
    A, C, SPOT = defaultdict(lambda: defaultdict(list)), defaultdict(Counter), defaultdict(lambda: defaultdict(list))
    for fn in files:
        d = json.load(gzip.open(fn, "rt"))
        key, R = d["rom"] + (" (even ratings)" if d.get("even") else ""), d["rows"]
        a, c, spot = A[key], C[key], SPOT[key]
        live = [r[0] == 0 and not r[1] & 0x801 for r in R]
        skater = lambda r, k: r[11][k][O_POS] not in (0, 0xFFFF)
        car = lambda r: r[8] // 2 if r[8] < 24 else None
        c["games"] += 1
        c["play"] += sum(live)
        for r, p in zip(R, live):
            if p:
                c[f"step {min(r[2], 3)}"] += 1
        n0 = c["steals"]
        for k in range(12):
            run, cur, prev, prev3 = 0, None, None, None
            for r, p in zip(R, live):
                o = r[11][k]
                if p and o[O_SPA] == cur:
                    run += 1
                else:
                    if cur in NAMES and run and p:
                        a["anim " + NAMES[cur]].append(run)
                    cur, run = (o[O_SPA], 1) if p else (None, 0)
                if p and skater(r, k):
                    if o[O_SPA] != prev:
                        c["check starts"] += o[O_SPA] in CHECKS
                        c["knockdowns"] += o[O_SPA] in FALLS
                    c["chase starts"] += o[O_T3] == 0xF0 and prev3 != 0xF0
                prev, prev3 = o[O_SPA], o[O_T3]
        ice = []

        def slide_end():
            if len(ice) >= 24 and ice[0] > 800:
                a["slide kept"].append((ice[-1] / ice[0]) ** (60 / (len(ice) - 1)))
        settled, last_k = 0, None
        for i in range(1, len(R)):
            r0, r, ok = R[i - 1], R[i], live[i] and live[i - 1]
            k0, k = car(r0), car(r)
            if ok and k0 is not None and skater(r0, k0):
                jump = lambda j: r[11][j][O_NP] < 0x8000 and r[11][j][O_NP] >= 0x14 and r[11][j][O_NP] > r0[11][j][O_NP]
                riv = [j for j in (range(6, 12) if k0 < 6 else range(6)) if skater(r, j) and jump(j)]
                if jump(k0) and riv:
                    c["steals"] += 1
                    c["steals with the carrier falling"] += any(R[j][11][k0][O_SPA] in FALLS for j in range(i, min(i + 6, len(R))))
            # a pass: the carrier in a pass animation lets it go; who has it next, within 3 s
            if ok and k0 is not None and k is None and skater(r0, k0) and (r0[11][k0][O_SPA] in PASSES or r[11][k0][O_SPA] in PASSES):
                nxt = next((car(R[j]) for j in range(i, min(i + 180, len(R))) if car(R[j]) is not None or not live[j]), None)
                c["passes"] += 1
                c["passes reached"] += nxt is not None and nxt != k0 and (nxt < 6) == (k0 < 6)
                c["passes to a rival"] += nxt is not None and (nxt < 6) != (k0 < 6)
            # the carried puck: from its carrier, and where it sits once the picture has been still for 12 frames
            if ok and k is not None and k == k0 and skater(r, k):
                o, o0 = r[11][k], r0[11][k]
                dx, dy = r[3] - o[O_X], r[4] - o[O_Y]
                a["carried: from the carrier"].append(math.hypot(dx, dy))
                same = o[O_FR] == o0[O_FR] and o[O_MIR] == o0[O_MIR]
                settled = settled + 1 if same else 0
                if settled >= 12:
                    spot[(o[O_FR], o[O_MIR])].append((dx, dy))
                if settled >= 2:
                    dx0, dy0 = r0[3] - o0[O_X], r0[4] - o0[O_Y]
                    a["carried: moved on the stick a frame"].append(abs(dx - dx0) + abs(dy - dy0))
                    if i > 1 and car(R[i - 2]) == k:
                        p = R[i - 2]
                        d1, d0 = dx - dx0, dx0 - (p[3] - p[11][k][O_X])
                        e1, e0 = dy - dy0, dy0 - (p[4] - p[11][k][O_Y])
                        c["jitter checks"] += 1
                        c["jitter"] += d1 * d0 < 0 or e1 * e0 < 0
                        c["jitter 2+"] += (d1 * d0 < 0 and min(abs(d1), abs(d0)) > 1) or (e1 * e0 < 0 and min(abs(e1), abs(e0)) > 1)
            else:
                settled = 0
            # the puck's slide: loose on the ice, clear of the boards, slowing smoothly
            v, v0 = math.hypot(r[6], r[7]), math.hypot(r0[6], r0[7])
            if ok and r[8] >= 0x8000 and r[5] == 0 and abs(r[3]) < 112 and abs(r[4]) < 250 and r[2] in (1, 2) and (not ice or (v0 > 0 and 0.97 <= v / v0 <= 1.0001)):
                ice.append(v)
            else:
                slide_end()
                ice = []
        slide_end()
        a["steals a game"].append(c["steals"] - n0)
        for x, y in zip(d["energy"], d["energy"][1:]):
            if not x[1] and not y[1]:
                a["energy"] += [y[2][t][s][0] - x[2][t][s][0] for t in (0, 1) for s in range(26) if x[2][t][s][1] == 0xFFFF == y[2][t][s][1]]
        c["penalties"] += len(d["pens"])
    base = next((k for k in A if C[k]["step 2"] > C[k]["step 1"]), None)
    for key, a in A.items():
        c = C[key]
        mins = c["play"] / 3600
        print(f"\n== {key}: {c['games']} games, {mins:.1f} minutes of play; steps of 1 / 2 / more frames {100 * c['step 1'] / c['play']:.0f} / {100 * c['step 2'] / c['play']:.0f} / {100 * c['step 3'] / c['play']:.0f}%")
        for k in sorted(v for v in a if v.startswith("anim ")):
            print(f"  {k[5:]:16} frames {q(a[k])}")
        n = c["steals"]
        print(f"  stick steals {n}: {n / mins:.2f} a minute (+- {math.sqrt(n) / mins:.2f}); a game {a['steals a game']}; with the carrier falling {c['steals with the carrier falling']}")
        for k in ("check starts", "knockdowns", "chase starts", "penalties"):
            print(f"  {k:14} {c[k]:5} {c[k] / mins:6.2f} a minute (+- {math.sqrt(c[k]) / mins:.2f})")
        n = max(1, c["passes"])
        print(f"  passes {c['passes']}: reached a teammate {100 * c['passes reached'] / n:.0f}% (+- {100 * math.sqrt(c['passes reached'] * (n - c['passes reached'])) / n ** 1.5:.0f}), a rival {100 * c['passes to a rival'] / n:.0f}%")
        print("  loose puck on the ice, speed kept a second", q(a["slide kept"], 3))
        print("  carried puck from its carrier", q(a["carried: from the carrier"]), "; moves on the stick a frame, mean", round(S.mean(a["carried: moved on the stick a frame"]), 3))
        print(f"  back and forth on the stick with the picture still: {100 * c['jitter'] / max(1, c['jitter checks']):.2f}% of frames, by 2 or more {100 * c['jitter 2+'] / max(1, c['jitter checks']):.2f}%")
        if base and key != base:
            off = defaultdict(list)
            for s, v in SPOT[key].items():
                w = SPOT[base].get(s, [])
                if len(v) >= 30 and len(w) >= 30:
                    mx, my = S.mean(p[0] for p in v) - S.mean(p[0] for p in w), S.mean(p[1] for p in v) - S.mean(p[1] for p in w)
                    off[s[1]].append((mx, my))
            for mir, v in sorted(off.items()):
                print(f"  settled on the stick against {base}, {'mirrored' if mir else 'not mirrored'}: {len(v)} pictures, mean offset x {S.mean(x for x, _ in v):+.2f} y {S.mean(y for _, y in v):+.2f}, "
                      f"largest {max(math.hypot(*p) for p in v):.1f}")
        e = a["energy"]
        print(f"  energy a second on the ice {S.mean(e):.2f}, losing in {sum(x < 0 for x in e) / len(e):.2f} of them")


if __name__ == "__main__":
    if sys.argv[1] == "play":
        play(sys.argv[2], Path(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), "even" in sys.argv)
    elif sys.argv[1] == "steals":
        steals(sys.argv[2], Path(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6]), "even" in sys.argv)
    elif sys.argv[1] == "steals-report":
        steals_report(sys.argv[2:])
    else:
        report(sys.argv[2:])
