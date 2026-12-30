"""NOSE4Web's "Line Changes kept when a Shootout is left early" on the SNES (2026-12-30). The original's PlayShootout sets OptLine 0 and puts it back only at its end; the build
keeps $5060 + the setting at $7E:EFFA (SA-1 BW-RAM $40:A00A, Practice's word) and PauseExitGame's and demoread's ways to Opening2 put it back while shootoutmode is on.
All by the pads from power-on (snes_practice_check's P), the setting put into OptLine at Game Setup.

  exits ROM OUT      each setting: a Shootout left from its opening menu and after three attempts; OptLine every frame of it; then a Regular Season game (do lines change?)
  demo ROM OUT       each setting, no pad on a team: an attempt left by B, and by the pause menu
  ends ROM OUT       each setting, a Shootout played to its end
  changed ROM OUT    a Shootout left (early, or played out) with one setting, another chosen by the pad at Game Setup, a Regular Season game left early, Game Setup again
  mix ROM OUT        (Practice builds) Practice and Shootout by turns, each left early
  season ROM OUT     (season shootout builds) each setting, a game tied late, overtime, its shootout to the end, on to Game Setup
  reset ROM OUT how  each setting other than the power-on one, then the console reset in: shootout, practice, end (a finished Shootout's last screen), regular; the setting after it
  power ROM OUT how  the same with the power switched off and on, save memory kept (a fresh process: writes OUT/how_V.bin, then reads it)

python snes_shootout_lines_check.py MODE ... [--up=N]"""
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lowload  # noqa: E402
from snes_practice_check import OPTLINE, PATTERN, SFLAGS, SOMODE, STOPPED, P, into_play, nxt, quit_to_setup, shootout  # noqa: E402

LINE = 0x1796


def sel(p, mode, v):
    p.choose("Regular Season")
    p.m.setw(OPTLINE, v)
    return p.choose(mode)


def word(p):
    return f"{p.buf[p.o + 2] | p.buf[p.o + 3] << 8:04X}"


def regular(p, frames=15000):
    """A Regular Season game, the computer on both teams once it runs: line changes seen."""
    from snes_60fps_cvc import computer_only
    p.choose("Regular Season")
    f = into_play(p, (1, 0))
    computer_only(p.m)
    seen = [set(), set()]
    for i in range(frames):
        p.e.run(1)
        for t in (0, 1):
            seen[t].add(p.w(LINE + 2 * t))
    return f, p.w(OPTLINE), [sorted(s) for s in seen]


def exits(rom, out, up):
    p = P(rom, out)
    for where in ("opening menu", "third attempt"):
        for v in (0, 1, 2):
            sel(p, "Shootout", v)
            p.start((1, 0))
            got, run = Counter(), p.e.run

            def each(n, **kw):
                for _ in range(n):
                    run(1, **kw)
                    got[p.w(OPTLINE)] += bool(p.w(SOMODE) & 0xFF) and not left
            left = False
            p.e.run = each
            if where == "third attempt":
                k = (None, None)
                for _ in range(3):
                    k = nxt(p, k)
                    p.e.run(20)
                    if _ < 2:
                        p.force()
            left = True
            p.e.run = run
            w = word(p)
            r = quit_to_setup(p, up)
            a = (r["asked"], r["line"], r["name"], "word", w, "->", word(p))
            print(where, "setting", v, "in the shootout", dict(got), "left:", *a, flush=True)
            if where == "third attempt":
                st = p.e.serialize()
                print("   regular game", regular(p), flush=True)
                p.e.unserialize(st)


def quit_regular(p, up):
    for _ in range(4000):
        if not p.w(STOPPED):
            break
        p.e.run(1)
    r = quit_to_setup(p, up)
    return r["asked"], p.name(), "somode", p.w(SOMODE), "line", p.w(OPTLINE), "word", word(p)


def demo(rom, out, up):
    p = P(rom, out)
    for how in ("B", "pause menu"):
        for v in (0, 1, 2):
            sel(p, "Shootout", v)
            p.start((0, 0))
            k = nxt(p, (None, None))
            p.e.run(60)
            during = p.w(OPTLINE)
            if how == "B":
                p.tap("B", 700)
                asked = ""
            else:
                asked = quit_to_setup(p, up)["asked"]
            p.pic("left")
            print("no pads,", how, "setting", v, "attempt", k, "during", during, "->", asked, p.w(OPTLINE), p.name(), word(p), flush=True)


def ends(rom, out, up):
    p = P(rom, out)
    PATTERN[2], PATTERN[0] = "-----", "GGGGG"
    for v in (0, 1, 2):
        sel(p, "Shootout", v)
        p.start((1, 0))
        rows = shootout(p)
        s = p.score()
        p.e.run(700)
        print("setting", v, "attempts", len(rows), s, "end:", p.w(OPTLINE), p.name(), "somode", p.w(SOMODE), word(p), flush=True)


def set_by_pad(p, want):
    """Down to the Line Changes line at Game Setup, then RIGHT until it is `want`."""
    for _ in range(8):
        st, v = p.e.serialize(), p.w(OPTLINE)
        p.tap("RIGHT")
        if p.w(OPTLINE) != v:
            break
        p.e.unserialize(st)
        p.tap("DOWN")
    for _ in range(3):
        if p.w(OPTLINE) == want:
            break
        p.tap("RIGHT")
    got = p.w(OPTLINE)
    for _ in range(8):
        p.tap("UP")
    return got


def changed(rom, out, up):
    p = P(rom, out)
    PATTERN[2], PATTERN[0] = "-----", "GGGGG"
    for how in ("left", "played out"):
        for v, n in ((1, 0), (0, 1), (1, 2), (2, 0)):
            sel(p, "Shootout", v)
            p.start((1, 0))
            if how == "left":
                nxt(p, (None, None))
                p.e.run(30)
                quit_to_setup(p, up)
            else:
                shootout(p)
                p.e.run(700)
            a = p.w(OPTLINE), word(p)
            p.choose("Regular Season")
            got = set_by_pad(p, n)
            p.pic("changed")
            into_play(p, (1, 0))
            b = p.w(OPTLINE)
            print(how, "setting", v, "after", *a, "changed to", n, got, "in the game", b, "left", quit_regular(p, up), flush=True)


def mix(rom, out, up):
    p = P(rom, out)
    for v in (0, 1, 2):
        sel(p, "Practice", v)
        row = []
        for mode in ("Practice", "Shootout", "Practice", "Practice", "Shootout", "Shootout", "Practice"):
            p.choose(mode)
            p.start((1, 0))
            nxt(p, (None, None))
            p.e.run(30)
            d = p.w(OPTLINE)
            r = quit_to_setup(p, up)
            row.append((mode[0], d, r["line"], r["name"][0], r["asked"]))
        print("setting", v, row, flush=True)


def season(rom, out, up):
    p = P(rom, out)
    m = p.m
    for v in (0, 1, 2):
        sel(p, "Regular Season", v)
        into_play(p, (1, 0))
        p.e.run(200)
        for i in range(8):
            m.setw(0x177E + 2 * i, 0)
        for a, x in ((0x178E, 2), (0x1790, 2), (0x177E, 2), (0x1780, 2), (0x1630, 2), (0x1632, 3)):
            m.setw(a, x)
        ot = False
        for f in range(16000):
            if p.w(SOMODE) & 0xFF or p.w(0x1630) >= 4:
                break
            if p.w(0x1630) == 3 and not ot and not p.w(STOPPED) and p.w(0x1632) > 10:
                m.setw(0x1632, 3)
                ot = True
            p.e.run(1, hold=["START"] if f % 900 < 6 and f > 900 and p.w(STOPPED) else [])
        on = p.w(SOMODE), p.w(OPTLINE)
        rows = shootout(p, 40)
        p.e.run(600)
        a = p.w(0x1630), p.score(), p.w(OPTLINE), word(p)
        p.pic("over")
        for f in range(30000):                                    # past the three stars and the end menu to Game Setup: every button in turn
            if p.w(0x0D15) and p.paused():
                break
            p.e.run(1, hold=["START"] if f % 200 < 6 else [])
        p.pic("end_menu")
        r = quit_to_setup(p, up)
        p.pic("setup")
        print("setting", v, "shootout", on, "attempts", len(rows), "over", *a, "Game Setup", r["asked"], p.name(), p.w(OPTLINE), word(p), flush=True)
        if not r["asked"]:
            break


def into(p, how, v):
    sel(p, "Practice" if how == "practice" else "Regular Season" if how == "regular" else "Shootout", v)
    if how == "regular":
        into_play(p, (1, 0))
        return
    p.start((1, 0))
    if how == "end":
        PATTERN[2], PATTERN[0] = "-----", "GGGGG"
        shootout(p)
    else:
        nxt(p, (None, None))
        p.e.run(30)


def setup_again(p):
    """From the power or a reset to Game Setup, as P does."""
    import menu_shots as MS
    from snes_practice_check import PLAYMODE
    first = None
    for wait in ("w1500", "START w300", "START w300", "START w300"):
        MS.play(p.e, wait, p.out)
        first = p.w(OPTLINE)
        a = p.w(PLAYMODE)
        p.tap("RIGHT")
        if a == 0 and p.w(PLAYMODE) == 1:
            break
    p.tap("LEFT")
    p.pic("setup")
    return first, p.w(OPTLINE), p.name()


def reset(rom, out, how):
    p = P(rom, out)
    d = p.w(OPTLINE)
    for v in (0, 1, 2):
        into(p, how, v)
        w = word(p)
        p.e.lib.retro_reset()
        kept = word(p)
        for f in range(1500):
            p.e.run(1)
            if word(p) != kept:
                break
        print("the word", kept, "right after the reset,", word(p), "at frame", f, end="; ")
        a = setup_again(p)
        print(how, "power-on setting", d, "set to", v, "word", w, "-> after the reset", *a, "word", word(p), flush=True)


def power(rom, out, how):
    out.mkdir(parents=True, exist_ok=True)
    for v in (0, 1, 2):
        for step in ("off", "on"):
            t = subprocess.run([sys.executable, __file__, "power_" + step, rom, str(out / f"{how}{v}"), how, str(v)], capture_output=True, text=True).stdout
            print(" ".join(x for x in t.splitlines() if not x.startswith("Map")), flush=True)


def power_step(step, rom, out, how, v):
    import ctypes as C
    import menu_shots as MS
    if step == "power_off":
        p = P(rom, out)
        d = p.w(OPTLINE)
        into(p, how, v)
        n = p.e.lib.retro_get_memory_size(0)
        (out / "save.bin").write_bytes(C.string_at(p.e.lib.retro_get_memory_data(0), n) if n else b"")
        print(how, "power-on setting", d, "set to", v, "word", word(p), "save memory", n, end=" ")
        return
    real = MS.emulator

    def loaded(r):
        e = real(r)
        b = (out / "save.bin").read_bytes()
        if b:
            C.memmove(e.lib.retro_get_memory_data(0), b, len(b))
        return e
    MS.emulator = loaded
    p = P(rom, out)
    p.pic("on")
    print("-> after the power", p.w(OPTLINE), p.name(), "word", word(p))


def main():
    lowload.gentle()
    up = int(next((x[5:] for x in sys.argv if x.startswith("--up=")), 0))
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    rom, out = a[1], Path(a[2])
    if a[0].startswith("power_"):
        power_step(a[0], rom, out, a[3], int(a[4]))
    elif a[0] in ("reset", "power"):
        globals()[a[0]](rom, out, a[3])
    else:
        dict(exits=exits, demo=demo, ends=ends, changed=changed, mix=mix, season=season)[a[0]](rom, out, up)


if __name__ == "__main__":
    main()
