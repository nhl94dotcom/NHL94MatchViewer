"""The whole chain on a read: the network's own shots, each with its own xG, against the recording (2026-12-02).

Candidates: every shooting mark (video_test2's acts[5]) at the puck; consecutive ones are one. The release is the start of
the puck's fastest move toward that team's net in the next FLIGHT video frames. Each candidate gets the features in
features(); a small logistic model gives the chance it is a real attempt. The model is fitted on the other sessions'
candidates (labelled by the recordings: an attempt by that team within 0.6 s), never on the session it scores.
xG (video_xg): tools/xg.py on a match made of what a video knows: the puck's spot and speed, the aim's side from the
flight and the height averaged (one-timers: the game's own aim), the goalie's spot and movement, facing the puck, no
animation, frame or controller; the shooter's Shot Accuracy his team's mean; the goalie's own ratings. A shot's xG counts
by its chance of being real. Still the recording's: the camera, the period, the running clock, the ratings.

  given    the recorded shots handed over (when, who, kind), the xG by video_xg
  found    the candidates over P_MIN, full xG each
  weighted every candidate's chance x xG

python analysis/vision/nn/shots_xg.py READ.pkl READ.pkl READ.pkl [--extra BOT_READS]   (a session each)"""
import bisect
import json
import math
import pickle
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[2] / "tools"), str(HERE.parents[1] / "scoring_map")]
import rink_mosaic as RM  # noqa: E402
import shot_finder as SF  # noqa: E402
import video_test as VT  # noqa: E402
import xg as XG  # noqa: E402
from share_game import load_js_object  # noqa: E402
from xg_inputs_test import HEIGHTS, TYPICAL, side_of  # noqa: E402

FR, GOAL = 1000 / 60, 264
STICK, FLIGHT, P_MIN, BACK = 30, 24, 0.5, 0.75
DIRS = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]


class Game:
    """One game of a read in rink units: per row the time, the puck, the carrier's team, marks."""

    def __init__(self, rows, tl, gi, truth):
        self.name = tl["games"][gi]
        self.rs = sorted((r for r in rows if r["game"] == gi), key=lambda r: r["n"])
        truth.camera(self.rs[0]["n"] / tl["fps"])
        c = truth.caps[self.name][0]
        self.ms = [c.ms(r["i"]) for r in self.rs]
        self.home = SF.teams(self.rs)
        self.cam = [(VT.s16(c.word(r["i"], RM.CAMH)), VT.s16(c.word(r["i"], RM.CAMV))) for r in self.rs]
        self.puck = [self.rink(j, r["puck"]) if r["puck"][2] >= .3 and r["puck"][1] < 224 else None for j, r in enumerate(self.rs)]
        self.team, self.who = [], []
        for j, r in enumerate(self.rs):
            t = p = None
            if r["carrier"][2] >= .3 and r["marks"]:
                q = r["carrier"]
                k = min(range(len(r["marks"])), key=lambda k: math.dist(r["marks"][k][:2], q[:2]))
                if (j, k) in self.home:
                    t, p = (0 if self.home[j, k] else 1), self.rink(j, r["marks"][k]) + (r["marks"][k][3] > 1,)
            self.team.append(t)
            self.who.append(p)
        if tl.get("bot"):                                      # a bot game (bot_frames.py): its own folder, the retail ROM
            self.m = json.loads(load_js_object(Path(tl["bot"]) / "matches" / f"{self.name}.js"))
            self.rec = [dict(ms=self.m["t"][x["f"]], team=x["team"], kind=x["kind"], result=x["result"], xg=x.get("xg"), counted=x.get("counted"))
                        for x in self.m["shotList"]]
            self.rom = (Path.home() / "NHL94_scoring_map" / "nhl94_retail.bin").read_bytes()
        else:
            self.rec, self.m = SF.recorded(self.name)
            self.rom = next((Path.home() / "Documents/NHL94 Viewer/roms").glob(json.loads((
                Path.home() / "Documents/NHL94 Viewer/captures" / self.name / "capture.json").read_text())["rom_crc32"][0] + "_*.bin")).read_bytes()
        first = {}
        for w in self.m["work"]:
            first.setdefault(w[1], w[2:])
        role = self.m["role"][:12]
        self.gwork = [first.get(6 * t + role[6 * t:6 * t + 6].find("0"), [64, 15, 15, 11, 15, 0]) for t in (0, 1)]
        self.sha = [round(np.mean([first[k][5] for k in range(6 * t, 6 * t + 6) if k in first and role[k] != "0"])) for t in (0, 1)]

    def rink(self, j, q):
        return q[0] - 128 + self.cam[j][0], 107 - q[1] + self.cam[j][1]

    def span(self, a, b):
        return range(bisect.bisect_left(self.ms, a), bisect.bisect_right(self.ms, b))

    def goalie(self, t0, gl, spot):
        net, path = 2 if gl > 0 else 3, []
        for j in self.span(t0 - 140, t0 + 80):
            g = [(q[2], *self.rink(j, q)) for q in self.rs[j]["marks"] if q[3] == net]
            b = self.rs[j].get("gbest", {}).get(net)
            if not g and b and b[2] >= .08:
                x, y = self.rink(j, b)
                if abs(x) < 60 and abs(y - gl) < 70:
                    g = [(b[2], x, y)]
            if g:
                path.append(((self.ms[j] - t0) / FR, *max(g)[1:]))
        if not path:
            a = math.atan2(spot[0] / 26, abs(gl - spot[1]) / 18)
            return (26 * math.sin(a), gl - math.copysign(18 * math.cos(a), gl)), (0, 0), False
        a, b = path[0], path[-1]
        v = ((b[1] - a[1]) / (b[0] - a[0]), (b[2] - a[2]) / (b[0] - a[0])) if b[0] - a[0] > 2 else (0, 0)
        return min(path, key=lambda p: abs(p[0]))[1:], v, True

    def video_xg(self, t0, team, kind, period):
        """A shot's xG from the read alone, the release at t0."""
        gl = GOAL * SF.attack_sign(team == 0, period)
        seen = [((self.ms[j] - t0) / FR, *self.puck[j]) for j in self.span(t0 - 250, t0 + 420) if self.puck[j]]
        before, after = [p for p in seen if p[0] <= 0], [p for p in seen if p[0] > 0]
        spot = None
        if before and before[-1][0] > -6:
            spot = before[-1][1:]
            if after and after[0][0] < 6:
                a, b = before[-1], after[0]
                u = -a[0] / (b[0] - a[0])
                spot = tuple(a[i] + u * (b[i] - a[i]) for i in (1, 2))
        near = min(((abs(self.ms[j] - t0), self.puck[j]) for j in self.span(t0 - 400, t0 + 400) if self.puck[j]), default=(0, (0, gl - math.copysign(60, gl))))[1]
        sp = sorted(math.hypot(b[1] - a[1], b[2] - a[2]) / (b[0] - a[0]) for a in [(0, *spot)] + after for b in after
                    if 3.5 <= b[0] - a[0] <= 9 and b[0] <= 10) if spot else []
        speed = sp[int(.6 * (len(sp) - 1) + .5)] * 4096 if sp else TYPICAL[kind]
        side = side_of(spot, after, gl) if spot else None
        spot = spot or near
        (gx, gy), (vx, vy), _ = self.goalie(t0, gl, spot)
        n, gk = 12, 6 * (1 - team) + 5
        pos = []
        for q in range(n):
            d = q - 10
            row = [0, -gl] * 12
            row[2 * gk:2 * gk + 2] = [gx + vx * d, gy + vy * d]
            pos += row
        ang = round(math.atan2(spot[0] - gx, spot[1] - gy) / (math.pi / 4)) % 8
        mm = dict(system="genesis", name="video", t=[q * FR for q in range(n)], period=[period] * n, pos=pos, role="534210" * 2 * n,
                  roster="012345" * 2 * n, ctrl=[0] * n, anim="0002" * 12 * n, facing=str(ang) * 12 * n,
                  puck=[spot[0], spot[1], 0] * n, work=[[0, k, *(self.gwork[k // 6] if k % 6 == 5 else [64, 15, 15, 15, 15, self.sha[k // 6]])] for k in range(12)])
        aims, x = HEIGHTS[side or 0] if kind == "shot" else [(0, 1)], 0
        for d, w in aims:
            one = dict(f=10, team=team, idx=0, kind="one-timer" if kind != "shot" else "shot", human=True, speed=speed, aim={"d": d})
            mm["shotList"] = [one]
            XG._CACHE.clear()
            XG.add_expected_goals(mm, stick_rom=self.rom, lock=True)
            x += w * (one.get("xg") or 0)
        return x

    def candidates(self):
        out, i = [], 0
        rs = self.rs
        hits = []
        for j, r in enumerate(rs):
            q = r["acts"][5] if self.puck[j] else []
            q = [x for x in q if math.dist(x[:2], r["puck"][:2]) <= STICK]
            if q:
                x = max(q, key=lambda x: x[2])
                k = min(range(len(r["marks"])), key=lambda k: math.dist(r["marks"][k][:2], x[:2]), default=None)
                if k is not None and (j, k) in self.home and math.dist(r["marks"][k][:2], x[:2]) < 12:
                    hits.append((j, x, 0 if self.home[j, k] else 1))
        while i < len(hits):                                   # one shooting motion: marks under 14 frames apart
            g = [hits[i]]
            while i + 1 < len(hits) and rs[hits[i + 1][0]]["n"] - rs[g[-1][0]]["n"] <= 14:
                i += 1
                g.append(hits[i])
            i += 1
            w = [sum(h[1][2] for h in g if h[2] == t) for t in (0, 1)]
            team = 0 if w[0] >= w[1] else 1
            j0, period = g[0][0], rs[g[0][0]]["period"]
            if period > 3 or not any(rs[j].get("live", True) for j in self.span(self.ms[j0] - 250, self.ms[j0])):
                continue
            sign = SF.attack_sign(team == 0, period)
            n0 = rs[j0]["n"]
            pts = [(rs[j]["n"], *self.puck[j], j) for j in range(j0, len(rs)) if rs[j]["n"] - n0 <= FLIGHT + 14 and self.puck[j]]
            mv = []
            for a in range(len(pts)):
                for b in range(a + 1, len(pts)):
                    dn = pts[b][0] - pts[a][0]
                    if 4 <= dn <= 8:
                        mv.append(((pts[b][2] - pts[a][2]) / dn * sign, (pts[b][1] - pts[a][1]) / dn, pts[a]))
            if not mv:
                continue
            top = max(mv, key=lambda v: v[0])
            if top[0] < .6:
                continue
            # the release: back from the fastest move while the puck was already flying that way (a skater's own drive at
            # the net before his shot is slower or turns: the first fast move had been up to 27 frames early)
            vy, vx, p = top
            for v in sorted((v for v in mv if v[2][0] < p[0]), key=lambda v: -v[2][0]):
                a = math.atan2(v[1], v[0]) - math.atan2(top[1], top[0])
                if p[0] - v[2][0] > 5 or math.hypot(*v[:2]) < BACK * math.hypot(*top[:2]) or abs(a) > .45:
                    break
                vy, vx, p = v
            f = self.features(g, team, sign, vy, vx, p, top[0], w)
            out.append(dict(ms=self.ms[p[3]], team=team, period=period, x=f, vy=vy, o=self.first_touch(p[3], g[0])))
        keep = []
        for c in out:                                         # a second motion on the same release
            if keep and c["ms"] - keep[-1]["ms"] < 350:
                if c["x"][0] > keep[-1]["x"][0]:
                    keep[-1] = c
                continue
            keep.append(c)
        return keep

    def first_touch(self, j, g0):
        """How much the shooter had the puck before his release (a one-timer: not at all): the puck's speed coming in, its
        distance from where it was 8-25 frames before, the carrier map on him, the passing marks, the marks' lead."""
        t0 = self.ms[j]
        back = [(k, self.puck[k]) for k in self.span(t0 - 450, t0 - 30) if self.puck[k]]
        spd = [math.dist(b[1], a[1]) / max(self.rs[b[0]]["n"] - self.rs[a[0]]["n"], 1) for a, b in zip(back, back[4:])]
        me = self.who[j] or (*self.puck[j], False)
        on = [k for k in self.span(t0 - 450, t0 - 60) if self.who[k] and math.dist(self.who[k][:2], self.puck[k] or (999, 999)) < 26]
        mine = sum(math.dist(self.who[k][:2], me[:2]) < 4 + .16 * (t0 - self.ms[k]) ** 1.0 / 4 for k in on)
        pas = sum(max((q[2] for q in self.rs[k]["acts"][6]), default=0) for k in self.span(t0 - 900, t0 - 60))
        far = max((math.dist(b, self.puck[j]) for _, b in back), default=0)
        turn = 0
        if len(back) > 4 and len(spd) > 2:
            a, b = back[-5][1], back[-1][1]
            c = next((self.puck[k] for k in self.span(t0 + 60, t0 + 200) if self.puck[k]), b)
            turn = abs((math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0]) + math.pi) % (2 * math.pi) - math.pi)
        return [min(max(spd, default=0), 6), min(np.median(spd) if spd else 0, 5), min(far, 120) / 40, mine / max(len(on), 1), len(on) / 12,
                min(pas, 6), turn, min(self.rs[j]["n"] - self.rs[g0[0]]["n"], 24) / 8]

    def features(self, g, team, sign, vy, vx, p, vtop, w):
        j, t0 = p[3], self.ms[p[3]]
        cx = p[1] + vx * (sign * GOAL - p[2] * 1.0) / (vy * sign) if vy else 99
        d = (sign * GOAL - p[2]) * sign
        after = list(self.span(t0 + 120, t0 + 420))
        nxt = [self.team[k] for k in after if self.team[k] is not None]
        gol = any(self.who[k] and self.who[k][2] and self.team[k] == 1 - team for k in self.span(t0, t0 + 700))
        pas = sum(max((q[2] for q in self.rs[k]["acts"][6] if math.dist(q[:2], self.rs[k]["puck"][:2]) <= STICK), default=0) for k in self.span(t0 - 150, t0 + 60))
        stop = any(not self.rs[k].get("live", True) for k in self.span(t0 + 100, t0 + 1300)) or not list(self.span(t0 + 800, t0 + 1300))
        closest = min((abs(sign * GOAL - self.puck[k][1]) + .5 * abs(self.puck[k][0]) for k in self.span(t0, t0 + 700) if self.puck[k]), default=200)
        return [max(h[1][2] for h in g), min(len(g), 12) / 4, math.log1p(sum(h[1][2] for h in g)), min(w) / (max(w) + 1e-6), min(vy, 6), min(vtop, 6),
                min(abs(cx), 120) / 40, min(abs(vx), 5), min(d, 300) / 100, min(abs(p[1]), 110) / 50, float(d < 60), min(closest, 200) / 60,
                min(pas, 4), float(team in nxt and (1 - team) not in nxt), float(gol), float(stop), float(d < 0)]


def fit(X, y, l2=2.0, steps=400):
    X = np.asarray(X, float)
    mu, sd = X.mean(0), X.std(0) + 1e-6
    Z = np.c_[(X - mu) / sd, np.ones(len(X))]
    b = np.zeros(Z.shape[1])
    for _ in range(steps):                                     # Newton
        p = 1 / (1 + np.exp(-Z @ b))
        R = np.r_[np.full(len(b) - 1, l2), 1e-6]
        step = np.linalg.solve(Z.T @ (Z * (p * (1 - p))[:, None]) + np.diag(R), Z.T @ (p - y) + R * b)
        b -= step
        if abs(step).max() < 1e-6:
            break
    return lambda x: 1 / (1 + np.exp(-(np.c_[(np.asarray(x, float) - mu) / sd, np.ones(len(x))] @ b)))


def label(g, cs):
    used = set()
    for s in sorted(g.rec, key=lambda s: -(s["xg"] or 0)):
        best = min(((abs(c["ms"] - s["ms"]), i) for i, c in enumerate(cs) if i not in used and c["team"] == s["team"]), default=(9e9, None))
        if best[0] <= 600:
            used.add(best[1])
            cs[best[1]]["real"] = s
    for c in cs:
        c.setdefault("real", None)


def bot_truth(tl):
    from bot_frames import Caps
    c = Caps(tl["bot"])
    for n in tl["games"]:
        c.need(n)
    return c


def load(paths):
    S = []
    for p in paths:
        rows, tl = pickle.loads(Path(p).read_bytes())
        truth, gs = bot_truth(tl) if tl.get("bot") else RM.Truth(tl), []
        for gi in range(len(tl["games"])):
            g = Game(rows, tl, gi, truth)
            g.rec = [s for s in g.rec if g.ms[0] <= s["ms"] <= g.ms[-1]]
            g.cs = g.candidates()
            label(g, g.cs)
            gs.append(g)
        S.append(gs)
    return S


def report(S, extra=()):
    from lowload import gentle
    gentle()
    allr = []
    for si, gs in enumerate(S):
        tr = [c for sj, o in enumerate(S) if sj != si for g in o for c in g.cs] + [c for o in extra for g in o for c in g.cs]
        model = fit([c["x"] for c in tr], np.array([c["real"] is not None for c in tr], float))
        sh = [c for c in tr if c["real"] and c["real"]["kind"] in ("shot", "one-timer")]
        onet = fit([c["o"] for c in sh], np.array([c["real"]["kind"] == "one-timer" for c in sh], float))
        for g in gs:
            for c, p, q in zip(g.cs, model([c["x"] for c in g.cs]), onet([c["o"] for c in g.cs])):
                c["p"], c["one"] = float(p), float(q)
            E, V, F, W = (defaultdict(float) for _ in range(4))
            for s in g.rec:
                if s["kind"] in ("shot", "one-timer", "pass shot") and s["xg"] is not None:
                    E[s["team"]] += s["xg"]
                    V[s["team"]] += g.video_xg(s["ms"], s["team"], s["kind"], next(g.rs[j]["period"] for j in g.span(s["ms"] - 500, s["ms"] + 500)))
            for c in g.cs:
                c["xg"] = 0 if c["p"] < .05 else (
                    (1 - c["one"]) * g.video_xg(c["ms"], c["team"], "shot", c["period"]) + c["one"] * g.video_xg(c["ms"], c["team"], "one-timer", c["period"]))
                F[c["team"]] += c["xg"] * (c["p"] >= P_MIN)
                W[c["team"]] += c["xg"] * c["p"]
            allr.append((g, E, V, F, W))
            n = [c for c in g.cs if c["p"] >= P_MIN]
            print(f"{g.name}: exact {E[0]:.2f}-{E[1]:.2f}  given {V[0]:.2f}-{V[1]:.2f}  found {F[0]:.2f}-{F[1]:.2f}  weighted {W[0]:.2f}-{W[1]:.2f}; "
                  f"shots {sum(c['real'] is not None for c in n)} of {len(g.rec)}, false {sum(c['real'] is None for c in n)}", flush=True)
    C = [c for gs in S for g in gs for c in g.cs]
    rec = [s for gs in S for g in gs for s in g.rec]
    got = {id(c["real"]) for c in C if c["real"] and c["p"] >= P_MIN}
    loose = {id(c["real"]) for c in C if c["real"]}
    for nm, pick in (("attempts", lambda s: True), ("on goal", lambda s: s["result"] in ("save", "goal")), ("goals", lambda s: s["result"] == "goal"),
                     ("xG 0.3+", lambda s: (s["xg"] or 0) >= .3)):
        q = [s for s in rec if pick(s)]
        print(f"{nm}: found {sum(id(s) in got for s in q)} of {len(q)} (among the candidates {sum(id(s) in loose for s in q)})")
    k = [(c["one"] >= .5, c["real"]["kind"] == "one-timer") for c in C if c["real"] and c["p"] >= P_MIN and c["real"]["kind"] in ("shot", "one-timer")]
    print(f"kind right {sum(a == b for a, b in k)} of {len(k)}; one-timers called {sum(a for a, b in k)}, right {sum(a and b for a, b in k)} of {sum(b for a, b in k)}")
    fa = [c for c in C if not c["real"] and c["p"] >= P_MIN]
    print(f"false {len(fa)}, their xG {sum(c['xg'] for c in fa):.1f} of {sum(c['xg'] for c in C if c['p'] >= P_MIN):.1f}; candidates {len(C)}")
    for nm, k in (("given", 2), ("found", 3), ("weighted", 4)):
        te = [r[k][t] - r[1][t] for r in allr for t in (0, 1)]
        mg = [(r[1][0] - r[1][1], r[k][0] - r[k][1]) for r in allr]
        cl = [(a, b) for a, b in mg if abs(a) >= .5]
        print(f"{nm:9s} team error mean {np.abs(te).mean():.2f} max {np.abs(te).max():.2f} bias {np.mean(te):+.2f}; margin error {np.mean([abs(a - b) for a, b in mg]):.2f}; "
              f"wrong side {sum(a * b < 0 for a, b in cl)} of {len(cl)}")


if __name__ == "__main__":
    a = sys.argv[1:]                                           # --extra DIR: bot games' reads added to every fit, never scored
    ex = a[a.index("--extra") + 1] if "--extra" in a else None
    report(load([x for x in a if x not in ("--extra", ex)]), load(sorted(Path(ex).glob("*.pkl"))) if ex else ())
