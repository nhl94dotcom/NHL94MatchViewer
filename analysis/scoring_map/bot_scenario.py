"""The scripted bot played from real game situations (2026-10-31, docs/BOT_PLAN.md phase 1): each situation from
bot_situations.py (all 12 records and the puck from a moment in the user's recorded games, the attack turned up the
ice) is written into a live-play state of the retail ROM (bot_live.state: bot_start.state played on past the opening
faceoff, made on first use), the carrier given pad 1 (c1playernum $C320 and his pflags joystick bit), and the bot
plays on for up to FRAMES frames against the computer. Every version plays the same situations with the same random
seed, so versions compare pair by pair.
Per situation: the result (goal; held, the goalie keeping it 20 frames; lost, an opponent skater keeping it 20 frames;
stoppage; time, none of these), shots on goal, the frames it took, the bot's plays (its log's shot kinds).
NHL94_SCEN_DOWN=1 (2026-12-10): the attack turned down the ice instead, at the bottom net: the situation turned round,
our side's records given to the Away team and the bot on pad 2 for it, Home all the computer's (pad 1 off); results
as from the bot's side. (Every situation had been at the top net, where versions 58-102's mirrored slapshot aim never
showed: bot.py SLAP103.)
NHL94_SCEN_KIND picks the kind ("entry", the default; "pass": a moment before people's one-timer passes, the
bot making the pass and the strike). python bot_scenario.py RUN VERSION[,VERSION...] [N] [minutes]   -> paths.RUNS / RUN / scen_<version>.jsonl"""
import json
import math
import os
import random
import sys
import time
from collections import Counter
from pathlib import Path

from bot import Bot, rec, PUCKC
from emu import Emu
from lowload import breathe, gentle
from paths import RUNS, WORK

RETAIL = WORK / "nhl94_retail.bin"
FRAMES = int(os.environ.get("NHL94_SCEN_FRAMES") or 360)
DOWN = os.environ.get("NHL94_SCEN_DOWN") == "1"   # the attack at the bottom net, the bot on pad 2 for Away
DEFEND = os.environ.get("NHL94_SCEN_DEFEND")   # the entries the other way round: the bot defends (2026-10-31); "bot":
ATTACKER = int(os.environ.get("NHL94_SCEN_ATTACKER") or 16)
DEFENDER = int(os.environ.get("NHL94_SCEN_DEFENDER") or 0)    # offence banks: the defence played by the bot (this
                                                              # version) on pad 2 instead of the computer   # the attackers played by the bot (this version) on pad 2
C2PLAYER = 0xC322                  # c2playernum
CONT_TEAMS = (0xC328, 0xC32A)      # cont1team, cont2team (1 Home, 2 Away)
C1PLAYER = 0xC320                  # c1playernum (ram94.asm): the record pad 1 controls
SCORE, SHOTS = (0xC6DA, 0xCA3E), (0xC6CE, 0xCA32)


LIVE_STATES = int(os.environ.get("NHL94_SCEN_STATES") or 4)


OWN = []


def own_state(e, i):
    import gen_ot_check as G
    if not OWN:
        folder = Path(os.environ["NHL94_OWN_STATES"])
        folder.mkdir(parents=True, exist_ok=True)
        G.to_setup(e, folder)
        e.setw(0xD050, 0)                            # 5-minute periods, penalties on but offsides
        e.setw(0xD056, 2)
        assert G.into_play(e)
        e.setl(0xD066, 0x2545F491)
        for _ in range(LIVE_STATES):
            e.run(700)
            for _ in range(400):
                c = e.w(0xC468)
                e.run(30)
                if e.w(0xC468) != c and not e.b(0xFFF7) and e.w(PUCKC) < 12:
                    break
            OWN.append(e.serialize())
    return OWN[i]


def live_state(e, i=0):
    """Saved moments of open play to place situations in: bot_live.state (i 0), bot_live1-3.state, each about 600
    frames of play after the one before (2026-10-31: one saved moment coloured a whole bank, so situation n is placed
    in moment n mod LIVE_STATES)."""
    if os.environ.get("NHL94_OWN_STATES"):           # moments of the ROM's own play: many patched ROMs stand still in another ROM's state
        return own_state(e, i)
    p = WORK / ("bot_live.state" if i == 0 else f"bot_live{i}.state")
    if p.exists():
        return p.read_bytes()
    bot = Bot(0)
    if i == 0:
        e.unserialize((WORK / "bot_start.state").read_bytes())
        lead = 900                               # past the faceoff (about 300 frames) into play
    else:
        e.unserialize(live_state(e, i - 1))
        lead = 600
    for f in range(lead):
        e.run(1, hold=bot.step(e))
    # then on until the clock is running (2026-10-31: with penalties on, the first live state was saved in the
    # stoppage after a call, the clock still and nothing counting: every situation timed out), no penalty or delayed
    # call standing, a skater with the puck
    clocks = []
    for f in range(20000):
        e.run(1, hold=bot.step(e))
        clocks = (clocks + [e.w(0xC468)])[-150:]
        pen = any(e.w(b + 0x66 + 2 * j) >> 8 != 0xFF for b in (0xC6CE, 0xCA32) for j in range(26)) or             any(e.b(b + 0x26) == 0xFF for b in (0xC6CE, 0xCA32))
        if len(clocks) == 150 and clocks[-1] < clocks[0] and e.b(0xFFF7) == 0 and not pen and e.w(PUCKC) < 12:
            break
    else:
        raise SystemExit("no running clock found")
    assert e.b(0xFFF7) == 0 and e.w(0xC466) == 0, (e.b(0xFFF7), e.w(0xC466))
    p.write_bytes(e.serialize())
    return p.read_bytes()


AI_RESET = os.environ.get("NHL94_SCEN_AI_RESET", "1") != "0"
ROLE_ASS = {"1": (2, 1), "2": (2, 1), "3": (3, 4), "4": (5, 6), "5": (3, 4)}   # position -> (on defence, on offence)
# (asstab: 1 defence on offence, 2 defence on defence, 3 wing on defence, 4 wing on offence, 5 centre on defence,
# 6 centre on offence; $E goalie, $10 puck carrier)


def reset_ai(e, k, role, attacking, carrier):
    """2026-10-31: a placed player kept the computer's state from the saved moment (assignment list, its working
    values, impacts, animation lock, flags): the same 117 one-timer passes scored 30 from one live state and 13 from
    another, the difference in record bytes $2E-$65. Now every placed player gets his position's assignment for his
    side (the carrier the puck-carrier one first), a new-assignment flag, and those values cleared; the AI decides
    afresh from the placed positions."""
    r = rec(k)
    for a in range(0x2E, 0x34):
        e.setb(r + a, 0)                          # impact
    ass = 0x0E if role == "0" else ROLE_ASS[role][1 if attacking else 0]
    lst = ([0x10, ass] if carrier else [ass]) + [0] * 8
    e.setw(r + 0x36, 0)
    for i in range(8):
        e.setb(r + 0x38 + i, lst[i])
    for a in range(0x40, 0x4A):
        e.setb(r + a, 0)                          # the assignment's working values
    if role != "0":
        e.setw(r + 0x58, 0x05D0)                  # a plain skating animation, from its start
    e.setw(r + 0x5A, 0)
    e.setw(r + 0x5C, 0)
    e.setw(r + 0x5E, 0)                           # nopuck
    e.setb(r + 0x62, (e.b(r + 0x62) & 0xC8) | 0x02)   # keep team, net, joystick; new assignment
    e.setb(r + 0x63, 0)
    e.setb(r + 0x64, 0)


def place(e, base, s, seed):
    e.unserialize(base)
    e.setw(0xC468, 250)                          # plenty of period left
    e.setl(0xD066, seed)
    slot = {}
    for k in range(12):
        slot[("us" if k < 6 else "them", str(e.b(rec(k) + 0x35)))] = k
    defend = bool(DEFEND) or DOWN                # the attackers are Away's, going down at Home's net
    r_ = -1 if defend else 1
    for side in ("us", "them"):
        for role, (x, y, vx, vy, face) in s[side].items():
            x, y, vx, vy = r_ * x, r_ * y, r_ * vx, r_ * vy
            face = (face + (4 if defend else 0)) % 8
            k = slot.get(({"us": "them", "them": "us"}[side] if defend else side, role))
            if k is None:
                return None
            r = rec(k)
            e.setw(r, round(x) & 0xFFFF)
            e.setw(r + 2, 0)
            e.setw(r + 0x14, round(y) & 0xFFFF)
            e.setw(r + 0x16, 0)
            e.setw(r + 0x18, 0)
            e.setl(r + 0x1C, (round(x) & 0xFFFF) << 16)
            e.setl(r + 0x20, (round(y) & 0xFFFF) << 16)
            e.setw(r + 0x28, round(vx * 4096) & 0xFFFF)
            e.setw(r + 0x2A, round(vy * 4096) & 0xFFFF)
            e.setw(r + 0x2C, 0)
            e.setb(r + 0x55, face)
    carrier = slot[("them" if defend else "us", s["passer"] if "passer" in s else s["carrier"])]
    px, py = r_ * s["puck"][0], r_ * s["puck"][1]
    if AI_RESET:
        for k in range(12):
            role = str(e.b(rec(k) + 0x35))
            if role in "012345":
                reset_ai(e, k, role, k // 6 == carrier // 6, k == carrier)
    mine = carrier
    if DOWN:                                     # the bot on pad 2 on the Away carrier, pad 1 off
        e.setw(CONT_TEAMS[0], 0)
        e.setw(CONT_TEAMS[1], 2)
        for k in range(12):
            e.setb(rec(k) + 0x62, e.b(rec(k) + 0x62) & ~8)
        e.setb(rec(carrier) + 0x62, e.b(rec(carrier) + 0x62) | 8)
        e.setw(C2PLAYER, carrier)
        pr = rec(14)
        e.setw(pr, round(px) & 0xFFFF)
        e.setw(pr + 0x14, round(py) & 0xFFFF)
        e.setw(pr + 0x18, 0)
        e.setw(PUCKC, carrier)
        return carrier
    if defend:                                   # pad 1 on our skater nearest the puck
        mine = min((k for k in range(6) if e.b(rec(k) + 0x35) != 0),
                   key=lambda k: math.hypot(e.sw(rec(k)) - px, e.sw(rec(k) + 0x14) - py))
    for k in range(6):
        e.setb(rec(k) + 0x62, e.b(rec(k) + 0x62) & ~8)
    e.setb(rec(mine) + 0x62, e.b(rec(mine) + 0x62) | 8)
    e.setw(C1PLAYER, mine)
    pr = rec(14)
    e.setw(pr, round(px) & 0xFFFF)
    e.setw(pr + 0x14, round(py) & 0xFFFF)
    e.setw(pr + 0x18, 0)
    e.setw(PUCKC, carrier)
    if DEFEND == "bot":                          # the attackers on pad 2, driven by the bot (ATTACKER)
        e.setw(CONT_TEAMS[1], 2)
        for k in range(6, 12):
            e.setb(rec(k) + 0x62, e.b(rec(k) + 0x62) & ~8)
        e.setb(rec(carrier) + 0x62, e.b(rec(carrier) + 0x62) | 8)
        e.setw(C2PLAYER, carrier)
    if DEFENDER and not defend:                  # our attack against the bot defending on pad 2: its skater nearest
        e.setw(CONT_TEAMS[1], 2)                 # the puck
        near = min((k for k in range(6, 12) if e.b(rec(k) + 0x35) != 0),
                   key=lambda k: math.hypot(e.sw(rec(k)) - px, e.sw(rec(k) + 0x14) - py))
        for k in range(6, 12):
            e.setb(rec(k) + 0x62, e.b(rec(k) + 0x62) & ~8)
        e.setb(rec(near) + 0x62, e.b(rec(near) + 0x62) | 8)
        e.setw(C2PLAYER, near)
    return carrier


def play(e, base, s, seed, version):
    if place(e, base, s, seed) is None:
        return None
    bot = Bot(1 if DOWN else 0, version)
    us = 1 if DOWN else 0                         # our side's index (score, shots)
    if s["kind"] == "pass":                       # the bot makes people's pass (B toward the receiver), then
        slot = {str(e.b(rec(k) + 0x35)): k for k in (range(6, 12) if DOWN else range(6))}   # its one-timer
        bot.phase, bot.t, bot.passer, bot.mate = "pass", 0, slot[s["passer"]], slot[s["receiver"]]
    s0, sh0 = [e.w(a) for a in SCORE], [e.w(a) for a in SHOTS]
    res, theirs = "time", 0
    if DEFEND and not DOWN:
        return defend_play(e, bot, s0, sh0)
    dfn = Bot(1, DEFENDER) if DEFENDER else None
    for f in range(FRAMES):
        if DOWN:
            e.run(1, hold=[], hold2=bot.step(e))
        else:
            e.run(1, hold=bot.step(e), hold2=dfn.step(e) if dfn else [])
        sc = [e.w(a) for a in SCORE]
        if sc[us] != s0[us]:
            res = "goal"
            break
        if sc[1 - us] != s0[1 - us]:
            res = "against"
            break
        if e.b(0xFFF7) != 0:
            res = "stoppage"
            break
        own = e.w(PUCKC)
        if (own < 6 if DOWN else 6 <= own < 12):
            theirs += 1
            if theirs >= 20:
                res = "held" if e.b(rec(own) + 0x35) == 0 else "lost"
                break
        else:
            theirs = 0
        if f % 600 == 599:
            breathe()
    return dict(res=res, frames=f + 1, shots=e.w(SHOTS[us]) - sh0[us], down=DOWN,
                plays=dict(Counter(x["kind"] for x in bot.log if x["ev"] == "shot")),
                ev=dict(Counter(x["ev"] for x in bot.log)),
                lost=[x["phase"] for x in bot.log if x["ev"] == "lost"],
                strikes=[x for x in bot.log if x["ev"] in ("strike", "pass start")])


def defend_play(e, bot, s0, sh0):
    """NHL94_SCEN_DEFEND: the computer attacks our net from the entry; until a goal against, our team keeping the
    puck 20 frames (won; our goalie holding it counts: "covered"), a stoppage, or FRAMES."""
    res, ours = "time", 0
    att = Bot(1, ATTACKER) if DEFEND == "bot" else None
    for f in range(FRAMES):
        e.run(1, hold=bot.step(e), hold2=att.step(e) if att else [])
        if e.w(SCORE[1]) != s0[1]:
            res = "against"
            break
        if e.b(0xFFF7) != 0:
            res = "stoppage"
            break
        own = e.w(PUCKC)
        ours = ours + 1 if own < 6 else 0
        if ours >= 20:
            res = "covered" if e.b(rec(own) + 0x35) == 0 else "won"
            break
        if f % 600 == 599:
            breathe()
    out = dict(res=res, frames=f + 1, shots_against=e.w(SHOTS[1]) - sh0[1],
               ev=dict(Counter(x["ev"] for x in bot.log)))
    if att:
        shots = [x for x in att.log if x["ev"] in ("shot", "strike")]
        out["att_plays"] = dict(Counter(x.get("kind", "one-timer") for x in shots))
        out["att_last"] = (shots[-1].get("kind", "one-timer") if shots else None)
    return out


def main():
    run, versions = sys.argv[1], [int(v) for v in sys.argv[2].split(",")]
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 10 ** 9
    minutes = float(sys.argv[4]) if len(sys.argv) > 4 else 60
    gentle()
    kind = os.environ.get("NHL94_SCEN_KIND") or "entry"
    sits = [x for x in json.loads((WORK / "bot_situations.json").read_text()) if x["kind"] == kind][:n]
    only = os.environ.get("NHL94_SCEN_ONLY")            # "RUN/VERSION": only the situations where that run struck
    if only:
        r0, v0 = only.split("/")
        keep = {json.loads(l)["i"] for l in open(RUNS / r0 / f"scen_{v0}.jsonl") if json.loads(l)["ev"].get("strike")}
        sits = [s if i in keep else None for i, s in enumerate(sits)]
    out = RUNS / run
    out.mkdir(parents=True, exist_ok=True)
    e = Emu(RETAIL)
    bases = [live_state(e, j) for j in range(LIVE_STATES)]
    t0 = time.time()
    for v in versions:
        path = out / f"scen_{v}.jsonl"
        done = {json.loads(l)["i"] for l in open(path)} if path.exists() else set()
        with open(path, "a") as fh:
            for i, s in enumerate(sits):
                if i in done or s is None:
                    continue
                if time.time() - t0 > minutes * 60:
                    print("time up")
                    return
                seed = random.Random(i).getrandbits(32)
                r = play(e, bases[i % LIVE_STATES], s, seed, v)
                breathe()                        # rest after each situation (play's own rest, every 600 frames,
                                                 # never came: a situation is at most 360)
                if r is None:
                    continue
                r["i"] = i
                fh.write(json.dumps(r) + "\n")
                fh.flush()
        rows = [json.loads(l) for l in open(path)]
        c = Counter(r["res"] for r in rows)
        print(f"version {v}: {len(rows)} situations, goals {c['goal']} ({100 * c['goal'] / len(rows):.1f}%), against {c['against']}, "
              f"shots {sum(r.get('shots', r.get('shots_against', 0)) for r in rows)}, {dict(c)}", flush=True)


if __name__ == "__main__":
    main()
