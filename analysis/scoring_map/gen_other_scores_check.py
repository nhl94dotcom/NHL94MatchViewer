"""Other games' scores from the league's teams only (NOSE4Web's Genesis builds of 2026-12-02: InitializeGameStructures makes
(teams - 2) / 2 games, GetShifter's end at $17BE4 returns no more outside the playoffs). A scratch copy of the ROM logs every other
game it really shows (three hooks into free ROM at $FFE00, a ring of 16 entries at $FFF200, checked unused by `ram`):
  1 the ticker (NewTicker3 $133B2), 2 the Other Scores list (DisplayGameInfo), 3 a highlight (DoHiLights $13534).
Each entry is checked: both teams below TEAMS, not the same, neither of the two playing, no team twice among the filled games.

  ram ROM OUT                      $FFF200-$FFF303 filled with a mark in the unhooked ROM, a game played: is it still there
  play ROM OUT TEAMS MODE GAMES [demo] [flip] [scores=1]   games from Game Setup, computer against computer, the periods' clocks cut to a few seconds and the
                                   intermissions waited through; the Other Scores screen opened in each. MODE is the play mode word:
                                   0 regular season, 2 new playoffs, 3 best of 7, 4 shootout. demo: a demo game is let run first;
                                   flip: the play mode taken through every playoff choice and back; scores=1: the Other Scores screen too.
  control ROM RETAIL OUT.bin       the ROM with only the changed bytes of the other scores ($17BE4-$17BFF, $18018, $18032, $1829C) put back
  po ROM OUT TEAM MODE [seed=N]    new playoffs (2 single games, 3 best of 7) for TEAM, gen_round2_check's run with the clocks cut and the log on, to
                                   the Cup; every other game shown is checked against the round's tree; OUT/shown.txt to compare a build and
                                   its control, OUT/sram_N.bin for `sram=`
  play ... sram=FILE               the saved playoffs first continued in the menu, then back to the regular season
python gen_other_scores_check.py MODE ROM OUT ..."""
import os
import struct
import sys
from pathlib import Path

import gen_ot_check as G
import gen_round2_check as R
import lowload
from emu import Emu

HOOK, RING, GS = int(os.environ.get("NHL94_HOOK", "FFE00"), 16), 0xF200, 0xCE66      # NHL94_HOOK=1FF000: free ROM elsewhere
NAMES = {1: "ticker", 2: "Other Scores", 3: "highlight"}


def hooked(path, out):
    r = bytearray(Path(path).read_bytes())
    assert set(r[HOOK:HOOK + 0xC0]) == {0xFF}, "no free room at the hook's place"
    h = bytes.fromhex
    log = h("43F8F200 3211 5251 0241000F E949 43F11002 32C0 32D0 32E80002 32E8000A 32E8000C 32E80008 32E8000E 32C8 4E75".replace(" ", ""))
    at = {"log": HOOK}
    code = bytearray(log)
    r[HOOK:HOOK + len(code)] = code

    def add(name, before, tag, after):
        pos = HOOK + len(code)
        at[name] = pos
        body = h(before) + h("48E7C040") + struct.pack(">H", 0x7000 | tag)
        call = pos + len(body)
        body += h("6100") + struct.pack(">h", HOOK - (call + 2)) + h("4CDF0203") + h(after)
        code.extend(body)

    add("ticker", "4A436A04588F4E75", 1, "4E75")
    add("list", "", 2, "302800023228000C4E75")
    add("high", "08280001000E6700000E", 3, "08A80001000E4E75")            # beq over the 12 logged bytes + 2
    # the branch's length: movem 4, moveq 2, bsr 4, movem 4 = 14 bytes after its own extension word
    i = at["high"] - HOOK + 8
    code[i:i + 2] = struct.pack(">H", 2 + 14)
    r[HOOK:HOOK + len(code)] = code
    jsr = lambda name: h("4EB9") + struct.pack(">I", at[name])
    assert r[0x133B2:0x133B6] == h("4A436B00") and r[0x13534:0x1353A] == h("08A80001000E")
    r[0x133B2:0x133B8] = jsr("ticker")
    r[0x13534:0x1353A] = jsr("high")
    k = 0x8218                                                  # in DisplayGameInfo ($81F2), after its flag tests
    assert r[k:k + 8] == h("302800023228000C") and r[0x81F2:0x81F4] == h("B678")
    r[k:k + 8] = jsr("list") + h("4E71")
    size = min(len(r), struct.unpack(">I", r[0x1A4:0x1A8])[0] + 1)            # the header's checksum: the original checks it
    r[0x18E:0x190] = struct.pack(">H", sum(struct.unpack(f">{(size - 0x200) // 2}H", r[0x200:size])) & 0xFFFF)
    p = out / "hooked.bin"
    p.write_bytes(r)
    return p


class Log:
    def __init__(self, e, teams):
        self.e, self.teams, self.n, self.bad, self.count, self.seen = e, teams, 0, [], {1: 0, 2: 0, 3: 0}, set()
        self.high = None
        e.setw(RING, 0)

    def poll(self, f, where):
        e, new = self.e, []
        while self.n != e.w(RING):
            a = RING + 2 + 16 * (self.n & 15)
            tag, t1, t2, s1, s2, per, fl, a0 = (e.w(a + 2 * i) for i in range(8))
            self.n = (self.n + 1) & 0xFFFF
            g = (a0 - GS) // 16
            here = (e.w(R.HOMETEAM), e.w(R.VISTEAM))
            why = []
            if t1 >= self.teams or t2 >= self.teams:
                why.append("a team outside the league")
            if t1 == t2:
                why.append("the same team twice")
            if tag == 3:
                self.high = g                                        # its teams are loaded while it plays
            if tag != 3 and {t1, t2} & set(here) and g != self.high:
                why.append("a team that is playing")
            self.count[tag] = self.count.get(tag, 0) + 1
            self.seen |= {t1, t2}
            new.append((tag, g, t1, t2, s1, s2, per))
            line = f"  {where} f{f} {NAMES.get(tag, tag)} game {g}: {t1}-{t2} {s1}-{s2} period {per} flags {fl:X} (playing {here[0]}-{here[1]})"
            if why:
                self.bad.append(line + " <- " + ", ".join(why))
            print(line + (" <- " + ", ".join(why) if why else ""), flush=True)
        return new


def control(path, retail, dst):
    r, o = bytearray(Path(path).read_bytes()), Path(retail).read_bytes()
    for a, b in ((0x17BE4, 0x17C00), (0x18018, 0x1801A), (0x18032, 0x18034), (0x1829C, 0x182A0)):
        print(f"${a:X}: {r[a:b].hex()} -> {o[a:b].hex()}")
        r[a:b] = o[a:b]
    Path(dst).write_bytes(r)


def po(path, out, team, mode, seed):
    src = hooked(path, out)
    e = Emu(str(src))
    log = Log(e, 99)
    shown, run, f = [], e.run, [0, None, 0]
    G.to_setup(e, out)
    run(120)
    e.setw(R.PERLEN, 0)
    e.setw(R.TEAM1, team)
    e.setw(R.TEAM2, team + 1)
    run(30)
    e.setl(0xD066, (0x2545F491 * (seed + 1)) & 0xFFFFFFFF or 1)
    R.to_mode(e, mode)
    s = R.state(e)
    print("tree", s["potree"][:16], "level", s["gamelevel"], "mode", s["mode"], "team at", s["potreeteam"], flush=True)

    def stepped(n=1, **k):
        run(n, **k)
        f[0] += n
        for tag, g, t1, t2, s1, s2, per in log.poll(f[0], f"L{e.w(R.GAMELEVEL)} G{e.w(R.BOSGAMES)} P{e.w(G.GSP) + 1}"):
            lv = e.w(R.GAMELEVEL)
            at = sum(16 >> i for i in range(lv)) + 2 * g
            tree = [e.b(R.POTREE + at), e.b(R.POTREE + at + 1)] if at + 1 < 31 else None
            ok = tree is None or sorted(tree) == sorted((t1, t2))
            shown.append((lv, e.w(R.BOSGAMES), e.w(G.GSP), tag, g, t1, t2))
            if not ok:
                log.bad.append(f"L{lv} game {g}: shown {t1}-{t2}, tree {tree}")
        if f[0] // 60 != f[2]:
            f[2] = f[0] // 60
            c = e.w(G.CLOCK)
            if e.b(G.SCREEN) == 0 and c > 20 and f[1] is not None and 0 < f[1] - c < 10 and f[2] % 8 == 0 and G.ours(e):
                e.setw(G.CLOCK, 6)
                c = 6
            f[1] = c

    e.run = stepped
    rom = Path(path).read_bytes()
    n = R.play_games(e, out, rom, team, True, f"po{mode}", limit=60)
    (out / "shown.txt").write_text(chr(10).join(map(str, shown)))
    print(f"RESULT {Path(path).name} playoffs mode {mode}: {n} games, shown {({NAMES[k]: v for k, v in log.count.items()})}, "
          f"levels {sorted({x[0] for x in shown})}, games by level {({lv: sorted({x[4] for x in shown if x[0] == lv}) for lv in range(4)})}, PROBLEMS {len(log.bad)}")
    for b in log.bad[:12]:
        print(b)


def structs(e):
    return [(e.w(GS + 16 * g), e.w(GS + 16 * g + 2), e.w(GS + 16 * g + 10), e.w(GS + 16 * g + 12), e.w(GS + 16 * g + 8), e.w(GS + 16 * g + 14)) for g in range(8)]


def ram(rom, out):
    e = Emu(rom)
    G.to_setup(e, out)
    for i in range(0, 0x104, 2):
        e.setw(RING + i, 0xA55A)
    e.run(4, hold=["START"])
    G.into_play(e)
    gone = set()
    for k in range(400):
        e.run(30, hold=["START"] if e.b(G.SCREEN) and k % 4 == 0 else [])
        if e.b(G.SCREEN) == 0 and e.w(G.CLOCK) > 30 and k % 20 == 0:
            e.setw(G.CLOCK, 6)
        gone |= {i for i in range(0, 0x104, 2) if e.w(RING + i) != 0xA55A}
    print("ram: words changed at", [hex(RING + i) for i in sorted(gone)], "period reached", e.w(G.GSP))


def play(path, out, teams, mode, games, demo):
    e = Emu(str(hooked(path, out)))
    log = Log(e, teams)
    if demo:
        e.run(900)
        for k in range(200):                       # the title and credits left alone until a demo plays
            e.run(60)
            if e.b(G.SCREEN) == 0 and e.w(G.CLOCK) not in (0, 0xFFFF):
                break
        print("demo under way after", 900 + 60 * (k + 1), "frames; playing", e.w(R.HOMETEAM), e.w(R.VISTEAM), structs(e), flush=True)
        e.run(1200)
        e.screenshot(out / "demo.png")
        for _ in range(6):
            e.run(4, hold=["START"])
            e.run(200)
            if e.b(G.SCREEN) == 15:
                break
        e.screenshot(out / "after_demo.png")
        print("after the demo: screen", e.b(G.SCREEN), flush=True)
    else:
        if SRAM:
            mem = R.sram(e)
            for i, v in enumerate(Path(SRAM).read_bytes()):
                mem[i] = v
        G.to_setup(e, out)
    e.run(60)
    e.setw(R.TEAM1, 0)
    e.setw(R.TEAM2, 1)
    if mode == 0:                                                   # the teams are taken when an option changes: round by the Shootout
        for m in ((1, 2, 3) if FLIP else (1,) if SRAM else ()) + (4,):
            R.to_mode(e, m)
            print("  through play mode", e.w(G.PLAYMODE), "level", e.w(R.GAMELEVEL), structs(e), flush=True)
        for _ in range(5):
            if e.w(G.PLAYMODE) == 0:
                break
            R.press(e, "RIGHT")
    else:
        R.to_mode(e, mode)
    print("play mode", e.w(G.PLAYMODE), "teams", e.w(R.TEAM1), e.w(R.TEAM2), "level", e.w(R.GAMELEVEL), flush=True)
    e.run(4, hold=["START"])
    e.run(300)
    e.screenshot(out / "first_menu.png")
    s = structs(e)
    print("games made:", s, flush=True)
    f, still, quiet, last, done, gsp, opened, cut, last_s = 0, 0, 0, None, 0, None, None, 0, s
    while done < games and f < 60 * 60 * 40 * games:
        e.setw(R.CONT1, 0)
        e.setw(R.CONT2, 0)
        e.run(1)
        f += 1
        if log.poll(f, f"P{e.w(G.GSP) + 1}"):
            quiet = 0
        quiet += 1
        if f % 30 == 0:
            for k in range(12):
                a = R.BASE + R.SZ * k + 0x62
                e.setb(a, e.b(a) & ~8)
        if f % 60 == 0:
            c = (e.w(G.CLOCK), e.b(G.SCREEN))
            still = still + 1 if c == last else 0
            last = c
            s = structs(e)
            if s != last_s:
                print(f"  f{f} P{e.w(G.GSP) + 1} games now: {s}", flush=True)
                last_s = s
            if f % 3600 == 0:
                lowload.breathe()
        p = e.w(G.GSP)
        if p != gsp:
            print(f"f{f} period {p + 1} screen {e.b(G.SCREEN):X} playing {e.w(R.HOMETEAM)}-{e.w(R.VISTEAM)} {e.w(R.HM)}-{e.w(R.AW)}", flush=True)
            if gsp is not None and (p < gsp or p >= 4):
                done += 1
            gsp, cut, opened = p, 0, None
        if e.b(G.SCREEN) == 0 and e.w(G.CLOCK) > 30 and still == 0 and f % 60 == 1:
            cut += 1
            if cut == 12:
                e.setw(G.CLOCK, 5)
        menu = still >= 5 and quiet > 300 and log.n and opened != p
        if menu:                                                    # the ticker and highlights are over: a pad on a team keeps the menu
            opened = p
            e.setw(R.CONT1, 1)
            e.run(700)
            e.screenshot(out / f"menu_{done}_{p}.png")
            items = []
            for _ in range(14):
                it = e.w(R.ITEM)
                if it in items:
                    break
                items.append(it)
                if SCORES is None:
                    e.screenshot(out / f"menu_{done}_{p}_item{it}.png")
                R.press(e, "DOWN")
            print("  menu items", items, flush=True)
            line = {7: 4, 8: 5}.get(len(items), 6 if len(items) >= 11 else None)     # the pregame menus, then the rest; a shootout has none
            if SCORES is not None and line is not None:
                for _ in range(20):
                    if e.w(R.ITEM) == line:
                        break
                    R.press(e, "UP")                               # the menu stops at its ends
                e.run(4, hold=["C"])
                e.run(200)
                log.poll(f, f"P{p + 1}")
                e.screenshot(out / f"scores_{done}_{p}.png")
                e.run(4, hold=["START"])
                e.run(150)
            e.run(4, hold=["START"])
            still = 0
        elif still >= 14 and quiet > 60 * 14:
            e.run(4, hold=["START"])
            still = 0
    print(f"RESULT {Path(path).name} mode {mode}{' after a demo' if demo else ''}: {done} games, shown {({NAMES[k]: v for k, v in log.count.items()})}, "
          f"teams seen {sorted(log.seen)}, PROBLEMS {len(log.bad)}")
    for b in log.bad[:12]:
        print(b)


SCORES, FLIP, SRAM = None, False, None


def main():
    global SCORES, FLIP, SRAM
    opt = {a.split("=")[0]: a.split("=")[1] for a in sys.argv if "=" in a}
    SRAM = opt.get("sram")
    if sys.argv[1] == "control":
        return control(*sys.argv[2:5])
    FLIP = "flip" in sys.argv
    mode, rom, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    if mode == "ram":
        return ram(rom, out)
    rest = [a for a in sys.argv[4:] if "=" not in a and a != "flip"]
    if mode == "po":
        return po(rom, out, int(rest[0]), int(rest[1]), int(opt.get("seed", 0)))
    SCORES = next((int(a[7:]) for a in sys.argv if a.startswith("scores=")), None)
    play(rom, out, int(rest[0]), int(rest[1]), int(rest[2]), "demo" in rest)


if __name__ == "__main__":
    main()
