"""NOSE4Web's Shot Map in the pause menu during play (NHL '94 Genesis, 2026-12-19; the map itself: gen_shot_map_check.py).
Pausemode's two lists (Pausemode_mlist at $7D1A, PauseText2 at $7D42 and TimeoutMenu's at $9D82) point to copies with
"Shot Map" last; a shootout's list ($7D2E) is the game's own.

  scenes ROM OUT   one computer game (5-minute periods, penalties on; each period's clock cut short once it has given
        its moments, the 3rd left level, so overtime) and moments of play kept as states, at most about 40: before any
        shot, puck loose, carried, shots in flight, after whistles, power plays, each period before and after its first shot
  penalty ROM OUT STATE   moments of penalty shots instead (awarded as in ps_fixes_test.py from a live state), for pause
  pause ROM OUT    from every scene: START, then out again after (a) nothing, (b) Game Stats, (c) Game Stats and 37 frames
        more in the menu, (d) Shot Map, (e) Shot Map, its views, and Game Stats. The menu after the map against before,
        the views offered against the log; then 600 frames of play side by side: pictures, the 64 KB of work RAM, video
        memory, colours, the sound, the clock, and the shot log with the last shot settled (also against no pause at all)
  list ROM ORIGINAL OUT   every line of the menu down and up on the build and the original, pictures compared
  timeout ROM OUT  a timeout from the pause menu for each side by each pad, Shot Map in that pause and in later ones
  screens ROM OUT  Instant Replay and Edit Lines after the map in the same pause against the same without the map
  shootout ROM OUT the Shootout mode's pause menu: its list and lines
One emulator a process."""
import json
import sys
from pathlib import Path

import numpy as np

from gen_shot_map_check import CLOCK, GMODE, GSP, HOME, AWAY, LOG, colours, entries, open_map, start
from gen_qr_check import Sys94 as S, image, key, pads_off, press, settle

SFLAGS, SF2, MENULIST, SCREEN, RNG = 0xC2EC, 0xC2EE, None, 0xFFF7, 0xD066
PUCK = 0xB04A + 0x80 * 14


def paused(e):
    return bool(e.w(SFLAGS) & 0x100)


def live(e):
    return e.b(SCREEN) == 0 and not e.w(GMODE) & 0x1000 and not paused(e)


def ram(e):
    return np.array([e.w(a) for a in range(0, 0x10000, 2)], dtype=np.uint16)


def skaters(e):
    return [sum(e.b(0xB04A + 0x80 * (s + i) + 0x35) != 0xFF for i in range(6)) for s in (0, 6)]


def scenes(rom, out):
    import lowload
    lowload.gentle()
    out.mkdir(parents=True, exist_ok=True)
    e = start(rom, out, 0)
    ids, info, count = S.ids(e), [], {}
    still = f = stopped = 0
    pend = last = None
    shotf, notes, n_was = 0, [], 0

    def keep(kind, cap):
        if count.get(kind, 0) >= cap:
            return
        count[kind] = count.get(kind, 0) + 1
        name = f"{kind}_{count[kind]}"
        (out / f"{name}.state").write_bytes(e.serialize())
        info.append(dict(name=name, gsp=e.w(GSP), clock=e.w(CLOCK), n=e.w(LOG), skaters=skaters(e), f=f))
    while f < 60 * 60 * 40:
        ours = S.ids(e) == ids and not S.highlight(e)
        g, c, n = e.w(GSP), e.w(CLOCK), e.w(LOG)
        if g >= 4 or (g == 3 and count.get("p4_shot") and count.get("p4_late")):
            break
        if n > n_was:
            notes += [bool(e.w(GMODE) & 0x100), S.highlight(e)]
        n_was = n
        if ours and live(e):
            here = sum((x[3] >> 3 & 3) == min(g, 3) for x in [(0, 0, 0, k) for _, _, k in entries(e)[1]])
            stop = e.w(GMODE) & 0x100
            if f % 60 == 0:
                pads_off(e, S)
            if not stop:
                stopped = 0
                if not here and 0 < c < (600 if g == 3 else 300) - 3:
                    keep(f"p{g + 1}_noshot", 1)
                if here:
                    keep(f"p{g + 1}_shot", 1)
                if here > 4:
                    keep(f"p{g + 1}_late", 1)
                if f % 500 == 0 and g == 0:
                    keep("loose" if e.b(PUCK + 0x60) else "carried", 3)
                sk = skaters(e)
                if min(sk) < 6 and max(sk) == 6 and f % 300 == 0:
                    keep("pp", 3)
                fl = bool(e.w(SF2) & 0x1000) and e.w(LOG + 2) < 184
                shotf = shotf + 1 if fl else 0
                if shotf in (3, 9, 16):
                    keep(f"flight{shotf}", 4)
            else:
                stopped += 1
                if stopped in (20, 70, 150, 260):
                    keep(f"whistle{stopped}", 3)
            done = {0: count.get("p1_late") and count.get("flight9", 0) >= 2 and count.get("whistle70", 0) >= 2,
                    1: count.get("p2_late"), 2: count.get("p3_late") and (count.get("pp") or c < 40)}.get(g)
            if done and c > 4 and not stop:
                e.setw(CLOCK, 3)
            if g == 2 and c < 30:                       # level, so overtime
                for a in (HOME, AWAY):
                    e.setw(a + 0xC, 2)
        if f % 60 == 0:
            still = still + 1 if c == last else 0
            last = c
        e.run(1, hold=["START"] if still >= 8 and f % 60 < 2 and not (ours and live(e)) else [])
        f += 1
        if f % 3000 == 0:
            lowload.breathe()
    print("shots noted", len(notes) // 2, "with the clock stopped", sum(notes[::2]), "in a highlight", sum(notes[1::2]))
    (out / "scenes.json").write_text(json.dumps(info, indent=1))
    print(len(info), "scenes:", ", ".join(f"{x['name']}({x['gsp'] + 1}/{x['clock']}s n{x['n']} {x['skaters']})" for x in info))


def penalty(rom, out, state):
    import random
    import lowload
    import ps_fixes_test as F
    import ps_table_test as P
    from emu import Emu
    lowload.gentle()
    out.mkdir(parents=True, exist_ok=True)
    e, base, info = Emu(rom), Path(state).read_bytes(), []
    for i in range(14):
        if sum(x["name"].startswith("start") for x in info) >= 4:
            break
        P.AWAY = i % 2 == 1                             # whose skater is fouled and shoots
        r = F.award(e, base, random.Random(5000 + 97 * i))
        if r is None:
            print(i, "no award")
            continue

        def keep(kind):
            (out / f"{kind}_{i}.state").write_bytes(e.serialize())
            info.append(dict(name=f"{kind}_{i}", gsp=e.w(GSP), clock=e.w(CLOCK), n=e.w(LOG), skaters=skaters(e), flags=hex(e.w(P.BA_PS_FLAGS))))
        e.run(60)
        keep("awarded")
        if F.run_until(e, lambda: e.w(P.BA_PS_FLAGS) & F.UNDERWAY, 3000) is None:
            print(i, "no attempt")
            continue
        keep("start")
        sh = e.w(P.BA_SKTR)
        print(i, "shooter", sh, "carry after", F.run_until(e, lambda: e.w(P.PUCKC) == sh, 1500))
        for k, name in ((10, "carry10"), (50, "carry60"), (60, "carry120")):
            e.run(k)
            if e.w(P.BA_PS_FLAGS) & F.UNDERWAY:
                keep(name)
        print("   ended", F.run_until(e, lambda: not e.w(P.BA_PS_FLAGS) & F.UNDERWAY, 1500))
    (out / "scenes.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info))


def pads_on(e, c1=1, c2=2):
    """Both teams on a pad, each with a skater of its own (a pad without one isn't read), the one nearest the puck."""
    e.setw(S.CONT1, c1)
    e.setw(S.CONT2, c2)
    px, py = e.sw(PUCK), e.sw(PUCK + 0x14)
    for s in (0, 6):
        rs = [0xB04A + 0x80 * k for k in range(s, s + 6) if e.b(0xB04A + 0x80 * k + 0x35) not in (0, 0xFF)]
        if not rs:
            continue
        a = min(rs, key=lambda a: (e.sw(a) - px) ** 2 + (e.sw(a + 0x14) - py) ** 2)
        for b in rs:
            e.setb(b + 0x62, e.b(b + 0x62) & ~8)
        e.setb(a + 0x62, e.b(a + 0x62) | 8)
        for c, v in ((c1, 0xC320), (c2, 0xC322)):           # c1playernum / c2playernum: the pads' skaters
            if c == (1 if s == 0 else 2):
                e.setw(v, (a - 0xB04A) // 0x80)


def pause(e, pad=1, limit=900):
    """START held until the pause comes, then the menu standing. Returns the frames until the game took it."""
    c = (e.w(S.CONT1), e.w(S.CONT2))
    for k in range(limit):
        if paused(e):
            settle(e, 400, 30)
            if paused(e):                               # (as a penalty shot starts the first pause closes itself, the original's too)
                return k
        if k % 16 == 15:
            pads_on(e, *c)
        b = ["START"] if k % 16 < 10 else []
        e.run(1, hold=b) if pad == 1 else e.run(1, hold2=b)
    return None


def goto(e, item):
    for _ in range(40):
        i = e.w(S.ITEM)
        if i == item:
            return True
        press(e, "DOWN" if i < item else "UP", 14)
        if e.w(S.ITEM) == i:
            return False
    return False


def bottom(e):
    while True:
        i = e.w(S.ITEM)
        press(e, "DOWN", 14)
        if e.w(S.ITEM) == i:
            return i


def stats(e):
    goto(e, 4)
    e.run(4, hold=["C"])
    n, im = settle(e, 900, 30)
    e.run(4, hold=["START"])                            # (A, B and C do nothing there)
    settle(e, 900, 30)
    return im


def resume(e, buf, n=600):
    """START out of the menu; from the first frame of play n frames: pictures, RAM / VRAM at some, the sound."""
    from gen_score_logo_check import VRAM_AT
    del buf[:]                                          # (the sound so far: a Python list, hundreds of MB over a run)
    e.run(2, hold=["START"])
    f = 0
    while paused(e) and f < 400:
        e.run(1)
        f += 1
    a0, keys, rams, vr, clk, score = len(buf), [], {}, None, [], None
    for k in range(n):
        if k in (0, 1, 60, 300):
            rams[k] = ram(e)
        keys.append(key(image(e)))
        clk.append(e.w(CLOCK))
        if k == 2:
            v1 = np.frombuffer(e.serialize()[VRAM_AT:VRAM_AT + 0x10000 + 128], np.uint8).copy()
        if k == 90:
            vr = np.frombuffer(e.serialize()[VRAM_AT:VRAM_AT + 0x10000 + 128], np.uint8).copy()
    snd = np.array(buf[a0:], dtype=np.float32)
    return dict(f=f, keys=keys, rams=rams, vr=vr, v1=v1, clk=clk, snd=snd, log=entries(e), stats=[e.w(HOME), e.w(AWAY), e.w(HOME + 12), e.w(AWAY + 12)])


def spans(a, b):
    o = []
    for i in np.nonzero(a != b)[0]:
        if o and i - o[-1][1] <= 4:
            o[-1][1] = int(i)
        else:
            o.append([int(i), int(i)])
    return [f"{2 * x:04X}-{2 * y + 1:04X}" for x, y in o]


def alike(x, y):
    """Two runs side by side: frames the same, where RAM differs at the first frame and 5 s on, video, sound."""
    m = min(len(x["snd"]), len(y["snd"]))
    p, q = x["snd"][:m], y["snd"][:m]
    c = float(np.dot(p, q) / (np.linalg.norm(p) * np.linalg.norm(q) + 1e-9))
    same = [i == j for i, j in zip(x["keys"], y["keys"])]
    return dict(same=sum(same), first=next((i for i, s in enumerate(same) if not s), None),
                ram={k: spans(x["rams"][k], y["rams"][k])[:30] for k in x["rams"]}, vram=int((x["vr"] != y["vr"]).sum()), vram1=int((x["v1"] != y["v1"]).sum()),
                plane_a=int((x["v1"][0xE000:0xF000] != y["v1"][0xE000:0xF000]).sum()),
                clock=x["clk"] == y["clk"], sound=round(c, 4), loud=[round(float(np.abs(z).mean()), 1) for z in (p, q)],
                log=x["log"] == y["log"], stats=x["stats"] == y["stats"])


def run_pause(rom, out):
    import lowload
    from emu import Emu
    from gen_midi_song_check import capture
    lowload.gentle()
    e = Emu(rom)
    buf = capture(e)
    d = out / "pause"
    d.mkdir(exist_ok=True)
    rows = []
    for sc in json.loads((out / "scenes.json").read_text()):
        name = sc["name"]
        e.unserialize((out / f"{name}.state").read_bytes())
        pads_on(e)
        here = e.serialize()
        r = dict(name=name, gsp=sc["gsp"])
        # no pause at all: 1,200 frames on, the log
        e.run(1200)
        r["nopause_log"] = entries(e)[1]
        e.unserialize(here)
        r["presses"] = pause(e)
        if r["presses"] is None or e.w(GSP) != sc["gsp"] or abs(sc["clock"] - e.w(CLOCK)) > 4:
            r["error"] = f"no pause there ({r['presses']} frames, period {e.w(GSP) + 1}, {e.w(CLOCK)} s)"
            rows.append(r)
            continue
        n, ent = entries(e)
        r.update(n=n, clock=e.w(CLOCK), pending=e.w(LOG + 2), kinds=[k & 3 for _, _, k in ent][-3:], flight=bool(e.w(SF2) & 0x1000))
        base = e.serialize()
        got = {}
        # (a) (b) (c)
        got["plain"] = resume(e, buf)
        e.unserialize(base); stats(e); got["stats"] = resume(e, buf)
        e.unserialize(base); stats(e); e.run(37); got["stats37"] = resume(e, buf)
        # (d) the map
        e.unserialize(base)
        last = bottom(e)
        before = image(e)
        e.run(1)
        rb = ram(e)
        n0 = entries(e)
        nf, im = open_map(e)
        im.save(d / f"{name}_map.png")
        r["draw"] = nf
        e.run(4, hold=["B"])
        nb, after = settle(e, 900, 30)
        r.update(items=last + 1, item_after=e.w(S.ITEM), menu_same=key(before) == key(after), log_kept=entries(e) == n0,
                 ram_by_map=spans(rb, ram(e)))
        if not r["menu_same"]:
            before.save(d / f"{name}_before.png"); after.save(d / f"{name}_after.png")
        got["map"] = resume(e, buf)
        # (e) the views, left by each button in turn, then Game Stats
        e.unserialize(base)
        bottom(e)
        views, back = [], []
        for b, way in (("C", "RIGHT"), ("START", "LEFT"), ("A", "RIGHT")):
            open_map(e)
            v = [e.w(LOG + 10)]
            for k in range(6):
                e.run(4, hold=[way])
                _, im = settle(e, 600, 15)
                v.append(e.w(LOG + 10))
                if b == "C":
                    im.save(d / f"{name}_view{v[-1]}.png")
                if v[-1] == 0:
                    break
            views.append(v)
            e.run(4, hold=[b])
            _, im = settle(e, 900, 30)
            back.append(paused(e) and key(im) == key(before))
        played = max([min(sc["gsp"], 3)] + [(k >> 3 & 3) + 1 for _, _, k in ent])
        r.update(views=views, views_right=views[0] == list(range(played + 1)) + [0], back=back)
        s1 = stats(e)
        got["both"] = resume(e, buf)
        for t in ("plain", "stats37", "map", "both"):
            r[t] = alike(got["stats"], got[t])
        r["map_plain"] = alike(got["plain"], got["map"])
        r["end_log"] = got["map"]["log"][1]
        # the shot that was in flight: the log's entries so far, 1,200 frames on, against no pause
        e.unserialize(base); bottom(e); open_map(e); e.run(4, hold=["B"]); settle(e, 900, 30)
        e.run(2, hold=["START"])
        for _ in range(400):
            if not paused(e):
                break
            e.run(1)
        e.run(1200)
        r["map_log"], r["nopause_log"] = entries(e)[1][:n], r["nopause_log"][:n]
        rows.append(r)
        m = r["map"]
        print(name, "presses", r["presses"], "n", n, "pend", r["pending"], "in flight", r["flight"], "items", r["items"], "menu", r["menu_same"], back, "views", r["views_right"], views[0],
              "draw", nf, "| same of 600: plain", r["plain"]["same"], "plain-map", r["map_plain"]["same"], "37", r["stats37"]["same"], "map", m["same"], "both", r["both"]["same"],
              "vram", m["vram"], "snd", m["sound"], "log", m["log"], "shot as unpaused", r["map_log"] == r["nopause_log"], flush=True)
        (out / "pause.json").write_text(json.dumps(rows, indent=1))
        lowload.breathe()


def run_list(rom, orig, out, which=None):
    """Both ROMs one after the other (the second in its own process)."""
    import subprocess
    if which is None:
        for t, r in (("build", rom), ("original", orig)):
            subprocess.run([sys.executable, __file__, "--list", r, str(out), t], check=True)
        a, b = (json.loads((out / f"list_{t}.json").read_text()) for t in ("build", "original"))
        for sc in a:
            x, y = a[sc], b[sc]
            if x["down"][-1] < 15:
                print(sc, "no pause there")
                continue
            print(sc, "lines", x["down"][-1] + 1, y["down"][-1] + 1, "down", x["down"] == list(range(17)), "up", x["up"] == list(range(15, -1, -1)),
                  "lines as the original's", [i for i in range(16) if x["pics"][str(i)] == y["pics"][str(i)]],
                  "up same", [i for i in range(15) if x["ups"][str(i)] == y["ups"][str(i)]], "past the end", x["past"])
        return
    from emu import Emu
    e = Emu(rom)
    res = {}
    d = out / "list"
    d.mkdir(exist_ok=True)
    for sc in ("p1_shot_1", "whistle70_1", "pp_1"):
        p = out / f"{sc}.state"
        if not p.exists():
            continue
        e.unserialize(p.read_bytes())
        pads_on(e)
        pause(e)
        pics, ups, down, up = {}, {}, [], []
        for k in range(20):
            i = e.w(S.ITEM)
            im = settle(e, 200, 8)[1]
            pics[i] = key(im)
            down.append(i)
            if i >= 13 and sc == "p1_shot_1":
                im.save(d / f"{which}_{i}.png")
            press(e, "DOWN", 14)
            if e.w(S.ITEM) == i:
                break
        press(e, "DOWN", 14)
        past = [e.w(S.ITEM), key(settle(e, 200, 8)[1]) == pics[down[-1]]]
        while e.w(S.ITEM):
            press(e, "UP", 14)
            i = e.w(S.ITEM)
            up.append(i)
            ups[i] = key(settle(e, 200, 8)[1])
        res[sc] = dict(pics=pics, ups=ups, down=down, up=up, past=past)
    (out / f"list_{which}.json").write_text(json.dumps(res))


def run_timeout(rom, out):
    from emu import Emu
    from gen_midi_song_check import capture
    e = Emu(rom)
    buf = capture(e)
    d = out / "timeout"
    d.mkdir(exist_ok=True)
    rows = []
    for sc in ("p1_shot_1", "whistle70_1"):
        for c1, c2 in ((1, 2), (2, 1)):
            for pad in (1, 2):
                team = (c1, c2)[pad - 1]
                tag = f"{sc}_pad{pad}_{'home' if team == 1 else 'away'}"
                e.unserialize((out / f"{sc}.state").read_bytes())
                pads_on(e, c1, c2)
                r = dict(tag=tag, paused=pause(e, pad))
                hold = (lambda b, n=4: e.run(n, hold=[b])) if pad == 1 else (lambda b, n=4: e.run(n, hold2=[b]))

                def pr(b, w=14):
                    hold(b); e.run(w)

                def bot():
                    while True:
                        i = e.w(S.ITEM); pr("DOWN")
                        if e.w(S.ITEM) == i:
                            return i

                def see(t):
                    last = bot()
                    b = settle(e, 200, 10)[1]
                    n0 = entries(e)
                    hold("C")
                    nf, im = settle(e, 1200, 30)
                    im.save(d / f"{tag}_{t}.png")
                    is_map = nf is not None and key(im) != key(b) and len(colours(im)) > 8
                    hold("B")
                    a = settle(e, 900, 30)[1]
                    return dict(lines=last + 1, opened=is_map, back=key(a) == key(b) and e.w(S.ITEM) == last, log=entries(e) == n0)

                def out_():
                    hold("START", 2)
                    k = 0
                    while paused(e) and k < 400:
                        e.run(1); k += 1
                    return not paused(e)
                base = e.serialize()
                # the timeout, with and without the map after it: play compared
                runs = {}
                for way in ("stats", "map"):
                    e.unserialize(base)
                    while e.w(S.ITEM) < 11:
                        pr("DOWN")
                    r["timeout_line"] = e.w(S.ITEM)
                    hold("C")
                    e.run(200)
                    im = settle(e, 400, 20)[1]
                    if way == "map":
                        im.save(d / f"{tag}_after_timeout.png")
                        r["item_after_timeout"] = e.w(S.ITEM)
                        r["same_pause"] = see("same_pause")
                        r["same_pause_again"] = see("same_pause2")
                    else:
                        while e.w(S.ITEM) > 4:
                            pr("UP")
                        hold("C"); settle(e, 900, 30); hold("START"); settle(e, 900, 30)
                    hold("START", 2)
                    k = 0
                    while paused(e) and k < 400:
                        e.run(1); k += 1
                    keys = []
                    for k in range(300):
                        keys.append(key(image(e)))
                    runs[way] = keys
                r["play_same_of_300"] = sum(a == b for a, b in zip(runs["stats"], runs["map"]))
                r["later_paused"] = pause(e, pad)
                r["later"] = see("later")
                out_()
                e.run(120)
                # the other side's pause: its timeout still there
                o = 3 - pad
                r["other_paused"] = pause(e, o)
                hold = (lambda b, n=4: e.run(n, hold=[b])) if o == 1 else (lambda b, n=4: e.run(n, hold2=[b]))
                r["other"] = see("other")
                rows.append(r)
                print(json.dumps(r), flush=True)
    (out / "timeout.json").write_text(json.dumps(rows, indent=1))


def run_screens(rom, out):
    """After the map (or Game Stats) in the same pause: Instant Replay's first 400 frames with some pad use, Edit Lines
    with a line changed, then out and 300 frames of play."""
    from emu import Emu
    e = Emu(rom)
    d = out / "screens"
    d.mkdir(exist_ok=True)
    for sc in ("p1_late_1", "flight9_1", "whistle70_1", "p3_late_1"):
        p = out / f"{sc}.state"
        if not p.exists():
            continue
        e.unserialize(p.read_bytes())
        pads_on(e)
        pause(e)
        base = e.serialize()
        for what, item in (("replay", 1), ("lines", 3), ("goalie", 2)):
            res = {}
            for way in ("none", "stats", "map"):
                e.unserialize(base)
                if way == "map":
                    bottom(e); open_map(e); e.run(4, hold=["RIGHT"]); settle(e, 600, 15); e.run(4, hold=["B"]); settle(e, 900, 30)
                elif way == "stats":
                    stats(e)
                goto(e, item)
                settle(e, 200, 10)
                e.run(4, hold=["C"])
                keys = []
                script = {"replay": {150: "A", 151: "A", 260: "C", 261: "C", 300: "LEFT", 330: "B"},
                          "lines": {120: "DOWN", 160: "C", 200: "DOWN", 240: "C", 300: "RIGHT"},
                          "goalie": {60: "DOWN", 100: "UP"}}[what]
                held = None
                for k in range(500):
                    b = next((v for q, v in script.items() if q <= k < q + 4), None)
                    im = image(e, [b] if b else ())
                    keys.append(key(im))
                    if k in (110, 400) and way == "map":
                        im.save(d / f"{sc}_{what}_{k}.png")
                e.run(4, hold=["START"])
                settle(e, 600, 30)
                menu = key(image(e))
                for _ in range(4):
                    if not paused(e):
                        break
                    e.run(2, hold=["START"]); e.run(90)
                play = []
                for k in range(300):
                    play.append(key(image(e)))
                res[way] = (keys, menu, play, entries(e))
            a, s, m = res["none"], res["stats"], res["map"]
            # the screens' blinking runs on the frame counter, so also as the set of pictures shown
            print(sc, what, "frames as without:", sum(x == y for x, y in zip(a[0], m[0])), "(after Game Stats", sum(x == y for x, y in zip(a[0], s[0])),
                  ") of 500; pictures shown", len(set(m[0])), "new", len(set(m[0]) - set(a[0]) - set(s[0])), "new after Game Stats", len(set(s[0]) - set(a[0]) - set(m[0])), "menu", m[1] == a[1], "menu as after Game Stats", m[1] == s[1], "play as after Game Stats", sum(x == y for x, y in zip(s[2], m[2])),
                  "play", sum(x == y for x, y in zip(a[2], m[2])), "(after Game Stats", sum(x == y for x, y in zip(a[2], s[2])), ") of 300", flush=True)


def run_shootout(rom, out):
    from emu import Emu
    import gen_ot_check as G
    out.mkdir(parents=True, exist_ok=True)
    for mode in (4,):                                   # $FFD048: 4 Shootout
        e = Emu(rom)
        G.to_setup(e, out)
        e.setw(G.PLAYMODE, mode)
        for k in range(60):
            e.run(4, hold=["START"]); e.run(60)
            if e.b(0xC2FA) & 1 and e.b(SCREEN) == 0:
                break
        print("play mode", mode, "gmode2", hex(e.w(0xC2FA)), "screen", e.b(SCREEN))
        if e.b(0xC2FA) & 1 and e.b(SCREEN) == 0:
            e.run(200)
            print("paused", pause(e))
            d = out / "shootout"; d.mkdir(exist_ok=True)
            while True:
                i = e.w(S.ITEM)
                settle(e, 200, 10)[1].save(d / f"line{i}.png")
                press(e, "DOWN", 14)
                if e.w(S.ITEM) == i:
                    break
            print("lines", i + 1, "log", e.w(LOG))
            return


def main():
    a = sys.argv[1:]
    if a[0] == "--list":
        run_list(a[1], None, Path(a[2]), a[3])
    elif a[0] == "list":
        run_list(a[1], a[2], Path(a[3]))
    elif a[0] == "penalty":
        penalty(a[1], Path(a[2]), a[3])
    else:
        dict(scenes=scenes, pause=run_pause, timeout=run_timeout, screens=run_screens, shootout=run_shootout)[a[0]](a[1], Path(a[2]))


if __name__ == "__main__":
    main()
