"""The online bot's notes after a game (2026-12-19, the user liked the trial of 2026-12-18): bot_net.py records the game
its host plays, as the helper does (GameNotes), and when it is over a second process at low priority converts the
recording and makes a few short chat lines. Rules only, no language model.

The host is a small machine (1 GB): a recording read into memory takes up to 1.2 GB, so it is kept unpacked in one file
(Both), written over by the next game's, and mapped (Mapped); the match itself stays in memory and is not written.

`xg` in chat: the same process counts the recording so far and only the expected goals are said (GameNotes.ask_xg).

What the lines rest on, in the recorded games between two people (net_notes_base.json, made by `base`): how usual a
number is (the furthest from the usual are said first), and that low-chance shots are worth passing up: shots under 0.15 xG
went in 3% of the time on the Genesis and 5% on the SNES, one-timers 36% and 22%, SNES dekes 30%.

python net_notes.py notes CAPTURE ROM SIDE WORK     (the lines for side SIDE, the person's: what bot_net.py runs)
python net_notes.py xg CAPTURE ROM SIDE WORK        (the expected goals so far, of a recording still being written)
python net_notes.py base MATCHES ...                (net_notes_base.json from folders of match files with season.js)
python net_notes.py try MATCH.js SIDE               (the lines for a converted match)"""
import json
import mmap
import os
import subprocess
import sys
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tools"))
from net_talk import ADDING, LIMIT, NO_GAME, STILL, TOO_SOON  # noqa: E402

BASE = HERE / "net_notes_base.json"
LOW, LOST_MS = 0.15, 5000                               # a low-chance shot's xG; a goal within 5 s (real) of a lost puck
KEYS = ("ot", "aot", "low", "lost", "passing")


def result_line(mine, theirs):
    how = "You won" if mine > theirs else "You lost" if mine < theirs else "We tied"
    return f"{how} {max(mine, theirs)}-{min(mine, theirs)}. {'Good game!' if abs(mine - theirs) < 7 else 'Thanks for playing!'}"


# ------------------------------------------------------------------------------------------------ the rules
def facts(m, me):
    shots = [[s for s in m["shotList"] if s["team"] == t and s["kind"] in ("shot", "one-timer")] for t in (me, 1 - me)]
    xg = [sum(s.get("xg") or 0 for s in L) for L in shots]
    goal = lambda L: sum(s["result"] == "goal" for s in L)
    ot = [[s for s in L if s["kind"] == "one-timer"] for L in shots]
    low = [s for s in shots[0] if (s.get("xg") or 0) < LOW and s.get("move") != "EA Special"]   # (that one is for its rebound)
    against = [g for g in m["goals"] if g["team"] != me]
    t = m["t"]
    lost = sum(any(x["from"] == me and x["f"] <= g["f"] and t[g["f"]] - t[x["f"]] <= LOST_MS for x in m["turnovers"])
               for g in against)
    passes = [p for p in m["passes"] if p["team"] == me and p.get("human")]
    done = sum(p["result"] == "completed" for p in passes)
    missed = max((s for s in shots[0] if s["result"] != "goal"), key=lambda s: s.get("xg") or 0, default=None)
    # the season page's and the viewer's expected goals, for the line: every unblocked shot the model played out (the
    # rules keep their own sum of shots and one-timers, as their numbers from people's games were made)
    shown = [sum(s["xg"] for s in m["shotList"] if s["team"] == t and "xg" in s and s["result"] != "blocked") for t in (me, 1 - me)]
    return {"xg": xg[0], "axg": xg[1], "xg_shown": shown[0], "axg_shown": shown[1], "ot": len(ot[0]), "otg": goal(ot[0]), "aot": len(ot[1]), "aotg": goal(ot[1]),
            "low": len(low), "lowg": goal(low), "lost": lost, "ga": len(against), "passes": len(passes),
            "passing": done / len(passes) if passes else 0, "missed": missed}


def xg_line(f):
    return f"Expected goals: you {f.get('xg_shown', f['xg']):.1f}, me {f.get('axg_shown', f['axg']):.1f}."


def notes(m, me, base=None):
    """The lines about side me's game, without the result (bot_net.py says it at the horn)."""
    f, usual = facts(m, me), (base or json.loads(BASE.read_text(encoding="utf-8")))[m.get("system", "genesis")]
    many = lambda n, w: f"{n} {w}" + ("" if n == 1 else "s")

    def rank(k):                                        # 0 to 1: how much of people's games had less
        L = usual[k]
        return (sum(x < f[k] for x in L) + .5 * sum(x == f[k] for x in L)) / len(L)
    out = []
    if f["ot"] >= 3:
        out.append((abs(rank("ot") - .5) + .1 * f["otg"], [f"Your one-timers: {many(f['otg'], 'goal')} on {many(f['ot'], 'shot')}."]))
    if f["low"] >= 5 and f["lowg"] <= 1:
        better = "Get closer, or try a deke." if m.get("system") == "snes" else "Get closer, or pass for a one-timer."
        out.append((rank("low") - .35, [f"You: {many(f['lowg'], 'goal') if f['lowg'] else 'no goals'} on {f['low']} low-chance shots.", better]))
    if f["aot"] >= 3 and f["aotg"] >= 2:
        out.append((rank("aot") - .5 + .12 * f["aotg"], [f"{f['aotg']} of my {many(f['ga'], 'goal')} were one-timers."]))
    if f["lost"] >= 2:
        out.append((rank("lost") - .5 + .1 * f["lost"], [f"{f['lost']} of my goals followed pucks you lost."]))
    if f["passes"] >= 20 and abs(rank("passing") - .5) > .3:
        out.append((abs(rank("passing") - .5), [f"Your passing: {100 * f['passing']:.0f}%. Usual: {100 * usual['passing'][len(usual['passing']) // 2]:.0f}%."]))
    out.sort(key=lambda x: -x[0])
    lines = [xg_line(f)]
    for _, more in out[:3]:
        lines += more
    s = f["missed"]
    if s and (s.get("xg") or 0) >= .6:
        try:
            who = m["rosters"][me][s["idx"]]["name"].split()[-1]
            line = f"Best miss: {who}, a {100 * s['xg']:.0f}% chance."
            lines.append(line if len(line) <= LIMIT else f"Your best miss: a {100 * s['xg']:.0f}% chance.")
        except (IndexError, KeyError, TypeError):
            pass
    return [x[:LIMIT] for x in lines]


# ------------------------------------------------------------------------------------------------ the converter's process
def convert(capture, rom, work, flat_there=False):
    """The recording's match, without loading the recording into memory."""
    Path(work).mkdir(parents=True, exist_ok=True)
    os.environ["NHL94_HOME"] = str(work)
    import export_match as X
    import systems

    class Mapped(X.Capture):
        def __init__(self, folder, system):
            keep, X.read_gzip = X.read_gzip, lambda path: self.mapped(path)
            try:
                super().__init__(folder, system)
            finally:
                X.read_gzip = keep

        def mapped(self, path):
            flat = Path(work) / Path(path).name.replace(".gz", "")
            if not flat_there:                          # (by hand; the bot keeps it unpacked as it records: Both)
                unzip = zlib.decompressobj(31)          # not gzip.open: that drops the last piece of an unfinished file
                with open(path, "rb") as src, open(flat, "wb") as dst:
                    for part in iter(lambda: src.read(1 << 17), b""):
                        dst.write(unzip.decompress(part))
            if not flat.stat().st_size:
                return b""
            with open(flat, "rb") as fh:
                return mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ)

    system = systems.of_capture(Path(capture))
    cap = Mapped(Path(capture), system)
    m = json.loads(json.dumps(system.read_match(cap, Path(rom), "game", None, None), separators=(",", ":")))
    X.analyse(m, system, cap, Path(rom))
    return m


# ------------------------------------------------------------------------------------------------ in the bot's process
class Both:
    """A recording's file written as the helper does and, beside it, unpacked in the work folder: so the expected goals
    during a game and the notes after it have nothing to unpack (0.6 GB for a whole game; written as it comes, about 0.4 MB
    a second). A new game's file takes the name; a converter still reading the last one keeps that."""

    def __init__(self, packed, flat):
        self.packed, part = packed, flat.with_suffix(".new")
        self.flat = open(part, "wb", buffering=1 << 18)
        if sys.platform != "win32":                     # (Windows: not while it is open; nothing hosts there but tests)
            os.replace(part, flat)

    def write(self, data):
        self.flat.write(data)
        return self.packed.write(data)

    def flush(self, *how):
        self.flat.flush()
        return self.packed.flush(*how)

    def close(self):
        self.flat.close()
        return self.packed.close()


class GameNotes:
    """Records the host's game, frame by frame, and has the notes made when it ends. Nothing here may stop the bot: any
    error turns the notes off."""

    def __init__(self, system, emu, rom, work):
        self.off, self.rec, self.after_final, self.job, self.sides = None, None, False, None, set()
        self.side, self.last = None, None               # the person's side; the last game's recording
        self.work = Path(work)
        try:
            os.environ["NHL94_HOME"] = str(self.work)
            self.work.mkdir(parents=True, exist_ok=True)
            import nhl94_helper
            import systems
            self.H, self.module = nhl94_helper, systems.get(system)
            nhl94_helper.ROOT = self.work               # (the tools may have been imported before NHL94_HOME was set)
            self.rom, self.fp = Path(rom), emu.rom_fingerprint()
        except Exception as e:  # noqa: BLE001
            self.fail(e)

    def fail(self, e):
        self.off, self.rec = f"{type(e).__name__}: {e}", None
        print(f"notes: off ({self.off})", flush=True)

    def spoil(self):
        """A moment was loaded (practice): the recording is no whole game any more."""
        self.sides |= {0, 1}

    def frame(self, emu, person_side):
        """One new frame; person_side: 0 Home, 1 Away, None when nobody holds the other controller. Returns None, or
        {"result": line, "ready": whether notes will follow} once, at the end of a game, or {"started": True}."""
        if self.off:
            return None
        try:
            view = self.module.View(emu)
            if self.rec is None:
                if self.after_final:                    # the finished game still on the screen
                    if view.in_menus or (view.live and view.period == 0 and view.clock > 0 and tuple(view.score) == (0, 0)):
                        self.after_final = False
                    return None
                if not view.live:
                    return None
                self.sides = set()
                self.rec = self.H.Recording(emu, view, self.rom, self.fp)
                # (from here, before its first sample)
                self.flat = sys.platform != "win32"
                if self.flat:
                    for name in ("fast", "full"):
                        setattr(self.rec, name, Both(getattr(self.rec, name), self.work / f"{name}.bin"))
                self.began = view.period == 0 and tuple(view.score) == (0, 0)
                print(f"notes: recording {self.rec.name}", flush=True)
                return {"started": True}
            self.rec.emu = emu                          # found again after a reset
            if person_side is not None:
                self.side = person_side
            if view.live:
                self.sides.add(person_side)
            why = self.rec.step(view)
            if not why:
                return None
            rec, self.rec = self.rec, None
            rec.close()
            self.last = rec.folder
            self.after_final = why == "final"
            print(f"notes: the game ended ({why}), {tuple(rec.view.score)}", flush=True)
            if why != "final" or person_side is None:
                return None
            score = rec.view.score
            # a game seen from its start, the person on one side all of it (a moment without them aside)
            whole = self.began and self.sides - {None} == {person_side}
            if whole:
                self.start("notes", rec.folder, person_side)
            return {"result": result_line(score[person_side], score[1 - person_side]), "ready": whole}
        except ConnectionError:
            raise
        except Exception as e:  # noqa: BLE001
            self.fail(e)
            return None

    def ask_xg(self):
        """The person asks for the expected goals: the line to answer with at once; the numbers come by lines()."""
        folder = self.rec.folder if self.rec else self.last
        if self.off or folder is None or self.side is None:
            return NO_GAME
        if self.job is not None:
            return STILL
        if self.rec and self.flat:
            self.rec.fast.flat.flush()
            self.rec.full.flat.flush()
        self.start("xg", folder, self.side)
        return ADDING

    def start(self, kind, folder, side):
        if self.job is not None:                        # an xg asked for as the game ended: the notes have it
            self.job.kill()
            self.job.wait()
            self.out.close()
        self.kind = kind
        self.out = open(self.work / "notes.txt", "w+", encoding="utf-8")
        quiet = {"preexec_fn": lambda: os.nice(19)} if sys.platform != "win32" else {"creationflags": 0x40}
        self.job = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), kind, str(folder), str(self.rom),
                                     str(side), str(self.work), *(["flat"] if self.flat else [])],
                                    stdout=self.out, stderr=subprocess.STDOUT, **quiet)
        self.since = time.monotonic()

    def lines(self):
        """(kind, lines) once, when the notes or the expected goals are ready."""
        if self.job is None or self.job.poll() is None:
            if self.job is not None and time.monotonic() - self.since > 180:
                self.job.kill()
            return None
        code, self.job = self.job.returncode, None
        self.out.seek(0)
        text = self.out.read()
        self.out.close()
        got = [x[5:] for x in text.splitlines() if x.startswith("SAY: ")]
        print(f"notes: {self.kind}, {len(got)} lines in {time.monotonic() - self.since:.0f} s (exit {code})"
              + ("" if got else ": " + text[-600:]), flush=True)
        return self.kind, got or ([TOO_SOON] if self.kind == "xg" else [])

    def stop(self):
        if self.job is not None and self.job.poll() is None:
            self.job.kill()
            self.job.wait()
        if self.rec is not None:
            try:
                self.rec.close()
            except Exception:  # noqa: BLE001
                pass


# ------------------------------------------------------------------------------------------------ by hand
def load(path):
    t = Path(path).read_text(encoding="utf-8")
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


def make_base(folders):
    out, shots = {}, {}
    for folder in map(Path, folders):
        for g in load(folder / "season.js")["games"]:
            if g.get("bot") or g.get("humans") != [True, True] or not g.get("finished") or not g.get("fromStart"):
                continue
            m = load(folder / f"{g['name']}.js")
            lists = out.setdefault(g["system"], {k: [] for k in KEYS})
            for side in (0, 1):
                f = facts(m, side)
                for k in KEYS:
                    lists[k].append(round(f[k], 3))
            for s in m["shotList"]:
                if s["kind"] in ("shot", "one-timer"):
                    low = (s.get("xg") or 0) < LOW and s.get("move") != "EA Special"
                    for kind in {s["kind"], "low" if low else "better", s.get("move") or s["kind"]}:
                        a = shots.setdefault((g["system"], kind), [0, 0])
                        a[0] += 1
                        a[1] += s["result"] == "goal"
    for lists in out.values():
        for k in KEYS:
            lists[k].sort()
    BASE.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print({k: len(v["ot"]) // 2 for k, v in out.items()}, "games")
    for k, (n, goals) in sorted(shots.items()):
        print(k, f"{goals} of {n}: {100 * goals / n:.0f}%")


if __name__ == "__main__":
    if sys.argv[1] == "base":
        make_base(sys.argv[2:])
    elif sys.argv[1] == "try":
        print(*notes(load(sys.argv[2]), int(sys.argv[3])), sep="\n")
    else:
        capture, rom, side, work = sys.argv[2:6]
        m = convert(capture, rom, work, sys.argv[6:] == ["flat"])
        for line in notes(m, int(side)) if sys.argv[1] == "notes" else [xg_line(facts(m, int(side)))]:
            print("SAY: " + line, flush=True)
