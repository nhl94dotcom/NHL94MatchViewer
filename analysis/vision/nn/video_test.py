"""The video network on a real RetroArch video, scored against the session's recordings (2026-12-01).

The video's 320-wide frames are the console's 256 columns stretched by nearest neighbour (native column
floor((j + 0.5) x 0.8 - 0.5) for video column j: VIEWER_NOTES), so each native column is taken back from its first video
column, and each channel snapped to the nearest of the eight levels (rink_render.LEVELS). The network sees frames
n-4, n-2, n (the training frames were every 2nd emulator frame). Every STEP-th frame of live play
(rink_mosaic.Truth: the clock running) is read.

The truth: tools/video_sync.py's timeline gives each video frame its recording and sample; the recording is sampled on
its own clock (about 60 a second, not frame-locked), so the labels are taken at each of the samples within +-6 of it,
each projected with its own sample's camera ($BD18 / $BD1C). Scored:
- the puck within 6 pixels, as puck_eval.py scored the hand-built reader (31% on BOS-CHI): any of the 13 samples'
  spots, the puck's spot above the score boxes (y < 186); and the stricter score at one fixed sample offset (the best);
- skaters and goalies found within 8 pixels (labels and marks above the score boxes), at the best offset;
- the carrier: carried or loose, and the carrying team (the skater mark nearest the carrier map's peak).

Per-frame results are kept (OUT.pkl) so the scoring can be redone without decoding.

python analysis/vision/nn/video_test.py VIDEO MODEL.pt OUT_PREFIX [STEP] [--timeline=FILE] [--max-frames=N]"""
import json
import math
import pickle
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "scoring_map"))
import lowload  # noqa: E402
import rink_mosaic as RM  # noqa: E402
import rink_render  # noqa: E402
import train_trial as T  # noqa: E402

W, H, VW = 256, 224, 320
HUD_TOP, WINDOW, NEAR, NEAR_P = 186, 6, 6, 8
BASE, SZ, P = 0xB04A, 0x80, 0xB04A + 0x80 * 14
COLS = np.array([next(j for j in range(VW) if math.floor((j + 0.5) * 0.8 - 0.5) == i) for i in range(W)])
LV = rink_render.LEVELS.astype(np.int32)
SNAP = np.argmin(np.abs(np.arange(256)[:, None] - LV[None, :]), axis=1).astype(np.uint8)    # 0-255 -> level 0-7


def s16(v):
    return v - 65536 if v & 0x8000 else v


def decode(video):
    """Level-coded native frames. RetroArch records 320 x 224 (the stretch) or, in some sessions, 256 x 224 as is
    (the 2026-11-01 BOS-TOR video): both are taken."""
    import imageio_ffmpeg
    import camera_track
    vw, vh = camera_track.video_size(video)
    assert vh == H and vw in (W, VW), (vw, vh)
    cols = COLS if vw == VW else np.arange(W)
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "fatal", "-threads", "2", "-i", str(video),
           "-an", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, creationflags=getattr(subprocess, "IDLE_PRIORITY_CLASS", 0))
    size, n = vw * H * 3, 0
    try:
        while True:
            b = p.stdout.read(size)
            if len(b) < size:
                break
            yield n, SNAP[np.frombuffer(b, np.uint8).reshape(H, vw, 3)[:, cols]]
            n += 1
    finally:
        p.kill()


def truth_at(c, i):
    """Spots over samples i-6..i+6: puck (13, 2), players (13, 12, 2), each with its own sample's camera; and the
    players' positions and the puck's carried flag / carrier at sample i."""
    js = [min(max(j, 0), c.count - 1) for j in range(i - WINDOW, i + WINDOW + 1)]
    puck = np.zeros((len(js), 2), np.float32)
    pl = np.zeros((len(js), 12, 2), np.float32)
    for a, j in enumerate(js):
        hp, vp = s16(c.word(j, RM.CAMH)), s16(c.word(j, RM.CAMV))
        X, Y, Z = s16(c.word(j, P)), s16(c.word(j, P + 0x14)), s16(c.word(j, P + 0x18))
        puck[a] = X - hp + 128, 107 - Y + vp - Z
        for k in range(12):
            b = BASE + SZ * k
            pl[a, k] = s16(c.word(j, b)) - hp + 128, 107 - s16(c.word(j, b + 0x14)) + vp - s16(c.word(j, b + 0x18))
    pos = np.array([c.byte(i, BASE + SZ * k + 0x35) for k in range(12)])
    return puck, pl, pos, c.byte(i, P + 0x60) == 0, c.byte(i, P + 0x61)


def read(video, model_path, step, timeline, max_frames=None):
    tl = json.loads(Path(timeline).read_text())
    fps = tl.get("fps", 59.92)
    truth = RM.Truth(tl)
    dev = torch.device("cuda")
    m = T.UNet().to(dev).to(memory_format=torch.channels_last)
    m.load_state_dict(torch.load(model_path))
    m.eval()
    ring, batch, rows = {}, [], []

    def run():
        x = torch.from_numpy(np.stack([b[1] for b in batch])).to(dev)            # (B, 3, H, W, 3) levels
        x = (x.float() / 7.0).permute(0, 1, 4, 2, 3).reshape(len(batch), 9, H, W).contiguous(memory_format=torch.channels_last)
        with torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16):
            out = m(x).float()
        for k, (meta, _) in enumerate(batch):
            hm = out[k]
            py, px = divmod(torch.argmax(hm[0]).item(), T.WW)
            marks = {c: T.peaks(hm[c], 0.3) for c in (1, 2, 3)}
            cy, cx = divmod(torch.argmax(hm[4]).item(), T.WW)
            rows.append(dict(meta, puck=(T.S * px + 0.5, T.S * py + 0.5, hm[0].max().item()), marks=marks,
                             carrier=(T.S * cx + 0.5, T.S * cy + 0.5, hm[4].max().item())))
        batch.clear()

    for n, f in decode(video):
        if n % 3600 == 0:
            lowload.breathe()
            print(f"frame {n} ({n / fps / 60:.1f} min of video), read {len(rows)}", flush=True)
        ring[n] = f
        ring.pop(n - 5, None)
        if max_frames and n >= max_frames:
            break
        if n % step or n < 4:
            continue
        cam = truth.camera(n / fps)
        if not cam or not cam[6]:
            continue
        c = truth.caps[tl["games"][cam[3]]][0]
        puck, pl, pos, carried, carrier = truth_at(c, cam[4])
        meta = dict(n=n, game=cam[3], i=cam[4], puck_t=puck, pl_t=pl, pos=pos, carried=carried, carrier_t=carrier)
        batch.append((meta, np.stack([ring[n - 4], ring[n - 2], ring[n]])))        # (3, H, W, 3) levels
        if len(batch) == 64:
            run()
    if batch:
        run()
    return rows, tl


def score(rows, tl):
    mid = WINDOW
    on = [r for r in rows if 0 <= r["puck_t"][mid, 0] < W and 0 <= r["puck_t"][mid, 1] < HUD_TOP]
    res = {"frames_read": len(rows), "frames_puck_on_screen": len(on)}
    d = np.array([[math.hypot(r["puck"][0] - r["puck_t"][a, 0], r["puck"][1] - r["puck_t"][a, 1]) for a in range(2 * WINDOW + 1)] for r in on])
    res["puck_within6_any_of_13_samples (puck_eval's rule)"] = round(100 * float((d.min(1) <= NEAR).mean()), 1)
    by_off = {a - mid: round(100 * float((d[:, a] <= NEAR).mean()), 1) for a in range(2 * WINDOW + 1)}
    best = max(by_off, key=by_off.get)
    res["puck_within6_by_sample_offset"] = by_off
    res["best_offset"] = best
    res["puck_within6_at_best_offset"] = by_off[best]
    res["puck_err_median_at_best_px"] = round(float(np.median(d[:, best + mid])), 2)
    kinds = defaultdict(lambda: [0, 0])
    for r, dd in zip(on, d):
        X, Y = r["puck_t"][mid]
        near = min(math.hypot(*(r["pl_t"][mid, k] - r["puck_t"][mid])) for k in range(12) if r["pos"][k] != 255)
        kind = ("carried" if r["carried"] else "loose") + (", on a skater" if near <= 16 else ", free")
        kinds[kind][0] += dd.min() <= NEAR
        kinds[kind][1] += 1
    res["puck_by_kind (any of 13)"] = {k: [round(100 * a / b, 1), b] for k, (a, b) in sorted(kinds.items())}
    # skaters, at the best offset
    a = best + mid
    det = {c: [0, 0, 0] for c in (1, 2, 3)}
    for r in rows:
        for c in (1, 2, 3):
            lab = [r["pl_t"][a, k] for k in range(12) if r["pos"][k] != 255 and (3 if r["pos"][k] == 0 else 1 if k < 6 else 2) == c
                   and 0 <= r["pl_t"][a, k, 0] < W and 0 <= r["pl_t"][a, k, 1] < HUD_TOP]
            pr = [q for q in r["marks"][c] if q[1] < HUD_TOP]
            used = set()
            for p in lab:
                bd, bt = min(((math.hypot(q[0] - p[0], q[1] - p[1]), t) for t, q in enumerate(pr) if t not in used), default=(99, None))
                if bd <= NEAR_P:
                    used.add(bt)
                    det[c][0] += 1
            det[c][1] += len(lab)
            det[c][2] += len(pr)
    for c, nm in ((1, "home"), (2, "away"), (3, "goalies")):
        tp, nl, npr = det[c]
        res[nm] = {"found": round(100 * tp / max(nl, 1), 1), "marks_right": round(100 * tp / max(npr, 1), 1), "labels": nl}
    # the carrier
    st, team_ok, team_n = 0, 0, 0
    for r in rows:
        mx = r["carrier"][2]
        st += (mx > 0.3) == bool(r["carried"])
        if r["carried"] and r["carrier_t"] < 12:
            ms = [(q, 0) for q in r["marks"][1]] + [(q, 1) for q in r["marks"][2]]
            if not ms:
                continue
            q, tm = min(ms, key=lambda m: math.hypot(m[0][0] - r["carrier"][0], m[0][1] - r["carrier"][1]))
            team_n += 1
            team_ok += tm == (0 if r["carrier_t"] < 6 else 1)
    res["carried_or_loose_right"] = round(100 * st / max(len(rows), 1), 1)
    res["carrying_team_right"] = [round(100 * team_ok / max(team_n, 1), 1), team_n]
    per_game = defaultdict(lambda: [0, 0])
    for r, dd in zip(on, d):
        per_game[tl["games"][r["game"]]][0] += dd.min() <= NEAR
        per_game[tl["games"][r["game"]]][1] += 1
    res["puck_by_game (any of 13)"] = {g: [round(100 * x / y, 1), y] for g, (x, y) in per_game.items()}
    return res


def main():
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    video, model, prefix = Path(a[0]), a[1], Path(a[2])
    step = int(a[3]) if len(a) > 3 else 4
    timeline = next((x.split("=", 1)[1] for x in sys.argv if x.startswith("--timeline=")), str(video) + ".timeline.json")
    mf = next((int(x.split("=", 1)[1]) for x in sys.argv if x.startswith("--max-frames=")), None)
    lowload.gentle()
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
