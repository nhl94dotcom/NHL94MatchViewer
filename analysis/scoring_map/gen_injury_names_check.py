"""NOSE4Web's names for the injury penalty (NHL 94 Genesis, $12; 2026-12-02): Roughing, Elbowing, Kneeing or Boarding by the low
two bits of PerTimeTotal ($C46C) - gameclock ($C468), on the message and in the Penalty Summary.

look ROM OUT [SEED]     a scratch copy in which every knockdown of the carrier injures (gen_injury_check's NOPs; injuries
                        as the game draws them, period or game): pictures from the first call to the restart, then the pause menu
play ROM OUT GAMES [FIRST]   whole computer games on such a copy, on into overtime: every injury call read from the penalty box view
                        (the message's pixels), the name by the clock every frame from the call to the restart, the box
                        time; the Penalty Summary opened from the pause menu every few penalties, scrolled to its end and back,
                        every row read; calls of each view counted through a stub
compare BEFORE AFTER OUT   from the same moments, every penalty code called through the penalty buffer on both builds:
                        pictures every 6 frames and the summary; also the period's end
report OUT ...          names by the pixels read: each name one picture, each picture one name"""
import json
import sys
from pathlib import Path

import gen_ot_check as G
import lowload
from emu import Emu

OPTPEN, OPTLINE, PERLEN, SEED, CONT1, CONT2, GSP, CLOCK, TOTAL = 0xD056, 0xD058, 0xD050, 0xD066, 0xC328, 0xC32A, 0xC466, 0xC468, 0xC46C
BASE, SZ, GMODE, PENS, PENBUF, SCREEN = 0xB04A, 0x80, 0xC2EA, 0xC5DC, 0xC3A4, 0xFFF7


def patched(rom, out):
    b = bytearray(Path(rom).read_bytes())
    assert b[0x14432:0x1443A].hex() == "b06a00326e00005c"
    for at in (0x1440E, 0x1441A, 0x14436):
        b[at:at + 4] = bytes.fromhex("4e714e71")
    if b[0x300:0x306].hex() == "4eb9000ffac0":
        b[0x300:0x306] = bytes.fromhex("4e714e714e71")
    p = Path(out) / f"{Path(rom).stem}_inj.bin"
    p.write_bytes(b)
    return str(p)


def boot(rom, out, seed):
    e = Emu(patched(rom, out))
    G.to_setup(e, Path(out))
    for a, v in ((OPTPEN, 2), (OPTLINE, 1), (PERLEN, 0)):
        e.setw(a, v)
    assert G.into_play(e)
    e.setl(SEED, (0x2545F491 * (seed + 1)) & 0xFFFFFFFF or 1)
    return e


def cpu(e):
    e.setw(CONT1, 0)
    e.setw(CONT2, 0)
    for k in range(12):
        e.setb(BASE + SZ * k + 0x62, e.b(BASE + SZ * k + 0x62) & ~8)


sw = lambda v: v - 65536 if v & 0x8000 else v


def pens(e):
    n = e.w(PENS)
    return [(e.w(PENS + 2 + i), e.b(PENS + 4 + i), e.b(PENS + 5 + i)) for i in range(0, min(n, 240), 4)]


def shot(e, p):
    e.want_frame = True
    e.run(1)
    e.want_frame = False
    e.screenshot(p)


NAMES = ["Roughing", "Elbowing", "Kneeing", "Boarding"]
run_ = lambda e: not e.b(GMODE) & 1 and e.b(SCREEN) == 0


def until(e, f, n):
    for i in range(n):
        if i % 60 == 0:
            cpu(e)
        if f():
            return True
        e.run(1)
    return False


def pic(e):
    import numpy as np
    from goal_frames import grab
    e.want_frame = True
    e.run(1)
    e.want_frame = False
    return np.asarray(grab(e).convert("RGB")).copy()


def mask(a, kind):
    """A line of text as bits: white on the box view's message line, green in the summary."""
    import numpy as np
    r, g, b = (a[..., i].astype(int) for i in range(3))
    m = (r > 180) & (g > 180) & (b > 180) if kind == "call" else (g > 180) & (r < 120) & (b < 120)
    return np.packbits(m).tobytes().hex() if m.any() else ""


def summary(e):
    """The pause menu's Penalty Summary: {row's place: (pixels)} over the whole list, down and back up; each picture's rows."""
    e.run(6, hold=["START"])
    e.run(90)
    for _ in range(7):
        e.run(4, hold=["DOWN"])
        e.run(20)
    e.run(4, hold=["C"])
    e.run(90)
    pages = []
    if not mask(pic(e)[88:97, 150:260], "sum"):
        from PIL import Image; Image.fromarray(pic(e)).save(Path.home() / "NHL94_scoring_map/injnames/summary_missed.png")
    for way in ["UP"] * 30 + ["DOWN"] * 30 + ["UP"] * 30:
        a = pic(e)
        rows = [(mask(a[78 + 24 * k:88 + 24 * k], "row"), mask(a[88 + 24 * k:97 + 24 * k, 150:260], "sum"), a[78 + 24 * k:97 + 24 * k]) for k in range(5)]
        pages.append((way, rows))
        e.run(4, hold=[way])
        e.run(14)
    for b in ("START", "START"):
        e.run(6, hold=[b])
        e.run(120)
    return pages


def counted(rom, out):
    """patched(), and both prefmes calls through a stub that counts code $12 ($F200 the first, $F202 the second)."""
    p = Path(patched(rom, out))
    b = bytearray(p.read_bytes())
    if b[0x127B2:0x127B4].hex() != "4eb9":
        return str(p)
    tgt = bytes(b[0x127B4:0x127B8])
    at = next(a for a in range(0xFFB60, 0xFFFF0, 2) if set(b[a:a + 64]) == {255}) if len(b) == 1 << 20 else next(a for a in range(0x2F0000, 0x2FFF00, 16) if set(b[a:a + 64]) == {255})
    for i, site in enumerate((0x127B2, 0x1280A)):
        c = bytes.fromhex("0C400012" "6604" "5278") + (0xF200 + 2 * i).to_bytes(2, "big") + bytes.fromhex("4EF9") + tgt
        b[at + 32 * i:at + 32 * i + len(c)] = c
        b[site + 2:site + 6] = (at + 32 * i).to_bytes(4, "big")
    p.write_bytes(b)
    return str(p)


def play(rom, out, n, first=0):
    import numpy as np
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for seed in range(first, first + n):
        d = out / f"_{Path(rom).stem}_{seed}"
        d.mkdir(exist_ok=True)
        e = Emu(counted(rom, d))
        G.to_setup(e, d)
        for a, v in ((OPTPEN, 2), (OPTLINE, 1), (PERLEN, 0)):
            e.setw(a, v)
        assert G.into_play(e)
        e.setl(SEED, (0x2545F491 * (seed + 1)) & 0xFFFFFFFF or 1)
        e.setw(0xF200, 0); e.setw(0xF202, 0)
        R = dict(rom=Path(rom).stem, seed=seed, calls=[], sums=[])
        f, still, last, seen, since = 0, 0, None, len(pens(e)), 0
        while f < 260000 and e.w(GSP) < 4:
            if f % 60 == 0:
                cpu(e)
                c = e.w(CLOCK); still = still + 1 if c == last else 0; last = c
                if f % 3600 == 0:
                    lowload.breathe()
                if e.w(GSP) == 2 and c < 20:                          # into overtime
                    e.setw(0xCA3E, e.w(0xC6DA))
                if e.w(GSP) == 3 and c < 8 and run_(e):
                    break
            e.run(1, hold=["START"] if still >= 8 and e.b(SCREEN) not in (0, 0x80) and f % 60 < 4 else [])
            f += 1
            q = [e.w(PENBUF + 2 * i) for i in range(6)]
            q = q[:q.index(0)] if 0 in q else q
            hit = [v for v in q if v >> 8 == 0x12]
            if hit:
                bits, msgs, n_msg, g = set(), {}, {}, 0
                while g < 6000:
                    if g % 60 == 0:
                        cpu(e)
                    bits.add((e.w(TOTAL) - e.w(CLOCK)) & 3)
                    if g % 8 == 0:
                        a = pic(e); g += 1
                        z = a[84:97, 28:228]
                        dark = ((z < 60).all(-1).mean() > 0.75) and (a[60:80, 40:100] < 60).all(-1).mean() > 0.5        # the board's message line
                        m = mask(z[4:], "call") if dark else ""
                        n_msg[m] = n_msg.get(m, 0) + 1
                        if m and m not in msgs:
                            msgs[m] = g
                            np.save(d / f"call_{len(R['calls'])}_{len(msgs)}.npy", a[84:97, 28:228])
                    e.run(1); g += 1
                    if g > 60 and run_(e):
                        break
                    if not any(e.w(PENBUF + 2 * i) for i in range(1)) and e.w(GSP) >= 4:
                        break
                f += g
                new = pens(e)[seen:]
                box = [[e.w(b + 0x66 + 2 * i) & 0x7FF for i in range(26) if 0 < sw(e.w(b + 0x66 + 2 * i))] for b in (0xC6CE, 0xCA32)]
                R["calls"].append(dict(gsp=e.w(GSP), bits=sorted(bits), new=new, msgs=[m for m in msgs if n_msg[m] >= 4], files=len(msgs), buf=q, box=box, restarted=run_(e), clock=e.w(CLOCK)))
            if len(pens(e)) != seen:
                since += len(pens(e)) - seen
                seen = len(pens(e))
            if run_(e) and e.w(TOTAL) - e.w(CLOCK) > 3 and (since >= 6 or (since and e.w(GSP) == 3 and since >= 2)) and len(R["sums"]) < 8:
                since = 0
                P = pens(e)
                s0 = bytes(e.serialize())
                pages = summary(e)
                e.unserialize(s0)
                R["sums"].append(dict(pens=P, gsp=e.w(GSP), pages=[(w, [(r[0], r[1]) for r in rows]) for w, rows in pages]))
                if len(R["sums"]) == 1:
                    np.save(d / "sum.npy", np.concatenate([r[2] for r in pages[-1][1]]))
        R["end"] = e.w(GSP); R["counts"] = [e.w(0xF200), e.w(0xF202)]; R["frames"] = f
        (out / f"{Path(rom).stem}_{seed}.json").write_text(json.dumps(R))
        print(R["rom"], seed, "periods", R["end"], "injury calls", len(R["calls"]), "summaries", len(R["sums"]), "code $12 drawn by site", R["counts"], flush=True)
        lowload.breathe()


CODES = list(range(0x02, 0x30, 2)) + ["end"]


def record(rom, out):
    """One build's side of `compare`: the pictures of every call from the shared states (OUT/bases.pkl, made by the first build)."""
    import pickle
    import zlib
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    e, bf = Emu(rom), out / "bases.pkl"
    if bf.exists():
        e.run(120)
        bases = pickle.loads(bf.read_bytes())
    else:
        G.to_setup(e, out)
        for a, v in ((OPTPEN, 1), (OPTLINE, 1), (PERLEN, 0)):
            e.setw(a, v)
        assert G.into_play(e)
        bases = []
        for k in range(6):
            until(e, lambda: run_(e), 9000)
            e.run(150 + 61 * k)
            until(e, lambda: run_(e), 9000)
            bases.append(bytes(e.serialize()))
        bf.write_bytes(pickle.dumps(bases))
    R = {}
    for code in CODES:
        for bi, b in enumerate(bases if code == 0x12 else bases[:2]):
            e.unserialize(b)
            cpu(e)
            if code == "end":
                e.setw(CLOCK, 2)
            else:
                t = bi % 2
                k = next(k for k in range(6 * t, 6 * t + 6) if 1 <= sw(e.w(BASE + SZ * k + 0x34)) <= 5)
                e.setw(PENBUF, code << 8 | k)
                e.setw(PENBUF + 2, 0)
                if code >= 0x12:
                    e.setb(0xC300, e.b(0xC300) | 2 << t)
            P, stopped = [], False
            for g in range(500):
                if g % 10 == 0:
                    cpu(e)
                a = pic(e)
                P.append((a.shape, zlib.compress(a.tobytes(), 1)))
                e.run(5, hold=["START"] if code == "end" and g > 300 and g % 40 < 2 else [])
                stopped |= not run_(e)
                if stopped and run_(e) and g > 20:
                    break
            S = [(w, [(m[2].shape, zlib.compress(m[2].tobytes(), 1)) for m in rows]) for w, rows in summary(e)] if run_(e) and pens(e) else []
            R[str(code), bi] = dict(P=P, pens=pens(e), box=[e.w(a + 0x66 + 2 * i) for a in (0xC6CE, 0xCA32) for i in range(26)], clock=e.w(CLOCK), S=S)
            lowload.breathe()
        print(Path(rom).stem, code, flush=True)
    (out / f"{Path(rom).stem}.pkl").write_bytes(pickle.dumps(R))


def compare(before, after, out):
    import pickle
    import subprocess
    import zlib

    import numpy as np
    out = Path(out)
    for r in (before, after):
        subprocess.run([sys.executable, __file__, "record", r, str(out)], check=True)
    A, B = (pickle.loads((out / f"{Path(r).stem}.pkl").read_bytes()) for r in (before, after))
    un = lambda q: np.frombuffer(zlib.decompress(q[1]), np.uint8).reshape(q[0])
    res = []
    for key in A:
        x, y = A[key], B[key]
        d, area = [i for i, (u, v) in enumerate(zip(x["P"], y["P"])) if u != v], None
        for i in d:
            u, v = un(x["P"][i]), un(y["P"][i])
            if u.shape == v.shape:
                yy, xx = np.where((u != v).any(-1))
                q = [int(yy.min()), int(yy.max()), int(xx.min()), int(xx.max())]
                area = q if area is None else [min(area[0], q[0]), max(area[1], q[1]), min(area[2], q[2]), max(area[3], q[3])]
        r = dict(code=key[0] if key[0] == "end" else hex(int(key[0])), base=key[1], pictures=[len(x["P"]), len(y["P"])], differ=len(d), area=area, pens_same=x["pens"] == y["pens"], box_same=x["box"] == y["box"],
                 clock_same=x["clock"] == y["clock"], low=x["pens"][-1][0] & 3 if x["pens"] else None, entry=x["pens"][-1:], summary_pages=[len(x["S"]), len(y["S"])],
                 summary_differ=sum(u != v for u, v in zip(x["S"], y["S"])))
        res.append(r)
        print(json.dumps(r), flush=True)
    (out / f"compare_{Path(after).stem}.json").write_text(json.dumps(res))


def report(dirs):
    import numpy as np
    from collections import Counter, defaultdict
    from PIL import Image
    for d in map(Path, dirs):
        for rom in sorted({p.stem.rsplit("_", 1)[0] for p in d.glob("*_[0-9]*.json") if not p.stem.startswith("compare")}):
            R = [json.loads(p.read_text()) for p in sorted(d.glob(f"{rom}_[0-9]*.json"))]
            C, by, teams, per, odd, box = Counter(), defaultdict(Counter), Counter(), Counter(), [], Counter()
            for r in R:
                for i, c in enumerate(r["calls"]):
                    ne = [x for x in c["new"] if x[1] & 0x7F == 0x12]
                    if not ne:
                        C["no entry"] += 1
                        continue
                    k = ne[0][0] & 3
                    C["injury calls"] += 1
                    C["name by the clock steady to the restart and as the summary's time"] += c["bits"] == [k] or set(c["bits"]) <= {k}
                    if not set(c["bits"]) <= {k} and len(odd) < 8:
                        odd.append((r["seed"], i, "bits", c["bits"], "entry", ne))
                    for m in c["msgs"][:1]:
                        by[k][m] += 1
                    teams["away" if ne[0][1] & 0x80 else "home"] += 1
                    per[c["gsp"] + 1] += 1
                    for v in c["box"][ne[0][1] >> 7]:
                        box[v] += 1
            print(f"== {rom}: {len(R)} games, {dict(C)}; {dict(teams)}; by period {dict(sorted(per.items()))}; drawn by site {[sum(r['counts'][i] for r in R) for i in (0, 1)]}; box words {dict(box.most_common(6))}")
            for k in range(4):
                print("   ", NAMES[k], "first message lines' pictures:", [n for _, n in by[k].most_common(6)])
            S, shown = defaultdict(Counter), Counter()
            for r in R:
                for s in r["sums"]:
                    P = s["pens"]
                    for w, rows in s["pages"]:
                        vis = [x for x in rows if x[1]]
                        shown["pages"] += 1
                    # the list's order: the top page (after the last UPs) shows the first entries, the bottom page the last five
                    top, bottom = s["pages"][-1][1], s["pages"][59][1]
                    for rows, ents in ((top, P[:5]), (bottom, P[-5:])):
                        for x, en in zip([x for x in rows if x[1]], ents):
                            key = NAMES[en[0] & 3] if en[1] & 0x7F == 0x12 and rom.endswith("names") else "Roughing" if en[1] & 0x7F in (0x12, 0x1A) else hex(en[1] & 0x7F)
                            S[key][x[1]] += 1
            print("   summary rows by the name expected -> different pictures:", {k: list(v.values()) for k, v in S.items()})
            names = {k: set(v) for k, v in S.items()}
            of, C2 = {m: k for k, v in S.items() for m in v}, Counter()
            fit = lambda g, ex: [i for i in range(len(ex) - len(g) + 1) if all(x in ("?", y) for x, y in zip(g, ex[i:i + len(g)]))]
            for turn in (0, 1, 2):                                   # names only ever seen in mid list: learnt from pages that fit one place
                for r in R:
                    for s in r["sums"]:
                        ex = [NAMES[a & 3] if b & 0x7F == 0x12 and rom.endswith("names") else "Roughing" if b & 0x7F in (0x12, 0x1A) else hex(b & 0x7F) for a, b, _ in s["pens"]]
                        if not any(x[1] for w, rows in s["pages"][2:] for x in rows):     # an intermission's menu: the list never opened
                            C2["not opened"] += turn == 2
                            continue
                        if turn == 2:
                            for q, b, _ in s["pens"]:
                                C2["injuries listed, period %d" % ((q >> 14) + 1)] += b & 0x7F == 0x12
                            C2["summaries with entries from period %d" % (max(a >> 14 for a, _, _ in s["pens"]) + 1)] += 1
                            C2["away injuries listed"] += sum(b == 0x92 for _, b, _ in s["pens"])
                            C2["injuries listed"] += sum(b & 0x7F == 0x12 for _, b, _ in s["pens"])
                        for w, rows in s["pages"][2:]:
                            m = [x[1] for x in rows if x[1]]
                            got = [of.get(x, "?") for x in m]
                            at = fit(got, ex) if got else []
                            if turn < 2 and len(at) == 1:
                                for x, y in zip(m, ex[at[0]:]):
                                    of.setdefault(x, y)
                            if turn == 2:
                                C2["pages WRONG" if not at else "pages with a row not read" if "?" in got else "pages, every row right"] += 1
            print("   scrolled down and back up:", dict(C2))
            print("   one picture shared by two names:", [(a, b) for a in names for b in names if a < b and names[a] & names[b]])
            for o in odd:
                print("    odd", *o)


def look(rom, out, seed=0):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    e = boot(rom, out, seed)
    for f in range(60000):
        if f % 60 == 0:
            cpu(e)
        e.run(1)
        if any(e.b(PENBUF + 2 * i) & 0x7F == 0x12 for i in range(6)):
            break
    print("call at", f, "clock", e.w(CLOCK), "total", e.w(TOTAL), "low bits", (e.w(TOTAL) - e.w(CLOCK)) & 3, "PenBuf", [hex(e.w(PENBUF + 2 * i)) for i in range(4)])
    for k in range(60):
        shot(e, out / f"a{k:02d}.png")
        e.run(29)
        if k > 5 and not e.b(GMODE) & 1 and e.b(SCREEN) == 0:
            break
    print("pictures", k, "pens", [(hex(a), hex(b), c) for a, b, c in pens(e)], "clock", e.w(CLOCK))
    e.run(60)
    e.run(6, hold=["START"])
    e.run(90)
    shot(e, out / "pause0.png")
    for k in range(1, 9):
        e.run(4, hold=["DOWN"])
        e.run(20)
        shot(e, out / f"pause{k}.png")


if __name__ == "__main__":
    lowload.gentle()
    a = sys.argv[1:]
    if a[0] == "play":
        play(a[1], a[2], int(a[3]), int(a[4]) if len(a) > 4 else 0)
    elif a[0] == "record":
        record(a[1], a[2])
    elif a[0] == "compare":
        compare(a[1], a[2], a[3])
    elif a[0] == "report":
        report(a[1:])
    else:
        look(a[1], a[2], int(a[3]) if len(a) > 3 else 0)
