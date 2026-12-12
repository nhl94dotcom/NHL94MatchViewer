"""NOSE4Web's "Even-up calls" on the SNES NHL 94 (2026-12-11; the Genesis one: gen_even_up_check.py): after two or more
calls in a row against one team, checkagr's range d0 ($A5) is x 3/2 for that team's players and about x 2/3 (d0 / 2 +
d0 / 8 + d0 / 32 + d0 / 128) for the other's, until the other team is called. checkagr's last instruction, jml
randomd0, goes to 244 new bytes (259 in the second build, which counts only PenBuf numbers $14 and up on objects 0-11 and leaves a full log unread) that read the Penalty Summary from its end (PenSumLength $163C entries at PenSum $163E:
time word, player byte with bit 7 for the visitors, penalty byte) and, while gmode $15D4 has gmpendel ($0008), the
pending calls in PenBuf $15DE (penalty number, object; 0 ends the list, $34 is a pruned entry; objects 0-5 home), then
change d0 and do the game's own jml randomd0. SA-1 builds keep that RAM $6000 further on.

`play ROM OUT.jsonl GAMES [pad] [first=N] [frames=N] [natural]`: a scratch copy of ROM (written beside OUT) with two
loggers in free ROM (found empty, $FF): checkagr's jml goes to the first, which notes the processor flags P, d0 and the
player's X and jumps on to the new code (a ROM without the option: straight to the second); the new code's own jml
randomd0 goes to the second, which notes the final d0. The notes are a count and 16 records of 8 bytes in RAM the game
leaves alone ($7F:FF00 on a 1 MB ROM, BW-RAM $40:FF00 on an SA-1 build; a marked area behind them is checked at the
end of every game). The computer plays itself (snes_60fps_cvc's setup, penalties set on in RAM; every skater's working
Aggression held at 8 + object so ranges are small and varied and calls come often; `natural` leaves it alone); `pad`:
pad 1 stays on its team and skates at the puck pressing A and B, in play only (the clock running, no pause, no replay),
so a person's players are rolled for too. Every frame the state is kept in memory; on a frame with a roll, the frame is
first played again from that state with the Penalty Summary, PenBuf and gmode's bit overwritten by each of CASES (the
outcome given by hand) and by 8 random logs (the outcome from run(), the rule in words), and every roll's final d0
compared with what the rule gives from the d0 the new code was given; then the frame is played as it was and checked
against the game's own log and pending calls (as they stood before the frame, or after it: a call can be queued or
logged inside the frame). Each roll also notes P (the M and X bits must both be clear: A and X 16 bits wide) and
whether pfteam,x agrees with object 0-5 = home.

`report OUT.jsonl ...`: rolls and wrong ones by kind, side and computer / person; the registers; x 2/3 as the code
works it out against 2 * d0 // 3; the game's own rolls with a call pending, with both teams pending, and with a PenBuf
entry that is not a penalty counted as one.

`games ROM OUT.jsonl FIRST MINUTES`: whole computer games with nothing held or overwritten until the minutes are up,
each game's Penalty Summary kept; `summary OFF.jsonl ON.jsonl ...`: calls a game, the difference between the teams, runs
and the call after two in a row (gen_even_up_check's games()).

`code ROM`: where the hook, the new code and randomd0 are in ROM.

Small runs only, one process, gentle (lowload). Nothing is deleted; states stay in memory.

python snes_even_up_check.py play ROM OUT.jsonl GAMES [pad] [first=N] [frames=N] [natural]   |   report OUT.jsonl ...   |   games ROM OUT.jsonl FIRST MINUTES   |   summary OUT.jsonl ...   |   code ROM"""
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

PENSUMLEN, PENSUM, GMODE, PENBUF, PFTEAM, PLAYERPAD, AGGRESS, POSITION = 0x163C, 0x163E, 0x15D4, 0x15DE, 0x1503, 0x19D4, 0x1443, 0x0F43
XPOS, YPOS, PUCKC, SFLAGS, PFLAGS = 0x0D55, 0x0DB7, 0x0AD9, 0x15D8, 0x1283
GMPENDEL, LOGMAX, BUFMAX = 0x0008, 0x41, 32
MINUTES = {0x14, 0x18, 0x1A, 0x1C, 0x1E, 0x20, 0x22, 0x26, 0x28, 0x2A, 0x2C, 0x2E}     # PenBuf numbers that are penalties
RECORDS = 16
V2 = False                                 # the second build (259 bytes): set by find()

H, V = 0x05, 0x85                          # a home and a visiting player in the log
PH, PV, PH2, PV2 = 0x0220, 0x0820, 0x0318, 0x8B28     # pending: hooking on home object 2, on visitors' 8; charging on home 3; holding on visitors' 11, called
T = [0x0100 + 0x10 * i for i in range(8)]
CASES = {                                  # name: (the log, oldest first: (time, player[, penalty])), PenBuf's words, gmode's bit set, the team the run is against
    "empty": ([], [], 0, None),
    "one call": ([(T[0], H)], [], 0, None),
    "two home": ([(T[0], H), (T[1], H)], [], 0, 0),
    "two visitors": ([(T[0], V), (T[1], V)], [], 0, 1),
    "three home": ([(T[0], H), (T[1], H), (T[2], H)], [], 0, 0),
    "three visitors": ([(T[0], V), (T[1], V), (T[2], V)], [], 0, 1),
    "home then visitors": ([(T[0], H), (T[1], V)], [], 0, None),
    "two home then visitors": ([(T[0], H), (T[1], H), (T[2], V)], [], 0, None),
    "visitors then two home": ([(T[0], V), (T[1], H), (T[2], H)], [], 0, 0),
    "minor and misconduct, one call": ([(T[0], H, 0x1C), (T[0], H, 0x32)], [], 0, None),
    "minor and misconduct, then another": ([(T[0], H, 0x1C), (T[0], H, 0x32), (T[1], H)], [], 0, 0),
    "two home, then a fight (home logged last)": ([(T[0], H), (T[1], H), (T[2], V, 0x2A), (T[2], H, 0x2A)], [], 0, None),
    "two home, then a fight (visitors logged last)": ([(T[0], H), (T[1], H), (T[2], H, 0x2A), (T[2], V, 0x2A)], [], 0, None),
    "a fight, then two visitors": ([(T[0], H, 0x2A), (T[0], V, 0x2A), (T[1], V), (T[2], V)], [], 0, 1),
    "two home, matching minors, home logged last": ([(T[0], H), (T[1], H), (T[2], V), (T[2], H)], [], 0, None),
    "matching minors then two home": ([(T[0], V), (T[0], H), (T[1], H), (T[2], H)], [], 0, 0),
    "same second in two periods": ([(0x4100, H), (0x8100, H)], [], 0, 0),
    "full log ($41), the last two visitors": ([(0x0010 + 4 * i, H if i % 2 else V) for i in range(0x3F)] + [(0x8050, V), (0x8060, V)], [], 0, (1, None)),
    "full log ($41), alternating": ([(0x0010 + 4 * i, H if i % 2 else V) for i in range(0x41)], [], 0, None),
    "pending words but gmode's bit clear": ([(T[0], H)], [PH], 0, None),
    "nothing logged, home pending": ([], [PH], 1, None),
    "nothing logged, both pending": ([], [PH, PV], 1, None),
    "one home logged, home pending": ([(T[0], H)], [PH], 1, 0),
    "one visitors logged, visitors pending": ([(T[0], V)], [PV], 1, 1),
    "one visitors logged, visitors pending (called bit set)": ([(T[0], V)], [PV2], 1, 1),
    "one home logged, visitors pending": ([(T[0], H)], [PV], 1, None),
    "one home logged, both pending": ([(T[0], H)], [PV, PH], 1, None),
    "two home logged, home pending": ([(T[0], H), (T[1], H)], [PH], 1, 0),
    "two home logged, visitors pending": ([(T[0], H), (T[1], H)], [PV], 1, None),
    "two home logged, both pending": ([(T[0], H), (T[1], H)], [PH, PV], 1, None),
    "home then visitors logged, visitors pending": ([(T[0], H), (T[1], V)], [PV], 1, 1),
    "matching minors logged, home pending": ([(T[0], V), (T[0], H)], [PH], 1, None),
    "one home logged, two home pending (one call)": ([(T[0], H)], [PH, PH2], 1, 0),
    "nothing logged, two home pending (one call)": ([], [PH, PH2], 1, None),
    "one visitors logged, pruned entries then visitors pending": ([(T[0], V)], [0x0034, 0x0034, PV], 1, 1),
    "two home logged, only pruned entries": ([(T[0], H), (T[1], H)], [0x0034, 0x0034], 1, 0),
    "one home logged, home pending, visitors after the 0 word": ([(T[0], H)], [PH, 0, PV], 1, 0),
    "one home logged, a goal entry on a home object": ([(T[0], H)], [0x020C], 1, (0, None)),       # (first build, second)
    "one home logged, a whistle entry on a home object": ([(T[0], H)], [0x030A], 1, (0, None)),
    "one visitors logged, hooking on the puck": ([(T[0], V)], [0x0E20], 1, (1, None)),
    "one home logged, a goal entry then home pending": ([(T[0], H)], [0x080C, PH], 1, (None, 0)),
    "full log ($41), the last two visitors, visitors pending": ([(0x0010 + 4 * i, H if i % 2 else V) for i in range(0x3F)] + [(0x8050, V), (0x8060, V)], [PV], 1, (1, None)),
    "one visitors logged, visitors pending in the last slot": ([(T[0], V)], [0x0034] * 31 + [PV], 1, 1),
}


def pending(words, gm):
    """The teams with a call waiting in PenBuf, as bits (1 home, 2 visitors), as the new code reads them: only while
    gmode has gmpendel; a word whose low byte is 0 ends the list, $34 is skipped, the object without its called bit
    below 6 is home. The second build (V2) also skips numbers below $14 (period end, whistle, icing, goal, offside
    ...) and objects above 11."""
    bits = 0
    if gm & GMPENDEL:
        for w in words[:BUFMAX]:
            if not w & 0xFF:
                break
            if V2 and (w & 0xFF < 0x14 or (w >> 8 & 0x7F) >= 12):      # not a penalty, or not a player (the puck)
                continue
            if w & 0xFF != 0x34:
                bits |= 1 if (w >> 8 & 0x7F) < 6 else 2
    return bits


def strict_pending(words, gm):
    """The same counting only the entries that are penalties with minutes (a goal, whistle, icing, offside or penalty
    shot entry is in PenBuf with an object too)."""
    return pending([w if (w & 0xFF) in MINUTES or not w & 0xFF else 0x34 for w in words], gm)


def run(log, pend=0):
    """The team with two or more calls in a row (None: no run). Entries of one team at the same time are one call; the
    other team's entry ends the run, and takes the call at its own time with it (matching). pend: one team's pending
    call is the latest call; both teams' are matching penalties. The second build does not read a full log ($41)."""
    if V2 and len(log) >= LOGMAX:
        log = []
    team, n, last = (log[-1][1] >> 7 if log else None), 0, None
    for e in reversed(log):
        if e[1] >> 7 == team:
            if e[0] != last:
                last, n = e[0], n + 1
        else:
            if e[0] == last:
                n -= 1
            break
    if pend == 3:
        n = 0
    elif pend:
        if (pend == 2) != team:
            team, n = int(pend == 2), 0
        n += 1
    return team if n >= 2 else None


def two_thirds(d):
    """x 2/3 as the new code works it out."""
    return (d >> 1) + (d >> 3) + (d >> 5) + (d >> 7)


def expect(pre, team, against, on):
    if not on or against is None:
        return pre
    return (pre + (pre >> 1)) & 0xFFFF if team == against else two_thirds(pre)


def file_at(a):
    """ROM file position of a SNES address in banks $80-$9F (the 1 MB ROM, and the first megabyte of the SA-1 builds)."""
    assert 0x80 <= a >> 16 <= 0x9F and a & 0x8000, hex(a)
    return ((a >> 16) - 0x80) * 0x8000 + (a & 0x7FFF)


def snes_at(o):
    return ((0x80 + o // 0x8000) << 16) | (0x8000 + o % 0x8000)


def find(rom):
    """checkagr's jml, the new code (None on a ROM without it) and randomd0, from the ROM's bytes."""
    f = Path(rom).read_bytes()
    h = len(f) % 0x8000                                   # a copier header
    r = f[h:]
    sa1 = r[0x7FD5] == 0x23
    agr = r.find(bytes.fromhex("a9140038fd43740a0a0a0a" if sa1 else "a9140038fd43140a0a0a0a"))
    assert agr >= 0 and r[agr + 56] == 0x5C, "checkagr not found"
    target = int.from_bytes(r[agr + 57:agr + 60], "little")
    is_rnd = lambda a: r[file_at(a):file_at(a) + 3] == b"\xA5\xA5\x22" and r[file_at(a) + 6:file_at(a) + 9] == b"\x85\xA5\x6B"
    if is_rnd(target):
        return dict(header=h, sa1=sa1, checkagr=agr, hook=agr + 56, new=None, rnd=target)
    new = file_at(target)
    global V2
    tail = next((t for t in (240, 255) if r[new + t] == 0x5C and is_rnd(int.from_bytes(r[new + t + 1:new + t + 4], "little"))), None)
    assert r[new:new + 2] == b"\xDA\x5A" and tail, "the new code is not as expected"
    rnd = int.from_bytes(r[new + tail + 1:new + tail + 4], "little")
    V2 = tail == 255
    return dict(header=h, sa1=sa1, checkagr=agr, hook=agr + 56, new=new, rnd=rnd, tail=tail)


def scratch(rom, out):
    """A copy of ROM with the two loggers; (path, the layout, the log's RAM address)."""
    L = find(rom)
    f = bytearray(Path(rom).read_bytes())
    h = L["header"]
    base = 0x40FF00 if L["sa1"] else 0x7FFF00
    free = next((o for o in [0xDD000] + list(range(0xD8000, 0xDFF00, 0x40)) if bytes(f[h + o:h + o + 0x80]) == b"\xFF" * 0x80), None)
    assert free is not None, "no empty ROM found for the loggers"
    cnt, rec = base.to_bytes(3, "little"), lambda k: (base + 0x10 + k).to_bytes(3, "little")
    head = bytes.fromhex("08C23048DA") + b"\xAF" + cnt + bytes.fromhex("290F000A0A0AAA")          # php rep #$30 pha phx; x = (count & 15) * 8
    tail = bytes.fromhex("FA6828")                                                               # plx pla plp
    b_at = free + 0x40
    a = (head + bytes.fromhex("A30529FF000900A5") + b"\x9F" + rec(0)                             # P (5,s) | $A500
         + b"\xA5\xA5\x9F" + rec(2) + b"\xA3\x01\x9F" + rec(4) + tail                            # d0; the player's X (1,s)
         + b"\x5C" + (snes_at(L["new"]) if L["new"] is not None else snes_at(b_at)).to_bytes(3, "little"))
    b = (head + b"\xA5\xA5\x9F" + rec(6) + b"\xAF" + cnt + b"\x1A\x8F" + cnt + tail + b"\x5C" + L["rnd"].to_bytes(3, "little"))
    assert len(a) <= 0x40 and len(b) <= 0x40
    f[h + free:h + free + len(a)] = a
    f[h + b_at:h + b_at + len(b)] = b
    f[h + L["hook"] + 1:h + L["hook"] + 4] = snes_at(free).to_bytes(3, "little")
    if L["new"] is not None:
        f[h + L["new"] + L["tail"] + 1:h + L["new"] + L["tail"] + 4] = snes_at(b_at).to_bytes(3, "little")
    p = Path(out).parent / (Path(rom).stem + "_logged" + Path(rom).suffix)
    p.write_bytes(f)
    return p, L, base


class Game:
    """A game on the scratch ROM: RAM by the retail addresses (snes_60fps_cvc.Mem), the loggers' notes."""
    def __init__(self, rom, base):
        import menu_shots as M
        import snes_60fps_cvc as C
        self.M, self.C = M, C
        self.e = M.emulator(str(rom))
        self.m = C.Mem(self.e, str(rom))
        if self.m.sa1:
            assert len(self.m.bw) >= 0x10000, "BW-RAM smaller than 64 KB"
            self.buf, self.o = self.m.bw, base & 0xFFFF
        else:
            self.buf, self.o = self.e.ram, 0x10000 + (base & 0xFFFF)

    def b(self, a):
        buf, o = self.m.at(a)
        return buf[o]

    def setb(self, a, v):
        buf, o = self.m.at(a)
        buf[o] = v & 0xFF

    def mark(self):
        for i in range(0x100):
            self.buf[self.o + i] = 0 if i < 0x10 + 8 * RECORDS else 0x5A

    def marked(self):
        return all(self.buf[self.o + i] == 0x5A for i in range(0x10 + 8 * RECORDS, 0x100)) and \
            all(self.buf[self.o + i] == 0 for i in range(2, 0x10))

    def rolls(self):
        """The notes since the last call: (P, d0 given to the new code, the player's X, final d0); P None when
        checkagr ran across two video frames."""
        word = lambda i: self.buf[self.o + i] | self.buf[self.o + i + 1] << 8
        out = []
        for k in range(min(word(0), RECORDS)):
            p, pre, x, fin = (word(0x10 + 8 * k + 2 * j) for j in range(4))
            out.append((p & 0xFF, pre, x, fin) if p >> 8 == 0xA5 else (None, None, None, fin))
        over = word(0) > RECORDS
        for i in range(0x10 + 8 * RECORDS):
            self.buf[self.o + i] = 0
        return out, over

    def read(self):
        m = self.m
        n = min(m.w(PENSUMLEN), LOGMAX)
        log = [(m.w(PENSUM + 4 * i), self.b(PENSUM + 4 * i + 2), self.b(PENSUM + 4 * i + 3)) for i in range(n)]
        return log, [m.w(PENBUF + 2 * i) for i in range(BUFMAX)], m.w(GMODE), m.w(PENSUMLEN)

    def write(self, log, words, bit):
        m = self.m
        m.setw(PENSUMLEN, len(log))
        for i, e in enumerate(log):
            m.setw(PENSUM + 4 * i, e[0])
            self.setb(PENSUM + 4 * i + 2, e[1])
            self.setb(PENSUM + 4 * i + 3, e[2] if len(e) > 2 else 0x20)
        for i in range(BUFMAX):
            m.setw(PENBUF + 2 * i, words[i] if i < len(words) else 0)
        m.setw(GMODE, m.w(GMODE) & ~GMPENDEL | (GMPENDEL if bit else 0))

    def start(self, n, pad):
        e, m, M, C = self.e, self.m, self.M, self.C
        tmp = Path("x_tmp_even_up")
        if m.sa1:
            M.play(e, f"w{1800 + 53 * n} START w240", tmp)
        else:
            M.play(e, f"w{1500 + 53 * n} START w240 START w240 DOWN*3 RIGHT*2 DOWN RIGHT*2 w30", tmp)
        M.play(e, "START w240 START w200 w2400", tmp)
        for _ in range(12):
            c = m.w(C.CLOCK)
            e.run(240)
            if m.w(C.CLOCK) != c and m.w(C.CLOCKSTOP) == 0:
                break
            e.run(4, hold=["START"])
            e.run(60)
        else:
            return False
        m.setw(C.OPTPEN, 2)                                # penalties On, No Offside: set in RAM, menu presses can be lost
        if not pad:
            C.computer_only(m)
        m.setw(C.SEED, (0x9E37 * (n + 1)) & 0xFFFF or 1)
        m.setw(C.SEED + 2, (0x7F4A * (n + 3)) & 0xFFFF or 1)
        return True


def random_trial(rng):
    ln = rng.choice([0, 1, 2, 2, 3, 3, 4, 5, 6, 8, 12, 30, 0x40, 0x41])
    times = sorted((rng.randrange(3) << 14 | rng.randrange(0, 300, rng.choice([1, 1, 40]))) for _ in range(ln))
    log = [(t, rng.choice([H, V, H, V, 0x02, 0x91]), rng.choice([0x20, 0x1C, 0x2A, 0x32])) for t in times]
    words, bit = [], 0
    if rng.random() < 0.5:
        bit = rng.choice([1, 1, 1, 0])
        for _ in range(rng.choice([1, 1, 2, 3, 5])):
            words.append(rng.choice([0x0034, rng.choice([0x20, 0x1C, 0x28, 0x14, 0x32, 0x0C, 0x0A, 0x12, 0x02]) | rng.choice(list(range(12)) * 4 + [14, 15])
                                     << 8 | rng.choice([0, 0x8000])]))
    return log, words, bit


def play(rom, out, games, pad, first, limit, natural):
    import lowload
    lowload.gentle()
    p, L, base = scratch(rom, out)
    on = L["new"] is not None
    rng = random.Random(94)
    for n in range(first, first + games):
        g = Game(p, base)
        e, m, C = g.e, g.m, g.C
        if not g.start(n, pad):
            print("never reached play", flush=True)
            return
        g.mark()
        frame, still, last, tally, sides = 0, 0, None, Counter(), Counter()
        teams = [m.w(PFTEAM + 2 * k) & 0xFF for k in range(12)]
        with open(out, "a") as f:
            rec = lambda **kw: f.write(json.dumps(dict(rom=Path(rom).name, game=n, f=frame, on=on, pad=pad, **kw)) + "\n")
            while m.w(C.GSP) < 3 and frame < limit:
                if frame % 60 == 0:
                    if m.w(C.CLOCK) > 300:                 # 5-minute periods whatever the menu set
                        m.setw(C.CLOCK, 300)
                    if not pad and frame % 300 == 0:
                        C.computer_only(m)
                    c = m.w(C.CLOCK)
                    still = still + 1 if c == last else 0
                    last = c
                    if frame % 1800 == 0:
                        lowload.breathe()
                if not natural:
                    for k in range(12):
                        if 0 < m.w(POSITION + 2 * k) < 6:  # skaters only: the goalies' word is a save rating
                            m.setw(AGGRESS + 2 * k, 8 + k)
                hold = ["START"] if still >= 15 and frame % 60 < 4 else []
                if pad and not hold and m.w(C.CLOCKSTOP) == 0 and not m.w(SFLAGS) & 0x0801:
                    me = next((k for k in range(12) if m.w(PLAYERPAD + 2 * k) < 0x8000), None)
                    if me is not None:
                        sx = lambda a: (m.w(a) ^ 0x8000) - 0x8000
                        dx, dy = sx(XPOS + 28) - sx(XPOS + 2 * me), sx(YPOS + 28) - sx(YPOS + 2 * me)
                        hold = (["RIGHT"] if dx > 6 else ["LEFT"] if dx < -6 else []) + (["UP"] if dy > 6 else ["DOWN"] if dy < -6 else [])
                        if frame % 16 < 3:
                            hold.append("A" if frame % 32 < 16 else "B")
                raw, before = e.serialize(), g.read()
                e.run(1, hold=hold)
                got, over = g.rolls()
                if got:
                    trials = [(name, log, words, bit, exp[V2] if isinstance(exp, tuple) else exp) for name, (log, words, bit, exp) in CASES.items()]
                    for _ in range(8):
                        log, words, bit = random_trial(rng)
                        trials.append(("random", log, words, bit, run(log, pending(words, bit * GMPENDEL))))
                    for name, log, words, bit, exp in trials:
                        e.unserialize(raw)
                        g.write(log, words, bit)
                        g.rolls()
                        e.run(1, hold=hold)
                        r2, _ = g.rolls()
                        _, w1, gm1, _ = g.read()
                        exp1 = run(log, pending(w1, gm1))             # had the frame changed PenBuf or the bit before the roll
                        for P, pre, x, fin in r2:
                            if P is None:
                                tally["split"] += 1
                                rec(case=name, split=True)
                                continue
                            team = int(x >= 12)
                            ok = fin == expect(pre, team, exp, on)
                            late = not ok and (fin == expect(pre, team, exp1, on)          # or the bit set inside the frame, before a new call
                                               or fin == expect(pre, team, run(log, pending(words, gm1)), on))
                            side = "none" if exp is None else "against" if exp == team else "other"
                            rec(case=name, P=P, x=x, pre=pre, d0=fin, team=team, pft=m.w(PFTEAM + x) & 0xFF,
                                joy=int(m.w(PLAYERPAD + x) < 0x8000), run=exp, side=side, ok=ok or late, late=late,
                                **({} if ok or late else dict(log=log, words=words, bit=bit)))
                            tally[("set" if name != "random" else "random", ok or late)] += 1
                    e.unserialize(raw)
                    g.rolls()
                    e.run(1, hold=hold)
                    got, over = g.rolls()
                    after = g.read()
                    for P, pre, x, fin in got:
                        if P is None:
                            tally["split"] += 1
                            rec(case="the game's own log", split=True)
                            continue
                        team = int(x >= 12)
                        pends = [pending(s[1], s[2]) for s in (before, after)]
                        exps = [run(s[0], pd) for s, pd in zip((before, after), pends)]
                        ok = fin == expect(pre, team, exps[0], on)
                        late = not ok and (fin == expect(pre, team, exps[1], on)
                                           or fin == expect(pre, team, run(before[0], pending(before[1], after[2])), on))
                        strict = strict_pending(before[1], before[2])
                        side = "none" if exps[0] is None else "against" if exps[0] == team else "other"
                        sides[side] += 1
                        rec(case="the game's own log", P=P, x=x, pre=pre, d0=fin, team=team, pft=m.w(PFTEAM + x) & 0xFF,
                            joy=int(m.w(PLAYERPAD + x) < 0x8000), run=exps[0], side=side, ok=ok or late, late=late,
                            pend=pends[0], strict=strict, logged=before[3], gm=before[2] & 0xFF, stopped=int(m.w(C.CLOCKSTOP) != 0),
                            **({} if (ok or late) and strict == pends[0] else dict(log=before[0][-6:], words=[w for w in before[1] if w])))
                        tally[("own", ok or late)] += 1
                    if over:
                        tally["more than 16 rolls in a frame"] += 1
                frame += 1
            log, _, _, n_log = g.read()
            rec(case="game end", frames=frame, ended=m.w(C.GSP) >= 3, calls=n_log, marked=g.marked(),
                pfteam=teams, pfteam_end=[m.w(PFTEAM + 2 * k) & 0xFF for k in range(12)],
                goals=[m.w(0x178E), m.w(0x1790)], log_teams="".join("HV"[x[1] >> 7] for x in log))
        print(json.dumps(dict(game=n, frames=frame, ended=m.w(C.GSP) >= 3, calls=n_log, marked=g.marked(), pfteam=teams,
                              own_sides=dict(sides), tally={str(k): v for k, v in tally.items()})), flush=True)


def report(paths):
    for path in paths:
        A = [json.loads(line) for line in open(path)]
        ends = [r for r in A if r["case"] == "game end"]
        split = sum(1 for r in A if r.get("split"))
        R = [r for r in A if r["case"] != "game end" and not r.get("split")]
        if not R:
            print(f"{Path(path).name}: no rolls")
            continue
        print(f"{Path(path).name}: {R[0]['rom']}, option {'on' if R[0]['on'] else 'off'}, {len(ends)} games"
              f"{' with a pad' if R[0]['pad'] else ''}: {len(R)} rolls checked, wrong {sum(not r['ok'] for r in R)}"
              f" (right only by the log / PenBuf after the frame: {sum(r['late'] for r in R)}); left out {split} (checkagr across two video frames)")
        for r in ends:
            print(f"  game {r['game']}: {r['frames']} frames, {'ended' if r['ended'] else 'NOT ended'}, {r['calls']} penalties logged "
                  f"({r['log_teams']}), goals {r['goals']}, the loggers' RAM {'untouched by the game' if r['marked'] else 'WRITTEN BY THE GAME'}; "
                  f"pfteam by object {r['pfteam']}")
        print(f"  P at the jml: {dict(Counter(f'{r['P']:02X}' for r in R))}; rolls with M or X set (8-bit A or X): {sum(1 for r in R if r['P'] & 0x30)}")
        print(f"  pfteam,x against object 0-5 = home: disagree {sum(1 for r in R if (r['pft'] != 0) != r['team'])} of {len(R)}; "
              f"X odd or past the players: {sum(1 for r in R if r['x'] & 1 or r['x'] >= 24)}")
        g = defaultdict(list)
        for r in R:
            kind = "own log" if r["case"] == "the game's own log" else "random logs" if r["case"] == "random" else "set cases"
            g[(kind, r["side"], "person" if r["joy"] else "computer")].append(r)
        for k in sorted(g):
            v = g[k]
            print(f"  {k[0]:12s} {k[1]:8s} {k[2]:9s} {len(v):7d} rolls, as the rule gives {sum(r['ok'] for r in v):7d}; d0 given {min(r['pre'] for r in v)}-{max(r['pre'] for r in v)}")
        own = [r for r in R if r["case"] == "the game's own log"]
        print(f"  own log: {len(own)} rolls; with a call pending {sum(1 for r in own if r['pend'])} (home {sum(1 for r in own if r['pend'] == 1)}, "
              f"visitors {sum(1 for r in own if r['pend'] == 2)}, both {sum(1 for r in own if r['pend'] == 3)}), of them with the clock running "
              f"{sum(1 for r in own if r['pend'] and not r['stopped'])}; a PenBuf entry that is not a penalty counted as a call: "
              f"{sum(1 for r in own if r['pend'] != r['strict'])} (clock running: {sum(1 for r in own if r['pend'] != r['strict'] and not r['stopped'])}); "
              f"the log full: {sum(1 for r in own if r['logged'] >= LOGMAX)}")
        other = [r for r in R if r["side"] == "other" and r["ok"] and not r["late"]]
        if other:
            worst = max(other, key=lambda r: 2 * r["pre"] // 3 - r["d0"])
            diffs = Counter(2 * r["pre"] // 3 - r["d0"] for r in other)
            print(f"  x 2/3: {len(other)} rolls, d0 given {min(r['pre'] for r in other)}-{max(r['pre'] for r in other)}; 2 * d0 // 3 minus the code's value: "
                  f"{dict(sorted(diffs.items()))}; largest at d0 {worst['pre']}: the code {worst['d0']}, 2/3 {2 * worst['pre'] // 3} "
                  f"({worst['d0'] / worst['pre']:.1%}); lowest share {min(r['d0'] / r['pre'] for r in other):.1%}")
        byc = defaultdict(lambda: [0, 0])
        for r in R:
            byc[r["case"]][0] += 1
            byc[r["case"]][1] += r["ok"]
        for c, (n, ok) in byc.items():
            print(f"     {c:58s} {ok:7d} of {n}")
        for r in [r for r in R if not r["ok"]][:6]:
            print("   wrong:", r)
        for r in [r for r in own if r["pend"] != r["strict"]][:4]:
            print("   not a penalty:", {k: r[k] for k in ("f", "pend", "strict", "gm", "stopped", "words", "d0", "pre")})


def whole(rom, out, first, minutes):
    """Whole computer games (snes_60fps_cvc.game: 5-minute periods, penalties On, No Offside, seeded by the game's
    number, nothing held or overwritten) until the minutes are up; each game's Penalty Summary as gen_ref_cvc's
    `penalties`, for gen_even_up_check's games()."""
    import time
    import lowload
    import snes_60fps_cvc as C
    lowload.gentle()

    def extra(e, m):
        n = min(m.w(PENSUMLEN), LOGMAX)
        b = lambda a: (lambda buf, o: buf[o])(*m.at(a))
        return dict(logged=m.w(PENSUMLEN), pensum=[dict(period=m.w(PENSUM + 4 * i) >> 14, secs=m.w(PENSUM + 4 * i) & 0x3FFF,
                                                       team=b(PENSUM + 4 * i + 2) >> 7, pen=b(PENSUM + 4 * i + 3)) for i in range(n)])
    t0, n = time.time(), first
    while time.time() - t0 < minutes * 60:
        r = C.game(str(rom), n, extra)
        r["pen_counts"], r["penalties"] = r.pop("penalties"), r.pop("pensum")
        with open(out, "a") as f:
            f.write(json.dumps(r) + "\n")
        print(n, len(r["penalties"]), r["goals"], r["frames"], r["optpen_found"], round(time.time() - t0), flush=True)
        n += 1


def code(rom):
    L = find(rom)
    print(f"{Path(rom).name}: {'SA-1' if L['sa1'] else 'LoROM'}, header {L['header']}; checkagr at file ${L['checkagr']:06X} "
          f"(${snes_at(L['checkagr']):06X}), its jml at ${L['hook']:06X}; the new code "
          + (f"at file ${L['new']:06X} (${snes_at(L['new']):06X})" if L["new"] is not None else "absent") + f"; randomd0 ${L['rnd']:06X}"
          + (f"; the new code {L['tail'] + 4} bytes ({'second' if V2 else 'first'} build)" if L["new"] is not None else ""))
    print("x 2/3 as the code works it out, against 2 * d0 // 3, for d0 = 8 .. 640 in eights: largest difference",
          max((2 * d // 3 - two_thirds(d), d) for d in range(8, 641, 8)), "; every d0 1 .. 960:",
          max((2 * d // 3 - two_thirds(d), d) for d in range(1, 961)), "; d0 that become 0:", [d for d in range(1, 961) if not two_thirds(d)])


if __name__ == "__main__":
    if sys.argv[1] == "play":
        opt = sys.argv[5:]
        num = lambda key, default: next((int(a.split("=")[1]) for a in opt if a.startswith(key + "=")), default)
        play(sys.argv[2], sys.argv[3], int(sys.argv[4]), "pad" in opt, num("first", 0), num("frames", 60 * 60 * 25), "natural" in opt)
    elif sys.argv[1] == "report":
        report(sys.argv[2:])
    elif sys.argv[1] == "games":
        whole(sys.argv[2], sys.argv[3], int(sys.argv[4]), float(sys.argv[5]))
    elif sys.argv[1] == "summary":
        import gen_even_up_check
        gen_even_up_check.games(sys.argv[2:])
    else:
        code(sys.argv[2])
