"""The video network, second version (2026-12-01): no home / away from colours (the user's rule: custom ROMs don't keep
"white = home"). The network marks what the picture shows and which players share a uniform; which group is home is
settled from the game afterwards (video_test2.py).

Outputs at half the frame (112 x 128):
- heat maps: 0 the puck, 1 skaters (either team), 2 a goalie at the top net (his Y > 0), 3 a goalie at the bottom net,
  4 the carrier's feet (empty when the puck is loose). The net a goalie keeps is geometry (his place, the net's look,
  which way he faces), not colour. In periods 1 and 3 the home goalie keeps the bottom net, in period 2 the top
  (checked on the first batch's labels: period 1 all 5,390 frames, period 2 92%).
- a 2-number "uniform" value per pixel, read at each player's feet and trained as an associative embedding: a team's
  players pulled to their team's mean, the two teams' means pushed apart (exp(-d^2 / 2)). It learns only same or
  different, never which team.
Training shake-ups so colours can't be leaned on: the three colour channels swapped at random (two frames in three),
the picture mirrored left-right half the time (the rink is symmetric that way; the nets stay top and bottom).

Data: several frame folders (gen_frames.py --shift), each with its held-out games; black fades left out
(train_trial.BLANK). Scored on the held-out games: the puck within 6 px, players found within 8 px (either class),
the goalie's net right, and the grouping (each frame's marks split in two by their values: the share of marks on the
right side, the better of the two ways round).

--recolour P: that share of training frames has every palette colour of its chunk replaced by a random one (the
channel swap otherwise), so a uniform can't be memorised; --init MODEL.pt starts from saved weights.

python train_v2.py OUT_DIR --data DIR:HELD,HELD,... [--data ...] [--test DIR] [--minutes M] [--batch B] [--recolour P]
    [--init MODEL.pt] [--score MODEL.pt]"""
import argparse
import glob
import json
import math
import os
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scoring_map"))
import lowload  # noqa: E402
import train_trial as T  # noqa: E402

H, W, S, HH, WW = T.H, T.W, T.S, T.HH, T.WW
NCLS, EMB = 7, 2
NP = 13          # records 0-11 and the puck
NPTS = NP + 1 + 12   # + the carrier, + each player again when he is shooting or passing
SHOOT_ANIMS = {0x07FC, 0x092E}   # Genesis ACTIONS: shoot (wrist), shoot (slap / one-timer)
PASS_ANIMS = {0x0718, 0x078A}
GOALIE_MOVES = {0x02F4, 0x03D8, 0x0250, 0x02A2, 0x0366, 0x01EC, 0x021E, 0x148E, 0x14C0, 0x0146, 0x0178}


def points(g, rec):
    """(NPTS, 2) screen points, (NPTS,) classes (-1 none), (NPTS,) team 0 / 1 (-1 none). Slots 0-11 the players, 12
    the puck, 13 the carrier (class 4), 14-25 a player again in a shooting (class 5) or passing (class 6) animation
    (2026-12-02, v6: the release seen in the shooter, as the hand-built reader found shots)."""
    hp, vp = g[3], g[4]
    pts = np.zeros((NPTS, 2), np.float32)
    cls = np.full(NPTS, -1, np.int64)
    team = np.full(NPTS, -1, np.int64)
    for j, k in enumerate(list(range(12)) + [14]):
        x, y = rec[k, 0] - hp + 128, 107 - rec[k, 1] + vp - rec[k, 2]
        pts[j] = x, y
        if not (0 <= x < W and 0 <= y < H):
            continue
        if k == 14:
            cls[j] = 0
            continue
        pos = rec[k, 8]
        if pos == 255:
            continue
        cls[j] = (2 if rec[k, 1] > 0 else 3) if pos == 0 else 1
        team[j] = 0 if k < 6 else 1
    if rec[14, 11] == 0 and 0 <= rec[14, 12] < 12 and cls[rec[14, 12]] >= 1:
        c = rec[14, 12]
        pts[NP], cls[NP], team[NP] = pts[c], 4, team[c]
    for k in range(12):
        if cls[k] >= 1:
            a = int(rec[k, 7]) & 0xFFFF
            act = 5 if a in SHOOT_ANIMS else 6 if a in PASS_ANIMS else -1
            if act > 0:
                pts[NP + 1 + k], cls[NP + 1 + k], team[NP + 1 + k] = pts[k], act, team[k]
    return pts, cls, team


_grid = {}


def heat(pts, cls):
    """(B, NCLS, HH, WW) targets (train_trial.heat with NCLS classes)."""
    dev = pts.device
    if dev not in _grid:
        yy, xx = torch.meshgrid(torch.arange(HH, device=dev), torch.arange(WW, device=dev), indexing="ij")
        _grid[dev] = (yy.float(), xx.float())
    yy, xx = _grid[dev]
    cx = torch.clamp(torch.div(pts[..., 0], S, rounding_mode="floor"), 0, WW - 1)
    cy = torch.clamp(torch.div(pts[..., 1], S, rounding_mode="floor"), 0, HH - 1)
    d2 = (xx[None, None] - cx[..., None, None]) ** 2 + (yy[None, None] - cy[..., None, None]) ** 2
    g = torch.exp(-d2 / (2 * T.SIGMA ** 2))
    oh = F.one_hot(cls.clamp(min=0), NCLS).float() * (cls >= 0).float()[..., None]
    return (g[:, :, None] * oh[..., None, None]).amax(1)


def load_init(model, path):
    """Weights from an earlier version; a head with fewer outputs fills the first channels (the new ones start fresh)."""
    sd = torch.load(path)
    own = model.state_dict()
    for k, v in sd.items():
        if k in own and own[k].shape != v.shape and own[k].dim() == v.dim() and own[k].shape[0] > v.shape[0]:
            w = own[k].clone()
            w[:v.shape[0]] = v
            sd[k] = w
    model.load_state_dict(sd)


class Frames(torch.utils.data.IterableDataset):
    def __init__(self, files, open_chunks=3, per_chunk=160, recolour=0.0, acts=0.0, moves=0.0):
        self.files, self.open_chunks, self.per_chunk, self.recolour, self.acts, self.moves = files, open_chunks, per_chunk, recolour, acts, moves

    def __iter__(self):
        lowload.gentle()
        wi = torch.utils.data.get_worker_info()
        rnd = random.Random((wi.id if wi else 0) * 7919 + int(time.time()))
        live = []
        while True:
            while len(live) < self.open_chunks:
                pix, lut, g, rec, ok = T.load_chunk(rnd.choice(self.files))
                if ok:
                    # frames with a player shooting / passing (2026-12-02: 4.8% hold a shooter, the marks stayed unsure)
                    a = rec[:, :12, 7] & 0xFFFF
                    on = rec[:, :12, 8] != 255
                    sh = (np.isin(a, list(SHOOT_ANIMS)) & on).any(1)
                    ps = (np.isin(a, list(PASS_ANIMS)) & on).any(1)
                    # a goalie diving, skating out, stacking or swinging (people's goalies do 4 times as often as the
                    # computer's, and on the shots that score: v7 missed them)
                    gm = (np.isin(a, list(GOALIE_MOVES)) & (rec[:, :12, 8] == 0)).any(1)
                    live.append([pix, lut, g, rec, ok, self.per_chunk, [i for i in ok if sh[i]], [i for i in ok if ps[i]],
                                 [i for i in ok if gm[i]]])
            c = rnd.randrange(len(live))
            pix, lut, g, rec, ok, _, shots, passes, moves = live[c]
            u = rnd.random()
            i = rnd.choice(shots if u < self.acts * 0.7 and shots else passes if u < self.acts and passes
                           else moves if self.acts <= u < self.acts + self.moves and moves else ok)
            pts, cls, team = points(g[i], rec[i])
            x = pix[i - 2:i + 1]
            lt = lut
            if rnd.random() < self.recolour:
                # every palette colour of the chunk given a new random colour (2026-12-01: v2's grouping learnt the
                # uniforms it saw, 68% on an unseen ROM): only "these pixels share a colour" survives
                lt = np.array([[rnd.randrange(8) for _ in range(3)] for _ in range(256)], np.uint8)
            elif rnd.random() < 2 / 3:
                lt = lut[:, rnd.sample(range(3), 3)]
            if rnd.random() < 0.5:
                x = x[:, :, ::-1]
                pts = pts.copy()
                pts[:, 0] = W - 1 - pts[:, 0]
            live[c][5] -= 1
            if live[c][5] <= 0:
                live.pop(c)
            yield (torch.from_numpy(np.ascontiguousarray(x)), torch.from_numpy(np.ascontiguousarray(lt)),
                   torch.from_numpy(pts), torch.from_numpy(cls), torch.from_numpy(team))


class Net(T.UNet):
    def __init__(self):
        super().__init__()
        c1 = self.head[0].in_channels
        self.head = nn.Sequential(nn.Conv2d(c1, c1, 3, padding=1), nn.ReLU(inplace=True), nn.Conv2d(c1, NCLS, 1))
        nn.init.constant_(self.head[-1].bias, -2.19)
        self.emb = nn.Sequential(nn.Conv2d(c1, c1, 3, padding=1), nn.ReLU(inplace=True), nn.Conv2d(c1, EMB, 1))

    def forward(self, x):
        e0 = self.e0(x)
        e1 = self.e1(F.max_pool2d(e0, 2))
        e2 = self.e2(F.max_pool2d(e1, 2))
        e3 = self.e3(F.max_pool2d(e2, 2))
        e4 = self.e4(F.max_pool2d(e3, 2))
        up = lambda a, b: torch.cat([F.interpolate(a, size=b.shape[-2:], mode="nearest"), b], 1)
        d = self.d3(up(e4, e3))
        d = self.d2(up(d, e2))
        d = self.d1(up(d, e1))
        return torch.sigmoid(self.head(d)), self.emb(d)


def emb_loss(emb, pts, cls, team):
    """Associative embedding over the players (records 0-11 with a class 1-3)."""
    B = emb.shape[0]
    p, c, t = pts[:, :12], cls[:, :12], team[:, :12]
    cx = torch.clamp(torch.div(p[..., 0], S, rounding_mode="floor"), 0, WW - 1).long()
    cy = torch.clamp(torch.div(p[..., 1], S, rounding_mode="floor"), 0, HH - 1).long()
    flat = emb.float().flatten(2)                                              # (B, EMB, HH*WW)
    e = torch.gather(flat, 2, (cy * WW + cx)[:, None, :].expand(B, EMB, 12)).transpose(1, 2)   # (B, 12, EMB)
    m = ((c >= 1) & (c <= 3)).float()
    mh, ma = m * (t == 0).float(), m * (t == 1).float()
    nh, na = mh.sum(1, keepdim=True), ma.sum(1, keepdim=True)
    muh = (e * mh[..., None]).sum(1) / nh.clamp(min=1)
    mua = (e * ma[..., None]).sum(1) / na.clamp(min=1)
    mu = torch.where((t == 0)[..., None], muh[:, None], mua[:, None])
    pull = ((e - mu) ** 2).sum(-1).mul(m).sum() / m.sum().clamp(min=1)
    both = ((nh > 0) & (na > 0)).float().squeeze(1)
    push = (torch.exp(-((muh - mua) ** 2).sum(-1) / 2) * both).sum() / both.sum().clamp(min=1)
    return pull + push


def two_groups(v):
    """Split points (N, EMB) in two: the farthest pair as seeds, then a few rounds of 2-means. Returns labels 0 / 1."""
    v = np.asarray(v, np.float32)
    if len(v) < 2:
        return np.zeros(len(v), int)
    d = ((v[:, None] - v[None]) ** 2).sum(-1)
    a, b = np.unravel_index(np.argmax(d), d.shape)
    ca, cb = v[a], v[b]
    for _ in range(5):
        lab = (((v - cb) ** 2).sum(-1) < ((v - ca) ** 2).sum(-1)).astype(int)
        if lab.all() or not lab.any():
            break
        ca, cb = v[lab == 0].mean(0), v[lab == 1].mean(0)
    return lab


def marks_with_emb(hm, em):
    """Player marks (x, y, score, class 1-3) with their uniform values."""
    out = []
    for c in (1, 2, 3):
        for x, y, s in T.peaks(hm[c], 0.3):
            cx, cy = int((x - 0.5) / S), int((y - 0.5) / S)
            out.append((x, y, s, c, em[:, cy, cx].tolist()))
    return out


@torch.no_grad()
def evaluate(model, files, dev, every=6, limit=None):
    model.eval()
    puck = [0, 0]
    found = [0, 0, 0]          # labels matched, labels, marks
    gnet = [0, 0]              # goalie marks matched to a goalie label: the net right
    grp = [0, 0]               # marks matched to labelled players: on the right side of the frame's split
    car = [0, 0]
    act = {5: [0, 0, 0], 6: [0, 0, 0]}        # labels found, labels, marks
    n = 0
    for f in files:
        pix, lut, g, rec, ok = T.load_chunk(f)
        idxs = ok[::every]
        for b0 in range(0, len(idxs), 32):
            bi = idxs[b0:b0 + 32]
            x = torch.from_numpy(np.stack([pix[i - 2:i + 1] for i in bi])).to(dev)
            lt = torch.from_numpy(np.repeat(lut[None], len(bi), 0)).to(dev)
            with torch.autocast("cuda", dtype=torch.bfloat16):
                hm, em = model(T.to_input(x, lt))
            hm, em = hm.float().cpu(), em.float().cpu()
            for k, i in enumerate(bi):
                pts, cls, team = points(g[i], rec[i])
                if cls[12] == 0:
                    py, px = divmod(torch.argmax(hm[k, 0]).item(), WW)
                    puck[0] += math.hypot(S * px + 0.5 - pts[12, 0], S * py + 0.5 - pts[12, 1]) <= 6
                    puck[1] += 1
                ms = marks_with_emb(hm[k], em[k])
                found[2] += len(ms)
                used, pairs = set(), []
                for j in range(12):
                    if not 1 <= cls[j] <= 3:
                        continue
                    found[1] += 1
                    bd, bt = min(((math.hypot(m[0] - pts[j, 0], m[1] - pts[j, 1]), t) for t, m in enumerate(ms) if t not in used),
                                 default=(99, None))
                    if bd <= 8:
                        used.add(bt)
                        found[0] += 1
                        pairs.append((bt, j))
                        if cls[j] in (2, 3) and ms[bt][3] in (2, 3):
                            gnet[0] += ms[bt][3] == cls[j]
                            gnet[1] += 1
                if len(ms) >= 2 and pairs:
                    lab = two_groups([m[4] for m in ms])
                    right = sum(lab[t] == team[j] for t, j in pairs)
                    grp[0] += max(right, len(pairs) - right)
                    grp[1] += len(pairs)
                if cls[NP] == 4 and len(ms) >= 2:
                    lab = two_groups([m[4] for m in ms])
                    pr = [(t, j) for t, j in pairs]
                    if pr:
                        right = sum(lab[t] == team[j] for t, j in pr)
                        flip = right < len(pr) - right
                        cy, cx = divmod(torch.argmax(hm[k, 4]).item(), WW)
                        q = (S * cx + 0.5, S * cy + 0.5)
                        t = min(range(len(ms)), key=lambda t: math.hypot(ms[t][0] - q[0], ms[t][1] - q[1]))
                        car[0] += (lab[t] ^ flip) == team[NP]
                        car[1] += 1
                for c in (5, 6):                         # shooting / passing players found
                    lab_pts = [pts[NP + 1 + j] for j in range(12) if cls[NP + 1 + j] == c]
                    prs = T.peaks(hm[k, c], 0.3)
                    hitp = sum(1 for p in lab_pts if any(math.hypot(q[0] - p[0], q[1] - p[1]) <= 8 for q in prs))
                    act[c][0] += hitp
                    act[c][1] += len(lab_pts)
                    act[c][2] += len(prs)
            n += len(bi)
        if limit and n >= limit:
            break
    model.train()
    pc = lambda a, b: round(100 * a / b, 1) if b else None
    return {"frames": n, "puck_within6": [pc(*puck), puck[1]], "players_found": pc(found[0], found[1]),
            "marks_right": pc(found[0], found[2]), "goalie_net_right": [pc(*gnet), gnet[1]],
            "grouping_right": [pc(*grp), grp[1]], "carrying_team_right (frame's grouping)": [pc(*car), car[1]],
            "shooting_found": [pc(act[5][0], act[5][1]), act[5][1]], "shooting_marks_right": pc(act[5][0], act[5][2]),
            "passing_found": [pc(act[6][0], act[6][1]), act[6][1]], "passing_marks_right": pc(act[6][0], act[6][2])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--data", action="append", default=[])
    ap.add_argument("--test", action="append", default=[])
    ap.add_argument("--minutes", type=float, default=25)
    ap.add_argument("--batch", type=int, default=24)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--emb-weight", type=float, default=1.0)
    ap.add_argument("--eval-limit", type=int, default=None)
    ap.add_argument("--score", default=None)
    ap.add_argument("--recolour", type=float, default=0.0, help="share of frames with every palette colour randomised")
    ap.add_argument("--acts", type=float, default=0.0, help="share of frames picked for a shooter (70%%) or passer (30%%)")
    ap.add_argument("--moves", type=float, default=0.0, help="share of frames picked for a goalie on the move")
    ap.add_argument("--init", default=None, help="start from these weights")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tr, held = [], {}
    for spec in a.data:
        d, _, hs = spec.rpartition(":")                  # the last colon: a Windows drive letter has one too
        if not d or not all(x.strip().isdigit() for x in hs.split(",") if x):
            d, hs = spec, ""
        hset = {int(x) for x in hs.split(",") if x}
        fs = sorted(glob.glob(os.path.join(os.path.expanduser(d), "g*_*.npz")))
        tr += [f for f in fs if int(Path(f).name[1:5]) not in hset]
        held[Path(d).name] = [f for f in fs if int(Path(f).name[1:5]) in hset]
    for d in a.test:
        held[Path(d).name + " (unseen ROM)"] = sorted(glob.glob(os.path.join(os.path.expanduser(d), "g*_*.npz")))
    print(f"training chunks {len(tr)}; held out " + ", ".join(f"{k} {len(v)}" for k, v in held.items()), flush=True)
    dev = torch.device("cuda")
    torch.backends.cudnn.benchmark = True
    model = Net().to(dev).to(memory_format=torch.channels_last)
    print(f"weights {sum(p.numel() for p in model.parameters()) / 1e6:.2f} M", flush=True)
    if a.score:
        model.load_state_dict(torch.load(a.score))
    else:
        if a.init:
            load_init(model, a.init)
        opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=1e-4)
        dl = torch.utils.data.DataLoader(Frames(tr, recolour=a.recolour, acts=a.acts, moves=a.moves), batch_size=a.batch, num_workers=a.workers, pin_memory=True,
                                         persistent_workers=True, prefetch_factor=4)
        Tm = a.minutes * 60
        t0 = time.time()
        step, seen, run_h, run_e = 0, 0, 0.0, 0.0
        for x, lt, pts, cls, team in dl:
            el = time.time() - t0
            if el >= Tm:
                break
            lr = a.lr * min(1.0, el / 30) * 0.5 * (1 + math.cos(math.pi * el / Tm))
            for gp in opt.param_groups:
                gp["lr"] = lr
            x, lt, pts, cls, team = (t.to(dev, non_blocking=True) for t in (x, lt, pts, cls, team))
            gt = heat(pts, cls)
            with torch.autocast("cuda", dtype=torch.bfloat16):
                hm, em = model(T.to_input(x, lt))
            lh = T.focal(hm, gt)
            le = emb_loss(em, pts, cls, team)
            loss = lh + a.emb_weight * le
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            step += 1
            seen += x.shape[0]
            run_h = 0.98 * run_h + 0.02 * lh.item() if step > 1 else lh.item()
            run_e = 0.98 * run_e + 0.02 * le.item() if step > 1 else le.item()
            if step % 200 == 0:
                print(f"{el / 60:5.1f} min  step {step}  frames {seen} ({seen / el:.0f}/s)  maps {run_h:.3f}  uniform {run_e:.3f}  lr {lr:.5f}", flush=True)
            if step % 2000 == 0:
                torch.save(model.state_dict(), out / "v2.pt")
        torch.save(model.state_dict(), out / "v2.pt")
        print(f"trained {step} steps, {seen} frames in {(time.time() - t0) / 60:.1f} min", flush=True)
    res = {k: evaluate(model, v, dev, limit=a.eval_limit) for k, v in held.items() if v}
    (out / ("score_result.json" if a.score else "v2_result.json")).write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1), flush=True)


if __name__ == "__main__":
    main()
