"""NOSE4Web's NHL '95 port of the intermission report (report95, 2026-12-04; Match Viewer's intreport94.asm): between
periods and at the game's end the pause menu's box first shows up to two pages of two facts (3.2 s each), then the menu.

Read from video memory: plane B, the box's rows 12 (the title, yellow letters), 14 / 16 (fact 1) and 19 / 21 (fact 2),
columns 11-28, through the game's small font (empty cells $7FF and space $15F, A-Z the character + $144, a-z + $141, digits and punctuation
+ $145; the yellow set $5F higher). The facts the ROM should show: gen_intreport_check.want()'s rules again with NHL
'95's team struct offsets (+2 from NHL '94's past +$A: periods' goals $344, shots $34C, shorthanded $358, breakaways $35A
/ $35C, one-timer goals $360, goals by roster place $B6, shots faced $EA), names as the ROM gives them (the roster name's
text after its first space) and the team abbreviations (the String after the city String).

  play ROM OUT [GAMES] [PLEN]  computer games from power-on (teams 1 at 2, then 2 at 3 ...; penalties on, Line Changes
        Off; PLEN the period length row, default 0): at every period's end the stats, the facts expected, every page
        read with how long it showed (results.jsonl, a screenshot of each page), then Resume Game. The stack: RAM
        $F700-$FBFF marked with $A5 where it was 0 at the start; the lowest mark changed so far, at each period's end
        Once a game, 50 s (real) in: an ordinary pause (START): the box must show the menu, no report.
        TIES=N in the environment: the first N period ends from the 3rd on made tied (the visitors' score set to the home
        team's with 3 s left; each overtime cut to 10 s while ties remain); MODE=3 New Playoffs with single games (overtimes until a goal)
        PUSH=1: check tension held at 40 or more (fights come; gen95_fight_check --push), FGT=N every skater's fighting
        byte (+$74) set to N (W18's rosters have 0); fights counted by the puck's +$63 bit 0. PADS=1: pads on both teams
        (the computer still skating their players), as gen95_lines95_check's box mode
  names ROM OUT [FIRST] [LAST]  every skater's name in the report, team by team (see names())
  other ROM OUT MODE [FRAMES]  Practice Mode (2) or Shootout (12): no report may show (every box title seen logged,
        with Practice's flag, sflags9 bit 7; Practice stops when the flag clears, the game left)
  held ROM OUT [GAMES] [PLEN]  the same, pad 1 kept on the home team, with A (HELDKEY=B / C) held from 3 s left in each period through the report: the first page must
        still show its full time
python gen95_report_check.py MODE ROM OUT ..."""
import json
import os
import struct
import sys
from pathlib import Path

import lowload
import gen95_lines95_check as L
from gen_announcer_check import planes
from gen_intreport_check import goalie_count
from gen_setup_screen import state, vword

H, A, TMSIZE = 0xC288, 0xC5EE, 0x366
GSP, CLOCK, GMODE, SF12, GM2 = 0xC020, 0xC022, 0xBEF0, 0xBF0E, 0xBF00
ROWS = {"title": [12], "f1": [14, 16], "f2": [19, 21]}
ORD = ["the 1st", "the 2nd", "the 3rd", "overtime"]
TITLES = ["1st Intermission", "2nd Intermission", "Before Overtime", "Final"]
MARK_LO, MARK_HI = 0xF900, 0xFC00                                      # NOSE4Web's stack.py range (the _all builds use RAM at $F750)
TIES = int(os.environ.get("TIES", "0"))                                  # period ends from the 3rd on made tied
HELDKEY = os.environ.get("HELDKEY", "A")
PUSH = bool(os.environ.get("PUSH"))
PADS = bool(os.environ.get("PADS"))
FGT = int(os.environ["FGT"]) if os.environ.get("FGT") else None
MODE = int(os.environ["MODE"]) if os.environ.get("MODE") else None        # Game Setup's mode row (3 New Playoffs, single)


def char(t):
    for base in (0, 0x5F):
        u = t - base
        if u == 0x15F:
            return " "
        for off, lo, hi in ((0x144, 0x41, 0x5A), (0x141, 0x61, 0x7A), (0x145, 0x21, 0x40)):
            if lo <= u - off <= hi:
                return {0x22: "!", 0x26: "%"}.get(u - off, chr(u - off))   # the font's '!' and '%' sit one tile on
    return None


def read_box(e):
    """The box's rows as text. The font's tiles sit lower at the game's end (7 tiles): the shift is the one that makes
    the title row one of the four titles (0 when none does: the menu)."""
    st, vr, cram, reg = state(e)
    pl, width, sat = planes(reg)
    base = pl[1][1]
    raw = {k: [[vword(vr, base + 2 * (y * width + x)) & 0x7FF for x in range(11, 29)] for y in rows] for k, rows in ROWS.items()}

    def dec(row, k):
        return "".join(" " if t == 0x7FF else (char(t + k) or "\x00") for t in row)
    shift = next((k for k in range(-16, 17) if dec(raw["title"][0], k).strip() in TITLES), 0)
    return {k: [dec(r, shift) for r in rows] for k, rows in raw.items()}


def text(lines):
    """None if a cell isn't a font letter (the menu or the box's frame), else the lines stripped."""
    if any("\x00" in s for s in lines):
        return None
    return [s.strip() for s in lines]


def stats(e, base):
    w = lambda o: e.w(base + o)                                          # noqa: E731
    b = lambda o: e.b(base + o)                                          # noqa: E731
    return dict(shots=w(0), ppg=w(2), ppopp=w(4), zone=w(0xA), score=w(0xC), fo=w(0xE), chk=w(0x10), passt=w(0x12),
                passc=w(0x14), perg=[w(0x344 + 2 * p) for p in range(4)], pers=[w(0x34C + 2 * p) for p in range(4)],
                shg=w(0x358), brk=w(0x35A), brkg=w(0x35C), otg=w(0x360), goals=[b(0xB6 + i) for i in range(26)],
                pshots=[b(0xEA + i) for i in range(26)])


def roster(rom, td):
    off = struct.unpack_from(">H", rom, td)[0]
    out, a = [], td + off
    while True:
        n = struct.unpack_from(">H", rom, a)[0]
        if not 2 < n <= 40:
            return out
        out.append(rom[a + 2:a + n].decode("latin-1").rstrip("\x00"))
        a += n + 8


def abbrev(rom, td):
    a = td + struct.unpack_from(">h", rom, td + 4)[0]
    a += struct.unpack_from(">H", rom, a)[0]
    n = struct.unpack_from(">H", rom, a)[0]
    return rom[a + 2:a + n].decode("latin-1").split("\x00")[0]


def last(name):
    return name.split(" ", 1)[1] if " " in name else name


def per_index(T, gsp):
    if gsp < 3:
        return gsp - 1
    return 3 if any(T[t]["pers"][3] or T[t]["perg"][3] for t in (0, 1)) else 2


def want(T, gsp, goalies, names, ab):
    """The facts best first, at most four, each as its two lines (the template's line break)."""
    facts = []
    for t in (0, 1):
        me, ot, g, nm, a, o = T[t], T[1 - t], goalies[t], names[t], ab[t], ab[1 - t]
        sk = [(me["goals"][i], -i) for i in range(g, 26)]
        best, slot = max(sk) if sk else (0, 0)
        slot = -slot
        if best >= 3:
            facts.append((110, ["Hat trick for", f"{last(nm[slot])}!"]))
        elif best == 2:
            facts.append((80, [last(nm[slot]), "has 2 goals"]))
        if ot["score"] == 0 and ot["shots"] >= 8:
            gs = max(range(g), key=lambda i: (me["pshots"][i], -i)) if g else 0
            facts.append((50 + 2 * ot["shots"], [last(nm[gs]), f"stops all {ot['shots']}"]))
        d = me["shots"] - ot["shots"]
        if d >= 5:
            facts.append((30 + 4 * d + (25 if me["score"] <= ot["score"] else 0), [f"{a} outshooting", f"{o} {me['shots']}-{ot['shots']}"]))
        if me["ppg"] == 0 and me["ppopp"] >= 2:
            facts.append((35 + 6 * me["ppopp"], [f"{a} 0 for {me['ppopp']}", "on the PP"]))
        elif me["ppg"] >= 2:
            facts.append((75, [f"{a} power play", f"{me['ppg']} for {me['ppopp']}"]))
        for k, txt in (("fo", "wins draws"), ("chk", "outhitting")):
            d = me[k] - ot[k]
            if d >= 4:
                facts.append((25 + 3 * d, [f"{a} {txt}", (f"{o} " if k == "chk" else "") + f"{me[k]}-{ot[k]}"]))
        if me["zone"] >= 60 and 2 * me["zone"] >= 3 * ot["zone"]:
            facts.append((40, [f"{a} zone time", f"{me['zone'] // 60}:{me['zone'] % 60:02d}-{ot['zone'] // 60}:{ot['zone'] % 60:02d}"]))
        if me["brkg"] >= 2:
            facts.append((70, [f"{a}:", f"{me['brkg']} breakaway goals"]))
        elif me["brk"] >= 3:
            facts.append((30 + 5 * me["brk"], [f"{a} has had", f"{me['brk']} breakaways"]))
        if me["otg"] >= 2:
            facts.append((60, [f"{a}:", f"{me['otg']} one-timer goals"]))
        if me["shg"]:
            facts.append((65, [f"{a} scored", "shorthanded"]))
        p = per_index(T, gsp)
        if me["perg"][p] >= 2 and ot["perg"][p] == 0:
            facts.append((45 + 10 * me["perg"][p], [f"{a} scored {me['perg'][p]}", f"in {ORD[p]}"]))
        if me["passt"] >= 10 and ot["passt"] >= 10:
            x, y = me["passc"] * 100 // me["passt"], ot["passc"] * 100 // ot["passt"]
            if x - y >= 15:
                facts.append((x - y + 10, [f"{a} passing {x}%,", f"{o} {y}%"]))
    h, a = T[0]["score"], T[1]["score"]
    if h == a:
        facts.append((12, [f"Tied {h}-{a}", f"after {ORD[per_index(T, gsp)]}"]))
    else:
        w = 0 if h > a else 1
        if gsp >= 4:
            facts.append((12, [f"{ab[w]} wins {max(h, a)}-{min(h, a)}"]))
        else:
            facts.append((12, [f"{ab[w]} leads {ab[1 - w]}", f"{max(h, a)}-{min(h, a)}"]))
    out = []
    for _ in range(4):
        if not facts:
            break
        k = max(range(len(facts)), key=lambda i: (facts[i][0], -i))
        out.append([s[:18] for s in facts.pop(k)[1]])
    return out


def teams_info(e, rom):
    names, ab, goalies = [], [], []
    for base in (H, A):
        td = e.l(base + 0x1E) & 0xFFFFFF
        names.append(roster(rom, td))
        ab.append(abbrev(rom, td))
        goalies.append(goalie_count(e, rom, base))
    return names, ab, goalies


def mark_stack(e):
    marked = [a for a in range(MARK_LO, MARK_HI) if e.b(0xFF0000 | a) == 0]
    for a in marked:
        e.setb(0xFF0000 | a, 0xA5)
    return marked


def deepest(e, marked):
    hit = [a for a in marked if e.b(0xFF0000 | a) != 0xA5]
    return min(hit) if hit else None


def watch_report(e, out, tag, frames=900, hold=()):
    """The box read every 4 frames from the period's end: each page as shown (title, facts) and how long it showed."""
    pages, cur, since = [], None, 0
    for f in range(0, frames, 4):
        e.run(4, hold=list(hold))
        if f % 150 == 0:
            e.screenshot(out / f"{tag}_t{f:03d}.png")
        b = read_box(e)
        page = (tuple(text(b["title"]) or ["?"]), tuple(tuple(x) for x in (text(b["f1"]), text(b["f2"])) if x is not None))
        shown = text(b["title"]) is not None and text(b["title"])[0] in TITLES
        key = page if shown else None
        if key != cur:
            if cur is not None:
                pages[-1]["frames"] = f - since
            if key is not None:
                pages.append(dict(title=page[0][0], facts=[list(x) for x in page[1]], at=f))
                e.screenshot(out / f"{tag}_page{len(pages)}.png")
            cur, since = key, f
    if cur is not None:
        pages[-1]["frames"] = frames - since
    return pages


def compare(pages, expected, gsp):
    """Problems: the title, then the facts shown page by page against the expected order."""
    probs = []
    title = TITLES[min(gsp, 4) - 1]
    pages = [p for p in pages if p.get("frames", 99) >= 8]              # a page read while it is still being drawn
    shown = [f for p in pages for f in p["facts"]]
    exp = [" ".join(x for x in f if x) for f in expected]               # the ROM puts a fact on one line when it fits:
    shown = [t for t in (" ".join(x for x in f if x) for f in shown) if t]   # compared as text
    if any(p["title"] != title for p in pages):
        probs.append(f"title {[p['title'] for p in pages]} expected {title}")
    if shown != exp:
        probs.append(f"facts {shown} expected {exp}")
    if not pages:
        probs.append("no report")
    return probs


def play(rom_path, out, games=1, plen=0, held=False):
    lowload.gentle()
    rom = Path(rom_path).read_bytes()
    res = out / "results.jsonl"
    for g in range(games):
        e = L.start(rom_path, 1 + g % 3, 2 + g % 3, 1, plen=plen, mode=MODE)
        ties, paused, holding, fights, fighting = 0, False, False, 0, 0
        if PADS:                                                         # PADS=1: pad 1 on the home team, pad 2 on the visitors
            e.setw(L.CONT1, 1); e.setw(L.CONT2, 2)
        marked = mark_stack(e)
        names, ab, goalies = teams_info(e, rom)
        print(f"game {g}: {ab}, goalies {goalies}, stack marks {len(marked)} from ${MARK_LO:04X}", flush=True)
        last_gsp, f, still, lastc = e.w(GSP), 0, 0, None
        while f < 60 * 60 * 60:
            if f % 10 == 0:
                if not held and not PADS:        # held: pad 1 stays on its team (with no pad on a team the game is its demo: any button
                    e.setw(L.CONT1, 0)           # quits to Game Setup, the original NHL '95 too); its skaters handed to the computer
                if not PADS:
                    e.setw(L.CONT2, 0)
                for k in range(12):
                    e.setb(L.BASE + L.SZ * k + 0x62, e.b(L.BASE + L.SZ * k + 0x62) & ~8)
                if f % 3600 == 0:
                    lowload.breathe()
            if PUSH and f % 60 == 0:                                         # fights come: check tension held at 40 or more,
                e.setw(0xC028, max(e.w(0xC028), 40))                         # and FGT=N the skaters' fighting byte (W18's are 0)
                if FGT is not None:
                    for k in range(12):
                        if k not in (5, 11):
                            e.setb(L.BASE + L.SZ * k + 0x74, FGT)
            running = not e.w(GMODE) & 0x100
            if os.environ.get("DEBUG") and f % 600 == 0:
                print(f"f{f} gsp {e.w(GSP)} clock {e.w(CLOCK)} gmode ${e.w(GMODE):04X} sf12 {e.b(SF12)} holding {holding}", flush=True)
            if ties < TIES and e.w(GSP) >= 2 and e.w(CLOCK) <= 3 and running and e.w(H + 0xC) != e.w(A + 0xC):
                e.setw(A + 0xC, e.w(H + 0xC))                                # a tie forced at the period's end
            if f >= 3000 and not paused and running and e.w(GSP) == 0:                         # an ordinary pause: the menu at once
                paused = True
                L.press(e, "START")
                e.run(60)
                b = read_box(e)
                row = dict(game=g, ordinary_pause=text(b["title"]), sf12=e.b(SF12) & 1, report=(text(b["title"]) or [""])[0] in TITLES)
                print(json.dumps(row), flush=True)
                e.screenshot(out / f"g{g}_pause.png")
                L.press(e, "C")
                e.run(60)
            if ties < TIES and e.w(GSP) >= 3 and running and e.w(CLOCK) > 10:
                e.setw(CLOCK, 10)                                            # a short overtime: tied at its end, no sudden-death goal
            if held and running and f > 1200 and 1 <= e.w(CLOCK) <= 3 and lastc in (e.w(CLOCK), e.w(CLOCK) + 1):   # counting down in play
                if not holding and os.environ.get("DEBUG"):
                    (out / f"hold_g{g}_f{f}.state").write_bytes(bytes(e.serialize()))
                holding = True
            hold = [HELDKEY] if holding else []
            fnow = e.b(0xB3C5) & 1                                         # a fight on: the puck's +$63 bit 0 (gen95_fight_check)
            if fnow and not fighting:
                fights += 1
            fighting = fnow
            e.run(1, hold=hold)
            f += 1
            if e.b(SF12) & 1 and e.w(GSP) >= 1:                             # (the flag is also up before the game starts)
                gsp = e.w(GSP)
                before = deepest(e, marked)
                T = [stats(e, H), stats(e, A)]
                exp = want(T, gsp, goalies, names, ab)
                pages = watch_report(e, out, f"g{g}_p{gsp}", hold=[HELDKEY] if held else ())
                probs = compare(pages, exp, gsp)
                if held and pages and pages[0]["frames"] < 180:
                    probs.append(f"first page shown {pages[0]['frames']} frames with {HELDKEY} held")
                row = dict(game=g, gsp=gsp, shootout=e.b(GM2) & 1, ties=ties, fights=fights, score=[T[0]["score"], T[1]["score"]], pages=pages, expected=exp, deepest_before=before, deepest=deepest(e, marked),
                           problems=probs)
                print(json.dumps(row), flush=True)
                with open(res, "a") as fh:
                    fh.write(json.dumps(row) + "\n")
                holding = False
                ties += gsp >= 3                                             # period ends from the 3rd on, tied or not
                for _ in range(40):                                      # back to play: the menu's Resume Game
                    if not e.b(SF12) & 1:
                        break
                    L.press(e, "C")
                    e.run(60)
                if any(p["title"] == "Final" for p in pages) or (gsp >= 4 and not pages):
                    break
                continue
            c = e.w(CLOCK)
            still = still + 1 if c == lastc else 0
            lastc = c
            if still and still % 900 == 0:
                L.press(e, "START")
        print(f"game {g} over: deepest stack mark changed {deepest(e, marked)}, fights {fights}", flush=True)


def other(rom_path, out, mode, frames=40000):
    """Practice Mode (2) or Shootout (12): pad 1 on its team, the skaters the computer's; the box read every 4 frames for
    anything that looks like a report title, START at stalls (the menu), once a pause in play; every title seen is logged."""
    lowload.gentle()
    e = L.start(rom_path, 1, 2, 1, mode=mode)
    seen, f, still, lastc, last_title = [], 0, 0, None, None
    while f < frames:
        if f % 10 == 0:
            e.setw(L.CONT2, 0)
            for k in range(12):
                e.setb(L.BASE + L.SZ * k + 0x62, e.b(L.BASE + L.SZ * k + 0x62) & ~8)
        e.run(4)
        f += 4
        b = read_box(e)
        t = text(b["title"])
        t = t[0] if t else None
        if t != last_title:
            seen.append(dict(f=f, title=t, sf12=e.b(SF12) & 1, gsp=e.w(GSP), gm2=e.b(GM2), practice=e.b(0xBF06) >> 7 & 1,
                             setup=e.b(0xD282), facts=[text(b["f1"]), text(b["f2"])]))
            if t in TITLES:
                e.screenshot(out / f"mode{mode}_report_{f}.png")
            last_title = t
        if f % 2000 == 0:
            e.screenshot(out / f"mode{mode}_{f:05d}.png")
        c = e.w(CLOCK)
        still = still + 4 if c == lastc else 0
        lastc = c
        if mode == 2 and f > 2000 and not e.b(0xBF06) & 0x80:
            seen.append(dict(f=f, title="(Practice over: sflags9 bit 7 clear)", gsp=e.w(GSP)))
            e.screenshot(out / f"mode{mode}_over_{f}.png")
            break
        if still and still % 1200 == 0:
            L.press(e, "START")
    reports = [x for x in seen if x["title"] in TITLES]
    print(json.dumps(dict(mode=mode, frames=f, reports=reports, titles=sorted({str(x["title"]) for x in seen})[:30])), flush=True)
    for x in seen:
        if x["title"] or x.get("sf12"):
            print(json.dumps(x), flush=True)


def names(rom_path, out, first=1, last_team=26):
    """Every skater's name as the report prints it: for each pair of teams (first, first+1, ...), a game started and
    saved 10 s (real) before the 1st ends; then for each roster place k past the goalies, from that state, place k given
    3 goals on the home team and 2 on the visitors, the period ended, the first page read: "Hat trick for NAME!" and
    "NAME has 2 goals" against the ROM's roster (the text after the first space), and every line within the box."""
    lowload.gentle()
    rom = Path(rom_path).read_bytes()
    res = out / "names.jsonl"
    bad = total = 0
    for home in range(first, last_team + 1, 2):
        away = home + 1 if home + 1 <= last_team else first
        e = L.start(rom_path, home, away, 1)
        if e.w(0xBF54) != home or e.w(0xBF56) != away:
            print(f"teams {home} {away}: not set ({e.w(0xBF54)} {e.w(0xBF56)})", flush=True)
            continue
        e.run(300)
        e.setw(CLOCK, 30)
        st = bytes(e.serialize())
        nm, ab, goalies = teams_info(e, rom)
        n = max(len(nm[0]), len(nm[1]))
        for k in range(min(goalies), n):
            e.unserialize(st)
            for t, g in ((0, 3), (1, 2)):
                for i in range(26):
                    e.setb([H, A][t] + 0xB6 + i, g if i == k and k >= goalies[t] and k < len(nm[t]) else 0)
            e.setw(CLOCK, 2)
            for f in range(3000):
                e.setw(L.CONT1, 0); e.setw(L.CONT2, 0)
                e.run(1)
                if e.b(SF12) & 1:
                    break
            for f in range(120):
                e.run(2)
                b = read_box(e)
                if (text(b["title"]) or [""])[0] in TITLES:
                    break
            e.run(4)
            b = read_box(e)
            shown = " ".join(x for x in (text(b["f1"]) or []) + (text(b["f2"]) or []) if x)
            want_ = []
            if k >= goalies[0] and k < len(nm[0]):
                want_.append(" ".join(x for x in ["Hat trick for", f"{last(nm[0][k])}!"[:18]]))
            if k >= goalies[1] and k < len(nm[1]):
                want_.append(f"{last(nm[1][k])} has 2 goals" if len(last(nm[1][k])) + 12 <= 18 else f"{last(nm[1][k])[:18]} has 2 goals")
            ok = all(w in shown for w in want_)
            raw = b["f1"] + b["f2"]
            total += 1
            if not ok:
                bad += 1
                e.screenshot(out / f"bad_{home}_{k}.png")
            row = dict(home=ab[0], away=ab[1], place=k, names=[nm[0][k] if k < len(nm[0]) else None, nm[1][k] if k < len(nm[1]) else None],
                       shown=shown, expected=want_, ok=ok, rows=raw)
            with open(res, "a") as fh:
                fh.write(json.dumps(row) + "\n")
        print(f"{ab[0]} {ab[1]}: places {min(goalies)}-{n - 1} read, problems so far {bad} of {total}", flush=True)
    print(f"names: {total} pages read, {bad} not as expected", flush=True)


def main():
    mode, rom, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    if mode in ("play", "held"):
        play(rom, out, *map(int, sys.argv[4:6]), held=mode == "held")
    elif mode == "names":
        names(rom, out, *map(int, sys.argv[4:6]))
    elif mode == "other":
        other(rom, out, int(sys.argv[4]), *map(int, sys.argv[5:6]))


if __name__ == "__main__":
    main()
