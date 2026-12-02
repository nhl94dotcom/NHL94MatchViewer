"""Can a video's shots give a game's xG? (2026-12-02.) The recorded shots taken as given (which, when, who, what kind,
which team), their xG worked out by tools/xg.py with the inputs a video can't read exactly swapped one at a time for what
it can:

  exact      the recording's own inputs
  ratings    the shooter's Shot Accuracy as his team's mean (the goalie's own ratings kept: the starters are known)
  aim true   a person's aim from the puck's recorded flight: the side (left / middle / right) where its line crosses the
             goal line, the xG averaged over the three heights by how often people use each (xg_from_read's weights)
  aim net    the same from the network's puck (one-timers and computer shots are aimed by the game: auto_aim)
  launch net the puck's spot at the release and its speed from the network's puck
  goalie net the goalie's spot and movement from the network's marks, his animation not known
  ceiling    ratings + aim true + the goalie's animation not known: a perfect tracker's xG
  all net    ratings, aim, launch and goalie from the network

The network's puck and marks come from video_test2's read (screen -> rink by the recording's camera, the puck's height
left in Y). Nothing is kept from the recording where the read has a gap (until 2026-12-02 afternoon it was: kinder than
a video): no puck at the release takes the nearest sighting within 0.4 s (else the goal line's slot, 60 out), no speed
TYPICAL by kind, no goalie mark his set spot for that puck (26 across, 18 out in front of his net, toward the puck). Per team and game: the totals, the
error, and whether the same side is ahead.

python analysis/vision/nn/xg_inputs_test.py READ.pkl OUT.json"""
import bisect
import json
import math
import pickle
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[2] / "tools"), str(HERE.parents[1] / "scoring_map")]
import lowload  # noqa: E402
import rink_mosaic as RM  # noqa: E402
import shot_finder as SF  # noqa: E402
import video_test as VT  # noqa: E402
import xg as XG  # noqa: E402

HEIGHTS = {1: [(1, .30), (2, .68), (3, .02)], -1: [(7, .30), (6, .68), (5, .02)], 0: [(0, .45), (8, .27), (4, .27)]}
TYPICAL = {"shot": 10500, "one-timer": 15000, "pass shot": 9000}      # velocity words (round figures, not fitted)
FR = 1000 / 60
WAYS = {"exact": "", "ratings": "r", "aim true": "a", "aim net": "A", "launch net": "L", "goalie net": "G",
        "ceiling": "rah", "all net": "rALG"}


def side_of(spot, pts, gl):
    """pts: [(frames after the release, x, y)] -> -1 / 0 / 1 where the line from the spot crosses the goal line."""
    use = [p for p in pts if 3 <= p[0] <= 16 and (p[2] - spot[1]) * gl > 0 and abs(p[2]) < abs(gl)]
    if not use:
        return None
    sxy = sum((p[1] - spot[0]) * (p[2] - spot[1]) for p in use)
    syy = sum((p[2] - spot[1]) ** 2 for p in use)
    cx = spot[0] + sxy / syy * (gl - spot[1])
    return 1 if cx > 8 else -1 if cx < -8 else 0


def main():
    rows, tl = pickle.loads(Path(sys.argv[1]).read_bytes())
    lowload.gentle()
    truth, res = RM.Truth(tl), []
    home = Path.home() / "Documents" / "NHL94 Viewer"
    for gi, name in enumerate(tl["games"]):
        rs = sorted((r for r in rows if r["game"] == gi), key=lambda r: r["n"])
        truth.camera(rs[0]["n"] / tl["fps"])
        c = truth.caps[name][0]
        ms = [c.ms(r["i"]) for r in rs]
        _, m = SF.recorded(name)
        rom = next((home / "roms").glob(f"{json.loads((home / 'captures' / name / 'capture.json').read_text())['rom_crc32'][0]}_*.bin")).read_bytes()

        def cam(r):
            return VT.s16(c.word(r["i"], RM.CAMH)), VT.s16(c.word(r["i"], RM.CAMV))
        puck = []
        for r in rs:
            h, v = cam(r)
            puck.append((r["puck"][0] - 128 + h, 107 - r["puck"][1] + v) if r["puck"][2] >= .3 and r["puck"][1] < 186 else None)
        work, first = m["work"], {}
        for w in work:
            first.setdefault(w[1], w)
        mean = {}
        for t in (0, 1):
            sk = [first[k][7] for k in range(6 * t, 6 * t + 6) if k in first and m["role"][k] != "0"]
            mean[t] = round(sum(sk) / max(len(sk), 1))
        for sh in m["shotList"]:
            if sh["kind"] not in ("shot", "one-timer", "pass shot") or sh["team"] not in (0, 1) or sh.get("xg") is None:
                continue
            f, team = sh["f"], sh["team"]
            t0 = m["t"][f]
            if not ms[0] <= t0 <= ms[-1]:
                continue
            gl = 264 if XG.attacks_top(m, f, team) else -264
            lo, hi = bisect.bisect_left(ms, t0 - 250), bisect.bisect_right(ms, t0 + 420)
            seen = [((ms[j] - t0) / FR, *puck[j]) for j in range(lo, hi) if puck[j]]
            before, after = [p for p in seen if p[0] <= 0], [p for p in seen if p[0] > 0]
            spot = None
            if before and before[-1][0] > -6:
                spot = before[-1][1:]
                if after and after[0][0] < 6:
                    a, b = before[-1], after[0]
                    u = -a[0] / (b[0] - a[0])
                    spot = tuple(a[i] + u * (b[i] - a[i]) for i in (1, 2))
            true_spot = (m["puck"][3 * f], m["puck"][3 * f + 1])
            path = [((m["t"][q] - t0) / FR, m["puck"][3 * q], m["puck"][3 * q + 1]) for q in range(f + 1, min(f + 24, len(m["t"])))]
            s_true, s_net = side_of(true_spot, path, gl), side_of(spot, after, gl) if spot else None
            sp = [math.hypot(b[1] - a[1], b[2] - a[2]) / (b[0] - a[0]) for a in [(0, *spot)] + after for b in after
                  if 3.5 <= b[0] - a[0] <= 9 and b[0] <= 10] if spot else []
            speed = sorted(sp)[int(.6 * (len(sp) - 1) + .5)] * 4096 if sp else None    # the 60th percentile (BOS-CHI): the fastest pair read 33% high
            gk = next((k for k in range((1 - team) * 6, (1 - team) * 6 + 6) if m["role"][f * 12 + k] == "0"), None)
            gpath = []                                              # the goalie's marks round the release
            for j in range(bisect.bisect_left(ms, t0 - 140), bisect.bisect_right(ms, t0 + 80)):
                h, v = cam(rs[j])
                net = 2 if gl > 0 else 3
                g = [(q[2], q[0] - 128 + h, 107 - q[1] + v) for q in rs[j]["marks"] if q[3] == net]
                b = rs[j].get("gbest", {}).get(net)                 # a weak guess, where a goalie can be
                if not g and b and b[2] >= .08 and abs(b[0] - 128 + h) < 60 and abs(107 - b[1] + v - gl) < 70:
                    g = [(b[2], b[0] - 128 + h, 107 - b[1] + v)]
                if g:
                    g = max(g)
                    gpath.append(((ms[j] - t0) / FR, g[1], g[2]))
            gspot = min(gpath, key=lambda p: abs(p[0]))[1:] if gpath else None
            gv = ((gpath[-1][1] - gpath[0][1]) / (gpath[-1][0] - gpath[0][0]), (gpath[-1][2] - gpath[0][2]) / (gpath[-1][0] - gpath[0][0])) \
                if len(gpath) > 1 else (0, 0)
            got_spot, got_speed, got_g = spot is not None, speed is not None, gspot is not None
            if spot is None:
                wide = [(abs(ms[j] - t0), puck[j]) for j in range(bisect.bisect_left(ms, t0 - 400), bisect.bisect_right(ms, t0 + 400)) if puck[j]]
                spot = min(wide)[1] if wide else (0, gl - math.copysign(60, gl))
            speed = speed or TYPICAL[sh["kind"]]
            if gspot is None:
                dx, dy = spot[0], gl - spot[1]
                a = math.atan2(dx / 26, abs(dy) / 18)
                gspot, gv = (26 * math.sin(a), gl - math.copysign(18 * math.cos(a), gl)), (0, 0)
            out = dict(game=name, team=team, kind=sh["kind"], result=sh["result"], human=bool(sh.get("human")), stored=sh["xg"],
                       got=dict(spot=got_spot, speed=got_speed, side=s_net, side_true=s_true, aim=sh.get("aim", {}).get("d"),
                                goalie=got_g),
                       err=dict(spot=math.dist(spot, true_spot), speed=speed / sh["speed"] if sh["speed"] else None,
                                goalie=math.dist(gspot, m["pos"][(f * 12 + gk) * 2:(f * 12 + gk) * 2 + 2]) if gk is not None else None))
            for way, fl in WAYS.items():
                one, saved = dict(sh), []
                one.pop("xg")

                def put(lst, i, v):
                    saved.append((lst, i, lst[i]))
                    lst[i] = v
                mm = dict(m, shotList=[one])
                if "r" in fl:
                    mm["work"] = [w if m["role"][w[1]] == "0" or w[1] == gk else [*w[:7], mean[w[1] // 6], *w[8:]] for w in work]
                if "L" in fl:
                    put(m["puck"], 3 * f, spot[0])
                    put(m["puck"], 3 * f + 1, spot[1])
                    one["speed"] = speed
                if ("G" in fl or "h" in fl) and gk is not None:
                    i = (f * 12 + gk) * 4
                    mm["anim"] = m["anim"][:i] + "0002" + m["anim"][i + 4:]
                    if m.get("locked") is not None:
                        mm["locked"] = []
                    if "G" in fl:
                        q = f
                        while q >= 0 and t0 - m["t"][q] <= 130:
                            d = (m["t"][q] - t0) / FR
                            put(m["pos"], (q * 12 + gk) * 2, gspot[0] + gv[0] * d)
                            put(m["pos"], (q * 12 + gk) * 2 + 1, gspot[1] + gv[1] * d)
                            q -= 1
                side = s_net if "A" in fl else s_true if "a" in fl else None
                aims = HEIGHTS[side or 0] if ("a" in fl or "A" in fl) and sh["kind"] == "shot" and sh.get("human") else [(None, 1)]
                x = 0
                for d, wt in aims:
                    if d is not None:
                        one["aim"] = {"d": d}
                    XG._CACHE.clear()
                    one.pop("xg", None)
                    XG.add_expected_goals(mm, stick_rom=rom, lock=True)
                    x += wt * (one.get("xg") or 0)
                for lst, i, v in reversed(saved):
                    lst[i] = v
                out[way] = round(x, 3)
            res.append(out)
            lowload.breathe()
        print(name, sum(r["game"] == name for r in res), "shots", flush=True)
    Path(sys.argv[2]).write_text(json.dumps(res))


if __name__ == "__main__":
    main()
