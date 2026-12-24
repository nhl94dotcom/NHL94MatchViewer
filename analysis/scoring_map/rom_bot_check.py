"""Checks of the ROM bot (docs/ROM_BOT_PLAN.md; builds by rom_bot_build.py perfprobe,speed,rombot).

control BOT_ROM OUT_ROM [delay]: the same build with every hook undone (pad 2 read as in the original), at the same
  addresses. delay: the original plus empty instructions that take as long as the hooks do when the bot is off. Timing
  alone moves the game (which frame's buttons a loop reads, late loops), so the bot's ROM is held against this one.
off_a CONTROL_HV OUT.pkl GAME cpu|two: a game on the control (both ROMs first through gen_speed_check.py hv: dice from
  the frame count), pads off or two people pressing at random; every 600 frames the state, and every loop's log.
off_b BOT_HV IN.pkl: the bot's ROM from the same states with the same presses: the loops must be the same.
ways ROM FOLDER demo|home|away|together|two|names|lines|playoffs|shootout: that way into a game, who has the pads, START
  on each pad.
penalty_shots ROM FOLDER person|bot GAME: penalty shots awarded, that side shooting.
play ROM OUT.json GAME [cpu]: a one-player game (pad 1 idle) from power-on, the bot joining by itself (cpu: nobody on a
  pad, for the cost without it). Every decision is worked out again in Python from the block the reader made; the block
  against the skaters' records; the buttons the game took from pad 2 against the bot's; the raster lines a decision took.
report OUT.json ..."""
import json
import pickle
import random
import sys
import zlib
from collections import Counter
from pathlib import Path

import gen_ot_check as G
import gen_speed_check as S
import lowload
from cvc_record import teams_for
from emu import Emu

RB = 0xDEF2 + 0x722
OBJ, CONT = 0xB04A, 0xC328


def symbols(path):
    b, i, out = Path(path).read_bytes(), 8, {}
    while i + 6 <= len(b):
        a, n = int.from_bytes(b[i:i + 4], "little"), b[i + 5]
        out[b[i + 6:i + 6 + n].decode("latin-1")] = a
        i += 6 + n
    return out


def ram_names(rom):
    """lj2 and OptNOP, from the code that reads them (ReadJoy2; FigureJoy's table of pads)."""
    b, sym = Path(rom).read_bytes(), symbols(Path(rom).with_suffix(".sym"))
    q = sym["readjoy2"]
    assert b[q + 8:q + 10] == b"\x34\x38"
    at = [i for i in range(sym["figurejoy"], sym["figurejoy"] + 0x400, 2)
          if b[i:i + 2] == b"\x30\x38" and b[i + 4:i + 8] == bytes.fromhex("e54041fa")]
    assert len(at) == 1
    return dict(lj2=int.from_bytes(b[q + 10:q + 12], "big"), OptNOP=int.from_bytes(b[at[0] + 2:at[0] + 4], "big"))


def control(rom, out, delay=""):
    b = bytearray(Path(rom).read_bytes())
    sym = symbols(Path(rom).with_suffix(".sym"))
    be = lambda n: sym[n.lower()].to_bytes(4, "big")
    def put(old, new, n):
        assert len(old) == len(new) and b.count(old) == n, (old.hex(), b.count(old))
        b[:] = b.replace(old, new)
    put(b"\x4e\xb9" + be("RomBotFrame"), b"\x4e\xb9" + be("PenaltyManager"), 1)
    put(b"\x4e\xf9" + be("RomBotJoin"), bytes.fromhex("4cdf030f4e75"), 1)
    stub = 0x16FF00
    assert set(b[stub:stub + 16]) == {0xFF}
    put(b"\x4e\xb9" + be("RomBotJoy2"), b"\x4e\xb9" + stub.to_bytes(4, "big"), 2)
    b[stub:stub + 10] = b"\x4e\xb9" + be("ReadJoy2") + bytes.fromhex("78024e75")
    if delay:                                        # only the time the hooks take when off, in empty instructions
        nop, skip = b"\x4e\x71", b"\x60\x02\x4e\x71"      # 4 cycles; bra over one nop, 10
        a = 0x16FF40                                 # RomBotFrame when off: 98 cycles before its jmp
        code = skip + nop * 22 + b"\x4e\xf9" + be("PenaltyManager")
        b[a:a + len(code)] = code
        put(b"\x4e\xb9" + be("PenaltyManager"), b"\x4e\xb9" + a.to_bytes(4, "big"), 1)
        code = skip + nop * 5 + b"\x4e\xb9" + be("ReadJoy2") + bytes.fromhex("78024e75")      # RomBotJoy2: 30 more
        b[stub:stub + len(code)] = code
    human, c2 = (RB + 2).to_bytes(2, "big"), (0xC32A).to_bytes(2, "big")
    put(b"\xb0\x78" + human, b"\xb0\x78" + c2, 3)
    i = b.index(b"\x4a\x78" + human)
    b[i + 2:i + 4] = c2
    assert b"\x4a\x78" + human not in b[:0x100000]
    Path(out).write_bytes(b)
    Path(out).with_suffix(".sym").write_bytes(Path(rom).with_suffix(".sym").read_bytes())
    print("control written:", Path(out).name)


def presses(seed, k):
    """Two people pressing at random: a direction and buttons, each held some frames."""
    out = []
    for pad in (1, 2):
        r = random.Random(f"{seed}/{pad}/{k // 9}")
        d = r.choice([[], ["UP"], ["DOWN"], ["LEFT"], ["RIGHT"], ["UP", "LEFT"], ["DOWN", "RIGHT"]])
        r = random.Random(f"{seed}/{pad}/b{k // 5}")
        out.append(d + (r.choice([["B"], ["C"], ["A"]]) if r.random() < .25 else []))
    return out


def window(e, c, two, f0):
    """600 frames from a state: every loop's log."""
    log, n0 = {}, e.w(S.PROBE + 6)
    for k in range(S.WINDOW):
        if not two and (f0 + k) % 60 == 0:
            S.pads_off(e)
        h1, h2 = presses(f0, k) if two else ([], [])
        e.run(1, hold=h1, hold2=h2)
        n = e.w(S.PROBE + 6)
        log.update(S.ring(e, n0, n))
        n0 = n
    return log


PLAYMODE, TEAM1, TEAM2, PERLEN, GOALIE, RECORDS, PENALTIES, LINES = (0xD048 + o for o in (0, 4, 6, 8, 10, 12, 14, 16))


def begin(rom, game, folder, nop, seed=True, **options):
    """Power-on to Game Setup, the options set there, START until play. nop: Players (0 demo, 1 home, 2 away, 3 both
    home, 4 one each)."""
    sym = ram_names(rom)
    assert sym["OptNOP"] == PLAYMODE + 2
    folder.mkdir(parents=True, exist_ok=True)
    e = Emu(rom)
    e.run(600)
    for _ in range(5):
        e.run(4, hold=["START"])
        e.run(260)
    h, a = teams_for(game)
    want = {PLAYMODE: 0, sym["OptNOP"]: nop, TEAM1: h, TEAM2: a, PERLEN: 0, RECORDS: 1, PENALTIES: 2, LINES: 1}
    want.update({globals()[k]: v for k, v in options.items()})
    for addr, v in want.items():
        e.setw(addr, v)
    e.screenshot(folder / "setup.png")
    if seed:
        n = e.w(S.PROBE + 6)
        for _ in range(60):                          # START until the game's loop runs
            e.run(4, hold=["START"])
            e.run(116)
            if e.w(S.PROBE + 6) - n > 100:
                break
        else:
            raise AssertionError("never got into play")
        e.screenshot(folder / f"start_{nop}.png")
        e.setl(0xD066, (0x2545F491 * (game + 1)) & 0xFFFFFFFF or 1)
    return e, sym


class Breaks:
    """START when the game's loop has stood still for two seconds: the breaks' menus."""
    def __init__(self, e):
        self.e, self.n, self.still = e, e.w(S.PROBE + 6), 0

    def hold(self):
        n = self.e.w(S.PROBE + 6)
        self.still = 0 if n != self.n else self.still + 1
        self.n = n
        return ["START"] if self.still >= 120 and self.still % 60 < 4 else []


def off_a(rom, out, game, kind):
    lowload.gentle()
    two = kind == "two"
    e, _ = begin(rom, game, Path(out).parent / "setup" / Path(out).stem, 4 if two else 1)
    keep, f, br = [], 0, Breaks(e)
    while len(keep) < 26 and f < 40000 and e.w(0xC466) < 3:
        c = dict(frame=f, state=zlib.compress(e.serialize(), 1), two=two)
        c["log"] = window(e, c, two, f)
        c["teams"] = [e.w(CONT), e.w(CONT + 2)]
        f += S.WINDOW
        if len(c["log"]) > 500:
            keep.append(c)
        else:                                        # a break
            for _ in range(400):
                e.run(1, hold=br.hold())
        lowload.breathe()
    pickle.dump(keep, open(out, "wb"))
    print(Path(out).name, len(keep), "windows, pads on teams", Counter(tuple(c["teams"]) for c in keep), flush=True)


def off_b(rom, src):
    lowload.gentle()
    e, tot = Emu(rom), Counter()
    e.run(60)
    for c in pickle.load(open(src, "rb")):
        e.unserialize(zlib.decompress(c["state"]))
        log = window(e, c, c["two"], c["frame"])
        both = sorted(set(log) & set(c["log"]))
        bad = next((k for k in both if log[k] != c["log"][k]), None)
        tot["loops the same"] += len(both) if bad is None else both.index(bad)
        tot["the same to the end" if bad is None else "apart from a late loop" if log[bad][0] != c["log"][bad][0]
            else "apart with the same loop count"] += 1
        lowload.breathe()
    print(Path(src).name, dict(tot), flush=True)


def steer(dx, dy):
    if abs(dx) <= 4 and abs(dy) <= 4:
        return 0
    p = 0
    if 2 * abs(dx) > abs(dy):
        p |= 8 if dx >= 0 else 4
    if 2 * abs(dy) > abs(dx):
        p |= 1 if dy >= 0 else 2
    return p


def brain(sk, puck, me, carrier):
    """RomBotBrain in Python."""
    if not 0 <= me <= 11:
        return 0
    m = sk[me]
    tx, ty = (0, 264 if m[6] & 0x80 else -264) if carrier == me else puck[:2]
    return steer(tx - m[0], ty - m[1])


def block(e):
    a, sk = RB + 32, []
    for k in range(12):
        q = a + 16 * k
        sk.append([e.sw(q), e.sw(q + 2), e.sw(q + 4), e.sw(q + 6), e.w(q + 8), e.b(q + 10), e.b(q + 12), e.b(q + 11),
                   e.b(q + 13), e.b(q + 14), e.b(q + 15)])
    q = a + 192
    return sk, [e.sw(q + 2 * i) for i in range(6)]


def records(e):
    sk = []
    for k in range(12):
        q = OBJ + 0x80 * k
        sk.append([e.sw(q), e.sw(q + 0x14), e.sw(q + 0x28), e.sw(q + 0x2A), e.w(q + 0x58), e.b(q + 0x35), e.b(q + 0x62),
                   e.b(q + 0x55), e.b(q + 0x76), e.b(q + 0x6C), e.b(q + 0x67)])
    q = OBJ + 0x80 * 14
    return sk, [e.sw(q + o) for o in (0, 0x14, 0x18, 0x28, 0x2A, 0x5E)]


def play(rom, out, game, kind="bot"):
    lowload.gentle()
    out = Path(out)
    e, sym = begin(rom, game, out.parent / "setup" / out.stem, 1)
    lj2 = sym["lj2"]
    tot, lines, loops = Counter(), [], Counter()
    f, n0, p0, vs0, rec = 0, e.w(RB + 4), e.w(S.PROBE + 6), None, records(e)
    pad0, wrong, br = e.b(RB + 1), [], Breaks(e)
    whole = False                                    # the last loop had ended when the frame did
    while f < 45000 and e.w(0xC466) < 3:
        if kind == "cpu" and f % 60 == 0:
            S.pads_off(e)
        e.run(1, hold=br.hold())
        f += 1
        if f % 600 == 0:
            lowload.breathe()
        n, p = e.w(RB + 4), e.w(S.PROBE + 6)
        if p != p0:
            vs = e.w(S.PROBE)
            if (p - p0) & 0xFFFF == 1 and vs0 is not None and not e.b(0xFFF7) and not e.b(0xC2EA) & 1:
                loops[(vs - vs0) & 0xFFFF] += 1
            p0, vs0 = p, vs
        new = records(e)
        if n != n0:
            if (n - n0) & 0xFFFF == 1:
                sk, puck = block(e)
                me, carrier, pad = e.sw(RB + 6), e.sw(RB + 8), e.b(RB + 1)
                tot["decisions"] += 1
                ok = brain(sk, puck, me, carrier) == pad
                tot["buttons as Python's"] += ok
                if not ok and len(wrong) < 5:
                    wrong.append([sk[me] if 0 <= me < 12 else None, puck, me, carrier, pad])
                if whole:
                    tot["block to compare"] += 1
                    tot["block as the records"] += (sk, puck) == rec
                if 0 <= me < 12 and p == e.w(S.PROBE + 6) and not e.b(0xFFF7):
                    tot["his turn came"] += 1
                    tot["the game took his buttons"] += e.w(lj2) & 0xFF in (pad, pad0)
                    tot["the game took this loop's"] += e.w(lj2) & 0xFF == pad
                    tot["has the puck"] += carrier == me
                    tot["near the puck"] += abs(sk[me][0] - puck[0]) + abs(sk[me][1] - puck[1]) < 40
                    tot["on the bot's team"] += (me >= 6) + 1 == e.w(RB + 14)
                    if not tot["his turn came"] % 7:
                        lines.append((S.line(e.w(RB + 12)) - S.line(e.w(RB + 10))) % 262)
                pad0 = pad
            else:
                tot["frames with more than one decision"] += 1
            n0 = n
        rec = new
        whole = e.w(S.PROBE + 10) == e.w(S.PROBE)      # no loop under way: the running loop's start is the finished one's
        if f in (900, 1500) or f == 2400:
            e.screenshot(out.parent / "setup" / out.stem / f"f{f}.png")
    res = dict(rom=Path(rom).stem, kind=kind, game=game, frames=f, period=e.w(0xC466), on=e.b(RB), teams=[e.w(CONT), e.w(CONT + 2)],
               human=e.w(RB + 2), tot=tot, wrong=wrong, lines=lines, loops={str(k): v for k, v in loops.items()},
               goals=[e.w(0xC6DA), e.w(0xCA3E)], shots=[e.w(0xC6CE), e.w(0xCA32)], checks=[e.w(0xC6DE), e.w(0xCA42)])
    out.write_text(json.dumps(res))
    print(out.stem, "done", flush=True)


WAYS = dict(demo=(0, {}), home=(1, {}), away=(2, {}), together=(3, {}), two=(4, {}), names=(1, dict(RECORDS=0)),
            lines=(1, dict(LINES=0)), playoffs=(7, dict(PLAYMODE=2)), playoffs_two=(4, dict(PLAYMODE=2)), shootout=(1, dict(PLAYMODE=4)))


def ways(rom, out, name):
    """One way into a game: who has the pads, then a minute of play with pictures; pad 2's START and pad 1's pause."""
    lowload.gentle()
    nop, opts = WAYS[name]
    folder = Path(out) / name
    e, _ = begin(rom, 3, folder, nop, seed=False, **opts)
    n, shots = e.w(S.PROBE + 6), []
    for k in range(40):
        e.run(4, hold=["START"])
        e.run(150)
        e.screenshot(folder / f"way{k:02d}.png")
        if (e.w(S.PROBE + 6) - n) & 0xFFFF > 60:
            break
    a = e.w(S.PROBE + 6)
    e.run(30)
    if e.w(S.PROBE + 6) == a:                        # the last START paused it
        e.run(4, hold=["START"])
        e.run(200)
    c0, p0 = e.w(RB + 4), e.w(S.PROBE + 6)
    e.run(900)
    line = [name, f"screens {k + 1}", "bot on" if e.b(RB) else "bot off", "teams", e.w(CONT), e.w(CONT + 2), "person on pad 2",
            e.w(RB + 2), "decisions", (e.w(RB + 4) - c0) & 0xFFFF, "of loops", (e.w(S.PROBE + 6) - p0) & 0xFFFF]
    e.screenshot(folder / "play.png")
    a = e.w(S.PROBE + 6)
    e.run(6, hold2=["START"])
    e.run(200)
    line += ["| pad 2's START: loops in 206 frames", (e.w(S.PROBE + 6) - a) & 0xFFFF]
    if (e.w(S.PROBE + 6) - a) & 0xFFFF < 150:
        e.run(4, hold2=["START"])
        e.run(200)
    a = e.w(S.PROBE + 6)
    e.run(6, hold=["START"])
    e.run(200)
    line += ["| pad 1's:", (e.w(S.PROBE + 6) - a) & 0xFFFF]
    e.screenshot(folder / "pause.png")
    e.run(4, hold=["START"])
    e.run(200)
    a = e.w(S.PROBE + 6)
    e.run(300)
    line += ["| after it, in 300:", (e.w(S.PROBE + 6) - a) & 0xFFFF]
    print(*line, flush=True)


def penalty_shots(rom, out, shooter, game):
    """Penalty shots awarded in a one-player game (gen_bot_penshot_test's foul): person or bot shooting. Does the game
    get through it and back to play, and which skater does the bot have?"""
    import ps_fixes_test as F
    import ps_table_test as P
    lowload.gentle()
    folder = Path(out) / f"ps_{shooter}{game}"
    e, _ = begin(rom, int(game), folder, 1)
    base = None
    for f in range(6000):                            # open play, a skater with the puck
        e.run(1)
        if f > 700 and not e.w(0xC2EA) & 0x0D00 and not e.w(0xC2EA) & 0x0D and 0 < (e.w(OBJ + 0x80 * 14 + 0x60) >> 8) + 1 < 12:
            break
    S.pads_off(e)                                    # the computer on both sides until the foul
    e.run(60)
    base = e.serialize()
    P.AWAY = shooter == "bot"
    got = 0
    for i in range(12):
        e.unserialize(base)                          # another moment each time, the computer playing itself
        S.pads_off(e)
        for _ in range(1500):
            e.run(1)
            if _ > 240 and not e.w(0xC2EA) & 0x0D0D and e.b(OBJ + 0x80 * 14 + 0x60) == 0:
                break
        base = e.serialize()
        r = F.award(e, base, random.Random(7000 + 31 * i))
        if r is None:
            continue
        e.setw(CONT, 1)                              # the pads back at the award
        e.setw(CONT + 2, 2)
        on = [e.b(RB), e.w(CONT), e.w(CONT + 2)]
        if F.run_until(e, lambda: e.w(P.BA_PS_FLAGS) & F.UNDERWAY, 3000) is None:
            print(shooter, i, "awarded, never under way", on)
            continue
        got += 1
        who, n0, f, sc = Counter(), e.w(RB + 4), 0, [e.w(0xC6DA), e.w(0xCA3E)]
        while e.w(P.BA_PS_FLAGS) & F.UNDERWAY and f < 3000:
            me = e.sw(RB + 6)
            who["goalie" if 0 <= me < 12 and e.b(OBJ + 0x80 * me + 0x35) == 0 else "shooter" if me == e.w(P.BA_SKTR) else "none" if me < 0 else "other"] += 1
            e.run(1)
            f += 1
            if f == 60:
                e.screenshot(folder / f"ps{i}.png")
        clock, back = e.w(0xC468), None
        br = Breaks(e)
        for k in range(3000):
            e.run(1, hold=br.hold())
            if e.w(0xC468) != clock:
                back = k
                break
        print(shooter, "shoots", i, "bot on, teams", on, "under way", f, "frames; the bot's skater", dict(who), "decisions",
              (e.w(RB + 4) - n0) & 0xFFFF, "goal" if [e.w(0xC6DA), e.w(0xCA3E)] != sc else "no goal",
              "| play again after", back, "frames, bot on", e.b(RB), "teams", e.w(CONT), e.w(CONT + 2), flush=True)
        lowload.breathe()
        if got >= 2:
            break


def report(files):
    for x in files:
        r = json.loads(Path(x).read_text())
        n = sum(r["loops"].values())
        late = sum(v for k, v in r["loops"].items() if 1 < int(k) < 6)
        L = sorted(r["lines"])
        print(f"{r['rom']} {r['kind']} game {r['game']}: bot on {r['on']}, pads' teams {r['teams']}, a person on pad 2 {r['human']}; "
              f"to period {r['period'] + 1}, {r['frames']} frames; goals {r['goals']}, shots {r['shots']}, checks {r['checks']}")
        print("   late loops %.2f%% of %d;" % (100 * late / n, n), "a decision's lines: median %d, 99%% within %d" % (L[len(L) // 2], L[int(len(L) * .99)]) if L else "")
        print("  ", r["tot"], r["wrong"] or "")


if __name__ == "__main__":
    a = sys.argv
    if a[1] == "report":
        report(a[2:])
    elif a[1] in ("off_a", "play"):
        globals()[a[1]](a[2], a[3], int(a[4]), *a[5:])
    else:
        globals()[a[1]](*a[2:])
