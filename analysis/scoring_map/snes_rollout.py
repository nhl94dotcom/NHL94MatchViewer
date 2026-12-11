"""One decision changed, the same moment played out (2026-12-11, the user: both bots at a wall). Whole paired games
tell a change of 0.5 goals a game from none in 124 games (2.5 hours), and most real changes are smaller; and they say
nothing of which decisions cost the goals. Here the SNES bot plays a game against the computer (snes_bot_run's setup),
and at each decision moment of a kind the emulator's state and the bot are kept in memory (no files), and each OPTION
(bot attributes changed from there on) is played out WINDOW frames under SEEDS random seeds, the game's seed words set
anew each time so the options meet the same luck in pairs; then the game goes on from the kept state as it was.
Per play-out: goals and shots for and against in the window, the bot's side. The differences between options at the
same moment and seed are the decision's worth, in goals, with nothing else varying.

Kinds: goalie (our goalie gets the puck: base | the pass forced to each teammate by position, with a "moment" row of
where each stood), ownzone (the bot's skater gets the puck in our
zone: base | safe skater passes), defend (their carrier comes into our zone: base | HOME).
Kind "act" takes the bot's own presses instead: each new B (pass) or A (shot) press by its skater with the puck is a
moment, caught before the frame runs: base (the press made) | keep (that button swallowed for VETO frames, the bot
otherwise as it is). Rows are named by the press and where: pass_def / pass_neu / pass_att, shot_<the bot's phase>;
each also has the counts after SHORT frames (gf2 ...). A press that loses goals against its own absence is one to drop.

python snes_rollout.py play OUT.jsonl FIRST GAMES [KIND,KIND...] [MINUTES]     python snes_rollout.py report OUT.jsonl ...
python snes_rollout.py targets OUT.jsonl ...     (the goalie's pass to each teammate less the bot's own, by where he stood)"""
import copy
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

WINDOW, SEEDS = 600, 2
SHORT = 240                           # the act kinds' near counts
VETO = {"B": 48, "A": 24}             # frames a swallowed button stays swallowed
KINDS = {"goalie": {"base": {}, "to1": {"goalie_to": 1}, "to2": {"goalie_to": 2}, "to3": {"goalie_to": 3},
                    "to4": {"goalie_to": 4}, "to5": {"goalie_to": 5}},
         "ownzone": {"base": {}, "safe": {"safe": "skater"}},
         "defend": {"base": {}, "home": {"home": True}}}


def features(b, P, me):
    """Each teammate by position, as the goalie sees him: length, up the ice, room, lane, the game's pick for that d-pad."""
    import math
    from bot import dir_to
    m, out = P[me], {}
    up = -1 if m["y"] > 0 else 1
    for k in b.mine:
        if k == me or P[k]["pos"] in (0, 0xFF):
            continue
        q = P[k]
        dx, dy = q["x"] - m["x"], q["y"] - m["y"]
        L2 = dx * dx + dy * dy or 1
        room, lane = 999.0, 999.0
        for o in b.theirs:
            a = P[o]
            if a["pos"] in (0, 0xFF):
                continue
            room = min(room, math.hypot(a["x"] - q["x"], a["y"] - q["y"]))
            u = max(0.0, min(1.0, ((a["x"] - m["x"]) * dx + (a["y"] - m["y"]) * dy) / L2))
            lane = min(lane, math.hypot(a["x"] - (m["x"] + u * dx), a["y"] - (m["y"] + u * dy)))
        out[q["pos"]] = dict(L=round(L2 ** 0.5), up=round(up * dy), x=round(q["x"]), room=round(room), lane=round(lane),
                             pick=b.receiver(P, me, dir_to(dx, dy)) == k, vup=round(up * q["vy"], 2))
    return out


def play(out, first, games, kinds, minutes=1e9):
    import time
    import lowload
    t_end = time.time() + 60 * minutes
    import snes_bot_run as R
    lowload.gentle()
    for n in range(first, first + games):
        e, m, _ = R.setup(str(R.SNES_ROM), n)
        team = 0 if m.w(R.CONT1TEAM) != 2 else 1
        b = R.SnesBot(team, R.VERSION)
        per = lambda base, t: sum(m.w(base + 4 * p + 2 * t) for p in range(3))
        counts = lambda: (per(R.GOALS_P, team), per(R.GOALS_P, 1 - team), per(R.SHOTS_P, team), per(R.SHOTS_P, 1 - team))

        st = {"still": 0, "last": None, "n": 0}

        def playing():
            return not m.w(R.SFLAGS) & 0x0801 and (m.w(R.CLOCKSTOP) == 0 or m.w(R.SFLAGS) & 0x0100)

        def run(bot, frames, first=None, veto=None):
            for i in range(frames):
                if m.w(R.GSP) >= 3:
                    return False
                c = m.w(R.CLOCK)
                hold = first if first is not None and i == 0 else (bot.step(m) if playing() else [])
                if veto and i < VETO[veto]:
                    hold = [x for x in hold if x != veto]
                e.run(1, hold=hold)
                if m.w(R.CLOCK) > 300:
                    m.setw(R.CLOCK, 300)
                st["still"] = st["still"] + 1 if c == st["last"] else 0
                st["last"] = c
                if st["still"] >= 900:
                    e.run(4, hold=["START"])
                    st["still"] = 0
                st["n"] += 1
                if st["n"] % 200 == 0:
                    lowload.breathe()
            return True

        armed = {k: True for k in kinds}
        frame, rows = 0, 0
        with open(out, "a") as f:
            while frame < 200000 and time.time() < t_end:
                hold = b.step(m) if playing() else []
                if "act" in kinds and hold:
                    P, owner = getattr(b, "_P", None), getattr(b, "_owner", None)
                    me = None if P is None else next((k for k in b.mine if P[k]["flags"] & 8), None)
                    btn = next((x for x in ("B", "A") if x in hold and b.held.get(x) == 1), None)
                    if btn and me is not None and owner == me and P[me]["pos"] != 0 and not m.w(R.CLOCKSTOP):
                        g = next((k for k in b.mine if P[k]["pos"] == 0), None)
                        y = (1 if g is not None and P[g]["y"] > 0 else -1) * P[me]["y"]
                        kind = ("pass_" + ("def" if y > 89 else "att" if y < -89 else "neu")) if btn == "B" else "shot_" + str(b.phase)
                        raw, c0 = e.serialize(), counts()
                        for j in range(SEEDS):
                            for name in ("base", "keep"):
                                e.unserialize(raw)
                                bot = copy.deepcopy(b)
                                m.setw(R.SEED, (0x51D3 * (j + 1) + 0x0101 * frame) & 0xFFFF or 1)
                                m.setw(R.SEED + 2, (0x2F4B * (j + 3) + 0x0033 * n) & 0xFFFF or 1)
                                run(bot, SHORT, first=hold, veto=btn if name == "keep" else None)
                                d2 = [x - y_ for x, y_ in zip(counts(), c0)]
                                run(bot, WINDOW - SHORT)
                                d = [x - y_ for x, y_ in zip(counts(), c0)]
                                f.write(json.dumps(dict(game=n, f=frame, kind=kind, opt=name, seed=j,
                                                        ok=all(0 <= x <= 20 for x in d), gf=d[0], ga=d[1], sf=d[2], sa=d[3],
                                                        gf2=d2[0], ga2=d2[1], sf2=d2[2], sa2=d2[3], y=round(y))) + "\n")
                                rows += 1
                        e.unserialize(raw)
                        f.flush()
                if not run(b, 1, first=hold):
                    break
                frame += 1
                P, owner = getattr(b, "_P", None), getattr(b, "_owner", None)
                if P is None or m.w(R.CLOCKSTOP) or m.w(R.SFLAGS) & 0x0801:
                    continue
                mine = b.mine
                me = next((k for k in mine if P[k]["flags"] & 8), None)
                g = next((k for k in mine if P[k]["pos"] == 0), None)
                ours = 1 if g is not None and P[g]["y"] > 0 else -1
                now = {"goalie": owner is not None and owner == me and P[owner]["pos"] == 0,
                       "ownzone": owner is not None and owner == me and P[owner]["pos"] != 0 and ours * P[owner]["y"] > 89,
                       "defend": owner is not None and owner not in mine and P[owner]["pos"] != 0 and ours * P[owner]["y"] > 89}
                for kind in [k for k in kinds if k in now]:
                    if not now[kind]:
                        armed[kind] = True
                        continue
                    if not armed[kind]:
                        continue
                    armed[kind] = False
                    raw, b0, c0 = e.serialize(), copy.deepcopy(b), counts()
                    if kind == "goalie":
                        lm = b.lane_mate(P, me)
                        f.write(json.dumps(dict(game=n, f=frame, kind="goalie", opt="moment", feat=features(b, P, me),
                                                lane_mate=None if lm is None else P[lm]["pos"])) + "\n")
                    for j in range(SEEDS):
                        for name, attrs in KINDS[kind].items():
                            e.unserialize(raw)
                            bot = copy.deepcopy(b0)
                            for a, v in attrs.items():
                                setattr(bot, a, v)
                            m.setw(R.SEED, (0x51D3 * (j + 1) + 0x0101 * frame) & 0xFFFF or 1)
                            m.setw(R.SEED + 2, (0x2F4B * (j + 3) + 0x0033 * n) & 0xFFFF or 1)
                            run(bot, WINDOW)
                            c1 = counts()
                            d = [x - y for x, y in zip(c1, c0)]
                            ok = all(0 <= x <= 20 for x in d)
                            f.write(json.dumps(dict(game=n, f=frame, kind=kind, opt=name, seed=j, ok=ok, gf=d[0], ga=d[1],
                                                    sf=d[2], sa=d[3])) + "\n")
                            rows += 1
                    e.unserialize(raw)
                    b = copy.deepcopy(b0)
                    f.flush()
        print(json.dumps(dict(game=n, frames=frame, rows=rows)), flush=True)
        if time.time() >= t_end:
            break


def report(files):
    rows = [json.loads(l) for fn in files for l in open(fn)]
    by = defaultdict(dict)
    for r in rows:
        if r.get("ok"):
            by[(r["kind"], r["game"], r["f"], r["seed"])][r["opt"]] = r
    import statistics as S
    seen = defaultdict(set)
    for (kind, _, _, _), v in by.items():
        seen[kind] |= set(v)
    for kind in sorted(seen):
      for alt in sorted(o for o in seen[kind] if o not in ("base", "moment")):
          pairs = [(v["base"], v[alt], k) for k, v in by.items() if k[0] == kind and "base" in v and alt in v]
          if not pairs:
              continue
          moments = len({(k[1], k[2]) for _, _, k in pairs})
          games = len({k[1] for _, _, k in pairs})
          print(f"{kind}: {moments} moments in {games} games ({moments / games:.1f} a game), {len(pairs)} paired play-outs of {WINDOW} frames; '{alt}' less base")
          for label, fn in (("goals for", lambda r: r["gf"]), ("goals against", lambda r: r["ga"]), ("net goals", lambda r: r["gf"] - r["ga"]),
                            ("shots for", lambda r: r["sf"]), ("shots against", lambda r: r["sa"]),
                            ("net shots", lambda r: r["sf"] - r["sa"]),
                            ("net goals, near", lambda r: r.get("gf2", 0) - r.get("ga2", 0)),
                            ("net shots, near", lambda r: r.get("sf2", 0) - r.get("sa2", 0))):
              if "near" in label and "gf2" not in pairs[0][0]:
                  continue
              # per moment: the mean over its seeds (moments are the independent units)
              pm = defaultdict(list)
              for a, c, k in pairs:
                  pm[(k[1], k[2])].append(fn(c) - fn(a))
              d = [S.mean(v) for v in pm.values()]
              mean, se = S.mean(d), (S.stdev(d) / len(d) ** 0.5 if len(d) > 1 else 0.0)
              base = S.mean(fn(a) for a, _, _ in pairs)
              print(f"   {label:16s} base {base:6.3f} a moment; difference {mean:+.4f} +- {se:.4f} a moment = {mean * moments / games:+.3f} +- {se * moments / games:.3f} a game")


def targets(paths):
    """The goalie's pass forced to each teammate, less the bot's own choice at the same moment and seeds, by his features."""
    import statistics as S
    mom, res = {}, defaultdict(dict)
    for p in paths:
        for line in open(p):
            r = json.loads(line)
            if r["kind"] != "goalie":
                continue
            k = (r["game"], r["f"])
            if r["opt"] == "moment":
                mom[k] = r
            elif r.get("ok", True):
                res[k][(r["opt"], r["seed"])] = r
    D = []
    for k, m in mom.items():
        for pos, ft in m["feat"].items():
            prs = [(res[k][("to" + pos, s)], res[k][("base", s)]) for s in range(SEEDS)
                   if ("to" + pos, s) in res[k] and ("base", s) in res[k]]
            if prs:
                D.append(dict(ft, pos=pos, own=str(m.get("lane_mate")) == pos,
                              **{q: S.mean(a[q] - b[q] for a, b in prs) for q in ("gf", "ga", "sf", "sa")}))
    print(f"{len(mom)} goalie moments, {len(D)} teammates passed to; each line: that pass less the bot's own, a moment")

    def cut(x, edges):
        return next((f"{i} <{c}" for i, c in enumerate(edges) if x < c), f"{len(edges)} >={edges[-1]}")

    def show(name, key):
        g = defaultdict(list)
        for d in D:
            g[key(d)].append(d)
        print(name)
        for b in sorted(g, key=str):
            v = g[b]
            out = []
            for fn in (lambda d: d["gf"] - d["ga"], lambda d: d["sf"] - d["sa"]):
                x = [fn(d) for d in v]
                out.append(f"{S.mean(x):+.3f} +- {S.stdev(x) / len(x) ** 0.5 if len(x) > 1 else 0:.3f}")
            print(f"  {str(b):>10} {len(v):5d}   net goals {out[0]}   net shots {out[1]}")

    show("position", lambda d: d["pos"])
    show("length", lambda d: cut(d["L"], [80, 120, 160, 220]))
    show("up the ice", lambda d: cut(d["up"], [20, 60, 100, 150]))
    show("room (nearest opponent)", lambda d: cut(d["room"], [25, 40, 60, 90]))
    show("lane (nearest opponent to the pass's line)", lambda d: cut(d["lane"], [10, 20, 35, 60]))
    show("the game's pick for that d-pad", lambda d: d["pick"])
    show("the bot's own choice", lambda d: d["own"])


if __name__ == "__main__":
    if sys.argv[1] == "play":
        kinds = sys.argv[5].split(",") if len(sys.argv) > 5 else ["goalie", "defend"]
        play(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), kinds, float(sys.argv[6]) if len(sys.argv) > 6 else 1e9)
    elif sys.argv[1] == "targets":
        targets(sys.argv[2:])
    else:
        report(sys.argv[2:])
