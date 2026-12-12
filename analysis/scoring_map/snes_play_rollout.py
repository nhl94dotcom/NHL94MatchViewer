"""Which of people's plays scores from where, for the SNES bot (2026-12-12, the user: mimic how people score, from the
recordings; "deciding which deke to execute for various angles of attack"). snes_plays.json holds every goal a person
scored on the computer's goalie carrying the puck in (snes_deke_inputs.py --solo). Here the SNES bot plays whole games
against the computer (snes_bot_run's setup), and at each CHANCE (its skater has the puck 70-150 out with no skater of
theirs within 25, not already in a play, at least GAP frames after the last chance) the emulator's state and the bot are
kept in memory (no files) and from that same moment are played out WINDOW frames: the bot as it is ("base") and each
of the NEAR nearest plays by fit plus RANDOM others, forced (bot.force_tmpl), the game's seed words set alike for
all. Then the game goes on from the kept state. A row per play-out: the moment (out, across, speed across and in
mirrored to his motion, the goalie across, his hand in that frame; the nearest skater of theirs), the play, its fit,
goals and shots for and against in the window, and how the play ended by the bot's notes (shot, no shot, off, lost).

`value OUT.json RUN.jsonl ...` writes snes_play_value.json's form: per play its tries [out, ax, vx, vin, gx, hand,
goal], which snes_bot's `plays` reads (play_chance: a play's tries from the most similar moments).
`report RUN.jsonl ...`: tries, goals, by play and by fit. `evaluate RUN.jsonl ...`: the choice judged on games it
has not seen (the moments split by game), against the bot as it is, a play at random and the nearest by fit.

Variants mode (NHL94_PLAY_VARIANTS = {"name": {bot attribute: value, ...}, ...}, a dict value laid over the bot's):
each variant of the bot played out at each chance in place of the forced plays; `variants RUN.jsonl ...` reports each
against the bot as it is at the same moments.

python snes_play_rollout.py play OUT.jsonl FIRST GAMES [MINUTES] [options for the base bot]   |   report ...   |   evaluate RUN.jsonl ...   |   value OUT.json RUN.jsonl ..."""
import copy
import json
import math
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

WINDOW, GAP, NEAR, RANDOM = 200, 40, 9, 3
OUT, ROOM = (70, 150), 25
VARIANTS = None       # variants mode: [(name, {bot attribute: value})] played out in place of the forced plays


def play(out, first, games, minutes=1e9, opts=None):
    import time
    import lowload
    import snes_bot as SB
    import snes_bot_run as R
    from bot import NET_Y, PUCK
    t_end = time.time() + 60 * minutes
    lowload.gentle()
    lib = SB.deke_templates("snes_plays.json")
    sc = SB.SDEKE["scale"]
    rng = random.Random(1000 + first)
    for n in range(first, first + games):
        e, m, _ = R.setup(str(R.SNES_ROM), n)
        team = 0 if m.w(R.CONT1TEAM) != 2 else 1
        b = R.SnesBot(team, R.VERSION, **(opts or {}))
        per = lambda base, t: sum(m.w(base + 4 * p + 2 * t) for p in range(3))
        counts = lambda: (per(R.GOALS_P, team), per(R.GOALS_P, 1 - team), per(R.SHOTS_P, team), per(R.SHOTS_P, 1 - team))
        st = {"still": 0, "last": None, "n": 0}

        def playing():
            return not m.w(R.SFLAGS) & 0x0801 and (m.w(R.CLOCKSTOP) == 0 or m.w(R.SFLAGS) & 0x0100)

        def run(bot, frames):
            for _ in range(frames):
                if m.w(R.GSP) >= 3:
                    return False
                c = m.w(R.CLOCK)
                e.run(1, hold=bot.step(m) if playing() else [])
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

        frame, last, moments, rows = 0, -999, 0, 0
        with open(out, "a") as f:
            while frame < 200000 and time.time() < t_end:
                if not run(b, 1):
                    break
                frame += 1
                P, owner = getattr(b, "_P", None), getattr(b, "_owner", None)
                if P is None or frame - last < GAP or m.w(R.CLOCKSTOP) or m.w(R.SFLAGS) & 0x0801:
                    continue
                me = next((k for k in b.mine if P[k]["flags"] & 8), None)
                if me is None or owner != me or P[me]["pos"] in (0, 0xFF) or b.phase not in ("carry", "free"):
                    continue
                s = getattr(b, "att_s", None)
                g = next((k for k in b.theirs if P[k]["pos"] == 0), None)
                if s is None or g is None:
                    continue
                q = P[me]
                o, ax, vx, vin = NET_Y - s * q["y"], s * q["x"], s * q["vx"], s * q["vy"]
                near = min((math.hypot(P[k]["x"] - q["x"], P[k]["y"] - q["y"]) for k in b.theirs if P[k]["pos"] not in (0, 0xFF)), default=999)
                if not (OUT[0] <= o <= OUT[1]) or near < ROOM or vin < 0.3:
                    continue
                last = frame
                moments += 1
                mir = (1 if vx >= 0 else -1) if abs(vx) >= 0.2 else (-1 if ax > 0 else 1)
                state = dict(out=o, ax=mir * ax, vx=mir * vx, vin=vin, puck=mir * s * (P[PUCK]["x"] - q["x"]))
                fit = lambda t: sum(((state[k] - t[k]) / sc[k]) ** 2 for k in sc) ** 0.5
                order = sorted((fit(t), k) for k, t in enumerate(lib))
                picks = order[:NEAR] + rng.sample(order[NEAR:], RANDOM)
                x = [round(v, 2) for v in b.play_state(P, me, s, g, mir)]
                # the nearest skater of theirs goal-side of him, off his line to the net
                Lx, Ly = 0 - q["x"], s * NET_Y - q["y"]
                L = math.hypot(Lx, Ly) or 1
                lane = min((abs((P[k]["x"] - q["x"]) * Ly - (P[k]["y"] - q["y"]) * Lx) / L for k in b.theirs
                            if P[k]["pos"] not in (0, 0xFF) and NET_Y - s * P[k]["y"] < o), default=999)
                raw, b0, c0 = e.serialize(), copy.deepcopy(b), counts()
                seeds = ((0x51D3 + 0x0101 * frame) & 0xFFFF or 1, (0x2F4B + 0x0033 * n) & 0xFFFF or 1)
                for d, k in [(None, None)] + (picks if VARIANTS is None else [(None, name) for name, _ in VARIANTS]):
                    e.unserialize(raw)
                    bot = copy.deepcopy(b0)
                    n0 = len(bot.log)
                    if VARIANTS is not None and k is not None:
                        for a, v in dict(VARIANTS)[k].items():
                            setattr(bot, a, dict(getattr(bot, a), **v) if isinstance(v, dict) else v)
                    elif k is not None:
                        bot.force_tmpl = k
                    m.setw(R.SEED, seeds[0])
                    m.setw(R.SEED + 2, seeds[1])
                    run(bot, WINDOW)
                    c = [a - z for a, z in zip(counts(), c0)]
                    ev = Counter((v["ev"] + (":" + str(v["kind"]) if v["ev"] == "shot" else "")) for v in bot.log[n0:]
                                 if v["ev"] in ("shot", "sdeke start", "sdeke no shot", "sdeke off", "sdeke lost", "lost",
                                                "nn start", "nn off", "nn drop", "nn lost"))
                    f.write(json.dumps(dict(game=n, f=frame, tmpl=k, fit=None if d is None else round(d, 2), x=x, near=round(near),
                                            lane=round(lane), ok=all(0 <= v <= 20 for v in c), gf=c[0], ga=c[1], sf=c[2], sa=c[3],
                                            ev=dict(ev))) + "\n")
                    rows += 1
                e.unserialize(raw)
                b = copy.deepcopy(b0)
                f.flush()
        print(json.dumps(dict(game=n, frames=frame, moments=moments, rows=rows)), flush=True)
        if time.time() >= t_end:
            break


def load(files):
    return [r for fn in files for r in (json.loads(l) for l in open(fn)) if r.get("ok")]


def report(files):
    R = load(files)
    by = defaultdict(list)
    for r in R:
        by[(r["game"], r["f"])].append(r)
    base = [r for r in R if r["tmpl"] is None]
    tries = [r for r in R if r["tmpl"] is not None]
    rate = lambda L: f"{sum(r['gf'] > 0 for r in L):5d} of {len(L):6d} ({100 * sum(r['gf'] > 0 for r in L) / max(1, len(L)):4.1f}%)"
    print(f"{len(by)} moments in {len({r['game'] for r in R})} games; scored within {WINDOW} frames: the bot as it is {rate(base)}; a forced play {rate(tries)}")
    print(f"   goals against in the window: base {sum(r['ga'] for r in base) / max(1, len(base)):.3f}, forced {sum(r['ga'] for r in tries) / max(1, len(tries)):.3f}")
    best = [max((r["gf"] > 0) for r in v if r["tmpl"] is not None) for v in by.values() if any(r["tmpl"] is not None for r in v)]
    print(f"   moments where at least one of the tried plays scored: {sum(best)} of {len(best)} ({100 * sum(best) / max(1, len(best)):.1f}%)")
    print("by fit:")
    for lo, hi in ((0, 1), (1, 1.5), (1.5, 2.5), (2.5, 4), (4, 99)):
        print(f"   {lo}-{hi}: {rate([r for r in tries if lo <= r['fit'] < hi])}")
    print("by how the play ended:")
    for name, test in (("shot from the play", lambda r: r["ev"].get("shot:sdeke")), ("no shot (the goalie not where the person's was)", lambda r: r["ev"].get("sdeke no shot")),
                       ("off (a defender)", lambda r: r["ev"].get("sdeke off")), ("lost", lambda r: r["ev"].get("sdeke lost")),
                       ("never started", lambda r: not r["ev"].get("sdeke start"))):
        print(f"   {name:48s} {rate([r for r in tries if test(r)])}")
    print("by where (out at the moment):")
    for lo, hi in ((70, 90), (90, 110), (110, 130), (130, 151)):
        print(f"   {lo}-{hi}: base {rate([r for r in base if lo <= r['x'][0] < hi])}   forced {rate([r for r in tries if lo <= r['x'][0] < hi])}")
    print("by hand (the play's against his, in the mirrored frame):")
    import snes_bot as SB
    lib = SB.deke_templates("snes_plays.json")
    for same in (True, False):
        print(f"   {'same' if same else 'other'} hand: {rate([r for r in tries if (bool(lib[r['tmpl']]['left']) == bool(r['x'][5])) == same])}")
    print("by the play's kind:")
    for mv in sorted({t["move"] for t in lib}):
        print(f"   {mv:14s} {rate([r for r in tries if lib[r['tmpl']]['move'] == mv])}")
    t = defaultdict(list)
    for r in tries:
        t[r["tmpl"]].append(r)
    print("the plays tried 20+ times, best first:")
    for k, L in sorted(t.items(), key=lambda kv: -sum(r["gf"] > 0 for r in kv[1]) / len(kv[1])):
        if len(L) >= 20:
            print(f"   play {k:3d} ({lib[k]['move']:12s}) {rate(L)}")


def evaluate(files, k=12, prior=(0.5, 6.0)):
    """The choice tested on games it has not seen: the moments split by game (even / odd, each half judged by the
    other's tries). At each judged moment the play picked is the tried one with the highest chance (play_chance's
    rule on the other half's tries); what it did there is known, since every tried play was played out."""
    import snes_bot as SB
    R = load(files)
    sc = [SB.PLAYS["scale"][q] for q in ("out", "ax", "vx", "vin", "gx", "hand")]
    by = defaultdict(list)
    for r in R:
        by[(r["game"], r["f"])].append(r)

    def chance(rows, x):
        if not rows:
            return None
        near = sorted((sum(((r[i] - x[i]) / sc[i]) ** 2 for i in range(6)), r[6]) for r in rows)[:k]
        w = [(1 / (1 + d), g) for d, g in near]
        return (prior[0] + sum(wi * g for wi, g in w)) / (prior[0] + prior[1] + sum(wi for wi, _ in w))
    res = defaultdict(list)                    # rule -> (scored, the chance given)
    for half in (0, 1):
        train = defaultdict(list)
        for (g, _), v in by.items():
            if g % 2 != half:
                for r in v:
                    if r["tmpl"] is not None:
                        train[r["tmpl"]].append(r["x"] + [int(r["gf"] > 0)])
        for (g, _), v in by.items():
            if g % 2 != half:
                continue
            base = next((r for r in v if r["tmpl"] is None), None)
            tries = [r for r in v if r["tmpl"] is not None]
            if base is None or not tries:
                continue
            res["the bot as it is"].append((base["gf"] > 0, None))
            res["a tried play at random"].append((sum(r["gf"] > 0 for r in tries) / len(tries), None))
            fitbest = min(tries, key=lambda r: r["fit"])
            res["the nearest play by fit"].append((fitbest["gf"] > 0, None))
            scored = [(chance(train.get(r["tmpl"]), r["x"]), r) for r in tries]
            scored = [c for c in scored if c[0] is not None]
            if not scored:
                continue
            p, r = max(scored, key=lambda c: c[0])
            res["the play with the best chance"].append((r["gf"] > 0, p))
            for cut in (0.08, 0.12, 0.16, 0.20, 0.25, 0.30):
                res[f"best chance if {cut:.2f}+, else as it is"].append(((r if p >= cut else base)["gf"] > 0, p if p >= cut else None))
    print(f"{len(by)} moments, {len({g for g, _ in by})} games; scored within {WINDOW} frames, judged on the half not used:")
    for name, L in res.items():
        n = len(L)
        m = sum(float(x) for x, _ in L) / n
        used = sum(1 for _, p in L if p is not None)
        print(f"   {name:42s} {100 * m:5.1f}% +- {100 * (m * (1 - m) / n) ** 0.5:.1f} of {n}" + (f"   (a play started at {used})" if used and "if" in name else ""))
    L = [(p, x) for x, p in res["the play with the best chance"]]
    print("the best play's chance as given, against what it did:")
    for lo, hi in ((0, 0.08), (0.08, 0.12), (0.12, 0.16), (0.16, 0.2), (0.2, 0.3), (0.3, 1.01)):
        v = [x for p, x in L if lo <= p < hi]
        if v:
            print(f"   {lo:.2f}-{hi:.2f}: {sum(v):4d} of {len(v):5d} ({100 * sum(v) / len(v):4.1f}%)")


def variants(files):
    """Variants mode's report: each variant against the bot as it is at the same moments."""
    R = load(files)
    by = defaultdict(dict)
    for r in R:
        by[(r["game"], r["f"])][r["tmpl"]] = r
    names = sorted({r["tmpl"] for r in R if r["tmpl"] is not None})
    print(f"{len(by)} moments in {len({g for g, _ in by})} games, {WINDOW} frames each")
    for nm in [None] + names:
        L = [(v[nm], v[None]) for v in by.values() if nm in v and None in v]
        n = len(L)
        if not n:
            continue
        g = sum(a["gf"] > 0 for a, _ in L) / n
        diff = [(a["gf"] > 0) - (b["gf"] > 0) for a, b in L]
        md = sum(diff) / n
        sd = (sum((x - md) ** 2 for x in diff) / max(1, n - 1)) ** 0.5 / n ** 0.5
        ev = Counter()
        for a, _ in L:
            for k_, c in a["ev"].items():
                ev[k_] += c
        print(f"   {str(nm or 'the bot as it is'):28s} scored {100 * g:5.2f}%  less the bot {100 * md:+5.2f} +- {100 * sd:.2f}  shots {sum(a['sf'] for a, _ in L) / n:.2f}"
              f"  against {100 * sum(a['ga'] > 0 for a, _ in L) / n:.2f}%  " + ", ".join(f"{k_} {c / n:.2f}" for k_, c in sorted(ev.items()) if k_.startswith(("nn", "shot"))))


def value(out, files):
    t = defaultdict(list)
    for r in load(files):
        if r["tmpl"] is not None:
            t[r["tmpl"]].append([round(v, 1) if i != 2 and i != 3 else round(v, 2) for i, v in enumerate(r["x"])] + [int(r["gf"] > 0)])
    Path(out).write_text(json.dumps({str(k): v for k, v in sorted(t.items())}, separators=(",", ":")))
    print(f"{sum(len(v) for v in t.values())} tries of {len(t)} plays -> {out}")


if __name__ == "__main__":
    if sys.argv[1] == "variants":
        variants(sys.argv[2:])
    elif sys.argv[1] == "play":
        import os
        if os.environ.get("NHL94_PLAY_VARIANTS"):
            VARIANTS = [(k, v) for k, v in json.loads(os.environ["NHL94_PLAY_VARIANTS"]).items()]
        rest = sys.argv[5:]
        mins = float(rest[0]) if rest and rest[0].replace(".", "").isdigit() else 1e9
        import snes_bot_vs
        play(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), mins, snes_bot_vs.options(rest[-1]) if rest and not rest[-1].replace(".", "").isdigit() else None)
    elif sys.argv[1] == "report":
        report(sys.argv[2:])
    elif sys.argv[1] == "evaluate":
        evaluate(sys.argv[2:])
    else:
        value(sys.argv[2], sys.argv[3:])
