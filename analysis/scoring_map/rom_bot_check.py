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
play ROM OUT.json GAME [cpu]: a one-player game (pad 1 idle) from power-on, the bot joining by itself (alone: the person's team left to the computer; outside:
  the same, the decisions made in Python and the ROM's bot costing nothing;
  alone_home, outside_home: the bot at home; cpu: nobody on a
  pad, for the cost without it; a last number: only so many frames). Every decision is worked out again in Python from the block the reader made; the block
  against the skaters' records; the buttons the game took from pad 2 against the bot's; the raster lines a decision took.
made_up ROM SEED [DECISIONS]: the brain alone, its reader switched off in a scratch copy: situations and states of every
  kind written into its block, each decision against the Python twin; the raster lines by what the carrier is at.
NHL94_CHECK_SET=LINES=0,PENALTIES=2: Game Setup's options over the check's own, any command. NHL94_CHECK_STARTS=1: a ROM whose
  shorter intro reaches Game Setup after one START.
report OUT.json ..."""
import json
import math
import os
import pickle
import random
import re
import sys
import zlib
from collections import Counter
from pathlib import Path

import gen_ot_check as G
import gen_speed_check as S
import lowload
import rom_bot_brain
from cvc_record import teams_for
from emu import Emu
from snes_rom_bot_plays import genesis, genesis_rows

RB = int(os.environ.get("NHL94_ROMBOT_RAM", "EA00"), 16)          # E602 for the builds with --ram-e602
LEVEL = os.environ.get("NHL94_ROMBOT_LEVEL")          # Game Setup's Difficulty in play and ways: the ROM's word, 0 Expert, 1 Original, 2 Easy ...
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
    put(b"\x4e\xb9" + be("RomBotJoy2"), b"\x4e\xb9" + stub.to_bytes(4, "big"), b.count(b"\x4e\xb9" + be("RomBotJoy2")))     # 1, or 2 with the speed mod's copy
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
    for _ in range(5 if "bootinfo" in symbols(Path(rom).with_suffix(".sym")) else int(os.environ.get("NHL94_CHECK_STARTS", 2))):      # the disassembly's two boot screens
        e.run(4, hold=["START"])
        e.run(260)
    h, a = teams_for(game)
    want = {PLAYMODE: 0, sym["OptNOP"]: nop, TEAM1: h, TEAM2: a, PERLEN: 0, GOALIE: 0, RECORDS: 1, PENALTIES: 2, LINES: 1}
    want.update({globals()[k]: v for k, v in options.items()})
    want.update({globals()[k]: int(v) for k, v in (x.split("=") for x in os.environ.get("NHL94_CHECK_SET", "").split(",") if x)})
    for addr, v in want.items():
        e.setw(addr, v)
    if os.environ.get("NHL94_CVC_MATCHUPS"):          # the setup screen reads the teams when an option changes: one step on and back on each
        for down in (2, 1):
            for b in ["DOWN"] * down + ["RIGHT", "LEFT"]:
                e.run(4, hold=[b])
                e.run(40)
        assert (e.w(TEAM1), e.w(TEAM2)) == (h, a), (e.w(TEAM1), e.w(TEAM2))
    if LEVEL is not None:
        e.setw(AT["Level"][0], int(LEVEL))
        e.setw(AT["Magic"][0], 0x5242)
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
        if e.b(0xFFF7):                              # the opening's end, or, on a ROM with fewer screens, paused by the last START
            e.run(120)
            n = e.w(S.PROBE + 6)
            e.run(60)
            if e.b(0xFFF7) and e.w(S.PROBE + 6) == n:    # the game's loop stands still
                e.run(4, hold=["START"])
                e.run(200)
        e.screenshot(folder / f"start_{nop}.png")
        if os.environ.get("NHL94_CVC_MATCHUPS"):
            assert (e.w(0xC330), e.w(0xC332)) == (h, a), ("other teams on the ice", e.w(0xC330), e.w(0xC332))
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


def layout():
    """The bot's block as rombot94.asm lays it out: rbName -> (address, size)."""
    out = {}
    for x in (Path(__file__).parent / "romhacks" / "rombot94" / "rombot94.asm").read_text().splitlines():
        m = re.match(r"rb(\w+)\s+equ\s+rb\+(\d+)\s*;?(\w)?\b", x)
        if m:
            out[m[1]] = (RB + int(m[2]), 1 if m[3] == "b" else 2)
    return out


AT = layout()
# rb... -> the twin's: signed bytes and words, the pass's skaters kept as records' addresses
STATE = dict(Seed="seed", Frame="frame", T="t", Mate="mate", Passer="passer", LastX="lastx", LastY="lasty", Hold="hold", CutF="cut_f",
             GkOn="gk_on", GkTake="gk_take", PokeSeen="poke_seen", Poked="poked", BackC="back_c", SwitchB="switch_b",
             Faceoff="faceoff_f", GkWait="gk_wait", CbAt="cb_at", Waited="waited", Phase="phase", CLeft="c_left", Relief="relief",
             Stuck="stuck", Draws="draws", ShootOK="shoot_ok", CutSeen="cut_seen", CutC="cut_c", CutSide="cut_side", PsSeen="ps_seen", Eax="eax",
             OpenShot="open_shot", SlapAim="slap_aim", Slap75="slap75", Cycle="cycle",
             GkN="gk_n", GkB="gk_b", BDown="b_down", PokePick="poke_pick", Cb="cb", EaF="ea_f", Ea="ea")
BREAK = AT["Break"][0]                               # three of the twin's in one byte: brk, deked, stops
UNSIGNED = {"Seed", "Frame", "CutF", "GkOn", "GkTake", "PokeSeen", "Poked", "BackC", "SwitchB", "Faceoff", "CbAt", "EaF"}


def state(e):
    out = {}
    for k, name in STATE.items():
        a, n = AT[k]
        v = e.w(a) if n == 2 else e.b(a)
        if k in ("Mate", "Passer"):
            v = (v - AT["Sk"][0]) // 12 if v else 0
        elif k not in UNSIGNED and v >= 128 << 8 * (n - 1):
            v -= 256 << 8 * (n - 1)
        out[name] = v
    if out["phase"] != rom_bot_brain.PASS:           # the pass's two words: a followed goal's place and presses meanwhile, else left over
        del out["mate"], out["passer"]
    if out["phase"] == rom_bot_brain.FOLLOW:
        out["nn_at"] = (genesis_rows()[0] + [-1] * 0x10000)[e.w(AT["Mate"][0])]
    elif out["phase"] == rom_bot_brain.PRESS_ON:
        v = e.w(AT["Passer"][0])
        out["nn_seq"], out["nn_hand"] = v & 0x7FFF, -1 if v >> 15 else 1
    v = e.b(BREAK)
    out["level"] = e.w(AT["Level"][0])
    out.update(brk=(0, 1, -1, 3)[v & 3], deked=v >> 2 & 1, stops=v >> 3)
    return out


def decided(e):
    """The last decision, before an easier level holds it back."""
    return e.b(AT["Late"][0] + (e.w(AT["Frame"][0]) & 7))


def as_block(e):
    """What the reader should have made of the game's records."""
    sk, puck, carrier, ps = rom_bot_brain.lead(rom_bot_brain.read(e), e.b(AT["Team"][0]) - 1, e.w(AT["Level"][0]))
    return [[q.x, q.y, q.vx, q.vy, q.pos, q.face | q.flags & 8, q.shp, q.wt | q.left << 7] for q in sk], \
        [puck.x, puck.y, puck.z, puck.vx, puck.vy], ps


def block(e):
    a, sk = AT["Sk"][0], []
    for q in range(a, a + 144, 12):
        sk.append([e.sw(q), e.sw(q + 2), e.sw(q + 4), e.sw(q + 6)] + [e.b(q + i) for i in range(8, 12)])
    return sk, [e.sw(a + 144 + 2 * i) for i in range(5)]


def objects(sk, puck):
    out = []
    for k, r in enumerate(sk):
        q = rom_bot_brain.Sk()
        q.k, q.x, q.y, q.vx, q.vy, q.pos, q.shp, q.wt = k, *r[:5], r[6], r[7] & 127
        q.face, q.flags, q.left = r[5] & 7, r[5] & 8, r[7] >> 7
        out.append(q)
    p = type("Puck", (), {})()
    p.x, p.y, p.z, p.vx, p.vy = puck
    return out, p


def play(rom, out, game, kind="bot", frames=45000):
    lowload.gentle()
    out = Path(out)
    home = kind.endswith("_home")                    # the bot's team at home, the person the visitor
    kind = kind.replace("_home", "")
    outside = kind == "outside"
    if outside:                                      # a scratch copy whose bot has no reader or brain: Python presses
        b, sym = bytearray(Path(rom).read_bytes()), symbols(Path(rom).with_suffix(".sym"))
        b[sym["rombotread"]:sym["rombotread"] + 2] = b"\x4e\x75"
        b[sym["rombotbrain"]:sym["rombotbrain"] + 6] = b"\x10\x38" + (RB + 1).to_bytes(2, "big") + b"\x4e\x75"
        names, rom = Path(rom).with_suffix(".sym").read_bytes(), out.with_suffix(".bin")
        rom.write_bytes(b)
        rom.with_suffix(".sym").write_bytes(names)
    e, sym = begin(rom, game, out.parent / "setup" / out.stem, 2 if home else 1)
    lj2 = sym["lj2"]
    tot, lines, loops, phases, hooks = Counter(), [], Counter(), Counter(), []
    f, n0, p0, vs0, rec = 0, e.w(RB + 4), e.w(S.PROBE + 6), None, as_block(e)
    twin, team, hand = None, None, None
    pad0, wrong, br, decs = e.b(RB + 1), [], Breaks(e), {}
    whole = False                                    # the last loop had ended when the frame did
    while f < int(frames) and e.w(0xC466) < 3:
        if kind == "cpu" and f % 60 == 0:
            S.pads_off(e)
        if kind in ("alone", "outside") and f % 10 == 0 and e.b(RB):       # the person's team left to the computer
            e.setw(CONT, 0)
            for k in range(6, 12) if home else range(6):
                a = OBJ + 0x80 * k + 0x62
                e.setb(a, e.b(a) & ~8)
        e.run(1, hold=br.hold())
        f += 1
        if f % 600 == 0:
            lowload.breathe()
        n, p = e.w(RB + 4), e.w(S.PROBE + 6)
        if outside:
            hand = hand or rom_bot_brain.Brain(0 if home else 1)
            e.setw(RB, e.b(RB) << 8 | hand.step(*rom_bot_brain.read(e)))
            n0 = n
        if p != p0:
            vs = e.w(S.PROBE)
            if (p - p0) & 0xFFFF == 1 and vs0 is not None and not e.b(0xFFF7) and not e.b(0xC2EA) & 1:
                loops[(vs - vs0) & 0xFFFF] += 1
            p0, vs0 = p, vs
        new = as_block(e)
        if n != n0 and not e.w(AT["Hv1"][0]) or not e.w(AT["Hv1"][0]) and twin is not None:
            tot["read in mid-decision, left out"] += 1     # the frame ended inside one: the twin starts again after it
            twin, n0 = None, n
        elif n != n0:
            if (n - n0) & 0xFFFF == 1:
                sk, puck = block(e)
                me, carrier, pad = e.sw(RB + 6), e.sw(RB + 8), e.b(RB + 1)
                tot["decisions"] += 1
                now = state(e)
                if twin is None or team != e.b(RB + 14) or now["frame"] == 1001:      # it has joined: from its own state
                    team = e.b(RB + 14)
                    twin = rom_bot_brain.Brain(team - 1)
                    twin.__dict__.update(now)
                    tot["twin started"] += 1
                else:
                    was = dict(twin.__dict__)
                    got = twin.step(*objects(sk, puck), carrier, bool(e.b(AT["Shot1"][0]) & 1), e.b(AT["Shot1"][0]) >> 1)
                    diff = {k: (v, getattr(twin, k)) for k, v in now.items() if getattr(twin, k) != v}
                    ok = got == decided(e) and not diff
                    late = rom_bot_brain.LATE[now["level"]]
                    if any(k > now["frame"] for k in decs):  # his count began again (a shootout): the old ones are of another time
                        decs.clear()
                    decs[now["frame"]] = got
                    if 0 <= me < 12 and e.b(OBJ + 0x80 * me + 0x63) & 1:      # the patch's own buttons in a fight (fight94.asm)
                        tot["in a fight"] += 1
                        decs.clear()
                    elif now["frame"] - late in decs:
                        tot["buttons as late as the level says"] += pad == decs[now["frame"] - late]
                        tot["of"] += 1
                    tot["decisions checked"] += 1
                    tot["buttons and state as Python's"] += ok
                    phases[twin.phase] += 1
                    if not ok:
                        if len(wrong) < 6:
                            wrong.append(dict(rom=pad, python=got, state=diff, phase=was["phase"], t=was["t"], frame=was["frame"], sk=sk,
                                              puck=puck, carrier=carrier, team=team, was={k: was[k] for k in STATE.values()}))
                        twin.__dict__.update(now)
                if whole:
                    tot["block to compare"] += 1
                    tot["penalty shot or shootout, as the game says"] += (e.b(AT["Shot1"][0]) & 1) == rec[2]
                    tot["of them on one"] += rec[2]
                    tot["block as the records"] += ([q[:6] for q in sk], puck) == ([q[:6] for q in rec[0]], rec[1])
                    tot["ratings as the records' (1 skater a loop)"] += [q[6:] for q in sk] == [q[6:] for q in rec[0]]
                if 0 <= me < 12 and p == e.w(S.PROBE + 6) and not e.b(0xFFF7):
                    tot["his turn came"] += 1
                    tot["the game took his buttons"] += e.w(lj2) & 0xFF in (pad, pad0)
                    tot["the game took this loop's"] += e.w(lj2) & 0xFF == pad
                    tot["has the puck"] += carrier == me
                    tot["near the puck"] += abs(sk[me][0] - puck[0]) + abs(sk[me][1] - puck[1]) < 40
                    tot["on the bot's team"] += (me >= 6) + 1 == e.b(RB + 14)
                    lines.append((S.line(e.w(RB + 12)) - S.line(e.w(RB + 10))) % 262)
                    hooks.append(S.line(e.w(RB + 10)))
                pad0 = pad
            else:
                tot["frames with more than one decision"] += 1
                twin = None
            n0 = n
        rec = new
        whole = e.w(S.PROBE + 10) == e.w(S.PROBE)      # no loop under way: the running loop's start is the finished one's
        if f in (900, 1500) or f == 2400:
            e.screenshot(out.parent / "setup" / out.stem / f"f{f}.png")
    res = dict(rom=Path(rom).stem, kind=kind, game=game, frames=f, period=e.w(0xC466), on=e.b(RB), teams=[e.w(CONT), e.w(CONT + 2)],
               human=e.w(RB + 2), tot=tot, wrong=wrong, lines=lines, phases=phases, hooks=hooks, loops={str(k): v for k, v in loops.items()},
               goals=[e.w(0xC6DA), e.w(0xCA3E)], shots=[e.w(0xC6CE), e.w(0xCA32)], checks=[e.w(0xC6DE), e.w(0xCA42)])
    out.write_text(json.dumps(res))
    print(out.stem, "done", flush=True)


WAYS = dict(demo=(0, {}), home=(1, {}), away=(2, {}), together=(3, {}), two=(4, {}), names=(1, dict(RECORDS=0)),
            lines=(1, dict(LINES=0)), playoffs=(7, dict(PLAYMODE=2)), playoffs_two=(4, dict(PLAYMODE=2)), shootout=(1, dict(PLAYMODE=4)),
            practice=(1, dict(PLAYMODE=5)), practice_away=(2, dict(PLAYMODE=5)))         # practice: NOSE4Web's builds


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
            if os.environ.get("NHL94_PS_TRACE") and f % 8 == 0:
                st, q = state(e), OBJ + 0x80 * me
                g = next(k for k in range(12) if e.b(OBJ + 0x80 * k + 0x35) == 0 and k // 6 != max(me, 0) // 6)
                print("   ", f, "me", me, "phase", st["phase"], "t", st["t"], "brk", st["brk"], "carrier", e.sw(0xB7AA), "at", e.sw(q), e.sw(q + 0x14), "speed", e.sw(q + 0x28) >> 4, e.sw(q + 0x2A) >> 4,
                      "puck", e.sw(OBJ + 0x700), e.sw(OBJ + 0x714), "goalie", e.sw(OBJ + 0x80 * g), e.sw(OBJ + 0x80 * g + 0x14), "pad", hex(e.b(RB + 1)))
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


def situation(r):
    """A made-up block and state: anywhere, or people gathered as in play; every phase and plan."""
    near = r.random() < .6
    end = r.choice((-1, 1))                          # the end the play is at
    px, py = r.randint(-120, 120), end * r.randint(60, 275) if r.random() < .75 else r.randint(-60, 60)
    v = lambda: 0 if r.random() < .2 else int(r.gauss(0, 380))
    sk, side = [], r.choice((-1, 1))
    for k in range(12):
        goalie = k % 6 == 0
        if goalie:
            net = side if k else -side
            x, y = (r.randint(-22, 22), net * r.randint(225, 266)) if r.random() < .85 else (r.randint(-90, 90), net * r.randint(120, 270))
        elif near:
            x, y = px + int(r.gauss(0, 50)), py + int(r.gauss(0, 50))
        else:
            x, y = r.randint(-128, 128), r.randint(-290, 290)
        pos = 0 if goalie else 255 if r.random() < .06 else k % 6
        sk.append([max(-130, min(130, x)), max(-295, min(295, y)), v(), v(), pos, r.randint(0, 7), r.choice((0, 6, 12, 13, 17, 18, 22, 23, 30)),
                   r.randint(0, 25) | r.getrandbits(1) << 7])
    team = r.choice((1, 2))
    base = 6 * (team - 1)
    me = base + (0 if r.random() < .15 else r.randint(1, 5))
    if sk[me][4] == 255 and r.random() < .8:
        sk[me][4] = 1
    if r.random() < .99:
        sk[me][5] |= 8
    q = r.random()
    carrier = me if q < .55 else -1 if q < .72 else r.randint(0, 11)
    puck = [px, py, r.choice((0, 0, 0, 5, 20, -8)), v() * r.choice((0, 1, 3)), v() * r.choice((0, 1, 3))]
    if carrier >= 0:
        puck[:2] = [sk[carrier][0] + r.randint(-9, 9), sk[carrier][1] + r.randint(-9, 9)]
    near_by = lambda f: (f - r.choice((0, 1, 2, 4, 19, 20, 21, 29, 30, 31, 59, 60, 61, 121, 500, 40000))) & 0xFFFF
    frame = r.choice((r.randint(0, 65535), 60 * r.randint(0, 1000) - 1)) & 0xFFFF
    b = lambda p=.5: int(r.random() < p)
    st = dict(seed=r.randint(0, 65535), frame=frame, t=r.choice((r.randint(0, 50), r.randint(0, 130), 29, 28, 59)), mate=base + r.randint(0, 5),
              passer=me if b(.8) else base + r.randint(0, 5), lastx=sk[me][0] + r.randint(-9, 9), lasty=sk[me][1] + r.randint(-9, 9),
              hold=r.randint(0, 120), waited=r.randint(0, 46), gk_wait=r.choice((0, 0, 0, 1, 900)), cb_at=(frame + r.choice((1, 1, 2, 4))) & 0xFFFF,
              phase=r.choice((0, 1, 1, 1, 1, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 14, 14, 15)), c_left=r.choice((0, 0, 1, 3)), relief=b(), stuck=r.choice((0, 0, 1, 2)),
              draws=r.randint(0, 2), shoot_ok=b(.7), cut_seen=b(.4), ps_seen=b(.3), eax=r.choice((0, 0, 1, 2)), cut_c=r.choice((0, 0, 0, 1, 4, 7, 8)), cut_side=r.choice((-1, 1)),
              open_shot=b(.2), slap_aim=r.choice((2, 6)), slap75=r.choice((-1, 0, 1)),
              cycle=r.choice((-1, 0, 1)), gk_n=r.choice((1, 39, 40)), gk_b=b(), b_down=b(), poke_pick=b(), cb=b(.3),
              brk=r.choice((0, 0, 1, 1, -1, -1, 3)), deked=b(.3), stops=r.randint(0, 3), level=r.choice((0, 0, 2, 3, 4)), ea=r.choice((0, 0, 1, 1, 2)))
    for k in ("cut_f", "gk_on", "gk_take", "poke_seen", "poked", "back_c", "switch_b", "faceoff_f"):
        st[k] = near_by(frame)
    st["ea_f"] = (frame - r.choice((5, 30, 73, 74, 75, 76, 500))) & 0xFFFF
    if r.random() < .2 and sk[me][4]:                # a free run: in on their goalie, the others mostly behind
        their = sk[6 - base]
        s = 1 if their[1] > 0 else -1
        sk[me][:4] = [r.randint(-122, 122), s * r.randint(-60, 210), int(r.gauss(0, 170)), s * r.randint(80, 600)]
        for k in range(6 - base + 1, 12 - base):
            if r.random() < .93:
                sk[k][:2] = [r.randint(-128, 128), sk[me][1] - s * r.randint(40, 200)]
        if r.random() < .4:                          # on or by the EA Special's line, on his own wing
            h, a = 1 if sk[me][7] & 0x80 else -1, r.randint(-90, 6)
            sk[me][:4] = [s * h * (86 - a * 7 // 10) + r.randint(-20, 20), s * (184 + a * 7 // 10 + r.randint(-20, 20)), -s * h * r.randint(-50, 400), s * r.randint(100, 500)]
            sk[me][0] = max(-124, min(124, sk[me][0]))
            st["ea"], st["brk"] = 1, h * -1 if r.random() < .9 else st["brk"]
        if r.random() < .4:                          # one of them just near enough, or not, to end it
            k, d, w = r.randint(6 - base + 1, 11 - base), r.randint(20, 100), r.uniform(-1.8, 1.8)
            sk[k][:2] = [max(-130, min(130, sk[me][0] + round(d * math.sin(w)))), max(-295, min(295, sk[me][1] + s * round(d * math.cos(w))))]
        carrier, puck[:3] = me, [sk[me][0], sk[me][1], 0]
        st["phase"] = r.choice((0, 1, 1, 1, 1, 1, 1, 3, 6, 7, 10))
    if r.random() < .12 and sk[me][4]:               # facing the net about where a pass shot is taken, or up his own wing with defenders about
        their, h = sk[6 - base], 1 if sk[me][7] & 0x80 else -1
        s = 1 if their[1] > 0 else -1
        if b():
            out, vx = r.randint(43, 102), r.randint(-400, 400)
            sk[me][:4] = [max(-60, min(60, r.choice((-1, 1)) * r.randint(9, 21) - vx * (out - 10) // 1200)), s * (264 - out), vx, s * r.randint(0, 500)]
            sk[me][5] = sk[me][5] & 8 | (0 if s > 0 else 4)
            for k in range(12):
                if k % 6 and k != me and r.random() < .85:
                    sk[k][:2] = [r.randint(-128, 128), sk[me][1] + s * r.randint(-120, 4 if r.random() < .7 else 90)]
            st["phase"], st["ps_seen"] = r.choice((1, 1, 1, 12, 15)), b(.1)
        else:
            sk[me][:4] = [s * h * r.randint(42, 123), s * r.randint(25, 128), r.randint(-200, 200), s * r.randint(120, 500)]
            for k in range(6 - base + 1, 12 - base):
                d, w = r.randint(12, 110), r.uniform(-3.1, 3.1)
                sk[k][:2] = [max(-130, min(130, sk[me][0] + round(d * math.sin(w)))), sk[me][1] + s * round(d * math.cos(w))]
            st["phase"], st["eax"], st["brk"], st["ea"] = 1, r.choice((0, 0, 0, 1, 2)), r.choice((0, 0, 3)), 0
            if st["eax"] == 1:
                st["brk"], st["ea"] = -h, 1
        carrier, puck[:3] = me, [sk[me][0], sk[me][1], 0]
    ps = int(r.random() < .06)
    st["nn_at"] = st["nn_seq"] = 0
    if r.random() < .35 and sk[me][4]:               # near a moment of a person's goal, or on one
        L = genesis()
        p = r.choice(list(genesis_rows()[1]))
        their, s = sk[6 - base], r.choice((-1, 1))
        h = 1 if sk[me][7] & 0x80 else -1
        c, wide = [int(v) for v in L.at[p]], r.choice((0, 1, 3, 6))
        j = lambda k: int(r.gauss(0, wide * k)) if wide else 0
        sk[me][:4] = [s * h * ((c[1] - 128) * 5 // 4) + j(1), s * (264 - c[0] * 5 // 4) + j(1), s * h * ((c[2] - 128) << 4) + j(12), s * ((c[3] - 128) << 4) + j(12)]
        their[:2], their[4] = [s * h * ((c[4] - 128) // 2) + j(.4), s * r.randint(236, 262)], 0
        carrier, puck[:3] = me, [sk[me][0] + s * h * (c[5] - 128) + j(.7), sk[me][1] + r.randint(-9, 9), 0]
        for k in range(6 - base + 1, 12 - base):
            if r.random() < .9:                      # the others mostly out of his way
                sk[k][:2] = [r.randint(-128, 128), sk[me][1] - s * r.randint(14, 200)]
        st["phase"] = r.choice((1, 1, 1, 12, 12, 12, 12, 13))
        st["brk"] = r.choice((0, 0, 0, 3, 1, -1))
        prev = [q for q in genesis_rows()[1] if L.next[q] == p and L.goal[q] == L.goal[p] and not L.pad[q] & 128]
        st["nn_at"] = r.choice(prev) if prev and r.random() < .7 else r.choice([q for q in genesis_rows()[1] if not L.pad[q] & 128])
    if st["phase"] in (12, 13):
        L = genesis()
        st["nn_at"] = st["nn_at"] or 1 + r.randrange(L.lasts // 2)
        while st["nn_at"] not in genesis_rows()[1] or L.pad[st["nn_at"]] & 128:
            st["nn_at"] += 1
        st["nn_seq"], st["nn_hand"] = r.randrange(len(L.press)), r.choice((-1, 1))
    return sk, puck, carrier, team, ps, st


def made_up(rom, seed, n=20000):
    lowload.gentle()
    r, folder = random.Random(int(seed)), Path(rom).parent / "made_up"
    folder.mkdir(exist_ok=True)
    sym, b = symbols(Path(rom).with_suffix(".sym")), bytearray(Path(rom).read_bytes())
    a = sym["rombotread"]
    b[a:a + 2] = b"\x4e\x75"                         # rts: no reading
    copy = folder / f"noread{seed}.bin"
    copy.write_bytes(b)
    copy.with_suffix(".sym").write_bytes(Path(rom).with_suffix(".sym").read_bytes())
    e, _ = begin(copy, 3, folder / f"setup{seed}", 1)
    while e.w(0xC2EA) & 0x0D0D or not e.w(RB + 4):
        e.run(1)
    base, tot, lines, wrong, asked, lost = e.serialize(), Counter(), {}, [], None, 0
    hv0, hv1, at = AT["Hv0"][0], AT["Hv1"][0], AT["Sk"][0]
    while tot["decisions checked"] < int(n):
        e.run(1)
        done = (e.w(RB + 4) - asked[0]) & 0xFFFF if asked else 0
        if asked and done == 1 and e.w(hv1):
            _, sk, puck, carrier, team, ps, st, ticks = asked
            twin = rom_bot_brain.Brain(team - 1)
            twin.__dict__.update(st)
            got, now, pad = twin.step(*objects(sk, puck), carrier, bool(ps), ticks), state(e), decided(e)
            diff = {k: (v, getattr(twin, k)) for k, v in now.items() if getattr(twin, k) != v}
            tot["decisions checked"] += 1
            tot["as Python's"] += got == pad and not diff
            own = carrier in twin.mine
            kind = ("puck: " + "free carry pass shot wrist slap drive swing dump goalie ea ea2 follow press cut passshot".split()[st["phase"]]) if carrier == getattr(twin, "me", -2) \
                else "a mate has it" if own else "loose" if carrier < 0 else "theirs"
            lines.setdefault(kind, []).append((S.line(e.w(hv1)) - S.line(e.w(hv0))) % 262)
            if (got != pad or diff) and len(wrong) < 6:
                wrong.append((kind, "rom", pad, "python", got, diff, "t", st["t"], "me", sk[twin.me] if hasattr(twin, "me") else None, "ps", ps))
        lost = lost + 1 if not done else 0
        if asked and lost > 5 or e.b(0xFFF7) or tot["decisions checked"] % 900 == 899:
            e.unserialize(base)                      # a stoppage: back into play
            lost = 0
            e.run(1)
        if tot["decisions checked"] % 600 == 0:
            lowload.breathe()
        if not e.w(hv1):                             # one under way: not now
            asked = None
            continue
        sk, puck, carrier, team, ps, st = situation(r)
        ticks = r.choice((1, 1, 1, 1, 2, 2, 3, 7))
        for k, q in enumerate(sk):
            for i in range(4):
                e.setw(at + 12 * k + 2 * i, q[i] & 0xFFFF)
            e.setw(at + 12 * k + 8, q[4] << 8 | q[5])
            e.setw(at + 12 * k + 10, q[6] << 8 | q[7])
        for i, v in enumerate(puck):
            e.setw(at + 144 + 2 * i, v & 0xFFFF)
        byte = {}
        for k, name in STATE.items():
            v, (x, size) = st[name], AT[k]
            if k in ("Mate", "Passer"):
                v = at + 12 * v
                if st["phase"] in (12, 13):          # a followed goal's
                    v = genesis_rows()[1][st["nn_at"]] if k == "Mate" else st["nn_seq"] | (st["nn_hand"] < 0) << 15
            if size == 2:
                e.setw(x, v & 0xFFFF)
            else:
                byte[x] = v & 0xFF
        for x in sorted({q & ~1 for q in byte}):
            e.setw(x, byte.get(x, 0) << 8 | byte.get(x + 1, 0))
        e.setw(RB + 8, carrier & 0xFFFF)
        e.setw(RB + 14, team << 8 | {0: 0, 1: 1, -1: 2, 3: 3}[st["brk"]] | st["deked"] << 2 | st["stops"] << 3)
        e.setw(AT["Level"][0], st["level"])
        e.setw(AT["Shot1"][0], (ps | ticks << 1) << 8)
        asked = (e.w(RB + 4), sk, puck, carrier, team, ps, st, ticks)
    print("made up", seed, dict(tot))
    for w in wrong:
        print("   ", *w)
    for k, v in sorted(lines.items()):
        v.sort()
        print(f"    {k:14s} {len(v):6d} times; lines: median {v[len(v) // 2]}, 99% {v[int(len(v) * .99)]}, most {v[-1]}")
    sys.stdout.flush()


def report(files):
    for x in files:
        r = json.loads(Path(x).read_text())
        n = sum(r["loops"].values())
        late = sum(v for k, v in r["loops"].items() if 1 < int(k) < 6)
        L = sorted(r["lines"])
        print(f"{r['rom']} {r['kind']} game {r['game']}: bot on {r['on']}, pads' teams {r['teams']}, a person on pad 2 {r['human']}; "
              f"to period {r['period'] + 1}, {r['frames']} frames; goals {r['goals']}, shots {r['shots']}, checks {r['checks']}")
        print("   late loops %.2f%% of %d;" % (100 * late / max(n, 1), n), "a decision's lines: median %d, 99%% within %d, most %d" % (L[len(L) // 2], L[int(len(L) * .99)], L[-1]) if L else "")
        print("  ", r["tot"])
        for w in r["wrong"]:
            print("     differs:", {k: v for k, v in w.items() if k not in ("sk", "puck", "was")})


if __name__ == "__main__":
    a = sys.argv
    if a[1] == "report":
        report(a[2:])
    elif a[1] in ("off_a", "play"):
        globals()[a[1]](a[2], a[3], int(a[4]), *a[5:])
    else:
        globals()[a[1]](*a[2:])
