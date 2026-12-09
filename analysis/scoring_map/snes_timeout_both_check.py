"""NOSE4Web's SNES "Timeouts rest both teams" (timeoutBothTeams, 2026-12-08), played: base ROM against build, the same presses.

From the same live moment on both ROMs (and a moment with a penalty running): every player's energy (tmpde) set low and
different, one bench player per team made injured for the game (tmpdst $FFFC) and one out ($FFFD); then a timeout called
from the pause menu by pad 1 on Home, or moved to Away (START, DOWN to item 5, B), at a whistle. Read: tmpde and tmpdst of all 52, tmtimeouts,
the pause list after (pmenucount $10 = no Timeout item), each side pausing again at the next whistle (the item gone for the caller, still there for the other), the game played on 1,800
frames (clock and box times running). Base against build: work RAM (and BW-RAM on SA-1) and video memory compared at each
step, every difference listed.

python snes_timeout_both_check.py base BASE WORK; ... build BUILD WORK (the base's moments loaded); ... compare WORK
(one ROM a process: two Snes9x cores in one process share their state). The timeout list is offered only with the clock stopped,
so each case plays on to the next whistle first; "Away calls" is pad 1 moved to the Away team (only a pad with a skater can pause)."""
import json
import sys
from pathlib import Path

SM = Path(__file__).resolve().parent
sys.path.insert(0, str(SM))
import ctypes as C  # noqa: E402
import lowload  # noqa: E402

TMPDE, TMPDST, TMTIMEOUTS, SFLAGS, PSITEM, PMENUCOUNT, PMENULIST, SFPJ, CLOCK, CLOCKSTOP = 0x17EA, 0x1852, 0x17E2, 0x15D8, 0x0D15, 0x1EB9, 0x1EB7, 0x0AC6, 0x1632, 0x15D6
CONT1TEAM = 0x1C84


class R:
    def __init__(self, rom, boot):
        import ctypes as C
        sys.argv = ["x", "games", "lines-off", "idle-pad"]
        if boot:
            import snes_goalie_cross_check as GC
            self.e, self.m, _ = GC.started(rom, 3)
        else:
            import menu_shots as M
            import snes_60fps_cvc as CV
            self.e = M.emulator(rom)
            self.m = CV.Mem(self.e, rom)
            self.e.run(60)
        self.sa1 = self.m.sa1
        L = self.e.lib
        self.vram = (C.c_ubyte * L.retro_get_memory_size(3)).from_address(L.retro_get_memory_data(3))

    def w(self, a):
        return self.m.w(a)

    def setw(self, a, v):
        self.m.setw(a, v)

    def run(self, n=1, p1=(), p2=()):
        e = self.e
        e.held = {e.PAD[b] for b in p1}
        e.held2 = {e.PAD[b] for b in p2}
        for _ in range(n):
            e.lib.retro_run()
        e.held, e.held2 = set(), set()

    def press(self, b, wait, pad):
        self.run(4, *(([b], ()) if pad == 1 else ((), [b])))
        self.run(wait)

    def paused(self):
        return bool(self.w(SFLAGS) & 1)

    def snap(self):
        out = bytes(self.e.ram[:0x20000])
        if self.sa1:
            out += bytes(self.m.bw)
        return out, bytes(self.vram)

    def team(self):
        return dict(tmpde=[self.w(TMPDE + 2 * i) for i in range(52)], tmpdst=[self.w(TMPDST + 2 * i) for i in range(52)],
                    timeouts=[self.w(TMTIMEOUTS), self.w(TMTIMEOUTS + 2)])


def prepare(r):
    """Energies low and all different; an injured and an out player on each bench (a bench player: tmpdst $FFFE)."""
    for i in range(52):
        r.setw(TMPDE + 2 * i, 0x0300 + 16 * i)
    for side in (0, 26):
        bench = [i for i in range(side, side + 26) if r.w(TMPDST + 2 * i) == 0xFFFE]
        r.setw(TMPDST + 2 * bench[-1], 0xFFFC)
        r.setw(TMPDST + 2 * bench[-2], 0xFFFD)


def timeout(r, pad, log):
    """START, DOWN to item 5, B, the box and its wait; then back to play."""
    r.press("START", 90, pad)
    st = dict(paused=r.paused(), sfpj=r.w(SFPJ), pmenucount=r.w(PMENUCOUNT), pmenulist=r.w(PMENULIST))
    for _ in range(5):
        r.press("DOWN", 16, pad)
    st["psitem"] = r.w(PSITEM)
    st["before"] = r.team()
    snaps = {"menu": r.snap()}
    r.run(4, *((["B"], ()) if pad == 1 else ((), ["B"])))
    r.run(60)
    snaps["box"] = r.snap()
    r.run(200)
    snaps["after"] = r.snap()
    st["after"] = r.team()
    st["pmenucount_after"] = r.w(PMENUCOUNT)
    st["paused_after"] = r.paused()
    for _ in range(6):
        if not r.paused():
            break
        r.press("START", 90, pad)
    st["resumed"] = not r.paused()
    log.append(st)
    return snaps


def again(r, pad):
    """The same pad pauses again: the list it gets (count $10 = no Timeout item)."""
    for f in range(30000):                                 # at a whistle: the only time the item can show
        r.run(1)
        if r.w(CLOCKSTOP) != 0 and not r.paused():
            break
    r.run(20)
    r.press("START", 90, pad)
    out = dict(paused=r.paused(), clockstop=r.w(CLOCKSTOP), pmenucount=r.w(PMENUCOUNT), pmenulist=r.w(PMENULIST), timeouts=[r.w(TMTIMEOUTS), r.w(TMTIMEOUTS + 2)])
    for _ in range(6):
        if not r.paused():
            break
        r.press("START", 90, pad)
    return out


def play_on(r, frames=1800):
    c0, box0 = r.w(CLOCK), [r.w(TMPDST + 2 * i) for i in range(52)]
    stops = 0
    for f in range(frames):
        r.run(1)
    box1 = [r.w(TMPDST + 2 * i) for i in range(52)]
    boxes = [(i, a, b) for i, (a, b) in enumerate(zip(box0, box1)) if 0 < a < 0x1000]
    return dict(clock_before=c0, clock_after=r.w(CLOCK), box=boxes)


def penalty_moment(r, base, cap=60000):
    """From base, play the computer game on until a penalty is running with the clock going; the state there."""
    r.e.unserialize(base)
    for f in range(cap):
        r.run(1)
        if f % 30 == 0 and r.w(CLOCKSTOP) == 0 and not r.paused() and any(0 < r.w(TMPDST + 2 * i) < 0x1000 for i in range(52)):
            r.run(120)
            if r.w(CLOCKSTOP) == 0 and any(0 < r.w(TMPDST + 2 * i) < 0x1000 for i in range(52)):
                return r.e.serialize()
    return None


def diff(a, b, sa1):
    """Differences of (ram, vram) snapshots as address ranges."""
    out = {}
    for name, x, y in (("ram", a[0], b[0]), ("vram", a[1], b[1])):
        d = [i for i in range(min(len(x), len(y))) if x[i] != y[i]]
        runs = []
        for i in d:
            if runs and i - runs[-1][1] <= 2:
                runs[-1][1] = i
            else:
                runs.append([i, i])
        lab = (lambda i: f"$7E:{i:04X}" if i < 0x10000 else f"$7F:{i - 0x10000:04X}" if i < 0x20000 else f"BW:{i - 0x20000:04X}") if name == "ram" else (lambda i: f"V{i:04X}")
        out[name] = [f"{lab(s)}-{lab(e)} ({e - s + 1})" for s, e in runs]
    return out


def assign(r, team):
    """Pad 1 on team (0 Home, 1 Away): its centre the pad's skater, the other team's skaters the computer's."""
    PLAYERPAD, POSITION, PFLAGS = 0x19D4, 0x0F43, 0x1283
    for k in range(12):
        r.setw(PLAYERPAD + 2 * k, 0xFFFF)
        r.setw(PFLAGS + 2 * k, r.w(PFLAGS + 2 * k) & ~8)
    k = next(k for k in range(6 * team, 6 * team + 6) if r.w(POSITION + 2 * k) == 4)
    r.setw(PLAYERPAD + 2 * k, 0)
    r.setw(PFLAGS + 2 * k, r.w(PFLAGS + 2 * k) | 8)
    r.setw(0x19EC, 2 * k)                                   # c1playernum
    r.setw(0x19D0, 1 if team == 0 else 0)                   # teampads
    r.setw(0x19D2, 1 if team == 1 else 0)
    r.setw(0x19F6, 2 * team)                                # padside, pad 1
    r.setw(CONT1TEAM, team + 1)
    for i in range(1, 5):
        r.setw(CONT1TEAM + 2 * i, 0)


def live_moment(r):
    for f in range(6000):
        c = r.w(CLOCK)
        r.run(30)
        if r.w(CLOCKSTOP) == 0 and r.w(CLOCK) < c and not r.paused():
            return r.e.serialize()


def main(mode, rom, work):
    """mode base: boot, make the live and penalty moments (saved in work), play the cases; build: load them, play the cases."""
    import gzip
    import pickle
    lowload.gentle()
    work = Path(work)
    work.mkdir(exist_ok=True)
    r = R(rom, boot=(mode == "base"))
    if mode == "base":
        s0 = live_moment(r)
        pen = penalty_moment(r, s0)
        (work / "moments.pkl").write_bytes(pickle.dumps(dict(live=s0, penalty=pen)))
    moments = pickle.loads((work / "moments.pkl").read_bytes())
    res = dict(rom=rom, sa1=r.sa1, penalty_found=moments["penalty"] is not None, cases=[])
    snaps_all = {}
    for mname in ("live", "penalty"):
        m = moments[mname]
        if m is None:
            continue
        for pad in (1, 2):
            r.e.unserialize(m)
            assign(r, pad - 1)                                 # "pad 1" = Home calls it, "pad 2" = pad 1 moved to Away
            for f in range(30000):                             # on to the next whistle: the Timeout item is offered with the clock stopped
                r.run(1)
                if r.w(CLOCKSTOP) != 0 and not r.paused():
                    break
            r.run(20)
            whistle = dict(frames=f, clockstop=r.w(CLOCKSTOP), clock=r.w(CLOCK), box=[(i, r.w(TMPDST + 2 * i)) for i in range(52) if 0 < r.w(TMPDST + 2 * i) < 0x1000])
            prepare(r)
            log = []
            snaps = dict(start=r.snap())
            snaps.update(timeout(r, 1, log))
            rec = dict(moment=mname, pad=pad, whistle=whistle, timeout=log[0])
            r.run(120)
            rec["again_same_side"] = again(r, 1)
            assign(r, 2 - pad)
            rec["other_side"] = again(r, 1)
            rec["play_on"] = play_on(r)
            res["cases"].append(rec)
            snaps_all[f"{mname}_{pad}"] = snaps
            lowload.breathe()
            print(mode, mname, "pad", pad, "done", flush=True)
    (work / f"{mode}.json").write_text(json.dumps(res, indent=1))
    (work / f"{mode}_snaps.pkl.gz").write_bytes(gzip.compress(pickle.dumps(snaps_all)))


def compare(work):
    import gzip
    import pickle
    work = Path(work)
    a = pickle.loads(gzip.decompress((work / "base_snaps.pkl.gz").read_bytes()))
    b = pickle.loads(gzip.decompress((work / "build_snaps.pkl.gz").read_bytes()))
    sa1 = json.loads((work / "base.json").read_text())["sa1"]
    out = {c: {k: diff(a[c][k], b[c][k], sa1) for k in a[c]} for c in a}
    (work / "diff.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    if sys.argv[1] == "compare":
        compare(sys.argv[2])
    else:
        main(*sys.argv[1:4])
