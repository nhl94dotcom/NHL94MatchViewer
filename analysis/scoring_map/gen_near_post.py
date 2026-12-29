"""The Genesis ROM bot's goalie against a puck shot straight in just inside a post (2026-12-28: how a top player beat him, by passes at the net from
60 to 120 out with no wind-up). The bot's twin plays itself on the unchanged game; at moments with a carrier 55-115 out coming in, his goalie taken, the
same moment is played out against every version of the goalie, on the same dice (states in memory only):
  pass    B straight at the net. The carrier and puck are set over sideways (at most 30) so that it crosses 12 to 19 off the middle, either side
  wrist   a wrist shot at the side of the net he is on
  own     the bot's own attack, 200 frames: deeper must not cost more there than it saves

python gen_near_post.py play OUT.jsonl GAME MINUTES NAME=CONSTANT=VALUE,... ...     (rom_bot_brain.py's constants; NAME= alone: as it is, first)
python gen_near_post.py report OUT.jsonl ...
python gen_near_post.py replay GAMES_FOLDER OUT.jsonl TEAM PART/PARTS NAME=...     people's shots at the bot's goalie, from match files: the shooter and
        the puck put along the recorded way for 120 frames, everybody else sent off, each version of the goalie starting where he stood, not yet in the bot's hands; then the
        recorded puck let go (a goalie on a pad does nothing of his own, so a shot is only a moving puck to him), 4 times, up to 3 off sideways
python gen_near_post.py replayed OUT.jsonl ...

The runs of 2026-12-28 had more settings than rom_bot_brain.py has now: GK_OUT and GK_X stayed (150, 1); how deep he stands, a lead in front of the net
and a shade to the puck's side (GK_FAR, GK_DEEP, GK_FLEAD, GK_NEAR) didn't help and are gone. The results: STUDY_NOTES "The Genesis ROM bot's near post"."""
import copy
import json
import random
import sys
import time
from pathlib import Path

import bot_run as R
import lowload
import rom_bot_brain as W
from emu import Emu
from gen_attack_chances import load
from paths import WORK

GOALS, PUCK, ACTS, DICE, LEAD = (0xC6DA, 0xCA3E), 0xB04A + 14 * 128, ("pass", "wrist", "own"), (1, 2), 120
BRAIN = Path(__file__).with_name("rom_bot_brain.py")


def play(path, game, minutes, *versions):
    lowload.gentle()
    end, t = time.time() + 60 * minutes, game % 2          # t: the attacker
    e = Emu(R.RETAIL)
    e.unserialize((WORK / f"bot_start_{game // 2 % 16:02d}.state").read_bytes())
    e.setl(0xD066, 0x9E3779B1 * (game + 1) & 0xFFFFFFFF | 1)
    att, dfd, mods = W.RomBot(t), W.RomBot(1 - t), {}
    for v in versions:
        name, _, z = v.partition("=")
        mods[name] = M = load(BRAIN, "near_" + name)
        for k, x in (q.split("=") for q in filter(None, z.split(","))):
            assert hasattr(M, k), k
            setattr(M, k, int(x))

    def frame(a, d, force=None):
        e.setw(0xC328 + 2 * t, 1 + t)
        e.setw(0xC328 + 2 * (1 - t), 2 - t)
        pads = [[], []]
        pads[t], pads[1 - t] = a.step(e), d.step(e)
        if force is not None:
            pads[t] = force
        e.run(1, hold=pads[0], hold2=pads[1])

    def names(p):
        return [k for v, k in W.RomBot.NAMES if p & v]
    f = held = still = 0
    last, loops = -99, None
    with open(path, "a") as out:
        while time.time() < end:
            frame(att, dfd)
            f += 1
            if e.w(0xC468) < 60:
                e.setw(0xC468, 280)
            if f % 60 == 0:
                q = (e.w(0xC468), e.sw(PUCK), e.sw(PUCK + 20))
                still = still + 1 if q == loops else 0
                loops = q
                if still >= 10:                            # a page waits for a button
                    e.run(4, hold=["START"])
                    still = 0
            if f % 4 == 0:
                lowload.breathe()
            b, d = att.brain, dfd.brain
            k = getattr(d, "me", -1)
            held = held + 1 if k >= 0 and hasattr(d, "sk") and d.sk[k].pos == 0 else 0
            if e.b(0xFFF7) or e.w(0xC2EA) & 0x0D0D or f - last < 60 or held < 6 or getattr(b, "me", -1) < 0 or b.owner != b.me or b.ps or not hasattr(b, "out") \
                    or not 55 <= b.out <= 115 or abs(b.ax) > 50 or b.near < 14 or b.vya < 0:
                continue
            last, st, g = f, e.serialize(), [e.w(a) for a in GOALS]
            want = random.Random(f"{game}/{f}").choice((-1, 1)) * random.Random(f"{game}/{f}/x").randint(12, 19)
            shift = want - (b.m.x + W.div(b.m.vx * (b.out - 10), 1200))
            row = dict(game=game, f=f, x=b.m.x, out=b.out, near=b.near, want=want, shift=shift, res={})
            side, up = 1 if b.m.x > 0 else -1, W.UP if b.s > 0 else W.DOWN
            for act in ACTS:
                if act == "pass" and abs(shift) > 30:
                    continue
                for n, M in mods.items():
                    for sd in DICE:
                        e.unserialize(st)
                        e.setl(0xD066, random.Random(f"{game}/{f}/{sd}").getrandbits(32) | 1)
                        if act == "pass":
                            for a in (0xB04A + 128 * b.me, PUCK, PUCK + 128):
                                for o in (0, 0x1C):
                                    e.setw(a + o, e.sw(a + o) + shift)
                        a2, d2 = copy.deepcopy(att), M.RomBot(1 - t)
                        d2.brain = M.Brain(1 - t, 1)
                        d2.brain.events = []
                        d2.brain.__dict__.update({q: v for q, v in vars(d).items() if isinstance(v, int)})
                        cross = None
                        for i in range(200 if act == "own" else 75):
                            force = None
                            if act == "pass" and i < 60:
                                force = names(up | (W.B if i < 4 else 0))
                            if act == "wrist" and i < 60:
                                force = names((W.RIGHT if side > 0 else W.LEFT) | (W.C if i < 8 else 0))
                            frame(a2, d2, force)
                            if cross is None and b.s * e.sw(PUCK + 20) >= 246:
                                cross = [e.sw(PUCK), e.sw(0xB04A + 128 * k), W.NET - b.s * e.sw(0xB04A + 128 * k + 20), i]
                            if [e.w(a) for a in GOALS] != g:
                                break
                        row["res"].setdefault(f"{act} {n}", []).append([e.w(GOALS[t]) - g[t], cross])
                        lowload.breathe()
            out.write(json.dumps(row) + "\n")
            out.flush()
            e.unserialize(st)


def shots(folder, team):
    """TEAM's shots at a goalie the other side's controller had: by sample at 60 a second, the shooter and puck before, the puck as it leaves, the goalie."""
    out = []
    for fn in sorted(Path(folder, "matches").glob("*.js")):
        if fn.name.startswith("season"):
            continue
        s = fn.read_text(encoding="utf8")
        m = json.loads(s[s.index("{", s.index("=")):s.rindex("}") + 1])
        us, t = m["abbr"].index(team), m["t"]
        P, Q, V = m["pos"], m["puck"], m["puckV"]
        for x in m["shotList"]:
            if x["team"] != us or x["gctl"] != "human" or x["kind"] not in ("shot", "one-timer", "pass shot"):
                continue
            f = x["f"]
            k = next((k for k in (range(6) if us else range(6, 12)) if str(m["role"][12 * f + k]) == "0"), None)
            go = next((q for q in range(max(0, f - 3), min(f + 8, len(t))) if m["owner"][q] not in range(12) and abs(V[2 * q + 1]) + abs(V[2 * q]) > 60), None)      # (in hundreds)
            if k is None or go is None or go < LEAD + 40:
                continue
            sn = 1 if x["y"] > 0 else -1                   # turned round so that every net is the top one
            way = []
            for i in range(LEAD, -1, -1):
                at = t[go] - i * 1000 / 60
                q = next(q for q in range(go, go - LEAD - 41, -1) if t[q] <= at or q == 0)
                o = m["owner"][q]
                o = o if o in range(12) else None
                way.append([sn * Q[3 * q], sn * Q[3 * q + 1], sn * P[24 * q + 2 * k], sn * P[24 * q + 2 * k + 1], int(o is not None)])
            dz = (Q[3 * go + 5] - Q[3 * go + 2]) * 4096 / max(1, round((t[go + 1] - t[go]) * 60 / 1000)) if go + 1 < len(t) else 0
            raw = way                                      # (sampled on our own clock: smoothed over 7 frames)
            way = [[sum(raw[j][c] for j in range(max(0, i - w), min(LEAD, i + w) + 1)) / (min(LEAD, i + w) - max(0, i - w) + 1) for c in range(4)] + raw[i][4:]
                   for i in range(LEAD + 1) for w in [min(3, i, LEAD - i)]]
            cut = max([0] + [i + 1 for i in range(LEAD) if any(abs(way[i + 1][c] - way[i][c]) > 12 for c in (0, 1))])
            if cut > LEAD - 30:
                continue                                   # a face-off or a cut just before
            way[:cut] = [way[cut]] * cut                   # one earlier on: they wait where it goes on
            out.append(dict(game=fn.stem, kind=x["kind"], res=x["result"], way=way, z=Q[3 * go + 2], v=[100 * sn * V[2 * go], 100 * sn * V[2 * go + 1], dz], out=264 - way[-1][1]))
    return out


def replay(folder, path, team, part, *versions):
    lowload.gentle()
    i, n = map(int, part.split("/"))
    todo = [x for x in shots(folder, team) if x["kind"] == "pass shot"][i::n]     # (shots and one-timers don't come out as they did: too few goals)
    e = Emu(R.RETAIL)
    e.unserialize((WORK / "bot_start_00.state").read_bytes())
    att, dfd = W.RomBot(0), W.RomBot(1)
    rec = lambda k: 0xB04A + 128 * k

    def frame(a, d, idle=False):
        e.setw(0xC328, 1)
        e.setw(0xC32A, 2)
        p, q = a.step(e) if a else [], d.step(e)
        e.run(1, hold=[] if idle else p, hold2=q)
    for f in range(40000):                                 # any moment with a carrier coming, the goalie not taken
        frame(att, dfd)
        d, b = dfd.brain, att.brain
        if not e.b(0xFFF7) and not e.w(0xC2EA) & 0x0D0D and getattr(d, "me", -1) >= 0 and hasattr(d, "sk") and d.sk[d.me].pos not in (0, 255) and getattr(b, "me", -1) >= 0 and b.owner == b.me and b.s > 0 and b.out > 200:
            break
    else:
        raise SystemExit("no moment found")
    gk, c, st = next(k for k in d.mine if d.sk[k].pos == 0), b.me, e.serialize()
    mods = {}
    for v in versions:
        name, _, z = v.partition("=")
        mods[name] = M = load(BRAIN, "near_" + name)
        for k, x in (q.split("=") for q in filter(None, z.split(","))):
            assert hasattr(M, k), k
            setattr(M, k, int(x))

    def put(k, x, y, vx=0, vy=0):
        for o in (0, 0x1C):
            e.setl(rec(k) + o, int(x * 65536) & 0xFFFFFFFF)
        for o in (0x14, 0x20):
            e.setl(rec(k) + o, int(y * 65536) & 0xFFFFFFFF)
        e.setw(rec(k) + 0x28, max(-32000, min(32000, int(vx))))
        e.setw(rec(k) + 0x2A, max(-32000, min(32000, int(vy))))

    def rest(but):
        for k in range(12):
            if k not in but:
                put(k, -100 + 18 * k, -150)
    with open(path, "a") as out:
        for s in todo:
            res, way = {}, s["way"]
            for name, M in mods.items():
                for j, off in enumerate((-3, -1, 1, 3)):
                    e.unserialize(st)
                    e.setl(0xD066, 0x1234567 * (j + 3) & 0xFFFFFFFF | 1)
                    d = M.RomBot(1)
                    d.brain = M.Brain(1, 1)
                    d.brain.events = []
                    d.brain.__dict__.update({q: v for q, v in vars(dfd.brain).items() if isinstance(v, int)})
                    v0 = [(way[6][o] - way[0][o]) / 6 * 4096 for o in (2, 3)]
                    put(gk, way[0][2], way[0][3], *v0)
                    mes = []
                    for q in range(LEAD + 1):
                        a, w = way[max(0, q - 1)], way[q]
                        v = (w[0] - a[0]) * 4096, (w[1] - a[1]) * 4096
                        if w[4]:
                            put(c, w[0], w[1] - 8, *v)
                            rest((c, gk))
                        else:
                            rest((gk,))
                        put(14, w[0], w[1], *v)
                        e.setb(PUCK + 0x60, 0 if w[4] else 0xFF)
                        e.setb(PUCK + 0x61, c)
                        if q < LEAD:
                            frame(None, d, True)
                            mes.append(getattr(d.brain, "me", -1))
                    had = sum(x == gk for x in mes)
                    stood = [e.sw(rec(gk)), 264 - e.sw(rec(gk) + 20), had]
                    put(c, 100, -150)
                    put(14, way[-1][0] + off, way[-1][1], *s["v"][:2])
                    e.setw(PUCK + 0x18, int(s["z"]))
                    e.setw(PUCK + 0x2C, max(-32000, min(32000, int(s["v"][2]))))
                    e.setb(PUCK + 0x60, 0xFF)
                    e.setb(PUCK + 0x61, c)
                    e.setw(PUCK + 0x5E, 0)
                    g, cross = [e.w(a) for a in GOALS], None
                    for q in range(60):
                        rest((gk,))
                        frame(None, d, True)
                        if cross is None and e.sw(PUCK + 20) >= 246:
                            cross = [e.sw(PUCK), e.sw(rec(gk)), 264 - e.sw(rec(gk) + 20), q]
                        if [e.w(a) for a in GOALS] != g or e.sw(PUCK + 0x2A) < -500:
                            break
                    res.setdefault(name, []).append([e.w(GOALS[0]) - g[0], cross, stood])
                lowload.breathe()
            out.write(json.dumps(dict(s, way=None, at=way[-1], res_=s["res"], res=res)) + "\n")
            out.flush()


def replayed(files):
    rows = [json.loads(x) for p in files for x in open(p)]
    names = list(rows[0]["res"])
    for kind in ("pass shot", "one-timer", "shot", "all"):
        for far in ("under 50", "50 and over"):
            q = [r for r in rows if kind in (r["kind"], "all") and (r["out"] < 50) == (far == "under 50")]
            if not q:
                continue
            print(f"{kind}, {far} out: {len(q)}, really {sum(r['res_'] == 'goal' for r in q)} goals" if "res_" in q[0] else f"{kind}, {far} out: {len(q)}")
            for n in names:
                d = [sum(z[0] for z in r["res"][n]) / 4 - sum(z[0] for z in r["res"][names[0]]) / 4 for r in q]
                m = sum(d) / len(d)
                sd = (sum((x - m) ** 2 for x in d) / max(1, len(d) - 1) / len(d)) ** .5
                z = [x for r in q for x in r["res"][n]]
                print(f"   {n:8s} goals {100 * sum(x[0] for x in z) / len(z):5.1f} in 100 ({100 * m:+5.1f} +- {100 * sd:.1f}); stood {sum(abs(x[2][0]) for x in z) / len(z):.1f} off the middle, {sum(x[2][1] for x in z) / len(z):.1f} out, his for {sum(x[2][2] for x in z) / len(z):.0f} frames")


def report(files):
    rows = [json.loads(x) for p in files for x in open(p)]
    names = list(dict.fromkeys(k.split(" ", 1)[1] for r in rows for k in r["res"]))
    print(len(rows), "moments,", len(DICE), "dice each")
    for act in ACTS:
        R_ = [r for r in rows if f"{act} {names[0]}" in r["res"]]
        for n in names:
            q = [sum(z[0] for z in r["res"][f"{act} {n}"]) / len(DICE) for r in R_]
            d = [x - sum(z[0] for z in r["res"][f"{act} {names[0]}"]) / len(DICE) for x, r in zip(q, R_)]
            m = sum(d) / len(d)
            sd = (sum((x - m) ** 2 for x in d) / max(1, len(d) - 1) / len(d)) ** .5
            c = [z[1] for r in R_ for z in r["res"][f"{act} {n}"] if z[1] and abs(z[1][0]) < 21]
            print(f"{act:6s}{n:8s} goals {100 * sum(q) / len(q):5.1f} in 100 ({100 * m:+5.1f} +- {100 * sd:.1f}), {len(q)} moments | at the net's mouth {len(c)}, puck past his middle by"
                  f" {sum(abs(x[0] - x[1]) for x in c) / max(1, len(c)):.1f}, he is {sum(x[2] for x in c) / max(1, len(c)):.1f} out")


if __name__ == "__main__":
    if sys.argv[1] == "play":
        play(sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), *sys.argv[5:])
    elif sys.argv[1] == "replay":
        replay(*sys.argv[2:])
    else:
        dict(report=report, replayed=replayed)[sys.argv[1]](sys.argv[2:])
