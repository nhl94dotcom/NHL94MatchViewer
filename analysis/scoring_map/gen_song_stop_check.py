"""Songs being stopped, two Genesis NHL '94 ROMs that should sound the same (2026-12-28, for NOSE4Web's cure of stop_current_song's stray write:
the original silences the song's channels through d0 with only its low byte set, so it can write $100 too low and leave a channel's volume as it was).

Both ROMs from power-on by the same presses, then from the same moment of play, for Boston and Chicago at home: a period's end and the next one's start,
a home goal and the face-off after it, a power play's face-off, the last minute, a pause during the song (gen_song1_check's cases), the pause menu entered
and left four times over a song (`menus`), a new song over the old one (`goal_in_song`), and a computer-only stretch of FRAMES frames (`long`).
Every frame: the driver's slots and channels ($D3A4-$D403), its command buffer and volume, pitch and patch tables ($D182-$D1A2), the save copy's bytes
$D086-$D08D, the puck, and the sound.

Compared up to where the play itself parts: frames whose driver differs, channels still on without a song or effect, and the sound, sample by
sample and per 0.1 s (real) loudness. Then for each ROM alone, after every song's end: channels on that no slot owns, for how long.

The two part sooner or later by the stop's length alone (a few cycles move the game's chance): a second cure doing the same, a little slower, is the control.

python gen_song_stop_check.py play ROM OUT base PAIR           (first, with the unpatched ROM: the moment of play both start from)
python gen_song_stop_check.py play ROM OUT TAG PAIR [FRAMES]   (one process a ROM)
python gen_song_stop_check.py compare OUT TAG_ON TAG_OFF"""
import json
import sys
from array import array
from pathlib import Path

import numpy as np

import gen_1on1_edit_lines as G
import gen_song1_check as S1
import gen_songs_check as SC
import lowload

SPANS = ((0xD3A4, 96), (0xD182, 33), (0xD086, 8))
SIZE = sum(n for _, n in SPANS)
TABLES = 96                                                # where $D182 starts in a row


def keep_sound(e):
    import ctypes as C
    from emu import AUDIO_BATCH_CB
    buf = array("h")

    def batch(ptr, n):
        buf.frombytes(C.string_at(ptr, 4 * n))
        return n
    e._keep = AUDIO_BATCH_CB(batch)
    e.lib.retro_set_audio_sample_batch(e._keep)
    return buf


class Log:
    """Every frame run through e.run is written down."""
    def __init__(self, e, buf):
        self.e, self.buf, self.rows, self.meta, self.on = e, buf, bytearray(), [], True
        self.run0 = e.run
        e.run = self.run

    def run(self, n=1, **kw):
        for _ in range(n):
            self.run0(1, **kw)
            if self.on:
                for a, k in SPANS:
                    self.rows += bytes(self.e.b(a + i) for i in range(k))
                self.meta.append((len(self.buf), self.e.w(SC.PUCK), self.e.w(SC.PUCK + 0x14), self.e.w(SC.CLOCK), self.e.b(0xFFF7)))


def song_on(e, first):
    return any(not p & 0x80000000 and p >= first for p in S1.slots(e))


def play(rom, out, tag, frames, pair):
    r = G.Run(rom, out / f"boot_{tag}")
    e = r.e
    buf = keep_sound(e)
    log = Log(e, buf)
    marks = {}

    def case(name, f):
        a = len(log.meta)
        f()
        marks[name] = (a, len(log.meta))
        print(tag, name, marks[name], flush=True)
    r.st, r.jump = S1.streams(Path(rom).read_bytes())
    first = r.st[0x30]
    case("power_on", r.to_play)
    r.step(120)
    shared = out / f"base_{pair}.state"                    # one moment for both ROMs: the OFF ROM's, taken by `base`
    if tag == "base":
        shared.write_bytes(e.serialize())
        return
    base = shared.read_bytes()

    def wait_song(limit=6000):
        for f in range(limit):
            r.step(4, hold=["C"]) if f % 60 == 0 else r.step(1)
            if song_on(e, first):
                return True
        return False

    def menus(team):
        e.unserialize(base)
        e.setw(SC.HOMETEAM, team)
        e.setw(SC.CLOCK, 2)
        wait_song()
        for k in range(4):
            r.step(70 + 37 * k)
            r.step(4, hold=["START"])
            r.step(90)
            r.step(4, hold=["DOWN"])
            r.step(40)
            r.step(4, hold=["START"])
            r.step(200)

    def goal_in_song(team):
        e.unserialize(base)
        e.setw(SC.HOMETEAM, team)
        e.setw(SC.CLOCK, 2)
        wait_song()
        for k in range(3):
            r.step(200)
            SC.goal(r, [], "goal")
            for f in range(900):
                r.step(4, hold=["C"]) if f % 120 == 0 else r.step(1)

    def long():
        e.unserialize(base)
        e.setw(0xC328, 0)                                  # nobody on a pad: the computer plays itself
        e.setw(0xC32A, 0)
        for f in range(frames):
            r.step(4, hold=["C"]) if f % 240 == 0 else r.step(1)
    for team in (S1.BOSTON, S1.CHICAGO):
        for c in S1.CASES:
            case(f"{c}_{team}", lambda: S1.run_case(r, base, c, team, []))
        case(f"menus_{team}", lambda: menus(team))
        case(f"goal_in_song_{team}", lambda: goal_in_song(team))
    case("long", long)
    np.save(out / f"rows_{tag}.npy", np.frombuffer(bytes(log.rows), np.uint8).reshape(-1, SIZE))
    np.save(out / f"meta_{tag}.npy", np.array(log.meta, np.int64))
    np.save(out / f"sound_{tag}.npy", np.frombuffer(buf.tobytes(), np.int16))
    (out / f"marks_{tag}.json").write_text(json.dumps(dict(marks=marks, first=first)))


def load(out, tag):
    m = json.loads((out / f"marks_{tag}.json").read_text())
    return (*(np.load(out / f"{k}_{tag}.npy") for k in ("rows", "meta", "sound")), m["marks"], m["first"])


def slot_ptrs(rows):
    s = rows[:, 48:96].reshape(-1, 8, 6).astype(np.int64)
    return s[..., 0] << 24 | s[..., 1] << 16 | s[..., 2] << 8 | s[..., 3]


def ends(rows, first):
    """Frames at which a song's slot is given up or taken by another song's start."""
    p = slot_ptrs(rows)
    song = (p < 0x80000000) & (p >= first)
    gone = song[:-1] & ~song[1:]
    return sorted(set(np.nonzero(gone.any(1))[0] + 1)), song, p


def alone(rows, first):
    """After a song's end: channels on (flag bit 0) whose slot is free, the longest run of such frames in each."""
    e, song, p = ends(rows, first)
    ch = rows[:, :48].reshape(-1, 6, 8)
    on, owner = (ch[..., 6] & 1).astype(bool), 7 - (ch[..., 0] & 7)
    free = p >= 0x80000000
    orphan = on & np.take_along_axis(free, owner.astype(np.int64), 1)
    longest = run = 0
    for x in orphan.any(1):
        run = run + 1 if x else 0
        longest = max(longest, run)
    return len(e), int(orphan.any(1).sum()), longest


def level(x):
    n = len(x) // 2 // 4410
    return np.sqrt((x[:n * 8820].astype(float).reshape(n, 8820) ** 2).mean(1)) if n else np.zeros(0)


def compare(out, on, off):
    A, B = load(out, on), load(out, off)
    print("case: frames | play the same for | song ends | driver frames apart (volume table (on a sounding channel) / anything else) | stray bytes ON, OFF | samples apart, largest | loudest 0.1 s apart")
    for name, (a0, a1) in A[3].items():
        b0, b1 = B[3][name]
        n = min(a1 - a0, b1 - b0)
        ra, rb, ma, mb = A[0][a0:a0 + n], B[0][b0:b0 + n], A[1][a0:a0 + n], B[1][b0:b0 + n]
        part = np.nonzero((ma[:, 1:] != mb[:, 1:]).any(1))[0]
        k = int(part[0]) if len(part) else n
        d = ra[:k] != rb[:k]
        vol = d[:, TABLES + 5:TABLES + 12].any(1)
        keyed = 0                                          # of those, on a channel that is sounding (keyed on) in either ROM
        for f, c in zip(*np.nonzero(d[:, TABLES + 5:TABLES + 12])):
            keyed += any(s[4] == c and s[6] & 1 for r in (ra, rb) for s in r[f, :48].reshape(6, 8))
        cols = d.copy()
        cols[:, TABLES + 5:TABLES + 12] = False
        other = cols[:, :SIZE - 8].any(1)
        stray = [int((np.diff(r[:k, -8:].astype(int), axis=0) != 0).any(1).sum()) for r in (ra, rb)]
        base = [A[1][a0 - 1][0] if a0 else 0, B[1][b0 - 1][0] if b0 else 0]
        m = min(ma[k - 1, 0] - base[0], mb[k - 1, 0] - base[1])
        xa, xb = (x[2][s:s + m].astype(int) for x, s in ((A, base[0]), (B, base[1])))
        la, lb = level(xa), level(xb)
        apart = np.abs(xa - xb)
        w = np.abs(la - lb)
        print(f"{name}: {n} | {k} | {len(ends(ra[:k], A[4])[0])} | {int(vol.sum())} ({keyed} sounding) / {int(other.sum())} | {stray} | {int((apart > 0).sum())} of {m}, {int(apart.max()) if m else 0} | "
              f"{w.max() if len(w) else 0:.0f} (levels up to {lb.max() if len(lb) else 0:.0f})", "first apart", np.nonzero(vol | other)[0][:3].tolist(), flush=True)
    for t, X in ((on, A), (off, B)):
        print(t, "alone:", {name: alone(X[0][a:b], X[4]) for name, (a, b) in X[3].items()}, "(song ends, frames with a channel on and no slot, longest run)")


if __name__ == "__main__":
    lowload.gentle()
    if sys.argv[1] == "play":
        out = Path(sys.argv[3])
        out.mkdir(parents=True, exist_ok=True)
        play(sys.argv[2], out, sys.argv[4], int(sys.argv[6]) if len(sys.argv) > 6 else 20000, sys.argv[5])
    else:
        compare(Path(sys.argv[2]), *sys.argv[3:5])
