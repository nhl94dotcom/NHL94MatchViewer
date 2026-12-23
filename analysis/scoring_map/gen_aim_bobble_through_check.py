"""NOSE4Web's shots on aim, no bobbles and let-through options, NHL 94 Genesis (2026-12-22): computer games recorded and
converted (cvc_record.py, the same seeds and matchups on every ROM) and summed up side by side.

  count ROM OUT    a copy of a let-through build that counts in free work RAM: each roll ($FFE3F0) and each let-through
                   ($FFE3F2), and both by the save attribute + 15 (d1: $FFE300 + 4 x d1, rolls then let-throughs)
  bobcount ROM OUT  a copy counting each stick bobble (puckstick's move.b #8,nopuck at $15252) at $FFE3F4
  aimcount ROM OUT  a copy counting doshot's aim by distance (d3, 32-unit bands): every shot at the perfect test ($C40A,
                   $FFE100 + 2 x band; all $FFE3F8) and every shot sent to the scatter ($C442, $FFE000 + 2 x band);
                   the rest took the perfect path. Retail's power-on check is skipped in the copy, as in the builds.
  log ROM OUT       a counting copy (count's) that also logs each let-through's period and clock ($FFE200 + 4 n, 64 kept)
  report RUN ...   per run folder (cvc_record's OUT): goals, the game's shots on goal, shooting %, xG, one-timers, shot
                   results and save kinds, bobbled passes and passes, steals (pokes and stick steals), and from the last
                   RAM state the counters above (counting copies only)

The let-through hook (NOSE4Web, through_*.bin): $154F4's bsr ChkShotStat / bsr a2touchpuck becomes jsr $FFAC6, which
with sf2shot set rolls rand(9000) against 90 x setting (flat) or (4 - frame odds) x (48 - attribute) x setting
(ratings), and on a let-through sets nopuck to 16 and returns from puckgoalie."""
import gzip
import json
import struct
import sys
from collections import Counter
from pathlib import Path

RAM = 0x10000


def free_at(d, size, starts=(0xFFB20, 0x100400)):
    """The first of these places with size bytes of $FF (a build with giveaways uses $FFB20 on)."""
    for a in starts:
        if d[a:a + size] == b"\xff" * size:
            return a
    raise SystemExit("no free room for the counting code")


def count(rom, out):
    a = bytes.fromhex("48E78080 302F0012 0240003F E548 41F8E300 52700000 5278E3F0 4CDF0101 4EF900011086".replace(" ", ""))
    b = bytes.fromhex("157C0010005E 48E78080 3001 0240003F E548 41F8E300 52700002 5278E3F2 4CDF0101 4E75".replace(" ", ""))
    d = bytearray(Path(rom).read_bytes())
    assert d[0xFFAF6:0xFFAFC] == bytes.fromhex("4eb900011086") and d[0xFFB04:0xFFB0A] == bytes.fromhex("157c0010005e")
    at = free_at(d, 0x70)
    d[0xFFAF6:0xFFAFC] = bytes.fromhex(f"4EB9{at:08X}")          # the roll: count, then rand
    d[0xFFB04:0xFFB0A] = bytes.fromhex(f"4EB9{at + 0x40:08X}")   # the let-through: nopuck 16, count
    d[at:at + len(a)] = a
    d[at + 0x40:at + 0x40 + len(b)] = b
    Path(out).write_bytes(d)


def bobcount(rom, out):
    d = bytearray(Path(rom).read_bytes())
    assert d[0x15252:0x15258] == bytes.fromhex("157c0008005e") and d[0xFFC00:0xFFC80] == b"\xff" * 0x80
    d[0x15252:0x15258] = bytes.fromhex("4EB9000FFC00")
    d[0xFFC00:0xFFC0C] = bytes.fromhex("157C0008005E5278E3F44E75")
    if d[0x300:0x306] == bytes.fromhex("4eb9000ffac0"):    # retail's power-on check would stop a changed ROM: skipped,
        d[0x300:0x306] = bytes.fromhex("4E714E714E71")    # as NOSE4Web's builds skip it
    Path(out).write_bytes(d)


def aimcount(rom, out):
    band = "48E7C080 3203 E249 E249 E249 E249 E249 0C41001F 6304 323C001F D241"
    tot = bytes.fromhex((band + " 5278E3F8 41F8E100 52701000 4CDF0103 08380004C2EA 4E75").replace(" ", ""))
    sca = bytes.fromhex((band + " 41F8E000 52701000 4CDF0103 4240 102B006D 4E75").replace(" ", ""))
    d = bytearray(Path(rom).read_bytes())
    assert d[0xC40A:0xC410] == bytes.fromhex("08380004c2ea") and d[0xC442:0xC448] == bytes.fromhex("4240102b006d")
    assert d[0xFFD00:0xFFD80] == b"\xff" * 0x80
    d[0xC40A:0xC410] = bytes.fromhex("4EB9000FFD00")
    d[0xC442:0xC448] = bytes.fromhex("4EB9000FFD40")
    d[0xFFD00:0xFFD00 + len(tot)] = tot
    d[0xFFD40:0xFFD40 + len(sca)] = sca
    if d[0x300:0x306] == bytes.fromhex("4eb9000ffac0"):
        d[0x300:0x306] = bytes.fromhex("4E714E714E71")
    Path(out).write_bytes(d)


def log(rom, out):
    count(rom, out)
    d = bytearray(Path(out).read_bytes())
    assert d[0xFFB82:0xFFB84] == bytes.fromhex("4e75") and d[0xFFC40:0xFFC80] == b"\xff" * 0x40
    d[0xFFB82:0xFFB88] = bytes.fromhex("4EF9000FFC40")
    d[0xFFC40:0xFFC66] = bytes.fromhex("48E78080 3038E3F2 5340 0240003F E548 41F8E200 31B8C4660000 31B8C4680002 4CDF0101 4E75"
                                       .replace(" ", ""))
    Path(out).write_bytes(d)


def last_ram(cap):
    with gzip.open(cap / "full.bin.gz", "rb") as fh:
        data = fh.read()
    n = len(data) // (8 + RAM)
    return data[(n - 1) * (8 + RAM) + 8:n * (8 + RAM)]


def word(ram, a):                                   # the emulator's host order: little-endian words
    return struct.unpack_from("<H", ram, a & 0xFFFF)[0]


def load(f):
    t = f.read_text(encoding="utf-8")
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


def report(runs):
    for run in map(Path, runs):
        tot = Counter()
        res, saves, by_attr, after, aim = Counter(), Counter(), Counter(), Counter(), Counter()
        games = sorted((run / "matches").glob("cvc_genesis_*.js"))
        for f in games:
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
            if (cap / "full.bin.gz").exists():
                ram = last_ram(cap)
                tot["rolls"] += word(ram, 0xFFE3F0)
                tot["lets"] += word(ram, 0xFFE3F2)
                tot["stick_bobbles"] += word(ram, 0xFFE3F4)
                tot["aimed"] += word(ram, 0xFFE3F8)
                for b in range(32):
                    aim[(b, "all")] += word(ram, 0xFFE100 + 2 * b)
                    aim[(b, "scatter")] += word(ram, 0xFFE000 + 2 * b)
                lets = word(ram, 0xFFE3F2)
                if word(ram, 0xFFE200) or word(ram, 0xFFE202):  # a logging copy: each let-through's shot
                    for n in range(min(lets, 64)):
                        per, clk = word(ram, 0xFFE200 + 4 * n), word(ram, 0xFFE202 + 4 * n)
                        near = [s for s in m["shotList"] if m["period"][s["f"]] == per and 0 <= m["clock"][s["f"]] - clk <= 3]
                        after[near[-1]["result"] if near else "no shot found"] += 1
                for d1 in range(60):                        # $FFE3F0 on is the totals
                    r, l_ = word(ram, 0xFFE300 + 4 * d1), word(ram, 0xFFE302 + 4 * d1)
                    if r:
                        by_attr[(d1 - 15, "rolls")] += r
                        by_attr[(d1 - 15, "lets")] += l_
        g = tot["games"] or 1
        print(f"== {run.name}: {tot['games']} games")
        print(f"   goals {tot['goals']} ({tot['goals'] / g:.2f} a game), shots on goal {tot['sog']} ({tot['sog'] / g:.1f}), "
              f"shooting {100 * tot['goals'] / max(1, tot['sog']):.1f}%, xG {tot['xg']:.1f}")
        print(f"   one-timers {tot['ot']}, goals {tot['ot_goal']}; results {dict(res)}; saves {dict(saves)}")
        print(f"   bobbled passes {tot['bobbles']} of {tot['passes']} passes; steals (pokes and stick steals) {tot['steals']}")
        if tot["stick_bobbles"]:
            print(f"   stick bobbles (the game's own, $15252) {tot['stick_bobbles']}")
        if tot["aimed"]:
            print(f"   doshot's aim, {tot['aimed']} shots: by distance (32-unit bands), perfect / scattered")
            for b in range(32):
                a_, sc = aim[(b, "all")], aim[(b, "scatter")]
                if a_:
                    print(f"     {32 * b:4}-{32 * b + 31:<4} {a_ - sc:4} / {sc:<4} ({100 * (a_ - sc) / a_:.0f}% perfect)")
        if after:
            print(f"   each let-through's shot: {dict(after)}")
        if tot["rolls"] or by_attr:
            print(f"   let-through rolls {tot['rolls']}, let-throughs {tot['lets']} ({100 * tot['lets'] / max(1, tot['rolls']):.1f}%)")
            for a in sorted({k[0] for k in by_attr}):
                r, l_ = by_attr[(a, "rolls")], by_attr[(a, "lets")]
                print(f"     save attribute {a:3}: {l_} of {r} ({100 * l_ / r:.1f}%)")


if __name__ == "__main__":
    if sys.argv[1] in ("count", "bobcount", "aimcount", "log"):
        {"count": count, "bobcount": bobcount, "aimcount": aimcount, "log": log}[sys.argv[1]](sys.argv[2], sys.argv[3])
    else:
        report(sys.argv[2:])
