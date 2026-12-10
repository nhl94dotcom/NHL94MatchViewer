"""Whole SNES games of the scripted bot (snes_bot.py) against the computer (2026-12-09, BOT_PLAN item 8). Each game
is set up as snes_60fps_cvc.game sets up its computer games (power-on, the menus: 5-minute periods, penalties On, No
Offside; the n-th game's own wait before the first press and its own random seed), then pad 1 is the bot. `cvc` plays
the same games with the computer on both sides: the paired baseline for the bot's side. Per game: goals, shots,
checks, penalties, passes, the bot's side, the bot's log by event (shots by kind, pucks lost ...), and each goal with
the bot's last shot within 150 frames before it.
The bot only presses while play is on (the clock running, or stopped under 600 frames: a whistle before the
faceoff); in a long stop (a period's end) START every 900 frames, as the computer games do. Gentle mode, one process;
resumable. NHL94_BOT_VERSION: bot.py's version (the default bot.DEFAULT_VERSION); NHL94_SNES_LANE=1 the lane slapshot
(snes_bot.LANE; its games go to snes_lane_games.jsonl).

python snes_bot_run.py RUN GAMES [minutes] [cvc] [--part=i/k] [ROM]  -> paths.RUNS / RUN / snes_bot_games.jsonl (cvc:
    snes_cvc_games.jsonl; --part: games n % k == i, for several processes on one run)
python snes_bot_run.py RUN report"""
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

VERSION = int(os.environ.get("NHL94_BOT_VERSION") or __import__("bot").DEFAULT_VERSION)
LANE_ON = os.environ.get("NHL94_SNES_LANE") == "1"   # snes_bot.LANE: the lane slapshot
SFLAGS = 0x15D8


def setup(rom, n):
    e = M.emulator(rom)
    m = Mem(e, rom)
    tmp = RUNS / "x_tmp_snes_bot"
    M.play(e, f"w{1500 + 53 * n} START w240 START w240 DOWN*3 RIGHT*2 DOWN RIGHT*2 w30", tmp)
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
        b = SnesBot(team, VERSION, lane=LANE_ON)
    frames, stopped, still, ms, steps = 0, 0, 0, 0.0, 0
    per = lambda base, t: sum(m.w(base + 4 * p + 2 * t) for p in range(3))
    score, goal_log = [per(GOALS_P, 0), per(GOALS_P, 1)], []
    kept = (list(score), [per(SHOTS_P, t) for t in (0, 1)])
    while m.w(GSP) < 3 and frames < 200000:
        c = m.w(CLOCK)
        play = not m.w(SFLAGS) & 0x0801 and (m.w(CLOCKSTOP) == 0 or stopped < 600)
        hold = []
        if b and play:
            t0 = time.perf_counter()
            hold = b.step(m)
            ms += time.perf_counter() - t0
            steps += 1
        e.run(1, hold=hold)
        frames += 1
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
    goals = [per(GOALS_P, t) for t in (0, 1)]
    shots = [per(SHOTS_P, t) for t in (0, 1)]
    # Once in a while the counts read after the game are nonsense (4608 goals and shots in one game of
    # 2026-12-09): then the last counts read during the game stand.
    bad = any(g < k or g > k + 2 for g, k in zip(goals, kept[0])) or any(s < k or s > k + 3 for s, k in zip(shots, kept[1]))
    if bad:
        goals, shots = kept
    us = team
    return dict(game=n, rom=Path(rom).name, cvc=cvc, version=None if cvc else VERSION, lane=None if cvc else LANE_ON, side=us, frames=frames,
                done=m.w(GSP) >= 3, counts_from_play=bad, optpen_found=optpen, goals=goals, shots=shots,
                gf=goals[us], ga=goals[1 - us], sf=shots[us], sa=shots[1 - us],
                checks=[m.w(CHECKS), m.w(CHECKS + 2)], penalties=[m.w(PENS), m.w(PENS + 2)],
                passes=[[m.w(PASSES_C), m.w(PASSES_T)], [m.w(PASSES_C + 2), m.w(PASSES_T + 2)]],
                ms=round(1000 * ms / max(1, steps), 3), goal_log=goal_log,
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


def main():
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
    stem = "snes_cvc_games" if cvc else "snes_lane_games" if LANE_ON else "snes_bot_games"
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
