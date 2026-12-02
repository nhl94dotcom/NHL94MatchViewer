"""The Stanley Cup screen and the matchups screen: room for a league's own background (Genesis NHL '94, 2026-12-02,
for NOSE4Web: EASportsBGMap importable, as GameSetUpMap).

PlayoffScreen (New Playoffs, START from Game Setup: VBint = VBlank_Playoff) and ScoutingReport (START again: VBint =
vb2, the Ron Barr picture drawn) are each captured once settled, from the core's saved state
(gen_score_logo_check.VRAM_AT): the VDP registers and tables (planes A / B / window, the sprite table, the scroll
table), every name-table cell and the sprite chain, the colour memory, and the game's own start-tile variables
(ram94.asm, addresses from the build's listing). Each piece's tiles: the start the code stored (smallfontchars,
ExtraChars, logochars, homepicchars, vispicchars, BigFontchars, smallfont2chars, framercset, hoticonchars,
coldiconchars) and its count (a picture's compressed tiles carry their count at +8; the background's start is the d4
dobitmap was given: the piece before it ends there). For each piece: the tile range, which planes' cells or sprites
use it, and the (palette row, colour) pairs its cells draw with (colour 0 is see-through). Then the room: the first
VDP table above the background's first tile, less what loads after the background (the cup's tiles on the playoff
screen; Ron Barr, the hot and cold icons on the matchups screen).

python gen_cup_screen_check.py ROM OUT"""
import json
import struct
import sys
from collections import defaultdict
from pathlib import Path

from PIL import Image

import gen_ot_check as G
import gen_round2_check as R
from emu import Emu
from gen_title_screen_check import cells, sprites, state, tables, tile_cols

V = dict(BigFontchars=0xB010, smallfontchars=0xB012, smallfont2chars=0xB014, logochars=0xB016, framercset=0xB01E,
         ExtraChars=0xB026, printa=0xB02C, VBint=0xB03A, playoffspritey=0xB8B0, homepicchars=0xD430,
         vispicchars=0xD432, hoticonchars=0xDEE4, coldiconchars=0xDEE6)
VBLANK_PLAYOFF, VB2 = 0x17692, 0x15E4C
EASPORTSBG, STANLEYCUP, RONBARR = 0x54E24, 0xF3098, 0xB389C


def rl(rom, a):
    return struct.unpack(">I", rom[a:a + 4])[0]


def rw(rom, a):
    return struct.unpack(">H", rom[a:a + 2])[0]


def picture(rom, img):
    """A dobitmap picture: palette (4 rows), map (w, h, words) and the tile count at +8."""
    pal, mp = img + rl(rom, img), img + rl(rom, img + 4)
    w, h = rw(rom, mp), rw(rom, mp + 2)
    words = [rw(rom, mp + 4 + 2 * i) for i in range(w * h)]
    return dict(w=w, h=h, count=rw(rom, img + 8) & 0x7FFF, packed=bool(rw(rom, img + 8) & 0x8000),
                maxtile=max(x & 0x7FF for x in words),
                pal_rows=[[rw(rom, pal + 32 * r + 2 * i) for i in range(16)] for r in range(4)],
                map_pals=sorted({x >> 13 & 3 for x in words}))


def anim(rom, a):
    """A sprite .anim (StanleyCup.anim): +0 the palette's offset (16 colours), +4 the frame list's, +8 the tile count
    (bit 15: packed), the tiles from +10."""
    pal = a + rl(rom, a)
    return dict(count=rw(rom, a + 8) & 0x7FFF, packed=bool(rw(rom, a + 8) & 0x8000), palette_at=f"+${rl(rom, a):X}",
                frames_at=f"+${rl(rom, a + 4):X}", palette=[f"${rw(rom, pal + 2 * i):03X}" for i in range(16)])


def capture(e, rom, out, name):
    vr, cram, reg, _ = state(e)
    tb = tables(reg)
    ram = {k: e.w(a) for k, a in V.items() if k not in ("VBint",)}
    planes = {}
    for p in ("A", "B", "W"):
        w, h = (tb["wwidth"], 32) if p == "W" else (tb["pw"], tb["ph"])
        planes[p] = (tb[p], w, h, cells(vr, tb[p], w, h))
    spr = sprites(vr, tb["SAT"])
    use = defaultdict(lambda: defaultdict(set))        # tile -> where -> (pal row, colour) pairs
    for p, (base, w, h, cs) in planes.items():
        for i, c in enumerate(cs):
            t, pal = c & 0x7FF, c >> 13 & 3
            for col in tile_cols(vr, t):
                use[t][p].add((pal, col))
    for s in spr:
        n = ((s["size"] >> 2 & 3) + 1) * ((s["size"] & 3) + 1)
        for t in range(s["tile"], s["tile"] + n):
            for col in tile_cols(vr, t):
                use[t]["sprite"].add((s["pal"], col))
    e.want_frame = True
    e.run(1)
    e.want_frame = False
    e.screenshot(out / f"{name}.png")
    return dict(tables={k: (f"${v:04X}" if isinstance(v, int) and k in ("A", "W", "B", "SAT", "HS") else v) for k, v in tb.items()},
                tables_raw=tb, ram=ram, cram=cram, sprites=spr, use=use, vr=vr)


def piece_report(cap, pieces):
    """pieces: [(name, first, count)] -> per piece: planes / sprites using it, (row, colour) pairs."""
    out = []
    for name, first, n in pieces:
        where, pairs = set(), set()
        for t in range(first, first + n):
            for w, ps in cap["use"].get(t, {}).items():
                where.add(w)
                pairs |= {p for p in ps if p[1] != 0}
        out.append(dict(piece=name, tiles=f"{first}-{first + n - 1}", count=n, shown_on=sorted(where),
                        rows_colours={r: sorted(c for rr, c in pairs if rr == r) for r in sorted({r for r, _ in pairs})}))
    return out


def room(cap, bg_first, after):
    tb = cap["tables_raw"]
    tabs = sorted((v >> 5, k) for k, v in tb.items() if k in ("A", "W", "B", "SAT", "HS") and v and v >> 5 > bg_first)
    limit, what = tabs[0] if tabs else (0x800, "end of VRAM")
    return dict(first_table_above=f"{what} at tile {limit} (${limit << 5:04X})", after_background=after,
                max_background_tiles=limit - bg_first - after)


def main():
    rom_path, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    rom = rom_path.read_bytes()
    bg, cup, ron = picture(rom, EASPORTSBG), anim(rom, STANLEYCUP), picture(rom, RONBARR)
    e = Emu(str(rom_path))
    G.to_setup(e, out)
    R.to_mode(e, 3)
    e.run(4, hold=["START"])
    rep = dict(background=dict((k, v) for k, v in bg.items() if k != "pal_rows"), background_palette=bg["pal_rows"],
               cup=cup, ronbarr={k: v for k, v in ron.items() if k != "pal_rows"})
    # the playoff screen
    for f in range(3000):
        e.run(1)
        if (e.w(V["VBint"]) << 16 | e.w(V["VBint"] + 2)) == VBLANK_PLAYOFF:
            break
    e.run(240)
    cap = capture(e, rom, out, "playoff")
    ram = cap["ram"]
    cup_first = ram["logochars"]
    bg_first = cup_first - bg["count"]
    arrows_first = ram["ExtraChars"]
    pieces = [("small font (AddSmallFont)", ram["smallfontchars"], arrows_first - ram["smallfontchars"]),
              ("arrows (Arrowsmap)", arrows_first, bg_first - arrows_first),
              ("background (EASportsBGMap)", bg_first, bg["count"]),
              ("Stanley Cup (StanleyCupSprite)", cup_first, cup["count"])]
    if ram["smallfontchars"] > 1:
        pieces.insert(0, ("team blocks and below", 1, ram["smallfontchars"] - 1))
    rep["playoff"] = dict(tables=cap["tables"], ram=ram, sprites=cap["sprites"][:8],
                          cram=[f"${c:03X}" for c in cap["cram"]], pieces=piece_report(cap, pieces),
                          room=room(cap, bg_first, cup["count"]))
    # the matchups screen
    e.run(4, hold=["START"])
    for f in range(4000):
        e.run(1)
        if (e.w(V["VBint"]) << 16 | e.w(V["VBint"] + 2)) == VB2 and e.w(V["coldiconchars"]) and e.w(V["coldiconchars"]) != ram["coldiconchars"]:
            break
    e.run(300)
    cap2 = capture(e, rom, out, "matchups")
    r2 = cap2["ram"]
    framer_n = None
    bg2_first = None
    # the background follows the framer tiles; Ron Barr follows the background; the hot icon follows Ron Barr
    ron_first = r2["hoticonchars"] - ron["count"]
    bg2_first = ron_first - bg["count"]
    pieces2 = [("home picture", r2["homepicchars"], 36), ("visitors picture", r2["vispicchars"], 36),
               ("big font", r2["BigFontchars"], r2["smallfontchars"] - r2["BigFontchars"]),
               ("small font", r2["smallfontchars"], r2["smallfont2chars"] - r2["smallfontchars"]),
               ("small font 2", r2["smallfont2chars"], r2["framercset"] - r2["smallfont2chars"]),
               ("frames (Framer)", r2["framercset"], bg2_first - r2["framercset"]),
               ("background (EASportsBGMap)", bg2_first, bg["count"]),
               ("Ron Barr (RonBarrMap)", ron_first, ron["count"]),
               ("hot icon", r2["hoticonchars"], r2["coldiconchars"] - r2["hoticonchars"])]
    hi = max((t for t, w in cap2["use"].items() if w), default=0)
    pieces2.append(("cold icon and after", r2["coldiconchars"], max(1, hi - r2["coldiconchars"] + 1)))
    rep["matchups"] = dict(tables=cap2["tables"], ram=r2, cram=[f"${c:03X}" for c in cap2["cram"]],
                           pieces=piece_report(cap2, pieces2),
                           room=room(cap2, bg2_first, ron["count"] + (r2["coldiconchars"] - r2["hoticonchars"]) + max(1, hi - r2["coldiconchars"] + 1)),
                           highest_tile_shown=hi)
    (out / "report.json").write_text(json.dumps(rep, indent=1, default=lambda o: sorted(o) if isinstance(o, set) else str(o)))
    for scr in ("playoff", "matchups"):
        print(f"== {scr}: tables {rep[scr]['tables']}")
        for p in rep[scr]["pieces"]:
            print(f"   {p['piece']}: tiles {p['tiles']} ({p['count']}), on {p['shown_on']}, rows/colours {p['rows_colours']}")
        print("   room:", rep[scr]["room"])


if __name__ == "__main__":
    main()
