"""Bot games with their pictures, read by the video network (2026-12-02): labelled shots without limit for the rules that
turn the network's marks into shots (shots_xg.py).

make OUT GAMES [FIRST]     bot_record.py's games (the scripted bot, home, against the computer; 16 matchups:
                           NHL94_BOT_TEAMS=1), each also keeping every 2nd picture of the play screen as Genesis levels
                           (OUT/frames/bot_genesis_NN_CCC.npz: pal, pix, i = the capture sample whose memory the picture
                           is drawn from, the one before the frame), captured and converted as people's games
read OUT MODEL.pt READS    each game through the network: READS/bot_genesis_NN.pkl, rows as video_test2's (no truth but
                           the sample's clock state and period), three pictures 2 frames apart as it was trained
check OUT READS            the read against the capture: the puck within 6 px, the players' teams

python analysis/vision/nn/bot_frames.py make|read|check ..."""
import json
import math
import os
import pickle
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SMAP = ROOT / "analysis" / "scoring_map"
sys.path[:0] = [str(HERE), str(HERE.parent), str(SMAP), str(ROOT / "tools")]
CHUNK, MIN_FREE_GB = 600, 25


def one(n, out):
    """bot_record.one in this process, the pictures kept on the way."""
    import bot_record
    import emu
    import gen_frames as GF
    d = out / "frames"
    d.mkdir(parents=True, exist_ok=True)
    name = f"bot_genesis_{n:02d}"
    S = dict(k=0, pics=[], at=[], c=0)
    real = emu.Emu.run

    def flush():
        if S["pics"]:
            pal, idx = np.unique(np.stack(S["pics"]), return_inverse=True)
            np.savez_compressed(d / f"{name}_{S['c']:03d}.npz", pal=pal.astype(np.uint16), i=np.array(S["at"], np.int32),
                                pix=idx.reshape(len(S["pics"]), *S["pics"][0].shape).astype(np.uint8))
            S.update(pics=[], at=[], c=S["c"] + 1)

    def run(self, k=1, **kw):
        if not getattr(self, "frame_no", None) and not S["k"]:          # before the recording starts
            S["k"] = 0
        rec = getattr(self, "_rec", False)
        if not rec:
            return real(self, k, **kw)
        for _ in range(k):
            S["k"] += 1                                                  # this frame's own sample is index k - 1
            keep = S["k"] % 2 == 0 and self.b(0xFFF7) == 0
            self.want_frame = keep
            real(self, 1, **kw)
            self.want_frame = False
            if keep and self.frame is not None:
                pic = GF.picture(self)
                if pic.shape[:2] != (224, 256):                          # a menu's wider picture
                    continue
                S["pics"].append(pic)
                S["at"].append(S["k"] - 2)
                if len(S["pics"]) == CHUNK:
                    flush()
    emu.Emu.run = run
    import bot_run
    play = bot_run.play

    def play2(e, *a, **k):
        e._rec = True
        return play(e, *a, **k)
    bot_run.play = play2
    bot_record.one(n, out)
    flush()


def make(out, games, first=0):
    import lowload
    from paths import WORK
    lowload.gentle()
    (out / "matches").mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, NHL94_BOT_TEAMS="1")
    for n in range(first, first + games):
        name = f"bot_genesis_{n:02d}"
        if (out / "matches" / f"{name}.js").exists():
            continue
        import shutil
        if shutil.disk_usage(out).free / 2 ** 30 < MIN_FREE_GB:
            print("stopped: the drive is under", MIN_FREE_GB, "GB")
            return
        t = time.time()
        r = subprocess.run([sys.executable, str(HERE / "bot_frames.py"), "--one", str(n), str(out)], capture_output=True, text=True, cwd=str(SMAP), env=env)
        if r.returncode:
            print(name, "error", r.stderr[-400:], flush=True)
            continue
        c = subprocess.run([sys.executable, str(ROOT / "tools" / "export_match.py"), str(out / "captures" / name), "--rom", str(WORK / "nhl94_retail.bin"),
                            "--out", str(out / "matches")], capture_output=True, text=True)
        print(f"{time.time() - t:.0f} s", (c.stdout.strip().splitlines() or [c.stderr[-300:]])[-1][-150:], flush=True)
        lowload.breathe()


class Caps:
    """rink_mosaic.Truth's face for shots_xg.Game: the captures by name, no video."""

    def __init__(self, out):
        from export_match import Capture
        self.caps, self.C, self.out = {}, Capture, Path(out)

    def need(self, name):
        if name not in self.caps:
            self.caps[name] = (self.C(self.out / "captures" / name),)
        return self.caps[name][0]

    def camera(self, v):
        return None


def read(out, model, reads):
    import torch
    import lowload
    import train_v2 as V
    import video_test2 as T2
    lowload.gentle()
    dev = torch.device("cuda")
    m = V.Net().to(dev).to(memory_format=torch.channels_last)
    V.load_init(m, model)
    m.eval()
    caps = Caps(out)
    reads.mkdir(parents=True, exist_ok=True)
    for mt in sorted((out / "matches").glob("bot_genesis_*.js")):
        name = mt.stem
        if (reads / f"{name}.pkl").exists():
            continue
        c, rows, tail = caps.need(name), [], []
        stop = np.array([c.byte(i, 0xC2EA) & 1 for i in range(c.count)], bool)
        for f in sorted((out / "frames").glob(f"{name}_*.npz")):
            z = np.load(f)
            pal = z["pal"].astype(int)
            lut = np.stack([pal >> 6 & 7, pal >> 3 & 7, pal & 7], -1).astype(np.uint8)
            lv, at = lut[z["pix"]], z["i"]
            seq = tail + [(int(a), p) for a, p in zip(at, lv)]
            ok = [k for k in range(2, len(seq)) if seq[k][0] - seq[k - 1][0] == 2 and seq[k - 1][0] - seq[k - 2][0] == 2 and seq[k][0] < c.count]
            for b in range(0, len(ok), 64):
                ks = ok[b:b + 64]
                x = torch.from_numpy(np.stack([np.stack([seq[k - 2][1], seq[k - 1][1], seq[k][1]]) for k in ks])).to(dev)
                x = (x.float() / 7).permute(0, 1, 4, 2, 3).reshape(len(ks), 9, V.H, V.W).contiguous(memory_format=torch.channels_last)
                with torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16):
                    hm, em = m(x)
                hm, em = hm.float().cpu(), em.float().cpu()
                for q, k in enumerate(ks):
                    i = seq[k][0]
                    rows.append(dict(n=i, i=i, game=0, live=not stop[max(0, i - 4):i + 5].any(), period=c.word(i, 0xC466), puck=T2.best_peak(hm[q, 0]),
                                     marks=V.marks_with_emb(hm[q], em[q]), carrier=T2.best_peak(hm[q, 4]), gbest={a: T2.best_peak(hm[q, a]) for a in (2, 3)},
                                     acts={a: V.T.peaks(hm[q, a], 0.3) for a in (5, 6)}))
            tail = seq[-2:]
            lowload.breathe()
        (reads / f"{name}.pkl").write_bytes(pickle.dumps((rows, dict(games=[name], fps=60, bot=str(out)))))
        print(name, len(rows), "frames read", flush=True)
        caps.caps.clear()


def check(out, reads):
    import rink_mosaic as RM
    import shot_finder as SF
    import video_test as VT
    caps = Caps(out)
    for p in sorted(reads.glob("*.pkl")):
        rows, tl = pickle.loads(p.read_bytes())
        c, P = caps.need(tl["games"][0]), VT.P
        hit, n, off = 0, 0, {d: 0 for d in (-2, -1, 0, 1, 2)}
        home, tm = SF.teams(rows), [0, 0]
        for ri, r in enumerate(rows):
            if not r["live"] or ri % 5:
                continue
            for d in off:
                i = min(max(r["i"] + d, 0), c.count - 1)
                x = VT.s16(c.word(i, P)) - VT.s16(c.word(i, RM.CAMH)) + 128
                y = 107 - VT.s16(c.word(i, P + 0x14)) + VT.s16(c.word(i, RM.CAMV)) - VT.s16(c.word(i, P + 0x18))
                if 0 <= x < 256 and 0 <= y < 186:
                    ok = math.dist((x, y), r["puck"][:2]) <= 4
                    off[d] += ok
                    n += d == 0
            for k in range(12):
                b = VT.BASE + 128 * k
                if c.byte(r["i"], b + 0x35) == 255:
                    continue
                x = VT.s16(c.word(r["i"], b)) - VT.s16(c.word(r["i"], RM.CAMH)) + 128
                y = 107 - VT.s16(c.word(r["i"], b + 0x14)) + VT.s16(c.word(r["i"], RM.CAMV))
                t = min(range(len(r["marks"])), key=lambda t: math.dist(r["marks"][t][:2], (x, y)), default=None)
                if t is not None and math.dist(r["marks"][t][:2], (x, y)) <= 6 and (ri, t) in home:
                    tm[0] += home[ri, t] == (k < 6)
                    tm[1] += 1
        print(p.stem, len(rows), "rows; puck within 4 px by sample offset", {d: round(100 * v / max(n, 1), 1) for d, v in off.items()}, "teams right", round(100 * tm[0] / max(tm[1], 1), 1))


if __name__ == "__main__":
    a = sys.argv[2:]
    if sys.argv[1] == "--one":
        one(int(a[0]), Path(a[1]))
    elif sys.argv[1] == "make":
        make(Path(a[0]).resolve(), int(a[1]), int(a[2]) if len(a) > 2 else 0)
    elif sys.argv[1] == "read":
        read(Path(a[0]).resolve(), a[1], Path(a[2]))
    else:
        check(Path(a[0]).resolve(), Path(a[1]))
