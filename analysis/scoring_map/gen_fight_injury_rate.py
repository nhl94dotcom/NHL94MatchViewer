"""NOSE4Web's fight injury option (NHL 94 Genesis, chaos's fights; 2026-12-02): the loser is hurt as in the patch, half or a
quarter as often, or never. The patch's roll ($200814): randomd0(60; Arcade 45) no more than the winner's Checking (+$75).

pick ROM OUT.pkl [N] [SEED] [arcade]   N fights in computer games (every fighting rating 14, the Fighting setting On): the states 120 frames
                          before and 1-2 frames before the loser's fall, kept for the builds of the same layout
rate OUT.pkl RES.jsonl ROM ...   from each state just before the fall: the winner's Checking set, the seed set at random, the
                          game run until the fall: hurt ($1CD6) or not ($1CB4). Fighting On and Arcade Mode
same OUT.pkl RES.jsonl BEFORE ROM ...   the same fights from 120 frames before, the same seeds on every build: winner, loser, penalties,
                          the length, play going on; all of work RAM against BEFORE's at the next faceoff where the roll came
                          out the same
rest OUT.pkl RES.jsonl ROM ...   a hurt loser (the winner's Checking at 127) followed through the rest of the game
report RES.jsonl ..."""
import json
import pickle
import random
import sys
from collections import Counter, deque
from pathlib import Path

import gen_ot_check as G
import lowload
from emu import Emu

OPTPEN, OPTLINE, PERLEN, SEED, CONT1, CONT2, GSP, CLOCK = 0xD056, 0xD058, 0xD050, 0xD066, 0xC328, 0xC32A, 0xC466, 0xC468
BASE, SZ, GMODE, PENS, PCD, PENBUF = 0xB04A, 0x80, 0xC2EA, 0xC5DC, 0xC3E6, 0xC3A4
TEAMS, TMPDST = (0xC6CE, 0xCA32), 0x66
HURT, FALL = 0x1CD6, 0x1CB4
rec = lambda k: BASE + SZ * k


def setting(rom):
    b = Path(rom).read_bytes()
    assert b[0x200802:0x200806] == bytes.fromhex("0c780002")
    return int.from_bytes(b[0x200806:0x200808], "big")


def cpu(e):
    e.setw(CONT1, 0)
    e.setw(CONT2, 0)
    for k in range(12):
        e.setb(rec(k) + 0x62, e.b(rec(k) + 0x62) & ~8)


def fallen(e):
    """(record, hurt) of a fight's fallen loser."""
    for k in range(12):
        a = e.w(rec(k) + 0x58)
        if a in (HURT, FALL):
            return k, a == HURT
    return None


fighters = lambda e: [k for k in range(12) if e.b(rec(k) + 0x63) & 1]
pens = lambda e: [tuple(e.b(PENS + 2 + 4 * i + j) for j in range(4)) for i in range(min(e.w(PENS) // 4, 40))]
seedv = lambda n: (0x2545F491 * (n + 1)) & 0xFFFFFFFF or 1


def pick(rom, out, n, seed=1, setting_on=1):
    S, res, tmp = setting(rom), [], Path(out).parent
    while len(res) < n:
        e = Emu(rom)
        G.to_setup(e, tmp)
        for a, v in ((OPTPEN, 2), (OPTLINE, 1), (PERLEN, 2)):
            e.setw(a, v)
        assert G.into_play(e)
        e.setl(SEED, seedv(seed))
        e.setw(S, setting_on)
        seed += 1
        hist, f, was, still, last = deque(maxlen=125), 0, False, 0, None
        while e.w(GSP) < 3 and len(res) < n and f < 150000:
            if f % 60 == 0:
                cpu(e)
                c = e.w(CLOCK)
                still = still + 1 if c == last else 0
                last = c
                if f % 3600 == 0:
                    lowload.breathe()
            for k in range(12):
                e.setb(rec(k) + 0x74, 14)
            two = fighters(e)
            if len(two) == 2:
                hist.append((bytes(e.serialize()), two))
            e.run(1, hold=["START"] if still >= 8 and e.b(0xFFF7) not in (0, 0x80) and f % 60 < 4 else [])
            f += 1
            x = fallen(e)
            if x and not was and len(hist) > 60:
                loser = x[0]
                w = [k for k in hist[-1][1] if k != loser]
                if len(w) == 1:
                    res.append(dict(near=[hist[-1][0], hist[-2][0]], early=hist[0][0], early_frames=len(hist), winner=w[0], loser=loser, hurt=x[1],
                                    checking=e.b(rec(w[0]) + 0x75), clock=e.w(CLOCK), gsp=e.w(GSP)))
                    print("fight", len(res), "winner", w[0], "loser", loser, "hurt", x[1], "Checking", res[-1]["checking"], flush=True)
                hist.clear()
            was = bool(x)
    Path(out).write_bytes(pickle.dumps(res))


def rate(states, out, roms, n=1500):
    F = pickle.loads(Path(states).read_bytes())
    for rom in roms:
        e, S = Emu(rom), setting(rom)
        e.run(120)
        for mode in (1, 2):
            for chk in (3, 15, 30):
                rnd, C = random.Random(chk * 10 + mode), Counter()
                for i in range(n):
                    f = F[i % len(F)]
                    e.unserialize(f["near"][i // len(F) % 2])
                    e.setl(SEED, rnd.randrange(1, 1 << 32))
                    e.setw(S, mode)
                    for k in range(12):
                        e.setb(rec(k) + 0x75, chk)
                    x = None
                    for _ in range(40):
                        e.run(1)
                        x = fallen(e)
                        if x:
                            break
                    C["none" if not x else "hurt" if x[1] else "falls"] += 1
                    if i % 300 == 299:
                        lowload.breathe()
                r = dict(mode="rate", rom=Path(rom).stem, arcade=mode == 2, checking=chk, **C)
                with open(out, "a") as fh:
                    fh.write(json.dumps(r) + "\n")
                print(r, flush=True)


def play_on(e, S, limit=9000, start_hold=True):
    """Until the clock runs again after a stoppage; what was seen."""
    stopped, f, x, w, log = False, 0, None, None, {}
    while f < limit:
        if f % 60 == 0:
            cpu(e)
        two = fighters(e)
        if len(two) == 2 and x is None:
            log["two"] = two
        e.run(1)
        f += 1
        if x is None:
            x = fallen(e)
            if x:
                log.update(loser=x[0], hurt=x[1], fall_at=f, who=e.b(rec(x[0]) + 0x66), winner=[k for k in log.get("two", []) if k != x[0]],
                           buf=[e.w(PENBUF + 2 * i) for i in range(6)], pcd=e.w(PCD))
        st = bool(e.b(GMODE) & 1)
        stopped |= st
        if x and stopped and not st and e.b(0xFFF7) == 0:
            log["restart"] = f
            break
    return log


def play(states, out, rom):
    """`same`, one build (the core is shared in a process: one emulator at a time)."""
    F, rows = pickle.loads(Path(states).read_bytes()), []
    e, S = Emu(rom), setting(rom)
    e.run(120)
    for i, f in enumerate(F):
        for s in range(10):
            e.unserialize(f["early"])
            e.setl(SEED, seedv(1000 * i + s))
            e.setw(S, 1 + s % 2)
            if s >= 4:                                               # Checking 30 for all: more of them hurt
                for k in range(12):
                    e.setb(rec(k) + 0x75, 30)
            q = play_on(e, S, limit=4000)
            ram = bytes(e.b(0xB000 + a) for a in range(0x4000)) if "restart" in q else b""
            q["pens"], q["words"] = pens(e)[-4:], [[(j, f"{e.w(b + TMPDST + 2 * j):04X}") for j in range(26) if 0 < e.w(b + TMPDST + 2 * j) < 0xFFF0] for b in TEAMS]
            q["tmap"] = [e.w(b + 0x24) for b in TEAMS]
            rows.append((i, s, q, ram))
        lowload.breathe()
    Path(out).write_bytes(pickle.dumps(rows))


def same(states, out, base, roms):
    import subprocess
    ref = None
    for r in [base] + roms:
        tmp = f"{out}.{Path(r).stem}.pkl"
        subprocess.run([sys.executable, __file__, "play", states, tmp, r], check=True)
        rows = pickle.loads(Path(tmp).read_bytes())
        ref = ref or rows
        with open(out, "a") as fh:
            for (i, s, q, ram), (_, _, q0, ram0) in zip(rows, ref):
                row = dict(mode="same", rom=Path(r).stem, fight=i, seed=s, **q)
                if rows is not ref:
                    row["same_roll"] = q.get("hurt") == q0.get("hurt")
                    row["same_fight"] = all(q.get(k) == q0.get(k) for k in ("winner", "loser", "fall_at", "buf"))
                    row["same_pens"] = q["pens"][-2:] == q0["pens"][-2:]
                    row["ram_differs"] = sum(a != b for a, b in zip(ram, ram0)) if ram and ram0 else None
                fh.write(json.dumps(row) + "\n")
        print(Path(r).stem, "done", flush=True)


def rest(states, out, roms):
    F = pickle.loads(Path(states).read_bytes())
    for rom in roms:
        e, S = Emu(rom), setting(rom)
        e.run(120)
        for i, f in enumerate(F[:4]):
            e.unserialize(f["near"][0])
            e.setw(S, 1)
            x = None
            for s in range(400):                                     # a seed that hurts him on this build
                e.unserialize(f["near"][0]); e.setl(SEED, seedv(s)); e.setb(rec(f["winner"]) + 0x75, 30)
                for _ in range(40):
                    e.run(1); x = fallen(e)
                    if x:
                        break
                if x and x[1]:
                    break
            if not x or not x[1]:
                print(Path(rom).stem, i, "never hurt in 400 seeds", flush=True)
                continue
            t, who = int(x[0] >= 6), e.b(rec(x[0]) + 0x66)
            a, on, log, still, last, fr = TEAMS[t] + TMPDST + 2 * who, 0, [], 0, None, 0
            e.setw(S, 0)
            gone, ids, seen = False, (e.b(0xC6F7), e.b(0xCA5B)), []
            while fr < 200000 and e.w(GSP) < 3:
                if fr % 60 == 0:
                    cpu(e)
                    c = e.w(CLOCK); still = still + 1 if c == last else 0; last = c
                e.run(1, hold=["START"] if still >= 8 and e.b(0xFFF7) not in (0, 0x80) and fr % 60 < 4 else [])
                fr += 1
                if fr % 30 == 0 and (e.b(0xC6F7), e.b(0xCA5B)) == ids:      # (not the intermission's highlights of other games)
                    v = e.w(a)
                    if not log or log[-1][2] >> 12 != v >> 12 or (v & 0x7FF == 0 and log[-1][2] != v):
                        log.append((e.w(GSP), e.w(CLOCK), v))
                    here = any(e.b(rec(k) + 0x66) == who and e.w(rec(k) + 0x34) < 0x8000 for k in range(6 * t, 6 * t + 6))
                    gone |= not here
                    on += gone and here
                    if gone and here and len(seen) < 60:
                        seen.append((e.w(GSP), e.w(CLOCK), e.b(0xFFF7), e.b(0xC2EA) & 1))
                if fr % 7200 == 0:
                    lowload.breathe()
            r = dict(mode="rest", rom=Path(rom).stem, fight=i, team=t, who=who, frames=fr, end=e.w(GSP), gone=gone, checks_on_ice_after=on, seen=seen, words=[(g, c, f"{v:04X}") for g, c, v in log[:12]])
            with open(out, "a") as fh:
                fh.write(json.dumps(r) + "\n")
            print(r, flush=True)


def report(paths):
    R = [json.loads(l) for p in paths for l in open(p)]
    print("rate: hurt of falls; expected (Checking + 1) / range")
    for r in (r for r in R if r["mode"] == "rate"):
        h, n = r.get("hurt", 0), r.get("hurt", 0) + r.get("falls", 0)
        rg = (45 if r["arcade"] else 60) * {"half": 2, "quarter": 4}.get(r["rom"].split("_")[-1], 1)
        ex = 0 if r["rom"].endswith("never") else (r["checking"] + 1) / rg
        print(f"  {r['rom']:14s} {'Arcade' if r['arcade'] else 'On    '} Checking {r['checking']:2d}: {h:4d} of {n} = {100 * h / max(n, 1):5.1f}%  expected {100 * ex:5.1f}%  (+-{196 * (ex * (1 - ex) / max(n, 1)) ** .5:.1f})  no fall {r.get('none', 0)}")
    for rom in sorted({r["rom"] for r in R if r["mode"] == "same"}):
        q = [r for r in R if r["mode"] == "same" and r["rom"] == rom]
        print(f"  {rom}: {len(q)} fights, a fall {sum('loser' in r for r in q)}, hurt {sum(bool(r.get('hurt')) for r in q)}, play restarted {sum('restart' in r for r in q)}", end="")
        if "same_roll" in q[0]:
            s = [r for r in q if r["same_roll"]]
            print(f"; same winner, loser, fall and penalties as before {sum(r['same_fight'] for r in q)}; hurt or not the same {len(s)}, hurt on both {sum(bool(r.get('hurt')) for r in s)}; never hurt where the original spared him {all(not r.get('hurt') or r['same_roll'] for r in q)}; work RAM bytes different at the restart {dict(Counter(r['ram_differs'] for r in s))}", end="")
        print("; major words", dict(Counter(r["buf"][0] >> 8 for r in q if "buf" in r)))
    for r in (r for r in R if r["mode"] == "rest"):
        print("  rest", r["rom"], r["fight"], "to period", r["end"], "back on the ice", r["checks_on_ice_after"], r.get("seen", [])[:3], r["words"])


if __name__ == "__main__":
    lowload.gentle()
    a = sys.argv[1:]
    if a[0] == "pick":
        pick(a[1], a[2], int(a[3]) if len(a) > 3 else 8, int(a[4]) if len(a) > 4 else 1, 2 if "arcade" in a else 1)
    elif a[0] == "rate":
        rate(a[1], a[2], a[3:])
    elif a[0] == "play":
        play(a[1], a[2], a[3])
    elif a[0] == "same":
        same(a[1], a[2], a[3], a[4:])
    elif a[0] == "rest":
        rest(a[1], a[2], a[3:])
    else:
        report(a[1:])
