"""When the SNES ROM bot's goalie should pass (2026-12-27): each time its goalie gets the puck in a game, the same moment is played out by versions of the
pass (snes_attack_ledger.py chances with NHL94_CHANCE_GOALIE; states in memory only): who has the puck next, shots and goals both ways.

python snes_goalie_pass.py run ROM BRAIN OUT MINUTES [WORKERS]    until the time is up or OUT/STOP is there; every finished moment is kept, run again and it goes on with new games
python snes_goalie_pass.py report OUT
BRAIN: a copy of romhacks/rombot94s/brain.py with GPMIN (frames held at least), GPLANE (how clear a lane), GPPICK (0 the farthest up the ice, 1 the most room,
2 the straightest for the d-pad)."""
import json
import os
import subprocess
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
KINDS = ("cpu", "gk12", "cpu")                       # two games in three against the computer
VERSIONS = {"now": "", "hold20": "GPMIN=20", "lane34": "GPLANE=34", "room": "GPPICK=1", "straight": "GPPICK=2", "all": "GPMIN=20,GPLANE=34,GPPICK=2"}


def run(rom, brain, out, minutes, workers="6"):
    out, end = Path(out), time.time() + 60 * float(minutes)
    (out / "out").mkdir(parents=True, exist_ok=True)
    (out / "log").mkdir(exist_ok=True)
    stop = out / "STOP"
    if stop.exists():
        sys.exit("a STOP file is there: take it away first")
    env = dict(os.environ, NHL94_CHANCE_GOALIE="1", NHL94_CHANCE_STOP=str(stop), NHL94_CHANCE_FRAMES="450", NHL94_CHANCE_DICE="2")
    n, lock = [max([int(p.stem.split("_")[1]) for p in (out / "out").glob("*.jsonl")], default=0)], threading.Lock()

    def worker():
        while time.time() < end - 60 and not stop.exists():
            with lock:
                n[0] += 1
                g = n[0]
            two = KINDS[g % 3]
            args = [f"{k}={brain}" + (f",{v}" if v else "") for k, v in VERSIONS.items()]
            with open(out / "log" / f"{g}.txt", "w") as h:
                subprocess.run([sys.executable, str(HERE / "snes_attack_ledger.py"), "chances", rom, str(out / "out" / f"{two}_{g}.jsonl"), str(g), f"{max(1, (end - time.time()) / 60):.2f}", two, *args],
                               env=env, stdout=h, stderr=h)
    W = [threading.Thread(target=worker) for _ in range(int(workers))]
    for w in W:
        w.start()
    for w in W:
        w.join()
    print(sum(1 for p in (out / "out").glob("*.jsonl") for _ in open(p)), "moments", "(stopped)" if stop.exists() else "")


def report(out):
    rows = defaultdict(list)
    for p in (Path(out) / "out").glob("*.jsonl"):
        for x in open(p):
            r = json.loads(x)
            rows[r["two"]].append(r)
    rows["both"] = [r for v in list(rows.values()) for r in v]
    WHAT = {"lost next": lambda q: q[5] is not None and not q[5][0], "lost within 2.5 game s": lambda q: q[5] is not None and not q[5][0] and q[5][1] < 60, "shots for": lambda q: q[3],
            "shots against": lambda q: q[4], "goals for": lambda q: q[0], "goals against": lambda q: q[1], "net goals": lambda q: q[0] - q[1]}
    for two, v in rows.items():
        games = defaultdict(list)
        for r in v:
            games[r["two"], r["game"]].append(r)
        print(f"\n{two}: {len(v)} moments, {len(games)} games; per 100 moments, change from now, standard errors by game")
        for w, f in WHAT.items():
            mean = lambda r, k: sum(map(f, r["res"][k])) / len(r["res"][k])
            line = f"  {w:24s} now {100 * sum(mean(r, 'now') for r in v) / len(v):6.1f} "
            for k in list(VERSIONS)[1:]:
                g = [(sum(mean(r, k) - mean(r, "now") for r in q), len(q)) for q in games.values()]
                m = sum(a for a, _ in g) / len(v)
                se = (sum((a - m * b) ** 2 for a, b in g) * len(g) / max(1, len(g) - 1)) ** .5 / len(v)
                line += f" | {k} {100 * m:+.1f} +- {100 * se:.1f}"
            print(line)


if __name__ == "__main__":
    globals()[sys.argv[1]](*sys.argv[2:])
