"""SNES one-timers with NOSE4Web's shots on aim, paired (2026-12-23; NOSE4Web: one-timer goals 6 on retail against 1
on NHL94_shots_on_aim.smc in 6 computer games each: chance, or does the perfect path do something to one-timers?).

  collect ROM OUT GAMES [FIRST]  computer games on ROM (snes_ot_goal_check.start, seeded by the game's number): while a
                                 skater is in a one-timer swing (SPA $EF6E / $F020) the last few frames are kept in
                                 memory; when his team's one-timer count (tmOneTimers $17D6) rises, the state from
                                 BACK frames before is saved (OUT/states/g<n>_<i>.state, at most CAP in all) with
                                 its game, period and clock in OUT/states.jsonl
  play ROM OUT SEEDS             every saved moment played on ROM from SEEDS random seeds ($0792 / $0794 set at
                                 the load): the strike (the frame after tmOneTimers rises: the puck's x / y speed), where it
                                 crosses the goal line of the net it heads for (y +-259: x and height), and whether
                                 either score rose within 150 frames -> OUT/play_<rom stem>.jsonl
  report OUT A.jsonl B.jsonl     the two ROMs side by side: goals, crossings inside the net (|x| < 17, height < 13),
                                 at the posts / crossbar (|x| 17-21, or height 13-17 inside), wide or over, never
                                 reached the line (saved or blocked short of it); per moment, how many different
                                 release speeds the seeds gave (1: the shot went where aimed every time); and the
                                 moments' goals on one ROM against the other (pairs)

One ROM a process. The ROMs differ only in the option's two bytes, so a retail state loads on the build. Gentle."""
import json
import sys
from collections import Counter
from pathlib import Path

import lowload
from snes_60fps_cvc import CLOCK, GSP, SEED, Mem, computer_only
from snes_ot_goal_check import start

SPA, PFTEAM, TMONETIMERS = 0x11A3, 0x1503, 0x17D6
XPOS, YPOS, XVEL, YVEL, PUCKZ, PUCKC = 0x0D55, 0x0DB7, 0x0EC3, 0x0EE3, 0x0DF9, 0x0AD9
SCORE = 0x178E                     # home, away words
PUCK = 14
SWINGS = (0xEF6E, 0xF020)          # retail's one-timer swing animations
BACK, CAP, LINE = 4, 120, 259


def s16(v):
    return v - 0x10000 if v >= 0x8000 else v


def collect(rom, out, games, first):
    out.mkdir(parents=True, exist_ok=True)
    (out / "states").mkdir(exist_ok=True)
    tmp = out / "_boot"
    tmp.mkdir(exist_ok=True)
    saved = sum(1 for _ in (out / "states").glob("*.state"))
    for n in range(first, first + games):
        e, m = start(rom, n, tmp)
        ring, f, still, last, i = [], 0, 0, None, 0
        ot = [m.w(TMONETIMERS), m.w(TMONETIMERS + 2)]
        while m.w(GSP) < 3 and f < 60 * 60 * 40 and saved < CAP:
            if f % 300 == 0:
                computer_only(m)
                if f % 3600 == 0:
                    lowload.breathe()
            if f % 60 == 0:
                c = m.w(CLOCK)
                still = still + 1 if c == last else 0
                last = c
            swinging = any(m.w(SPA + 2 * k) in SWINGS for k in range(12))
            ring = (ring + [e.serialize()])[-BACK:] if swinging else []
            e.run(1, hold=["START"] if still >= 8 and f % 60 < 4 else [])
            f += 1
            now = [m.w(TMONETIMERS), m.w(TMONETIMERS + 2)]
            if now != ot and ring:
                name = f"g{n:02d}_{i:03d}"
                (out / "states" / f"{name}.state").write_bytes(ring[0])
                with (out / "states.jsonl").open("a") as fh:
                    fh.write(json.dumps({"name": name, "game": n, "frame": f, "period": m.w(GSP), "clock": m.w(CLOCK),
                                         "team": 0 if now[0] != ot[0] else 1}) + "\n")
                i += 1
                saved += 1
            ot = now
        print(json.dumps({"game": n, "frames": f, "saved": saved}), flush=True)
        if saved >= CAP:
            break


def play_one(e, m, state, seed):
    e.unserialize(state)
    m.setw(SEED, seed >> 16 or 1)
    m.setw(SEED + 2, seed & 0xFFFF or 1)
    score0 = m.w(SCORE) + m.w(SCORE + 2)
    ot0 = (m.w(TMONETIMERS), m.w(TMONETIMERS + 2))
    rel, cross, goal, sign, prev, struck = None, None, False, 0, None, None
    for f in range(150 + 3 * BACK):
        e.run(1)
        px, py, pz = s16(m.w(XPOS + 2 * PUCK)), s16(m.w(YPOS + 2 * PUCK)), s16(m.w(PUCKZ))
        if rel is None:                            # the strike: the frame after the one-timer count rises
            if struck is None and (m.w(TMONETIMERS), m.w(TMONETIMERS + 2)) != ot0:
                struck = f
            elif struck is not None:
                vx, vy = s16(m.w(XVEL + 2 * PUCK)), s16(m.w(YVEL + 2 * PUCK))
                rel, sign, prev = [f, vx, vy], (1 if vy > 0 else -1), (px, py, pz)
            elif f >= 3 * BACK:
                break
            continue
        if m.w(SCORE) + m.w(SCORE + 2) != score0:
            goal = True
            break
        if cross is None and prev[1] * sign < LINE <= py * sign:
            cross = [px, pz]
        prev = (px, py, pz)
        if cross is not None and f > rel[0] + 120:
            break
    return {"rel": rel, "cross": cross, "goal": goal}


def play(rom, out, seeds):
    from menu_shots import emulator
    e = emulator(rom)
    m = Mem(e, rom)
    rows = [json.loads(x) for x in (out / "states.jsonl").read_text().splitlines()]
    dst = out / f"play_{Path(rom).stem}.jsonl"
    done = {json.loads(x)["name"] for x in dst.read_text().splitlines()} if dst.exists() else set()
    for r in rows:
        if r["name"] in done:
            continue
        state = (out / "states" / f"{r['name']}.state").read_bytes()
        res = [play_one(e, m, state, (0x2545F491 * (s + 1) + 0x9E37) & 0xFFFFFFFF) for s in range(seeds)]
        with dst.open("a") as fh:
            fh.write(json.dumps({"name": r["name"], "shots": res}) + "\n")
        lowload.breathe()
    print("played", len(rows), "moments", flush=True)


def kind(s):
    if s["goal"]:
        return "goal"
    if s["rel"] is None:
        return "no release"
    if s["cross"] is None:
        return "short of the line"
    x, z = abs(s["cross"][0]), s["cross"][1]
    if x < 17 and z < 13:
        return "in the net's frame, no goal"
    if x < 22 and z < 18:
        return "post / crossbar"
    return "wide / over"


def report(out, files):
    per = []
    for f in files:
        rows = {json.loads(x)["name"]: json.loads(x)["shots"] for x in Path(f).read_text().splitlines()}
        per.append(rows)
        c = Counter(kind(s) for shots in rows.values() for s in shots)
        speeds = Counter(len({tuple(s["rel"][1:]) for s in shots if s["rel"]}) for shots in rows.values())
        n = sum(c.values())
        print(f"== {Path(f).name}: {len(rows)} moments, {n} shots")
        for k in ("goal", "in the net's frame, no goal", "post / crossbar", "wide / over", "short of the line", "no release"):
            print(f"   {k:28s} {c[k]:5d} ({100 * c[k] / max(1, n):.1f}%)")
        print("   different release speeds per moment:", dict(sorted(speeds.items())))
    if len(per) == 2:
        common = sorted(set(per[0]) & set(per[1]))
        a = [sum(s["goal"] for s in per[0][k]) for k in common]
        b = [sum(s["goal"] for s in per[1][k]) for k in common]
        d = [y - x for x, y in zip(a, b)]
        mean = sum(d) / len(d)
        sd = (sum((v - mean) ** 2 for v in d) / max(1, len(d) - 1)) ** 0.5
        print(f"pairs: {len(common)} moments; goals {sum(a)} against {sum(b)}; per moment {mean:+.3f} "
              f"+- {sd / len(d) ** 0.5:.3f} (second minus first); moments scoring on only one: "
              f"{sum(x > 0 and y == 0 for x, y in zip(a, b))} / {sum(y > 0 and x == 0 for x, y in zip(a, b))}")


if __name__ == "__main__":
    lowload.gentle()
    cmd = sys.argv[1]
    if cmd == "collect":
        collect(sys.argv[2], Path(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]) if len(sys.argv) > 5 else 0)
    elif cmd == "play":
        play(sys.argv[2], Path(sys.argv[3]), int(sys.argv[4]))
    else:
        report(Path(sys.argv[2]), sys.argv[3:])
