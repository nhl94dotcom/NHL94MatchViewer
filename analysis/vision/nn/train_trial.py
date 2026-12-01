"""The video network's trial training (2026-12-01): a small U-Net on gen_frames.py's frames, on the laptop's GPU.

Input: three frames in a row (t-2, t-1, t: every 2nd emulator frame, so 4 emulator frames apart at most), the Genesis
colour levels as 9 channels (r, g, b of each, 0-1), 224 x 256. Output: five heat maps at half the frame (112 x 128, a
cell 2 x 2 pixels): 0 the puck, 1 home skaters' feet, 2 away skaters' feet, 3 the goalies' feet, 4 the carrier's feet
(empty when the puck is loose). The targets are Gaussians (sigma 1 cell) at each label's cell, trained with CenterNet's
focal loss. Labels: the screen point of a record, x = X - Hpos + 128, y = 107 - Y + Vpos - Z (VIEWER_NOTES "A network
trained on the emulator's own frames"); the carrier from the puck's +$60 (0 carried) and +$61 (its record).

Games 0..N-4 train, the last three are held out. Training runs for MINUTES of wall time (the learning rate follows the
time), then the held-out frames are scored:
- the puck: the peak against the label, within 6 pixels (the hand-built reader: 31% on recordings), split by whether the
  puck sits on a skater's sprite (-20..+8 x, -20..+12 y round his feet) and by carried / loose;
- skaters and goalies: peaks over 0.3 (3 x 3 local maxima) matched to labels within 8 pixels: recall and precision;
- the carrier: carried or loose by the carrier map's peak over 0.3, and when carried, the carrying team (the labelled
  player nearest the peak) and the peak within 8 pixels.

Black frames (fades between scenes, which the game still flags as play: 6% of the first batch) are left out of both.

python train_trial.py FRAMES_DIR OUT_DIR [--minutes M] [--batch B] [--workers W] [--eval-limit N]
python train_trial.py FRAMES_DIR OUT_DIR --score MODEL.pt   (score a saved network on the held-out games only)"""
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

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scoring_map"))
import lowload

H, W, S = 224, 256, 2                 # frame, output stride
HH, WW = H // S, W // S
NCLS = 5
NPTS = 13                             # records 0-11 and the puck; the carrier is a copy of one of 0-11
SIGMA = 1.0                           # cells
BLANK = 0.02                          # a frame with fewer non-black pixels is a fade: left out of training and scoring


def chunk_files(d, games):
    return [f for f in sorted(glob.glob(os.path.join(d, "g*_*.npz"))) if int(Path(f).name[1:5]) in games]


def load_chunk(f):
    d = np.load(f)
    pal = d["pal"].astype(np.int32)
    lut = np.zeros((256, 3), np.uint8)
    lut[:len(pal)] = np.stack([(pal >> 6) & 7, (pal >> 3) & 7, pal & 7], -1)
    fr = d["frame"]
    pix = d["pix"]
    lit = (pal != 0)[pix].mean(axis=(1, 2)) >= BLANK      # fades between scenes still flag play: 6% of frames black
    ok = [i for i in range(2, len(fr)) if fr[i] - fr[i - 1] == 2 and fr[i - 1] - fr[i - 2] == 2 and lit[i - 2:i + 1].all()]
    return pix, lut, d["glob"], d["rec"], ok


def points(g, rec):
    """(NPTS + 1, 2) screen points (x, y) and (NPTS + 1,) classes (-1 none); the last is the carrier."""
    hp, vp = g[3], g[4]
    pts = np.zeros((NPTS + 1, 2), np.float32)
    cls = np.full(NPTS + 1, -1, np.int64)
    team = np.full(NPTS + 1, -1, np.int64)
    for j, k in enumerate(list(range(12)) + [14]):
        x, y = rec[k, 0] - hp + 128, 107 - rec[k, 1] + vp - rec[k, 2]
        pts[j] = x, y
        if not (0 <= x < W and 0 <= y < H):
            continue
        if k == 14:
            cls[j] = 0
        else:
            pos = rec[k, 8]
            if pos == 255:
                continue
            cls[j] = 3 if pos == 0 else (1 if k < 6 else 2)
            team[j] = 0 if k < 6 else 1
    if rec[14, 11] == 0 and 0 <= rec[14, 12] < 12:
        c = rec[14, 12]
        pts[NPTS] = pts[c]
        if cls[c] >= 0:
            cls[NPTS] = 4
            team[NPTS] = team[c]
    return pts, cls, team


class Frames(torch.utils.data.IterableDataset):
    """Endless random triples from the training chunks: each worker keeps a few chunks open and draws across them."""

    def __init__(self, files, open_chunks=3, per_chunk=160):
        self.files, self.open_chunks, self.per_chunk = files, open_chunks, per_chunk

    def __iter__(self):
        lowload.gentle()
        wi = torch.utils.data.get_worker_info()
        rnd = random.Random((wi.id if wi else 0) * 7919 + int(time.time()))
        live = []
        while True:
            while len(live) < self.open_chunks:
                pix, lut, g, rec, ok = load_chunk(rnd.choice(self.files))
                live.append([pix, lut, g, rec, ok, self.per_chunk])
            c = rnd.randrange(len(live))
            pix, lut, g, rec, ok, left = live[c]
            i = rnd.choice(ok)
            pts, cls, _ = points(g[i], rec[i])
            live[c][5] -= 1
            if live[c][5] <= 0:
                live.pop(c)
            yield torch.from_numpy(pix[i - 2:i + 1].copy()), torch.from_numpy(lut), torch.from_numpy(pts), torch.from_numpy(cls)


def to_input(idx, lut):
    """(B, 3, H, W) palette indices and (B, 256, 3) levels -> (B, 9, H, W) floats 0-1, on the GPU."""
    B = idx.shape[0]
    lv = lut.float() / 7.0
    x = lv[torch.arange(B, device=idx.device)[:, None, None, None], idx.long()]      # (B, 3, H, W, 3)
    return x.permute(0, 1, 4, 2, 3).reshape(B, 9, H, W).contiguous(memory_format=torch.channels_last)


_grid = {}


def heat(pts, cls):
    """(B, NCLS, HH, WW) targets: a Gaussian at each point's cell (exactly 1 there), the max where they overlap."""
    dev = pts.device
    if dev not in _grid:
        yy, xx = torch.meshgrid(torch.arange(HH, device=dev), torch.arange(WW, device=dev), indexing="ij")
        _grid[dev] = (yy.float(), xx.float())
    yy, xx = _grid[dev]
    cx = torch.clamp(torch.div(pts[..., 0], S, rounding_mode="floor"), 0, WW - 1)
    cy = torch.clamp(torch.div(pts[..., 1], S, rounding_mode="floor"), 0, HH - 1)
    d2 = (xx[None, None] - cx[..., None, None]) ** 2 + (yy[None, None] - cy[..., None, None]) ** 2
    g = torch.exp(-d2 / (2 * SIGMA ** 2))                                              # (B, P, HH, WW)
    oh = F.one_hot(cls.clamp(min=0), NCLS).float() * (cls >= 0).float()[..., None]     # (B, P, NCLS)
    return (g[:, :, None] * oh[..., None, None]).amax(1)


def focal(pred, gt):
    p = pred.float().clamp(1e-4, 1 - 1e-4)
    pos = gt.eq(1).float()
    neg = 1 - pos
    lp = torch.log(p) * (1 - p) ** 2 * pos
    ln = torch.log(1 - p) * p ** 2 * (1 - gt) ** 4 * neg
    return -(lp.sum() + ln.sum()) / pos.sum().clamp(min=1)


def block(i, o):
    return nn.Sequential(nn.Conv2d(i, o, 3, padding=1, bias=False), nn.BatchNorm2d(o), nn.ReLU(inplace=True),
                         nn.Conv2d(o, o, 3, padding=1, bias=False), nn.BatchNorm2d(o), nn.ReLU(inplace=True))


class UNet(nn.Module):
    def __init__(self, c=(24, 48, 96, 160, 224)):
        super().__init__()
        self.e0, self.e1, self.e2 = block(9, c[0]), block(c[0], c[1]), block(c[1], c[2])
        self.e3, self.e4 = block(c[2], c[3]), block(c[3], c[4])
        self.d3, self.d2, self.d1 = block(c[4] + c[3], c[3]), block(c[3] + c[2], c[2]), block(c[2] + c[1], c[1])
        self.head = nn.Sequential(nn.Conv2d(c[1], c[1], 3, padding=1), nn.ReLU(inplace=True), nn.Conv2d(c[1], NCLS, 1))
        nn.init.constant_(self.head[-1].bias, -2.19)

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
        return torch.sigmoid(self.head(d))


def peaks(hm, thr):
    """Local maxima over thr in one (HH, WW) map: list of (x, y, score) in pixels."""
    m = (hm == F.max_pool2d(hm[None, None], 3, 1, 1)[0, 0]) & (hm > thr)
    ys, xs = torch.nonzero(m, as_tuple=True)
    return [(S * x + 0.5, S * y + 0.5, hm[y, x].item()) for y, x in zip(ys.tolist(), xs.tolist())]


@torch.no_grad()
def evaluate(model, files, dev, every=6, limit=None):
    model.eval()
    R = {k: [0, 0] for k in ("puck", "puck_on_sprite", "puck_clear", "puck_carried", "puck_loose")}
    det = {c: [0, 0, 0] for c in (1, 2, 3)}          # true positives, labels, predictions
    car = {"state_right": 0, "state_n": 0, "team_right": 0, "within8": 0, "carried_n": 0}
    errs = []
    n = 0
    for f in files:
        pix, lut, g, rec, ok = load_chunk(f)
        idxs = ok[::every]
        for b0 in range(0, len(idxs), 32):
            bi = idxs[b0:b0 + 32]
            x = torch.from_numpy(np.stack([pix[i - 2:i + 1] for i in bi])).to(dev)
            lt = torch.from_numpy(np.repeat(lut[None], len(bi), 0)).to(dev)
            with torch.autocast("cuda", dtype=torch.bfloat16):
                out = model(to_input(x, lt)).float()
            for k, i in enumerate(bi):
                pts, cls, team = points(g[i], rec[i])
                hm = out[k]
                # the puck
                if cls[12] == 0:
                    yx = torch.argmax(hm[0]).item()
                    py, px = divmod(yx, WW)
                    e = math.hypot(S * px + 0.5 - pts[12, 0], S * py + 0.5 - pts[12, 1])
                    errs.append(e)
                    hit = e <= 6
                    on = any(cls[j] >= 1 and -20 <= pts[12, 0] - pts[j, 0] <= 8 and -20 <= pts[12, 1] - pts[j, 1] <= 12
                             for j in range(12))
                    carried = rec[i][14, 11] == 0
                    for key, use in (("puck", True), ("puck_on_sprite", on), ("puck_clear", not on),
                                     ("puck_carried", carried), ("puck_loose", not carried)):
                        if use:
                            R[key][0] += hit
                            R[key][1] += 1
                # skaters and goalies
                for c in (1, 2, 3):
                    lab = [pts[j] for j in range(12) if cls[j] == c]
                    pr = peaks(hm[c], 0.3)
                    used = set()
                    for p in lab:
                        best = min(((math.hypot(q[0] - p[0], q[1] - p[1]), t) for t, q in enumerate(pr) if t not in used),
                                   default=(99, None))
                        if best[0] <= 8:
                            used.add(best[1])
                            det[c][0] += 1
                    det[c][1] += len(lab)
                    det[c][2] += len(pr)
                # the carrier
                mx = hm[4].max().item()
                carried = cls[NPTS] == 4
                car["state_n"] += 1
                car["state_right"] += (mx > 0.3) == carried
                if carried:
                    car["carried_n"] += 1
                    yx = torch.argmax(hm[4]).item()
                    py, px = divmod(yx, WW)
                    q = (S * px + 0.5, S * py + 0.5)
                    car["within8"] += math.hypot(q[0] - pts[NPTS, 0], q[1] - pts[NPTS, 1]) <= 8
                    near = min((math.hypot(q[0] - pts[j, 0], q[1] - pts[j, 1]), j) for j in range(12) if cls[j] >= 1)
                    car["team_right"] += team[near[1]] == team[NPTS]
            n += len(bi)
        if limit and n >= limit:
            break
    model.train()
    pc = lambda a, b: round(100 * a / b, 1) if b else None
    res = {"frames": n}
    res.update({k: [pc(*v), v[1]] for k, v in R.items()})
    res["puck_err_median_px"] = round(float(np.median(errs)), 2) if errs else None
    names = {1: "home", 2: "away", 3: "goalie"}
    for c, (tp, nl, npr) in det.items():
        res[names[c]] = {"recall": pc(tp, nl), "precision": pc(tp, npr), "labels": nl}
    res["carrier"] = {"carried_or_loose": pc(car["state_right"], car["state_n"]),
                      "team": pc(car["team_right"], car["carried_n"]),
                      "within8": pc(car["within8"], car["carried_n"]), "carried_frames": car["carried_n"]}
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("frames")
    ap.add_argument("out")
    ap.add_argument("--minutes", type=float, default=20)
    ap.add_argument("--batch", type=int, default=24)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--eval-limit", type=int, default=None)
    ap.add_argument("--score", default=None)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    games = sorted({int(Path(f).name[1:5]) for f in glob.glob(os.path.join(a.frames, "g*_*.npz"))})
    train_g, test_g = games[:-3], games[-3:]
    tr, te = chunk_files(a.frames, set(train_g)), chunk_files(a.frames, set(test_g))
    print(f"train games {train_g[0]}-{train_g[-1]} ({len(tr)} chunks), held out {test_g} ({len(te)} chunks)", flush=True)
    dev = torch.device("cuda")
    torch.backends.cudnn.benchmark = True
    model = UNet().to(dev).to(memory_format=torch.channels_last)
    print(f"weights {sum(p.numel() for p in model.parameters()) / 1e6:.2f} M", flush=True)
    if a.score:
        model.load_state_dict(torch.load(a.score))
        res = evaluate(model, te, dev, limit=a.eval_limit)
        res.update({"scored": a.score, "test_games": test_g})
        (out / "score_result.json").write_text(json.dumps(res, indent=1))
        print(json.dumps(res, indent=1), flush=True)
        return
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=1e-4)
    dl = torch.utils.data.DataLoader(Frames(tr), batch_size=a.batch, num_workers=a.workers, pin_memory=True,
                                     persistent_workers=True, prefetch_factor=4)
    T = a.minutes * 60
    t0 = time.time()
    step, seen, run = 0, 0, 0.0
    for idx, lut, pts, cls in dl:
        el = time.time() - t0
        if el >= T:
            break
        fr = el / T
        lr = a.lr * min(1.0, el / 30) * 0.5 * (1 + math.cos(math.pi * fr))
        for gp in opt.param_groups:
            gp["lr"] = lr
        idx, lut, pts, cls = (t.to(dev, non_blocking=True) for t in (idx, lut, pts, cls))
        x = to_input(idx, lut)
        gt = heat(pts, cls)
        with torch.autocast("cuda", dtype=torch.bfloat16):
            pred = model(x)
        loss = focal(pred, gt)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        step += 1
        seen += idx.shape[0]
        run = 0.98 * run + 0.02 * loss.item() if step > 1 else loss.item()
        if step % 200 == 0:
            print(f"{el / 60:5.1f} min  step {step}  frames {seen}  ({seen / el:.0f}/s)  loss {run:.3f}  lr {lr:.5f}", flush=True)
    torch.save(model.state_dict(), out / "trial.pt")
    print(f"trained {step} steps, {seen} frames in {(time.time() - t0) / 60:.1f} min; scoring the held-out games", flush=True)
    res = evaluate(model, te, dev, limit=a.eval_limit)
    res.update({"steps": step, "frames_seen": seen, "minutes": a.minutes, "train_games": train_g, "test_games": test_g})
    (out / "trial_result.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1), flush=True)


if __name__ == "__main__":
    main()
