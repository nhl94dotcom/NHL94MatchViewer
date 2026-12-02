"""A Stanley Cup screen build (NOSE4Web, 2026-12-02: a new EASportsBGMap pointed at from PlayoffScreen only, $173D8, and a
new StanleyCupSprite, $173F6 / $FED32) against its own control: the same ROM with those three operands put back
(control), so every difference is the new pictures'.

control BUILD OUT.bin           the control ROM (its checksum put right)
cup ROM OUT.npz LEVEL           New Playoffs with gamelevel LEVEL (set in RAM until the screen opens: 0-3 = rounds 1-4): the
                                screen settled, then each page RIGHT and back LEFT; per page the picture, and which
                                pixels the background (CRAM row 3 and the backdrop), the cup (row 0's colours) and all
                                else draw, each found by changing those colours in the saved state and drawing again;
                                the tiles of VRAM, the colour memory, and 100 frames of the blinking colour (entry 33)
cupcmp BUILD.npz CONTROL.npz BG.png CUP.png     the background's and cup's pixels against the PNGs, all else against the control
route ROM OUT.npz               the other screens by the same presses: boot and attract (title, high scores), Game Setup,
                                the matchups' seven pages, play, the pause menu's items, records, shootout
route2 ROM OUT.npz matchups|names|shootout    those screens from a fresh power-on
routecmp BUILD.npz CONTROL.npz SHEET.png        every captured picture the same; a contact sheet"""
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_ot_check as G  # noqa: E402
from gen_score_logo_check import VRAM_AT  # noqa: E402
from gen_title_screen_check import sprites, state, tables  # noqa: E402

PTRS = {0x173D8: 0x54E24, 0x173F6: 0xF3098, 0xFED32: 0xF3098}
VBINT, VBLANK_PLAYOFF, LEVELW, CRAM_AT = 0xB03A, 0x17692, 0xCEEC, VRAM_AT + 0x10000
MENUITEM = 0xCF20


def grab(e):
    e.want_frame = True
    e.run(1)
    e.want_frame = False
    data, w, h, pitch = e.frame
    if getattr(e, "pixfmt", 0) == 2:
        a = np.frombuffer(data, np.uint16).reshape(h, pitch // 2)[:, :w].astype(int)
        return np.stack([a >> 13 & 7, a >> 8 & 7, a >> 2 & 7], -1).astype(np.uint8)
    a = np.frombuffer(data, np.uint8).reshape(h, pitch)[:, :w * 4].reshape(h, w, 4)
    return (a[..., 2::-1] >> 5).astype(np.uint8)


def control(src, dst):
    b = bytearray(Path(src).read_bytes())
    for at, v in PTRS.items():
        b[at:at + 4] = struct.pack(">I", v)
    s = sum(struct.unpack(f">{(len(b) - 0x200) // 2}H", bytes(b[0x200:]))) & 0xFFFF
    b[0x18E:0x190] = struct.pack(">H", s)
    Path(dst).write_bytes(b)


def drawn_by(e, st, entries):
    """The pixels that change when these colour-memory entries do (both ways from a saved state)."""
    out = []
    for v in (0x0000, 0x01FF):
        s = bytearray(st)
        for i in entries:
            s[CRAM_AT + 2 * i:CRAM_AT + 2 * i + 2] = struct.pack("<H", v)
        e.unserialize(bytes(s))
        out.append(grab(e))
    return (out[0] != out[1]).any(-1)


def cup(rom, out, level):
    import gen_round2_check as R
    from emu import Emu
    e = Emu(rom)
    G.to_setup(e, Path(out).parent)
    assert R.to_mode(e, 3), "New Playoffs not reached"
    e.run(4, hold=["START"])
    for _ in range(3000):
        e.setw(LEVELW, level)
        e.run(1)
        if e.w(VBINT) << 16 | e.w(VBINT + 2) == VBLANK_PLAYOFF:
            break
    else:
        raise SystemExit("playoff screen not reached")
    for _ in range(40):
        e.setw(LEVELW, level)
        e.run(8)
    d = dict(logochars=e.w(0xB016), smallfont=e.w(0xB012), arrows=e.w(0xB026), level=e.w(LEVELW))
    blink = []
    for _ in range(100):
        e.run(1)
        blink.append(state(e)[1][33])
    d["blink"] = blink
    pages = [("page0", None)] + [(f"right{k + 1}", "RIGHT") for k in range(level)] + [(f"left{k + 1}", "LEFT") for k in range(2 * level)]
    for name, key in pages:
        if key:
            e.run(4, hold=[key])
            e.run(150)
        st = bytes(e.serialize())
        vr, cram, reg, _ = state(e)
        tb = tables(reg)
        d[f"{name}_pic"] = grab(e)
        d[f"{name}_bg"] = drawn_by(e, st, list(range(48, 64)) + [0])
        d[f"{name}_text3"] = drawn_by(e, st, [49, 50])
        d[f"{name}_blink"] = drawn_by(e, st, [33])
        d[f"{name}_cup"] = drawn_by(e, st, range(1, 16))
        d[f"{name}_vram"], d[f"{name}_cram"] = vr.copy(), np.array(cram)
        d[f"{name}_winy"], d[f"{name}_sat"] = tb["winy"], np.array([[s["x"], s["y"], s["size"], s["tile"], s["pal"]] for s in sprites(vr, tb["SAT"])])
        e.unserialize(st)
    np.savez_compressed(out, **d)
    print(Path(rom).name, "level", d["level"], "cup tiles from", d["logochars"], "arrows from", d["arrows"], "pages", len(pages), flush=True)


def cupcmp(build, ctl, bgpng, cuppng):
    a, b = np.load(build), np.load(ctl)
    lv = lambda f: np.round(np.asarray(Image.open(f).convert("RGBA")).astype(float)[..., :3] / 255 * 7).astype(np.uint8)
    bg, cp = lv(bgpng), lv(cuppng)
    ca = np.asarray(Image.open(cuppng).convert("RGBA"))[..., 3] > 0
    bad = 0
    for name in [k[:-4] for k in a.files if k.endswith("_pic")]:
        p, q = a[name + "_pic"], b[name + "_pic"]
        mb, mc = a[name + "_bg"], a[name + "_cup"]
        text = a[name + "_text3"] & mb
        m = mb & ~mc
        wrong = m & (p != bg).any(-1)
        other = ~mb & ~mc
        o2 = ~b[name + "_bg"] & ~b[name + "_cup"]
        blk = a[name + "_blink"]
        diff = other & o2 & ~blk & (p != q).any(-1)
        txt = text & (p != q).any(-1)
        line = f"   {name}: background pixels {int(m.sum())}, unlike the PNG {int(wrong.sum())}"
        if wrong.any():
            y, x = np.nonzero(wrong)
            line += f" (x {x.min()}-{x.max()}, y {y.min()}-{y.max()}; {int((wrong & text).sum())} drawn with row 3's colours 1-2, of them unlike the control {int((wrong & txt & b[name + '_text3']).sum())})"
        sat = a[name + "_sat"]
        if len(sat) and sat[0][0] and mc.any():
            x0, y0 = int(sat[:, 0].min()) - 128, int(sat[:, 1].min()) - 128
            exp, vis = np.zeros_like(mc), np.zeros_like(p)
            for yy in range(144):
                for xx in range(64):
                    if ca[yy, xx] and 0 <= y0 + yy < 224 and 0 <= x0 + xx < 320:
                        exp[y0 + yy, x0 + xx], vis[y0 + yy, x0 + xx] = True, cp[yy, xx]
            w = exp & mc & (p != vis).any(-1)
            line += f"; cup at ({x0}, {y0}): drawn {int(mc.sum())}, the PNG's {int(exp.sum())}, missing {int((exp & ~mc).sum())}, extra {int((mc & ~exp).sum())}, wrong colour {int(w.sum())}"
            bad += int(w.sum()) + int((exp ^ mc).sum())
        line += f"; other layers {int(other.sum())} pixels (control {int(o2.sum())}), different {int(diff.sum())} (the blinking colour's {int(blk.sum())} left out, the same pixels {bool((blk == b[name + '_blink']).all())}), shape different {int((other != o2).sum())}"
        ra, rb = a[name + "_cram"], b[name + "_cram"]
        line += f"; CRAM rows 1-2 unlike the control {int((ra[16:48] != rb[16:48]).sum())} (33 blinks), row 3's 1-2 {'same' if (ra[49:51] == rb[49:51]).all() else 'DIFFERENT'}"
        n = int(a["arrows"]) + 6
        va, vb = a[name + "_vram"], b[name + "_vram"]
        line += f"; tiles 1-{n - 1} different {int((va[16:n * 16].reshape(-1, 16) != vb[16:n * 16].reshape(-1, 16)).any(1).sum())}"
        line += f"; VRAM $B000 on: words different {int((va[0x5800:] != vb[0x5800:]).sum())}, window's two rows {int((va[0x5800:0x5880] != vb[0x5800:0x5880]).sum())}, plane A {int((va[0x7000:] != vb[0x7000:]).sum())}"
        print(line)
    bl = lambda z: sorted({hex(int(v)) for v in z["blink"]})
    print("   blinking colour: build", bl(a), "control", bl(b), "same frames", bool((a["blink"] == b["blink"]).all()))


def route(rom, out):
    import gen_round2_check as R
    from emu import Emu
    names, pics = [], []

    def cap(e, n):
        names.append(n)
        pics.append(grab(e))

    def press(e, b, w=26):
        e.run(4, hold=[b])
        e.run(w)
    e = Emu(rom)
    for f in range(0, 9000, 150):                      # boot, title, high scores, demo: no presses
        e.run(149)
        cap(e, f"boot_{f:04d}")
    e.reset() if hasattr(e, "reset") else None
    e.core.retro_reset() if hasattr(e, "core") and hasattr(e.core, "retro_reset") else None
    G.to_setup(e, Path(out).parent)
    cap(e, "setup")
    setup = bytes(e.serialize())
    press(e, "START", 300)
    for k in range(7):
        cap(e, f"pre_{k}")
        press(e, "C", 90)
    G.into_play(e)
    e.run(120)
    cap(e, "play")
    press(e, "START", 120)
    cap(e, "pause")
    paused = bytes(e.serialize())
    for item in range(1, 10):
        e.unserialize(paused)
        for _ in range(30):
            if e.w(MENUITEM) == item:
                break
            press(e, "DOWN")
        else:
            continue
        press(e, "C", 300)
        cap(e, f"pause_item{item}")
        for b in ("C", "RIGHT"):
            press(e, b, 90)
            cap(e, f"pause_item{item}_{b}")
    e.unserialize(setup)                               # the shootout from Game Setup
    R.to_mode(e, 4)
    press(e, "START", 300)
    for k in range(8):
        cap(e, f"shootout_{k}")
        press(e, "START" if k % 2 else "C", 200)
    e.unserialize(setup)                               # User Records on: the records screens
    e.setw(0xD054, 1)
    press(e, "DOWN", 30)
    press(e, "UP", 30)
    press(e, "START", 300)
    for k in range(8):
        cap(e, f"records_{k}")
        press(e, "C" if k % 2 else "START", 200)
    h = max(p.shape[0] for p in pics)
    w = max(p.shape[1] for p in pics)
    arr = np.zeros((len(pics), h, w, 3), np.uint8)
    for i, p in enumerate(pics):
        arr[i, :p.shape[0], :p.shape[1]] = p
    np.savez_compressed(out, names=np.array(names), pics=arr)
    print(Path(rom).name, len(names), "pictures", flush=True)


def route2(rom, out, part):
    """One part a process, from power-on: matchups (seven pages), names (User Records on: the name entry screen),
    shootout (the intermission menu's Shootout SetUp, as gen_round2_check.shoot)."""
    import gen_round2_check as R
    from emu import Emu
    names, pics = [], []

    def cap(n):
        names.append(n)
        pics.append(grab(e))

    def press(b, w=60):
        e.run(4, hold=[b])
        e.run(w)
    e = Emu(rom)
    G.to_setup(e, Path(out).parent)
    cap("setup")
    if part == "shootout":
        R.to_mode(e, 4)
        press("START", 300)
        cap("menu")
        for k, b in enumerate(("DOWN", "C", "C", "DOWN", "C", "RIGHT", "START")):
            press(b, 120)
            cap(f"{k}_{b}")
    else:
        e.setw(0xD054, 0 if part == "names" else 1)
        press("START", 300)
        for k in range(12 if part == "names" else 8):
            cap(f"{part}_{k}")
            press("C", 120)
    np.savez_compressed(out, names=np.array(names), pics=np.stack([np.pad(x, ((0, 240 - x.shape[0]), (0, 320 - x.shape[1]), (0, 0))) for x in pics]))
    print(Path(rom).name, part, len(names), flush=True)


def routecmp(build, ctl, sheet):
    a, b = np.load(build), np.load(ctl)
    pa, pb, names = a["pics"], b["pics"], a["names"]
    d = [(str(n), int((x != y).any(-1).sum())) for n, x, y in zip(names, pa, pb) if (x != y).any()]
    print(Path(build).name, len(names), "pictures, different:", d or "none")
    keep, seen = [], set()
    for i, p in enumerate(pa):
        k = p[::4, ::4].tobytes()
        if k not in seen:
            seen.add(k)
            keep.append(i)
    from PIL import ImageDraw
    cols = 9
    im = Image.new("RGB", (cols * 164, (len(keep) + cols - 1) // cols * 126))
    dr = ImageDraw.Draw(im)
    for j, i in enumerate(keep):
        t = Image.fromarray((pa[i] * 36).astype(np.uint8)).resize((160, 112))
        im.paste(t, (j % cols * 164, j // cols * 126 + 12))
        dr.text((j % cols * 164, j // cols * 126), str(names[i]), fill=(255, 255, 0))
    im.save(sheet)


if __name__ == "__main__":
    mode, a = sys.argv[1], sys.argv[2:]
    if mode == "cup":
        cup(a[0], a[1], int(a[2]))
    else:
        {"control": control, "cupcmp": cupcmp, "route": route, "route2": route2, "routecmp": routecmp}[mode](*a)
