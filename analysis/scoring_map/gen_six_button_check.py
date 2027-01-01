"""The 2025 Edition's six-button pad and its Auto / Manual Goalie pause line (Genesis, 32 teams, 2027-01-01): Y takes the goalie as a second B press
does. The same presses from the same moments on two ROMs.

  states ROM OUT.pkl GAME        a game with a person at home pressing at random; a state kept every 300 frames of play (at most 24)
  play ROM IN.pkl OUT.json       from each: every press plan below for 90 frames; which skaters pad 1 has, frame by frame, and the pads' words
  compare A.json B.json          the plans with the same answer, and how often Y gave pad 1 the goalie
  line ROM IN.pkl OUT            the pause menu's goalie line pressed: what it says and $D05A / $D05C
NHL94_ONE_START=1 for this ROM (gen_ot_check.to_setup); NHL94_CVC_MATCHUPS the teams."""
import json
import pickle
import sys
import zlib

import gen_speed_patch_check as S
import lowload
from emu import PAD, Emu
from rom_bot_check import presses

SIX = {**PAD, "X": 10, "Y": 9, "Z": 11, "MODE": 2}
T = lambda a, b, *k: [(a, b, k)]
PLANS = {"nothing": [], "Y": T(0, 4, "Y"), "Y held": T(0, 40, "Y"), "B": T(0, 4, "B"), "B twice": T(0, 4, "B") + T(10, 14, "B"), "Y twice": T(0, 4, "Y") + T(30, 34, "Y"),
         "Y, down": T(0, 4, "Y") + T(4, 40, "DOWN"), "B then Y": T(0, 4, "B") + T(10, 14, "Y"), "X": T(0, 4, "X"), "Z": T(0, 4, "Z"), "MODE": T(0, 4, "MODE"), "C": T(0, 4, "C"), "A": T(0, 4, "A")}


class Six(Emu):
    PAD = SIX


def six(rom):
    e = Six(rom)
    for p in (0, 1):
        e.lib.retro_set_controller_port_device(p, 0x201)
    return e


def states(rom, out, game):
    lowload.gentle()
    e, game = six(rom), int(game)
    S.begin(e, game, "one")
    st, keep, last = [0, None], [], -999
    for f in range(24000):
        h1, _ = S.drive(e, f, game, "one", st)
        e.run(1, hold=h1)
        if f - last >= 300 and not e.b(0xFFF7) and not e.b(0xC2EE) & 1 and st[0] == 0 and e.w(0xB04A + 14 * 128 + 0x60) >> 8 == 0 and not h1:
            keep.append(zlib.compress(e.serialize(), 1))
            last = f
            if len(keep) == 24:
                break
    pickle.dump(keep, open(out, "wb"))
    print(len(keep), "states", flush=True)


def play(rom, src, out):
    lowload.gentle()
    e, rows = six(rom), []
    e.run(5)
    for n, z in enumerate(pickle.load(open(src, "rb"))):
        r = {}
        for name, plan in PLANS.items():
            e.unserialize(zlib.decompress(z))
            e.run(8)
            t = []
            for f in range(90):
                e.run(1, hold=[b for a, z1, k in plan if a <= f < z1 for b in k])
                t.append(("".join(format(k, "X") for k in range(12) if e.b(0xB04A + 128 * k + 0x62) & 8), e.w(0xBF06), e.b(0xBEF6)))
            r[name] = t
        rows.append(dict(r=r, owner=e.b(0xB04A + 14 * 128 + 0x61)))
        lowload.breathe()
    json.dump(rows, open(out, "w"))


def compare(a, b):
    a, b = json.load(open(a)), json.load(open(b))
    goalie = lambda t: any("5" in x[0] for x in t)
    for p in PLANS:
        same = [all(x[0] == y[0] for x, y in zip(u["r"][p][:60], v["r"][p][:60])) for u, v in zip(a, b)]
        print(f"{p:9s} same skaters for 60 frames {sum(same)} of {len(same)}; pad 1 has the goalie at some point {sum(goalie(u['r'][p]) for u in a)} / {sum(goalie(v['r'][p]) for v in b)}"
              + ("" if all(same) else "; parts at " + str([next(i for i in range(60) if u['r'][p][i][0] != v['r'][p][i][0]) for u, v, s in zip(a, b, same) if not s])))


def line(rom, src, out):
    """Pause, the goalie line pressed once (then a second time from the same moment), the menu left, and the presses played."""
    import gen_34_teams_check as T34
    lowload.gentle()
    e, out = six(rom), __import__("pathlib").Path(out)
    out.mkdir(parents=True, exist_ok=True)
    e.run(5)
    goalie = lambda: next((k for k in range(6) if e.b(0xB04A + 128 * k + 0x35) == 0), None)
    for times in (0, 1, 2):
        took, held, n, words = {p: 0 for p in ("nothing", "Y", "B twice", "B then Y")}, 0, 0, set()
        for i, z in enumerate(pickle.load(open(src, "rb"))[::3]):
            e.unserialize(zlib.decompress(z))
            e.run(8)
            if not T34.paused(e):
                print("state", i, "no pause menu")
                continue
            last = None                                 # the list's last line: 14, or 15 when Timeout is offered
            while e.w(T34.ITEM) != last:
                last = e.w(T34.ITEM)
                T34.press(e, "DOWN", 16)
            for _ in range(times):
                T34.press(e, "C", 40)
            if i == 0:
                e.screenshot(out / f"line_{times}.png")
            words.add((e.w(0xD05A), e.w(0xD05C)))
            T34.to_item(e, 0)
            T34.press(e, "C", 4)
            for _ in range(600):
                if not e.b(0xFFF7):
                    break
                e.run(1)
            if e.b(0xFFF7):
                print("state", i, "play did not resume")
                continue
            e.run(20)
            n += 1
            at = e.serialize()
            for p in took:
                e.unserialize(at)
                has = False
                for f in range(90):
                    e.run(1, hold=[b for a, z1, k in PLANS[p] if a <= f < z1 for b in k])
                    g = goalie()
                    has |= g is not None and bool(e.b(0xB04A + 128 * g + 0x62) & 8)
                took[p] += has
        print(f"pressed {times}: $D05A/$D05C {sorted(words)}; of {n} moments, pad 1 has the goalie at some point: {took}", flush=True)


if __name__ == "__main__":
    dict(states=states, play=play, compare=compare, line=line)[sys.argv[1]](*sys.argv[2:])
