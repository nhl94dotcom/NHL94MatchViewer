"""NOSE4Web's shots on aim, no bobbles and let-through options on NHL '95 W18 (2026-12-23): computer games on each ROM
(gen95_ref_cvc's set-up: 5-minute periods, penalties On Except Off-sides, line changes off, the seed from the game's
number, the computer on both sides) and, in counting copies, the game's own events counted in free work RAM. The same
sites as gen_aim_bobble_through_check.py on NHL 94, at W18's addresses:

  copy KINDS ROM OUT   a counting copy; KINDS a comma list of
     bob    the stick bobble (move.b #8,nopuck at $7BA80): count +$04, and per bobble the skater's position byte and
            the shot-in-flight word $BEF4 (+$200 + 4 n, 64 kept)
     aim    doshot's aim (the btst at $84CB4: every shot, by distance d3 / 32 at +$100 + 2 x band, all +$08; the
            scatter's entry at $84CEE: +$180 + 2 x band; the rest took the perfect path)
     let    NOSE4Web's let-through ($1DADF6): each roll (+$00) and let-through (+$02), both by the save attribute + 15
            (d1: +$300 + 4 x d1), and each let-through's period and clock (+$280 + 4 n, 32 kept)
           Counters at CTR (work RAM; checked to stay zero in the plain builds' games). The copy's checksum is set.
  play ROM OUT GAMES [FIRST]   the games: goals (each with its period and clock), shots on goal, giveaways and
                               takeaways (the teams' totals, $FFEB00 / $FFEE66), and the counters at the end
                               -> OUT (jsonl, a game a line)
  trace ROM GAME               a counting copy's game played again from its seed: after each let-through the puck
                               (record 14) for 90 frames, every 6th: x, y, z, its last carrier, the score
  report OUT ...               side by side

The checksum: W18 checks it at power-on, so a copy's header word $18E is set to the sum of the words from $200."""
import json
import struct
import sys
from collections import Counter
from pathlib import Path

import gen95_fight_check as F
import lowload
from emu import Emu

GSP, CLOCK, SEED = 0xC020, 0xC022, 0xCC6A
SCORE = (0xC294, 0xC5FA)
SHOTS = (0xC288, 0xC5EE)
GIVE = (0xEB00, 0xEE66)                          # giveaways, takeaways at +2
BASE, SZ = 0xAC62, 0x80
CTR = 0xF800                                     # $FFF800-$FFFBFF
CODE = (0x1DAF00, 0x1DB800)                      # free ROM after NOSE4Web's code (the first free; giveaways builds use the first)
H = bytes.fromhex


def w16(v):
    return f"{v & 0xFFFF:04X}"


def copy(kinds, rom, out):
    d = bytearray(Path(rom).read_bytes())
    at = next(a for a in CODE if d[a:a + 0x100] == b"\xff" * 0x100)
    c = CTR

    def put(code):
        nonlocal at
        d[at:at + len(code)] = code
        a = at
        at += (len(code) + 15) // 16 * 16
        return a

    def jsr(a):
        return H(f"4EB9{a:08X}")

    band = "48E7C080 3203 E249 E249 E249 E249 E249 0C41001F 6304 323C001F D241"
    for k in kinds.split(","):
        if k == "bob":
            assert d[0x7BA80:0x7BA86] == H("157c0008005e")
            a = put(H(("157C0008005E 48E78080 3038" + w16(c + 4) + " 0240003F E548 41F8" + w16(c + 0x200) +
                       " 11AA00350000 31B8BEF40002 4CDF0101 5278" + w16(c + 4) + " 4E75").replace(" ", "")))
            d[0x7BA80:0x7BA86] = jsr(a)
        elif k == "aim":
            assert d[0x84CB4:0x84CBA] == H("08380004bef0") and d[0x84CEE:0x84CF4] == H("4240102b006d")
            a = put(H((band + " 5278" + w16(c + 8) + " 41F8" + w16(c + 0x100) + " 52701000 4CDF0103 08380004BEF0 4E75")
                      .replace(" ", "")))
            b = put(H((band + " 41F8" + w16(c + 0x180) + " 52701000 4CDF0103 4240 102B006D 4E75").replace(" ", "")))
            d[0x84CB4:0x84CBA] = jsr(a)
            d[0x84CEE:0x84CF4] = jsr(b)
        elif k == "let":
            assert d[0x1DAE24:0x1DAE2A] == H("4eb90007c63a") and d[0x1DAE32:0x1DAE38] == H("157c0010005e")
            roll = put(H(("48E78080 302F0012 0240003F E548 41F8" + w16(c + 0x300) + " 52700000 5278" + w16(c) +
                          " 4CDF0101 4EF90007C63A").replace(" ", "")))
            let = put(H(("157C0010005E 48E78080 3001 0240003F E548 41F8" + w16(c + 0x300) + " 52700002 "
                         "3038" + w16(c + 2) + " 0240001F E548 41F8" + w16(c + 0x280) + " 31B8C0200000 31B8C0220002 "
                         "5278" + w16(c + 2) + " 4CDF0101 4E75").replace(" ", "")))
            d[0x1DAE24:0x1DAE2A] = jsr(roll)
            d[0x1DAE32:0x1DAE38] = jsr(let)
        else:
            raise SystemExit(f"unknown kind {k}")
    d[0x18E:0x190] = struct.pack(">H", sum(struct.unpack(">%dH" % ((len(d) - 0x200) // 2), d[0x200:])) & 0xFFFF)
    Path(out).write_bytes(d)


def game(rom, n, watch=None):
    e = Emu(rom)
    F.to_setup(e)
    e.setb(F.ROW + 3, 0)                       # 5-minute periods
    e.setb(F.ROW + 6, 2)                       # penalties: On, Except Off-sides
    e.setb(F.ROW + 7, 1)                       # line changes off
    e.run(6, hold=["START"]); e.run(300); e.run(6, hold=["START"]); e.run(60); e.run(1800)
    for _ in range(6):
        e.run(6, hold=["START"]); e.run(300)
    e.setl(SEED, (0x2545F491 * (n + 1)) & 0xFFFFFFFF or 1)
    goals, score = [], (e.w(SCORE[0]), e.w(SCORE[1]))
    gw = [e.w(GIVE[t] + 2 * k) for t in (0, 1) for k in (0, 1)]
    changes, lets, nlet = [], [], 0
    frame, still, last = 0, 0, None
    while e.w(GSP) < 3 and frame < 60 * 60 * 40:
        if frame % 60 == 0:
            e.setw(0xBF4C, 0)
            e.setw(0xBF4E, 0)
            for k in range(12):
                e.setb(BASE + SZ * k + 0x62, e.b(BASE + SZ * k + 0x62) & ~8)
            c = e.w(CLOCK)
            still = still + 1 if c == last else 0
            last = c
            if frame % 3600 == 0:
                lowload.breathe()
        e.run(1, hold=["START"] if still >= 8 and frame % 60 < 2 else [])
        frame += 1
        if watch:
            watch(e, frame)
        g2 = [e.w(GIVE[t] + 2 * k) for t in (0, 1) for k in (0, 1)]
        if g2 != gw:
            changes += [[frame, i >> 1, i & 1, g2[i] - gw[i]] for i in range(4) if g2[i] != gw[i]]
            gw = g2
        if e.w(CTR + 2) != nlet:
            nlet = e.w(CTR + 2)
            lets.append(frame)
        now = (e.w(SCORE[0]), e.w(SCORE[1]))
        if now != score:
            goals += [[t, e.w(GSP), e.w(CLOCK)] for t in (0, 1) if now[t] > score[t]]
            score = now
    ctr = bytes(e.ram[CTR:CTR + 0x400])
    return {"game": n, "rom": Path(rom).name, "frames": frame, "reached": e.w(GSP), "goals": goals,
            "score": list(score), "shots": [e.w(a) for a in SHOTS],
            "give": [[e.w(a), e.w(a + 2)] for a in GIVE], "ctr": ctr.hex(), "changes": changes, "lets": lets}


def trace(rom, n):
    e = Emu(rom)
    F.to_setup(e)
    e.setb(F.ROW + 3, 0)
    e.setb(F.ROW + 6, 2)
    e.setb(F.ROW + 7, 1)
    e.run(6, hold=["START"]); e.run(300); e.run(6, hold=["START"]); e.run(60); e.run(1800)
    for _ in range(6):
        e.run(6, hold=["START"]); e.run(300)
    e.setl(SEED, (0x2545F491 * (n + 1)) & 0xFFFFFFFF or 1)
    P = BASE + SZ * 14
    frame, still, last, lets, follow = 0, 0, None, 0, 0
    while e.w(GSP) < 3 and frame < 60 * 60 * 40:
        if frame % 60 == 0:
            e.setw(0xBF4C, 0)
            e.setw(0xBF4E, 0)
            for k in range(12):
                e.setb(BASE + SZ * k + 0x62, e.b(BASE + SZ * k + 0x62) & ~8)
            c = e.w(CLOCK)
            still = still + 1 if c == last else 0
            last = c
        e.run(1, hold=["START"] if still >= 8 and frame % 60 < 2 else [])
        frame += 1
        if e.w(CTR + 2) != lets:
            lets = e.w(CTR + 2)
            follow = 90
            print(f"let-through {lets}: period {e.w(GSP)} clock {e.w(CLOCK)} score {e.w(SCORE[0])}-{e.w(SCORE[1])}")
        if follow:
            if follow % 6 == 0:
                print(f"   {90 - follow:3d}: puck {e.sw(P)}, {e.sw(P + 0x14)}, {e.sw(P + 0x18)}  "
                      f"carrier byte {e.b(P + 0x60):02X} last {e.b(P + 0x61):02X}  score {e.w(SCORE[0])}-{e.w(SCORE[1])}")
            follow -= 1


def play(rom, out, games, first):
    lowload.gentle()
    out = Path(out)
    for n in range(first, first + games):
        r = game(rom, n)
        with out.open("a") as fh:
            fh.write(json.dumps(r) + "\n")
        print(json.dumps({k: r[k] for k in ("game", "frames", "score", "shots", "give")}), flush=True)
        lowload.breathe()


def report(files):
    for f in files:
        rows = [json.loads(x) for x in Path(f).read_text().splitlines()]
        rows = [r for r in rows if r["reached"] >= 3]
        t = Counter()
        bands, attr, bob, after = Counter(), Counter(), Counter(), Counter()
        dirty = 0
        for r in rows:
            t["goals"] += sum(r["score"])
            t["shots"] += sum(r["shots"])
            t["give"] += sum(g[0] for g in r["give"])
            t["take"] += sum(g[1] for g in r["give"])
            c = bytes.fromhex(r["ctr"])

            def w(o):
                return struct.unpack_from("<H", c, o)[0]   # the emulator's host order: little-endian words
            dirty += any(c)
            t["rolls"] += w(0)
            t["lets"] += w(2)
            t["bobbles"] += w(4)
            t["aimed"] += w(8)
            for b in range(32):
                bands[(b, "all")] += w(0x100 + 2 * b)
                bands[(b, "scatter")] += w(0x180 + 2 * b)
            for d1 in range(56):                    # +$3E0 on: the stack reaches it in deep calls
                attr[(d1 - 15, "rolls")] += w(0x300 + 4 * d1)
                attr[(d1 - 15, "lets")] += w(0x302 + 4 * d1)
            for i in range(min(w(4), 64)):
                pos, fl = c[(0x200 + 4 * i) ^ 1], w(0x202 + 4 * i)
                bob[("goalie" if pos == 0 else "skater", "shot in flight" if fl & 0x1000 else "no shot")] += 1
            for i in range(min(w(2), 32)):
                per, clk = w(0x280 + 4 * i), w(0x282 + 4 * i)
                after["goal" if any(g[1] == per and 0 <= clk - g[2] <= 3 for g in r["goals"]) else "no goal"] += 1
        n = len(rows) or 1
        print(f"== {Path(f).name}: {len(rows)} games")
        print(f"   goals {t['goals']} ({t['goals'] / n:.2f} a game), shots on goal {t['shots']} ({t['shots'] / n:.1f}), "
              f"shooting {100 * t['goals'] / max(1, t['shots']):.1f}%; giveaways {t['give']}, takeaways {t['take']}"
              f"{'' if dirty else '; counters all zero'}")
        if t["bobbles"]:
            print(f"   stick bobbles {t['bobbles']}: {dict(bob)}")
        if t["aimed"]:
            print(f"   doshot's aim, {t['aimed']} shots, perfect / scattered by distance:",
                  " ".join(f"{32 * b}-{32 * b + 31}: {bands[(b, 'all')] - bands[(b, 'scatter')]}/{bands[(b, 'scatter')]}"
                           for b in range(32) if bands[(b, "all")]))
        if t["rolls"]:
            print(f"   let-through rolls {t['rolls']}, let-throughs {t['lets']} ({100 * t['lets'] / t['rolls']:.1f}%); "
                  f"each let-through: {dict(after)}")
            print("     by save attribute:", " ".join(f"{a}: {attr[(a, 'lets')]}/{attr[(a, 'rolls')]}"
                                                 for a in sorted({k[0] for k in attr if attr[k]})))


if __name__ == "__main__":
    if sys.argv[1] == "copy":
        copy(sys.argv[2], sys.argv[3], sys.argv[4])
    elif sys.argv[1] == "trace":
        trace(sys.argv[2], int(sys.argv[3]))
    elif sys.argv[1] == "play":
        play(sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5]) if len(sys.argv) > 5 else 0)
    else:
        report(sys.argv[2:])
