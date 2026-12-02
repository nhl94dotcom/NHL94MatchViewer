"""Shots from the video network's read (2026-12-02, the second stage's first step), scored against the recorded games.

Input: video_test2.py's saved read (OUT.pkl: per read video frame the puck's peak, the player marks with their class
and uniform value, the carrier map's peak, and the recording's sample for the frame). Teams as video_test2.score: the
game's marks split in two by uniform value, the home group by the goalies' nets (home keeps the bottom net in periods
1 and 3). **The camera here is still the recording's** ($BD1C / $BD18 at the frame's sample): screen -> rink is
X = x - 128 + Hpos, Y = 107 - y + Vpos (the puck's height left in Y); a video with no recording will need the camera
from the picture (camera_track.py, or the network), the next step.

A release: the puck carried by a team (the carrier map's peak over CARRIED and its nearest mark that team's) and, within
GAP read frames, loose and moving toward the net that team attacks, at SPEED units a frame or more over the next frames,
on a line that reaches the goal line within MOUTH of the middle (or the puck there within REACH frames). Scored against
the match file's shotList (every attempt: on goal, wide, blocked), the same team within MATCH_S seconds.

--anim (v6 reads): shots from the network's shooting marks instead (find_anim): a player in a shooting animation
within STICK pixels of the puck, his team by his uniform group, the puck's next move not away from his team's net and
(when it is moving) crossing the goal line within A_MOUTH; one shot per ONE_SHOT frames.

python analysis/vision/nn/shot_finder.py READ.pkl [READ.pkl ...] [--anim]"""
import json
import math
import pickle
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import rink_mosaic as RM  # noqa: E402
import train_v2 as V  # noqa: E402
import video_test as VT  # noqa: E402

HUD = VT.HUD_TOP
CARRIED, PUCK_SEEN = 0.3, 0.3
GAP = 3            # read frames (12 video frames, 0.2 s real) from the last carried frame to the flight
LOOK = 8           # read frames of flight looked at
SPEED = 1.5        # units a video frame (a puck at 10,000 moves 2.4; close-in wrist shots go 6-9,000)
MOUTH = 40         # units from the goal mouth's middle at the goal line
MIN_DT = 3         # video frames: the first move measured over at least this
TURN = 2.0         # units a frame: a loose puck's velocity change that is a strike
REACH = 12         # read frames
GOAL_Y = 264
MATCH_S = 0.6


def teams(rs):
    """{(row, mark): True for home} for a game's rows (video_test2.score's grouping and vote)."""
    keys = [(ri, t) for ri, r in enumerate(rs) for t, m in enumerate(r["marks"]) if m[1] < HUD]
    if len(keys) < 2:
        return {}
    vals = np.array([rs[ri]["marks"][t][4] for ri, t in keys], np.float32)
    sub = vals[np.random.default_rng(0).choice(len(vals), min(3000, len(vals)), replace=False)]
    ls = V.two_groups(sub)
    ca, cb = sub[ls == 0].mean(0), sub[ls == 1].mean(0)
    for _ in range(5):
        lab = (((vals - cb) ** 2).sum(-1) < ((vals - ca) ** 2).sum(-1)).astype(int)
        ca, cb = vals[lab == 0].mean(0), vals[lab == 1].mean(0)
    group = dict(zip(keys, lab))
    votes = Counter()
    for ri, r in enumerate(rs):
        if r["period"] > 2:
            continue
        for t, m in enumerate(r["marks"]):
            if m[3] in (2, 3) and (ri, t) in group:
                home = (m[3] == 3) == (r["period"] in (0, 2))
                votes[group[(ri, t)] ^ (0 if home else 1)] += 1
    hg = 0 if votes[0] >= votes[1] else 1
    return {k: g == hg for k, g in group.items()}


def attack_sign(home, period):
    """+1: the team attacks the top net (Y +264)."""
    up = period in (0, 2)
    return 1 if up == home else -1


def find(rs, tl, truth):
    is_home = teams(rs)
    seq = []
    for ri, r in enumerate(rs):
        c = truth.caps[tl["games"][r["game"]]][0]
        hp, vp = VT.s16(c.word(r["i"], RM.CAMH)), VT.s16(c.word(r["i"], RM.CAMV))
        puck = None
        if r["puck"][2] >= PUCK_SEEN and r["puck"][1] < HUD:
            puck = (r["puck"][0] - 128 + hp, 107 - r["puck"][1] + vp)
        team = None
        if r["carrier"][2] >= CARRIED and r["marks"]:
            q = r["carrier"]
            t = min(range(len(r["marks"])), key=lambda t: math.hypot(r["marks"][t][0] - q[0], r["marks"][t][1] - q[1]))
            if (ri, t) in is_home:
                team = 0 if is_home[(ri, t)] else 1
        seq.append(dict(ms=c.ms(r["i"]), n=r["n"], puck=puck, team=team, period=r["period"]))
    shots = []
    last_n = -999

    def flight(k, p_from, n_from, team, period):
        """The puck's first move from p_from (at video frame n_from): a shot at team's net? -> dict or None."""
        sign = attack_sign(team == 0, period)
        pts = [seq[j] for j in range(k, min(len(seq), k + LOOK)) if seq[j]["puck"] is not None
               and MIN_DT <= seq[j]["n"] - n_from <= 4 * LOOK]
        if not pts:
            return None
        q = pts[0]
        dn = q["n"] - n_from
        vx, vy = (q["puck"][0] - p_from[0]) / dn, (q["puck"][1] - p_from[1]) / dn
        if vy * sign <= 0 or math.hypot(vx, vy) < SPEED:
            return None
        gy = sign * GOAL_Y
        if abs(gy - p_from[1]) > 330:
            return None
        xcross = p_from[0] + vx * (gy - p_from[1]) / vy
        if abs(xcross) > MOUTH:
            return None
        return dict(team=team, period=period, x=p_from[0], y=p_from[1], speed=math.hypot(vx, vy), xcross=xcross)

    for k in range(1, len(seq)):
        a, b = seq[k - 1], seq[k]
        hit = None
        # a carried puck's possession ends: its first move from the last carried spot
        if a["team"] is not None and b["team"] != a["team"] and a["puck"] is not None:
            hit = flight(k, a["puck"], a["n"], a["team"], b["period"])
            if hit:
                hit["ms"], hit["how"] = a["ms"], "release"
        # a loose puck turned toward a net at speed (a one-timer struck, a deflection): the team that last carried it
        elif a["team"] is None and a["puck"] is not None and k >= 2 and seq[k - 2]["puck"] is not None and b["puck"] is not None:
            c = seq[k - 2]
            v0 = ((a["puck"][0] - c["puck"][0]) / max(a["n"] - c["n"], 1), (a["puck"][1] - c["puck"][1]) / max(a["n"] - c["n"], 1))
            v1 = ((b["puck"][0] - a["puck"][0]) / max(b["n"] - a["n"], 1), (b["puck"][1] - a["puck"][1]) / max(b["n"] - a["n"], 1))
            turned = math.hypot(v1[0] - v0[0], v1[1] - v0[1]) >= TURN
            owner = next((seq[j]["team"] for j in range(k - 1, max(-1, k - 1 - 30), -1) if seq[j]["team"] is not None), None)
            if turned and owner is not None:
                hit = flight(k, a["puck"], a["n"], owner, b["period"])
                if hit and hit["speed"] >= 2 * SPEED:
                    hit["ms"], hit["how"] = a["ms"], "struck"
                else:
                    hit = None
        if hit and a["n"] - last_n > 30:
            shots.append(hit)
            last_n = a["n"]
    return shots


STICK = 30          # pixels: a shooting mark this close to the puck (feet to blade) is shooting it
ONE_SHOT = 30       # video frames: shooting marks this close in time are one shot
FLIGHT = 24         # video frames after the mark the puck's flight is looked for
MIN_VY = 2.2        # units a video frame toward the net (tuned on BOS-CHI only, as A_MOUTH and MIN_PEAK)
MIN_PEAK = 0.3      # the shooting mark's peak
A_MOUTH = 60        # units: the flight's crossing of the goal line, the shooting-mark rule (looser than MOUTH)


def find_anim(rs, tl, truth):
    """v6's shooting marks (rows' acts[5]): a shooting player at the puck, the puck's next move at his team's net."""
    is_home = teams(rs)
    out, last_n, live_n = [], -999, -999
    rink = []
    for r in rs:
        c = truth.caps[tl["games"][r["game"]]][0]
        hp, vp = VT.s16(c.word(r["i"], RM.CAMH)), VT.s16(c.word(r["i"], RM.CAMV))
        p = (r["puck"][0], r["puck"][1]) if r["puck"][2] >= PUCK_SEEN and r["puck"][1] < HUD else None
        rink.append((c.ms(r["i"]), (p[0] - 128 + hp, 107 - p[1] + vp) if p else None, p))
    for ri, r in enumerate(rs):
        shooters = r.get("acts", {}).get(5, [])
        if r.get("live", True):
            live_n = r["n"]
        if not shooters or r["n"] - last_n <= ONE_SHOT or r["n"] - live_n > 12:      # not in a stoppage
            continue
        p = rink[ri][2]
        if p is None:
            continue
        q = min(shooters, key=lambda q: math.hypot(q[0] - p[0], q[1] - p[1]))
        if math.hypot(q[0] - p[0], q[1] - p[1]) > STICK:
            continue
        t = min(range(len(r["marks"])), key=lambda t: math.hypot(r["marks"][t][0] - q[0], r["marks"][t][1] - q[1]), default=None)
        if t is None or (ri, t) not in is_home:
            continue
        team = 0 if is_home[(ri, t)] else 1
        sign = attack_sign(team == 0, r["period"])
        p0 = rink[ri][1]
        # the flight: sightings within FLIGHT video frames only (after a goal the next read frame is the next faceoff's:
        # with no limit most goals were thrown out), the fastest move toward the net between two 4+ frames apart
        pts = [(r["n"], p0)]
        for j in range(ri + 1, len(rs)):
            if rs[j]["n"] - r["n"] > FLIGHT:
                break
            if rink[j][1] is not None:
                pts.append((rs[j]["n"], rink[j][1]))
        best = None
        for x in range(len(pts)):
            for y in range(x + 1, len(pts)):
                dn = pts[y][0] - pts[x][0]
                if dn < 4 or dn > 12:
                    continue
                vx, vy = (pts[y][1][0] - pts[x][1][0]) / dn, (pts[y][1][1] - pts[x][1][1]) / dn
                if best is None or vy * sign > best[1] * sign:
                    best = (vx, vy, pts[x][1])
        ok = True
        if best:
            vx, vy, q0 = best
            ok = vy * sign >= MIN_VY and abs(q0[0] + vx * (sign * GOAL_Y - q0[1]) / vy) <= A_MOUTH
        ok = ok and q[2] >= MIN_PEAK
        if ok and abs(sign * GOAL_Y - p0[1]) <= 330:
            out.append(dict(ms=rink[ri][0], team=team, period=r["period"], x=p0[0], y=p0[1], how="anim"))
            last_n = r["n"]
    return out


def recorded(name):
    p = Path.home() / "Documents" / "NHL94 Viewer" / "matches" / f"{name}.js"
    s = p.read_text(encoding="utf-8")
    m = json.loads(s[s.index("{"):s.rindex("}") + 1])
    return [dict(ms=m["t"][x["f"]], team=x["team"], kind=x["kind"], result=x["result"], xg=x.get("xg"),
                 counted=x.get("counted")) for x in m["shotList"]], m


def score(found, rec):
    used, hits = set(), []
    for s in rec:
        best = min(((abs(f["ms"] - s["ms"]), i) for i, f in enumerate(found) if i not in used and f["team"] == s["team"]),
                   default=(1e9, None))
        if best[0] <= MATCH_S * 1000:
            used.add(best[1])
            hits.append((s, found[best[1]]))
        else:
            hits.append((s, None))
    return hits, len(found) - len(used)


ANIM = False


def main():
    global ANIM
    ANIM = "--anim" in sys.argv
    tot = Counter()
    by_kind = defaultdict(lambda: [0, 0])
    for pk in [a for a in sys.argv[1:] if not a.startswith("--")]:
        rows, tl = pickle.loads(Path(pk).read_bytes())
        truth = RM.Truth(tl)
        fps = tl.get("fps", 59.92)
        for gi, name in enumerate(tl["games"]):
            rs = sorted((r for r in rows if r["game"] == gi), key=lambda r: r["n"])
            if not rs:
                continue
            truth.camera(rs[0]["n"] / fps)                  # loads the game's recording
            found = find_anim(rs, tl, truth) if ANIM else find(rs, tl, truth)
            rec, _ = recorded(name)
            t0, t1 = truth.caps[name][0].ms(rs[0]["i"]), truth.caps[name][0].ms(rs[-1]["i"])
            rec = [s for s in rec if t0 <= s["ms"] <= t1]      # the stretch the video read covers
            hits, false = score(found, rec)
            got = sum(1 for _, f in hits if f)
            on_goal = [h for h in hits if h[0]["result"] in ("save", "goal")]
            print(f"{name}: recorded attempts {len(rec)}, found {got} ({100 * got / max(len(rec), 1):.0f}%); on goal "
                  f"{sum(1 for _, f in on_goal if f)} of {len(on_goal)}; goals {sum(1 for s, f in hits if f and s['result'] == 'goal')} "
                  f"of {sum(1 for s, _ in hits if s['result'] == 'goal')}; false {false}")
            tot.update(rec=len(rec), got=got, false=false, og=len(on_goal), og_got=sum(1 for _, f in on_goal if f))
            for s, f in hits:
                by_kind[(s["kind"], s["result"])][0] += f is not None
                by_kind[(s["kind"], s["result"])][1] += 1
    print(f"ALL: found {tot['got']} of {tot['rec']} attempts ({100 * tot['got'] / max(tot['rec'], 1):.0f}%), on goal "
          f"{tot['og_got']} of {tot['og']}; false {tot['false']}")
    for k, (a, b) in sorted(by_kind.items(), key=lambda kv: -kv[1][1]):
        print(f"   {k}: {a} of {b}")


if __name__ == "__main__":
    main()
