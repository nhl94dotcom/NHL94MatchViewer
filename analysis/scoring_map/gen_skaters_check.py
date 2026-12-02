"""NOSE4Web's "never fewer than three skaters" (Genesis, 2026-12-02): setpersonel's second loop ($15800) runs past a team's
six objects when the sixth is taken and off the ice, and the substitute is written into another object.

count ROM OUT          a scratch copy whose write at $1581A goes through a routine in free room ($1FF000) that counts, in
                       free RAM: $F204 every substitute written, $F200 those outside the team's six objects (the last
                       one's object at $F202, the team at $F206), $F208 those over an object already taken
report JSON ...        gen_late_fight_check's runs on such copies: at every restart the players on the ice against tmap,
                       the positions against priolist (G LD RD C LW RW EA), doubles, the box, and the counters; the same
                       once a second in play
force ROM OUT.json [PNGDIR]   minors called on one team through the game's penalty buffer (PenBuf $C3A4: hooking, the
                       skater) in computer play; once the clock runs again the times (tmpdst) are set short:
                       two (6 and 6 seconds), three (6, 6 and 5: the third serves after them and ends with the team full),
                       four (a minute: substitutes in boxed players' objects; pad 1 or 2 is given one, skates him and the
                       picture is kept). Each on both teams from several moments; a stoppage first starts it again.
                       Logged: tmap, the players on the ice and the box each second, every object's player, the next
                       restarts, and whether the frame counter and the clock went on.
full ROM OUT.json      releasepl with six already on the ice (its search for a free object has no end in the original)
same ROM OUT.json SEED / samecmp A B    ordinary computer games on two builds, frame by frame
ot ROM OUT.json PNGDIR  3-on-3 overtime with two to four of a team's skaters called"""
import json
import struct
import sys
from collections import Counter
from pathlib import Path

PRIO = [0, 1, 2, 4, 3, 5, 6]
CODE = bytes.fromhex("4A280061" "6B04" "5278F208" "117440060060" "2F00" "3008" "906A0022" "6506" "0C400300" "650C"
                     "5278F200" "31C8F202" "31CAF206" "5278F204" "201F" "4E75")


def count(src, dst):
    b = bytearray(Path(src).read_bytes())
    at = 0x1FF000
    assert b[0x1581A:0x15820] == bytes.fromhex("117440060060") and set(b[at:at + len(CODE)]) == {255}
    b[at:at + len(CODE)] = CODE
    b[0x1581A:0x15820] = b"\x4e\xb9" + struct.pack(">I", at)
    Path(dst).write_bytes(b)


def report(paths):
    R, box, D, play, bad, n, link = Counter(), Counter(), Counter(), Counter(), [], 0, Counter()
    tot = [0, 0, 0]
    for p in paths:
        d = json.load(open(p))
        prev = [0, 0, 0]
        for k, v in d["inplay"].items():
            play[k] += v
        for s in d["stops"]:
            if "teams" not in s:
                continue
            w = [a - b for a, b in zip(s["count"], prev)]
            prev = s["count"]
            tot = [a + b for a, b in zip(tot, w)]
            short = 0
            for t, q in enumerate(s["teams"]):
                n += 1
                k = len(q["on"])
                R[k - q["tmap"]] += 1
                short += k < q["tmap"]
                D[k - (q["goalie"] >= 0)] += 1
                box[len(q["box"]), k - q["tmap"]] += 1
                want = sorted(PRIO[0 if q["goalie"] >= 0 else 1:][:q["tmap"]])
                ps = sorted(o[1] for o in q["on"])
                if ps != want or len({o[2] for o in q["on"]}) < k or any(o[2] in map(int, q["box"]) and q["box"][str(o[2])] for o in q["on"]):
                    bad.append((Path(p).stem, s["period"], s["clock"], t, "tmap", q["tmap"], "pos", ps, "who", [o[2] for o in q["on"]], "box", q["box"], "objects", [o[0] for o in q["objs"]]))
            link[short > 0, w[0] > 0] += 1
        for o in d["odd"][:3]:
            play["examples"] = 0
    print(f"{len(paths)} games, {n} team restarts; on the ice minus tmap {dict(sorted(R.items()))}; skaters {dict(sorted(D.items()))}")
    print("   by players in the box (box, difference):", {f"{a},{b:+d}": c for (a, b), c in sorted(box.items())})
    print(f"   substitutes written {tot[2]}, outside the team's objects {tot[0]}, over a taken one {tot[1]}; restarts (a team short, a write outside since the last) {dict(link)}")
    print("   in play, once a second, on the ice minus tmap:", {k: v for k, v in play.items() if k != "examples"})
    print("   wrong positions, doubles or boxed players on the ice:", len(bad))
    for b in bad[:4]:
        print("      ", *b)


def boot(rom, out, lines=1, perlen=0):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import gen_late_fight_check as L
    from emu import Emu
    r = L.Run.__new__(L.Run)
    e = r.e = Emu(rom)
    L.G.to_setup(e, Path(out).parent)
    for a, v in ((L.OPTPEN, 2), (L.OPTLINE, lines), (L.PERLEN, perlen)):
        e.setw(a, v)
    assert L.G.into_play(e)

    def cpu():
        e.setw(L.CONT1, 0)
        e.setw(L.CONT2, 0)
        for k in range(12):
            e.setb(r.rec(k) + 0x62, e.b(r.rec(k) + 0x62) & ~8)

    def until(f, n):
        for i in range(n):
            if f():
                return True
            if i % 60 == 0:
                cpu()
            e.run(1)
        return False
    return L, r, e, cpu, until, lambda: not e.b(L.GMODE) & 1 and e.b(L.SCREEN) == 0


def same(rom, out, seed):
    """Computer games, line changes on, penalties on: a digest of the records and both teams every 10 frames (same.cmp),
    and every second of play the count against tmap, pulled goalies and line changes."""
    import hashlib
    L, r, e, cpu, until, run_ = boot(rom, out, lines=0)
    e.setl(L.SEEDA, (0x2545F491 * (int(seed) + 1)) & 0xFFFFFFFF)
    dig, st, f, still = [], Counter(), 0, 0
    last = [None, None]
    while f < 150000 and e.w(L.GSP) < 3:
        if f % 60 == 0:
            cpu()
            on = e.b(L.SCREEN) == 0 and not e.b(0xC2EC) & 0x80
            still = 0 if on else still + 1
            if still > 30:
                e.run(4, hold=["START"])
                f += 4
                still = 0
            if run_():
                for t in (0, 1):
                    q = r.team_state(t)
                    st["seconds"] += 1
                    st[f"on-tmap {len(q['on']) - q['tmap']:+d}"] += 1
                    st["goalie pulled"] += q["goalie"] < 0
                    st[f"tmap {q['tmap']}"] += 1
                    st["boxed 3+"] += len(q["box"]) >= 3
                    ids = tuple(sorted(o[2] for o in q["on"]))
                    st["line changes (3+ men)"] += last[t] is not None and len(set(ids) - set(last[t])) >= 3
                    last[t] = ids
        e.run(1)
        f += 1
        if f % 10 == 0:
            dig.append(hashlib.md5(bytes(e.b(0xB04A + i) for i in range(0, 0x780, 3)) + bytes(e.b(0xC6CE + i) for i in range(0, 0x6C8, 5))).hexdigest()[:8])
    Path(out).write_text(json.dumps(dict(dig=dig, st=st, frames=f, score=[e.w(0xC6DA), e.w(0xCA3E)])))
    print(Path(rom).stem, seed, dict(st), f)


def samecmp(a, b):
    x, y = json.load(open(a)), json.load(open(b))
    d = next((i for i, (p, q) in enumerate(zip(x["dig"], y["dig"])) if p != q), None)
    print(Path(a).stem, "the same for", (len(x["dig"]) if d is None else d) * 10, "of", x["frames"], "frames", "(whole game)" if d is None and len(x["dig"]) == len(y["dig"]) else "", "scores", x["score"], y["score"])


def ot(rom, out, png):
    """Overtime (a tie at the end of period 3), three and four skaters of one team called at once, five restarts a case:
    the counts each second, the box times and the power play's clock on the screen."""
    L, r, e, cpu, until, run_ = boot(rom, out)
    e.setw(L.GSP, 2)
    until(run_, 3000)
    e.setw(L.CLOCK, 4)
    e.setw(0xC6DA, e.w(0xCA3E))
    for _ in range(200):
        if e.w(L.GSP) >= 3 and run_():
            break
        e.run(90)
        if e.b(L.SCREEN) or e.b(0xC2EC) & 0x80:
            e.run(4, hold=["START"])
    print("overtime", e.w(L.GSP), e.w(L.CLOCK), "tmap", e.w(0xC6F2), e.w(0xCA56), flush=True)
    e.run(60)
    b0, res = bytes(e.serialize()), []
    for n in (2, 3, 4):
        for t in (0, 1):
            for trial in range(4):
                e.unserialize(b0)
                e.setl(L.SEEDA, (0x2545F491 * (trial * 11 + t + n)) & 0xFFFFFFFF)
                until(run_, 4000)
                e.run(30 + 50 * trial)
                called, rows, calls = [], [], 0
                while calls < n and e.w(L.GSP) >= 3:                     # one or two at a time, as the team has only three
                    sk = [k for k in range(6 * t, 6 * t + 6) if 1 <= r.pos(k) <= 6][:min(n - calls, 2 + trial % 2)]
                    if not sk or not run_():
                        break
                    for i, k in enumerate(sk):
                        called.append(e.b(r.rec(k) + 0x66))
                        e.setw(0xC3A4 + 2 * i, 0x1E00 | k)
                    e.setb(0xC300, e.b(0xC300) | 2 << t)
                    calls += len(sk)
                    if not until(lambda: not run_(), 600) or not until(run_, 9000):
                        break
                    e.run(20)
                if e.w(L.GSP) < 3:
                    continue
                a = (0xC6CE, 0xCA32)[t]
                q, o = r.team_state(t), r.team_state(1 - t)
                row = dict(n=n, team=t, trial=trial, box=len(q["box"]), tmap=q["tmap"], on=len(q["on"]), pos=sorted(x[1] for x in q["on"]), opp_tmap=o["tmap"], opp_on=len(o["on"]),
                           opp_box=len(o["box"]), secs=[])
                e.want_frame = True
                e.run(1)
                e.want_frame = False
                e.screenshot(Path(png) / f"ot_{n}_{t}_{trial}.png")
                for p in [e.b(a + 0x9A + j) // 2 for j in range(len(q["box"]))]:
                    v = e.w(a + 0x66 + 2 * p)
                    e.setw(a + 0x66 + 2 * p, v & 0xF800 | min(v & 0x7FF, 9))
                last = None
                for _ in range(3000):
                    if e.w(L.CLOCK) != last:
                        last = e.w(L.CLOCK)
                        q, o = r.team_state(t), r.team_state(1 - t)
                        row["secs"].append([run_(), q["tmap"], len(q["on"]), len(q["box"]), o["tmap"], len(o["on"]), len(o["box"])])
                    if not row["secs"][-1][3] or e.w(L.GSP) < 3 or e.b(L.GMODE) & 0x40:
                        break
                    e.run(1)
                res.append(row)
                print(json.dumps(row)[:260], flush=True)
    Path(out).write_text(json.dumps(res))


def full(rom, out):
    """releasepl with the team full: six on the ice in play, a bench player put in the box list with 4 seconds left. What
    comes out: tmap, the team, all other objects' players and positions, his tmpdst, and the next two restarts."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import gen_late_fight_check as L
    from emu import Emu
    r = L.Run.__new__(L.Run)
    e = r.e = Emu(rom)
    L.G.to_setup(e, Path(out).parent)
    for a, v in ((L.OPTPEN, 2), (L.OPTLINE, 1), (L.PERLEN, 2)):
        e.setw(a, v)
    assert L.G.into_play(e)
    run_ = lambda: not e.b(L.GMODE) & 1 and e.b(L.SCREEN) == 0

    def cpu():
        e.setw(L.CONT1, 0)
        e.setw(L.CONT2, 0)
        for k in range(12):
            e.setb(r.rec(k) + 0x62, e.b(r.rec(k) + 0x62) & ~8)

    def until(f, n):
        for i in range(n):
            if f():
                return True
            if i % 60 == 0:
                cpu()
            e.run(1)
        return False
    objs = lambda: [(e.b(L.BASE + 128 * k + 0x66), L.s16(e.w(L.BASE + 128 * k + 0x34))) for k in range(16)]
    res = []
    for trial in range(16):
        t = trial % 2
        a = (0xC6CE, 0xCA32)[t]
        if not until(lambda: run_() and e.w(a + 0x24) == 6 and len(r.team_state(t)["on"]) == 6 and e.w(L.CLOCK) > 30, 20000):
            continue
        e.run(60 + 31 * trial)
        if not run_() or e.w(a + 0x24) != 6 or len(r.team_state(t)["on"]) != 6:
            continue
        p = next(i for i in range(8 + trial % 5, 26) if L.s16(e.w(a + 0x66 + 2 * i)) == -2)
        e.setw(a + 0x66 + 2 * p, 4)
        e.setb(a + 0x9A, 2 * p)
        e.setb(a + 0x9B, 0xFF)
        b4, row = objs(), dict(trial=trial, team=t, player=p)
        done = until(lambda: L.s16(e.w(a + 0x66 + 2 * p)) <= 0 or not run_(), 900)
        e.run(2)
        af = objs()
        row.update(ran_out=L.s16(e.w(a + 0x66 + 2 * p)), in_play=run_(), tmap=e.w(a + 0x24), on=len(r.team_state(t)["on"]),
                   changed=[(k, x, y) for k, (x, y) in enumerate(zip(b4, af)) if x[0] != y[0] or (x[1] < 0) != (y[1] < 0)])
        e.run(120)
        row.update(tmap2=e.w(a + 0x24), on2=len(r.team_state(t)["on"]), other_on=len(r.team_state(1 - t)["on"]), other_tmap=e.w((0xC6CE, 0xCA32)[1 - t] + 0x24))
        for q in ("r1", "r2"):
            until(lambda: not run_(), 20000)
            row[q + "_resumed"] = until(run_, 9000)
            e.run(10)
            s = r.team_state(t)
            row[q] = dict(tmap=s["tmap"], on=len(s["on"]), dst=L.s16(e.w(a + 0x66 + 2 * p)), box=len(s["box"]))
        res.append(row)
        print(json.dumps(row), flush=True)
    Path(out).write_text(json.dumps(res))


def force(rom, out, png=None):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import gen_late_fight_check as L
    from emu import Emu
    r = L.Run.__new__(L.Run)
    e = r.e = Emu(rom)
    L.G.to_setup(e, Path(out).parent)
    for a, v in ((L.OPTPEN, 2), (L.OPTLINE, 1), (L.PERLEN, 2)):
        e.setw(a, v)
    assert L.G.into_play(e)
    for a in range(0xF200, 0xF20A, 2):
        e.setw(a, 0)
    run_ = lambda: not e.b(L.GMODE) & 1 and e.b(L.SCREEN) == 0

    def step(n, hold=(), hold2=()):
        for _ in range(n):
            if e.w(L.CONT1) and not hold and not hold2:
                e.setw(L.CONT1, 0)
                e.setw(L.CONT2, 0)
            e.run(1, hold=list(hold), hold2=list(hold2))

    def cpu():
        e.setw(L.CONT1, 0)
        e.setw(L.CONT2, 0)
        for k in range(12):
            e.setb(r.rec(k) + 0x62, e.b(r.rec(k) + 0x62) & ~8)

    def until(f, n):
        for i in range(n):
            if f():
                return True
            if i % 60 == 0:
                cpu()
            step(1)
        return False

    def stat(t):
        q = r.team_state(t)
        return dict(clock=e.w(L.CLOCK), run=run_(), tmap=q["tmap"], on=[o[:3] for o in q["on"]], box={i: v & 0x7FF for i, v in q["box"].items()},
                    objs=[(e.b(r.rec(k) + 0x66), L.s16(e.w(r.rec(k) + 0x34))) for k in range(6 * t, 6 * t + 6)])
    res, base = [], []
    for k in range(6):
        until(run_, 6000)
        step(240 + 180 * k)
        until(run_, 6000)
        base.append(bytes(e.serialize()))
    for case, n, times in (("two", 2, (6, 6)), ("three", 3, (6, 6, 5)), ("four", 4, None)):
        for t in (0, 1):
            good = 0
            for bi, b in enumerate(base * 2):
                if good >= 4:
                    break
                e.unserialize(b)
                cpu()
                e.setl(L.SEEDA, (0x2545F491 * (bi * 7 + t + 1)) & 0xFFFFFFFF)
                sk = [k for k in range(6 * t, 6 * t + 6) if 1 <= r.pos(k) <= 5][:n]
                who = [e.b(r.rec(k) + 0x66) for k in sk]
                step(bi * 13)
                for i, k in enumerate(sk):
                    e.setw(0xC3A4 + 2 * i, 0x1E00 | k)
                e.setb(0xC300, e.b(0xC300) | 2 << t)
                if not until(lambda: not run_(), 600) or not until(run_, 9000):
                    continue
                step(10)
                a = (0xC6CE, 0xCA32)[t]
                first = stat(t)
                row = dict(case=case, team=t, base=bi, called=who, at_restart=first, boxed=len(first["box"]), bad=e.w(0xF200), secs=[], again=0)
                if times:
                    for i, p in zip(times, [e.b(a + 0x9A + j) // 2 for j in range(n)]):
                        e.setw(a + 0x66 + 2 * p, e.w(a + 0x66 + 2 * p) & 0xF800 | i)
                    last, left, ok = None, 24, True
                    while left:
                        step(1)
                        c = e.w(L.CLOCK)
                        if not run_():
                            ok = False
                            break
                        if c != last:
                            last = c
                            left -= 1
                            row["secs"].append(stat(t))
                    row["clean"] = ok or len(row["secs"]) >= sum(times[1:]) + 4
                    if not row["clean"]:
                        continue
                    f0 = e.w(0xB03E)
                    if run_():
                        step(2)
                        k = next(k for k in range(6 * (1 - t), 6 * (1 - t) + 6) if 1 <= r.pos(k) <= 5)
                        e.setw(0xC3A4, 0x0A00 | k)                              # a whistle
                    until(lambda: not run_(), 900)
                    back = until(run_, 9000)
                    step(10)
                    row.update(next_restart=stat(t), resumed=back, vcount_moves=e.w(0xB03E) != f0, bad_end=e.w(0xF200),
                               served=[L.s16(e.w(a + 0x66 + 2 * p)) for p in who])
                else:
                    q = r.team_state(t)
                    subs = [(k, p, i) for k, p, i, _ in q["on"] if p > 0 and i not in [o[0] for o in row["secs"]] and k in sk]
                    row["subs_in_called_objects"] = subs
                    row["ratings"] = {str(i): [e.b(r.rec(k) + 0x67), e.b(r.rec(k) + 0x76) & 1] for k, p, i in subs}
                    if subs:
                        k, p, i = subs[0]
                        cpu()
                        e.setw(L.CONT1, 1 + t)
                        e.setw(L.C1P, k)
                        e.setb(r.rec(k) + 0x62, e.b(r.rec(k) + 0x62) | 8)
                        p0 = r.xy(k)
                        for _ in range(50):
                            e.run(1, hold=["RIGHT" if p0[0] < 0 else "LEFT"])
                        p1 = r.xy(k)
                        row["pad"] = dict(record=k, idx=i, moved=[p1[0] - p0[0], p1[1] - p0[1]], still_his=e.w(L.C1P) == k, pos=r.pos(k), idx_after=e.b(r.rec(k) + 0x66))
                        if png:
                            e.want_frame = True
                            e.run(1)
                            e.want_frame = False
                            e.screenshot(Path(png) / f"{Path(rom).stem}_{t}_{bi}_slot{k}_idx{i}.png")
                res.append(row)
                good += 1
                print(Path(rom).stem, case, t, bi, "restart tmap", first["tmap"], "on", len(first["on"]), "boxed", row["boxed"], flush=True)
    Path(out).write_text(json.dumps(res))


if __name__ == "__main__":
    {"count": lambda a: count(*a), "report": report, "same": lambda a: same(*a), "samecmp": lambda a: samecmp(*a), "ot": lambda a: ot(*a), "full": lambda a: full(*a), "force": lambda a: force(*a)}[sys.argv[1]](sys.argv[2:])
