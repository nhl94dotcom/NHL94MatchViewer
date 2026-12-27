"""Checks of the SNES ROM bot (docs/ROM_BOT_PLAN.md step 8; builds by snes_rom_bot_build.py, with --trace for `play`).

play ROM OUT.jsonl GAME [idle|alone|goalie|idle_home|alone_home|goalie_home][_tie] [FRAMES]: a one-player game from power-on, the bot joining by itself; pad 1 idle, or (alone) its team left to the
  computer, or (goalie) taking its goalie whenever the bot has the puck; _home: the bot at home. Every decision is worked out again in Python from what the brain saw: buttons, the whole state after it, and the pad words the
  game was given. Late game frames counted (TV frames in which no game frame began while the clock runs).
  _tie: from a tie at the 3rd period's last seconds on, through a minute of overtime and a season shootout to the end; skaters on the ice in overtime, the shootout's
  score, and pictures beside OUT.
cpu ROM OUT.jsonl GAME [FRAMES]: the same game with nobody on a pad: the late frames without it.
log ROM OUT.json GAME cpu|idle|two|mash [FRAMES], then compare A.json B.json: two ROMs on the same presses, the game's memory every frame (the
  bot switched off against the original; one emulator a process).
report OUT.jsonl ..."""
import json
import random
import sys
from collections import Counter
from pathlib import Path

import lowload
import menu_shots as M
import snes_bot_run as R
import snes_rom_bot_twin as T
from paths import RUNS
from snes_60fps_cvc import CLOCK, CLOCKSTOP, PADSIDE, PFLAGS, PLAYERPAD, TEAMPADS, C1PLAYER, Mem, computer_only

GAMEFRAMES, KEY = 0x1D6D, 0x5242
FIGHTWON = 0x2C                                      # PenFighting, the winner's entry
LOW = 0x6000                                         # the low variables in BW-RAM


def begin(rom, n, second=False, team1=None):
    import snes_bot_vs
    e, m = snes_bot_vs.setup(str(rom), n, cpu=not second, team1=team1)
    return e, m


def word(m, a):
    return m.bw[a] | m.bw[a + 1] << 8


def alone(m):
    """Pad 1's team left to the computer, pad 2 as it is."""
    t = 0 if m.w(R.CONT1TEAM + 2) == 2 else 2        # the word index of the team that isn't the bot's: 0 home, 2 away
    m.setw(R.CONT1TEAM, 0)
    m.setw(PADSIDE, 0xFFFE)
    m.setw(C1PLAYER, 0xFFFF)
    m.setw(TEAMPADS + t, 0)
    for k in range(3 * t, 3 * t + 6):
        m.setw(PLAYERPAD + 2 * k, 0xFFFF)
        m.setw(PFLAGS + 2 * k, m.w(PFLAGS + 2 * k) & ~8)


def play(rom, out, n, mode="idle", frames=200000):
    lowload.gentle()
    tie, mode = mode.endswith("_tie"), mode.removesuffix("_tie")
    info = json.load(open(Path(rom).with_suffix(".json"))) if mode != "cpu" else None
    e, m = begin(rom, n, team1=2 if mode.endswith("_home") else None)
    fight, tally = [False, False], Counter()
    r, tot, wrong = dict(game=n, mode=mode, rom=Path(rom).stem), Counter(), []
    twin, late, was_g, still, clock, run = None, [], m.w(GAMEFRAMES), 0, -1, 0
    per = lambda base, t: sum(m.w(base + 4 * p + 2 * t) for p in range(3))
    if mode != "cpu":
        own, ad, tr = info["own"], info["addr"], info["trace"]
        assert tr, "a --trace build"
        count = word(m, own["rbCount"])
        tot["bot on"] = int(word(m, own["rbOn"]) == KEY)
        r["team"] = word(m, own["rbTeam"]) // 2
    kept, hands, was_pad = None, 0, None
    if tie:
        from snes_shootout_check import PLAYMODE, ROUND, SHOOTMODE, set_score
        ot, so, over = Counter(), [], 0
        e.run(600)
        for a, v in ((PLAYMODE, 0), (R.GSP, 2), (CLOCK, 8)):
            m.setw(a, v)
    for f in range(frames):
        if tie:
            g_ = m.w(R.GSP)
            on = m.w(SHOOTMODE) & 0xFF
            if g_ == 2 and not on and not so and m.w(CLOCK) < 9:
                set_score(m, 1, 1)
            elif g_ == 3 and not on and not so and m.w(CLOCK) > 60:
                ot["set"] = 1
                m.setw(CLOCK, 60)
            if g_ == 3 and not on and ot["set"] and m.w(CLOCKSTOP) == 0 and not m.w(R.SFLAGS) & 0x801:
                ot["on the ice " + "-".join(str(sum(0 < m.w(0x0F43 + 2 * k) < 0x8000 for k in range(6 * s, 6 * s + 6))) for s in (0, 1))] += 1
                if ot["frames"] == 200:
                    e.screenshot(Path(out).with_name(f"{Path(out).stem}_{n}_ot.png"))
                ot["frames"] += 1
            q = [on, m.w(ROUND) & 0xFF, m.w(0x178E), m.w(0x1790)] if on or so else None
            if q and (not so or so[-1] != q):
                so.append(q)
                e.screenshot(Path(out).with_name(f"{Path(out).stem}_{n}_so.png"))
            over = over + 1 if g_ >= 4 else 0
            if over > 300:
                break
        if mode == "cpu":
            if f % 60 == 0:
                computer_only(m)
        elif mode.startswith("alone") and f >= hands:
            alone(m)
        press = []
        if mode.startswith("goalie") and r["team"] in (0, 1):       # pad 1 takes its goalie (X) while the bot has the puck, and moves about
            c, them = m.w(0x0AD9), r["team"]
            if c < 24 and c // 12 == them:
                gk = next((k for k in range(6 - 6 * them, 12 - 6 * them) if m.w(0x0F43 + 2 * k) == 0), None)
                if gk is not None and not m.w(PFLAGS + 2 * gk) & 8:
                    press = ["X"] if f % 12 < 3 else []
                elif gk is not None:
                    tot["frames he plays the goalie"] += 1
                    press = [("LEFT", "RIGHT", "UP", "DOWN")[f // 20 * 7 % 4]]
        e.run(1, hold=press)
        g = m.w(GAMEFRAMES)
        now = [any(m.w(PFLAGS + 2 * k) & 0x400 for k in range(6 * s, 6 * s + 6)) for s in (0, 1)]
        if now[0] and now[1] and not (fight[0] and fight[1]):
            tally["fights"] += 1
            seen = set()
        fight = now
        if any(now):                                 # the winner's Fighting becomes Fighting * (FightFall)
            for i in range(0x20):
                q = m.w(0x15DE + 2 * i)
                if q & 0xFF == FIGHTWON and "won" not in seen:
                    seen.add("won")
                    tally["won by " + ("home" if (q >> 8 & 0x7F) < 6 else "away")] += 1
        if m.w(CLOCKSTOP) == 0 and m.w(CLOCK) and not m.w(R.SFLAGS) & 0x801:
            tot["live"] += 1
            if g == was_g:
                tot["late"] += 1
                run += 1
                tot["longest"] = max(tot["longest"], run)
            else:
                run = 0
        was_g = g
        if mode != "cpu":
            c = word(m, own["rbCount"])
            if c != count:
                tot["decisions"] += 1
                if (c - count) & 0xFFFF != 1:
                    tot["two in a frame"] += 1
                    twin = None
                count = c
                fresh = twin is None or word(m, ad["frame"]) == 1001          # a new game
                if fresh:
                    twin = T.new(r["team"], 1, word(m, ad["level"]))
                before = {v: getattr(twin, v) for v in info["state"]}
                tr = info["trace"] + 0x200 * (c - 1 & 1)
                for i, a in enumerate(("X", "Y", "POS", "FLAGS", "ATTR", "FACE", "SHP", "VX", "VY")):
                    q = getattr(twin, a)
                    for k in range(15):
                        q[k] = T.py65816.s16(word(m, tr + 0x20 * i + 2 * k))
                for i, a in enumerate(("PZ", "ots", "ps", "owner", "ticks")):
                    setattr(twin, a, T.py65816.s16(word(m, tr + 0x120 + 2 * i)))
                b = twin.step() & 0xFFFF
                got = word(m, own["rbOut"])
                state = {v: word(m, ad[v]) for v in info["state"]}
                if word(m, info["trace"] + 0x12A) != c or not fresh and state["frame"] != before["frame"] + 1 & 0xFFFF:       # caught in mid-decision (the next one begun)
                    tot["in mid-decision"] += 1
                    twin, late = None, []
                    continue
                if fresh:                            # its first decision under watch: the state taken over
                    tot["state taken over"] += 1
                    late = []
                else:
                    bad = [(v, before[v], getattr(twin, v), state[v]) for v in info["state"] if getattr(twin, v) & 0xFFFF != state[v]]
                    if b != got or bad:
                        tot["wrong"] += 1
                        if len(wrong) < 5:
                            wrong.append(dict(f=f, python=b, rom=got, bad=bad[:5], owner=twin.owner, me=twin.me, phase=twin.phase,
                                              before=before, block=bytes(m.bw[0xC000:0xC1D0]).hex(), arr={a: getattr(twin, a)[:15] for a in ("X", "Y", "POS", "FLAGS", "ATTR", "FACE", "SHP", "VX", "VY")},
                                              inp={a: getattr(twin, a) for a in ("PZ", "ots", "ps", "owner", "ticks", "my0", "level")}))
                    tot["phase " + str(twin.phase)] += 1
                    tot["a played goalie known"] += int(bool(state.get("played")))
                for v in info["state"]:
                    setattr(twin, v, T.py65816.s16(state[v]))
                late.append(got)
                d = (0, 0, 8, 4, 2)[word(m, ad["level"])]
                if len(late) > d + 1:
                    late.pop(0)
                if len(late) == d + 1:               # the pad's own bits
                    p, w = late[0], 0
                    for bit, to in ((1, 0x800), (2, 0x400), (4, 0x200), (8, 0x100), (16, 0x8000), (32, 0x80), (128, 0x40)):
                        w |= to if p & bit else 0
                    if w != word(m, own["rbPad"]):
                        if word(m, own["rbPad"]) == was_pad:    # counted, the pad not stored yet: a glimpse in between
                            tot["pad not stored yet"] += 1
                        else:
                            tot["pad wrong"] += 1
                    was_pad = w
                me = twin.me
                tot["has the puck"] += int(me >= 0 and twin.owner == me)
        if f % 60 == 0:
            kept = [per(R.GOALS_P, t) for t in (0, 1)], [per(R.SHOTS_P, t) for t in (0, 1)]
            q = m.w(CLOCK), m.w(R.GSP)
            still = 0 if q != clock else still + 1
            clock = q
            if still >= 25:                          # an intermission's screens
                if mode.startswith("alone"):         # a person's START
                    m.setw(R.CONT1TEAM, 3 - (m.w(R.CONT1TEAM + 2) or 2))
                    hands = f + 240
                e.run(4, hold=["START"])
                still = 0
        if m.w(CLOCK) > 300:
            m.setw(CLOCK, 300)
        if m.w(R.GSP) >= 3 and not tie:
            break
        if f % 4 == 0:
            lowload.breathe()
    r.update(options=dict(fights=word(m, 0xE708), lines=word(m, 0x34C6) if m.bw[0x34C6] else m.w(0x34C6), difficulty=word(m, 0xC1F0)), frames=f + 1, goals=kept[0], shots=kept[1], tot=dict(tot + tally), level=word(m, ad["level"]) if mode != "cpu" else None, wrong=wrong, done=m.w(R.GSP) >= 3)
    if tie:
        r.update(tie=True, overtime=dict(ot), shootout=so, end=[m.w(R.GSP), m.w(0x178E), m.w(0x1790)])
    with open(out, "a") as h:
        h.write(json.dumps(r) + "\n")
    print(json.dumps(dict(r, wrong=[{k: v for k, v in q.items() if k not in ("before", "block", "arr", "inp")} for q in wrong])), flush=True)


def log(rom, out, n, mode, frames=12000):
    """The game's memory, a checksum a frame."""
    import zlib
    lowload.gentle()
    e, m = begin(rom, n, second=mode == "two")
    rng, sums, h1, h2 = random.Random(n), [], [], []
    names = ["UP", "DOWN", "LEFT", "RIGHT", "A", "B", "X", "Y"]
    for f in range(frames):
        if mode == "cpu" and f % 60 == 0:
            computer_only(m)
        if mode in ("two", "mash") and f % 8 == 0:
            h1 = rng.sample(names, rng.randint(0, 3))
            h2 = rng.sample(names, rng.randint(0, 3)) if mode == "two" else []
        e.run(1, hold=h1, hold2=h2)
        sums.append([zlib.crc32(bytes(m.bw[a:a + 64])) for a in range(0x6100, 0x7F00, 64)])
        if f % 4 == 0:
            lowload.breathe()
    json.dump(dict(rom=Path(rom).stem, game=n, mode=mode, sums=sums, on=word(m, 0xC1D0) == KEY), open(out, "w"))


def compare(files):
    x, y = (json.load(open(f)) for f in files)
    bad = {}
    for i, (p, q) in enumerate(zip(x["sums"], y["sums"])):
        if p != q:
            bad[i] = [hex(0x100 + 64 * k) for k in range(len(p)) if p[k] != q[k]]
    lasting = [i for i in bad if all(set(bad.get(i + k, ())) & set(bad[i]) for k in range(1, 4))]           # not a glimpse in the middle of a frame's work
    print(x["mode"], x["game"], x["rom"], y["rom"], f"{len(x['sums'])} frames, {len(bad)} with a one-frame difference;",
          f"DIFFERENT from {lasting[0]}: {bad[lasting[0]][:8]}" if lasting else "otherwise the same;", "bot on:", x["on"], y["on"])


def report(files):
    by = {}
    for f in files:
        for l in open(f):
            q = json.loads(l)
            by.setdefault((q["rom"], q["mode"], q.get("level"), json.dumps(q.get("options", {}))), []).append(q)
    for k, v in sorted(by.items()):
        t = Counter()
        for q in v:
            t.update({a: b for a, b in q["tot"].items() if a != "longest"})
        print(k, len(v), "games", f"late {100 * t['late'] / max(1, t['live']):.2f}% of {t['live']}, longest {max(q['tot'].get('longest', 0) for q in v)}", "goals",
              [q["goals"] for q in v], {a: b for a, b in t.items() if a not in ("late", "live")}, "wrong", sum(len(q["wrong"]) for q in v))


if __name__ == "__main__":
    c, a = sys.argv[1], sys.argv[2:]
    if c == "play":
        play(a[0], a[1], int(a[2]), a[3] if len(a) > 3 else "idle", int(a[4]) if len(a) > 4 else 200000)
    elif c == "cpu":
        play(a[0], a[1], int(a[2]), "cpu", int(a[3]) if len(a) > 3 else 200000)
    elif c == "log":
        log(a[0], a[1], int(a[2]), a[3], int(a[4]) if len(a) > 4 else 12000)
    elif c == "compare":
        compare(a)
    else:
        report(a)
