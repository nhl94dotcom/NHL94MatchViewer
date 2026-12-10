"""The Genesis bot's slapshot aim, at both nets (2026-12-10; STUDY_NOTES "The Genesis slapshot's aim at the bottom
net"). Versions 58-102 took the slapshot's d-pad aim in the attacker's view and so mirrored it at the bottom net,
where the d-pad aims in screen directions too (GENESIS_SHOOTING 4.1; bot.py SLAP103); 103 drops the mirroring and 104
aims again away from the goalie in the wind-up's last frames (REAIM104). The scenarios from people's entries gave too
few slapshots to tell, so here every trial is a slapshot: a shooter (the centre) placed in the slot moving across
toward the middle, the goalie in his crease, everyone else far away (their skaters past the blue line, ours behind
the shooter), in one of bot_scenario's live states, the bot given the puck and its phase set to "slap" with the aim
its version picks (far80), then played until a goal, a save held, the puck lost or 150 frames. The same placement,
state and seed for every version, at the top net (Home attacking up, pad 1) and the bottom (Away attacking down, pad
2; bot_scenario's NHL94_SCEN_DOWN set-up).

python gen_slap_aim_test.py RUN [VERSIONS] [SEEDS] [minutes]   (VERSIONS default 99,103,104; SEEDS a placement 3)
    -> paths.RUNS / RUN / slap_<version>.jsonl;   python gen_slap_aim_test.py RUN report"""
import json
import random
import sys
import time
from collections import Counter, defaultdict

import bot_scenario as bs
from bot import NET_Y, PUCKC, Bot, rec
from emu import Emu
from lowload import breathe, gentle
from paths import RUNS

XS, OUTS, SPEEDS = (-50, -30, 30, 50), (70, 90, 110), (1.0, 1.8)
FRAMES = 150


def situation(x, out, speed):
    """The attack's view (up the ice): the centre at (x, NET_Y - out) moving across toward the middle."""
    y = NET_Y - out
    us = {"4": [x, y, -speed if x > 0 else speed, 0.3, 0],
          "3": [-110, y - 120, 0, 0, 0], "5": [110, y - 120, 0, 0, 0],
          "1": [-60, -120, 0, 0, 0], "2": [60, -120, 0, 0, 0], "0": [0, -NET_Y + 20, 0, 0, 0]}
    them = {"0": [0, NET_Y - 18, 0, 0, 4],
            "1": [-90, 10, 0, 0, 0], "2": [90, 10, 0, 0, 0], "3": [-40, -40, 0, 0, 0], "4": [0, -20, 0, 0, 0],
            "5": [40, -40, 0, 0, 0]}
    return {"kind": "slap", "us": us, "them": them, "carrier": "4", "puck": [x, y + 6]}


def trial(e, base, s, seed, version, down):
    bs.DOWN = down
    me = bs.place(e, base, s, seed)
    if me is None:
        return None
    team = 1 if down else 0
    bot = Bot(team, version)
    P, _ = bot.read(e)
    sgn = -1 if down else 1                           # the net attacked: bottom for Away going down
    bot.att_s = sgn
    bot.phase, bot.t = "slap", 0
    bot.slap_aim = bot.far80(P, me, sgn)
    aim0, hand = bot.slap_aim, P[me]["left"]
    s0, sh0 = [e.w(a) for a in bs.SCORE], [e.w(a) for a in bs.SHOTS]
    res, theirs, shot_f = "time", 0, None
    for f in range(FRAMES):
        hold = bot.step(e)
        if down:
            e.run(1, hold=[], hold2=hold)
        else:
            e.run(1, hold=hold)
        if shot_f is None and any(x["ev"] == "shot" for x in bot.log):
            shot_f = f
        sc = [e.w(a) for a in bs.SCORE]
        if sc[team] != s0[team]:
            res = "goal"
            break
        if sc[1 - team] != s0[1 - team]:
            res = "against"
            break
        if e.b(0xFFF7) != 0:
            res = "stoppage"
            break
        own = e.w(PUCKC)
        if (own < 6) if down else (6 <= own < 12):
            theirs += 1
            if theirs >= 20:
                res = "held" if e.b(rec(own) + 0x35) == 0 else "lost"
                break
        else:
            theirs = 0
    shots = [x for x in bot.log if x["ev"] == "shot"]
    return dict(res=res, frames=f + 1, on_goal=e.w(bs.SHOTS[team]) - sh0[team], down=down, aim0=aim0,
                aim=shots[0].get("aim") if shots else None, kind=shots[0].get("kind") if shots else None,
                shot_f=shot_f, reaim=sum(1 for x in bot.log if x["ev"] == "slap reaim"), left=hand)


def report(out):
    for p in sorted(out.glob("slap_*.jsonl")):
        rows = [json.loads(l) for l in open(p)]
        print(p.stem)
        for down in (False, True):
            r = [x for x in rows if x["down"] == down]
            if not r:
                continue
            c = Counter(x["res"] for x in r)
            n = len(r)
            print(f"  {'bottom' if down else 'top   '} {n:4d} trials: goals {c['goal']:3d} ({100 * c['goal'] / n:.1f}%), "
                  f"on goal {sum(x['on_goal'] for x in r)}, slapshots {sum(x['kind'] == 'slap' for x in r)}, "
                  f"re-aimed {sum(x['reaim'] > 0 for x in r)}, {dict(c)}")
    # paired: each version against 99, trial by trial
    by = {p.stem[5:]: {(x["i"], x["down"]): x for x in map(json.loads, open(p))} for p in out.glob("slap_*.jsonl")}
    if "99" in by:
        for v, rows in by.items():
            if v == "99":
                continue
            for down in (False, True):
                keys = [k for k in rows if k in by["99"] and k[1] == down]
                if not keys:
                    continue
                d = [(rows[k]["res"] == "goal") - (by["99"][k]["res"] == "goal") for k in keys]
                m = sum(d) / len(d)
                se = (sum((x - m) ** 2 for x in d) / max(1, len(d) - 1) / len(d)) ** 0.5
                print(f"  {v} - 99 {'bottom' if down else 'top   '}: goals {100 * m:+.1f} +- {100 * se:.1f} points "
                      f"({sum(x > 0 for x in d)} more, {sum(x < 0 for x in d)} fewer, {len(d)} pairs)")


def main():
    out = RUNS / sys.argv[1]
    if len(sys.argv) > 2 and sys.argv[2] == "report":
        report(out)
        return
    versions = [int(v) for v in (sys.argv[2] if len(sys.argv) > 2 else "99,103,104").split(",")]
    seeds = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    minutes = float(sys.argv[4]) if len(sys.argv) > 4 else 60
    gentle()
    out.mkdir(parents=True, exist_ok=True)
    e = Emu(bs.RETAIL)
    bases = [bs.live_state(e, j) for j in range(bs.LIVE_STATES)]
    cases = [(x, o, v, j, k) for x in XS for o in OUTS for v in SPEEDS for j in range(bs.LIVE_STATES) for k in range(seeds)]
    t0 = time.time()
    for ver in versions:
        path = out / f"slap_{ver}.jsonl"
        done = {(json.loads(l)["i"], json.loads(l)["down"]) for l in open(path)} if path.exists() else set()
        with open(path, "a") as fh:
            for i, (x, o, v, j, k) in enumerate(cases):
                for down in (False, True):
                    if (i, down) in done:
                        continue
                    if time.time() - t0 > minutes * 60:
                        print("time up")
                        return
                    seed = random.Random(i * 7919 + k).getrandbits(32)
                    r = trial(e, bases[j], situation(x, o, v), seed, ver, down)
                    breathe()
                    if r is None:
                        continue
                    r.update(i=i, x=x, out=o, speed=v, state=j)
                    fh.write(json.dumps(r) + "\n")
                    fh.flush()
    report(out)


if __name__ == "__main__":
    main()
