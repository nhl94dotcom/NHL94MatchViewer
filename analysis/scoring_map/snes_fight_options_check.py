"""NOSE4Web's SNES fight options (2026-12-03): instigator in every fight / never / as in the patch, the loser hurt half or a quarter as often or never, and
B-checks with penalties off. NOSE4Web's 1 MB fights, McMarkis's 2 MB and SA-1 builds, each against its own base.

  fights ROM OUT.jsonl SEED GAMES [VARIANTS [FORCED]]    whole computer games, the fight ratings up while nobody is in the box (14-16, so the two often differ), Checking at 60
          for everyone during a fight (hurt when random(60 / 120 / 240) <= the winner's: 1, 1/2, 1/4 of the fights), the box emptied soon after each. A line a fight:
          the two, their animations and ratings as it started, who started it (a shoulder check, else the higher rating), each teammate's place and flags, the penalty
          buffer ($2E instigator, $2A / $2C the majors), its length, who was hurt, the box, the counts and the players on the ice 4 frames into play.
          FORCED: after that many fights nothing is touched any more, so the game runs to its end.
          VARIANTS: the first that many fights started again from a state a few frames before with the flags changed as the fight starts: the man who served has a
          penalty ($4000) / isn't available ($1000), or every teammate of both isn't: the next man, the next man, nobody;
          and each of the two put in a shoulder check as it starts (computer games hardly ever start one there: checkfight wants both unlocked)
  bchecks OUT.jsonl TRIALS ROM ROM ...    a person's B-check from behind on a man without the puck: the same placed moments on every ROM (the first the base), penalties
          off and on: tripped or not, and with penalties on whether anything at all differs
  words ROM OUT.jsonl SEED GAMES FIGHTS WORD ...    the first FIGHTS fights again with each of the two in turn in animation WORD (hex; 0 none) as it starts, the other one's
          fight rating the higher: which team serves the instigator; words-report FILE.jsonl ... sums it up
  hook ROM OUT_hook.smc    a copy of a 1 MB "every fight" ROM that keeps what the instigator test saw ("test" in the words lines: X, Y, their animations)
  report FILE.jsonl ..."""
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fights_4on4_check as F  # noqa: E402
import lowload  # noqa: E402

PFLAGS, SPA, RATING, CHK = 0x1283, 0x11A3, 0x1463, 0x1483
INST, MAJORS = 0x2E, (0x2A, 0x2C)


def shoulder_words(rom):
    """The two shoulder check animations, from the instigator code's own compares (lda SPA,x / cmp / beq / cmp / beq / lda SPA,y)."""
    b = Path(rom).read_bytes()
    f = {(bytes.fromhex(x), bytes.fromhex(y)) for x, y in re.findall("c9(....)f0..c9(....)f0..b9a3(?:11|71)", b.hex())}           # SPA: $11A3, on the SA-1 $71A3
    if not f and Path(rom).name[:3] == "1mb":
        f = {(b"\x10\xf3", b"\x7a\xf2")}                           # 1 MB fights: one test a man
    assert len(f) == 1, f
    return {int.from_bytes(x, "little") for x in f.pop()}


def test_hook(rom, out):
    """A scratch copy of a 1 MB "every fight" ROM that writes down what its instigator test sees: X, Y and their animations at $7F:FF00 (work RAM nobody uses)."""
    b = bytearray(Path(rom).read_bytes())
    hx = bytes.fromhex
    site = [m.start() // 2 for m in re.finditer("bda311c9....f0..c9....f0..b9a311c9", b.hex()) if m.start() % 2 == 0]
    stub = 0xDD000
    assert len(site) == 1 and set(b[stub:stub + 64]) == {0xFF}, site
    at = site[0]
    code = hx("")
    for n, get in enumerate(("8a", "98", "bda311", "b9a311")):            # txa, tya, lda SPA,x, lda SPA,y; each sta long
        code += hx(get + "8f") + (0x7FFF00 + 2 * n).to_bytes(3, "little")
    code += bytes(b[at:at + 6]) + hx("6b")                                # the two instructions replaced (lda SPA,x / cmp), rtl
    b[stub:stub + len(code)] = code
    b[at:at + 6] = hx("22") + ((0x80 + stub // 0x8000) << 16 | 0x8000 + stub % 0x8000).to_bytes(3, "little") + hx("eaea")
    Path(out).write_bytes(b)


class G(F.SN):
    def __init__(s, rom, seed):
        super().__init__(rom, seed, False)
        s.mc = Path(rom).name[:3] != "1mb"
        s.hands_off = False
        s.fi = 0xE74E if s.mc else 0xFE80
        if s.mc:
            s.m.setw(0xE708, 0)

    def rate(s, on):
        if s.hands_off:
            return
        fight = s.fighting()
        for k in range(12):
            if s.pos(k) > 0:
                s.m.setw(RATING + 2 * k, 14 + s.idx(k) % 3 if on or fight else 0)
            if fight:
                s.m.setw(CHK + 2 * k, 60)

    def marks(s):
        return [(t, i) for t in (0, 1) for i in range(26) if s.lb(s.fi + 26 * t + i)]

    def fighters(s):
        return [k for k in range(12) if s.m.w(PFLAGS + 2 * k) & 0x400]

    def snap(s):
        return dict(pos=[s.pos(k) for k in range(12)], fl=[s.m.w(PFLAGS + 2 * k) for k in range(12)], spa=[s.m.w(SPA + 2 * k) for k in range(12)], idx=[s.idx(k) for k in range(12)],
                    rat=[s.m.w(RATING + 2 * k) & 0xFF for k in range(12)])


def follow(g, before, start, limit=9000):
    """From the first frame of a fight to 4 frames into play again."""
    two = g.fighters()
    seen, most, length, over, idle, buf_end = set(), 0, None, None, 0, []
    marks0 = set(g.marks())
    hurt_now = set()
    for f in range(limit):
        p = [(c, k) for c, k in g.penbuf()]
        seen |= set(p)
        most = max(most, sum(c == INST for c, _ in p))
        if p:
            buf_end = p
        hurt_now |= set(g.marks()) - marks0
        if over is None and not g.fighters():
            over = f
        if f % 60 == 0:
            g.cpu()
        if g.run_() and f > 120:
            g.e.run(4)
            if g.run_():
                length = f
                break
        idle += 1
        g.rate(False)
        g.e.run(1, hold=["START"] if idle > 1500 and idle % 400 > 394 else [])
    team = [F.look(g, 0), F.look(g, 1)]
    return dict(two=two, before=before, start=start, seen=sorted(seen), most=most, end=buf_end, over=over, length=length, hurt=sorted(hurt_now), teams=team, gsp=g.gsp(), clock=g.clock())


def fights(rom, out, seed, games, variants, forced=10**9, words=()):
    lowload.gentle()
    sh = shoulder_words(rom)
    log = open(out, "a")
    made = 0
    for n in range(seed, seed + games):
        g = G(rom, n)
        frames, ring, still, count = 0, [], 0, 0
        while g.gsp() < 3 and frames < 60 * 60 * 25:
            if frames % 60 == 0:
                g.cpu()
                if frames % 1200 == 0:
                    lowload.breathe()
            empty = not g.boxlist(0) and not g.boxlist(1)
            if count < forced:
                g.rate(empty)
            elif g.clock() > 300:                                       # the 2 MB builds' long periods: 5 minutes each once the fights are done
                g.m.setw(0x1632, 300)
            run = g.run_()
            still = 0 if run else still + 1
            if variants and made < variants and run and empty and frames % 10 == 0:
                ring = ring[-1:] + [(frames, bytes(g.e.serialize()))]
            before = g.snap()
            g.e.run(1, hold=["START"] if still > 900 and still % 400 > 394 else [])
            frames += 1
            if not g.fighters():
                continue
            at = frames
            keep = bytes(g.e.serialize())
            r = follow(g, before, g.snap())
            r.update(rom=Path(rom).stem, game=n, at=at, shoulder=sorted(sh), case="played")
            log.write(json.dumps(r) + "\n")
            count += 1
            g.hands_off = count >= forced
            served = [k for c, k in r["seen"] if c == INST]
            after = bytes(g.e.serialize())
            if made < variants and ring and len(r["two"]) == 2 and at - ring[-1][0] <= 12 + 10:
                flags = [("penalty", 0x4000, served), ("unavailable", 0x1000, served), ("nobody", 0x1000, [k for k in range(12) if k not in r["two"]])] if served else []
                for case, mask, who in [(f"word-{w:04X}", 0, [k]) for w in words for k in r["two"]] or flags + [("shoulder", 0, [k]) for k in r["two"]]:
                    word = int(case[5:], 16) if words else min(sh)
                    f0, st = ring[-1] if at - ring[-1][0] > 3 else ring[0]
                    g.e.unserialize(st)
                    ok = False
                    if "hook" in Path(rom).stem:
                        for q in range(8):
                            g.e.ram[0x1FF00 + q] = 0xFF
                    for q in range(f0, at + 4):
                        g.rate(True)
                        if q >= at - 3 and not g.fighters():
                            for k in who:
                                g.m.setw(PFLAGS + 2 * k, g.m.w(PFLAGS + 2 * k) | mask)
                                if words:                             # the other one the more willing
                                    for j in r["two"]:
                                        g.m.setw(RATING + 2 * j, 14 if j == k else 16)
                                if not mask and word:                 # in a shoulder check as the fight starts
                                    for a, v in ((SPA, word), (SPA + 0x20, 0), (SPA + 0x40, 0xFFFF)):
                                        g.m.setw(a + 2 * k, v)
                        b4 = g.snap()
                        g.e.run(1)
                        if g.fighters():
                            ok = True
                            break
                    if not ok:
                        log.write(json.dumps(dict(rom=Path(rom).stem, game=n, at=at, case=case, who=who, note="no fight")) + "\n")
                        continue
                    v = follow(g, b4, g.snap(), 6000)
                    v.update(rom=Path(rom).stem, game=n, at=at, shoulder=sorted(sh), case=case, served=served, who=who)
                    if "hook" in Path(rom).stem:
                        v["test"] = [g.e.ram[0x1FF00 + q] | g.e.ram[0x1FF01 + q] << 8 for q in (0, 2, 4, 6)]
                    log.write(json.dumps(v) + "\n")
                made += 1
                g.e.unserialize(after)
            del keep
            log.flush()
            frames += r["length"] or 9000
            for t in (0, 1):
                for i, v in F.secs(g, t):
                    g.setdst(t, i, v & 0xF800 | 4)
            if r["length"] is None:
                print(Path(rom).stem, n, "STUCK after a fight", r["gsp"], r["clock"], flush=True)
                Path(str(out) + f".stuck_{n}.state").write_bytes(bytes(g.e.serialize()))
                break
            ring = []
        log.write(json.dumps(dict(rom=Path(rom).stem, game=n, case="game", fights=count, gsp=g.gsp(), frames=frames, score=g.score(), tmap=[g.tmap(0), g.tmap(1)])) + "\n")
        log.flush()
        print(Path(rom).stem, n, "fights", count, "period", g.gsp(), "frames", frames, flush=True)


def starter(r):
    a, b = r["two"]
    best = {}
    for w in ("before", "start"):                                    # the test runs inside the step: either side of it
        s = r[w]
        sh = [k for k in (a, b) if s["spa"][k] in r["shoulder"]]
        if sh:
            return set(sh), "shoulder"
        best = {k for k in (a, b) if s["rat"][k] == max(s["rat"][a], s["rat"][b])}
    return best, "rating"


def words_report(files):
    """Who served it: the forced man's team or the more willing one's, per ROM, word and forced man (the first or second of the two records)."""
    by = defaultdict(Counter)
    for r in (json.loads(x) for f in files for x in open(f)):
        if not r["case"].startswith("word-"):
            continue
        t = by[r["rom"], r["case"]]
        if r.get("note") or len(r["two"]) != 2 or r["who"][0] not in r["two"]:
            t["not this fight"] += 1
            continue
        k = r["who"][0]
        o = sum(r["two"]) - k
        inst = [j for c, j in r["seen"] if c == INST]
        held = int(r["case"][5:], 16) in (0, r["before"]["spa"][k]) and r["before"]["rat"][k] < r["before"]["rat"][o]
        side = "first" if k < o else "second"
        res = f"{len(inst)} instigators" if len(inst) != 1 else "forced man's team" if inst[0] // 6 == k // 6 else "more willing man's team"
        t[f"{side}: {res}" + ("" if held else " (not set up)")] += 1
        t["stuck"] += r["length"] is None
        if len(inst) == 1:
            s = r["before"]
            ok = [j for j in range(inst[0] // 6 * 6, inst[0] // 6 * 6 + 6) if s["pos"][j] > 0 and not s["fl"][j] & 0x5000 and j not in r["two"]]
            t["not the first who could"] += ok[:1] != inst
    for k in sorted(by):
        print(*k, {a: n for a, n in by[k].items() if n})


def report(files):
    R = [json.loads(x) for f in files for x in open(f)]
    by = defaultdict(list)
    for r in R:
        by[r["rom"]].append(r)
    for rom in sorted(by):
        q = by[rom]
        games = [r for r in q if r["case"] == "game"]
        P = [r for r in q if r["case"] == "played"]
        print(f"\n== {rom}: games {len(games)} (finished {sum(g['gsp'] >= 3 for g in games)}), fights {len(P)}, stuck {sum(r['length'] is None for r in P)}")
        c, why = Counter(), Counter()
        L = [r for r in P if len(r["two"]) == 2]
        for case in ("played", "penalty", "unavailable", "nobody", "shoulder"):
            t = Counter()
            for r in q:
                if r["case"] != case:
                    continue
                if r.get("note") or len(r["two"]) != 2:
                    t[r.get("note") or "not two fighters"] += 1
                    continue
                inst = [k for c_, k in r["seen"] if c_ == INST]
                st, how = starter(r)
                t[f"{len(inst)} instigators ({how})"] += 1
                if r["most"] > 1:
                    t["TWO IN THE BUFFER"] += 1
                maj = {k for c_, k in r["seen"] if c_ in MAJORS}
                if maj != set(r["two"]):
                    t["majors not the two"] += 1
                for k in inst:
                    s = r["before"]
                    elig = lambda j, s=s: s["pos"][j] > 0 and not s["fl"][j] & 0x5000 and j not in r["two"]
                    if k // 6 not in {x // 6 for x in st}:
                        t["WRONG TEAM"] += 1
                        why[str((r["game"], r["at"], case, r["two"], k, how))] += 1
                    if k in r["two"]:
                        t["A FIGHTER"] += 1
                    if not elig(k):
                        t["NOT ELIGIBLE"] += 1
                        why[str((r["game"], r["at"], case, k, s["pos"][k], hex(s["fl"][k])))] += 1
                    first = next((j for j in range(k // 6 * 6, k // 6 * 6 + 6) if elig(j)), None)
                    t["the first who could" if first == k else "not the first who could"] += 1
                    if r.get("served") and k in r["served"]:
                        t["SERVED AGAIN THOUGH FLAGGED"] += 1
                if r["length"] is not None:
                    ok = 1
                    for tm in (0, 1):
                        want = 6 - min(2, len(r["teams"][tm]["box"]))
                        x = r["teams"][tm]
                        ids = [i for i, _ in x["on"]]
                        if x["tmap"] != len(x["on"]) or len(set(ids)) < len(ids):
                            ok = 0
                    t["restart right"] += ok
                    t["restart WRONG"] += 1 - ok
                    del want
                else:
                    t["STUCK"] += 1
            print(f"  {case}: {dict(t)}")
        for k in why:
            print("     ", k)
        if L:
            h = sum(len(r["hurt"]) > 0 for r in L)
            w = sum(any(c_ == 0x2C for c_, _ in r["seen"]) for r in L)
            ln = sorted(r["over"] for r in L if r["over"] is not None)
            print(f"  hurt {h} of {len(L)}; with a winner {w} (hurt {100 * h / max(1, w):.0f}% of those); the two flagged for {ln[len(ln) // 10]}-{ln[len(ln) // 2]}-{ln[-1 - len(ln) // 10]} frames (10th, middle, 90th)")
            print(f"  box at the restart (home, away): {Counter(str(tuple(len(x['box']) for x in r['teams'])) for r in L if r['length'] is not None).most_common(6)}; players {Counter(str(tuple(x['tmap'] for x in r['teams'])) for r in L if r['length'] is not None).most_common(6)}")


if __name__ == "__main__":
    a = sys.argv
    if a[1] == "fights":
        fights(a[2], a[3], int(a[4]), int(a[5]), int(a[6]) if len(a) > 6 else 0, int(a[7]) if len(a) > 7 else 10**9)
    elif a[1] == "words":
        fights(a[2], a[3], int(a[4]), int(a[5]), int(a[6]), int(a[6]), [int(x, 16) for x in a[7:]])
    elif a[1] == "hook":
        test_hook(a[2], a[3])
    elif a[1] == "words-report":
        words_report(a[2:])
    elif a[1] == "bchecks":
        import snes_fight_options_bcheck as B
        B.main(a[2], int(a[3]), a[4:])
    else:
        report(a[2:])
