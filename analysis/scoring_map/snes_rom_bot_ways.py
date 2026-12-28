"""The SNES ROM bot by every way into a game and out of it, and at penalty shots (docs/ROM_BOT_PLAN.md step 8). Builds by
snes_rom_bot_build.py; the ways by presses from power-on, as a person makes them.

python snes_rom_bot_ways.py way ROM OUT_FOLDER demo|exhibition|two|playoffs|shootout|level0..level4|pause|leave
  -> a line of what was found (is the bot on, its team, its level, decisions made, its presses, the controllers' teams) and pictures
python snes_rom_bot_ways.py shots ROM OUT.jsonl N defend|shoot [bot|cpu]: penalty shots, awarded as snes_bot_penshot_test.py does"""
import json
import os
import random
import sys
from pathlib import Path

import lowload
import menu_shots as M
import snes_bot_run as R
import snes_rom_bot_check as K
from paths import RUNS
from snes_60fps_cvc import CLOCKSTOP, Mem, computer_only

ON, TEAM, OUT, COUNT, LEVEL = 0xC1D0, 0xC1D2, 0xC1D6, 0xC1D8, None
MENU = 0xC1F0                                        # Game Setup's Difficulty
TMP = RUNS / "x_tmp_snes_ways"


def state(m, own, level):
    on = K.word(m, ON) == K.KEY
    return dict(on=on, team=K.word(m, TEAM) if on else None, level=K.word(m, level) if on else None, count=K.word(m, COUNT) if on else None,
                cont=[m.w(R.CONT1TEAM + 2 * k) for k in range(5)], gsp=m.w(R.GSP), clock=m.w(R.CLOCK))


def way(rom, out, name):
    lowload.gentle()
    Path(out).mkdir(parents=True, exist_ok=True)
    level = json.load(open(Path(rom).with_suffix(".json")))["addr"]["level"]
    e = M.emulator(rom)
    m = Mem(e, rom)
    look = lambda: state(m, None, level)
    go = lambda s: M.play(e, s, Path(out))
    found = {}
    def on_ice(tag, frames=2400, hold2=()):
        """The opening screens passed, then `frames` of play watched."""
        for _ in range(14):
            c = m.w(R.CLOCK)
            e.run(200)
            if m.w(CLOCKSTOP) == 0 and m.w(R.CLOCK) != c:
                break
            e.run(4, hold=["START"])
            e.run(60)
        c0, pressed = K.word(m, COUNT), 0
        for f in range(frames):
            e.run(1, hold2=list(hold2))
            pressed += int(K.word(m, ON) == K.KEY and K.word(m, OUT) != 0)
            if f % 4 == 0:
                lowload.breathe()
        found[tag] = dict(look(), decided=(K.word(m, COUNT) - c0) & 0xFFFF, pressed=pressed)
        go(f"S:{name}_{tag}")
    go({"1": "w900", "title": "w1500 START w240"}.get(os.environ.get("NHL94_SNES_NO_INTRO"), "w1500 START w240 START w240"))   # (1: a ROM that starts at Game Setup; title: at the title)
    if name == "demo":
        for _ in range(60):                          # the setup screen left alone goes over to a demo game
            e.run(240)
            if m.w(R.CLOCK) and m.w(CLOCKSTOP) == 0:
                break
        for f in range(1500):
            e.run(1)
        found["demo"] = look()
        go(f"S:{name}")
    elif name.startswith("level"):
        go("DOWN*11")
        for _ in range(12):                          # (a press can be lost)
            if K.word(m, MENU) == int(name[5:]):
                break
            go("RIGHT")
        found["menu"] = K.word(m, MENU)
        go(f"S:{name}_menu START w240 START w240 START w240")
        on_ice("play")
    elif name in ("exhibition", "two", "pause", "leave"):
        go("START w240")
        if name == "two":                            # pad 2 moves its icon to the team pad 1 hasn't
            for _ in range(2):
                e.run(4, hold2=["RIGHT"])
                e.run(30)
            go(f"S:{name}_select")
        go("START w240 START w240")
        on_ice("play")
        if name in ("pause", "leave"):
            c = K.word(m, COUNT)
            go(f"START w120 S:{name}_paused")
            found["paused"] = dict(look(), decided=(K.word(m, COUNT) - c) & 0xFFFF, out=K.word(m, OUT), joy2=K.word(m, 0x6778))
            if name == "pause":
                go("START w60")
                on_ice("resumed", 1200)
            else:                                    # to the last item of the pause list, and yes
                for k in range(16):
                    go("DOWN")
                go(f"S:{name}_list A w60 S:{name}_ask")
                go(f"DOWN w20 S:{name}_yes A w600 S:{name}_after")
                found["left"] = look()
                go("START w240 START w240 START w240")                       # and a second game from there
                on_ice("again", 1200)
    elif name in ("playoffs", "shootout"):
        go(f"RIGHT*{2 if name == 'playoffs' else 4} S:{name}_menu START w300 S:{name}_1 START w300 S:{name}_2 START w300 S:{name}_3")
        on_ice("play")
    print(json.dumps(dict(way=name, **found)), flush=True)


def shots(rom, out, n, case, variant="bot", *_):
    global PHASE
    PHASE = json.load(open(Path(rom).with_suffix(".json")))["addr"]["phase"]
    import snes_bot_penshot_test as P
    lowload.gentle()
    e, m = K.begin(rom, 40 + n)
    if K.word(m, ON) != K.KEY:
        sys.exit("the bot isn't on")
    bot = K.word(m, TEAM) // 2
    rnd = random.Random(9000 + 17 * n)
    for _ in range(rnd.randrange(500, 2000)):
        K.alone(m)
        e.run(1)
    for _ in range(2000):                            # on to open play
        K.alone(m)
        if P.playing(m) and m.w(CLOCKSTOP) == 0 and m.w(P.PUCKC) < 0x8000:
            break
        e.run(1)
    st = e.serialize()
    for i in range(6):
        e.unserialize(st)
        side = bot if case == "shoot" else 1 - bot
        ks, ds = range(6 * side, 6 * side + 6), range(6 - 6 * side, 12 - 6 * side)
        who = lambda q: next((k for k in q if m.w(P.PLAYERPAD + 2 * k) < 0x8000 and m.w(P.POSITION + 2 * k)), None) \
            or next(k for k in q if m.w(P.POSITION + 2 * k) == 4 or m.w(P.POSITION + 2 * k))
        shooter, fouler = who(ks), who(ds)
        if case == "shoot" and m.w(P.PLAYERPAD + 2 * shooter) >= 0x8000:
            print("the bot's pad has no skater here: the computer would take the shot")
            return
        if variant == "cpu":
            computer_only(m)
        pp = m.w(P.PLAYERPAD + 2 * shooter)
        for a, v in ((P.BA_SKTR, 2 * shooter), (P.PSPAD, pp if pp < 0x8000 and variant == "bot" else 0xFFFF), (P.PENBUF, fouler << 8 | 0x24), (P.PENBUF + 2, 0),
                     (P.GMCLOCK, 0), (P.GMODE, m.w(P.GMODE) & ~0x000C)):
            m.setw(a, v)
        for _ in range(3000):
            e.run(1)
            if m.w(P.PSLIVE) and not m.w(P.GMCLOCK):
                break
        else:
            print("no attempt")
            continue
        m.setw(R.SEED, rnd.getrandbits(16) or 1)
        m.setw(R.SEED + 2, rnd.getrandbits(16) or 1)
        per = lambda: sum(m.w(R.GOALS_P + 4 * p + 2 * side) for p in range(3))
        g, c, presses = per(), K.word(m, COUNT), 0
        for f in range(1500):
            e.run(1)
            presses += int(K.word(m, OUT) != 0)
            if "--show" in sys.argv and i < 2 and f % 15 == 0:
                s16 = lambda v: v - 0x10000 if v & 0x8000 else v
                gk = next(k for k in ds if m.w(P.POSITION + 2 * k) == 0)
                at = lambda k: (s16(m.w(P.XPOS + 2 * k)), s16(m.w(P.YPOS + 2 * k)))
                print(f"{case} {i} f{f:4d} shooter {shooter} {at(shooter)} pad {s16(m.w(P.PLAYERPAD + 2 * shooter))} puck {at(14)} carrier {s16(m.w(P.PUCKC))} "
                      f"goalie {at(gk)} pad {s16(m.w(P.PLAYERPAD + 2 * gk))} bot's buttons {K.word(m, OUT):3d} decided {(K.word(m, COUNT) - c) & 0xFFFF} "
                      f"stop {m.w(CLOCKSTOP)} flags {m.w(R.SFLAGS):04x} phase {K.word(m, PHASE)}")
            if per() != g or not m.w(P.PSLIVE):
                break
        e.run(60)
        r = dict(n=n, i=i, case=case, variant=variant, goal=per() > g, frames=f, decided=(K.word(m, COUNT) - c) & 0xFFFF, presses=presses)
        with open(out, "a") as h:
            h.write(json.dumps(r) + "\n")
        lowload.breathe()


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "way":
        way(a[1], a[2], a[3])
    else:
        shots(a[1], a[2], int(a[3]), a[4], *a[5:])
