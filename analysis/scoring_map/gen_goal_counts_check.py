"""Giveaways and takeaways counted after a goal (2026-12-24, for NOSE4Web): computer games on a giveaways build, NHL '94,
NHL '95 / W18 or the SNES, and from each goal to the next drop every change of the puck carrier, the stoppage flags,
NOSE4Web's last carrier and cause, and the counts. Any build will do for the flags and the carrier (a build without
giveaways has no counts).

  play 94|95|snes ROM OUT.jsonl GAMES [FIRST]   cvc_record's games (NHL '95: gen95_aim_bobble_through_check's), nothing
                                                recorded; a game a line, resumed by game number
  report FILE ...                               the gap from the score to gmpen, how long the goal flag (sflags4 bit 0) and
                                                gmclock stay set, pickups and counts after a goal by the flags at the time
  show FILE GAME GOAL                           one goal's changes, frame by frame

A row of a goal's log: [frames after the score changed, gmpen, gmclock, goal flag (SNES: none, 0), horizontal screen,
faceoff, faceoff just dropped, PenCntDwn below 0, first PenBuf word, puck carrier, last carrier, cause, all counts,
PenBuf words in use]."""
import json
import sys
from collections import Counter
from pathlib import Path

import lowload

FLAGS = {"94": dict(gmode=0xC2EA, sf=0xC2EC, sf2=0xC2EE, sf3=0xC2F0, sf4=0xC2F4, buf=0xC3A4, cnt=0xC3E6, puckc=0xB7AA, lastc=0xE800,
                    give=0xE810, score=(0xC6DA, 0xCA3E), period=0xC466, clock=0xC468),
         "95": dict(gmode=0xBEF0, sf=0xBEF2, sf2=0xBEF4, sf3=0xBEF6, sf4=0xBEFA, buf=0xBFCE, cnt=0xC010, puckc=0xB3C2, lastc=0xEA00,
                    give=0xEA10, score=(0xC294, 0xC5FA), period=0xC020, clock=0xC022)}
COLS = ("f", "gmpen", "gmclock", "goalflag", "hor", "faceoff", "dropped", "cntneg", "buf0", "puckc", "lastc", "cause", "counts", "nbuf")
C = {k: i for i, k in enumerate(COLS)}


class After:
    """Called every frame (cvc_record's watch); goals: [{team, period, clock, frame, log}]."""
    def __init__(self, system):
        self.s, self.goals, self.score, self.open, self.all = system, [], None, None, []
        self.counts = None

    def state(self, e, m):
        if self.s == "snes":
            if m.sa1:
                raw = bytes(m.bw[0x5500:0x5500 + 0xD4])
            else:
                raw = bytes(e.ram[0xFD10:0xFD10 + 0xD4])
            u = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
            gm, sf = m.w(0x15D4), m.w(0x15D8)
            n = sum(1 for i in range(32) if m.w(0x15DE + 2 * i))
            return ((m.w(0x178E), m.w(0x1790)), m.w(0x1630), m.w(0x1632),
                    [int(gm & 4 > 0), int(m.w(0x15D6) > 0), 0, int(m.w(0x15DA) > 0), int(sf & 0x100 > 0), 0, m.w(0x1620) >> 15,
                     m.w(0x15DE), m.w(0x0AD9), u[0], u[1], sum(u[2:]), n])
        A = FLAGS[self.s]
        gm = e.b(A["gmode"])
        raw = e.ram[A["give"]:A["give"] + 0x80]
        return ((e.w(A["score"][0]), e.w(A["score"][1])), e.w(A["period"]), e.w(A["clock"]),
                [gm >> 2 & 1, gm & 1, e.b(A["sf4"]) & 1, e.b(A["sf"]) >> 7, e.b(A["sf2"]) & 1, e.b(A["sf3"]) >> 4 & 1,
                 e.w(A["cnt"]) >> 15, e.w(A["buf"]), e.w(A["puckc"]), e.w(A["lastc"]), e.w(A["lastc"] + 2), sum(raw),
                 sum(1 for i in range(32) if e.w(A["buf"] + 2 * i))])

    def __call__(self, e, frame, m=None):
        score, per, clk, st = self.state(e, m)
        n = st[C["counts"] - 1]
        if self.counts is not None and n != self.counts:
            self.all.append([frame, per, clk, n - self.counts, st[0], st[1], st[2]])
        self.counts = n
        if self.score is not None and score != self.score and sum(score) == sum(self.score) + 1:
            self.open = dict(team=int(score[1] != self.score[1]), period=per, clock=clk, frame=frame, log=[[-1, *self.before]])
            self.goals.append(self.open)
            self.last = None
        self.score, self.before = score, st
        if self.open:
            f = frame - self.open["frame"]
            if st != self.last:
                self.open["log"].append([f, *st])
                self.last = st
            faced = any(r[C["faceoff"]] for r in self.open["log"])
            if f > 3600 or (faced and not st[1] and not st[4]):     # the clock running again after the faceoff
                self.open = None


class Nothing:
    def write(self, _):
        pass


def play(system, rom, out, games, first):
    lowload.gentle()
    out = Path(out)
    done = {json.loads(x)["game"] for x in out.read_text().splitlines()} if out.exists() else set()
    folder = out.parent / "setup" / out.stem
    folder.mkdir(parents=True, exist_ok=True)
    for n in range(first, first + games):
        if n in done:
            continue
        w = After(system)
        if system == "95":
            import gen95_aim_bobble_through_check as N
            frames = N.game(rom, n, w)["frames"]
        else:
            import cvc_record
            r = (cvc_record.record_genesis if system == "94" else cvc_record.record_snes)(rom, n, folder, Nothing(), Nothing(), w)
            if not r:
                print(json.dumps({"game": n, "error": "never reached play"}), flush=True)
                continue
            frames = r[1]
        with out.open("a") as fh:
            fh.write(json.dumps(dict(game=n, rom=Path(rom).name, frames=frames, goals=w.goals, counts=w.all)) + "\n")
        print(json.dumps(dict(game=n, frames=frames, goals=len(w.goals), counts=sum(c[3] for c in w.all))), flush=True)
        lowload.breathe()


def pieces(g):
    """The goal's log as (frame, row before, row)."""
    return list(zip(g["log"], g["log"][1:]))


def report(files):
    by_rom = {}
    for f in files:
        for x in Path(f).read_text().splitlines():
            r = json.loads(x)
            by_rom.setdefault(r["rom"], []).append(r)
    for rom, rows in by_rom.items():
        rows.sort(key=lambda r: r["game"])
        goals = [(r["game"], i, g) for r in rows for i, g in enumerate(r["goals"])]
        total = sum(c[3] for r in rows for c in r["counts"])
        print(f"== {rom}: {len(rows)} games, {len(goals)} goals, {total} counts")
        gap, clkgap, end, picks, cnt, back = Counter(), Counter(), Counter(), Counter(), Counter(), Counter()
        notes = []
        for n, i, g in goals:
            log = [r for r in g["log"] if r[0] >= 0]
            first = next((r[0] for r in log if r[C["gmpen"]]), None)
            gap[first] += 1
            clkgap[next((r[0] for r in log if r[C["gmclock"]]), None)] += 1
            fo = next((r[0] for r in log if r[C["faceoff"]]), None)
            off = next((r[0] for r in log if first is not None and r[0] > first and not r[C["gmpen"]]), None)
            end["gmpen on until the faceoff" if off is None or (fo is not None and off >= fo) else "gmpen off before the faceoff"] += 1
            flag_off = next((r[0] for r in log if r[0] > 1 and not r[C["goalflag"]]), None)
            back["goal flag clears " + ("never seen" if flag_off is None else "at the faceoff" if fo is not None and abs(flag_off - fo) <= 2
                                        else "before the faceoff" if fo is None or flag_off < fo else "after it")] += 1
            for a, b in pieces(g):
                key = f"gmpen {b[C['gmpen']]}, gmclock {b[C['gmclock']]}, goal flag {b[C['goalflag']]}"
                if b[C["faceoff"]] or b[C["dropped"]] or (fo is not None and b[0] >= fo):
                    continue
                if b[C["puckc"]] != a[C["puckc"]] and b[C["puckc"]] < 0x8000:
                    picks[key] += 1
                if b[C["counts"]] != a[C["counts"]]:
                    cnt[key] += b[C["counts"]] - a[C["counts"]]
                    notes.append((n, i, g["period"] + 1, f"{g['clock'] // 60}:{g['clock'] % 60:02d}", b[0], key))
        print("   frames from the score to gmpen:", dict(gap), "| to gmclock:", dict(clkgap))
        print("  ", dict(end), "|", dict(back))
        print("   pickups after a goal, before the faceoff:", dict(picks))
        print("   counts after a goal, before the faceoff:", dict(cnt))
        for x in notes[:30]:
            print("     game {} goal {} P{} {} left, +{} frames: {}".format(*x))


def show(f, game, goal):
    r = next(r for r in map(json.loads, Path(f).read_text().splitlines()) if r["game"] == game)
    g = r["goals"][goal]
    print({k: g[k] for k in ("team", "period", "clock", "frame")})
    print(*COLS)
    for row in g["log"][:80]:
        print(*(f"{v:04X}" if k in ("buf0", "puckc", "lastc", "cause") else v for k, v in zip(COLS, row)))


if __name__ == "__main__":
    if sys.argv[1] == "play":
        play(sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5]), int(sys.argv[6]) if len(sys.argv) > 6 else 0)
    elif sys.argv[1] == "show":
        show(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]))
    else:
        report(sys.argv[2:])
