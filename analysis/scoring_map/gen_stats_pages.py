"""Every page of Game Stats and Player Stats photographed late in a computer game (Genesis NHL '94): for ROMs with pages of their own or with
NOSE4Web's extra ones. python gen_stats_pages.py ROM OUT GAME   (teams: NHL94_CVC_MATCHUPS; NHL94_ONE_START=1 for the 2025 Edition)
Writes the pictures, a sheet (OUT/sheet.png) and the two teams' count blocks as the pause opened (OUT/blocks.bin: $C6CE and $CA32, then $E800-$EFFF)."""
import sys
from pathlib import Path

from PIL import Image

import gen_34_teams_check as T
import gen_speed_patch_check as S
import lowload
from emu import Emu


def main(rom, out, game):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    e, game = Emu(rom), int(game)
    S.begin(e, game, "cpu")
    st = [0, None]
    for f in range(60000):
        h1, _ = S.drive(e, f, game, "cpu", st)
        e.run(1, hold=h1)
        if f % 400 == 0:
            lowload.breathe()
        if e.w(0xC466) == 2 and e.w(0xC468) < 60 and not e.b(0xFFF7) and st[0] == 0:
            break
    e.setw(0xC328, 1)
    assert T.paused(e), "no pause menu"
    raw = bytes(e.b(a) for a in range(0xC6CE, 0xCD96)) + bytes(e.b(a) for a in range(0xE800, 0xF000))
    (out / "blocks.bin").write_bytes(raw)
    base, pics = e.serialize(), []

    def shot(name):
        e.screenshot(out / f"{name}.png")
        pics.append((name, Image.open(out / f"{name}.png").convert("RGB")))

    for item, name, key, n in ((4, "game", "DOWN", 12), (5, "players", "RIGHT", 18), (6, "scoring", "DOWN", 1), (7, "penalty", "DOWN", 1), (13, "period", "RIGHT", 3)):
        e.unserialize(base)
        e.run(2)
        if not T.to_item(e, item):
            print("line", item, "not reached")
            continue
        T.press(e, "C", 260)
        last = None
        for k in range(n):
            shot(f"{name}_{k:02d}")
            if last is not None and pics[-1][1].tobytes() == last:
                pics.pop()
                break
            last = pics[-1][1].tobytes()
            T.press(e, key, 80)
    cols = 6
    sheet = Image.new("RGB", (324 * cols, 228 * -(-len(pics) // cols)), "white")
    for i, (_, p) in enumerate(pics):
        sheet.paste(p, (324 * (i % cols), 228 * (i // cols)))
    sheet.save(out / "sheet.png")
    print(len(pics), "pages, score", e.w(0xC6DA), e.w(0xCA3E))


if __name__ == "__main__":
    main(*sys.argv[1:])
