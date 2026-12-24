"""How much time a SNES SA-1 build has to spare (docs/ROM_BOT_PLAN.md, the SNES bot in the ROM): a scratch build of the SA-1 source whose
updateplayers job first wastes a set time on the SA-1 CPU (BurnTest / BurnN, a loop of 5 cycles; 136 turns a raster line), a computer game
played with it, and the TV frames in which no game frame began (late ones: gameframes $1D6D not moving while the clock runs). In Snes9x, whose
SA-1 runs at full speed whatever the SNES CPU reads: the disassembly's own count in Mesen is the stricter one (docs/SA1.md there).

python snes_spare_time.py ROM SYM OUT.jsonl LINES [FRAMES] [GAME]     one amount, one process
python snes_spare_time.py report OUT.jsonl ..."""
import json
import sys
from collections import defaultdict
from pathlib import Path

import lowload
from paths import RUNS
from snes_60fps_cvc import CLOCK, CLOCKSTOP, computer_only
from snes_bot_run import setup

GAMEFRAMES, PER_LINE = 0x1D6D, 136


def main(rom, sym, out, lines, frames=6000, n=0):
    lowload.gentle()
    at = next(l.split()[0] for l in open(sym) if l.split()[1:] == ["BurnN"])
    b, a = bytearray(Path(rom).read_bytes()), int(at[:2], 16) - 0x80 << 15 | int(at[3:], 16) - 0x8000
    b[a:a + 2] = (int(lines) * PER_LINE).to_bytes(2, "little")
    d = RUNS / "spare_time"
    d.mkdir(parents=True, exist_ok=True)
    mine = d / f"burn_{lines}_{n}.sfc"
    mine.write_bytes(b)
    e, m, _ = setup(str(mine), int(n))
    computer_only(m)
    was, late, live, runs, run = m.w(GAMEFRAMES), 0, 0, defaultdict(int), 0
    for k in range(int(frames)):
        e.run(1)
        if k % 60 == 0:
            computer_only(m)
        g = m.w(GAMEFRAMES)
        if m.w(CLOCKSTOP) == 0 and m.w(CLOCK):
            live += 1
            if g == was:
                late, run = late + 1, run + 1
            elif run:
                runs[run] += 1
                run = 0
        was = g
        if k % 600 == 0:
            lowload.breathe()
    with open(out, "a") as f:
        f.write(json.dumps(dict(lines=int(lines), game=int(n), live=live, late=late, runs=dict(runs))) + "\n")


def report(files):
    by = defaultdict(list)
    for f in files:
        for l in open(f):
            q = json.loads(l)
            by[q["lines"]].append(q)
    for k, v in sorted(by.items()):
        live, late = sum(q["live"] for q in v), sum(q["late"] for q in v)
        print(f"{k:4d} lines wasted a frame: {late} of {live} TV frames late, {100 * late / max(1, live):.2f}%", [q["runs"] for q in v][:2])


if __name__ == "__main__":
    report(sys.argv[2:]) if sys.argv[1] == "report" else main(*sys.argv[1:])
