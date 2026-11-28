"""The intermission report (2026-11-28, Match Viewer's prototype for NHL '94 Genesis: romhacks/intreport94.asm). Between
periods and at the game's end the ticker box first shows up to two pages of two lines about the game, chosen by the
ROM from the two team stat blocks; then the ticker and highlights as before.

build OUT_ROM: the disassembly clone copied, the routine included after the 1 MB fill, Intermission's
  "bsr.w GetShifter / move.w d1,(TickerNum).w" replaced by "jsr (IntReport).l / nop" (same 8 bytes), a dev build
  (no checksum); the ROM is retail but for the hook, the dev build's checksum bytes and the routine at $100000.
play ROM OUT [GAMES]: computer games (a period end: gsp past its highest so far with the game's own team ids,
  $C6F7 / $CA5B, since the intermission highlights of other games change gsp and the teams) (5-minute periods, penalties on, pads off the teams); at each period's end the
  stat blocks saved, the lines the report should show (want(): the routine's rules again in Python), and the screen
  every 20 frames for 900 frames, no presses (OUT/gNN_pP_kk.png, OUT/gNN_pP_box.png: the box on each page);
  results.jsonl. Then on to the next period (START when the clock stalls, as gen_ref_cvc).
skip ROM OUT: one period, then START on the report's first page: the ticker and highlights must not follow
  (sf3sbut, TickerNum -1), the game goes on to period 2."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import gen_ot_check as G
import lowload
from emu import Emu
from paths import DISASM, WORK

HERE = Path(__file__).resolve().parent
ASM = HERE / "romhacks" / "intreport94.asm"
H, A = 0xC6CE, 0xCA32
PERLEN, OPTPEN, OPTLINE, SEED, CONT1, CONT2, GSP, CLOCK = 0xD050, 0xD056, 0xD058, 0xD066, 0xC328, 0xC32A, 0xC466, 0xC468
BASE, SZ = 0xB04A, 0x80
HOOK_OLD = """	bsr.w	GetShifter				;d1 = highest game index
	move.w	d1,(TickerNum).w		;ticker starts from the last game
.top"""
HOOK_NEW = """	jsr	(IntReport).l			;intermission report, then GetShifter / TickerNum as before
	nop
.top"""


def build(out_rom):
    b = WORK / "intreport" / "g94"
    if b.exists():
        shutil.rmtree(b)
    b.mkdir(parents=True)
    arch = subprocess.run(["git", "archive", "HEAD"], cwd=DISASM, capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(b)], input=arch, check=True)
    shutil.copy(WORK / "nhl94_retail.bin", b / "nhl94retail.bin")
    shutil.copy(ASM, b / "src" / "intreport94.asm")
    p = b / "src" / "engine" / "scoreboard94.asm"
    s = p.read_text(encoding="latin-1")
    assert s.count(HOOK_OLD) == 1, "the hook site moved in the disassembly"
    p.write_text(s.replace(HOOK_OLD, HOOK_NEW), encoding="latin-1")
    p = b / "src" / "nhl94.asm"
    s = p.read_text(encoding="latin-1")
    mark = "(docs/EXPANDING_THE_ROM.md)\n"
    assert s.count(mark) == 1
    p.write_text(s.replace(mark, mark + "\tinclude\tintreport94.asm\t\t; Match Viewer: intermission report\n"),
                 encoding="latin-1")
    npm = shutil.which("npm") or "npm"
    subprocess.run([npm, "install", "--silent"], cwd=b, check=True, shell=True)
    subprocess.run([npm, "run", "build:dev"], cwd=b, check=True, shell=True)
    shutil.copy(b / "output" / "nhl94-dev.bin", out_rom)
    r, n = (WORK / "nhl94_retail.bin").read_bytes(), Path(out_rom).read_bytes()
    diff = [i for i in range(len(r)) if r[i] != n[i]]
    end = max(i for i in range(0x100000, len(n)) if n[i] != 0xFF)
    print("differs from retail below 1 MB at", [hex(i) for i in diff], "; routine $100000-", hex(end),
          end - 0x100000 + 1, "bytes")


def stats(e, base):
    w = lambda o: e.w(base + o)
    b = lambda o: e.b(base + o)
    return dict(shots=w(0), ppg=w(2), ppopp=w(4), zone=w(0xA), score=w(0xC), fo=w(0xE), chk=w(0x10), passt=w(0x12),
                passc=w(0x14), perg=[b(0x343 + p) for p in range(4)], shg=w(0x356), brk=w(0x358), brkg=w(0x35A),
                otg=w(0x35E), goals=[b(0xB4 + i) for i in range(26)], pshots=[b(0xE8 + i) for i in range(26)])


def want(T, gsp, goalies):
    """The routine's facts again: (score, text) best first, at most four. Names as roster slots (#n)."""
    facts = []
    ab = ["H", "A"]
    for t in (0, 1):
        me, ot, g = T[t], T[1 - t], goalies[t]
        sk = [(me["goals"][i], -i) for i in range(g, 26)]
        best, slot = max(sk) if sk else (0, 0)
        slot = -slot
        if best >= 3:
            facts.append((110, f"Hat trick for #{slot}!"))
        elif best == 2:
            facts.append((80, f"#{slot} has 2 goals"))
        if ot["score"] == 0 and ot["shots"] >= 8:
            gs = max(range(g), key=lambda i: (me["pshots"][i], -i)) if g else 0
            facts.append((50 + 2 * ot["shots"], f"#{gs} stops all {ot['shots']}"))
        d = me["shots"] - ot["shots"]
        if d >= 5:
            facts.append((30 + 4 * d + (25 if me["score"] <= ot["score"] else 0),
                          f"{ab[t]} outshooting {ab[1-t]} {me['shots']}-{ot['shots']}"))
        if me["ppg"] == 0 and me["ppopp"] >= 2:
            facts.append((35 + 6 * me["ppopp"], f"{ab[t]} 0 for {me['ppopp']} on the PP"))
        elif me["ppg"] >= 2:
            facts.append((75, f"{ab[t]} power play {me['ppg']} for {me['ppopp']}"))
        for k, txt in (("fo", "wins draws"), ("chk", "outhitting")):
            d = me[k] - ot[k]
            if d >= 4:
                facts.append((25 + 3 * d, f"{ab[t]} {txt} {me[k]}-{ot[k]}"))
        if me["zone"] >= 60 and 2 * me["zone"] >= 3 * ot["zone"]:
            facts.append((40, f"{ab[t]} zone time {me['zone']}s-{ot['zone']}s"))
        if me["brkg"] >= 2:
            facts.append((70, f"{ab[t]}: {me['brkg']} breakaway goals"))
        elif me["brk"] >= 3:
            facts.append((30 + 5 * me["brk"], f"{ab[t]} has had {me['brk']} breakaways"))
        if me["otg"] >= 2:
            facts.append((60, f"{ab[t]}: {me['otg']} one-timer goals"))
        if me["shg"]:
            facts.append((65, f"{ab[t]} scored shorthanded"))
        p = gsp - 1
        if p < 3 and me["perg"][p] >= 2 and ot["perg"][p] == 0:
            facts.append((45 + 10 * me["perg"][p], f"{ab[t]} scored {me['perg'][p]} in period {p + 1}"))
        if me["passt"] >= 10 and ot["passt"] >= 10:
            a, b = me["passc"] * 100 // me["passt"], ot["passc"] * 100 // ot["passt"]
            if a - b >= 15:
                facts.append((a - b + 10, f"{ab[t]} passing {a}%, {ab[1-t]} {b}%"))
    h, a = T[0]["score"], T[1]["score"]
    if h == a:
        facts.append((12, f"Tied {h}-{a}"))
    else:
        w = 0 if h > a else 1
        facts.append((12, f"{ab[w]} {'wins' if gsp >= 4 else 'leads'} {ab[1-w]} {max(h, a)}-{min(h, a)}"))
    out = []
    for _ in range(4):                       # the routine: the first record with the highest score, cleared
        if not facts:
            break
        k = max(range(len(facts)), key=lambda i: (facts[i][0], -i))
        if facts[k][0] <= 0:
            break
        out.append(facts.pop(k)[1])
    return out


def goalie_count(e, rom, base):
    """GetGoalieCount from the ROM: tmdata(a2) +$1E, GoalieOdds word offset at +10, one nibble a goalie."""
    td = e.l(base + 0x1E) & 0xFFFFFF
    off = int.from_bytes(rom[td + 10:td + 12], "big")
    off -= 0x10000 if off & 0x8000 else 0
    w = int.from_bytes(rom[td + off:td + off + 2], "big")
    n = 0
    while True:
        n += 1
        w = (w << 4) & 0xFFFF
        if not w:
            return n


def box(png, out):
    from PIL import Image
    Image.open(png).convert("RGB").crop((16, 176, 240, 224)).resize((448, 96), Image.NEAREST).save(out)


def play(rom, out, games=1, skip=False):
    out.mkdir(parents=True, exist_ok=True)
    data = Path(rom).read_bytes()
    res = open(out / "results.jsonl", "a")
    for n in range(games):
        e = Emu(rom)
        G.to_setup(e, Path(rom).parent)
        e.setw(PERLEN, 0)
        e.setw(OPTPEN, 2)
        e.setw(OPTLINE, 1)
        if not G.into_play(e):
            print("never reached play", flush=True)
            continue
        e.setl(SEED, (0x2545F491 * (n + 1)) & 0xFFFFFFFF or 1)
        frame, still, last, gsp = 0, 0, None, e.w(GSP)
        ids = (e.b(0xC6F7), e.b(0xCA5B))            # the game's teams: a highlight of another game shows others
        while frame < 60 * 60 * 40:
            if frame % 60 == 0:
                e.setw(CONT1, 0)
                e.setw(CONT2, 0)
                for k in range(12):
                    e.setb(BASE + SZ * k + 0x62, e.b(BASE + SZ * k + 0x62) & ~8)
                c = e.w(CLOCK)
                still = still + 1 if c == last else 0
                last = c
            e.run(1, hold=["START"] if still >= 8 and frame % 60 < 2 else [])
            frame += 1
            if e.w(GSP) <= gsp or (e.b(0xC6F7), e.b(0xCA5B)) != ids:
                continue                     # only a new period end of this game (highlights change gsp too)
            gsp = e.w(GSP)
            T = [stats(e, H), stats(e, A)]
            gl = [goalie_count(e, data, H), goalie_count(e, data, A)]
            lines = want(T, gsp, gl)
            tag = f"g{n:02d}_p{gsp}"
            shots = []
            for k in range(45):
                e.run(20)
                frame += 20
                p = out / f"{tag}_{k:02d}.png"
                e.screenshot(p)
                shots.append(p)
                if skip and k == 3:
                    e.run(4, hold=["START"])
                    frame += 4
            for k in (4, 14):                # page 1 and page 2 (each 192 frames from about frame 40)
                box(shots[k], out / f"{tag}_box{1 if k == 4 else 2}.png")
            rec = dict(game=n, gsp=gsp, home=T[0], away=T[1], goalies=gl, want=lines, frame=frame)
            res.write(json.dumps(rec) + "\n")
            res.flush()
            print(tag, "score", T[0]["score"], T[1]["score"], "shots", T[0]["shots"], T[1]["shots"], "->", lines,
                  flush=True)
            still, last = 0, None
            if gsp >= 4 or skip:
                break
            lowload.breathe()
        if skip:
            for k in range(60):              # what follows START: period 2's play, no ticker
                e.run(30)
                e.screenshot(out / f"after_skip_{k:02d}.png")
            print("after START: gsp", e.w(GSP), "clock", e.w(CLOCK), flush=True)


def control(rom, out_rom):
    """A scratch copy with Intermission's original 8 bytes back (the report never runs; the game is the same)."""
    b = bytearray(Path(rom).read_bytes())
    assert b[0x1315C:0x1315E] == b"\x4e\xb9", "no report hook at $1315C"
    b[0x1315C:0x13164] = bytes.fromhex("6100512C31C1CF2C")
    Path(out_rom).write_bytes(bytes(b))


def pages(rom, out, wait=500, items=4):
    """The first period of computer game 0; at its end the pads put back on their teams (with none, the game goes
    straight on to the next period); WAIT frames into the intermission a saved state, then from it each menu item
    1..items opened (DOWN x k, C: the menu takes them while the ticker runs; START is Resume): its page at the top,
    after DOWN held 300 frames and after RIGHT held 300 frames (OUT/item{k}_*.png). During the report DOWN and C turn
    its pages instead (waitxsr takes them), so WAIT 100 shows that and WAIT 500 (the report over) the pages."""
    out.mkdir(parents=True, exist_ok=True)
    e = Emu(rom)
    G.to_setup(e, Path(rom).parent)
    e.setw(PERLEN, 0)
    e.setw(OPTPEN, 2)
    e.setw(OPTLINE, 1)
    if not G.into_play(e):
        raise SystemExit("never reached play")
    e.setl(SEED, 0x2545F491)
    pads = (e.w(CONT1), e.w(CONT2))                      # put back at the period end: the menu wants a pad on a team
    frame, still, last, g0 = 0, 0, None, e.w(GSP)
    while e.w(GSP) == g0 and frame < 60 * 60 * 20:
        if frame % 60 == 0:
            e.setw(CONT1, 0)
            e.setw(CONT2, 0)
            for k in range(12):
                e.setb(BASE + SZ * k + 0x62, e.b(BASE + SZ * k + 0x62) & ~8)
            c = e.w(CLOCK)
            still = still + 1 if c == last else 0
            last = c
        e.run(1, hold=["START"] if still >= 8 and frame % 60 < 2 else [])
        frame += 1
    print(Path(rom).name, "period 1 over at frame", frame, "score", e.w(H + 0xC), e.w(A + 0xC), flush=True)
    e.setw(CONT1, pads[0])
    e.setw(CONT2, pads[1])
    e.run(wait)
    e.screenshot(out / "intermission.png")
    st = e.serialize()
    for k in range(1, items + 1):
        e.unserialize(st)
        for _ in range(k):
            e.run(4, hold=["DOWN"])
            e.run(20)
        e.run(4, hold=["C"])
        e.run(240)
        e.screenshot(out / f"item{k}_top.png")
        e.run(300, hold=["DOWN"])
        e.run(30)
        e.screenshot(out / f"item{k}_down.png")
        e.run(300, hold=["RIGHT"])
        e.run(30)
        e.screenshot(out / f"item{k}_right.png")
        if k == 2:                                       # Player Stats: each category in turn (RIGHT once each)
            e.run(300, hold=["UP"])
            for c in range(14):
                e.run(4, hold=["RIGHT"])
                e.run(40)
                e.screenshot(out / f"item2_cat{c:02d}.png")


def pages_compare(da, db):
    import numpy as np
    from PIL import Image
    for p in sorted(Path(da).glob("*.png")):
        a = np.asarray(Image.open(p).convert("RGB")).astype(int)
        b = np.asarray(Image.open(Path(db) / p.name).convert("RGB")).astype(int)
        d = (np.abs(a - b).sum(2) > 0)
        ys, xs = np.nonzero(d)
        print(f"{p.name:22s} differing pixels {int(d.sum()):6d}" +
              (f"  box x {xs.min()}-{xs.max()} y {ys.min()}-{ys.max()}" if d.any() else ""))


def main():
    a = sys.argv[1:]
    if a[0] == "control":
        control(a[1], a[2])
        return
    if a[0] == "pages":
        pages(a[1], Path(a[2]), int(a[3]) if len(a) > 3 else 500)
        return
    if a[0] == "pages-compare":
        pages_compare(a[1], a[2])
        return
    if a[0] == "build":
        build(a[1])
    elif a[0] == "play":
        play(a[1], Path(a[2]), int(a[3]) if len(a) > 3 else 1)
    elif a[0] == "skip":
        play(a[1], Path(a[2]), 1, skip=True)


if __name__ == "__main__":
    main()
