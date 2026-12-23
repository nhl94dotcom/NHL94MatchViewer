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


def boblog(rom, out):
    code = H("AF04F17E 1A 8F04F17E 3A 293F00 0A 0A DA AA A491 B9430F 9F00F37E AFD8157E 9F02F37E FA A491 A90800 6B"
             .replace(" ", ""))
    d = bytearray(Path(rom).read_bytes())
    assert d[0xF7714:0xF7719] == H("a491a90800") and d[0xF7C00:0xF7C40] == b"\xff" * 0x40
    d[0xF7714:0xF7719] = H("2200FC9EEA")
    d[0xF7C00:0xF7C00 + len(code)] = code
    Path(out).write_bytes(d)


def log(rom, out):
    roll = H("48 DA AF00F17E 1A 8F00F17E A5A9 293F00 0A 0A AA BF00F47E 1A 9F00F47E FA 68 5C70B39B".replace(" ", ""))
    let = H(("AF02F17E 1A 8F02F17E 3A 293F00 0A 0A 0A DA AA AF30167E 9F00F27E AF32167E 9F02F27E A5A9 9F04F27E "
             "A5A9 293F00 0A 0A AA BF02F47E 1A 9F02F47E FA A491 A91000 6B").replace(" ", ""))
    d = bytearray(Path(rom).read_bytes())
    assert d[0xDFFE0:0xDFFE4] == H("2270b39b") and d[0xDFFE8:0xDFFED] == H("a491a91000")
    assert d[0xF7C80:0xF7D00] == b"\xff" * 0x80
    d[0xDFFE0:0xDFFE4] = H("2280FC9E")                  # the roll: count, then rand (jml)
    d[0xDFFE8:0xDFFED] = H("22C0FC9EEA")                # the let-through: count and log, then ldy $91 / lda #$10
    d[0xF7C80:0xF7C80 + len(roll)] = roll
    d[0xF7CC0:0xF7CC0 + len(let)] = let
    Path(out).write_bytes(d)


def last_ram(cap):
    with gzip.open(cap / "full.bin.gz", "rb") as fh:
        data = fh.read()
    n = len(data) // (8 + RAM)
    return data[(n - 1) * (8 + RAM) + 8:n * (8 + RAM)]


def word(ram, a):
    return struct.unpack_from("<H", ram, a - 0x7E0000)[0]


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
            ram = last_ram(cap)
            nb = word(ram, 0x7EF104)
            tot["stick_bobbles"] += nb
            for n in range(min(nb, 64)):
                pos, fl = word(ram, 0x7EF300 + 4 * n), word(ram, 0x7EF302 + 4 * n)
                bob[("goalie" if pos == 0 else "skater", "shot in flight" if fl & 0x1000 else "no shot")] += 1
            rolls, lets = word(ram, 0x7EF100), word(ram, 0x7EF102)
            tot["rolls"] += rolls
            tot["lets"] += lets
            for n in range(min(lets, 64)):
                per, clk = word(ram, 0x7EF200 + 8 * n), word(ram, 0x7EF202 + 8 * n)
                near = [s for s in m["shotList"] if m["period"][s["f"]] == per and 0 <= m["clock"][s["f"]] - clk <= 3]
                after[near[-1]["result"] if near else "no shot found"] += 1
            for a in range(64):
                r = word(ram, 0x7EF400 + 4 * a)
                if r:
                    by_a9[(a, "rolls")] += r
                    by_a9[(a, "lets")] += word(ram, 0x7EF402 + 4 * a)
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
