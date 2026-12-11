"""NOSE4Web's SNES 1-on-1 build in play (2026-12-11; line data only: LD, RD, LW and RW empty in every line set of every
team, the goalie, centre and extra attacker as retail; no code changed). For the SNES bot's deke tuning, and NOSE4Web's
three questions: what happens when the only skater goes to the box; faceoffs, line changes and pulling the goalie with
one skater; the screens that assume more skaters (not here: menu_shots.py).

  python snes_1on1_check.py play ROM OUT FIRST LAST [cvc]     whole games (snes_bot_run.game: the bot on pad 1, or the
        computer against itself), and every 30 frames the skaters and goalies on the ice by team (position not $FF),
        the clock, its stop flag, the game flags, the score, the penalty buffer; a line a game in OUT.jsonl
  python snes_1on1_check.py report OUT.jsonl ...

Environment as snes_bot_run (NHL94_SNES_SDEKE etc.)."""
import json
import sys
from collections import Counter
from pathlib import Path

import snes_bot_run as R
from snes_60fps_cvc import CLOCK, CLOCKSTOP, GOALS_P, GSP

POS, PEN_BUFFER, SFLAGS = 0x0F43, 0x15DE, 0x15D8


class Watch:
    """The emulator as snes_bot_run sees it, every 30th frame recorded."""

    def __init__(self, e, rom):
        self.e, self.n, self.tl = e, 0, []
        self.mem = R.Mem(e, rom)

    def __getattr__(self, k):
        return getattr(self.e, k)

    def run(self, frames=1, hold=(), **kw):
        r = self.e.run(frames, hold=hold, **kw)
        self.n += frames
        if self.n % 30 < frames:
            w = self.mem.w
            pos = [w(POS + 2 * k) & 0xFF for k in range(12)]
            sk = [sum(1 for k in range(t * 6, t * 6 + 6) if pos[k] not in (0, 0xFF)) for t in (0, 1)]
            gk = [sum(1 for k in range(t * 6, t * 6 + 6) if pos[k] == 0) for t in (0, 1)]
            pens = [w(PEN_BUFFER + s) for s in range(0, 16, 2)]
            self.tl.append(dict(f=self.n, gsp=w(GSP), clock=w(CLOCK), stop=w(CLOCKSTOP), sflags=w(SFLAGS), sk=sk, gk=gk,
                                pos=pos, goals=[sum(w(GOALS_P + 4 * p + 2 * t) for p in range(3)) for t in (0, 1)],
                                pens=[p for p in pens if p & 0xFF]))
        return r


def play(rom, out, first, last, cvc):
    import menu_shots as M
    made = M.emulator
    holder = {}

    def emulator(r):
        holder["w"] = Watch(made(r), r)
        return holder["w"]
    R.M.emulator = emulator
    for n in range(first, last + 1):
        rec = R.game(rom, n, cvc=cvc)
        tl = holder["w"].tl
        rec["tl"] = tl
        with open(out, "a") as f:
            f.write(json.dumps(rec) + "\n")
        summary(rec)


def summary(r):
    tl = r["tl"]
    live = [x for x in tl if not x["stop"] and x["gsp"] < 3 and not x["sflags"] & 0x0801]
    sk = Counter(tuple(x["sk"]) for x in live)
    gk = Counter(tuple(x["gk"]) for x in live)
    run, longest = 0, 0
    for a, b in zip(tl, tl[1:]):
        run = run + 30 if (a["clock"] == b["clock"] and a["gsp"] == b["gsp"] and a["gsp"] < 3) else 0
        longest = max(longest, run)
    zero = [x for x in live if 0 in x["sk"]]
    print(f"game {r['game']} {'cvc' if r['cvc'] else 'bot'}: done {r['done']}, frames {r['frames']}, goals {r['goals']},"
          f" shots {r['shots']}, penalties {r['penalties']}, calls {len(r['calls'])} "
          f"({Counter(c['code'] for c in r['calls']).most_common()})")
    print(f"   skaters on the ice in play (home, away): {sk.most_common(6)}; goalies {gk.most_common(4)}")
    print(f"   a team with no skater in play: {len(zero)} samples; longest clock standstill {longest} frames")
    if zero:
        x = zero[0]
        print(f"   first: frame {x['f']}, period {x['gsp']}, clock {x['clock']}, positions {x['pos']}, pens {x['pens']}")


def report(paths):
    for p in paths:
        for line in Path(p).read_text().splitlines():
            summary(json.loads(line))


if __name__ == "__main__":
    a = sys.argv
    if a[1] == "play":
        play(a[2], a[3], int(a[4]), int(a[5]), len(a) > 6 and a[6] == "cvc")
    else:
        report(a[2:])
