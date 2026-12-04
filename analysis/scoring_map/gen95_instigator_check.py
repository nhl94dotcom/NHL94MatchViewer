"""NHL '95 (Genesis): NOSE4Web's "Instigator penalties" option on Vancecookcobxin's fighting patch (2026-12-04): as in the patch (1 in 4 by the HV counter), in every fight, never.

The willingness test ($1E04F4): a2 the man who starts it, a3 the other; both get the fighting bit (+$63 bit 0), then with penalties on the first of a2's team's six objects that isn't
a2, is at a position above 0 (so not the goalie) and has neither bit 4 nor bit 2 of +$63 set is given the minor ($2A).

  hook ROM OUT.bin     a scratch copy that writes down a2 and a3 as the two start ($FFF900 a count, $FFF904 / $FFF906), from the bset at $1E054E
  fights HOOKED OUT.jsonl SEED FIGHTS [off] [real]     computer games with fights wanted until FIGHTS of them: each fight's starter, every teammate's place and flags the frame before, the penalties
        called, then the count, the men on the ice and the box every game second until the box is empty and 10 s more. The fight's times cut to 40 s and the instigator's to 24 (real: left
        as they are); off: penalties Off
  games ROM OUT.jsonl SEED FORCED     a whole game on the untouched ROM: fights wanted until FORCED of them, then nothing touched but the computer's pads, to the end (overtime too)
  report FILE.jsonl ..."""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fights_4on4_check as F  # noqa: E402
import lowload  # noqa: E402

INST, MAJORS, OPTPEN = 0x2A, (0x26, 0x28), 0xCC5A
STUB, SITE = 0x1FF000, 0x1E054E


def hook(rom, out):
    b, hx = bytearray(Path(rom).read_bytes()), bytes.fromhex
    code = hx("082A00000063" "660C" "5278F900" "31CAF904" "31CBF906" "08EB00000063" "4E75")      # a2 not fighting yet (the routine runs for each of the two: the second leaves at
    # $1E055A): addq.w #1,$F900; move.w a2,$F904; move.w a3,$F906; the bset replaced; rts
    assert b[SITE:SITE + 6] == hx("08EB00000063") and set(b[STUB:STUB + len(code)]) == {255}
    b[STUB:STUB + len(code)] = code
    b[SITE:SITE + 6] = hx("4EB9") + STUB.to_bytes(4, "big")
    Path(out).write_bytes(b)


def mates(g):
    return [[g.pos(k), g.e.b(g.rec(k) + 0x63), g.idx(k)] for k in range(12)]


def slot(a):
    return (a - 0xAC62) // 0x80 if 0xAC62 <= a < 0xB262 else None


def wrong(g):
    """Per team: the count against 6 less the men boxed (offsetting majors, $4000, left out; at most 2), and the men on the ice against the count."""
    out = []
    for t in (0, 1):
        x = F.look(g, t)
        ids = [i for i, _ in x["on"]]
        want = 6 - min(2, sum(not v & 0x4000 for _, v in x["box"]))
        out.append([x["tmap"] != want, len(ids) != x["tmap"], len(set(ids)) < len(ids), x["tmap"], want, len(ids), x["box"]])
    return out


def fights(rom, out, seed, n, off, real):
    lowload.gentle()
    g = F.G95(rom, seed, False)
    if off:
        g.e.setw(OPTPEN, 0)
    log, made, f, idle = open(out, "a"), 0, 0, 0
    for a in range(0xF900, 0xF90A, 2):
        g.e.setw(a, 0)
    n0, prev = 0, mates(g)
    while made < n and f < 60 * 60 * 60:
        if f % 60 == 0:
            g.cpu()
            if g.clock() < 60 and g.run_():
                g.set_clock(250, 0)
        empty = not g.boxlist(0) and not g.boxlist(1)
        g.want(empty, None)
        run = g.run_()
        idle = 0 if run else idle + 1
        prev = mates(g)
        g.e.run(1, hold=["START"] if idle > 900 and idle % 400 > 394 else [])
        f += 1
        if g.e.w(0xF900) == n0:
            if f % 1200 == 0:
                lowload.breathe()
            continue
        c, n0 = g.e.w(0xF900) - n0, g.e.w(0xF900)
        a2, a3 = slot(g.e.w(0xF904)), slot(g.e.w(0xF906))
        r = dict(rom=Path(rom).stem, seed=seed, n=made, off=off, real=real, optpen=g.e.w(OPTPEN), starts=c, a2=a2, a3=a3, before=prev, at=mates(g), boxed=not empty, clock=g.clock(), gsp=g.gsp(), score=g.score())
        seen, most, q = [], 0, 0
        while q < 9000:                                                      # to the restart
            p = [list(x) for x in g.penbuf()]
            most = max(most, sum(x[0] == INST for x in p))
            seen += [x for x in p if x not in seen]
            if q > 120 and g.run_() and not g.fighting():
                break
            if q % 60 == 0:
                g.cpu()
            g.want(False, None)
            g.e.run(1, hold=["START"] if q > 1500 and q % 400 > 394 else [])
            q += 1
        r.update(seen=seen, most=most, resumed=q if q < 9000 else None, again=g.e.w(0xF900) - n0)
        n0 = g.e.w(0xF900)
        if r["resumed"] is not None:
            g.e.run(6)
            if not real:
                for t in (0, 1):
                    for i, v in F.secs(g, t):
                        inst = any(x[0] == INST and x[1] < 12 and r["at"][x[1]][2] == i and x[1] // 6 == t for x in seen)
                        g.setdst(t, i, v & 0xF800 | (24 if inst else 40))
            r["start"] = [F.look(g, t) for t in (0, 1)]
            bad, worst, flags, clear, last, live, stop = [0, 0], [0, 0], [], 0, g.clock(), 0, 0
            box0 = [len(g.boxlist(t)) for t in (0, 1)]
            path = [[0] + [F.look(g, t)["tmap"] for t in (0, 1)] + box0]
            for q in range(60 * 60 * (12 if real else 4)):
                if q % 60 == 0:
                    g.cpu()
                    if g.clock() < 30 and g.run_():
                        g.set_clock(250, 0)
                g.want(False, None)
                was = g.run_()
                stop = 0 if was else stop + 1
                g.e.run(1, hold=["START"] if stop > 900 and stop % 400 > 394 else [])
                if not g.run_():
                    continue
                live += 1
                if live % 24:
                    continue
                W = wrong(g)
                now = [W[0][3], W[1][3], len(W[0][6]), len(W[1][6])]
                if now != path[-1][1:]:
                    path.append([live // 24] + now)
                for t in (0, 1):
                    bad[t] = bad[t] + 1 if any(W[t][:3]) else 0
                    worst[t] = max(worst[t], bad[t])
                    if bad[t] == 4:
                        flags.append([live // 24, t, W[t]])
                clear = clear + 1 if not W[0][6] and not W[1][6] else 0
                if clear >= 10:
                    break
            r.update(path=path, worst=worst, flags=flags, emptied=clear >= 10, live=live // 24, end=[W[0][3], W[1][3], W[0][5], W[1][5]])
            for t in (0, 1):
                for i in g.boxlist(t):
                    g.setdst(t, i, g.dst(t, i) & 0xF800 | 4)
        log.write(json.dumps(r) + "\n")
        log.flush()
        made += 1
        n0 = g.e.w(0xF900)
        lowload.breathe()
        if r["resumed"] is None:
            print(Path(rom).stem, "STUCK", r, flush=True)
            break
    print(Path(rom).stem, seed, "fights", made, "frames", f, flush=True)


def games(rom, out, seed, forced):
    lowload.gentle()
    g = F.G95(rom, seed, False)
    f = idle = made = over = stall = odd = 0
    was, buf, codes, flags = False, [], [], []
    while f < 60 * 60 * 45 and over < 600:
        if f % 60 == 0:
            g.cpu()
        if made < forced:
            g.want(not g.boxlist(0) and not g.boxlist(1), None)
        now = g.fighting()
        made += now and not was
        was = now
        p = g.penbuf()
        codes += [c for c, k in p if (c, k) not in buf]
        buf = p
        run = g.run_()
        idle = 0 if run else idle + 1
        stall = max(stall, idle)
        level = g.score()[0] == g.score()[1]
        over = over + 1 if not run and ((g.gsp() == 2 and g.clock() == 0 and not level) or (g.gsp() > 2 and (g.clock() == 0 or not level))) else 0
        if run and f % 24 == 0:
            odd = odd + 1 if any(any(x[:3]) for x in wrong(g)) else 0
            if odd == 10:
                flags.append([g.gsp(), g.clock(), wrong(g)])
        g.e.run(1, hold=["START"] if idle > 900 and idle % 400 > 394 and not over else [])
        f += 1
        if f % 1200 == 0:
            lowload.breathe()
    r = dict(rom=Path(rom).stem, game=seed, fights=made, finished=over >= 600, frames=f, stall=stall, gsp=g.gsp(), clock=g.clock(), score=g.score(), inst=codes.count(INST), majors=sum(c in MAJORS for c in codes), flags=flags)
    with open(out, "a") as fh:
        fh.write(json.dumps(r) + "\n")
    print(r, flush=True)


def report(files):
    by, G = defaultdict(list), defaultdict(list)
    for x in (json.loads(x) for fn in files for x in open(fn)):
        (G[x["rom"]] if "game" in x else by[x["rom"], "off" if x["off"] else "on", "real times" if x["real"] else "times cut"]).append(x)
    for key in sorted(by):
        R, c = by[key], Counter()
        print("==", *key, len(R), "fights")
        for r in R:
            inst = [k for code, k in r["seen"] if code == INST]
            maj = sorted({k for code, k in r["seen"] if code in MAJORS})           # the winner's $26 becomes $28
            a2, b = r["a2"], r["before"]
            can = [k for k in range(a2 // 6 * 6, a2 // 6 * 6 + 6) if k != a2 and b[k][0] > 0 and not b[k][1] & 0x14]
            c[f"{len(inst)} instigators" + ("" if inst else f", teammates who could serve: {'none' if not can else 'some'}")] += 1
            c["both majors, to the two"] += maj == sorted((a2, r["a3"]))
            if maj != sorted((a2, r["a3"])):
                c["MAJORS OTHERWISE"] += 1
                print("   majors", r["seed"], r["n"], "a2, a3", a2, r["a3"], "seen", r["seen"], "boxed", r["boxed"], "score", r["score"])
            for k in inst:
                c["to the starter's team" if k // 6 == a2 // 6 else "TO THE OTHER TEAM"] += 1
                c["A FIGHTER"] += k in (a2, r["a3"])
                c["THE GOALIE"] += b[k][0] == 0
                c["the first who could" if can[:1] == [k] else "NOT THE FIRST WHO COULD"] += 1
            c["not resumed"] += r["resumed"] is None
            c["more than one in the buffer"] += r["most"] > 1
            c["the test run again before the restart"] += r["again"] > 0
            if r["resumed"] is not None:
                a, o = a2 // 6, 1 - a2 // 6
                s = r["start"]
                c[f"restart{' with an instigator' if inst else ''}: starter's team {s[a]['tmap']} ({len(s[a]['box'])} boxed), other {s[o]['tmap']} ({len(s[o]['box'])})"] += 1
                c["counts wrong for more than 3 s"] += bool(r["flags"])
                c["box emptied"] += r["emptied"]
                c["6 and 6 at the end"] += r["end"] == [6, 6, 6, 6]
                for x in r["flags"][:1]:
                    print("   flag", r["seed"], r["n"], x, "path", r["path"])
        for k in sorted(c):
            if c[k]:
                print(f"   {k}: {c[k]}")
    for rom in sorted(G):
        q = G[rom]
        print("== whole games", rom, len(q), "finished", sum(x["finished"] for x in q), "fights", sum(x["fights"] for x in q), "instigators", sum(x["inst"] for x in q), "majors", sum(x["majors"] for x in q),
              "longest stop", max(x["stall"] for x in q), "flags", [x["flags"] for x in q if x["flags"]][:3])


if __name__ == "__main__":
    a = sys.argv
    if a[1] == "hook":
        hook(a[2], a[3])
    elif a[1] == "fights":
        fights(a[2], a[3], int(a[4]), int(a[5]), "off" in a, "real" in a)
    elif a[1] == "games":
        games(a[2], a[3], int(a[4]), int(a[5]))
    else:
        report(a[2:])
