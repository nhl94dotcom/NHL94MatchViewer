"""NOSE4Web's shot map on NHL '95 (gen95_shot_map_check.py) opened in a pause during play: is the rink right after it?
(2026-12-19: on NHL '94 the map's blanking of plane A took the ice away; gen_shot_map_pause_check.py.) '95's map blanks
plane A and copies the window's 28 rows of 40 cells onto it.

  scenes ROM OUT    one computer game (5-minute periods, penalties on, the 3rd left level, so overtime): moments of play
        kept as states, at most about 35: puck loose, carried, shots in flight, 20-260 frames after a whistle, power
        plays, each period before and after its first shot
  penalty ROM OUT STATE   penalty shots given from a live state (gen95_group1_fixes_check.award): moments of the attempt
  pause ROM OUT     from every scene: START, then out again after nothing, after Game Stats, after Game Stats and 1, 2, 3
        and 37 frames more in the menu, and after the map (all its views, left by A). In the first frames of play: planes
        A and B, the window's cells, all video memory, the colours and registers; then 300 frames' pictures
  report OUT ...
One emulator a process."""
import json
import random
import sys
from collections import Counter
from pathlib import Path

import numpy as np

import gen95_shot_map_check as M
from gen_qr_check import Sys95 as S, goto95, image, key, pads_off, settle
from gen_score_logo_check import VRAM_AT

PUCK = M.BASE + 0x80 * 14
PUCKC, C1P, C2P, BA_PS = 0xB3C2, 0xBF44, 0xBF46, 0xBEF8
FRAMES = 300


def skaters(e):
    return [sum(e.b(M.BASE + 0x80 * (s + i) + 0x35) != 0xFF for i in range(6)) for s in (0, 6)]


def video(e):
    st = e.serialize()
    reg = st[VRAM_AT + 0x10100:VRAM_AT + 0x10118]
    return np.frombuffer(st[VRAM_AT:VRAM_AT + 0x10000], "<u2").copy(), bytes(st[VRAM_AT + 0x10000:VRAM_AT + 0x10080]), reg


def plane_at(reg):
    """Byte addresses of plane A, the window and plane B, and a plane's cells across and down."""
    n = {0: 32, 1: 64, 3: 128}
    return (reg[2] & 0x38) << 10, (reg[3] & 0x3E) << 10, (reg[4] & 7) << 13, n[reg[16] & 3], n[reg[16] >> 4 & 3]


def scenes(rom, out):
    import lowload
    lowload.gentle()
    out.mkdir(parents=True, exist_ok=True)
    e = M.start_game(rom, None)
    pads = (e.w(S.CONT1), e.w(S.CONT2))
    info, count = [], {}
    f = stopped = shotf = still = 0
    last = None

    def keep(kind, cap):
        if count.get(kind, 0) < cap:
            count[kind] = count.get(kind, 0) + 1
            name = f"{kind}_{count[kind]}"
            (out / f"{name}.state").write_bytes(e.serialize())
            info.append(dict(name=name, gsp=e.w(M.GSP), clock=e.w(M.CLOCK), n=e.w(M.LOG), skaters=skaters(e), f=f))
    while f < 60 * 60 * 40:
        g, c = e.w(M.GSP), e.w(M.CLOCK)
        menu = e.b(M.SF12) & 1
        if g >= 4 or (g == 3 and count.get("p4_shot") and count.get("p4_late")):
            break
        if not M.paused(e) and not e.w(M.GMODE) & 0x1000:
            here = sum((k >> 3 & 3) == min(g, 3) for _, _, k in M.entries(e)[1])
            if f % 60 == 0 and c > 4:
                pads_off(e, S)
            if M.in_play(e):
                stopped = 0
                if not here and 0 < c < (600 if g == 3 else 300) - 3:
                    keep(f"p{g + 1}_noshot", 1)
                if here:
                    keep(f"p{g + 1}_shot", 1)
                if here > 4:
                    keep(f"p{g + 1}_late", 1)
                if f % 500 == 0 and g == 0:
                    keep("carried" if e.w(PUCKC) < 12 else "loose", 3)
                sk = skaters(e)
                if min(sk) < 6 and max(sk) == 6 and f % 300 == 0:
                    keep("pp", 3)
                shotf = shotf + 1 if e.b(M.SFLAGS2) & 0x10 else 0
                if shotf in (3, 9, 16):
                    keep(f"flight{shotf}", 3)
            else:
                stopped += 1
                if stopped in (20, 70, 150, 260):
                    keep(f"whistle{stopped}", 3)
            done = {0: count.get("p1_late") and count.get("flight9", 0) >= 2 and count.get("whistle70", 0) >= 2,
                    1: count.get("p2_late"), 2: count.get("p3_late") and (count.get("pp") or c < 40)}.get(g)
            if done and c > 4 and M.in_play(e):
                e.setw(M.CLOCK, 3)
            if g == 2 and c < 30:                       # level, so overtime
                for a in (M.HOME, M.AWAY):
                    e.setw(a + 0xC, 2)
        if c <= 4 or menu:
            e.setw(S.CONT1, pads[0])
            e.setw(S.CONT2, pads[1])
        still = still + 1 if c == last else 0
        last = c
        e.run(1, hold=["C" if menu else "START"] if still > 900 and still % 900 < 4 else [])
        f += 1
        if f % 3000 == 0:
            lowload.breathe()
    (out / "scenes.json").write_text(json.dumps(info, indent=1))
    print(len(info), "scenes:", ", ".join(f"{x['name']}({x['gsp'] + 1}/{x['clock']}s n{x['n']} {x['skaters']})" for x in info))


def penalty(rom, out, state):
    import lowload
    import gen95_group1_fixes_check as G
    from emu import Emu
    lowload.gentle()
    out.mkdir(parents=True, exist_ok=True)
    e, base, info = Emu(rom), Path(state).read_bytes(), []
    for i in range(10):
        if sum(x["name"].startswith("start") for x in info) >= 3:
            break
        r = G.award(e, base, random.Random(5000 + 97 * i))
        if r is None:
            print(i, "no award")
            continue

        def keep(kind):
            (out / f"{kind}_{i}.state").write_bytes(e.serialize())
            info.append(dict(name=f"{kind}_{i}", gsp=e.w(M.GSP), clock=e.w(M.CLOCK), n=e.w(M.LOG), flags=hex(e.w(BA_PS)),
                             skaters=skaters(e)))
        e.run(60)
        keep("awarded")
        if G.run_until(e, lambda: e.w(BA_PS) & G.UNDERWAY, 3000) is None:
            print(i, "no attempt")
            continue
        keep("start")
        sh = e.w(G.BA_SKTR)
        print(i, "shooter", sh, "carry after", G.run_until(e, lambda: e.w(PUCKC) == sh, 1500))
        for k, name in ((10, "carry10"), (50, "carry60"), (60, "carry120")):
            e.run(k)
            if e.w(BA_PS) & G.UNDERWAY:
                keep(name)
        print("   ended", G.run_until(e, lambda: not e.w(BA_PS) & G.UNDERWAY, 1500))
    (out / "scenes.json").write_text(json.dumps(info, indent=1))
    print(info)


def pads_on(e):
    """Pad 1 home, pad 2 away, each given the skater nearest the puck (else the goalie)."""
    e.setw(S.CONT1, 1)
    e.setw(S.CONT2, 2)
    s16 = M.signed
    px, py = s16(e.w(PUCK)), s16(e.w(PUCK + 0x14))
    for s, v in ((0, C1P), (6, C2P)):
        ks = [k for k in range(s, s + 6) if e.b(M.BASE + 0x80 * k + 0x35) != 0xFF]
        ks = [k for k in ks if e.b(M.BASE + 0x80 * k + 0x35)] or ks
        if not ks:
            continue
        at = lambda k: M.BASE + 0x80 * k                # noqa: E731
        best = min(ks, key=lambda k: (s16(e.w(at(k))) - px) ** 2 + (s16(e.w(at(k) + 0x14)) - py) ** 2)
        for k in range(s, s + 6):
            e.setb(at(k) + 0x62, e.b(at(k) + 0x62) & ~8 | (8 if k == best else 0))
        e.setw(v, best)


def pause(e, limit=900):
    for k in range(limit):
        if M.paused(e):
            settle(e, 400, 30)
            if M.paused(e):                             # (as a penalty shot starts the first pause closes itself)
                return k
        if k % 16 == 15:
            pads_on(e)
        e.run(1, hold=["START"] if k % 16 < 10 else [])
    return None


def page(e, line):
    goto95(e, 1, line)
    e.run(4, hold=["C"])
    return settle(e, 1200, 30)


def leave(e, button="A"):
    e.run(4, hold=[button])
    return settle(e, 900, 30)[1]


def resume(e):
    e.run(2, hold=["START"])
    f = 0
    while M.paused(e) and f < 600:
        e.run(1)
        f += 1
    assert not M.paused(e), "still paused"
    r = dict(f=f, keys=[], clk=[], ims={})
    for k in range(FRAMES):
        im = image(e)
        r["keys"].append(key(im))
        r["clk"].append(e.w(M.CLOCK))
        if k in (2, 40):
            r[f"v{k}"] = video(e)
            r["ims"][k] = im
    r["log"] = M.entries(e)[1]
    return r


def against(x, y):
    """Play after the map (y) against play after something else (x): cells that differ in the first frames, pictures."""
    o = {}
    for k in (2, 40):
        (v, c, r), (w, d, q) = x[f"v{k}"], y[f"v{k}"]
        a, wi, b, across, down = plane_at(r)
        cells = across * down
        pa, qa = v[a // 2:a // 2 + cells], w[a // 2:a // 2 + cells]
        bad = np.nonzero(pa != qa)[0]
        o[k] = dict(plane_a=len(bad), seen=int((bad % across < 40).sum()), off=int((bad % across >= 40).sum()),
                    plane_b=int((v[b // 2:b // 2 + cells] != w[b // 2:b // 2 + cells]).sum()),
                    window=int((v[wi // 2:wi // 2 + cells] != w[wi // 2:wi // 2 + cells]).sum()),
                    vram=int((v != w).sum()), colours=c == d, regs=[i for i in range(len(r)) if r[i] != q[i]])
    same = [i == j for i, j in zip(x["keys"], y["keys"])]
    return dict(o, same=sum(same), first=next((i for i, s in enumerate(same) if not s), None), clock=x["clk"] == y["clk"],
                log=x["log"] == y["log"])


def run_pause(rom, out):
    import lowload
    from emu import Emu
    lowload.gentle()
    e = Emu(rom)
    d = out / "pause"
    d.mkdir(exist_ok=True)
    rows = []
    for sc in json.loads((out / "scenes.json").read_text()):
        name = sc["name"]
        e.unserialize((out / f"{name}.state").read_bytes())
        pads_on(e)
        r = dict(name=name, presses=pause(e))
        if r["presses"] is None:
            r["error"] = "no pause there"
            rows.append(r)
            print(name, r["error"], flush=True)
            continue
        base = e.serialize()
        v, _, reg = video(e)
        r.update(n=e.w(M.LOG), clock=e.w(M.CLOCK), skaters=skaters(e), ps=hex(e.w(BA_PS)), reg_menu=[hex(x) for x in reg[:19]])
        got = {"plain": resume(e)}
        got["plain"]["reg"] = None
        lines = None
        e.unserialize(base)
        lines = M.tab_items(e, 1)
        r["lines"] = lines
        smap = lines[-1]
        for w in (0, 1, 2, 3, 37):
            e.unserialize(base)
            _, im = page(e, 1)                           # (line 0 is Resume Game)
            assert M.paused(e) and e.w(M.CLOCK) == r["clock"], "not a page"
            if w == 0:
                im.save(d / f"{name}_stats.png")
                r["reg_stats"] = [hex(x) for x in video(e)[2][:19]]
            leave(e, "START")                           # (A, B and C do nothing on Game Stats)
            e.run(w)
            got[f"stats{w}"] = resume(e)
        e.unserialize(base)
        goto95(e, 1, smap)
        before = settle(e, 200, 10)[1]
        _, im = page(e, smap)
        im.save(d / f"{name}_map.png")
        r["reg_map"] = [hex(x) for x in video(e)[2][:19]]
        views = [e.w(M.LOG + 10)]
        for _ in range(6):
            e.run(4, hold=["RIGHT"])
            settle(e, 600, 15)
            views.append(e.w(M.LOG + 10))
            if views[-1] == 0:
                break
        r["views"] = views
        r["menu_back"] = key(leave(e)) == key(before)
        got["map"] = resume(e)
        r["reg_play"] = [hex(x) for x in got["map"]["v2"][2][:19]]
        r["frames_to_play"] = {t: g["f"] for t, g in got.items()}
        r["map"] = {t: against(g, got["map"]) for t, g in got.items() if t != "map"}
        r["control"] = {t: against(got["stats0"], got[t]) for t in ("plain", "stats1", "stats2", "stats3", "stats37")}
        for t in ("stats0", "map"):
            got[t]["ims"][40].save(d / f"{name}_play_{t}.png")
        rows.append(r)
        m = r["map"]["stats0"][2]
        print(name, "presses", r["presses"], "lines", lines, "views", views, "menu", r["menu_back"], "| frame 2 against Game Stats:", m,
              "| same of", FRAMES, {t: x["same"] for t, x in r["map"].items()}, "control", {t: x["same"] for t, x in r["control"].items()}, flush=True)
        (out / "pause.json").write_text(json.dumps(rows, indent=1))
        lowload.breathe()


def report(outs):
    for o in outs:
        R = json.loads((Path(o) / "pause.json").read_text())
        ok = [r for r in R if "map" in r]
        print(f"\n{o}: {len(R)} moments, {len(ok)} paused; no pause {[r['name'] for r in R if 'error' in r]}")
        print("  moments", dict(Counter(r["name"].rsplit("_", 1)[0] for r in ok)), "menu back", sum(r["menu_back"] for r in ok),
              "views", dict(Counter(str(r["views"]) for r in ok)))
        for k in ("2", "40"):
            for t in ("stats0", "plain"):
                m = [r["map"][t][k] for r in ok]
                c = [r["control"]["plain" if t == "stats0" else "stats37"][k] for r in ok]
                print(f"  frame {k}: map against {t}: plane A differs in {sum(x['plane_a'] > 0 for x in m)} (cells {sorted(x['plane_a'] for x in m)[-4:]}, seen "
                      f"{sum(x['seen'] > 0 for x in m)}, off {sum(x['off'] > 0 for x in m)}), B {sum(x['plane_b'] > 0 for x in m)}, window {sum(x['window'] > 0 for x in m)}, "
                      f"VRAM {sorted(x['vram'] for x in m)[-4:]}, colours same {sum(x['colours'] for x in m)}, registers {Counter(str(x['regs']) for x in m)}"
                      f" | control: A {sum(x['plane_a'] > 0 for x in c)}, B {sum(x['plane_b'] > 0 for x in c)}, VRAM {sorted(x['vram'] for x in c)[-4:]}")
        best = {r["name"]: max((x["same"], t) for t, x in r["map"].items()) for r in ok}
        ctl = {r["name"]: max((x["same"], t) for t, x in r["control"].items()) for r in ok}
        print("  all frames the same as after one of the others:", sum(b[0] == FRAMES for b in best.values()), "the rest", {n: b for n, b in best.items() if b[0] < FRAMES})
        print("  Game Stats' own against its controls:", sum(b[0] == FRAMES for b in ctl.values()))


def main():
    a = sys.argv[1:]
    if a[0] == "scenes":
        scenes(a[1], Path(a[2]))
    elif a[0] == "penalty":
        penalty(a[1], Path(a[2]), a[3])
    elif a[0] == "pause":
        run_pause(a[1], Path(a[2]))
    else:
        report(a[1:])


if __name__ == "__main__":
    main()
