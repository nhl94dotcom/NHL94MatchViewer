"""People's SNES goals for the ROM bot to follow frame by frame (snes_play_frames.json, as snes_bot.py's NNPLAY does, in whole numbers): 2026-12-25.

rows(): per goal its samples up to the press of A, scaled so that 8 is one step of NNPLAY's scale (out and across x 0.8, speeds x 16, the goalie x 2,
the puck beside him x 1), with the d-pad held (across, in; mirrored so that every shooter is a left-hander), and the presses from A on.
Library: them as the ROM keeps them, and the search as it does it: a share of the goals each decision (brain.py's nn_find)."""
import json
import math
import os
from pathlib import Path

import numpy as np

SCALE = (0.8, 0.8, 16, 16, 2, 1)
_ROWS = {}
FILES = ("snes_play_frames.json",) + (("snes_play_frames_person.json",) if os.environ.get("NHL94_SNES_PERSON_GOALS") else ())     # with it: the goals past a person's goalie too, numbered after the rest


def rows(files=None):
    files = files or FILES
    if files not in _ROWS:
        _ROWS[files] = out = []
        clip = lambda v: max(-127, min(127, round(v)))
        G = [g for f in files for g in json.loads(Path(__file__).with_name(f).read_text())]
        for g in G:
            fr = g["fr"]
            a = next((i for i in range(1, len(fr)) if fr[i][8] and not fr[i - 1][8]), None)
            if a is not None:
                out.append(dict(fr=[tuple(clip(v * k) for v, k in zip(r, SCALE)) + (r[6], r[7]) for r in fr[:a + 1]],
                                  press=[tuple(r[6:9]) for r in fr[a:]] + [tuple(q) for q in g["post"]]))
    return _ROWS[files]

# ---- the search as the ROM does it (romhacks/rombot94s/find.asm)

def quarter(d):
    return d * d + 2 >> 2


LIMIT = dict(start=quarter(16) + 1, drop=quarter(26) + 1, fire=quarter(18) + 1)
STICK, AHEAD = 5, 3
OWN = [max(0, math.floor((math.sqrt(4 * q) - STICK) ** 2 / 4)) if 4 * q > STICK * STICK else 0 for q in range(LIMIT["drop"])]     # what another frame must be under
REACH = [next(r for r in range(40) if quarter(r) >= q) for q in range(LIMIT["drop"] + 1)]     # how far apart in one measure it can still be


class Library:
    """The goals kept, a row a frame: AT columns out 0-127, the rest + 128; PAD the way the pad is held (0 up, on round to the right, 8 none), 128 on a
    goal's last frame (A goes down), whose SEQ is where its presses start; NEXT the row of the goal's next frame. The rows lie as they are searched:
    a share of the goals each decision (list 0 on), by distance out, then every goal's last frame (the last list), then the frames never searched."""

    def __init__(self, keep=None, slices=6, step=1, files=None):
        G, self.slices = rows(files), slices
        self.keep = keep = list(range(len(G))) if keep is None else keep
        frames, lists, press, seq = {}, [[] for _ in range(slices + 2)], [], {}
        way = lambda a, b: {(0, 1): 0, (1, 1): 1, (1, 0): 2, (1, -1): 3, (0, -1): 4, (-1, -1): 5, (-1, 0): 6, (-1, 1): 7}.get((a, b), 8)
        for n, k in enumerate(keep):
            fr = G[k]["fr"]
            for i, r in enumerate(fr):
                last = i == len(fr) - 1
                q = ([max(0, r[0])] + [v + 128 for v in r[1:6]], way(r[6], r[7]) | 128 * last, k)
                frames[n, i] = q
                lists[slices + 1 if not 0 <= r[0] < 127 or not last and i % step else slices if last else n % slices].append((q[0][0], n, i))
            p = [way(a, b) | 64 * bool(c) for a, b, c in G[k]["press"]]
            seq[n] = len(press)
            press += p[:-1] + [p[-1] | 128]
        order = []
        self.first = []
        for m, v in enumerate(lists):
            v.sort()
            if m <= slices:
                self.first.append([len(order) + sum(q[0] < o for q in v) for o in range(129)])
            order += [q[1:] for q in v] + [None] * (m <= slices)
        row = {q: j for j, q in enumerate(order) if q}
        self.at = np.array([frames[q][0] if q else [255] * 6 for q in order], np.int32)
        self.pad = [frames[q][1] if q else 0 for q in order]
        self.goal = [frames[q][2] if q else -1 for q in order]
        self.next = [row.get((q[0], q[1] + 1), 0) if q else 0 for q in order]
        self.lasts = self.first[slices][0]           # the last list's first row: SEQ is counted from there
        self.seqs = [seq[order[j][0]] for j in range(self.lasts, len(order)) if order[j] and self.pad[j] & 128]
        self.press, self.cost = press, 0

    def seq(self, p):
        return self.seqs[p - self.lasts]

    def find(self, q, on, now):
        """(the row to follow, or -1, its sum); q as AT's columns, on the row followed last or -1, now which list."""
        lim, best, got = LIMIT["drop"] if on >= 0 else LIMIT["start"], -1, 0
        q = np.array(q, np.int32)
        total = lambda rows_: np.minimum(255, sum(np.minimum(255, SQ[np.minimum(63, np.abs(rows_[:, c] - q[c]))]) for c in range(6)))
        if on >= 0:
            own, p = LIMIT["drop"], on
            for _ in range(AHEAD):
                p = self.next[p]
                v = int(total(self.at[p:p + 1])[0])
                if v < own and not (self.pad[p] & 128 and v >= LIMIT["fire"]):
                    own, best, got = v, p, v
                if self.pad[p] & 128:
                    break
            if best >= 0:
                lim = OWN[own]
        for n in (now, self.slices):
            if n == self.slices:
                lim = min(lim, LIMIT["fire"])
            if not lim:
                break
            r = REACH[lim]
            a, b = self.first[n][max(0, int(q[0]) - r)], self.first[n][min(128, int(q[0]) + r)]
            self.cost += b - a
            if a < b:
                v = total(self.at[a:b])
                j = int(np.argmin(v))
                if v[j] < lim:
                    lim = got = int(v[j])
                    best = a + j
        return best, got

    def banks(self):
        """The files find.asm takes in, and its numbers."""
        words = lambda v: b"".join(int(x).to_bytes(2, "little") for x in v)
        files = {f"col{c}": bytes(int(x) for x in self.at[:, c]) for c in range(6)}
        files.update(pads=bytes(self.pad), next=words(self.next), seq=words(self.seqs), presses=bytes(self.press), squares=bytes(min(255, int(x)) for x in SQ[:27]),
                     own=bytes(OWN), reach=bytes(REACH), first=words(x for f in self.first for x in f))
        return files, dict(SLICES=self.slices, LASTS=self.lasts, START=LIMIT["start"], DROP=LIMIT["drop"], FIRE=LIMIT["fire"], AHEAD=AHEAD)


SQ = np.array([quarter(d) for d in range(64)], np.int32)
KEEP = Path(__file__).parent / "romhacks" / "rombot94s" / "goals_kept.json"
_LIBRARY = None


def library():
    """The one in the ROM: {"keep": the goals' numbers in snes_play_frames.json, "slices", "step"}."""
    global _LIBRARY
    if _LIBRARY is None:
        _LIBRARY = Library(**json.loads(Path(os.environ.get("NHL94_SNES_LIBRARY") or KEEP).read_text()))
    return _LIBRARY


# ---- the Genesis ROM bot's (romhacks/rombot94/goals_kept.json, people's goals in gen_play_frames.json): the same search, its measures in the order that drops a row soonest

GEN_KEEP = Path(__file__).parent / "romhacks" / "rombot94" / "goals_kept.json"
GEN_ORDER = (1, 3, 2, 5, 4, 0)
GEN_HEAD = ("rows", "next", "first", "seq", "presses", "squares", "own", "reach")
_GENESIS = None


def genesis():
    global _GENESIS
    if _GENESIS is None:
        _GENESIS = Library(**json.loads(GEN_KEEP.read_text()), files=("gen_play_frames.json",))
        assert len(_GENESIS.at) < 4096 and len(_GENESIS.press) < 0x8000      # a row's place and the presses' in signed words
    return _GENESIS


_ROOM = None


def genesis_rows():
    """The Library's rows by their place in the ROM (-1 a gap), and the places by row. First the rows that are searched and the goals' last frames, as in the Library;
    then as many again, each the frame before the one that far up, so only the first half needs a table of next rows. Frames no search can come to are left out."""
    global _ROOM
    if _ROOM is None:
        L = genesis()
        half = L.lasts + len(L.seqs)
        real = [p for p in range(half) if L.goal[p] >= 0]
        assert all(L.pad[p] & 128 for p in range(L.lasts, half))
        there = [p if L.goal[p] >= 0 else -1 for p in range(half)] + [-1] * half
        for p in real:
            q = L.next[p]
            if not L.pad[p] & 128 and q >= half:     # a frame kept but not searched: the next one after it is
                assert L.next[q] < half and not L.pad[q] & 128 and there[half + L.next[q]] in (-1, q)
                there[half + L.next[q]] = q
        _ROOM = there, {p: j for j, p in enumerate(there) if p >= 0}
    return _ROOM


def genesis_piece():
    """The goals as the Genesis ROM holds them (one piece, at any even address): eight longs, where each part starts from the piece's own start, then the parts.
    A row, 7 bytes: its measures in GEN_ORDER, the pad (genesis_rows: which are there). The squares by the difference -255 to 255: their long is the middle one's."""
    L, (there, place) = genesis(), genesis_rows()
    words = lambda v: b"".join(int(x).to_bytes(2, "big") for x in v)
    parts = dict(rows=b"".join(bytes([int(L.at[j][c]) for c in GEN_ORDER] + [L.pad[j]]) if j >= 0 else b"\xff" * 7 for j in there),
                 next=words(place[L.next[j]] if j >= 0 else 0 for j in there[:L.lasts]), first=words(x for f in L.first for x in f),
                 seq=words(L.seqs), presses=bytes(L.press), squares=bytes(min(255, quarter(d)) for d in range(-255, 256)), own=bytes(OWN), reach=bytes(REACH))
    head, body = b"", b""
    for n in GEN_HEAD:
        body += b"\0" * (len(body) % 2)
        head += (4 * len(GEN_HEAD) + len(body) + 255 * (n == "squares")).to_bytes(4, "big")
        body += parts[n]
    b = head + body
    return b + b"\0" * (len(b) % 2), dict(LASTS=L.lasts, HALF=len(there) // 2, SLICES=L.slices, START=LIMIT["start"], DROP=LIMIT["drop"], FIRE=LIMIT["fire"], AHEAD=AHEAD)


def genesis_asm():
    """The same as a source file, goals94.asm (made at each build, not kept)."""
    b, names = genesis_piece()
    return "".join(f"BR_{k}\tequ\t{v}\n" for k, v in names.items()) + "\teven\nRomBotGoals\n" + "".join(
        "\tdc.b\t" + ",".join(map(str, b[i:i + 16])) + "\n" for i in range(0, len(b), 16)) + "\teven\nRomBotGoalsEnd\n"
