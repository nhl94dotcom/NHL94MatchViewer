"""The second-version network (train_v2.py) on a real RetroArch video, scored against the recordings (2026-12-01).

Reading as video_test.py (native columns, levels, frames n-4 / n-2 / n, every STEP-th frame of live play, the truth
from the recordings through the timeline). Then, with no colours named anywhere:
- each game's player marks are split into two groups by their uniform values (all the game's marks together);
- which group is home: in periods 1 and 3 the home goalie keeps the bottom net, in period 2 the top (train_v2's check),
  so each goalie mark votes for his group by the net the network says he keeps; the game's majority decides
  (period from the recording here; from the score box's period in a video with no recording);
- scored: the puck within 6 px (as video_test), players found (either class), the goalie's net, each matched mark's
  team, the carrying team (the mark nearest the carrier map's peak), and the votes.

python analysis/vision/nn/video_test2.py VIDEO MODEL.pt OUT_PREFIX [STEP] [--timeline=FILE] [--max-frames=N] [--all]
--all reads the frames with the clock stopped too (rows' `live` tells them; the scores take the live ones only)."""
import json
import math
import pickle
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import torch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import train_v2 as V  # noqa: E402
import video_test as VT  # noqa: E402

H, W, HUD = VT.H, VT.W, VT.HUD_TOP
MID = VT.WINDOW


ALL = False          # --all: frames with the clock stopped too (a goal's shot loses its last frames otherwise)


def best_peak(h):
    y, x = divmod(torch.argmax(h).item(), V.WW)
    return V.S * x + 0.5, V.S * y + 0.5, h.max().item()


def read(video, model_path, step, timeline, max_frames=None):
    tl = json.loads(Path(timeline).read_text())
    fps = tl.get("fps", 59.92)
    truth = VT.RM.Truth(tl)
    dev = torch.device("cuda")
    m = V.Net().to(dev).to(memory_format=torch.channels_last)
    V.load_init(m, model_path)               # an earlier version's 5-output head fills the first channels
    m.eval()
    ring, batch, rows = {}, [], []

    def run():
        x = torch.from_numpy(np.stack([b[1] for b in batch])).to(dev)
        x = (x.float() / 7.0).permute(0, 1, 4, 2, 3).reshape(len(batch), 9, H, W).contiguous(memory_format=torch.channels_last)
        with torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16):
            hm, em = m(x)
        hm, em = hm.float().cpu(), em.float().cpu()
        for k, (meta, _) in enumerate(batch):
            py, px = divmod(torch.argmax(hm[k, 0]).item(), V.WW)
            cy, cx = divmod(torch.argmax(hm[k, 4]).item(), V.WW)
            rows.append(dict(meta, puck=(V.S * px + 0.5, V.S * py + 0.5, hm[k, 0].max().item()),
                             marks=V.marks_with_emb(hm[k], em[k]),
                             gbest={c: best_peak(hm[k, c]) for c in (2, 3)},
                             acts={c: V.T.peaks(hm[k, c], 0.3) for c in (5, 6)},   # shooting / passing players (v6)
                             carrier=(V.S * cx + 0.5, V.S * cy + 0.5, hm[k, 4].max().item())))
        batch.clear()

    for n, f in VT.decode(video):
        if n % 3600 == 0:
            VT.lowload.breathe()
            print(f"frame {n} ({n / fps / 60:.1f} min of video), read {len(rows)}", flush=True)
        ring[n] = f
        ring.pop(n - 5, None)
        if max_frames and n >= max_frames:
            break
        if n % step or n < 4:
            continue
        cam = truth.camera(n / fps)
        if not cam or not (cam[6] or ALL):
            continue
        c = truth.caps[tl["games"][cam[3]]][0]
        puck, pl, pos, carried, carrier = VT.truth_at(c, cam[4])
        gy = [VT.s16(c.word(cam[4], VT.BASE + VT.SZ * k + 0x14)) for k in range(12)]
        meta = dict(n=n, live=bool(cam[6]), game=cam[3], i=cam[4], period=c.word(cam[4], 0xC466), puck_t=puck, pl_t=pl, pos=pos,
                    gy=gy, carried=carried, carrier_t=carrier)
        batch.append((meta, np.stack([ring[n - 4], ring[n - 2], ring[n]])))
        if len(batch) == 64:
            run()
    if batch:
        run()
    return rows, tl


def match(r):
    """The frame's marks matched to its labelled players (at the timeline's own sample): [(mark index, record)]."""
    used, pairs = set(), []
    ms = r["marks"]
    for k in range(12):
        if r["pos"][k] == 255:
            continue
        p = r["pl_t"][MID, k]
        if not (0 <= p[0] < W and 0 <= p[1] < HUD):
            continue
        bd, bt = min(((math.hypot(m[0] - p[0], m[1] - p[1]), t) for t, m in enumerate(ms) if t not in used and m[1] < HUD),
                     default=(99, None))
        if bd <= VT.NEAR_P:
            used.add(bt)
            pairs.append((bt, k))
    return pairs


def score(rows, tl):
    rows = [r for r in rows if r.get("live", True)]
    res = {"frames_read": len(rows)}
    on = [r for r in rows if 0 <= r["puck_t"][MID, 0] < W and 0 <= r["puck_t"][MID, 1] < HUD]
    d = np.array([min(math.hypot(r["puck"][0] - r["puck_t"][a, 0], r["puck"][1] - r["puck_t"][a, 1]) for a in range(2 * MID + 1)) for r in on])
    res["puck_within6 (puck_eval's rule)"] = [round(100 * float((d <= 6).mean()), 1), len(on)]
    found = labels = 0
    gnet = [0, 0]
    for r in rows:
        pairs = match(r)
        labels += sum(1 for k in range(12) if r["pos"][k] != 255 and 0 <= r["pl_t"][MID, k, 0] < W and 0 <= r["pl_t"][MID, k, 1] < HUD)
        found += len(pairs)
        for t, k in pairs:
            if r["pos"][k] == 0 and r["marks"][t][3] in (2, 3):
                gnet[0] += r["marks"][t][3] == (2 if r["gy"][k] > 0 else 3)
                gnet[1] += 1
        r["_pairs"] = pairs
    res["players_found"] = round(100 * found / max(labels, 1), 1)
    res["goalie_net_right"] = [round(100 * gnet[0] / max(gnet[1], 1), 1), gnet[1]]
    per_game = {}
    tot = Counter()
    for gi, name in enumerate(tl["games"]):
        rs = [r for r in rows if r["game"] == gi]
        if not rs:
            continue
        allm = [(ri, t) for ri, r in enumerate(rs) for t, m in enumerate(r["marks"]) if m[1] < HUD]
        vals = np.array([rs[ri]["marks"][t][4] for ri, t in allm], np.float32)
        sub = vals[np.random.default_rng(0).choice(len(vals), min(3000, len(vals)), replace=False)]
        lab_sub = V.two_groups(sub)
        ca, cb = sub[lab_sub == 0].mean(0), sub[lab_sub == 1].mean(0)
        for _ in range(5):
            lab = (((vals - cb) ** 2).sum(-1) < ((vals - ca) ** 2).sum(-1)).astype(int)
            ca, cb = vals[lab == 0].mean(0), vals[lab == 1].mean(0)
        group = {key: int(l) for key, l in zip(allm, lab)}
        votes = Counter()                     # (group, "home" / "away")
        for ri, r in enumerate(rs):
            p = r["period"]
            if p > 2:
                continue
            for t, m in enumerate(r["marks"]):
                if m[3] in (2, 3) and m[1] < HUD:
                    bottom_home = p in (0, 2)
                    home = (m[3] == 3) == bottom_home
                    votes[(group[(ri, t)], "home" if home else "away")] += 1
        g0_home = votes[(0, "home")] + votes[(1, "away")]
        g1_home = votes[(1, "home")] + votes[(0, "away")]
        home_group = 0 if g0_home >= g1_home else 1
        team_ok = team_n = car_ok = car_n = 0
        for ri, r in enumerate(rs):
            for t, k in r["_pairs"]:
                team_n += 1
                team_ok += (group[(ri, t)] == home_group) == (k < 6)
            if r["carried"] and r["carrier_t"] < 12 and r["marks"]:
                q = r["carrier"]
                t = min(range(len(r["marks"])), key=lambda t: math.hypot(r["marks"][t][0] - q[0], r["marks"][t][1] - q[1]))
                if (ri, t) in group:
                    car_n += 1
                    car_ok += (group[(ri, t)] == home_group) == (r["carrier_t"] < 6)
                # a check of the grouping alone: the mark nearest the recorded carrier's feet
                p = r["pl_t"][MID, r["carrier_t"]]
                t = min(range(len(r["marks"])), key=lambda t: math.hypot(r["marks"][t][0] - p[0], r["marks"][t][1] - p[1]))
                if (ri, t) in group and math.hypot(r["marks"][t][0] - p[0], r["marks"][t][1] - p[1]) <= VT.NEAR_P:
                    tot["true_car_n"] += 1
                    tot["true_car_ok"] += (group[(ri, t)] == home_group) == (r["carrier_t"] < 6)
        per_game[name] = {"home_votes_for_the_chosen_group": round(100 * max(g0_home, g1_home) / max(g0_home + g1_home, 1), 1),
                          "players_team_right": round(100 * team_ok / max(team_n, 1), 1),
                          "carrying_team_right": [round(100 * car_ok / max(car_n, 1), 1), car_n]}
        tot.update(team_ok=team_ok, team_n=team_n, car_ok=car_ok, car_n=car_n)
    res["per_game"] = per_game
    res["players_team_right"] = round(100 * tot["team_ok"] / max(tot["team_n"], 1), 1)
    res["carrying_team_right"] = [round(100 * tot["car_ok"] / max(tot["car_n"], 1), 1), tot["car_n"]]
    res["carrier's team at the recorded carrier (grouping check)"] = [
        round(100 * tot["true_car_ok"] / max(tot["true_car_n"], 1), 1), tot["true_car_n"]]
    for r in rows:
        r.pop("_pairs", None)
    return res


def main():
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    video, model, prefix = Path(a[0]), a[1], Path(a[2])
    step = int(a[3]) if len(a) > 3 else 4
    timeline = next((x.split("=", 1)[1] for x in sys.argv if x.startswith("--timeline=")), str(video) + ".timeline.json")
    mf = next((int(x.split("=", 1)[1]) for x in sys.argv if x.startswith("--max-frames=")), None)
    global ALL
    ALL = "--all" in sys.argv
    VT.lowload.gentle()
    prefix.parent.mkdir(parents=True, exist_ok=True)
    pk = Path(str(prefix) + ".pkl")
    if pk.exists() and not mf:
        rows, tl = pickle.loads(pk.read_bytes())
    else:
        rows, tl = read(video, model, step, timeline, mf)
        pk.write_bytes(pickle.dumps((rows, tl)))
    res = score(rows, tl)
    Path(str(prefix) + ".json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
