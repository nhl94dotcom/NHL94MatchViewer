"""NOSE4Web's charged punch, third version (2026-12-19, charge3): a C pressed while the fighter's own animation still runs
(his punch, a hit taken, held) and kept down starts the wind-up when he is free. temp2 (+$42) bit 13 = C pressed in this
fight and held since; bit 15 winding up, bit 14 charged, the low byte the frames.

Both fighters are driven: pad 1 is the home fighter, pad 2 is given the other (c2playernum, cont2team, pflags bit 3), and
he is kept GAP px away except in a hold. Every case is played from `gen_fight_moves_check.py person`'s saved moments. "Free":
the first frame without pfaip (+$63 bit 1) in the same run with no early press.

early ROM OUT.json STATES        a C pressed K frames into each kind of animation, held H frames past free or let go before
                                 it; a hit while winding up; C held 260 frames; a grab then C or B kept down
before ROM OUT.json GAMES [FIRST] games with pad 1 (fights as in gen_fight_moves_check): each fight rewound a moment and
                                 entered with C already held, then let go and pressed again; and C pressed during the square-off
report OUT.json [OTHER.json]     the cases summed up, two ROMs side by side"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import gen_fight_moves_check as F
import lowload
from emu import Emu

GAP, HELD, GRAB = 19, 0x1BEA, 0x1BC8
C2PLAYER, CONT2 = 0xC322, 0xC32A


def play(e, meta, base, n, mine, theirs, gap=True):
    """n frames from a saved moment: mine(i, rows) / theirs(i, rows) give the buttons held; one row a frame."""
    e.unserialize(base)
    me, them = meta["me"], meta["them"]
    rm, rt = F.R(me), F.R(them)
    side, rows = 1 if F.s16(e.w(rt)) >= F.s16(e.w(rm)) else -1, []
    for i in range(n):
        e.setw(C2PLAYER, them)
        e.setw(CONT2, 2)
        e.setb(rt + 0x62, e.b(rt + 0x62) | 8)
        if gap and not (rows and HELD in (rows[-1]["me"]["spa"], rows[-1]["them"]["spa"])):
            x, y = F.s16(e.w(rm)), F.s16(e.w(rm + 0x14))
            for at, v in ((0, x + side * GAP), (0x1C, x + side * GAP), (0x14, y), (0x20, y)):
                e.setw(rt + at, v & 0xFFFF)
        e.run(1, hold=mine(i, rows), hold2=theirs(i, rows))
        rows.append({"me": F.snap(e, me), "them": F.snap(e, them)})
    return rows


def told(rows):
    """The run in a few numbers: hits given and taken (frame, size), wind-ups (first frame, last), the frames with bit 13."""
    out = {"hits": [], "taken": [], "winds": [], "t2": [r["me"]["t2"] for r in rows], "aip": "".join("1" if r["me"]["aip"] else "0" for r in rows),
           "spa": [r["me"]["spa"] for r in rows]}
    for i in range(1, len(rows)):
        for key, who in (("hits", "them"), ("taken", "me")):
            d = rows[i - 1][who]["t3"] - rows[i][who]["t3"]
            if d > 0:
                out[key].append([i, d])
        if rows[i]["me"]["t2"] & 0x8000:
            if out["winds"] and out["winds"][-1][1] == i - 1:
                out["winds"][-1][1] = i
            else:
                out["winds"].append([i, i])
    return out


NONE = lambda i, rows: ()
span = lambda b, *ranges: lambda i, rows: (b,) if any(a <= i < z for a, z in ranges) else ()


def both(*fs):
    return lambda i, rows: tuple({b for f in fs for b in f(i, rows)})


def early(rom, out, sdir):
    lowload.gentle()
    e, res = Emu(rom), []
    for st in sorted(Path(sdir).glob("ready_*.state")):
        meta, base = json.loads(st.with_suffix(".json").read_text()), st.read_bytes()

        def add(case, rows, **more):
            res.append({"st": st.stem, "case": case, **more, **told(rows)})
        # the three animations: what starts each, and the frame it starts / ends with no early press
        kinds = {"punch": (span("C", (10, 12)), NONE), "low punch": (span("B", (10, 12)), NONE),
                 "hit": (NONE, span("C", (10, 12))), "held": (NONE, span("A", (10, 12)))}
        for kind, (mine, theirs) in kinds.items():
            rows = play(e, meta, base, 160, mine, theirs)
            busy = [i for i, r in enumerate(rows) if r["me"]["aip"] and i >= 10]
            if kind == "hit":                               # from the hit on
                t = told(rows)["taken"]
                busy = [i for i in busy if t and i >= t[0][0]]
            if kind == "held":
                held = [i for i, r in enumerate(rows) if r["me"]["spa"] == HELD]
                busy = [i for i in busy if held and i >= held[0]]
            if not busy:
                res.append({"st": st.stem, "case": kind, "none": True})
                continue
            start = busy[0]
            free = next(i for i in range(start, 160) if not rows[i]["me"]["aip"])
            add("control " + kind, rows, start=start, free=free)
            presses = sorted({start + max(3, round((free - start) * x)) for x in (.1, .3, .5, .7, .85)} | {free - 2, free - 1})
            for at in presses:
                if at <= start + 2 or at >= free:
                    continue
                for past in (2, 15, 27, 28, 29, 30, 31, 32, 45):
                    rows = play(e, meta, base, free + past + 70, both(mine, span("C", (at, free + past))), theirs)
                    add("early " + kind, rows, start=start, free=free, at=at, past=past)
                for early_by in (1, 2, 4):                  # let go before he is free
                    if free - early_by - at >= 2:
                        rows = play(e, meta, base, free + 80, both(mine, span("C", (at, free - early_by))), theirs)
                        add("let go " + kind, rows, start=start, free=free, at=at, by=early_by)
            rows = play(e, meta, base, free + 330, both(mine, span("C", (free - 4, free + 320))), theirs)
            add("long " + kind, rows, start=start, free=free)
        for hit_at in (5, 12, 20, 35):                      # hit while winding up, C kept down; then long enough for a 2
            rows = play(e, meta, base, 260, span("C", (10, 150)), span("C", (10 + hit_at - 9, 12 + hit_at - 9)) if hit_at >= 9 else span("C", (5, 7)))
            add("hit winding", rows, hit_at=hit_at)
        rows = play(e, meta, base, 330, span("C", (10, 270), (290, 293)), NONE)
        add("held long", rows)
        for b in ("C", "B"):                                # the grab punch, its button kept down 5 frames after the hold
            for d in (10, 17, 24):
                def mine(i, rows, d=d, b=b):
                    at = next((j for j, r in enumerate(rows) if r["them"]["spa"] == HELD), None)
                    return ("A",) if d <= i < d + 3 else (b,) if at is not None and at + 5 <= i < at + 125 else ()
                rows = play(e, meta, base, 240, mine, NONE)
                add("grab " + b, rows, hold=next((j for j, r in enumerate(rows) if r["them"]["spa"] == HELD), None))
        for lead in (4, 8):                                 # C already down as his own grab takes hold
            rows = play(e, meta, base, 240, both(span("A", (10, 13)), span("C", (10 + lead, 150))), NONE)
            add("grab, C early", rows, lead=lead, hold=next((j for j, r in enumerate(rows) if r["them"]["spa"] == HELD), None))
        lowload.breathe()
    Path(out).write_text(json.dumps(res))
    print(rom, len(res), "cases")


def before(rom, out, games, first):
    lowload.gentle()
    res = []
    for seed in range(first, first + games):
        e, _ = F.boot(rom, Path(out).parent, seed)
        if e is None:
            continue
        back, inside, f = [], False, 0
        while f < 60000 and e.w(F.GSP) < 3 and sum(r["seed"] == seed for r in res) < 6:
            if f % 60 == 0:
                e.setw(F.CONT1, 1)
                e.setw(F.CONT2, 0)
            for k in range(12):
                e.setb(F.R(k) + 0x74, 14)
            if f % 10 == 0 and not inside:
                back = (back + [(f, e.serialize())])[-4:]
            e.run(1, hold=["START"] if f % 600 < 4 and f > 3000 and e.b(F.SCREEN) else ())
            f += 1
            ks = [k for k in range(12) if e.b(F.R(k) + 0x63) & 1]
            me = next((k for k in ks if k < 6 and e.b(F.R(k) + 0x62) & 8), None)
            if len(ks) == 2 and not inside:
                inside = True
                if me is None:
                    continue
                here = e.serialize()
                for lead, (at, state) in [*zip((30, 20, 10, 0), back), ("opening", back[-1]), ("opening, let go", back[-1])]:
                    e.unserialize(state)
                    rows, began = [], None
                    for i in range(420):
                        for k in range(12):
                            e.setb(F.R(k) + 0x74, 14)
                        now = [k for k in range(12) if e.b(F.R(k) + 0x63) & 1]
                        if began is None and len(now) == 2:
                            began = i
                            them = next(k for k in now if k != me) if me in now else None
                        if began is not None and them is not None:
                            e.setb(F.R(them) + 0x62, e.b(F.R(them) + 0x62) | 8)      # the other fighter idle
                        if isinstance(lead, str):         # C pressed during the square-off, kept down or let go in it
                            down = began is not None and began + 8 <= i < began + (100 if lead == "opening" else 16)
                        else:
                            down = i < 320 or 340 <= i < 343
                        e.run(1, hold=("C",) if down else ())
                        rows.append({"me": F.snap(e, me), "them": F.snap(e, them) if began is not None and them is not None else F.snap(e, me)})
                    if began is None or them is None:        # played again it went another way: another pair, or none
                        continue
                    res.append({"seed": seed, "f": f, "lead": lead, "began": began, "case": "before", "start_t2": rows[min(began, 419)]["me"]["t2"], **told(rows)})
                e.unserialize(here)
            elif not ks:
                inside = False
            if f % 3600 == 0:
                lowload.breathe()
    Path(out).write_text(json.dumps(res))
    print(rom, len(res), "fights entered with C held")


def report(*paths):
    for p in paths:
        L = json.loads(Path(p).read_text())
        print("=====", Path(p).name, len(L))
        by = defaultdict(list)
        for r in L:
            by[r["case"]].append(r)
        for case, rs in by.items():
            c = Counter()
            for r in rs:
                if r.get("none"):
                    c["the animation never came"] += 1
                elif case.startswith("early"):
                    w = next((w for w in r["winds"] if w[0] >= r["at"]), None)
                    after = [h for h in r["hits"] if h[0] > r["free"]]
                    c[f"past {r['past']:2d}: wind-up {'none' if w is None else 'at free %+d' % (w[0] - r['free'])}; hits after {[h[1] for h in after]}"] += 1
                elif case.startswith("let go"):
                    c[f"wind-ups {len([w for w in r['winds'] if w[0] >= r['at']])}, hits after free {[h[1] for h in r['hits'] if h[0] > r['free']]}"] += 1
                elif case.startswith("long"):
                    c[f"wind-ups {[w[1] - w[0] + 1 for w in r['winds'] if w[0] >= r['free'] - 4]}, hits after free {[h[1] for h in r['hits'] if h[0] > r['free']]}"] += 1
                elif case == "hit winding":
                    c[f"hit_at {r['hit_at']}: taken {[h[1] for h in r['taken']]}, wind-ups {[w[1] - w[0] + 1 for w in r['winds']]}, hits {[h[1] for h in r['hits']]}"] += 1
                elif case.startswith("grab"):
                    h = r["hold"]
                    c["no hold" if h is None else f"lead {r.get('lead', '-')}: hits {[[x[0] - h, x[1]] for x in r['hits'][:3]]}, wind-ups {[[w[0] - h, w[1] - w[0] + 1] for w in r['winds']]}"] += 1
                elif case == "before":
                    b = r["began"]
                    if isinstance(r["lead"], str):
                        c[f"{r['lead']}: free at {r['aip'].index('0', b + 1) - b}, wind-ups {[[w[0] - b, w[1] - w[0] + 1] for w in r['winds']]}"] += 1
                        continue
                    c[f"lead {r['lead']}: start temp2 {r['start_t2']:04X}; while held from before: wind-ups {len([w for w in r['winds'] if w[0] < 335])}, hits {[h[1] for h in r['hits'] if b < h[0] < 335]}; wind-ups from the new press {[w[0] - 340 for w in r['winds'] if w[0] >= 340]}"] += 1
                elif case == "held long":
                    c[f"wind-ups {[w[1] - w[0] + 1 for w in r['winds']]}, hits {r['hits']}"] += 1
                else:
                    c[f"start {r.get('start')}, free {r.get('free')}"] += 1
            print(f"-- {case} ({len(rs)})")
            for k, n in sorted(c.items()):
                print(f"   {n:4d}  {k}")


if __name__ == "__main__":
    if sys.argv[1] == "early":
        early(*sys.argv[2:5])
    elif sys.argv[1] == "before":
        before(sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5]) if len(sys.argv) > 5 else 0)
    else:
        report(*sys.argv[2:])
