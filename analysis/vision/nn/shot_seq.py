"""Shots from the video read by a small sequence network (2026-12-02): a 1D convolution network over what the video network
(train_v2.py, v8) saved for each picture, about 1.2 s (real) each side of every moment. For each team it gives the chance that a
shot is released now, its kind and its xG. It replaces shots_xg.py's candidate rules, which needed a shooting mark with the puck in
the same picture. Taught on the bot's games (bot_frames.py) and the people's games of the other series; tested on each series left out.

feats READS.pkl|DIR ... OUT      each game's features (OUT/<game>.npz), 30 a second, turned so the team attacks up
train FEATS RES [SEEDS] [--no-bot|--no-people]   leave one series out; RES/<series>_<seed>.pt and the test games' outputs (RES/out.pkl)
report FEATS RES READS.pkl ...    against the recordings and the rules' ladder (team error, margin error, wrong side)"""
import json
import math
import pickle
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[2] / "tools"), str(HERE.parents[1] / "scoring_map")]
STEP = 1000 / 30
KINDS = ("shot", "one-timer", "pass shot")
GOAL = 256


def game_feats(g, SF):
    """(T, 2 teams, F) features and the shots: each in the team's own frame (it attacks up)."""
    t0, t1 = g.ms[0], g.ms[-1]
    T = int((t1 - t0) / STEP) + 1
    X, live, per = [], np.zeros(T, bool), np.zeros(T, int)
    ms = np.asarray(g.ms)
    at = np.searchsorted(ms, t0 + STEP * np.arange(T))
    at = np.clip(at, 1, len(ms) - 1)
    grid = t0 + STEP * np.arange(T)
    at = np.where(abs(ms[at - 1] - grid) <= abs(ms[at] - grid), at - 1, at)
    ok = abs(ms[at] - grid) <= 40
    pk = np.zeros((T, 3))
    for s in range(T):
        j = at[s]
        if ok[s] and g.puck[j]:
            pk[s] = 1, *g.puck[j]
    out = np.zeros((T, 2, 46), np.float32)
    for s in range(T):
        if not ok[s]:
            continue
        j = at[s]
        r = g.rs[j]
        per[s], live[s] = r["period"], r.get("live", True)
        if r["period"] > 3:
            continue
        mk = [(*g.rink(j, m), m[2], m[3] > 1, g.home.get((j, k))) for k, m in enumerate(r["marks"])]
        net = {a: (r["gbest"][a][2], *g.rink(j, r["gbest"][a])) for a in (2, 3)} if "gbest" in r else {}
        q = r["puck"]
        px, py = g.rink(j, q)
        acts = {}
        for a in (5, 6):
            best = [0, 0, 0, 0, 0]                                         # score, team home, away; off the puck; count
            for m in r["acts"].get(a, []):
                d = min(math.dist(m[:2], q[:2]), 99)
                k = min(range(len(r["marks"])), key=lambda k: math.dist(r["marks"][k][:2], m[:2]), default=None)
                h = g.home.get((j, k)) if k is not None and math.dist(r["marks"][k][:2], m[:2]) < 14 else None
                if m[2] > best[0]:
                    best[0], best[3] = m[2], d
                if h is not None:
                    best[1 if h else 2] = max(best[1 if h else 2], m[2] * (1 if d < 30 else .5))
                best[4] += 1
            acts[a] = best
        for team in (0, 1):
            sg = SF.attack_sign(team == 0, r["period"])
            f = []
            f += [float(live[s]), q[2], pk[s, 0], px * sg / 60 * pk[s, 0], (GOAL - py * sg) / 100 * pk[s, 0]]
            for lag in (2, 4, 8):                                          # the puck's movement, back and ahead
                for d in (-lag, lag):
                    u = s + d
                    if 0 <= u < T and pk[u, 0] and pk[s, 0]:
                        f += [(pk[u, 1] - pk[s, 1]) * sg / d / 8, (pk[u, 2] - pk[s, 2]) * sg / d / 8]
                    else:
                        f += [0, 0]
            own = [m for m in mk if m[4] is not None and m[4] == (team == 0)]
            opp = [m for m in mk if m[4] is not None and m[4] != (team == 0)]
            for side, n in ((own, 2), (opp, 2)):
                sk = sorted((m for m in side if not m[3]), key=lambda m: math.dist(m[:2], (px, py)))[:n] if pk[s, 0] else []
                for m in sk:
                    f += [1, (m[0] - px) * sg / 40, (m[1] - py) * sg / 40]
                f += [0, 0, 0] * (n - len(sk))
            c, tm = r["carrier"], g.team[j]
            f += [c[2], float(tm == team), float(tm == 1 - team), float(bool(g.who[j] and g.who[j][2]))]
            for a in (5, 6):
                b = acts[a]
                f += [b[0], b[1 + team], b[2 - team], min(b[3], 40) / 20 if b[0] else 2]
            gl = GOAL * sg                                                 # the goalie attacked
            b = net.get(2 if sg > 0 else 3)
            if b and b[0] >= .08 and abs(b[1]) < 60 and abs(b[2] - gl) < 90:
                f += [b[0], b[1] * sg / 20, (GOAL - b[2] * sg) / 20]
            else:
                f += [0, 0, 0]
            f += [float(ok[s]), 0]
            assert len(f) == 5 + 12 + 12 + 4 + 8 + 3 + 2, len(f)
            out[s, team] = f
    sh = [(s["ms"], s["team"], KINDS.index(s["kind"]) if s["kind"] in KINDS else 3, -1 if s["xg"] is None else s["xg"],
           s["result"] in ("save", "goal"), s["result"] == "goal") for s in g.rec]
    return out, live, per, np.array(sh, float).reshape(-1, 6), t0


def feats(paths, out):
    import rink_mosaic as RM
    import shot_finder as SF
    import shots_xg as S
    from lowload import breathe
    out.mkdir(parents=True, exist_ok=True)
    for p in paths:
        for q in sorted(p.glob("*.pkl")) if p.is_dir() else [p]:
            rows, tl = pickle.loads(q.read_bytes())
            if all((out / f"{n}.npz").exists() for n in tl["games"]):
                continue
            truth = S.bot_truth(tl) if tl.get("bot") else RM.Truth(tl)
            for gi, n in enumerate(tl["games"]):
                g = S.Game(rows, tl, gi, truth)
                g.rec = [s for s in g.rec if g.ms[0] <= s["ms"] <= g.ms[-1]]
                X, live, per, sh, t0 = game_feats(g, SF)
                np.savez_compressed(out / f"{n}.npz", X=X, live=live, per=per, sh=sh, t0=t0, series="bot" if tl.get("bot") else q.stem)
                print(n, X.shape, "shots", len(sh), "xG", round(sh[sh[:, 3] >= 0, 3].sum(), 2), flush=True)
                breathe()


def load(folder):
    G = {}
    for p in sorted(folder.glob("*.npz")):
        z = np.load(p)
        G[p.stem] = {k: z[k] for k in ("X", "live", "per", "sh")} | dict(t0=float(z["t0"]), series=str(z["series"]))
    return G


def net(F=46, W=96):
    import torch.nn as nn

    class Block(nn.Module):
        def __init__(self, d):
            super().__init__()
            self.f = nn.Sequential(nn.Conv1d(W, W, 3, padding=d, dilation=d), nn.BatchNorm1d(W), nn.GELU(), nn.Dropout(.1), nn.Conv1d(W, W, 1))

        def forward(self, x):
            return x + self.f(x)
    return nn.Sequential(nn.Conv1d(F, W, 5, padding=2), nn.GELU(), *[Block(d) for d in (1, 2, 4, 8, 12, 6, 2, 1)], nn.BatchNorm1d(W), nn.GELU(), nn.Conv1d(W, 6, 1))


SIG = 1.2                                                                  # steps: the release's target is a bump this wide


def targets(g):
    """Per team and step: release bump, kind and xG at the nearest release, a mask (1 for what counts)."""
    T = len(g["X"])
    H, K, E, M = np.zeros((2, T), np.float32), np.full((2, T), -1), np.zeros((2, T), np.float32), np.ones((2, T), np.float32)
    M[:, g["per"] > 3] = 0
    for ms, t, k, x, *_ in g["sh"]:
        c, t = (ms - g["t0"]) / STEP, int(t)
        s = np.arange(max(0, int(c) - 6), min(T, int(c) + 8))
        if k == 3 or x < 0:                                                # an attempt without xG: neither way
            M[t, s] = 0
            continue
        b = np.exp(-.5 * ((s - c) / SIG) ** 2)
        up = b > H[t, s]
        H[t, s] = np.maximum(H[t, s], b)
        near = s[up & (b > .2)]
        K[t, near], E[t, near] = int(k), x
    return H, K, E, M


def train_one(tr, seed, steps, log=""):
    import torch
    import torch.nn.functional as Fn
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    m = net()
    opt = torch.optim.AdamW(m.parameters(), 2e-3, weight_decay=.02)
    sch = torch.optim.lr_scheduler.OneCycleLR(opt, 2e-3, total_steps=steps)
    D = [(g, targets(g)) for g in tr]
    w = np.array([len(g["X"]) * g.get("w", 1) for g in tr], float)
    w /= w.sum()
    L, B, run = 256, 48, []
    from lowload import breathe
    for st in range(steps):
        xs, hs, ks, es, ms = [], [], [], [], []
        for gi in rng.choice(len(D), B, p=w):
            g, (H, K, E, M) = D[gi]
            t, T = rng.integers(2), len(g["X"])
            good = g["sh"][g["sh"][:, 1] == t]
            a = int((good[rng.integers(len(good)), 0] - g["t0"]) / STEP) - int(rng.integers(20, L - 20)) if len(good) and rng.random() < .6 else int(rng.integers(0, max(T - L, 1)))
            a = min(max(a, 0), T - L)
            x = g["X"][a:a + L, t].copy()
            if rng.random() < .5:                                          # the rink's mirror
                x[:, MIRROR] *= -1
            drop = rng.random(L) < rng.choice([0, 0, .05, .15])            # a puck lost here and there, as in a video
            x[np.ix_(drop, range(1, 17))] = 0
            xs.append(x.T); hs.append(H[t, a:a + L]); ks.append(K[t, a:a + L]); es.append(E[t, a:a + L]); ms.append(M[t, a:a + L])
        x, h, k, e, mk = (torch.from_numpy(np.stack(v)) for v in (xs, hs, ks, es, ms))
        o = m(x)
        p = torch.sigmoid(o[:, 0])
        bce = Fn.binary_cross_entropy_with_logits(o[:, 0], h, reduction="none")
        hl = (bce * (h - p).abs().detach() ** 1.5 * mk).sum() / (h > .9).sum().clamp(min=1)
        on = (k >= 0) & (mk > 0)
        kl = Fn.cross_entropy(o[:, 1:4].transpose(1, 2)[on], k[on].long()) if on.any() else 0
        el = Fn.binary_cross_entropy_with_logits(o[:, 4][on], e[on]) if on.any() else 0
        loss = hl + .3 * kl + 1.0 * el
        opt.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(m.parameters(), 1)
        opt.step()
        sch.step()
        run.append((float(hl.detach()), float(kl), float(el)))
        if st % 300 == 299:
            print(log, st + 1, [round(v, 3) for v in np.mean(run[-300:], 0)], flush=True)
            breathe()
    return m.eval()


# the features that change sign in the rink's mirror: x of the puck, its movement, the players near it, the goalie
MIRROR = [3] + list(range(5, 17, 2)) + [18, 21, 24, 27] + [42]


def run_net(m, g):
    import torch
    with torch.no_grad():
        o = []
        for sgn in (1, -1):
            x = g["X"].copy()
            if sgn < 0:
                x[:, :, MIRROR] *= -1
            o.append(m(torch.from_numpy(x.transpose(1, 2, 0).copy())).numpy())
    return np.mean(o, 0)                                                   # (2 teams, 6, T)


def train(folder, res, seeds, bot=True, people=True, steps=2400):
    import torch
    from lowload import gentle
    gentle()
    torch.set_num_threads(3)
    res.mkdir(parents=True, exist_ok=True)
    G = load(folder)
    series = sorted({g["series"] for g in G.values()} - {"bot"})
    out = {}
    for s in series:
        tr = [g for g in G.values() if (g["series"] == "bot" and bot) or (people and g["series"] not in ("bot", s))]
        for g in tr:
            g["w"] = 1 if g["series"] == "bot" else 2
        for seed in range(seeds):
            m = train_one(tr, seed, steps, f"{s} {seed}")
            torch.save(m.state_dict(), res / f"{s}_{seed}.pt")
            for n, g in G.items():
                if g["series"] == s:
                    out.setdefault(n, []).append(run_net(m, g))
        (res / "out.pkl").write_bytes(pickle.dumps(out))


def peaks(o, g, low=.05):
    """Releases in a game's output: [ms, team, p, kind probabilities, xG], one within 0.35 s."""
    sig = lambda v: 1 / (1 + np.exp(-v))
    P = []
    for t in (0, 1):
        p = sig(o[t, 0])
        for s in np.argsort(-p):
            if p[s] < low:
                break
            if g["per"][s] > 3 or any(q[1] == t and abs(q[5] - s) < 10 for q in P):
                continue
            a = slice(max(0, s - 2), s + 3)
            c = float((p[a] * np.arange(a.start, a.start + len(p[a]))).sum() / p[a].sum())
            k = np.exp(o[t, 1:4, s] - o[t, 1:4, s].max())
            P.append((g["t0"] + c * STEP, t, float(p[s]), k / k.sum(), float(sig(o[t, 4, s])), s))
    return sorted(P, key=lambda q: q[0])


def match(P, sh, win=600):
    """Each recorded shot (biggest xG first) to the nearest release of its team."""
    used = {}
    for i in np.argsort(-sh[:, 3]):
        if sh[i, 2] == 3 or sh[i, 3] < 0:
            continue
        b = min(((abs(q[0] - sh[i, 0]), j) for j, q in enumerate(P) if j not in used and q[1] == sh[i, 1]), default=(9e9, 0))
        if b[0] <= win:
            used[b[1]] = i
    return used


def scores(name, V, E):
    V, E = np.array(V), np.array(E)
    e, mv, me = V - E, V[:, 0] - V[:, 1], E[:, 0] - E[:, 1]
    cl = abs(me) >= .5
    print(f"{name:46s} team error {abs(e).mean():.2f} bias {e.mean():+.2f} margin error {abs(mv - me).mean():.2f} wrong side {int((mv * me < 0)[cl].sum())} of {int(cl.sum())}")


def report(folder, res, reads=()):
    G, O = load(folder), pickle.loads((res / "out.pkl").read_bytes())
    R, tot, E = defaultdict(list), defaultdict(float), []
    cal, off, kr = [], [], []
    VG, keep = {}, {}
    if reads:
        import shots_xg as S
        from lowload import gentle
        gentle()
        for gs in S.load(reads):
            for g in gs:
                VG[g.name] = g
    for n, os_ in O.items():
        g, o = G[n], np.mean(os_, 0)
        P = peaks(o, g)
        real = [s for s in g["sh"] if s[2] < 3 and s[3] >= 0]
        E.append([sum(s[3] for s in real if s[1] == t) for t in (0, 1)])
        used = match(P, g["sh"])
        for j, q in enumerate(P):
            cal.append((q[2], j in used, q[4], g["sh"][used[j], 3] if j in used else 0))
        for lo in (.05, .3, .5):
            tot["shots"] += len(real) if lo == .05 else 0
            tot[f"found at {lo}"] += sum(P[j][2] >= lo for j in used)
            tot[f"false at {lo}"] += sum(q[2] >= lo and j not in used for j, q in enumerate(P))
        for j, i in used.items():
            if P[j][2] >= .3:
                off.append(abs(P[j][0] - g["sh"][i, 0]))
                kr.append((int(np.argmax(P[j][3])), int(g["sh"][i, 2])))
        R["chance x its own xG, all"].append([sum(q[2] * q[4] for q in P if q[1] == t) for t in (0, 1)])
        R["its own xG, chance 0.3 and over"].append([sum(q[4] for q in P if q[1] == t and q[2] >= .3) for t in (0, 1)])
        R["its own xG, only the real shots found"].append([sum(P[j][4] for j in used if P[j][1] == t) for t in (0, 1)])
        keep[n] = [P, used, [q[4] for q in P], E[-1], None]
        if n in VG:
            v = VG[n]
            ph = [(1 - q[3][1]) * v.video_xg(q[0], q[1], "shot", int(g["per"][q[5]])) + q[3][1] * v.video_xg(q[0], q[1], "one-timer", int(g["per"][q[5]]))
                  if q[2] >= .1 else 0 for q in P]
            keep[n][4] = [(1 - q[3][1]) * v.video_xg(q[0], q[1], "shot", int(g["per"][q[5]])) + q[3][1] * v.video_xg(q[0], q[1], "one-timer", int(g["per"][q[5]])) for q in P]
            R["chance x played-out xG"].append([sum(q[2] * x for q, x in zip(P, ph) if q[1] == t) for t in (0, 1)])
            R["chance x mean of both"].append([sum(q[2] * (x + q[4]) / 2 for q, x in zip(P, ph) if q[1] == t) for t in (0, 1)])
    # the chance corrected (real or not by its logit) and one factor for what is missed, both from the other series' games
    from shots_xg import fit
    lg = lambda q: math.log(q[2] / (1 - q[2] + 1e-6))
    for nm, kx in (("its own xG", 2), ("played-out xG", 4), ("mean of both", 5)):
        if not VG and kx > 2:
            continue
        xs = lambda k: keep[k][kx] if kx < 5 else [(a + b) / 2 for a, b in zip(keep[k][2], keep[k][4])]
        for n in O:
            oth = [k for k in O if G[k]["series"] != G[n]["series"]]
            f = fit([[lg(q)] for k in oth for q in keep[k][0]], np.array([j in keep[k][1] for k in oth for j in range(len(keep[k][0]))], float))
            val = lambda k: [sum(c * x for q, x, c in zip(keep[k][0], xs(k), f([[lg(q)] for q in keep[k][0]])) if q[1] == t) for t in (0, 1)]
            c = sum(map(sum, (keep[k][3] for k in oth))) / sum(map(sum, (val(k) for k in oth)))
            R[f"corrected on the other series: {nm}"].append([c * v for v in val(n)])
    print(f"{len(O)} games:", dict(tot))
    off = np.array(off)
    print("release off, ms: median", round(np.median(off)), "over 50:", f"{(off > 50).mean():.0%}", "over 100:", f"{(off > 100).mean():.0%}", "; kind right", sum(a == b for a, b in kr), "of", len(kr),
          "; one-timers right", sum(a == b == 1 for a, b in kr), "of", sum(b == 1 for a, b in kr))
    c = np.array(cal, float)
    for a, b in ((.05, .2), (.2, .4), (.4, .6), (.6, .8), (.8, 1.01)):
        q = c[(c[:, 0] >= a) & (c[:, 0] < b)]
        if len(q):
            print(f"   chance {a}-{b}: {len(q)} releases, real {q[:, 1].mean():.2f}; their xG read {q[q[:, 1] > 0, 2].mean():.3f}, recorded {q[q[:, 1] > 0, 3].mean():.3f}")
    r = c[c[:, 1] > 0]
    print("   xG of the shots found, correlation", round(np.corrcoef(r[:, 2], r[:, 3])[0, 1], 2))
    print("recorded xG a team", round(np.mean(E), 2))
    scores("(nothing read: the average for every team)", np.full((len(E), 2), np.mean(E)), E)
    for k, v in R.items():
        scores(k, v, E)


if __name__ == "__main__":
    a = [x for x in sys.argv[2:] if not x.startswith("--")]
    if sys.argv[1] == "feats":
        from lowload import gentle
        gentle()
        feats([Path(x) for x in a[:-1]], Path(a[-1]))
    elif sys.argv[1] == "train":
        train(Path(a[0]), Path(a[1]), int(a[2]) if len(a) > 2 else 1, "--no-bot" not in sys.argv, "--no-people" not in sys.argv)
    else:
        report(Path(a[0]), Path(a[1]), [Path(x) for x in a[2:]])
