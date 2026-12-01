"""The SNES hot / cold roll simulated exactly (RandomWord: two 16-bit shift registers, feedback $1D87, summed;
randoma8; Create_HotCold_Table from byte $26F down, magnitude 0-13 limited to 12, negative when the first register's
bit 4 is clear). Per roster slot (52: 26 home, 26 away), the effect on a stat as setplayer applies it: a negative byte
maxes the stat (lsr / lsr of the unsigned byte: the sign bug), a positive one adds byte / 4 (0-3).
python hc_sim.py GAMES"""
import random, sys, statistics as S

def step(s):
    if s == 0: s = None
    return s

def make_table(s1, s2):
    out = [0] * 624
    for x in range(0x26F, -1, -1):
        # RandomWord
        a = s1 or 0xA5A5
        c = a & 0x8000; a = (a << 1) & 0xFFFF
        if c: a ^= 0x1D87
        s1 = a
        b = s2 or 0xB4B4
        c = b & 0x8000; b = (b << 1) & 0xFFFF
        if c: b ^= 0x1D87
        s2 = b
        w = (s1 + s2) & 0xFFFF
        m = ((w & 0xFF) * 14) >> 8
        m = min(m, 12)
        out[x] = m if s1 & 0x10 else (-m) & 0xFF
    return out

def effect(byte, base=10):
    return 15 if byte >= 128 else min(15, base + (byte >> 2))

def slot_stats(tables):
    """Per slot: share of cold stats, mean effective stat for a base of 10 (a 4 rating), share of 'low' games (2 or
    fewer of the 12 stats cold and no positive above 7)."""
    res = []
    for p in range(52):
        cold, eff, low = [], [], 0
        for t in tables:
            row = t[12 * p:12 * p + 12]
            nc = sum(v >= 128 for v in row)
            cold.append(nc / 12)
            eff.append(S.mean(effect(v) for v in row))
            low += nc <= 2
        res.append((S.mean(cold), S.mean(eff), low / len(tables)))
    return res

def spread(res, n):
    cold = [r[0] for r in res]; low = [r[2] for r in res]
    # binomial expectation of the spread of slot means if every slot were alike
    pc = S.mean(cold); exp_sd = (pc * (1 - pc) / (12 * n)) ** 0.5
    pl = S.mean(low); exp_sdl = (pl * (1 - pl) / n) ** 0.5
    return (f"cold share {pc:.3f}, slot sd {S.pstdev(cold):.4f} (chance alone {exp_sd:.4f}), range "
            f"{min(cold):.3f}-{max(cold):.3f}; low games {pl:.3f}, slot sd {S.pstdev(low):.4f} (chance {exp_sdl:.4f}), "
            f"range {min(low):.3f}-{max(low):.3f}")

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    rnd = random.Random(1)
    print("uniform seeds:", spread(slot_stats([make_table(rnd.randrange(1, 65536), rnd.randrange(1, 65536)) for _ in range(n)]), n))
    print("second word fixed ($B4B4), first uniform:", spread(slot_stats([make_table(rnd.randrange(1, 65536), 0xB4B4) for _ in range(n)]), n))
    base1, base2 = 0x3A51, 0x9C07
    print("both near fixed values (+0..300):", spread(slot_stats([make_table((base1 + rnd.randrange(300)) & 0xFFFF, (base2 + rnd.randrange(3)) & 0xFFFF) for _ in range(n)]), n))
