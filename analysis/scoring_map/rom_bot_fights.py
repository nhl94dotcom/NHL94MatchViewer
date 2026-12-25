"""The ROM bot in fights (docs/ROM_BOT_PLAN.md; patched ROMs with fighting, test copies by rom_bot_patch.py probe).

python rom_bot_fights.py ROM OUT.json GAME [FIGHTS] [14]     whole games, the bot on pad 2; fights are brought on by holding every skater's fighting rating
  (+$74) at 14, and the two fighters get their own ratings back as the fight starts (14: both stay at 14). From each fight's start, kept in memory, it is
  fought again against each kind of pad 1: idle; computer (no pad on him); taps (C 6 a second, steps in); mash (C as fast as the bot); charge (C held
  40 frames, let go 8, steps in); person (B or C by chance, 3 to 7 a second, steps in and out). Hits, the winner, and whether play goes on afterwards.
python rom_bot_fights.py report OUT.json ..."""
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

import lowload
import rom_bot_check as C

R = lambda k: C.OBJ + 0x80 * k
STANDING = 0x1C0C                                   # the winner's animation when the other falls (chaos's fighting)
KINDS = ("idle", "computer", "taps", "mash", "charge", "person")


def fighting(e):
    return [k for k in range(12) if e.b(R(k) + 0x63) & 1]


def pad1(kind, n, dx, r, st):
    step = ["RIGHT" if dx > 0 else "LEFT"] if abs(dx) > 22 else []
    if kind == "taps":
        return step + (["C"] if n % 10 < 4 else [])
    if kind == "mash":
        return step + (["C"] if n % 4 < 2 else [])
    if kind == "charge":
        return step + (["C"] if n % 48 < 40 else [])
    if kind == "person":
        if n >= st.get("next", 0):
            st.update(next=n + r.randint(8, 20), down=n + r.randint(3, 6), b=r.choice("BCC"), back=r.random() < .12)
        d = (["LEFT" if dx > 0 else "RIGHT"] if st["back"] else step)
        return d + ([st["b"]] if n < st["down"] else [])
    return []


def fight(e, state, on, kind, own, seed):
    e.unserialize(state)
    him, bot = on
    r, st, hits, last, win = random.Random(seed), {}, [0, 0], None, None
    for n in range(4000):
        if n < 8 and own:                            # their own ratings before the strength is set from them
            for k in on:
                e.setb(R(k) + 0x74, own[k])
        if kind == "computer":
            e.setb(R(him) + 0x62, e.b(R(him) + 0x62) & ~8)
        e.run(1, hold=pad1(kind, n, e.sw(R(bot)) - e.sw(R(him)), r, st))
        v = [e.sw(R(k) + 0x44) for k in (bot, him)]
        if n == 6:
            st["strength"] = v
        if n > 6 and last and max(v + last) <= 20 and win is None:
            for z in (0, 1):
                if last[z] > v[z] >= 0:              # both go below 0 at the last one
                    hits[1 - z] += last[z] - v[z]
            if min(v) < 0:
                up = [e.w(R(k) + 0x58) == STANDING for k in (bot, him)]
                win = "bot" if up == [True, False] else "pad 1" if up == [False, True] else f"unclear {up}"
        last = v
        if not fighting(e):
            break
    clock, br, k = e.w(0xC468), C.Breaks(e), 0
    while k < 6000 and e.w(0xC468) == clock:
        e.run(1, hold=br.hold())
        k += 1
    return dict(kind=kind, on=on, strength=st.get("strength"), hits=hits, win=win or "time ran out", frames=n, again=k if k < 6000 else None, bot=e.b(C.RB))


def play(rom, out, game, fights=3, at14=False):
    lowload.gentle()
    out = Path(out)
    e, _ = C.begin(rom, game, out.parent / "setup" / out.stem, 1)
    br, own, rows, f, n = C.Breaks(e), {}, [], 0, 0
    while n < fights and f < 40000 and e.w(0xC466) < 3:
        for k in range(12):
            who, v = (k // 6, e.b(R(k) + 0x66)), e.b(R(k) + 0x74)
            if v != 14:
                own[who] = v
            e.setb(R(k) + 0x74, 14)
        e.run(1, hold=br.hold())
        f += 1
        on = fighting(e)
        if len(on) >= 2:
            on = [min(on), max(on)]
            if on[0] < 6 <= on[1] and e.sw(C.RB + 6) == on[1]:
                real = {k: own.get((k // 6, e.b(R(k) + 0x66)), 14) for k in on}
                s = e.serialize()
                for kind in KINDS:
                    rows.append(dict(game=game, fight=n, real=[real[on[1]], real[on[0]]], **fight(e, s, on, kind, None if at14 else real, 100 * game + n)))
                    lowload.breathe()
                n += 1
            else:
                while fighting(e) and f < 40000:
                    e.run(1, hold=br.hold())
                    f += 1
        if f % 600 == 0:
            lowload.breathe()
    out.write_text(json.dumps(rows))
    print(out.stem, "fights", n, "frames", f, flush=True)


def report(files):
    by = defaultdict(list)
    for x in files:
        for r in json.loads(Path(x).read_text()):
            by[r["kind"]].append(r)
    for kind in KINDS:
        q = by[kind]
        if q:
            print(f"{kind:9s} {len(q)} fights: {dict(Counter(r['win'] for r in q))}; hits {sum(r['hits'][0] for r in q)} - {sum(r['hits'][1] for r in q)}; "
                  f"longest {max(r['frames'] for r in q)}; play again in all {all(r['again'] is not None and r['bot'] for r in q)}")
    q = by["idle"]
    print("strengths (the bot's, his):", [tuple(r["strength"] or ()) for r in q][:24], "ratings", [tuple(r["real"]) for r in q][:24])


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "report":
        report(a[1:])
    else:
        play(a[0], a[1], int(a[2]), int(a[3]) if len(a) > 3 else 3, len(a) > 4)
