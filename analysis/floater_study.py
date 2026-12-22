"""Backside floaters in people's Genesis games (2026-12-22, the user: what sets a top floater scorer's attempts apart
from the many that fail?). A floater here: an ordinary wrist shot by a person's skater, 45-110 out from the goal line
(about 15-37 ft), the shooter 12+ off the middle of the ice, the shot aimed at the far post (the post on the other side
of the middle from the shooter) and the shooter not drifting toward that post. GENESIS_GUIDE "Floaters" and
SCORING_GENESIS_DEKES: up and across, the puck swung back, C held 6-9 frames.

For each attempt, measured at the release from the match file: where, the shooter's skating (across and toward the
net), the swing (the puck's place across the shooter toward the far post), the C press's length and the direction held
(when the shooter's team has a recorded pad), the goalie (person or computer, off the shot's line, how far he had
drifted toward the shooter's side, his speed across), the nearest defender, the shot's speed, and the result.

python analysis/floater_study.py OUT.jsonl FOLDER_OR_MATCH ...   then   python analysis/floater_study.py report OUT.jsonl [MATCH_TEXT]
Only numbers, team abbreviations and match names are written. Games with a bot side (season summary `bot`, or a side
whose C presses all last one frame, as a site's bot plays) are left out of the people's set."""
import json
import math
import sys
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import xg  # noqa: E402

DIG = "0123456789abcdefghijklmnopqrstuvwxyz"
UP, DOWN, LEFT, RIGHT, B, C = 1, 2, 4, 8, 16, 32
FRAME = 1000 / 60


def load(f):
    t = Path(f).read_text(encoding="utf-8")
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


def summary(f):
    p = Path(str(f)[:-3] + ".summary.json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def bot_like(m, pad):
    """A side whose C presses (in play) all last one or two samples: a playing site's bot presses C for 16 ms."""
    t, lens, down = m["t"], [], None
    for i in range(1, len(pad)):
        if pad[i] & C and not pad[i - 1] & C:
            down = i
        elif not pad[i] & C and pad[i - 1] & C and down is not None:
            lens.append(t[i] - t[down])
    return len(lens) >= 20 and median(lens) < 25


def attempts(f):
    m = load(f)
    if m.get("system", "genesis") != "genesis":
        return []
    s = summary(f)
    if s.get("bot"):
        return []
    pads = {}
    for key, tk in (("pad", "padTeam"), ("pad2", "pad2Team")):
        if m.get(key) and m.get(tk, -1) in (0, 1):
            pads[m[tk]] = m[key]
    if any(bot_like(m, p) for p in pads.values()):
        return []
    t, pos, ros, role, fac = m["t"], m["pos"], m["roster"], m["role"], m["facing"]
    P, ctrl = m["puck"], m.get("ctrl")
    xy = lambda q, r: (pos[(q * 12 + r) * 2], pos[(q * 12 + r) * 2 + 1])  # noqa: E731
    out_rows = []
    for sh in m.get("shotList", []):
        if sh.get("kind") != "shot" or sh.get("type") != "wrist shot" or not sh.get("human") or sh.get("team") not in (0, 1):
            continue
        f0, team = sh["f"], sh["team"]
        top = xg.attacks_top(m, f0, team)
        gy = 264 if top else -264
        out = abs(gy - sh["y"])
        k = next((k for k in range(team * 6, team * 6 + 6)
                  if ros[f0 * 12 + k] in DIG and DIG.index(ros[f0 * 12 + k]) == sh["idx"]), None)
        if k is None or not (45 <= out <= 110):
            continue
        sx, sy = xy(f0, k)
        if abs(sx) < 12:
            continue
        side = 1 if sx > 0 else -1                       # the shooter's side of the middle; the far post is at -side
        aim = sh.get("aim") or {}
        if "x" not in aim:
            continue
        ax = aim["x"] * (1 if top else -1)               # the aim in rink x (the record is the net's own frame)
        if ax * side >= 0:
            continue                                     # not at the far post
        a = max(0, f0 - 6)
        dt = max(1.0, (t[f0] - t[a]) / FRAME)
        vx = (xy(f0, k)[0] - xy(a, k)[0]) / dt           # units a frame
        vy = (xy(f0, k)[1] - xy(a, k)[1]) / dt
        away = vx * side                                 # + = drifting away from the far post (outward)
        if away < -0.3:
            continue                                     # skating toward the far post: not a floater
        net_in = vy * (1 if top else -1)                 # + = toward the net
        # where he came from: his x over the 1.5 s before
        back = [q for q in range(max(0, f0 - 100), f0 + 1) if t[f0] - t[q] <= 1500]
        xs = [xy(q, k)[0] for q in back]
        across = (sx - xs[0]) * side                     # + = came across toward his side
        crossed = min(xs) < 0 < max(xs)
        # the swing: the puck across the shooter toward the far post at the release (and its most in the last 0.4 s)
        swing = (P[f0 * 3] - sx) * -side
        sw = [(P[q * 3] - xy(q, k)[0]) * -side for q in range(max(0, f0 - 30), f0 + 1) if t[f0] - t[q] <= 400]
        # facing turns in the last 0.6 s (of 8)
        fs = [int(fac[q * 12 + k]) for q in range(max(0, f0 - 40), f0 + 1) if t[f0] - t[q] <= 600 and fac[q * 12 + k].isdigit()]
        turn = max((min((x - y) % 8, (y - x) % 8) for x in fs for y in fs), default=0)
        # the goalie
        gk = next((r for r in range((1 - team) * 6, (1 - team) * 6 + 6) if role[f0 * 12 + r] == "0"), None)
        g = {}
        if gk is not None:
            gx, gyy = xy(f0, gk)
            ga = xy(a, gk)
            g = {"g_x_toward": round(gx * side, 1), "g_vx_toward": round((gx - ga[0]) / dt * side, 2),
                 "g_person": bool(ctrl and ctrl[f0] >> gk & 1)}
        # nearest defender (not the goalie)
        dd = [math.dist((sx, sy), xy(f0, r)) for r in range((1 - team) * 6, (1 - team) * 6 + 6)
              if r != gk and role[f0 * 12 + r] not in ("", " ", "-")]
        # the pad: the C press that shot, its length, and the direction held at the release
        cms = dirx = None
        nsign = 1 if top else -1

        def rel(dx, dy):
            """A direction in the shooter's frame: toward the net (net), toward the far post (far), the opposite ways
            (back, near); 'none' for no direction."""
            a, b = dy * nsign, dx * -side                # along the net, along the far post
            if a == 0 and b == 0:
                return "none"
            ang = math.degrees(math.atan2(b, a)) % 360   # 0 = straight at the net, 90 = straight toward the far post
            names = ["net", "net+far", "far", "back+far", "back", "back+near", "near", "net+near"]
            return names[int(((ang + 22.5) % 360) // 45)]

        tech = {}
        fq = fac[f0 * 12 + k]
        if fq.isdigit():
            th = math.radians(int(fq) * 45)
            tech["face"] = rel(math.sin(th), math.cos(th))
        b0 = max(0, f0 - 30)
        vx0, vy0 = (xy(f0, k)[0] - xy(b0, k)[0]), (xy(f0, k)[1] - xy(b0, k)[1])
        tech["heading"] = rel(vx0, vy0) if math.hypot(vx0, vy0) > 3 else "none"   # the last 0.5 s (real)
        b1 = max(0, f0 - 36)
        sp = lambda q0, q1: math.dist(xy(q1, k), xy(q0, k)) / max(1.0, (t[q1] - t[q0]) / FRAME)  # noqa: E731
        tech["speed"] = round(sp(max(0, f0 - 6), f0), 2)
        tech["speed_before"] = round(sp(max(0, b1 - 6), b1), 2)                   # 0.6 s (real) before
        pad = pads.get(team)
        if pad:
            q = f0                                       # the last C press begun at or before the release (within 0.5 s)
            while q > 0 and f0 - q < 30 and not (pad[q] & C and not pad[q - 1] & C):
                q -= 1
            if pad[q] & C and not pad[q - 1] & C:
                e = q
                while e + 1 < len(pad) and pad[e + 1] & C:
                    e += 1
                if e + 1 < len(pad):
                    cms = t[e + 1] - t[q]
            d = pad[f0] & 15
            hx = (1 if d & RIGHT else -1 if d & LEFT else 0)
            dirx = hx * -side                            # +1 = holding toward the far post, -1 = away, 0 = neither
            padv = lambda q: ((1 if pad[q] & RIGHT else -1 if pad[q] & LEFT else 0),  # noqa: E731
                              (1 if pad[q] & UP else -1 if pad[q] & DOWN else 0))
            tech["pad_at"] = rel(*padv(f0))
            tech["pad_before"] = rel(*padv(max(0, f0 - 15)))          # about 0.25 s (real) before
            q = f0                                       # how long the pad has pointed toward the far side
            while q > 0 and f0 - q < 120 and padv(q)[0] * -side > 0:
                q -= 1
            tech["far_ms"] = t[f0] - t[q] if q < f0 else 0
        res = sh.get("result")
        out_rows.append({
            "match": Path(f).stem, "team": m["abbr"][team], "f": f0, "result": res, "goal": res == "goal",
            "on_net": res in ("goal", "save"), "xg": sh.get("xg"), "out": round(out), "x_abs": round(abs(sx)),
            "away": round(away, 2), "net_in": round(net_in, 2), "across": round(across), "crossed": crossed,
            "swing": round(swing, 1), "swing_max": round(max(sw), 1) if sw else None, "turn": turn,
            "mph": round(sh.get("speed", 0) / 23000 * 78), "gOff": sh.get("gOff"), "gctl": sh.get("gctl"),
            "def_ft": round(min(dd) / 3) if dd else None, "c_ms": cms, "dir_far": dirx, "aim_z": aim.get("z"), **g, **tech})
    return out_rows


def measure(out, paths):
    files = []
    for p in map(Path, paths):
        files += sorted(p.glob("*.js")) if p.is_dir() else [p]
    files = [f for f in files if not f.name.endswith(("season.js", "games.js"))]
    n = 0
    with open(out, "w", encoding="utf-8") as fh:
        for f in files:
            try:
                rows = attempts(f)
            except Exception as e:  # noqa: BLE001
                print("skip", f.name, type(e).__name__, e)
                continue
            for r in rows:
                fh.write(json.dumps(r) + "\n")
            n += len(rows)
    print(n, "floater attempts from", len(files), "files ->", out)


def report(path, star=None):
    rows = [json.loads(x) for x in open(path, encoding="utf-8")]
    seen, uniq = set(), []
    for r in rows:                                       # the same game in two folders counts once
        key = (r["team"], r["f"], r["out"], r["x_abs"], r["result"])
        if key not in seen:
            seen.add(key)
            uniq.append(r)
    rows = uniq
    his = [r for r in rows if star and star in r["match"] and r["team"] == "NYI"] if star else []
    rest = [r for r in rows if r not in his]

    def show(name, rs):
        if not rs:
            print(f"{name}: none")
            return
        g = sum(r["goal"] for r in rs)
        print(f"{name}: {len(rs)} attempts, {g} goals ({100 * g / len(rs):.0f}%), on net {sum(r['on_net'] for r in rs)}, "
              f"xG {sum(r['xg'] or 0 for r in rs):.1f}")

    show("Everyone else", rest)
    for lab, cond in (("  at a computer goalie", lambda r: not r.get("g_person")), ("  at a person's goalie", lambda r: r.get("g_person"))):
        show(lab, [r for r in rest if cond(r)])
    show("His (this game)", his)
    feats = ["out", "x_abs", "away", "net_in", "across", "swing", "swing_max", "turn", "mph", "gOff", "g_x_toward",
             "g_vx_toward", "def_ft", "c_ms", "dir_far"]
    print("\nMedians: everyone else's goals | everyone else's misses | his attempts (goal marked *)")
    gs, ms = [r for r in rest if r["goal"]], [r for r in rest if not r["goal"]]
    for k in feats:
        med = lambda rs: (round(median(v), 2) if (v := [r[k] for r in rs if r.get(k) is not None]) else None)  # noqa: E731
        mine = ", ".join(f"{r.get(k)}{'*' if r['goal'] else ''}" for r in his)
        print(f"  {k:<12} {str(med(gs)):>8} {str(med(ms)):>8}   | {mine}")
    print("\nRates by one thing at a time (everyone else):")
    def split(k, cuts, label):
        for lo, hi in cuts:
            rs = [r for r in rest if r.get(k) is not None and lo <= r[k] < hi]
            if rs:
                g = sum(r["goal"] for r in rs)
                print(f"  {label} {lo}..{hi}: {len(rs)} attempts, {g} goals ({100 * g / len(rs):.0f}%)")
    split("g_x_toward", [(-99, 0), (0, 5), (5, 10), (10, 99)], "goalie drifted toward the shooter's side")
    split("gOff", [(0, 3), (3, 6), (6, 99)], "goalie off the shot's line")
    split("c_ms", [(0, 60), (60, 120), (120, 200), (200, 2000)], "C held, ms (real)")
    split("dir_far", [(-1, 0), (0, 1), (1, 2)], "direction held (-1 away from the far post, 0 none, 1 toward)")
    split("swing", [(-99, 0), (0, 10), (10, 20), (20, 99)], "puck across the shooter toward the far post")
    split("away", [(-0.3, 0.5), (0.5, 1.5), (1.5, 99)], "drifting outward, units a frame")
    split("net_in", [(-99, 0), (0, 1.5), (1.5, 99)], "skating toward the net, units a frame")
    split("out", [(45, 65), (65, 85), (85, 111)], "out from the goal line")
    split("x_abs", [(12, 30), (30, 50), (50, 99)], "off the middle")
    split("mph", [(0, 36), (36, 44), (44, 99)], "shot speed, mph")
    split("def_ft", [(0, 5), (5, 10), (10, 99)], "nearest defender, ft")


if __name__ == "__main__":
    if sys.argv[1] == "report":
        report(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    else:
        measure(sys.argv[1], sys.argv[2:])
