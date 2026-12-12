"""Whole SNES games of the scripted bot (snes_bot.py) against the computer (2026-12-09, BOT_PLAN item 8). Each game
is set up as snes_60fps_cvc.game sets up its computer games (power-on, the menus: 5-minute periods, penalties On, No
Offside; the n-th game's own wait before the first press and its own random seed), then pad 1 is the bot. `cvc` plays
the same games with the computer on both sides: the paired baseline for the bot's side. Per game: goals, shots,
checks, penalties, passes, the bot's side, the bot's log by event (shots by kind, pucks lost ...), and each goal with
the bot's last shot within 150 frames before it; every one-timer swing (struck, held, missed) and each period's end
attacked (2026-12-10, NOSE4Web's one-timer fix pair: `compare`). SA-1 builds work too (snes_60fps_cvc.Mem).
The bot only presses while play is on (the clock running, or stopped under 600 frames: a whistle before the
faceoff); in a long stop (a period's end) START every 900 frames, as the computer games do. Gentle mode, one process;
resumable. NHL94_BOT_VERSION: bot.py's version (the default bot.SNES_VERSION); NHL94_SNES_LANE=1 the lane slapshot
(snes_bot.LANE; NHL94_SNES_LANE=0 without it: since 2026-12-10 the lane, rarely, is the default); NHL94_SNES_OTAIM=0 the one-timer not aimed (snes_bot's ot_aim, the default:
run it into its own RUN and `compare` with a run without); NHL94_SNES_CAREFUL=0 without snes_bot's careful (the default since 2026-12-10) (and no presses while
the clock is stopped but at a faceoff). Every penalty call is logged (`calls`: the SNES penalty number, team, whether
pad 1 had the player then, his distance from the goalie he attacks, the clock stopped or not; numbers below $14 are whistles such as icing, the penalties are $14-$2E: $26 Interference).

python snes_bot_run.py RUN GAMES [minutes] [cvc] [--part=i/k] [ROM]  -> paths.RUNS / RUN / snes_bot_games.jsonl (cvc:
    snes_cvc_games.jsonl; --part: games n % k == i, for several processes on one run)
python snes_bot_run.py RUN report
python snes_bot_run.py compare RUN_A RUN_B   (two ROMs on the same seeds, game by game: goals, one-timers tried and
    scored, one-timer swings struck / held / missed, for the bot's side and the computer's, by the end attacked)"""
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import lowload
import menu_shots as M
from paths import RUNS, SNES_ROM
from snes_60fps_cvc import (CHECKS, CLOCK, CLOCKSTOP, CONT1TEAM, GOALS_P, GSP, OPTPEN, PASSES_C, PASSES_T, PENS, SEED,
                            SHOTS_P, Mem, computer_only)
from snes_bot import SnesBot
from snes_onetimer_hold_trace import layout_of

VERSION = int(os.environ.get("NHL94_BOT_VERSION") or __import__("bot").SNES_VERSION)
LANE_ON = os.environ.get("NHL94_SNES_LANE") != "0"   # snes_bot.LANE: the lane slapshot, rarely (the default since SNES Bot 3)
PATIENT_ON = os.environ.get("NHL94_SNES_PATIENT") == "1"
AIMHOLD_ON = os.environ.get("NHL94_SNES_AIMHOLD") != "0"   # snes_bot's aim_hold (AIM_HOLD)   # snes_bot's patient (PATIENT)
SAFE_ON = os.environ.get("NHL94_SNES_SAFE") == "1"   # snes_bot's SAFE (2026-12-11, on trial)
FOREHAND_ON = os.environ.get("NHL94_SNES_FOREHAND", "1") == "1"     # snes_bot's forehand-only shots: SNES Bot 5 (=0: SNES Bot 4)
NN_ON = os.environ.get("NHL94_SNES_NN", "1") == "1"     # snes_bot's nn, people's goals followed frame by frame: SNES Bot 6 (=0: SNES Bot 5)
CUTIN_ON = os.environ.get("NHL94_SNES_CUTIN") == "1"           # snes_bot's cut-in (2026-12-11, on trial)
KEEP = tuple(z for z in os.environ.get("NHL94_SNES_KEEP", "").split(",") if z)   # snes_bot's KEEP zones (2026-12-11, on trial)
PASSHOLD_ON = os.environ.get("NHL94_SNES_PASSHOLD") == "1"   # snes_bot's PASS_HOLD (2026-12-11, on trial)
HOME_ON = os.environ.get("NHL94_SNES_HOME") == "1"      # snes_bot's HOME: the slot held in our end (2026-12-11, on trial)
SDEKE_ON = os.environ.get("NHL94_SNES_SDEKE") != "0"   # snes_bot's SNES deke (SDEKE)
CAREFUL = os.environ.get("NHL94_SNES_CAREFUL") != "0"   # snes_bot's careful (the default: SNES Bot 2)
PEN_BUFFER, OBJ_FLAGS, OBJ_POS, XPOS, YPOS = 0x15DE, 0x1283, 0x0F43, 0x0D55, 0x0DB7
OT_AIM = os.environ.get("NHL94_SNES_OTAIM") != "0"   # snes_bot's ot_aim (the default): the one-timer aimed sideways
SFLAGS = 0x15D8
# One-timer swings (2026-12-10, NOSE4Web's one-timer fix pair; snes_onetimer_hold_trace.py): SPA $11A3 one of the two
# swings; at its end "struck" (the team's tmOneTimers $17D6 rose), "held" (he had the puck, puckc $0AD9 = object x 2, at
# some frame and no strike: the one-timer that never fires), else "missed". Each swing's team, length and the end its
# team attacked; per period the end (gmode $15D4 gmdir $0002: 0 = Home attacks up) and the counts at the period's end.
SPA, PUCKC_W, TMOT, TMOTG, GMODE = 0x11A3, 0x0AD9, 0x17D6, 0x17DA, 0x15D4


def setup(rom, n):
    e = M.emulator(rom)
    m = Mem(e, rom)
    tmp = RUNS / "x_tmp_snes_bot"
    # the title wait varies the game by n; past about 190 (1500 + 53 n frames) it ran into the attract demo, the menu
    # presses went astray and the computer played both sides (2026-12-10: games 200+ had no person flag): wrapped at 150
    M.play(e, f"w{1500 + 53 * (n % 150)} START w240 START w240 DOWN*3 RIGHT*2 DOWN RIGHT*2 w30", tmp)
    M.play(e, "START w240 START w200 w2400", tmp)
    for _ in range(12):
        c = m.w(CLOCK)
        e.run(240)
        if m.w(CLOCK) != c and m.w(CLOCKSTOP) == 0:
            break
        e.run(4, hold=["START"])
        e.run(60)
    optpen = m.w(OPTPEN)
    m.setw(OPTPEN, 2)
    m.setw(SEED, (0x9E37 * (n + 1)) & 0xFFFF or 1)
    m.setw(SEED + 2, (0x7F4A * (n + 3)) & 0xFFFF or 1)
    return e, m, optpen


def game(rom, n, cvc=False):
    e, m, optpen = setup(rom, n)
    team = 0 if m.w(CONT1TEAM) != 2 else 1          # pad 1's team: 1 Home (the menus' default), 2 Away
    b = None
    if cvc:
        computer_only(m)
    else:
        b = SnesBot(team, VERSION, lane=LANE_ON, ot_aim=OT_AIM, careful=CAREFUL, sdeke=SDEKE_ON, patient=PATIENT_ON, aim_hold=AIMHOLD_ON, home=HOME_ON, pass_hold=PASSHOLD_ON, safe=SAFE_ON, keep=KEEP, cutin=CUTIN_ON, forehand=FOREHAND_ON, nn=NN_ON)
    frames, stopped, still, ms, steps = 0, 0, 0, 0.0, 0
    per = lambda base, t: sum(m.w(base + 4 * p + 2 * t) for p in range(3))
    score, goal_log = [per(GOALS_P, 0), per(GOALS_P, 1)], []
    kept = (list(score), [per(SHOTS_P, t) for t in (0, 1)])
    swings_at = tuple(layout_of(rom)[0])
    swing, swings, periods, gsp, dirs = {}, [], [], m.w(GSP), {}
    # the end each period: gmdir read once while its clock runs (after the last period the game flips it for the next)
    snap = lambda: dict(period=gsp, home_up=dirs.get(gsp),
                        goals=[m.w(GOALS_P + 4 * gsp + 2 * t) for t in (0, 1)], shots=[m.w(SHOTS_P + 4 * gsp + 2 * t) for t in (0, 1)],
                        ot=[m.w(TMOT + 2 * t) for t in (0, 1)], otg=[m.w(TMOTG + 2 * t) for t in (0, 1)])
    last_snap = snap()
    calls, open_calls = [], set()
    s16 = lambda v: v - 0x10000 if v & 0x8000 else v
    while m.w(GSP) < 3 and frames < 200000:
        c = m.w(CLOCK)
        play = not m.w(SFLAGS) & 0x0801 and (m.w(CLOCKSTOP) == 0 or (m.w(SFLAGS) & 0x0100 if CAREFUL else stopped < 600))
        hold = []
        if b and play:
            t0 = time.perf_counter()
            hold = b.step(m)
            ms += time.perf_counter() - t0
            steps += 1
        e.run(1, hold=hold)
        frames += 1
        for k in range(12):                          # one-timer swings, every frame
            on = m.w(SPA + 2 * k) in swings_at
            if on and k not in swing:
                t = 0 if k < 6 else 1
                g = m.w(GSP)
                swing[k] = dict(team=t, f=frames, ot0=m.w(TMOT + 2 * t), had=False, period=g,
                                up=(t == 0) == dirs.get(g, not m.w(GMODE) & 2))
            if k in swing:
                s_ = swing[k]
                if m.w(PUCKC_W) == 2 * k:
                    s_["had"] = True
                if not on:
                    struck = m.w(TMOT + 2 * s_["team"]) != s_["ot0"]
                    swings.append(dict(team=s_["team"], up=s_["up"], period=s_["period"], frames=frames - s_["f"],
                                       kind="struck" if struck else "held" if s_["had"] else "missed"))
                    del swing[k]
        if frames % 2 == 0:                          # penalty calls: each new (slot, number, object) in the buffer
            seen = set()
            for slot in range(0, 64, 2):
                pair = m.w(PEN_BUFFER + slot)            # (penalty number, object) bytes: one little-endian word
                code, obj = pair & 0xFF, (pair >> 8) & 0x7F
                if code and obj < 12:
                    key = (slot, code, obj)
                    seen.add(key)
                    if key not in open_calls:
                        gk = next((j for j in (range(6, 12) if obj < 6 else range(6)) if m.w(OBJ_POS + 2 * j) & 0xFF == 0), None)
                        gd = None if gk is None else round(((s16(m.w(XPOS + 2 * obj)) - s16(m.w(XPOS + 2 * gk))) ** 2
                                                            + (s16(m.w(YPOS + 2 * obj)) - s16(m.w(YPOS + 2 * gk))) ** 2) ** 0.5)
                        calls.append(dict(f=frames, code=code, team=0 if obj < 6 else 1, pad=bool(m.w(OBJ_FLAGS + 2 * obj) & 8),
                                          gdist=gd, stopped=bool(m.w(CLOCKSTOP)), period=m.w(GSP), clock=m.w(CLOCK)))
            open_calls = seen
        if not m.w(CLOCKSTOP) and 0 < m.w(CLOCK) and m.w(GSP) not in dirs and not m.w(SFLAGS) & 0x0801:
            dirs[m.w(GSP)] = not m.w(GMODE) & 2
        if m.w(GSP) != gsp and m.w(GSP) < 4:
            periods.append(last_snap)
            gsp = m.w(GSP)
        elif m.w(SFLAGS) & 0x0801 == 0 and m.w(CLOCK):
            last_snap = snap()
        if frames % 6 == 0:
            now = [per(GOALS_P, 0), per(GOALS_P, 1)]
            for t in (0, 1):
                if now[t] > score[t]:                # each goal: whose, and the bot's last shot before it
                    last = next((x for x in reversed(b.log) if x["ev"] == "shot"), None) if b else None
                    goal_log.append(dict(f=frames, ours=t == team, period=m.w(GSP), clock=m.w(CLOCK),
                                         kind=last.get("kind") if last and b.frame - last["f"] < 150 else None))
            score = now
            kept = (now, [per(SHOTS_P, t) for t in (0, 1)])   # the last counts read during the game
        stopped = stopped + 1 if m.w(CLOCKSTOP) else 0
        if m.w(CLOCK) > 300:                       # 5-minute periods whatever the menu set
            m.setw(CLOCK, 300)
        still = still + 1 if m.w(CLOCK) == c else 0
        if still >= 900:
            e.run(4, hold=["START"])
            still = 0
        if cvc and frames % 300 == 0:
            computer_only(m)
        if frames % 4 == 0:
            lowload.breathe()
    periods.append(last_snap)
    goals = [per(GOALS_P, t) for t in (0, 1)]
    shots = [per(SHOTS_P, t) for t in (0, 1)]
    # Once in a while the counts read after the game are nonsense (4608 goals and shots in one game of
    # 2026-12-09): then the last counts read during the game stand.
    bad = any(g < k or g > k + 2 for g, k in zip(goals, kept[0])) or any(s < k or s > k + 3 for s, k in zip(shots, kept[1]))
    if bad:
        goals, shots = kept
    us = team
    return dict(game=n, rom=Path(rom).name, cvc=cvc, version=None if cvc else VERSION, lane=None if cvc else LANE_ON, ot_aim=None if cvc else OT_AIM, careful=None if cvc else CAREFUL, sdeke=None if cvc else SDEKE_ON, patient=None if cvc else PATIENT_ON, aim_hold=None if cvc else AIMHOLD_ON, home=None if cvc else HOME_ON, pass_hold=None if cvc else PASSHOLD_ON, safe=None if cvc else SAFE_ON, keep=None if cvc else list(KEEP), cutin=None if cvc else CUTIN_ON, forehand=None if cvc else FOREHAND_ON, nn=None if cvc else NN_ON, calls=calls, side=us, frames=frames,
                done=m.w(GSP) >= 3, counts_from_play=bad, optpen_found=optpen, goals=goals, shots=shots,
                gf=goals[us], ga=goals[1 - us], sf=shots[us], sa=shots[1 - us],
                checks=[m.w(CHECKS), m.w(CHECKS + 2)], penalties=[m.w(PENS), m.w(PENS + 2)],
                passes=[[m.w(PASSES_C), m.w(PASSES_T)], [m.w(PASSES_C + 2), m.w(PASSES_T + 2)]],
                ms=round(1000 * ms / max(1, steps), 3), goal_log=goal_log, swings=swings, periods=periods,
                one_timers=[m.w(TMOT), m.w(TMOT + 2)], one_timer_goals=[m.w(TMOTG), m.w(TMOTG + 2)],
                events=dict(Counter(x["ev"] for x in b.log)) if b else {},
                shot_kinds=dict(Counter(x.get("kind") for x in b.log if x["ev"] == "shot")) if b else {})


def report(run):
    rows = {}
    for name in ("snes_bot_games.jsonl", "snes_lane_games.jsonl", "snes_cvc_games.jsonl"):
        rows[name] = {r["game"]: r for f in run.glob(name.replace(".jsonl", "*.jsonl"))
                      for r in map(json.loads, f.read_text().splitlines())}
    for R in rows.values():                          # rows from before the check above: impossible counts left out
        for g in [g for g, r in R.items() if max(r["gf"], r["ga"]) > 30 or max(r["sf"], r["sa"]) > 150]:
            print(f"left out: game {g}, counts {r['goals']} goals {r['shots']} shots" if (r := R.pop(g)) else "")
    cvc = rows["snes_cvc_games.jsonl"]
    for name, label in (("snes_bot_games.jsonl", "bot"), ("snes_lane_games.jsonl", "lane")):
        if rows[name]:
            one(label, rows[name], cvc)
    if cvc:
        one("computer", cvc, {})


def one(label, R, cvc):
    k = len(R)
    avg = lambda f: sum(f(r) for r in R.values()) / k
    print(f"{label}: {k} games; goals for {avg(lambda r: r['gf']):.2f} against {avg(lambda r: r['ga']):.2f}; "
          f"shots for {avg(lambda r: r['sf']):.1f} against {avg(lambda r: r['sa']):.1f}; "
          f"wins {sum(r['gf'] > r['ga'] for r in R.values())} losses {sum(r['gf'] < r['ga'] for r in R.values())}")
    bot = R
    both = sorted(set(bot) & set(cvc))
    if both:
        import statistics as S
        for f in ("gf", "ga", "sf", "sa"):
            d = [bot[g][f] - cvc[g][f] for g in both]
            se = S.stdev(d) / len(d) ** 0.5 if len(d) > 1 else float("nan")
            print(f"  bot minus computer, same games ({len(d)}): {f} {S.mean(d):+.2f} +- {se:.2f}")
    if label != "computer":
        ev, kinds = Counter(), Counter()
        for r in bot.values():
            ev.update(r["events"])
            kinds.update(r["shot_kinds"])
        gk = Counter(str(g["kind"]) for r in bot.values() for g in r.get("goal_log", []) if g["ours"])
        print("  bot events", dict(ev.most_common()), "\n  shot kinds", dict(kinds.most_common()),
              "\n  our goals by the bot's last shot (within 150 frames)", dict(gk.most_common()))


def by_end(r):
    """{(side, end): counts} for one game: side "bot" / "cpu", end "up" / "down"; goals, shots, one-timers tried and
    scored from the period snapshots (one-timer counts are running totals: each period's own is the change), swings by kind."""
    out = {}
    us = r["side"]
    prev = {"ot": [0, 0], "otg": [0, 0]}
    for p in r.get("periods", []):
        if p["home_up"] is None:
            continue
        for t in (0, 1):
            key = ("bot" if t == us else "cpu", "up" if (t == 0) == p["home_up"] else "down")
            c = out.setdefault(key, Counter())
            c["goals"] += p["goals"][t]
            c["shots"] += p["shots"][t]
            c["ot"] += p["ot"][t] - prev["ot"][t]
            c["otg"] += p["otg"][t] - prev["otg"][t]
        prev = p
    for sw in r.get("swings", []):
        key = ("bot" if sw["team"] == us else "cpu", "up" if sw["up"] else "down")
        out.setdefault(key, Counter())[sw["kind"]] += 1
    return out


def compare(a, b):
    import statistics as S
    load = lambda run: {r["game"]: r for f in (RUNS / run).glob("snes_bot_games*.jsonl") for r in map(json.loads, f.read_text().splitlines())}
    A, B = load(a), load(b)
    both = sorted(set(A) & set(B))
    print(f"{a} against {b}: {len(both)} games on the same seeds ({A[both[0]]['rom'] if both else '-'} / {B[both[0]]['rom'] if both else '-'})")
    fields = ("goals", "shots", "ot", "otg", "struck", "held", "missed")
    for side in ("bot", "cpu"):
        for end in ("up", "down", "all"):
            rows = []
            for f in fields:
                va, vb = [], []
                for g in both:
                    ea, eb = by_end(A[g]), by_end(B[g])
                    pick = lambda e: sum(e.get((side, x), Counter())[f] for x in (("up", "down") if end == "all" else (end,)))
                    va.append(pick(ea)); vb.append(pick(eb))
                d = [y - x for x, y in zip(va, vb)]
                se = S.stdev(d) / len(d) ** 0.5 if len(d) > 1 else float("nan")
                rows.append(f"{f} {sum(va)}/{sum(vb)} ({S.mean(d):+.2f} +- {se:.2f})" if d else f"{f} -")
            print(f"  {side} {end:4}: " + "; ".join(rows))
    print("  (each: total A / total B, then B minus A a game +- its standard error; ot = one-timers the game counted, "
          "otg their goals; struck / held / missed: one-timer swings)")


def main():
    if sys.argv[1] == "compare":
        compare(sys.argv[2], sys.argv[3])
        return
    run = RUNS / sys.argv[1]
    run.mkdir(parents=True, exist_ok=True)
    if sys.argv[2] == "report":
        report(run)
        return
    games = int(sys.argv[2])
    minutes = float(sys.argv[3]) if len(sys.argv) > 3 else 1e9
    cvc = "cvc" in sys.argv[4:]
    part = next((a[7:] for a in sys.argv[4:] if a.startswith("--part=")), "0/1")     # --part=i/k: games n % k == i
    pi, pk = map(int, part.split("/"))
    rom = next((a for a in sys.argv[4:] if a != "cvc" and not a.startswith("--")), str(SNES_ROM))
    stem = "snes_cvc_games" if cvc else "snes_bot_games"   # (lane games went to snes_lane_games before 2026-12-10; each row has `lane`)
    out = run / (f"{stem}.jsonl" if pk == 1 else f"{stem}.p{pi}of{pk}.jsonl")      # one file a process
    lowload.gentle()
    done = {json.loads(line)["game"] for f in run.glob(f"{stem}*.jsonl") for line in f.read_text().splitlines()}
    t0 = time.time()
    for n in range(games):
        if n in done or n % pk != pi:
            continue
        if time.time() - t0 > 60 * minutes:
            break
        r = game(rom, n, cvc)
        with out.open("a") as fh:
            fh.write(json.dumps(r) + "\n")
        print(json.dumps({k: v for k, v in r.items() if k not in ("events", "shot_kinds", "goal_log")}), flush=True)


if __name__ == "__main__":
    main()
