"""One roster player watched through computer games on a SNES build (2026-12-01, for NOSE4Web: Zigmund Palffy,
Slovakia roster index 2, on the 1996 World Cup update, against his ratings' twin Mark Recchi, Philadelphia index 10).
Game Setup's Home / Visitor words ($1C98 / $1C9A) set to HOME / AWAY, line changes On, the computer on both sides
(snes_60fps_cvc), the seed from N. Every frame of play, for each watched player (team side, roster index) on the
ice: the object's working ratings as setplayer stored them (weight, legstr, legspd, aioff, aidef, shotspd, shotacc,
passacc, spodds, stickhand, endurance, aggress, fighting, checking), logged when he comes on and whenever any of them
changes during a shift; his skating speed (|Xvel, Yvel|) a second on the ice; his energy (tmpde) every second;
his 12 hot / cold bytes (HotColdTable $1A12 + 12 x (26 x side + roster index)) at the first faceoff; falls (the
retail fall animations through snes_layout) with the ratings before and after.

python snes_player_watch.py ROM OUT.jsonl HOME AWAY N FRAMES SIDE:INDEX ..."""
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "systems"))
import lowload
import menu_shots as M
import snes_60fps_cvc as C
import snes_layout

RATINGS = dict(weight=0x12C3, legstr=0x12E3, legspd=0x1303, aioff=0x1323, aidef=0x1343, shotspd=0x1363, shotacc=0x1383,
               passacc=0x13A3, spodds=0x13E3, stickhand=0x1403, endurance=0x1423, aggress=0x1443, fighting=0x1463,
               checking=0x1483)
PNUM, PFTEAM, POSITION, XVEL, YVEL, SPA, PFLAGS = 0x12A3, 0x1503, 0x0F43, 0x0EC3, 0x0EE3, 0x11A3, 0x1283
TMPDE, HOTCOLD, HOMETEAM, VISTEAM, OPTLINE = 0x17EA, 0x1A12, 0x1C98, 0x1C9A, 0x34C6
FALLS = {0xF49C, 0xF54E, 0xF6C0, 0xF7B2}
s16 = lambda v: v - 0x10000 if v & 0x8000 else v


def main():
    rom, out, home, away, n, frames = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6])
    watch = [tuple(int(v) for v in a.split(":")) for a in sys.argv[7:]]
    data = Path(rom).read_bytes()
    L = snes_layout.Layout(data[512:] if len(data) % 1024 == 512 else data)
    lowload.gentle()
    e = M.emulator(rom)
    m = C.Mem(e, rom)
    tmp = out.parent / ("_menu_" + out.stem)
    M.play(e, f"w{1800 + 53 * n} START w240", tmp)
    m.setw(HOMETEAM, home)
    m.setw(VISTEAM, away)
    m.setw(OPTLINE, 1)
    M.play(e, "START w240 START w200 w2400", tmp)
    for _ in range(12):
        c = m.w(C.CLOCK)
        e.run(240)
        if m.w(C.CLOCK) != c and m.w(C.CLOCKSTOP) == 0:
            break
        e.run(4, hold=["START"])
        e.run(60)
    C.computer_only(m)
    m.setw(C.SEED, (0x9E37 * (n + 1)) & 0xFFFF or 1)
    m.setw(C.SEED + 2, (0x7F4A * (n + 3)) & 0xFFFF or 1)
    log = []
    teams = (m.w(HOMETEAM), m.w(VISTEAM))
    log.append(dict(kind="teams", home=teams[0], away=teams[1], seed=n))
    hc = {}
    for side, idx in watch:
        at = HOTCOLD + 12 * (26 * side + idx)
        hc[(side, idx)] = [m.w(at + i) & 0xFF for i in range(12)]
        log.append(dict(kind="hotcold", side=side, idx=idx, bytes=hc[(side, idx)]))
    last = {}
    speeds = {w: [] for w in watch}
    still = 0
    for f in range(frames):
        e.run(1)
        if f % 300 == 0:
            C.computer_only(m)
            lowload.breathe()
        stopped = m.w(C.CLOCKSTOP)
        still = still + 1 if stopped else 0
        if still > 1200:
            e.run(4, hold=["START"])
            still = 0
        for k in range(12):
            key = (1 if m.w(PFTEAM + 2 * k) else 0, m.w(PNUM + 2 * k) & 0xFF)
            if key not in watch or m.w(POSITION + 2 * k) in (0, 0xFFFF):
                continue
            r = {name: m.w(a + 2 * k) for name, a in RATINGS.items()}
            spa = L.spa(m.w(SPA + 2 * k))
            prev = last.get(key)
            if prev is None or prev["slot"] != k or prev["r"] != r:
                log.append(dict(kind="ratings", f=f, side=key[0], idx=key[1], slot=k, period=m.w(C.GSP),
                                clock=m.w(C.CLOCK), why="on" if prev is None or prev["slot"] != k or f - prev["f"] > 2 else "changed",
                                r=r, pflags=m.w(PFLAGS + 2 * k)))
            if prev is not None and spa in FALLS and prev.get("spa") not in FALLS:
                log.append(dict(kind="fall", f=f, side=key[0], idx=key[1], r=r))
            last[key] = dict(slot=k, r=r, f=f, spa=spa)
            if f % 60 == 0 and not stopped:
                speeds[key].append(math.hypot(s16(m.w(XVEL + 2 * k)), s16(m.w(YVEL + 2 * k))))
        if f % 60 == 0:
            for side, idx in watch:
                log.append(dict(kind="energy", f=f, side=side, idx=idx, tmpde=m.w(TMPDE + 0x34 * side + 2 * idx)))
    for w in watch:
        log.append(dict(kind="speeds", side=w[0], idx=w[1], n=len(speeds[w]),
                        mean=sum(speeds[w]) / max(1, len(speeds[w]))))
    with out.open("w") as fh:
        for r in log:
            fh.write(json.dumps(r) + "\n")
    print(out.name, "teams", teams, "entries", sum(1 for r in log if r["kind"] == "ratings"))


if __name__ == "__main__":
    main()
