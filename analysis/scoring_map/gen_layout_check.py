"""Two builds of the same Genesis ROM hack with the code at other addresses (rom_bot_layout.py against ROM Bot 4.2 with fixes): the same presses on
each from power-on, what is on screen and in the game's memory compared. One ROM a process:

  title ROM OUT          no presses, 7,000 frames: the opening, the title with all its credits, the demo's start; every 10th frame
  menu ROM OUT MODE      Game Setup in play mode MODE (0 to 4): DOWN through every line and up again, RIGHT and LEFT on each; after every press the
                         picture and the option words (the Difficulty line's too)
  game ROM OUT SEED [bot]   a whole game, the computer on both sides (bot: pad 1 at home without a press, the bot away), line changes on: scores,
                         clock, places of all skaters and the puck every 30 frames, a picture every 300
  tour ROM OUT HOME VISITOR   gen_34_teams_check.py's tour of every screen, with the same dice before each START (its own compare after)
  compare OUT_A OUT_B    step by step; the first step that differs, and how many
python gen_layout_check.py ..."""
import hashlib
import json
import sys
from pathlib import Path

import gen_ot_check as G
import lowload
from emu import Emu

OPTIONS, LEVEL = [0xD046 + 2 * k for k in range(12)] + [0xD422], 0xEAE6
SEED, CONT = 0xD066, (0xC328, 0xC32A)


class Log:
    def __init__(self, e, out):
        self.e, self.out, self.rows = e, out, []

    def add(self, what, words=(), picture=True, keep=False):
        f = self.out / f"{len(self.rows):05d}.png"
        h = ""
        if picture:
            self.e.screenshot(f)
            h = hashlib.md5(f.read_bytes()).hexdigest()
        self.rows.append([what, h, list(words)])


def title(e, log):
    for f in range(0, 7000, 10):
        e.run(10)
        log.add(f)


def menu(e, log, mode):
    G.to_setup(e, log.out)
    e.run(200)

    def press(b, what):
        e.setl(SEED, 0x2545F491 + len(log.rows))             # the same dice on both: playoff opponents are drawn
        e.run(4, hold=[b])
        e.run(26)
        log.add(f"{what} {b}", [e.w(a) for a in OPTIONS] + [e.w(LEVEL)])
    for _ in range(8):
        if e.w(G.PLAYMODE) == mode:
            break
        press("RIGHT", "to the mode")
    for k in range(12):
        press("DOWN", f"down {k}")
        for b in ("RIGHT", "RIGHT", "LEFT"):
            press(b, f"down {k}")
    for k in range(7):                                       # every value of the last line
        press("RIGHT", f"last {k}")
    for k in range(12):
        press("UP", f"up {k}")
        if e.w(G.PLAYMODE) == mode and k < 8:
            press("LEFT", f"up {k}"), press("RIGHT", f"up {k}")
    lowload.breathe()


def game(e, log, seed, bot):
    G.to_setup(e, log.out)
    e.setw(G.PERLEN, 0), e.setw(0xD058, 0), e.setw(0xD056, 2)
    G.into_play(e)
    e.setl(SEED, 0x2545F491 * seed & 0xFFFFFFFF)
    for f in range(0, 60000, 30):
        if not bot:
            for a in CONT:
                e.setw(a, 0)
            for k in range(12):
                e.setb(0xB04A + 128 * k + 0x62, e.b(0xB04A + 128 * k + 0x62) & ~8)
        e.run(26)
        e.run(4, hold=["START"] if e.b(G.SCREEN) and f % 240 == 0 else [])
        places = [e.w(0xB04A + 128 * k + o) for k in range(15) for o in (0, 0x14)]
        log.add(f, [e.w(G.GSP), e.w(G.CLOCK), e.w(G.HMGOALS), e.w(G.AWGOALS), e.b(G.SCREEN)] + places, f % 300 == 0)
        if f % 3000 == 0:
            lowload.breathe()
        if e.w(G.GSP) >= 4:
            break


def compare(a, b):
    from PIL import Image
    a, b = Path(a), Path(b)
    x, y = (json.loads((p / "log.json").read_text()) for p in (a, b))
    pic = [i for i, (p, q) in enumerate(zip(x, y)) if p[1] != q[1]]
    mem = [i for i, (p, q) in enumerate(zip(x, y)) if p[2] != q[2]]
    print(f"{a.name}: {len(x)} and {len(y)} steps; pictures that differ {len(pic)}, words that differ {len(mem)}"
          + "".join(f"; first {k}: {x[v[0]][0]}" for k, v in (("picture", pic), ("words", mem)) if v), "| the end:", x[-1][2][:14], y[-1][2][:14])
    for i in pic[:3]:
        p, q = (Image.open(d / f"{i:05d}.png").convert("RGB") for d in (a, b))
        s = Image.new("RGB", (p.width + q.width + 8, max(p.height, q.height)), "white")
        s.paste(p, (0, 0)), s.paste(q, (p.width + 8, 0))
        s.save(b.parent / f"differs_{b.name}_{i:05d}.png")


def main():
    if sys.argv[1] == "compare":
        return compare(*sys.argv[2:])
    mode, rom, out, a = sys.argv[1], sys.argv[2], Path(sys.argv[3]), sys.argv[4:]
    out.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    if mode == "tour":
        import gen_34_teams_check as T
        plain = Emu.run

        def run(self, n=1, hold=(), **k):
            if "START" in hold or "C" in hold:
                self.setl(SEED, 0x2545F491)
            return plain(self, n, hold=hold, **k)
        Emu.run = run
        return T.tour(rom, out, int(a[0]), int(a[1]))
    e = Emu(rom)
    log = Log(e, out)
    if mode == "title":
        title(e, log)
    elif mode == "menu":
        menu(e, log, int(a[0]))
    else:
        game(e, log, int(a[0]), "bot" in a)
    (out / "log.json").write_text(json.dumps(log.rows))


if __name__ == "__main__":
    main()
