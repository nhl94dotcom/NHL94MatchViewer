"""NOSE4Web's shots on aim, no bobbles and let-through options, NHL94 SNES retail (2026-12-22): computer games recorded
and converted (cvc_record.py snes, the same seeds and matchups on every ROM) and summed up side by side, as
gen_aim_bobble_through_check.py does for the Genesis.

  boblog ROM OUT  a copy logging each stick bobble (the catch test's failure in the puck-to-stick routine, ldy $91 /
                  lda #8 before sta nopuck,y at $9E:F714): a count at $7E:F104, and per bobble the skater's position
                  and sflags ($7E:F300 + 4 n, 64 kept). sflags bit $1000 is sf2shot (a shot in flight).
  log ROM OUT     a copy of a let-through build (NOSE4Web's code at $9B:FFAD, hooked from $9E:F0D5) counting each roll
                  ($7E:F100) and each let-through ($7E:F102), both by $A9 at the roll ($7E:F400 + 4 x ($A9 & 63)), and
                  logging each let-through's period, clock and $A9 ($7E:F200 + 8 n, 64 kept)
  report RUN ...  per run folder (cvc_record's OUT): goals, the game's shots on goal, shooting %, xG, one-timers, results
                  and save kinds, bobbled passes, steals, and the counters above from the last RAM snapshot

Free room used: ROM $F7C00-$F7CFF (bank $9E, $FF there on retail and the builds), work RAM $7E:F100-$F4FF (free on
retail: STUDY_NOTES). The last full snapshot is up to 10 s (real) before the game's end, so the last seconds' counts
can be missing."""
import gzip
import json
import struct
import sys
from collections import Counter
from pathlib import Path

RAM = 0x20000
H = bytes.fromhex


# Each layout: the catch test's failure (ldy $91 / lda #8 / sta nopuck,y), NOSE4Web's let-through code's jsl rand
# (and rand's address) and its let-through (ldy $91 / lda #$10); where the counters live (long addresses the game's
# CPU can write: work RAM on the 1 MB ROM, BW-RAM $40:5000 on the SA-1 World Cup, where $40:4800-$5FFF is never
# written: STUDY_NOTES); sflags, position, period and clock as that CPU sees them.
LAYOUTS = {
    "retail": dict(catch=0xF7714, rand=0xDFFE0, rand_to=0x9BB370, let=0xDFFE8, base=0x7EF100, sflags=0x7E15D8,
                   pos=0x0F43, period=0x7E1630, clock=0x7E1632),
    "sa1": dict(catch=0xF7797, rand=0xDFB21, rand_to=0x9BB2F6, let=0xDFB29, base=0x405000, sflags=0x0075D8,
                pos=0x6F43, period=0x007630, clock=0x007632),
}
# counters from base: +0 rolls, +2 let-throughs, +4 stick bobbles; +$100 let-through log (8 a row: period, clock,
# $A9), +$200 bobble log (4 a row: position, sflags), +$300 rolls / let-throughs by $A9 & 63 (4 a row)


def layout(d):
    return "sa1" if len(d) > 0x7FD6 and d[0x7FD5] == 0x23 else "retail"


def lng(a, off=0):
    a += off
    return bytes((a & 0xFF, (a >> 8) & 0xFF, a >> 16)).hex()


def absw(a):
    return bytes((a & 0xFF, a >> 8)).hex()


def boblog(rom, out):
    d = bytearray(Path(rom).read_bytes())
    L = LAYOUTS[layout(d)]
    b = L["base"]
    code = H(f"AF{lng(b, 4)} 1A 8F{lng(b, 4)} 3A 293F00 0A 0A DA AA A491 B9{absw(L['pos'])} 9F{lng(b, 0x200)} "
             f"AF{lng(L['sflags'])} 9F{lng(b, 0x202)} FA A491 A90800 6B".replace(" ", ""))
    assert d[L["catch"]:L["catch"] + 5] == H("a491a90800") and d[0xF7C00:0xF7C40] == b"\xff" * 0x40
    d[L["catch"]:L["catch"] + 5] = H("2200FC9EEA")
    d[0xF7C00:0xF7C00 + len(code)] = code
    Path(out).write_bytes(d)


def log(rom, out):
    d = bytearray(Path(rom).read_bytes())
    L = LAYOUTS[layout(d)]
    b = L["base"]
    roll = H(f"48 DA AF{lng(b)} 1A 8F{lng(b)} A5A9 293F00 0A 0A AA BF{lng(b, 0x300)} 1A 9F{lng(b, 0x300)} FA 68 "
             f"5C{lng(L['rand_to'])}".replace(" ", ""))
    let = H((f"AF{lng(b, 2)} 1A 8F{lng(b, 2)} 3A 293F00 0A 0A 0A DA AA AF{lng(L['period'])} 9F{lng(b, 0x100)} "
             f"AF{lng(L['clock'])} 9F{lng(b, 0x102)} A5A9 9F{lng(b, 0x104)} "
             f"A5A9 293F00 0A 0A AA BF{lng(b, 0x302)} 1A 9F{lng(b, 0x302)} FA A491 A91000 6B").replace(" ", ""))
    assert d[L["rand"]:L["rand"] + 4] == H("22" + lng(L["rand_to"])) and d[L["let"]:L["let"] + 5] == H("a491a91000")
    assert d[0xF7C80:0xF7D00] == b"\xff" * 0x80
    d[L["rand"]:L["rand"] + 4] = H("2280FC9E")          # the roll: count, then rand (jml)
    d[L["let"]:L["let"] + 5] = H("22C0FC9EEA")          # the let-through: count and log, then ldy $91 / lda #$10
    d[0xF7C80:0xF7C80 + len(roll)] = roll
    d[0xF7CC0:0xF7CC0 + len(let)] = let
    Path(out).write_bytes(d)


class Counters:
    """The counters at a game's end: work RAM's last snapshot, or on an SA-1 build bwram_last.bin."""
    def __init__(self, cap):
        bw = cap / "bwram_last.bin"
        if bw.exists():
            self.ram, self.base = bw.read_bytes(), LAYOUTS["sa1"]["base"]
            self.off = 0x400000
        else:
            self.ram, self.base, self.off = last_ram(cap), LAYOUTS["retail"]["base"], 0x7E0000

    def w(self, rel):
        return struct.unpack_from("<H", self.ram, self.base - self.off + rel)[0]


def last_ram(cap):
    with gzip.open(cap / "full.bin.gz", "rb") as fh:
        data = fh.read()
    n = len(data) // (8 + RAM)
    return data[(n - 1) * (8 + RAM) + 8:n * (8 + RAM)]


def load(f):
    t = f.read_text(encoding="utf-8")
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


def report(runs):
    for run in map(Path, runs):
        tot, res, saves, by_a9, after, bob = Counter(), Counter(), Counter(), Counter(), Counter(), Counter()
        for f in sorted((run / "matches").glob("cvc_snes_*.js")):
            m = load(f)
            tot["games"] += 1
            tot["goals"] += len(m["goals"])
            tot["sog"] += sum(m["shots"][-2:]) if isinstance(m["shots"][-1], int) else sum(m["shots"][-1])
            for s in m["shotList"]:
                res[s["result"]] += 1
                tot["xg"] += s.get("xg") or 0
                if s["result"] == "save":
                    saves[s.get("save")] += 1
                if s["kind"] == "one-timer":
                    tot["ot"] += 1
                    tot["ot_goal"] += s["result"] == "goal"
            tot["bobbles"] += len(m.get("bobbles", []))
            tot["passes"] += len(m.get("passes", []))
            tot["steals"] += sum(t.get("how") in ("poke check", "stick steal") for t in m.get("turnovers", []))
            cap = run / "captures" / f.stem
            if not (cap / "full.bin.gz").exists():
                continue
            c = Counters(cap)
            nb = c.w(4)
            tot["stick_bobbles"] += nb
            for n in range(min(nb, 64)):
                pos, fl = c.w(0x200 + 4 * n), c.w(0x202 + 4 * n)
                bob[("goalie" if pos == 0 else "skater", "shot in flight" if fl & 0x1000 else "no shot")] += 1
            rolls, lets = c.w(0), c.w(2)
            tot["rolls"] += rolls
            tot["lets"] += lets
            for n in range(min(lets, 64)):
                per, clk = c.w(0x100 + 8 * n), c.w(0x102 + 8 * n)
                near = [s for s in m["shotList"] if m["period"][s["f"]] == per and 0 <= m["clock"][s["f"]] - clk <= 3]
                after[near[-1]["result"] if near else "no shot found"] += 1
            for a in range(64):
                r = c.w(0x300 + 4 * a)
                if r:
                    by_a9[(a, "rolls")] += r
                    by_a9[(a, "lets")] += c.w(0x302 + 4 * a)
        g = tot["games"] or 1
        print(f"== {run.name}: {tot['games']} games")
        print(f"   goals {tot['goals']} ({tot['goals'] / g:.2f} a game), shots on goal {tot['sog']} ({tot['sog'] / g:.1f}), "
              f"shooting {100 * tot['goals'] / max(1, tot['sog']):.1f}%, xG {tot['xg']:.1f}")
        print(f"   one-timers {tot['ot']}, goals {tot['ot_goal']}; results {dict(res)}; saves {dict(saves)}")
        print(f"   bobbled passes {tot['bobbles']} of {tot['passes']} passes; steals (pokes and stick steals) {tot['steals']}")
        if tot["stick_bobbles"]:
            print(f"   stick bobbles (the game's own) {tot['stick_bobbles']}: {dict(bob)}")
        if tot["rolls"]:
            print(f"   let-through rolls {tot['rolls']}, let-throughs {tot['lets']} ({100 * tot['lets'] / tot['rolls']:.1f}%); "
                  f"each let-through's shot {dict(after)}")
            for a in sorted({k[0] for k in by_a9}):
                r, l_ = by_a9[(a, "rolls")], by_a9[(a, "lets")]
                print(f"     $A9 {a:3}: {l_} of {r} ({100 * l_ / r:.1f}%)")


if __name__ == "__main__":
    if sys.argv[1] in ("boblog", "log"):
        {"boblog": boblog, "log": log}[sys.argv[1]](sys.argv[2], sys.argv[3])
    else:
        report(sys.argv[2:])
