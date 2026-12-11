"""NOSE4Web's "Even-up calls" (NHL 94 Genesis, 2026-12-11): after two or more calls in a row against one team, checkagr's
range grows by half for that team's players (two thirds as many calls) and shrinks to two thirds for the other team's,
until the other team is called. The option replaces btst #pfjoycon,pflags(a3) at $13E34 (just after the referee
multiplier's mulu) with a jsr to code that reads the Penalty Summary ($C5DC length, $C5DE entries of 4 bytes:
time word, team | rule, player) from its end, and (its second form, 168 bytes) DelayedPen ($C300: bit 1 home, bit 2
visitors), since a call reaches the log only at the whistle: one team's pending call is the latest call, both teams'
are matching penalties (no run).

`d0 ROM OUT.jsonl GAMES [pad]`: a scratch copy of ROM (written beside OUT) with two loggers in free RAM ($FFE000, never
written by the game): the call at $13E34 goes through one that notes d0 and jumps on to the option's own code where it
is (on a ROM without the option: does the btst itself), and checkagr's bsr randomd0 at $13E70 through one that notes
the final d0, the player a3 and his pflags. The computer plays itself (gen_ref_cvc's setup, every skater's working
Aggression held low and varied so calls come often); `pad`: pad 1 chases the puck pressing C and B, so a person's
players are rolled for too. Every frame the state is kept; on a frame with a roll, the frame is first played again
from that state with the Penalty Summary and DelayedPen's two bits overwritten by each of CASES (the outcome given by hand) and by random logs
(the outcome from run(), the rule in words), and each roll's d0 compared with what the rule gives from the d0 before
the option: x 3/2 (d0 + d0 / 2) against the run's team, x 2 / 3 for the other, unchanged with no run; then doubled
for a person's player, and halved or not by the puck. Then the frame is played as it was, with the game's own log.

`variant ROM OUT.bin [mul=N] [thr=N] [delayed]`: ROM with the referee's multiplier ($13E32) and goalie interference
threshold ($13CAA) set and / or calls during a delayed penalty (bra.w at $13EC4), for the option beside those.

`games OUT.jsonl ...` (gen_ref_cvc.py's output, on and off): calls a game (entries of one team at the same second are
one call), their split between the teams, runs, and how often the next call goes against the team with two in a row.

python gen_even_up_check.py d0 ROM OUT.jsonl GAMES [pad]   |   variant ROM OUT.bin ...   |   report OUT.jsonl ...   |   games OFF.jsonl ON.jsonl ..."""
import json
import os
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

import gen_ot_check as G
import lowload
from emu import Emu

OPTPEN, OPTLINE, PERLEN, SEED, CONT1, CONT2, GSP, CLOCK = 0xD056, 0xD058, 0xD050, 0xD066, 0xC328, 0xC32A, 0xC466, 0xC468
BASE, SZ, PENS, DELAYED = 0xB04A, 0x80, 0xC5DC, 0xC300
HOOK, ROLL = 0x13E34, 0x13E70
STUB_A, STUB_B, PTR, RING = 0xE000, 0xE040, 0xE100, 0xE110
ORIG = bytes.fromhex("082B00030062")

H, V = 0x1E, 0x9E                          # hooking, home / visitors
CASES = {                                  # name: (the log, oldest first: (time, team | rule)), DelayedPen's bits (2 home, 4 visitors pending), the team the run is against
    "empty": ([], 0, None),
    "one call": ([(0x100, H)], 0, None),
    "two home": ([(0x100, H), (0x0F0, H)], 0, 0),
    "two visitors": ([(0x100, V), (0x0F0, V)], 0, 1),
    "three home": ([(0x100, H), (0x0F0, H), (0x0E0, H)], 0, 0),
    "home then visitors": ([(0x100, H), (0x0F0, V)], 0, None),
    "two home then visitors": ([(0x100, H), (0x0F0, H), (0x0E0, V)], 0, None),
    "visitors then two home": ([(0x100, V), (0x0F0, H), (0x0E0, H)], 0, 0),
    "minor and misconduct, one call": ([(0x100, H), (0x100, 0x12)], 0, None),
    "minor and misconduct, then another": ([(0x100, H), (0x100, 0x12), (0x0F0, H)], 0, 0),
    "two home, then a fight (home logged last)": ([(0x100, H), (0x0F0, H), (0x0E0, 0xA6), (0x0E0, 0x26)], 0, None),
    "two home, then a fight (visitors logged last)": ([(0x100, H), (0x0F0, H), (0x0E0, 0x26), (0x0E0, 0xA6)], 0, None),
    "two home, matching minors, home logged last": ([(0x100, H), (0x0F0, H), (0x0E0, V), (0x0E0, H)], 0, None),
    "matching minors then two home": ([(0x100, V), (0x100, H), (0x0F0, H), (0x0E0, H)], 0, 0),
    "same second in two periods": ([(0x4100, H), (0x8100, H)], 0, 0),
    "full log, the last two visitors": ([(0x3000 - 16 * i, H if i % 2 else V) for i in range(57)] + [(0x8050, V), (0x8040, V)], 0, 1),
    "nothing logged, home pending": ([], 2, None),
    "nothing logged, both pending": ([], 6, None),
    "one home logged, home pending": ([(0x100, H)], 2, 0),
    "one visitors logged, visitors pending": ([(0x100, V)], 4, 1),
    "one home logged, visitors pending": ([(0x100, H)], 4, None),
    "one home logged, both pending": ([(0x100, H)], 6, None),
    "two home logged, home pending": ([(0x100, H), (0x0F0, H)], 2, 0),
    "two home logged, visitors pending": ([(0x100, H), (0x0F0, H)], 4, None),
    "two home logged, both pending": ([(0x100, H), (0x0F0, H)], 6, None),
    "home then visitors logged, visitors pending": ([(0x100, H), (0x0F0, V)], 4, 1),
    "matching minors logged, home pending": ([(0x100, V), (0x100, H)], 2, None),
}


def run(log, pend=0):
    """The team with two or more calls in a row (None: no run). Entries of one team at the same time are one call; the
    other team's entry ends the run, and takes the call at its own time with it (matching). pend, DelayedPen's bits:
    one team's pending call is the latest call; both teams' are matching penalties."""
    team, n, last = (log[-1][1] >> 7 if log else None), 0, None
    for t, code in reversed(log):
        if code >> 7 == team:
            if t != last:
                last, n = t, n + 1
        else:
            if t == last:
                n -= 1
            break
    if pend == 6:
        n = 0
    elif pend:
        if (pend == 4) != team:
            team, n = int(pend == 4), 0
        n += 1
    return team if n >= 2 else None


def scratch(rom, out):
    b = bytearray(Path(rom).read_bytes())
    on = bytes(b[HOOK:HOOK + 2]) == b"\x4E\xB9"
    assert on or bytes(b[HOOK:HOOK + 6]) == ORIG, b[HOOK:HOOK + 6].hex()
    assert b[ROLL:ROLL + 2] == b"\x61\x00"
    hack = int.from_bytes(b[HOOK + 2:HOOK + 6], "big") if on else None
    rnd = ROLL + 2 + int.from_bytes(b[ROLL + 2:ROLL + 4], "big", signed=True)
    b[HOOK:HOOK + 6] = bytes.fromhex("4EB8E0004E71")           # jsr ($E000).w ; nop
    b[ROLL:ROLL + 4] = bytes.fromhex("4EB8E040")               # jsr ($E040).w
    b[0x300:0x306] = bytes.fromhex("4E714E714E71")
    b[0x18E:0x190] = (sum(int.from_bytes(b[i:i + 2], "big") for i in range(0x200, len(b), 2)) & 0xFFFF).to_bytes(2, "big")
    p = Path(out).parent / (Path(rom).stem + "_logged.bin")
    p.write_bytes(b)
    head = "2F08" "3078E100"                                   # move.l a0,-(sp) ; movea.w (PTR).w,a0
    tail = "31C8E100" "205F"                                   # move.w a0,(PTR).w ; movea.l (sp)+,a0
    a = bytes.fromhex(head + "30FCAAAA" "30C0" + tail) + (b"\x4E\xF9" + hack.to_bytes(4, "big") if on else ORIG + b"\x4E\x75")
    bb = bytes.fromhex(head + "30FCBBBB" "30C0" "30CB" "30EB0062" + tail) + b"\x4E\xF9" + rnd.to_bytes(4, "big")
    return p, on, int.from_bytes(b[HOOK - 2:HOOK], "big"), a, bb


def stubs(e, a, bb):
    for base, code in ((STUB_A, a), (STUB_B, bb)):
        for i, v in enumerate(code):
            e.setb(base + i, v)
    e.setw(PTR, RING)


def rolls(e):
    """The ring's records since the last call: (d0 before the option, final d0, a3, pflags) per checkagr."""
    end, a, out, pre = e.w(PTR), RING, [], None
    while a < end:
        tag = e.w(a)
        if tag == 0xAAAA:
            pre, a = e.w(a + 2), a + 4
        else:
            out.append((pre, e.w(a + 2), e.w(a + 4), e.w(a + 6) >> 8))
            pre, a = None, a + 8
    e.setw(PTR, RING)
    return out


def read_log(e):
    n = e.w(PENS)
    return [(e.w(PENS + 2 + i), e.b(PENS + 4 + i)) for i in range(0, min(n, 0xEC), 4)]


def set_log(e, log):
    e.setw(PENS, 4 * len(log))
    for i, (t, code) in enumerate(log):
        e.setw(PENS + 2 + 4 * i, t)
        e.setb(PENS + 4 + 4 * i, code)
        e.setb(PENS + 5 + 4 * i, 3)


def pending(e, bits=None):
    if bits is not None:
        e.setb(DELAYED, e.b(DELAYED) & ~6 | bits)
    return e.b(DELAYED) & 6


def expect(pre, team, joy, against, on):
    x = pre
    if on and against is not None:
        x = pre + (pre >> 1) if team == against else (2 * pre) // 3
    x = (x << joy) & 0xFFFF
    return x, x >> 1


def d0(rom, out, games, pad):
    lowload.gentle()
    p, on, mul, a, bb = scratch(rom, out)
    v2 = b"\xC3\x00" in Path(rom).read_bytes()[int.from_bytes(Path(rom).read_bytes()[HOOK + 2:HOOK + 6], "big"):][:200] if on else False
    rng = random.Random(94)
    for n in range(games):
        e = Emu(str(p))
        G.to_setup(e, Path(out).parent)
        stubs(e, a, bb)
        e.setw(PERLEN, 0)
        e.setw(OPTPEN, 2)
        e.setw(OPTLINE, 1)
        if not G.into_play(e):
            print("never reached play", flush=True)
            return
        assert e.b(STUB_A) == a[0] and e.b(STUB_B + len(bb) - 1) == bb[-1], "the loggers were overwritten"
        rolls(e)
        e.setl(SEED, (0x2545F491 * (n + 1)) & 0xFFFFFFFF or 1)
        frame, still, last, tally = 0, 0, None, Counter()
        with open(out, "a") as f:
            trace = os.environ.get("NHL94_EVEN_TRACE")       # FRAMES: a line every 300 frames, screenshots and a state near the end
            while e.w(GSP) < 3 and frame < (int(trace) if trace else 60 * 60 * 40):
                if trace and (frame % 300 == 0 or frame >= int(trace) - 3):
                    print(json.dumps(dict(f=frame, period=e.w(GSP), clock=e.w(CLOCK), screen=e.b(0xFFF7), still=still,
                                          cont=[e.w(CONT1), e.w(CONT2)], calls=e.w(PENS) // 4)), flush=True)
                    if frame % 3000 == 0 or frame >= int(trace) - 1:
                        e.screenshot(Path(out).parent / f"trace_{frame}.png")
                        (Path(out).parent / f"trace_{frame}.state").write_bytes(e.serialize())
                if frame % 60 == 0:
                    if not pad:
                        e.setw(CONT1, 0)
                    e.setw(CONT2, 0)
                    for k in range(12):
                        if not pad or k >= 6:
                            e.setb(BASE + SZ * k + 0x62, e.b(BASE + SZ * k + 0x62) & ~8)
                    c = e.w(CLOCK)
                    still = still + 1 if c == last else 0
                    last = c
                    if frame % 3600 == 0:
                        lowload.breathe()
                for k in range(12):
                    e.setb(BASE + SZ * k + 0x73, 4 + 2 * k)             # working Aggression: ranges 18 x mul down to 7 x mul
                hold = ["START"] if still >= 8 and frame % 60 < 2 else []
                if pad and not hold and e.b(0xFFF7) == 0:        # in play only: on the pause menu its presses once opened Edit Lines
                    me = next((k for k in range(6) if e.b(BASE + SZ * k + 0x62) & 8), None)
                    if me is not None:
                        dx = e.sw(BASE + SZ * 14) - e.sw(BASE + SZ * me)
                        dy = e.sw(BASE + SZ * 14 + 0x14) - e.sw(BASE + SZ * me + 0x14)
                        hold = (["RIGHT"] if dx > 6 else ["LEFT"] if dx < -6 else []) + (["UP"] if dy > 6 else ["DOWN"] if dy < -6 else [])
                        if frame % 16 < 3:
                            hold.append("C" if frame % 32 < 16 else "B")
                raw, log0, pend0 = e.serialize(), read_log(e), pending(e)
                e.run(1, hold=hold)
                got = rolls(e)
                if got:
                    trials = [(name, log, pd, exp) for name, (log, pd, exp) in CASES.items()]
                    for _ in range(8):
                        ln = rng.choice([2, 2, 3, 3, 4, 5, 6, 8, 12, 30, 59])
                        times = sorted((rng.randrange(3) << 14 | rng.randrange(0, 300, rng.choice([1, 1, 40]))) for _ in range(ln))
                        log = [(t, rng.choice([H, V, H, V, 0x24, 0xA4, 0x26, 0xA6])) for t in times]
                        pd = rng.choice([0, 0, 0, 2, 4, 6])
                        trials.append(("random", log[:rng.choice([len(log), len(log), 1, 0])] if pd else log, pd, None))
                        trials[-1] = trials[-1][:3] + (run(trials[-1][1], pd),)
                    for name, log, pd, exp in trials:
                        if not v2 and pd:
                            continue
                        e.unserialize(raw)
                        set_log(e, log)
                        pending(e, pd)
                        e.setw(PTR, RING)
                        e.run(1, hold=hold)
                        for pre, fin, a3, fl in rolls(e):
                            ok = pre is not None and fin in expect(pre, fl >> 6 & 1, fl >> 3 & 1, exp, on)
                            side = "none" if exp is None else "against" if exp == (fl >> 6 & 1) else "other"
                            f.write(json.dumps(dict(game=n, f=frame, case=name, pre=pre, d0=fin, team=fl >> 6 & 1, joy=fl >> 3 & 1,
                                                    run=exp, side=side, ok=ok, mul=mul, on=on, pend=pd,
                                                    log=log if not ok else None)) + "\n")
                            tally[(name != "random", ok)] += 1
                    e.unserialize(raw)
                    e.setw(PTR, RING)
                    e.run(1, hold=hold)
                    exp = run(log0, pend0 if v2 else 0)
                    got, pend1 = rolls(e), pending(e)
                    for pre, fin, a3, fl in got:
                        ok = pre is not None and read_log(e)[:len(log0)] == log0 and any(
                            fin in expect(pre, fl >> 6 & 1, fl >> 3 & 1, run(log0, pd if v2 else 0), on) for pd in {pend0, pend1})
                        tally[("pending", pend0)] += 1
                        side = "none" if exp is None else "against" if exp == (fl >> 6 & 1) else "other"
                        f.write(json.dumps(dict(game=n, f=frame, case="the game's own log", pre=pre, d0=fin, team=fl >> 6 & 1,
                                                joy=fl >> 3 & 1, run=exp, side=side, ok=ok, mul=mul, on=on, pend=pend0,
                                                pend1=pend1, logged=len(log0), log=log0 if not ok else None)) + "\n")
                        tally[("own", ok)] += 1
                frame += 1
        print(json.dumps(dict(game=n, frames=frame, calls=len(read_log(e)), tally={str(k): v for k, v in tally.items()})), flush=True)


def report(paths):
    for path in paths:
        R = [json.loads(line) for line in open(path)]
        split = sum(r["pre"] is None for r in R)       # checkagr begun in one video frame and rolled in the next: not checked
        R = [r for r in R if r["pre"] is not None]
        if split:
            print(f"  ({split} rolls left out: checkagr ran across two video frames, the d0 before the option not caught)")
        print(f"{Path(path).name}: {len(R)} rolls, option {'on' if R[0]['on'] else 'off'}, multiplier {R[0]['mul']}; wrong {sum(not r['ok'] for r in R)}")
        g = defaultdict(list)
        for r in R:
            g[(("own, pending" if r.get("pend") else "own log") if r["case"] == "the game's own log" else "random logs" if r["case"] == "random" else "set cases",
               r["side"], "person" if r["joy"] else "computer")].append(r)
        for k in sorted(g):
            v = g[k]
            ratios = Counter()
            for r in v:
                x = r["pre"] << r["joy"]
                ratios["x 1" if r["d0"] in (x, x >> 1) else f"about x {r['d0'] / x:.2f} or {2 * r['d0'] / x:.2f}"] += 1
            exact = sum(r["ok"] for r in v)
            print(f"  {k[0]:12s} {k[1]:8s} {k[2]:9s} {len(v):7d} rolls, as the rule gives {exact:7d}; d0 0-{max(r['d0'] for r in v)}")
        byc = defaultdict(lambda: [0, 0])
        for r in R:
            byc[r["case"]][0] += 1
            byc[r["case"]][1] += r["ok"]
        for c, (n, ok) in byc.items():
            print(f"     {c:48s} {ok:7d} of {n}")
        bad = [r for r in R if not r["ok"]][:5]
        for r in bad:
            print("   wrong:", r)


def variant(rom, out, args):
    b = bytearray(Path(rom).read_bytes())
    for a in args:
        if a.startswith("mul="):
            assert b[0x13E30:0x13E32] == b"\xC0\xFC"
            b[0x13E32:0x13E34] = int(a[4:]).to_bytes(2, "big")
        elif a.startswith("thr="):
            assert b[0x13CA8:0x13CAA] == b"\xB0\x7C"
            b[0x13CAA:0x13CAC] = int(a[4:]).to_bytes(2, "big")
        elif a == "delayed":
            assert b[0x13EC4:0x13EC8] == bytes.fromhex("08380002")
            b[0x13EC4:0x13EC8] = bytes.fromhex("6000001A")
    b[0x300:0x306] = bytes.fromhex("4E714E714E71")
    b[0x18E:0x190] = (sum(int.from_bytes(b[i:i + 2], "big") for i in range(0x200, len(b), 2)) & 0xFFFF).to_bytes(2, "big")
    Path(out).write_bytes(b)


def calls(pens):
    """A game's penalty entries as calls: one team's entries at the same time are one."""
    out = []
    for p in pens:
        k = (p["period"], p["secs"], p["team"])
        if not out or out[-1] != k:
            if k not in out[-3:]:
                out.append(k)
    return out


def games(paths):
    import statistics as S
    for path in paths:
        R = [json.loads(line) for line in open(path) if line.strip()]
        R = [r for r in R if not r.get("error")]
        tot, diff, long3, nxt, maxrun = [], [], [], Counter(), []
        for r in R:
            c = [k[2] for k in calls(r["penalties"])]
            tot.append(len(c))
            diff.append(abs(c.count(0) - c.count(1)))
            runs, i = [], 0
            while i < len(c):
                j = i
                while j < len(c) and c[j] == c[i]:
                    j += 1
                runs.append(j - i)
                i = j
            long3.append(sum(x >= 3 for x in runs))
            maxrun.append(max(runs, default=0))
            for i in range(2, len(c)):
                if c[i - 1] == c[i - 2]:
                    nxt[c[i] == c[i - 1]] += 1
        n = len(R)
        se = lambda v: S.stdev(v) / n ** 0.5 if n > 1 else 0
        same = nxt[True] / max(1, nxt[True] + nxt[False])
        print(f"{Path(path).stem}: {n} games; calls a game {S.mean(tot):.2f} +- {se(tot):.2f}; difference between the teams "
              f"{S.mean(diff):.2f} +- {se(diff):.2f}; runs of 3 or more a game {S.mean(long3):.3f} +- {se(long3):.3f}; longest run "
              f"{S.mean(maxrun):.2f}; after two in a row, the next against the same team {nxt[True]} of {nxt[True] + nxt[False]} "
              f"({same:.1%} +- {(same * (1 - same) / max(1, nxt[True] + nxt[False])) ** 0.5:.1%})")


if __name__ == "__main__":
    if sys.argv[1] == "d0":
        d0(sys.argv[2], sys.argv[3], int(sys.argv[4]), "pad" in sys.argv[5:])
    elif sys.argv[1] == "variant":
        variant(sys.argv[2], sys.argv[3], sys.argv[4:])
    elif sys.argv[1] == "report":
        report(sys.argv[2:])
    else:
        games(sys.argv[2:])
