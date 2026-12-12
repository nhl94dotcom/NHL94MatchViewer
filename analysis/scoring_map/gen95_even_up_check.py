"""NOSE4Web's "Even-up calls" on NHL '95 Genesis (2026-12-11; NHL 94's: gen_even_up_check.py, whose rule, CASES and
report this uses): after two or more calls in a row against one team, checkagr's range grows by half for that team's
players and shrinks to two thirds for the other team's, until the other team is called. On NHL '95 (and W18, a league
ROM built on it) checkagr is at $8996E: move.w #$32,d0; sub.b aggress(a3),d0; lsr.b #1,d0; mulu.w #$D,d0; then
btst #pfjoycon,pflags(a3) at $8997C, which the option replaces with a jsr to its 168 bytes (the same place as on
NHL 94: after the referee multiplier's mulu, before the person's doubling). The code reads the Penalty Summary
(PenSumLength $FFC196, entries of 4 bytes from $FFC198: time word, team | rule, player) from its end and the pending
calls (sflags9 $FFBF06: bit 1 home, bit 2 visitors), changes d0, does the btst itself and returns. The roll is the
jsr randomd0 ($7C63A) at $899B8; a checked player on a breakaway is rolled for again at $89A00 with a range of 3-8
(not logged here: the option has no say in it).

`ram ROM [FRAMES]`: the ROM as it is, a computer game: is the loggers' RAM ($FFDD00-$FFDFFF) ever written? (Free on
retail NHL '95 and W18 by gen95_ram_use_check.py; a build with more options may use it: run this first.)

`d0 ROM OUT.jsonl GAMES [pad]`: a scratch copy of ROM (written beside OUT) with two loggers in that RAM: the call at
$8997C goes through one that notes d0 and jumps on to the option's own code where it is (on a ROM without the option:
does the btst itself), and the jsr randomd0 at $899B8 through one that notes the final d0, the player a3 and his
pflags. The computer plays itself (gen95_ref_cvc's setup: 5-minute periods, penalties on except offsides, line changes
off; every skater's working Aggression held low and varied so calls come often); `pad`: pad 1 chases the puck pressing
C and B (in play only), so a person's players are rolled for too. Every frame the state is kept in memory; on a frame
with a roll, the frame is first played again from that state with the Penalty Summary and the two pending bits
overwritten by each of gen_even_up_check's CASES (the outcome given by hand) and by random logs (the outcome from its
run(), the rule in words), and each roll's d0 compared with what the rule gives from the d0 before the option: x 3/2
(d0 + d0 / 2) against the run's team, x 2 / 3 for the other, unchanged with no run; then doubled for a person's
player, and halved or not by the puck. Then the frame is played as it was, with the game's own log. Lines with "ev"
note each pending bit as it is set and cleared and each growth of the Penalty Summary (was the clock stopped, which
bits were pending the frame before): is a call logged only at the whistle, and is its bit still set then? NHL94_EVEN_FRAMES=N stops each game after N frames.

`report OUT.jsonl ...`: gen_even_up_check's report, then the pending / logged events.

python gen95_even_up_check.py ram ROM [FRAMES]   |   d0 ROM OUT.jsonl GAMES [pad]   |   report OUT.jsonl ..."""
import json
import os
import random
import sys
import time
from collections import Counter
from pathlib import Path

import lowload
from gen_even_up_check import CASES, H, V, expect, run
from gen_even_up_check import report as report94

OPTPEN, SEED, CONT1, CONT2, GSP, CLOCK, GMODE, SFLAGS = 0xCC5A, 0xCC6A, 0xBF4C, 0xBF4E, 0xC020, 0xC022, 0xBEF0, 0xBEF2
BASE, SZ, PENS, DELAYED = 0xAC62, 0x80, 0xC196, 0xBF06
HOOK, ROLL = 0x8997C, 0x899B8
STUB_A, STUB_B, PTR, RING, RAM_END = 0xDD00, 0xDD40, 0xDE00, 0xDE10, 0xE000
ORIG = bytes.fromhex("082B00030062")


def scratch(rom, out):
    b = bytearray(Path(rom).read_bytes())
    on = bytes(b[HOOK:HOOK + 2]) == b"\x4E\xB9"
    assert on or bytes(b[HOOK:HOOK + 6]) == ORIG, b[HOOK:HOOK + 6].hex()
    assert b[HOOK - 4:HOOK - 2] == b"\xC0\xFC" and b[ROLL:ROLL + 2] == b"\x4E\xB9", "not NHL '95's checkagr"
    hack = int.from_bytes(b[HOOK + 2:HOOK + 6], "big") if on else None
    rnd = int.from_bytes(b[ROLL + 2:ROLL + 6], "big")
    v2 = on and DELAYED.to_bytes(2, "big") in bytes(b[hack:hack + 200])      # the form that reads the pending calls
    b[HOOK:HOOK + 6] = bytes.fromhex("4EB8") + STUB_A.to_bytes(2, "big") + bytes.fromhex("4E71")     # jsr (STUB_A).w ; nop
    b[ROLL:ROLL + 6] = bytes.fromhex("4EB8") + STUB_B.to_bytes(2, "big") + bytes.fromhex("4E71")     # jsr (STUB_B).w ; nop
    b[0x18E:0x190] = (sum(int.from_bytes(b[i:i + 2], "big") for i in range(0x200, len(b), 2)) & 0xFFFF).to_bytes(2, "big")
    p = Path(out).parent / (Path(rom).stem + "_logged.bin")
    p.write_bytes(b)
    ptr = PTR.to_bytes(2, "big").hex()
    head = "2F08" "3078" + ptr                                 # move.l a0,-(sp) ; movea.w (PTR).w,a0
    tail = "31C8" + ptr + "205F"                               # move.w a0,(PTR).w ; movea.l (sp)+,a0
    a = bytes.fromhex(head + "30FCAAAA" "30C0" + tail) + (b"\x4E\xF9" + hack.to_bytes(4, "big") if on else ORIG + b"\x4E\x75")
    bb = bytes.fromhex(head + "30FCBBBB" "30C0" "30CB" "30EB0062" + tail) + b"\x4E\xF9" + rnd.to_bytes(4, "big")
    assert len(a) <= STUB_B - STUB_A and len(bb) <= PTR - STUB_B
    return p, on, v2, int.from_bytes(b[HOOK - 2:HOOK], "big"), a, bb


def stubs(e, a, bb):
    for base, code in ((STUB_A, a), (STUB_B, bb)):
        for i, v in enumerate(code):
            e.setb(base + i, v)
    e.setw(PTR, RING)


def intact(e, a, bb):
    return all(e.b(STUB_A + i) == v for i, v in enumerate(a)) and all(e.b(STUB_B + i) == v for i, v in enumerate(bb))


def rolls(e):
    """The ring's records since the last call: (d0 before the option, final d0, a3, pflags) per checkagr."""
    end, a, out, pre = e.w(PTR), RING, [], None
    assert RING <= end < RAM_END - 8, hex(end)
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


def start(e, n):
    """gen95_ref_cvc's way into a game: Game Setup, 5-minute periods, penalties on except offsides, line changes off."""
    import gen95_fight_check as F
    F.to_setup(e)
    e.setb(F.ROW + 3, 0)
    e.setb(F.ROW + 6, 2)
    e.setb(F.ROW + 7, 1)
    e.run(6, hold=["START"]); e.run(300); e.run(6, hold=["START"]); e.run(60); e.run(1800)
    for _ in range(6):
        e.run(6, hold=["START"]); e.run(300)
    e.setl(SEED, (0x2545F491 * (n + 1)) & 0xFFFFFFFF or 1)


def computer(e, pad=False):
    if not pad:
        e.setw(CONT1, 0)
    e.setw(CONT2, 0)
    mine = {k for k in range(12) if e.b(BASE + SZ * k + 0x62) & 8} if pad else set()
    side = {k // 6 for k in mine}
    for k in range(12):
        if k // 6 not in side:
            e.setb(BASE + SZ * k + 0x62, e.b(BASE + SZ * k + 0x62) & ~8)


def ram(rom, frames):
    from emu import Emu
    lowload.gentle()
    e = Emu(str(rom))
    import gen95_fight_check as F
    F.to_setup(e)
    ref = [e.b(a) for a in range(STUB_A, RAM_END)]
    start(e, 0)
    changed, f, still, last = set(), 0, 0, None
    while e.w(GSP) < 3 and f < frames:
        if f % 60 == 0:
            computer(e)
            c = e.w(CLOCK)
            still = still + 1 if c == last else 0
            last = c
            if f % 3600 == 0:
                lowload.breathe()
        e.run(2, hold=["START"] if still >= 8 and f % 60 < 2 else [])
        f += 2
        changed |= {a for i, a in enumerate(range(STUB_A, RAM_END)) if e.b(a) != ref[i]}
    print(f"{Path(rom).name}: {f} frames, period {e.w(GSP)}, calls logged {e.w(PENS) // 4}; bytes of "
          f"$FF{STUB_A:04X}-$FF{RAM_END - 1:04X} changed since Game Setup: {len(changed)}"
          + (f" (first ${min(changed):04X}, last ${max(changed):04X})" if changed else "")
          + f"; values there: {sorted(set(ref))[:6]}")


def d0(rom, out, games, pad):
    from emu import Emu
    lowload.gentle()
    p, on, v2, mul, a, bb = scratch(rom, out)
    rng = random.Random(95)
    cap = int(os.environ.get("NHL94_EVEN_FRAMES") or 60 * 60 * 40)
    import gen95_fight_check as F
    e = Emu(str(p))                                          # one per process: each game starts from its power-on state
    power = e.serialize()
    for n in range(games):
        t0 = time.time()
        e.unserialize(power)
        F.to_setup(e)
        assert all(e.b(x) == e.b(STUB_A) for x in range(STUB_A, RAM_END)), "the loggers' RAM is in use at Game Setup"
        stubs(e, a, bb)
        e.unserialize(e.serialize())                         # the loggers survive a state
        assert intact(e, a, bb)
        e.setb(F.ROW + 3, 0)
        e.setb(F.ROW + 6, 2)
        e.setb(F.ROW + 7, 1)
        e.run(6, hold=["START"]); e.run(300); e.run(6, hold=["START"]); e.run(60); e.run(1800)
        for _ in range(6):
            e.run(6, hold=["START"]); e.run(300)
        assert intact(e, a, bb), "the loggers were overwritten on the way into the game"
        rolls(e)
        e.setl(SEED, (0x2545F491 * (n + 1)) & 0xFFFFFFFF or 1)
        print(json.dumps(dict(game=n, rom=Path(rom).name, on=on, v2=v2, mul=mul, optpen=e.w(OPTPEN), cont=[e.w(CONT1), e.w(CONT2)],
                              period=e.w(GSP), clock=e.w(CLOCK))), flush=True)
        frame, still, last, tally = 0, 0, None, Counter()
        with open(out, "a") as f:
            while e.w(GSP) < 3 and frame < cap:
                if frame % 60 == 0:
                    computer(e, pad)
                    c = e.w(CLOCK)
                    still = still + 1 if c == last else 0
                    last = c
                    assert intact(e, a, bb), "the loggers were overwritten in the game"
                    if frame % 3600 == 0:
                        lowload.breathe()
                for k in range(12):
                    e.setb(BASE + SZ * k + 0x73, 14 + 2 * k)            # working Aggression: ranges 18 x mul down to 7 x mul
                hold = ["START"] if still >= 8 and frame % 60 < 2 else []
                if pad and not hold and not e.w(SFLAGS) & 0x100 and not e.w(GMODE) & 0x100:    # clock running, not paused
                    me = next((k for k in range(12) if e.b(BASE + SZ * k + 0x62) & 8), None)
                    if me is not None:
                        dx = e.sw(BASE + SZ * 14) - e.sw(BASE + SZ * me)
                        dy = e.sw(BASE + SZ * 14 + 0x14) - e.sw(BASE + SZ * me + 0x14)
                        hold = (["RIGHT"] if dx > 6 else ["LEFT"] if dx < -6 else []) + (["UP"] if dy > 6 else ["DOWN"] if dy < -6 else [])
                        if frame % 16 < 3:
                            hold.append("C" if frame % 32 < 16 else "B")
                raw, log0, pend0 = e.serialize(), read_log(e), pending(e)
                stopped0 = bool(e.w(GMODE) & 0x100)
                e.run(1, hold=hold)
                got = rolls(e)
                if got:
                    trials = [(name, log, pd, exp) for name, (log, pd, exp) in CASES.items()]
                    for _ in range(8):
                        ln = rng.choice([2, 2, 3, 3, 4, 5, 6, 8, 12, 30, 59])
                        times = sorted((rng.randrange(3) << 14 | rng.randrange(0, 300, rng.choice([1, 1, 40]))) for _ in range(ln))
                        log = [(t, rng.choice([H, V, H, V, 0x24, 0xA4, 0x26, 0xA6])) for t in times]
                        pd = rng.choice([0, 0, 0, 2, 4, 6])
                        log = log[:rng.choice([len(log), len(log), 1, 0])] if pd else log
                        trials.append(("random", log, pd, run(log, pd)))
                    for name, log, pd, exp in trials:
                        if on and not v2 and pd:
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
                            tally[f"{'set' if name != 'random' else 'random'} {'ok' if ok else 'WRONG'}"] += 1
                    e.unserialize(raw)
                    e.setw(PTR, RING)
                    e.run(1, hold=hold)
                    exp = run(log0, pend0 if v2 else 0)
                    got, pend1 = rolls(e), pending(e)
                    for pre, fin, a3, fl in got:
                        ok = pre is not None and read_log(e)[:len(log0)] == log0 and any(
                            fin in expect(pre, fl >> 6 & 1, fl >> 3 & 1, run(log0, pd if v2 else 0), on) for pd in {pend0, pend1})
                        side = "none" if exp is None else "against" if exp == (fl >> 6 & 1) else "other"
                        f.write(json.dumps(dict(game=n, f=frame, case="the game's own log", pre=pre, d0=fin, team=fl >> 6 & 1,
                                                joy=fl >> 3 & 1, run=exp, side=side, ok=ok, mul=mul, on=on, pend=pend0,
                                                pend1=pend1, logged=len(log0), log=log0 if not ok else None)) + "\n")
                        tally[f"own {'ok' if ok else 'WRONG'}" + (" (a call pending)" if pend0 else "") + (" person" if fl & 8 else "")] += 1
                pend1, log1 = pending(e), read_log(e)
                if pend1 & ~pend0:
                    f.write(json.dumps(dict(ev="pending", game=n, f=frame, bits=pend1, was=pend0, stopped=stopped0,
                                            logged=len(log0))) + "\n")
                if pend0 & ~pend1:
                    f.write(json.dumps(dict(ev="cleared", game=n, f=frame, bits=pend1, was=pend0, stopped=stopped0,
                                            stopped1=bool(e.w(GMODE) & 0x100), logged=len(log1))) + "\n")
                if len(log1) != len(log0):
                    f.write(json.dumps(dict(ev="logged", game=n, f=frame, n0=len(log0), n1=len(log1), new=log1[len(log0):],
                                            pend0=pend0, pend1=pend1, stopped0=stopped0, stopped1=bool(e.w(GMODE) & 0x100),
                                            period=e.w(GSP), clock=e.w(CLOCK))) + "\n")
                frame += 1
        print(json.dumps(dict(game=n, frames=frame, period=e.w(GSP), calls=len(read_log(e)), seconds=round(time.time() - t0),
                              tally=dict(sorted(tally.items())))), flush=True)


def report(paths):
    import tempfile
    for path in paths:
        rows = [json.loads(line) for line in open(path)]
        ev = [r for r in rows if "ev" in r]
        with tempfile.TemporaryDirectory() as d:             # gen_even_up_check's report, on the rolls alone
            q = Path(d) / Path(path).name
            q.write_text("".join(json.dumps(r) + "\n" for r in rows if "ev" not in r))
            report94([q])
        R = [r for r in rows if "ev" not in r and r["pre"] is not None]
        for who, joy in (("computer", 0), ("person", 1)):
            v = [r for r in R if r["joy"] == joy]
            kinds = Counter(("own log" if r["case"] == "the game's own log" else "random logs" if r["case"] == "random" else
                             "pending cases" if r["pend"] else "set cases") for r in v)
            bad = Counter(("own log" if r["case"] == "the game's own log" else "random logs" if r["case"] == "random" else
                           "pending cases" if r["pend"] else "set cases") for r in v if not r["ok"])
            print(f"  {who}: " + "; ".join(f"{k} {n} rolls, wrong {bad[k]}" for k, n in sorted(kinds.items())))
        own = [r for r in R if r["case"] == "the game's own log"]
        print(f"  own log: {sum(bool(r['pend']) for r in own)} rolls with a call pending, {sum(r['run'] is not None for r in own)} with a run on")
        lg, pe = [r for r in ev if r["ev"] == "logged"], [r for r in ev if r["ev"] == "pending"]
        grew = [r for r in lg if r["n1"] > r["n0"]]
        print(f"  events: a pending bit set {len(pe)} times ({sum(r['stopped'] for r in pe)} with the clock stopped); the Penalty "
              f"Summary grew {len(grew)} times ({sum(r['n1'] - r['n0'] for r in grew)} entries): clock stopped the frame before "
              f"{sum(r['stopped0'] for r in grew)}, a call pending the frame before {sum(bool(r['pend0']) for r in grew)}, "
              f"pending bits cleared on that frame {sum(bool(r['pend0']) and not r['pend1'] for r in grew)}")
        cl = [r for r in ev if r["ev"] == "cleared"]
        if cl:
            gaps = sorted(r["f"] - max(x["f"] for x in grew if x["game"] == r["game"] and x["f"] <= r["f"]) for r in cl
                          if any(x["game"] == r["game"] and x["f"] <= r["f"] for x in grew))
            print(f"  a pending bit cleared {len(cl)} times, {sum(r['stopped'] for r in cl)} with the clock stopped the frame before, "
                  f"{sum(r['stopped1'] for r in cl)} still stopped after; frames after the Penalty Summary last grew: {gaps}")
        last = lambda L, r: max((x["f"] for x in L if x["game"] == r["game"] and x["f"] < r["f"]), default=-1)
        both = [r for r in own if r["pend"] and last(grew, r) > last(pe, r)]      # logged since the bit was last set
        print(f"  own-log rolls with the pending call already in the Penalty Summary and its bit still set (the call counted "
              f"twice by the option): {len(both)}" + (f", {sum(r['side'] != 'none' for r in both)} of them with a run on, at frames "
              f"{sorted({(r['game'], r['f']) for r in both})[:12]}" if both else ""))
        for r in grew:
            before = [p for p in pe if p["game"] == r["game"] and p["f"] <= r["f"]]
            first = min((p["f"] for p in before if p["f"] > max([x["f"] for x in grew if x["game"] == r["game"] and x["f"] < r["f"]], default=-1)), default=None)
            print(f"     game {r['game']} frame {r['f']}: +{r['n1'] - r['n0']} {[(hex(t), hex(c)) for t, c in r['new']]}, pending before "
                  f"{r['pend0']}, stopped before {r['stopped0']}" + (f", first pending bit {r['f'] - first} frames earlier" if first is not None else ", no pending bit seen first"))


if __name__ == "__main__":
    if sys.argv[1] == "ram":
        ram(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 60 * 60 * 40)
    elif sys.argv[1] == "d0":
        d0(sys.argv[2], sys.argv[3], int(sys.argv[4]), "pad" in sys.argv[5:])
    elif sys.argv[1] == "report":
        report(sys.argv[2:])
