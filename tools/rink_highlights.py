"""Highlights drawn on the ice of a session's video (2026-12-04, for the user's streams; Genesis). Makes a copy of the video, four times the
size, the same length and sound, so the replay pack made for the first one (tools/make_replay.py) follows the copy too.

  python tools/rink_highlights.py VIDEO TIMELINE OUT.mkv [--show shots,net,lost,goals] [--from S] [--to S] [--stills FOLDER]

TIMELINE: the <video>.timeline.json make_replay wrote. --show: which of
  shots   a ring where each shot was let go, with its chance of scoring (the converter's xG), for about a second
  net     the part of the net the goalie leaves open as the shot is let go, when he is 5 feet or more off its line
  lost    a cross where a team loses the puck in its own zone (every one: marking only those that led to a goal would give it away)
  goals   after each goal, for the game's own celebration, a small rink with how the puck got there
--from / --to: those video seconds only (a sample). --stills: a picture of each highlight's middle frame, to look at.

Placing: the recording's clock is good to a fraction of a second in the video; around each event the recording's camera movement is matched to the
video's own scroll (video_sync.measure) to the frame. Where the camera is in a frame is read off the picture (analysis/vision/camera_track.py:
the rink as the ROM draws it), so a ring stays on its spot of ice as the picture scrolls; a frame that doesn't place gets none.
Screen (256 wide) = (128 + X - Hpos, 112 - Y + Vpos)."""
import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "analysis" / "vision")]
import camera_track  # noqa: E402
import replay_pack  # noqa: E402
import video_sync  # noqa: E402
import xg  # noqa: E402
from season import load_match  # noqa: E402

S, SX = 4, 5                      # output pixels to a video row, and to one of the game's own 256 columns
W, H, HUD = 320 * S, 224 * S, 185 * S
FPS = video_sync.FPS
NET_Y, POST, BODY, ZONE = 268, 18, 14, 89
SHOT_S, NET_S, LOST_S, GOAL_FROM, GOAL_TO = 1.3, 1.0, 1.2, 0.8, 5.6
OUT_OF_POSITION = 15
TEAM = ((255, 196, 0), (255, 255, 255))
BUILD_MS = 10000                  # the longest build-up drawn (real)


def font(size):
    for f in ("bahnschrift.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


BIG, MID, SMALL = font(46), font(30), font(22)


def colour(p):
    return (255, 60, 50) if p >= 0.30 else (255, 150, 0) if p >= 0.12 else (30, 70, 200)


def video_frame(segs, ms):
    """The video frame of a recording's time, and the segment (None where the video doesn't show it)."""
    for s in segs:
        if s[3] - 1 <= ms <= replay_pack.at_ms(s, s[1]):
            return round((s[0] + (ms - s[3]) * (1 + replay_pack.rate(s)) / 1000) * FPS), s
    return None, None


def align(n, ms, cam, scroll, reach=5, half=150):
    """Frames to add to n so that the recording's camera movement around ms is the video's around n; and how well it fits. The timeline is right to a
    frame or two: a wider search finds false places (75 frames moved six of 297 highlights by up to 53)."""
    c = round(ms / 1000 * FPS)
    a, b = max(0, c - half), min(len(cam[0]), c + half)
    best = []
    for d in range(-reach, reach + 1):
        v0 = n + d + a - c
        if v0 < 0 or v0 + b - a > len(scroll[0]):
            continue
        num = den = 0
        for x, y in zip(cam, scroll):
            x, y = x[a:b], y[v0:v0 + b - a]
            num += float((x * y).sum())
            den += float((x * x).sum() + (y * y).sum())
        best.append((2 * num / den if den > 20 else 0, d))
    return max(best)[::-1] if best else (0, 0)


def at(m, f, k):
    return m["pos"][(f * 12 + k) * 2], m["pos"][(f * 12 + k) * 2 + 1]


def open_net(px, py, gx, gy, ny):
    """The stretches of the goal line between the posts the goalie (a circle of BODY) doesn't cover from the puck."""
    d, a = math.hypot(gx - px, gy - py), math.atan2(gx - px, (gy - py) * (1 if ny > 0 else -1))
    L = abs(ny - py)
    if d <= BODY or (gy - py) * ny <= 0:
        return [(-POST, POST)]
    w = math.asin(BODY / d)
    if abs(a) + w > 1.5:
        return [(-POST, POST)]
    lo, hi = px + L * math.tan(a - w), px + L * math.tan(a + w)
    return [(u, v) for u, v in ((-POST, min(POST, lo)), (max(-POST, hi), POST)) if v - u >= 4]


def build_up(m, g):
    """The puck's way to a goal: from where the scoring team won it (a faceoff, a steal), at most BUILD_MS back."""
    f, t, own, role = g["f"], m["t"], m["owner"], m["role"]
    shot = max((s["f"] for s in m["shotList"] if s["f"] <= f and s["team"] == g["team"]), default=f)
    a = f
    while a > 0 and t[f] - t[a - 1] <= BUILD_MS and m["clock"][a - 1] >= m["clock"][a] and m["clock"][a - 1] - m["clock"][a] <= 2:
        if 0 <= own[a - 1] < 12 and own[a - 1] // 6 != g["team"] and a < shot - 6:
            break
        a -= 1
    lost = next((x for x in m["turnovers"] if x["from"] != g["team"] and a - 130 <= x["f"] <= f and x.get("goalAfter")), None)
    path = [(m["puck"][3 * q], m["puck"][3 * q + 1], own[q]) for q in range(a, f + 1)]
    passes = [p for p in m["passes"] if p["team"] == g["team"] and a <= p["f"] <= f]
    return dict(path=path, shot=max(0, shot - a), lost=lost, up=xg.attacks_top(m, f, g["team"]), passes=len(passes))


def events(tl, show, matches):
    out = []
    caps = [load_match(matches / f"{g}.js") for g in tl["games"]]
    for gi, m in enumerate(caps):
        segs = [s for s in tl["segments"] if s[2] == gi]

        def add(kind, f, **k):
            n, seg = video_frame(segs, m["t"][f])
            if n is not None:
                out.append(dict(kind=kind, game=gi, f=f, ms=m["t"][f], n=n, seg=tl["segments"].index(seg), **k))
        for s in m["shotList"]:
            if s["team"] not in (0, 1) or s.get("kind") not in ("shot", "one-timer", "pass shot", "deflection"):
                continue
            if "shots" in show and s.get("xg") is not None:
                add("shots", s["f"], x=s["x"], y=s["y"], p=s["xg"], team=s["team"])
            if "net" in show and (s.get("gOff") or 0) >= OUT_OF_POSITION and s.get("result") != "blocked":
                k = next((k for k in range(6 - 6 * s["team"], 12 - 6 * s["team"]) if m["role"][s["f"] * 12 + k] == "0"), None)
                if k is not None:
                    ny = NET_Y if xg.attacks_top(m, s["f"], s["team"]) else -NET_Y
                    add("net", s["f"], x=s["x"], y=s["y"], ny=ny, open=open_net(s["x"], s["y"], *at(m, s["f"], k), ny), ft=round(s["gOff"] / 3.01))
        if "lost" in show:
            for x in m["turnovers"]:
                if x["kind"] != "dump-in" and x["y"] * (1 if xg.attacks_top(m, x["f"], x["from"]) else -1) <= -ZONE:
                    add("lost", x.get("lost", x["f"]), x=x["x"], y=x["y"], team=x["from"])
        if "goals" in show:
            for g in m["goals"]:
                ab = (m.get("abbr") or [m["team1"], m["team2"]])[g["team"]]
                add("goals", g["f"], team=g["team"], abbr=ab, **build_up(m, g))
    return sorted(out, key=lambda e: e["n"])


def rgba(c, a):
    return (*c, max(0, min(255, round(a))))


def outlined(d, xy, text, fnt, fill, a, anchor="mm"):
    d.text(xy, text, font=fnt, fill=rgba(fill, a), anchor=anchor, stroke_width=4, stroke_fill=rgba((255, 255, 255), a))


def draw_shot(d, e, scr, u):
    x, y = scr(e["x"], e["y"])
    a = 255 if u < 0.6 else 255 * (1 - u) / 0.4
    c = colour(e["p"])
    grow = 1 + 1.4 * min(1, u * 4) if u < 0.25 else None
    for r, w, al in ((11, 6, a),) + (((11 * grow, 4, a * (1 - u * 4)),) if grow else ()):
        d.ellipse([x - r * SX, y - r * S, x + r * SX, y + r * S], outline=rgba((255, 255, 255), al), width=w + 5)
        d.ellipse([x - r * SX + 2, y - r * S + 2, x + r * SX - 2, y + r * S - 2], outline=rgba(c, al), width=w)
    ty = y + 11 * S + 30
    if ty > HUD - 24:
        ty = y - 11 * S - 70
    outlined(d, (min(max(x, 60), W - 60), ty), f"{max(1, round(100 * e['p']))}%", BIG, c, a)


def draw_net(d, e, scr, u):
    a = 255 if u < 0.6 else 255 * (1 - u) / 0.4
    p = scr(e["x"], e["y"])
    for lo, hi in e["open"]:
        q, r = scr(lo, e["ny"]), scr(hi, e["ny"])
        d.polygon([p, q, r], fill=rgba((0, 200, 60), a * 0.28))
        d.line([q, r], fill=rgba((255, 255, 255), a), width=18)
        d.line([q, r], fill=rgba((0, 190, 50), a), width=11)


def draw_lost(d, e, scr, u):
    x, y = scr(e["x"], e["y"])
    a = 255 if u < 0.6 else 255 * (1 - u) / 0.4
    r = 26
    for c, w in (((255, 255, 255), 17), ((200, 0, 120), 9)):
        d.line([x - r, y - r, x + r, y + r], fill=rgba(c, a), width=w)
        d.line([x - r, y + r, x + r, y - r], fill=rgba(c, a), width=w)
    outlined(d, (min(max(x, 130), W - 130), y + r + 24 if y + r + 44 < HUD else y - r - 24), "LOST PUCK", MID, (200, 0, 120), a)


PW, PH, PX, PY = 700, 356, 14, HUD - 356 - 8


def draw_goal(d, e, u, secs):
    """The small rink: the scoring team attacks to the right. The puck's way drawn over the first two seconds."""
    a = min(1, secs / 0.25, (GOAL_TO - GOAL_FROM - secs) / 0.3)
    al = 255 * max(0, a)
    d.rounded_rectangle([PX, PY, PX + PW, PY + PH], 16, fill=rgba((12, 18, 34), al * 0.9), outline=rgba((255, 255, 255), al), width=3)
    d.text((PX + 18, PY + 8), f"{e['abbr']} GOAL: HOW IT HAPPENED", font=MID, fill=rgba((255, 255, 255), al))
    k = (PW - 40) / 620
    cx, cy = PX + PW / 2, PY + 46 + 127 * k
    s = 1 if e["up"] else -1
    P = lambda x, y: (cx + s * y * k, cy + s * x * k)
    d.rounded_rectangle([cx - 308 * k, cy - 126 * k, cx + 308 * k, cy + 126 * k], 70 * k, fill=rgba((225, 240, 250), al), outline=rgba((150, 160, 175), al), width=3)
    for y, c, w in ((0, (220, 60, 60), 4), (ZONE, (60, 90, 210), 5), (-ZONE, (60, 90, 210), 5), (NET_Y, (220, 60, 60), 2), (-NET_Y, (220, 60, 60), 2)):
        e2 = 126 if abs(y) < 200 else 108
        d.line([P(-e2, y), P(e2, y)], fill=rgba(c, al), width=w)
    for y in (NET_Y, -NET_Y):
        q, r = P(-POST, y), P(POST, y + (18 if y > 0 else -18))
        d.rectangle([min(q[0], r[0]), min(q[1], r[1]), max(q[0], r[0]), max(q[1], r[1])], outline=rgba((120, 30, 30), al), width=3)
    if e["lost"]:
        x, y = P(e["lost"]["x"], e["lost"]["y"])
        for dy in (1, -1):
            d.line([x - 10, y - 10 * dy, x + 10, y + 10 * dy], fill=rgba((200, 0, 120), al), width=6)
    n = max(1, min(len(e["path"]), round(len(e["path"]) * secs / 2.0)))
    pts = [P(min(max(x, -121), 121), y) for x, y, _ in e["path"][:n]]
    j = 0
    while j < n - 1:                                                      # carried solid, loose or passed dotted, the shot red
        o, i = e["path"][j][2] >= 0, j
        shot = j >= e["shot"]
        while j < n - 1 and (e["path"][j][2] >= 0) == o and (j >= e["shot"]) == shot:
            j += 1
        seg = pts[i:j + 1]
        if shot:
            d.line(seg, fill=rgba((230, 30, 30), al), width=7)
        elif o:
            d.line(seg, fill=rgba((20, 30, 50), al), width=6, joint="curve")
        else:
            walk, last = 0, seg[0]
            for q in seg[1:]:
                walk += math.dist(q, last)
                last = q
                if walk >= 11:
                    walk = 0
                    d.ellipse([q[0] - 3, q[1] - 3, q[0] + 3, q[1] + 3], fill=rgba((20, 30, 50), al))
    x, y = pts[-1]
    d.ellipse([x - 8, y - 8, x + 8, y + 8], fill=rgba((230, 30, 30) if n > e["shot"] else (20, 30, 50), al), outline=rgba((255, 255, 255), al), width=2)
    d.rounded_rectangle([PX + 8, PY + PH - 37, PX + PW - 8, PY + PH - 5], 8, fill=rgba((225, 240, 250), al))
    x, y = PX + 18, PY + PH - 33
    for name, w in (("carried", "line"), ("loose or passed", "dots"), ("shot", "shot")) + ((("lost here", "x"),) if e["lost"] else ()):
        c = {"shot": (230, 30, 30), "x": (200, 0, 120)}.get(w, (20, 30, 50))
        if w == "dots":
            for q in range(4):
                d.ellipse([x + q * 11, y + 10, x + q * 11 + 6, y + 16], fill=rgba(c, al))
        elif w == "x":
            d.line([x + 10, y + 4, x + 28, y + 22], fill=rgba(c, al), width=5)
            d.line([x + 10, y + 22, x + 28, y + 4], fill=rgba(c, al), width=5)
        else:
            d.line([x, y + 13, x + 38, y + 13], fill=rgba(c, al), width=6)
        d.text((x + 48, y), name, font=SMALL, fill=rgba((20, 30, 50), al))
        x += 62 + d.textlength(name, font=SMALL) + 12


def frames_out(video, first, last):
    import imageio_ffmpeg
    p = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-i", str(video), "-an", "-fps_mode", "passthrough",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, bufsize=1 << 24,
                         creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
    size, n = 320 * 224 * 3, 0
    while n < last:
        b = p.stdout.read(size)
        if len(b) < size:
            break
        if n >= first:
            yield n, np.frombuffer(b, np.uint8).reshape(224, 320, 3)
        n += 1
    p.kill()


def main():
    import imageio_ffmpeg
    ap = argparse.ArgumentParser()
    ap.add_argument("video"), ap.add_argument("timeline"), ap.add_argument("out")
    ap.add_argument("--show", default="shots,net,lost,goals")
    ap.add_argument("--from", dest="a", type=float, default=0)
    ap.add_argument("--to", dest="b", type=float)
    ap.add_argument("--stills")
    ap.add_argument("--rom", default=str(Path.home() / "NHL94_scoring_map" / "nhl94_retail.bin"))
    a = ap.parse_args()
    if Path(a.out).exists():
        raise SystemExit(f"{a.out} is already there: name a new file")
    if video_sync.video_size(a.video) != (320, 224):
        raise SystemExit("a Genesis recording at 320 x 224 only")
    tl = json.loads(Path(a.timeline).read_text())
    if tl.get("system", "genesis") != "genesis":
        raise SystemExit("Genesis only")
    dy, dx, _ = video_sync.measure(a.video)
    total = len(dy)
    n0, n1 = round(a.a * FPS), min(total, round(a.b * FPS) if a.b else total)
    ev = [e for e in events(tl, set(a.show.split(",")), video_sync.HOME / "matches") if n0 <= e["n"] < n1]
    sc = (video_sync.smooth(dy), video_sync.smooth(dx))
    cams = {}
    for e in ev:
        if e["game"] not in cams:
            vy, vx, _ = video_sync.camera(tl["games"][e["game"]])
            cams[e["game"]] = [video_sync.smooth(v * s) for v, s in zip((vy, vx), tl["directions"])]
        e["d"], e["fit"] = align(e["n"], e["ms"], cams[e["game"]], sc)
    for e in ev:                                                          # a still camera says nothing: its neighbours' place then
        if e["fit"] < 0.8:
            near = sorted((abs(o["n"] - e["n"]), o["d"]) for o in ev if o["seg"] == e["seg"] and o["fit"] >= 0.8)[:3]
            e["d"], e["by"] = (sorted(x for _, x in near)[len(near) // 2] if near else 0), "neighbours"
        e["n"] += e["d"]
    print(f"{len(ev)} highlights; placed by their own camera movement {sum('by' not in e for e in ev)}, moved by", sorted({e["d"] for e in ev}), "frames", flush=True)
    life = dict(shots=SHOT_S, net=NET_S, lost=LOST_S, goals=GOAL_TO)
    for e in ev:
        e["end"] = e["n"] + round(life[e["kind"]] * FPS)
    spans = []
    for e in sorted((e for e in ev if e["kind"] != "goals"), key=lambda e: e["n"]):
        if spans and e["n"] <= spans[-1][1] + 5:
            spans[-1][1] = max(spans[-1][1], e["end"])
        else:
            spans.append([e["n"], e["end"]])
    cam = {}
    if spans:
        rows = camera_track.track(a.video, a.rom, spans[0][0], spans[-1][1] - spans[0][0] + 1, only=[tuple(s) for s in spans])
        cam = {int(r[0]): (float(r[1]), float(r[2])) for r in rows if r[4]}
        want = sum(b - c for c, b in spans)
        print(f"camera placed in {len(cam)} of about {want} frames", flush=True)
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", f"{FPS_EXACT}", "-i", "-",
           "-ss", f"{n0 / FPS_EXACT:.4f}", "-i", str(a.video), "-map", "0:v", "-map", "1:a?", "-t", f"{(n1 - n0) / FPS_EXACT:.4f}",
           "-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "19", "-b:v", "0", "-pix_fmt", "yuv420p", "-g", "120", "-c:a", "aac", "-b:a", "192k", a.out]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
    live, at_ = [], 0
    ev.sort(key=lambda e: e["n"])
    if a.stills:
        Path(a.stills).mkdir(parents=True, exist_ok=True)
    for n, f in frames_out(a.video, n0, n1):
        while at_ < len(ev) and ev[at_]["n"] <= n:
            live.append(ev[at_])
            at_ += 1
        live = [e for e in live if n < e["end"]]
        big = np.repeat(np.repeat(f, S, 0), S, 1)
        todo = [e for e in live if (n - e["n"]) / FPS >= GOAL_FROM] if not cam.get(n) else live
        todo = [e for e in todo if e["kind"] != "goals" and n in cam or e["kind"] == "goals" and (n - e["n"]) / FPS >= GOAL_FROM]
        if todo:
            o = Image.new("RGBA", (W, HUD), (0, 0, 0, 0))
            d = ImageDraw.Draw(o, "RGBA")
            for e in sorted(todo, key=lambda e: ("net", "lost", "shots", "goals").index(e["kind"])):
                secs = (n - e["n"]) / FPS
                if e["kind"] == "goals":
                    draw_goal(d, e, 0, secs - GOAL_FROM)
                else:
                    hp, vp = cam[n]
                    scr = lambda x, y: ((128 + x - hp) * SX, (112 - y + vp) * S)
                    dict(shots=draw_shot, net=draw_net, lost=draw_lost)[e["kind"]](d, e, scr, secs / life[e["kind"]])
            im = Image.fromarray(big).convert("RGBA")
            im.alpha_composite(o)
            big = np.asarray(im.convert("RGB"))
            for e in todo:
                if a.stills and n == e["n"] + (4 if e["kind"] != "goals" else round(4 * FPS)):
                    Image.fromarray(big).save(Path(a.stills) / f"{n:06d}_{e['kind']}.png")
        enc.stdin.write(big.tobytes())
        if n % 20000 == 0:
            print("frame", n, "of", n1, flush=True)
    enc.stdin.close()
    if enc.wait():
        raise SystemExit("the encoder failed")
    print("written", a.out)


FPS_EXACT = 59.92272              # the recordings' frame rate by their time stamps (a steady 16.688 ms a frame)

if __name__ == "__main__":
    main()
