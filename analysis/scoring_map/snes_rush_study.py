"""Where the SNES ROM bot's rushes break down, against people's (2026-12-27). The bot plays from inside a finished SA-1 ROM, every frame recorded as
the helper records a person's game and converted by tools/export_match.py, so the blue-line entries, turnovers, shots and
xG are the viewer's own for both.

python snes_rush_study.py run ROM OUT MINUTES [WORKERS]     games until the time is up, a file OUT/STOP appears, or it is killed. Each game a process of
                                                            its own; one counts once OUT/games/<name>.json is there: run again and it goes on, playing only what is missing.
python snes_rush_study.py one ROM OUT GAME cpu|lagN         one game (lagN: pad 1 is the Python ROM bot, its whole pad N frames late: 12 = 0.2 s real)
python snes_rush_study.py report OUT                        the table, whatever has been played so far, beside people's games (NHL94_HOME)
Nothing is deleted: a game stopped half-way leaves its unfinished recording, written over the next time."""
import ctypes
import gzip
import json
import os
import struct
import subprocess
import sys
import threading
import time
import zlib
from collections import Counter, defaultdict, deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tools"))
KINDS = ("cpu", "lag12")


def one(rom, out, n, two):
    import lowload
    import snes_bot_run as R
    import snes_rom_bot_check as K
    import snes_rom_bot_twin as T
    import snes_view as V
    from snes_60fps_cvc import CLOCK, CLOCKSTOP, PADSIDE
    from systems import snes
    lowload.gentle()
    lowload.WAIT_MAX = 8.0                           # short rests while the machine is busy: a STOP is seen soon
    out, n, name = Path(out), int(n), f"{two}_{int(n):03d}"
    folder = out / "captures" / name
    for p in (folder, out / "matches", out / "games"):
        p.mkdir(parents=True, exist_ok=True)
    e, m = K.begin(rom, n, team1=1 + n % 2)
    own = json.load(open(Path(rom).with_suffix(".json")))["own"]
    if K.word(m, own["rbOn"]) != K.KEY:
        sys.exit(f"{name}: the bot isn't on")
    t = K.word(m, own["rbTeam"]) // 2
    b = None if two == "cpu" else T.new(1 - t, n * 91 + 7)
    late = deque([[]] * (0 if b is None else int(two[3:])))
    at, moved, size = ctypes.addressof(e.ram), ctypes.addressof(m.bw), max(snes.RAM_SIZE, max(s + k for s, k in snes.BLOCKS))

    def memory():
        """snes_fight_capture.Reader's whole memory, sixty times faster (a slice of a ctypes array is a list)."""
        x = bytearray(ctypes.string_at(at, size))
        for lo, hi, to in snes.SA1_MOVED:
            x[lo:min(hi, size)] = ctypes.string_at(moved + to, min(hi, size) - lo)
        return bytes(x)
    fast, full = (gzip.open(folder / f"{x}.bin.gz", "wb", compresslevel=3) for x in ("fast", "full"))
    per = lambda base, q: sum(m.w(base + 4 * p + 2 * q) for p in range(3))
    still, last, f = 0, None, 0
    while f < 150000 and m.w(R.GSP) < 3:
        press = []
        if b is None:
            K.alone(m)
        elif not m.w(R.SFLAGS) & 0x801 and (m.w(CLOCKSTOP) == 0 or m.w(R.SFLAGS) & 0x100):
            T.fill(b, m, 1 - t)
            b.ticks = min(7, max(1, m.w(V.TIMESTEP)))
            o = b.step()
            late.append([q for w, q in T.first.SnesRomBot.NAMES if o & w])
            press = late.popleft()
        e.run(1, hold=press)
        f += 1
        ms = struct.pack("<q", f * 1000 // 60)
        ram = memory()
        fast.write(ms + b"".join(ram[s:s + k] for s, k in snes.BLOCKS))
        if f % 600 == 0:
            full.write(ms + ram[:snes.RAM_SIZE])
        if f % 60 == 0:                              # the breaks' screens wait for a button
            if (out / "STOP").exists():
                sys.exit(f"{name}: stopped")
            q = m.w(CLOCK), m.w(R.GSP)
            still = still + 1 if q == last else 0
            last = q
            if still >= 25:
                if b is None:
                    m.setw(R.CONT1TEAM, 1 + n % 2)
                    m.setw(PADSIDE, 0)
                e.run(4, hold=["START"])
                still = 0
        if m.w(CLOCK) > 300:                         # five-minute periods
            m.setw(CLOCK, 300)
        if f % 4 == 0:
            lowload.breathe()
    fast.close()
    full.close()
    data = Path(rom).read_bytes()
    (folder / "capture.json").write_text(json.dumps(dict(blocks=[list(x) for x in snes.BLOCKS], recorded_by="snes_rush_study", system="snes",
                                                         rom_crc32=f"{zlib.crc32(data[:0x100000]):08x}")))
    c = subprocess.run([sys.executable, str(ROOT / "tools" / "export_match.py"), str(folder), "--rom", str(rom), "--out", str(out / "matches")], capture_output=True, text=True)
    js = out / "matches" / f"{name}.js"
    if c.returncode or not js.exists():
        sys.exit(f"{name}: not converted: {c.stdout[-300:]} {c.stderr[-600:]}")
    rec = dict(name=name, two=two, game=n, team=t, frames=f, ended=m.w(R.GSP) >= 3, goals=[per(R.GOALS_P, t), per(R.GOALS_P, 1 - t)], shots=[per(R.SHOTS_P, t), per(R.SHOTS_P, 1 - t)])
    tmp = out / "games" / f"{name}.part"
    tmp.write_text(json.dumps(rec))
    os.replace(tmp, out / "games" / f"{name}.json")  # only now does it count
    print(json.dumps(rec), flush=True)


def run(rom, out, minutes, workers="6"):
    out, end = Path(out), time.time() + 60 * float(minutes)
    (out / "log").mkdir(parents=True, exist_ok=True)
    if (out / "STOP").exists():
        sys.exit("a STOP file is there: take it away first")
    todo = deque((k, n) for n in range(1, 91) for k in KINDS if not (out / "games" / f"{k}_{n:03d}.json").exists())
    lock = threading.Lock()

    def worker():
        while time.time() < end and not (out / "STOP").exists():
            with lock:
                if not todo:
                    return
                k, n = todo.popleft()
            with open(out / "log" / f"{k}_{n:03d}.txt", "w") as h:
                subprocess.run([sys.executable, __file__, "one", str(rom), str(out), str(n), k], stdout=h, stderr=h)
    W = [threading.Thread(target=worker) for _ in range(int(workers))]
    for w in W:
        w.start()
    for w in W:
        w.join()
    print(len(list((out / "games").glob("*.json"))), "games there", "(stopped)" if (out / "STOP").exists() else "")


def load(f):
    x = f.read_text(encoding="utf-8")
    return json.loads(x[x.index("{"):x.rindex("}") + 1])


def side(m, t):
    """One team's game as counts."""
    from export_match import own_end, zone_of
    C, N = Counter(), len(m["t"])
    P = m["puck"]
    C["minutes"] = sum(min(100, m["t"][i + 1] - m["t"][i]) for i in range(N - 1) if m["clock"][i + 1] != m["clock"][i] or m["period"][i] == m["period"][i + 1] and P[3 * i + 2] > -100) / 60000 * 2.5
    shots = [s for s in m["shotList"] if s["team"] == t]
    for s in shots:
        C["attempts"] += 1
        C["xg"] += s.get("xg") or 0
        C["goals"] += s["result"] == "goal"
    turn = [q for q in m["turnovers"] if q["from"] == t]
    for q in turn:
        e = own_end(m, q["lost"], t)
        C[f"lost {zone_of(q['y'], -e) if e is not None else '?'}"] += 1
    for q in m["zoneExits"]:
        if q["team"] == t:
            C["exit " + q["kind"]] += 1
    for q in m["zoneEntries"]:
        if q["team"] != t:
            continue
        a, z = q["f"], q["end"]
        S = [s for s in shots if a <= s["f"] <= z]
        C["entries"] += 1
        C["in " + q["kind"]] += 1
        C["entry xg"] += sum(s.get("xg") or 0 for s in S)
        C["entry goals"] += any(s["result"] == "goal" for s in S)
        if S:
            C["with a shot"] += 1
            C["shots of them"] += len(S)
            C["with a shot, " + q["kind"]] += 1
            C["seconds to it"] += (m["t"][S[0]["f"]] - m["t"][a]) / 400
            continue
        L = next((v for v in turn if a <= v["lost"] <= z + 3), None)
        C["none: " + (L["how"] if L else "whistle" if z + 2 >= N or P[3 * min(N - 1, z + 1) + 2] < -100 else "out again")] += 1
        if L:
            C["none, lost"] += 1
            C["seconds to the loss"] += (m["t"][L["lost"]] - m["t"][a]) / 400
            d = 264 - abs(L["y"])
            C["none, lost " + ("just inside (over 130 out)" if d > 130 else "60 to 130 out" if d > 60 else "deep (under 60)")] += 1
    return C


def report(out):
    import statistics as S
    groups = defaultdict(list)
    for f in sorted((Path(out) / "games").glob("*.json")):
        r = json.loads(f.read_text())
        c = side(load(Path(out) / "matches" / f"{r['name']}.js"), r["team"])
        c["game goals"], c["game against"] = r["goals"]
        groups["bot v " + ("computer" if r["two"] == "cpu" else "late bot")].append(c)
    home = Path(os.environ.get("NHL94_HOME", Path.home() / "Documents" / "NHL94 Viewer")) / "matches"
    for f in sorted(home.glob("*.summary.json")):
        d = json.loads(f.read_text())
        js = f.with_name(f.name.replace(".summary.json", ".js"))
        if d.get("system") != "snes" or (d.get("seconds") or 0) < 600 or not all(d.get("humans") or [False]) or d.get("bot") or not js.exists():
            continue
        m = load(js)
        groups["people"] += [side(m, 0), side(m, 1)]
    names = list(groups)
    print(f"{'':44s}" + "".join(f"{n:>22s}" for n in names))
    print(f"{'team games':44s}" + "".join(f"{len(groups[n]):22d}" for n in names))

    def row(label, a, b, k=1.0):
        """Sum of a over sum of b, with a jackknife standard error by team game."""
        cells = []
        for n in names:
            X = [(sum(c[q] for q in a), sum(c[q] for q in b)) for c in groups[n]]
            A, B = sum(x for x, _ in X), sum(y for _, y in X)
            if not B or len(X) < 3:
                cells.append(f"{'-':>22s}")
                continue
            J = [(A - x) / (B - y) for x, y in X if B - y]
            u = S.mean(J)
            se = ((len(J) - 1) / len(J) * sum((j - u) ** 2 for j in J)) ** .5
            cells.append(f"{k * A / B:13.2f} +- {k * se:5.2f}")
        print(f"{label:44s}" + "".join(cells))
    per15 = lambda label, *a: row(label + ", per 15 min", a, ["minutes"], 15)
    for q in ("goals", "attempts", "xg", "entries", "lost def", "lost neu", "lost att"):
        per15(q, q)
    for q in ("carried", "passed", "dumped"):
        row(f"entries {q}, %", ["in " + q], ["entries"], 100)
    row("entries with a shot, %", ["with a shot"], ["entries"], 100)
    for q in ("carried", "passed", "dumped"):
        row(f"  {q}: with a shot, %", ["with a shot, " + q], ["in " + q], 100)
    row("shots in an entry that has one", ["shots of them"], ["with a shot"])
    row("game seconds to its first shot", ["seconds to it"], ["with a shot"])
    row("xG per 100 entries", ["entry xg"], ["entries"], 100)
    row("goals per 100 entries", ["entry goals"], ["entries"], 100)
    row("xG a shot", ["xg"], ["attempts"])
    row("goals per xG", ["goals"], ["xg"])
    keys = Counter(k for g in groups.values() for c in g for k in c if k.startswith("none"))
    for k, _ in sorted(keys.items(), key=lambda q: -sum(c[q[0]] for g in groups.values() for c in g)):
        row(f"no shot, {k[4:].lstrip(':, ')}, % of entries", [k], ["entries"], 100)
    row("game seconds to the loss", ["seconds to the loss"], ["none, lost"])
    for k in sorted({k for g in groups.values() for c in g for k in c if k.startswith("exit ")}):
        per15(k, k)


def own_losses(m, t):
    """Pucks a team lost in its own zone: by whom, how, after how long with it, and what the other side made of it in the next 10 game seconds."""
    from export_match import own_end, zone_of
    C, N = Counter(), len(m["t"])
    C["minutes"] = side(m, t)["minutes"]
    theirs = [s for s in m["shotList"] if s["team"] != t]
    C["goals against"] = sum(s["result"] == "goal" for s in theirs)
    C["xg against"] = sum(s.get("xg") or 0 for s in theirs)
    seen = set()
    for q in m["turnovers"]:
        f = q["lost"]
        e = own_end(m, f, t)
        if q["from"] != t or e is None or zone_of(q["y"], -e) != "def":
            continue
        k = m["owner"][f - 1]
        if not 0 <= k < 12:
            continue
        who = "goalie" if m["role"][12 * (f - 1) + k] == "0" else "his skater" if m["ctrl"][f - 1] >> k & 1 else "a teammate"
        a = f - 1
        while a and m["owner"][a - 1] == k:
            a -= 1
        held = (m["t"][f - 1] - m["t"][a]) / 400
        C["lost"] += 1
        C["by " + who] += 1
        C["how " + q["how"]] += 1
        C["held " + ("under 1" if held < 1 else "1 to 4" if held < 4 else "over 4")] += 1
        C["at " + ("the slot (under 90 out, 50 wide)" if 264 - abs(q["y"]) < 90 and abs(q["x"]) < 50 else "elsewhere")] += 1
        S = [s for s in theirs if f <= s["f"] and m["t"][min(N - 1, s["f"])] - m["t"][f] < 4000 and s["f"] not in seen]
        seen |= {s["f"] for s in S}
        C["a shot after"] += bool(S)
        C["xg after"] += sum(s.get("xg") or 0 for s in S)
        C["goals after"] += sum(s["result"] == "goal" for s in S)
    return C


def own(out):
    G = defaultdict(Counter)
    for f in sorted((Path(out) / "games").glob("*.json")):
        r = json.loads(f.read_text())
        G["bot v " + ("computer" if r["two"] == "cpu" else "late bot")].update(own_losses(load(Path(out) / "matches" / f"{r['name']}.js"), r["team"]))
    home = Path(os.environ.get("NHL94_HOME", Path.home() / "Documents" / "NHL94 Viewer")) / "matches"
    for f in sorted(home.glob("*.summary.json")):
        d = json.loads(f.read_text())
        js = f.with_name(f.name.replace(".summary.json", ".js"))
        if d.get("system") == "snes" and (d.get("seconds") or 0) >= 600 and all(d.get("humans") or [False]) and not d.get("bot") and js.exists():
            m = load(js)
            for t in (0, 1):
                G["people"].update(own_losses(m, t))
    print(f"{'per 15 minutes':44s}" + "".join(f"{n:>18s}" for n in G))
    for k in sorted({k for c in G.values() for k in c} - {"minutes"}, key=lambda k: (k.split()[0], -G["people"][k])):
        print(f"{k:44s}" + "".join(f"{15 * c[k] / c['minutes']:18.2f}" for c in G.values()))


if __name__ == "__main__":
    globals()[sys.argv[1]](*sys.argv[2:])
