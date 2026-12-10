"""The SNES lane slapshot with the shooter moving (2026-12-09, for the SNES bot: snes_bot.LANE). SNES_SHOOTING 4.8's
lane (a full slapshot from 6-16 units to the shooter's left of centre, 80-120 out, aimed to that side: about half go
in at the top net, a fifth at the bottom) was measured with the shooter standing still. A carrier in a game comes in
at 1-2 units a frame and can't stop on a spot, so here the shooter is given a speed and heading as the wind-up
starts, placed so that he glides to about the spot, and the shot is played out from several random seeds.

Speeds 0-2 units a frame; headings in the attacking frame: fwd (at the goal), side (across toward the aimed side),
away (across the other way), fwd+side, fwd+away. Each case: MOMENTS moments (clock x settle) x SEEDS release seeds,
the snes_harness way (every other skater parked, Montreal's goalie set). Records where the puck left (release spot,
attack frame: x toward the aimed side negative ... as the map: x at the top net, mirrored at the bottom) and the result.

python snes_lane_moving.py RUN [minutes]   -> paths.RUNS / RUN / lane_moving.jsonl   (gentle, resumable)
python snes_lane_moving.py RUN report"""
import json
import sys
import time
from collections import defaultdict

import snes_harness as H
from lowload import breathe, gentle
from paths import RUNS, SNES_STATE_BOTTOM, SNES_STATE_TOP

VEL = 4096                       # SNES velocity words per unit a frame (snes_view.VSCALE)
SPEEDS = (0.0, 0.5, 1.0, 1.5, 2.0)
HEADINGS = {"fwd": (0, 1), "side": (1, 0), "away": (-1, 0), "fwd+side": (0.7071, 0.7071), "fwd+away": (-0.7071, 0.7071)}
NETS = {"top": dict(state=SNES_STATE_TOP, spot=(-10, 180), aim=6, side=-1, fwd=1),
        "bottom": dict(state=SNES_STATE_BOTTOM, spot=(10, -150), aim=2, side=1, fwd=-1)}
MOMENTS, SEEDS, HOLD, GLIDE = 16, 4, 40, 24       # GLIDE: frames he moves before the puck leaves (placed that far back)


def cases():
    for net in NETS:
        for v in SPEEDS:
            for name in (HEADINGS if v else ["still"]):
                yield net, v, name


def run_case(h, net, v, name):
    N = NETS[net]
    hs, hf = HEADINGS.get(name, (0, 0))
    vx, vy = v * hs * N["side"], v * hf * N["fwd"]
    x0, y0 = N["spot"][0] - vx * GLIDE, N["spot"][1] - vy * GLIDE
    out = []
    for mo in range(MOMENTS):
        h.setup(round(x0), round(y0), settle=60 + 7 * mo, clock=280 - 9 * mo)
        h.e.setw(H.XVEL + H.o(H.SHOOTER), round(vx * VEL) & 0xFFFF)
        h.e.setw(H.YVEL + H.o(H.SHOOTER), round(vy * VEL) & 0xFFFF)
        pre, f = h.shoot(aim=N["aim"], hold=HOLD)
        if pre is None:
            out.append(dict(mo=mo, shot=False))
            continue
        h.e.unserialize(pre)
        px, py = h.sw(H.XPOS + H.o(H.PUCK)), h.sw(H.YPOS + H.o(H.PUCK))
        sx, sy = h.sw(H.XPOS + H.o(H.SHOOTER)), h.sw(H.YPOS + H.o(H.SHOOTER))
        goals = 0
        for sd in range(SEEDS):
            h.fire(pre, N["aim"], 0x1234567 * (mo + 1) + 7919 * sd)
            g, _ = h.decide()
            goals += g
            breathe()
        m = -1 if net == "bottom" else 1                                     # the map's frame: the top net's
        out.append(dict(mo=mo, shot=True, frames=f, puck=(m * px, m * py), shooter=(m * sx, m * sy), goals=goals, n=SEEDS))
    return out


def report(run):
    rows = [json.loads(line) for line in (run / "lane_moving.jsonl").read_text().splitlines()]
    print("net     speed heading   goals/shots   release spot (mean x, y; map frame)")
    for r in rows:
        sh = [t for t in r["trials"] if t["shot"]]
        g, n = sum(t["goals"] for t in sh), sum(t["n"] for t in sh)
        mx = sum(t["puck"][0] for t in sh) / max(1, len(sh))
        my = sum(t["puck"][1] for t in sh) / max(1, len(sh))
        sp = sum(t["shooter"][0] for t in sh) / max(1, len(sh)), sum(t["shooter"][1] for t in sh) / max(1, len(sh))
        print(f"{r['net']:7} {r['v']:4.1f}  {r['heading']:9} {g:3}/{n:3} {100 * g / max(1, n):5.1f}%   puck ({mx:5.1f}, {my:5.1f}) "
              f"shooter ({sp[0]:5.1f}, {sp[1]:5.1f})  no shot {len(r['trials']) - len(sh)}")


def main():
    run = RUNS / sys.argv[1]
    run.mkdir(parents=True, exist_ok=True)
    if sys.argv[2:3] == ["report"]:
        report(run)
        return
    minutes = float(sys.argv[2]) if len(sys.argv) > 2 else 1e9
    gentle()
    path = run / "lane_moving.jsonl"
    done = {(r["net"], r["v"], r["heading"]) for r in map(json.loads, path.read_text().splitlines())} if path.exists() else set()
    t0, harness = time.time(), {}
    for net, v, name in cases():
        if (net, v, name) in done:
            continue
        if time.time() - t0 > 60 * minutes:
            break
        if "h" not in harness:                       # one core a process: the other net's state swapped in
            harness["h"] = H.Harness(NETS[net]["state"], top=net == "top")
        h = harness["h"]
        h.base, h.top = open(NETS[net]["state"], "rb").read(), net == "top"
        h.park_y = -230 if h.top else 230
        trials = run_case(h, net, v, name)
        with path.open("a") as fh:
            fh.write(json.dumps(dict(net=net, v=v, heading=name, trials=trials)) + "\n")
        sh = [t for t in trials if t["shot"]]
        print(net, v, name, sum(t["goals"] for t in sh), "/", sum(t["n"] for t in sh), flush=True)


if __name__ == "__main__":
    main()
