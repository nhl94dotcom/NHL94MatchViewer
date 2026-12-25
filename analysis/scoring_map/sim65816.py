"""Runs py65816.py's code without a console: the few 65816 instructions the compiler writes (16-bit registers), the SA-1's arithmetic unit and a
flat data bank. For checking the compiled SNES ROM bot against its Python on made-up play, and for its cost.

python sim65816.py [N] [SEED]      N decisions a seed, 4 seeds: the ROM code's buttons and whole state against brain.py's; instructions and cycles
Cycles: the SA-1's own count, memory in BW-RAM two cycles a byte, ROM and I-RAM one."""
import random
import sys

import py65816 as P

NAME = {v: k for k, v in P.OPS.items()}
LEN = {n: 1 + P.SIZE.get(n.partition("_")[2], 0) for n in P.OPS}
BRN = {v: k for k, v in P.BR.items()}
GAME = dict(X=0x6D55, Y=0x6DB7, POS=0x6F43, FLAGS=0x7283, ATTR=0x6E03, FACE=0x7163, SHP=0x7363, PZ=0x6DF9)
RAM = 0xC000


class Sim:
    def __init__(self, code, org=0x8000):
        self.c, self.org, self.m = code, org, bytearray(65536)
        self.unit, self.ma, self.res = 0, 0, 0
        self.ops, self.cycles = 0, 0

    def rd(self, a):
        return self.m[a] | self.m[a + 1] << 8

    def wr(self, a, v):
        self.m[a], self.m[a + 1] = v & 255, v >> 8 & 255

    def call(self, at):
        c, org, m = self.c, self.org, self.m
        pc, a, x, y, cf, zn, v, st = at - org, 0, 0, 0, 0, 0, 0, [None]
        neg = zero = False
        rd, wr = self.rd, self.wr
        while True:
            b = c[pc]
            self.ops += 1
            if b in BRN:
                d = c[pc + 1]
                pc += 2
                self.cycles += 2
                n = BRN[b]
                t = {"bpl": not neg, "bmi": neg, "bvc": not v, "bvs": v, "bcc": not cf, "bcs": cf, "bne": not zero, "beq": zero}[n]
                if t:
                    pc += d - 256 if d > 127 else d
                    self.cycles += 1
                continue
            if b == 0x80:
                d = c[pc + 1]
                pc += 2 + (d - 256 if d > 127 else d)
                self.cycles += 3
                continue
            if b == 0x82:
                d = c[pc + 1] | c[pc + 2] << 8
                pc += 3 + (d - 65536 if d > 32767 else d)
                self.cycles += 4
                continue
            if b == 0x20:
                st.append(pc + 3)
                pc = (c[pc + 1] | c[pc + 2] << 8) - org
                self.cycles += 6
                continue
            if b == 0x22:                            # find.asm, by Library
                a = self.far(c[pc + 1] | c[pc + 2] << 8, a, y) & 0xFFFF
                pc += 4
                self.cycles += 8
                continue
            if b == 0xE0:                            # cpx #
                r = x - (c[pc + 1] | c[pc + 2] << 8)
                cf, zero, neg = r >= 0, r == 0, bool(r & 0x8000)
                pc += 3
                self.cycles += 3
                continue
            n = NAME[b]
            if n == "sep":                           # sep #$20 / lda #mode / sta.l $2250 / rep #$20
                self.unit = c[pc + 3]
                pc += 10
                self.cycles += 13
                continue
            if n == "rts":
                self.cycles += 6
                pc = st.pop()
                if pc is None:
                    return a
                continue
            op, _, k = n.partition("_")
            i = c[pc + 1] | c[pc + 2] << 8 if k in ("i", "a", "x") else c[pc + 1] if k == "s" else int.from_bytes(c[pc + 1:pc + 4], "little") if k else 0
            pc += LEN[n]
            self.cycles += {"": 2, "i": 3, "a": 7, "x": 7, "s": 5, "l": 6, "lx": 6}[k]
            if op == "sta":
                if k == "l":
                    if i == 0x2251:
                        self.ma = a
                    elif i == 0x2253:
                        s = lambda q: q - 65536 if q & 0x8000 else q
                        if self.unit:
                            q, r = divmod(s(self.ma), a)
                            self.res = q & 0xFFFF | (r & 0xFFFF) << 16
                        else:
                            self.res = s(self.ma) * s(a) & 0xFFFFFFFF
                    else:
                        raise ValueError(hex(i))
                else:
                    wr(i + (x if k == "x" else 0), a)
                continue
            if op in ("stx", "stz"):
                wr(i, x if op == "stx" else 0)
                continue
            if k == "i":
                o = i
            elif k == "a":
                o = rd(i)
            elif k == "x":
                o = rd(i + x & 0xFFFF)
            elif k == "s":
                o = st[-((i + 1) // 2)]
            elif k == "l":
                o = self.res >> 8 * (i - 0x2306) & 0xFFFF
            elif k == "lx":
                p = (i & 0xFFFF) + x - org
                o = c[p] | c[p + 1] << 8
            r = None
            if op == "lda": r = a = o
            elif op == "ldx": r = x = o
            elif op == "ldy": r = y = o
            elif op in ("adc", "sbc"):
                if op == "sbc": o ^= 0xFFFF
                q = a + o + int(cf)
                v = bool(~(a ^ o) & (a ^ q) & 0x8000)
                cf = q > 0xFFFF
                r = a = q & 0xFFFF
            elif op == "and": r = a = a & o
            elif op == "ora": r = a = a | o
            elif op == "eor": r = a = a ^ o
            elif op == "cmp":
                q = a - o
                cf, r = q >= 0, q & 0xFFFF
            elif op in ("inc", "dec", "asl", "lsr", "rol", "ror"):
                q = o if k else a
                w = int(cf)
                if op == "inc": q = q + 1 & 0xFFFF
                elif op == "dec": q = q - 1 & 0xFFFF
                elif op == "asl": cf, q = bool(q & 0x8000), q << 1 & 0xFFFF
                elif op == "rol": cf, q = bool(q & 0x8000), (q << 1 | w) & 0xFFFF
                elif op == "lsr": cf, q = bool(q & 1), q >> 1
                else: cf, q = bool(q & 1), q >> 1 | w << 15
                r = q
                if k:
                    wr(i, q)
                    self.cycles += 5
                else: a = q
            elif op == "clc": cf = False
            elif op == "sec": cf = True
            elif op == "pha": st.append(a); self.cycles += 2
            elif op == "phx": st.append(x); self.cycles += 2
            elif op == "pla": r = a = st.pop(); self.cycles += 3
            elif op == "plx": r = x = st.pop(); self.cycles += 3
            elif op == "ply": r = y = st.pop(); self.cycles += 3
            elif op == "tax": r = x = a
            elif op == "txa": r = a = x
            elif op == "tay": r = y = a
            elif op == "tya": r = a = y
            elif op == "dex": r = x = x - 1 & 0xFFFF
            elif op == "dey": r = y = y - 1 & 0xFFFF
            elif op == "xba":
                a = (a << 8 | a >> 8) & 0xFFFF
                zero, neg = not a & 255, bool(a & 128)
            elif op != "nop": raise ValueError(n)
            if r is not None:
                zero, neg = r == 0, bool(r & 0x8000)


def main(n=5000, seed=1):
    import snes_rom_bot_twin as T
    c = P.Compiler(T.BRAIN)
    code, sym, _ = c.build(RAM, GAME)
    print(f"{len(code)} bytes of code, memory ${RAM:X}-${c.end - 1:X}")
    state = [v for v, k in c.vars.items() if k == "state"]
    cost, ops = [], []
    for sd in range(seed, seed + 4):
        team, level, rng = sd % 2, (0, 2, 3, 4)[sd // 2 % 4], random.Random(sd)
        m, e = T.new(team, 777 + sd, level), Sim(code)
        lib = T.snes_rom_bot_plays.library()
        at = c.addr

        def far(entry, a, y, e=e):
            if entry - 0x8000 == 3:
                e.wr(at["nn_seq"], lib.seq(e.rd(at["nn_at"])))
            elif entry - 0x8000 == 6:
                e.wr(at["nn_seq"], e.rd(at["nn_seq"]) + 1)
                return lib.press[e.rd(at["nn_seq"]) - 1]
            else:
                found, _ = lib.find([e.rd(at[f"nn_q{k}"]) for k in range(6)], e.rd(at["nn_at"]) if a else -1, y)
                if found < 0:
                    return 0
                e.wr(at["nn_at"], found)
                e.wr(at["nn_pad"], lib.pad[found])
                return 1
            return a
        e.far = far
        e.call(sym["reset"])
        for v in state + ["my0", "level"]:
            e.wr(c.addr[v], getattr(m, v) & 0xFFFF)
        kinds = {}
        for i, (arr, pz, ots, ps, owner) in zip(range(n), T.made_up(rng)):
            for a, v in arr.items():
                getattr(m, a)[:15] = v
                for k, q in enumerate(v):
                    e.wr(c.addr[a] + 2 * k, q & 0xFFFF)
            m.PZ, m.ots, m.ps, m.owner, m.ticks = pz, ots, ps, owner, rng.choice((1, 1, 1, 2))
            for v in ("PZ", "ots", "ps", "owner", "ticks"):
                e.wr(c.addr[v], getattr(m, v) & 0xFFFF)
            e.ops, e.cycles, e.unit = 0, 0, 1        # (the game leaves the unit dividing at times)
            a, b = m.step(), e.call(sym["step"])
            cost.append(e.cycles)
            ops.append(e.ops)
            kinds[m.phase] = kinds.get(m.phase, 0) + 1
            bad = [(v, getattr(m, v), e.rd(c.addr[v])) for v in state if (getattr(m, v) & 0xFFFF) != e.rd(c.addr[v])]
            if a & 0xFFFF != b or bad:
                print(f"seed {sd} decision {i}: Python {a}, code {b}; {bad[:6]} owner {owner} me {m.me} phase {m.phase} ps {ps}")
                return 1
        print(f"seed {sd}: {n} decisions, buttons and state the same; decisions by phase {dict(sorted(kinds.items()))}", flush=True)
    cost.sort()
    ops.sort()
    pick = lambda v, q: v[min(len(v) - 1, int(q * len(v)))]
    print("a decision, raster lines (682 SA-1 cycles each): " + ", ".join(f"{w} {pick(cost, q) / 682:.1f}" for w, q in (("median", .5), ("90%", .9), ("99%", .99), ("most", 1)))
          + f"; instructions: median {pick(ops, .5)}, most {ops[-1]}")


if __name__ == "__main__":
    sys.exit(main(*map(int, sys.argv[1:])))
