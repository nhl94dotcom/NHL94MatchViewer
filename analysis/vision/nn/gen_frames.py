"""Training frames for a video network (2026-12-01): a Genesis NHL '94 game played in the headless emulator, each frame's
picture saved with exact labels from the game's memory. The picture is the core's own 256 x 224 output reduced to the
Genesis colour levels (3 bits a channel: 512 colours) and stored as a per-chunk palette plus one byte a pixel, compressed
(about 10 KB a frame). The labels, per frame: the screen ($FFF7), period, clock, the camera (Hpos $BD1C, Vpos $BD18),
the aim word ($BEDC), the seed, both pads' bytes, and for records 0-14 (0-5 home, 6-11 away, 12 / 13 nets, 14 the
puck): X, Y, Z (+$00 / +$14 / +$18), speed X / Y / Z (+$28 / +$2A / +$2C), sprite frame (+$06), position (+$35), facing
(+$55), animation (+$58), pflags (+$62); the puck's carried flag and last carrier (+$60 / +$61); the shots of each team
(the release is found later from them and the carrier). Screen point of a record: x = X - Hpos + 128,
y = 107 - Y + Vpos - Z (VIEWER_NOTES "The video reader").

Play: power-on to Game Setup, the teams from the game number, 5-minute periods, penalties on but offsides, line changes
off; the computer on both sides (pads cleared every second, as gen_awareness_cvc). One process, gentle; it stops early
when the drive's free space falls under MIN_FREE_GB.

python gen_frames.py ROM OUT_DIR GAMES FRAMES_A_GAME [EVERY] [FIRST_GAME] [--shift=K]
  EVERY: keep every Nth frame of live play (default 2). Output: OUT_DIR/g<n>_<chunk>.npz (frames, palettes, labels).
  --shift=K (2026-12-01, the second batch): game n is team n against team n + K, both modulo the ROM's team count
  (tools/systems/genesis.team_count: 28 on retail, the All-Stars included), so a run of that many games has every team
  home once and away once. Without it, the first batch's pairing (n % 26 against (7n + 3) % 26: team 25 never home,
  team 22 never away). Each chunk keeps its game's team numbers (`teams`): the ids read in play ($C6F7 / $CA5B).
  **Teams are set by presses on Game Setup, not by writing Opt1team / Opt2team** (2026-12-01): written words leave
  the game MTL against LA whatever they say, so the first batch and the first --shift batch were one matchup per ROM
  (retail LA-MTL, GLHL ERF-CAW, CDL CGS-SJS); without --shift the old writing is kept (it reproduces them)."""
import shutil
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scoring_map"))
import gen_ot_check as G
import lowload
from emu import Emu

MIN_FREE_GB = 25
TEAMS_OVERRIDE = None    # --teams=N: the menu's own team count when it offers fewer than the ROM's slots (the GLHL: 10,
                         # CDL Season 12: 24)
BOOT_STARTS = 2          # --boot-starts=1: START presses from power-on to Game Setup (CDL Season 12: 1)
CHUNK = 500
TEAM1, TEAM2, PERLEN, OPTPEN, OPTLINE = 0xD04C, 0xD04E, 0xD050, 0xD056, 0xD058
SEED, CONT1, CONT2, GSP, CLOCK, SCREEN = 0xD066, 0xC328, 0xC32A, 0xC466, 0xC468, 0xFFF7
VPOS, HPOS, AIM, PAD1, PAD2 = 0xBD18, 0xBD1C, 0xBEDC, 0xBEEF, 0xBEF1   # ram94: Vpos, Oldrow, Hpos
BASE, SZ = 0xB04A, 0x80
SHOTS = (0xC6CE, 0xCA32)
WORDS = (0x00, 0x14, 0x18, 0x28, 0x2A, 0x2C, 0x06, 0x58)       # signed words per record
BYTES = (0x35, 0x55, 0x62, 0x60, 0x61)                          # bytes per record
GLOBAL = ["screen", "period", "clock", "hpos", "vpos", "aim", "seed_hi", "seed_lo", "pad1", "pad2", "shots_h", "shots_a"]


def free_gb(p):
    return shutil.disk_usage(p).free / 2 ** 30


def picture(e):
    """The frame as Genesis levels: (H, W) colour codes r * 64 + g * 8 + b, each 0-7."""
    data, w, h, pitch = e.frame
    if getattr(e, "pixfmt", 0) == 2:                                 # RGB565
        a = np.frombuffer(data, np.uint16).reshape(h, pitch // 2)[:, :w].astype(np.int32)
        r, g, b = (a >> 11) & 31, (a >> 5) & 63, a & 31
        r, g, b = r >> 2, g >> 3, b >> 2
    else:                                                            # XRGB8888
        a = np.frombuffer(data, np.uint8).reshape(h, pitch)[:, :w * 4].reshape(h, w, 4).astype(np.int32)
        b, g, r = a[..., 0] >> 5, a[..., 1] >> 5, a[..., 2] >> 5
    return (r * 64 + g * 8 + b).astype(np.uint16)


def labels(e):
    s = lambda v: v - 0x10000 if v & 0x8000 else v
    g = [e.b(SCREEN), e.w(GSP), e.w(CLOCK), s(e.w(HPOS)), s(e.w(VPOS)), e.w(AIM), e.w(SEED), e.w(SEED + 2),
         e.b(PAD1), e.b(PAD2), e.w(SHOTS[0]), e.w(SHOTS[1])]
    rec = [[s(e.w(BASE + SZ * k + o)) for o in WORDS] + [e.b(BASE + SZ * k + o) for o in BYTES] for k in range(15)]
    return g, rec


def save(out, n, chunk, pics, labs, recs, frames, teams=(-1, -1)):
    pal, idx = np.unique(np.stack(pics), return_inverse=True)
    assert len(pal) <= 256, len(pal)
    np.savez_compressed(out / f"g{n:04d}_{chunk:03d}.npz", pal=pal.astype(np.uint16), teams=np.array(teams, np.int32),
                        pix=idx.reshape(len(pics), *pics[0].shape).astype(np.uint8), glob=np.array(labs, np.int32),
                        rec=np.array(recs, np.int32), frame=np.array(frames, np.int32), glob_names=np.array(GLOBAL),
                        rec_words=np.array(WORDS), rec_bytes=np.array(BYTES))


def game(rom, out, n, frames_wanted, every, shift=None):
    e = Emu(rom)
    if BOOT_STARTS == 1:                 # CDL Season 12: one START from power-on reaches Game Setup (two go past it)
        e.run(900)
        e.run(4, hold=["START"])
        e.run(320)
    else:
        G.to_setup(e, out)
    if shift:
        sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
        from systems import genesis as GS
        teams = TEAMS_OVERRIDE or GS.team_count(Path(rom).read_bytes())
        pair = (n % teams, (n + shift) % teams)
    else:
        teams = 26
        pair = (n % teams, (n * 7 + 3) % teams if (n * 7 + 3) % teams != n % teams else (n + 1) % teams)
    if shift:
        # 2026-12-01: writing Opt1team / Opt2team leaves the game MTL against LA (ids 11 / 10) whatever is written: the
        # first two batches were one matchup per ROM. The teams are picked by RIGHT presses on Game Setup's Home and
        # Visitor lines (gen_team_play_check.pick) and checked in play below.
        import gen_team_play_check as TP
        TP.press(e, "DOWN")
        TP.press(e, "DOWN")
        TP.pick(e, TEAM1, pair[0], out, f"setup_g{n:04d}_home")
        TP.press(e, "DOWN")
        TP.pick(e, TEAM2, pair[1], out, f"setup_g{n:04d}_visitor")
    else:
        e.setw(TEAM1, pair[0])
        e.setw(TEAM2, pair[1])
    e.setw(PERLEN, 0)
    e.setw(OPTPEN, 2)
    e.setw(OPTLINE, 1)
    if not G.into_play(e):
        return "never reached play"
    ids = (e.b(0xC6F7), e.b(0xCA5B))                 # the teams actually playing
    if shift and ids != pair:
        return f"game {n}: teams {ids} in play, not {pair}: skipped"
    pair = ids
    e.setl(SEED, (0x2545F491 * (n + 1)) & 0xFFFFFFFF or 1)
    pics, labs, recs, fr, chunk, kept, f, still, last = [], [], [], [], 0, 0, 0, 0, None
    while kept < frames_wanted and e.w(GSP) < 3 and f < 60 * 60 * 40:
        if f % 60 == 0:
            e.setw(CONT1, 0)
            e.setw(CONT2, 0)
            for k in range(12):
                e.setb(BASE + SZ * k + 0x62, e.b(BASE + SZ * k + 0x62) & ~8)
            c = e.w(CLOCK)
            still = still + 1 if c == last else 0
            last = c
            if f % 3600 == 0:
                lowload.breathe()
                if free_gb(out) < MIN_FREE_GB:
                    print("stopped: free space under", MIN_FREE_GB, "GB", flush=True)
                    break
        keep = f % every == 0 and e.b(SCREEN) == 0
        if keep:
            g, r = labels(e)                     # the picture a frame shows is drawn from memory as it stood before it
        e.want_frame = keep
        e.run(1, hold=["START"] if still >= 8 and f % 60 < 2 else [])
        e.want_frame = False
        f += 1
        if keep and e.frame is not None:
            pics.append(picture(e))
            labs.append(g)
            recs.append(r)
            fr.append(f)
            kept += 1
            if len(pics) == CHUNK:
                save(out, n, chunk, pics, labs, recs, fr, pair)
                pics, labs, recs, fr, chunk = [], [], [], [], chunk + 1
    if pics:
        save(out, n, chunk, pics, labs, recs, fr, pair)
    (out / f"g{n:04d}.done").write_text(f"{pair[0]} {pair[1]} {kept}\n")
    return f"game {n} (teams {pair[0]} v {pair[1]}): {kept} frames kept of {f}"


def main():
    flags = [x for x in sys.argv[1:] if x.startswith("--")]
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    rom, out, games, per = a[0], Path(a[1]), int(a[2]), int(a[3])
    every = int(a[4]) if len(a) > 4 else 2
    first = int(a[5]) if len(a) > 5 else 0
    shift = next((int(x.split("=", 1)[1]) for x in flags if x.startswith("--shift=")), None)
    global TEAMS_OVERRIDE
    TEAMS_OVERRIDE = next((int(x.split("=", 1)[1]) for x in flags if x.startswith("--teams=")), None)
    global BOOT_STARTS
    BOOT_STARTS = next((int(x.split("=", 1)[1]) for x in flags if x.startswith("--boot-starts=")), 2)
    out.mkdir(parents=True, exist_ok=True)
    lowload.gentle()
    for n in range(first, first + games):
        if (out / f"g{n:04d}.done").exists() or (not shift and list(out.glob(f"g{n:04d}_*.npz"))):
            continue
        for f in out.glob(f"g{n:04d}_*.npz"):          # a game cut short (the run stopped): made again whole
            f.unlink()
        if free_gb(out) < MIN_FREE_GB:
            print("stopped: free space under", MIN_FREE_GB, "GB")
            break
        t = time.time()
        print(game(rom, out, n, per, every, shift), f"{time.time() - t:.0f} s", flush=True)


if __name__ == "__main__":
    main()
