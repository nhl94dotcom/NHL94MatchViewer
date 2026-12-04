"""More for tools/rink_highlights.py (2026-12-04, asked for by the user after the second sample; each can be left out by --show):
  open    after a poor shot, the teammate who was open for a much better one: a ring on where a pass would have met him, with the chance of a one-timer there
          times the passes that arrive down so clear a lane
  why     on the goal panel, one reason the goal went in, and the shot's chance
  rebound a puck left loose in front after a save with an attacker on it, and no shot: the chance he had
  map     every shot of the period, from its end to the next faceoff; at the end of the game the three stars alone for a moment, the last period's (or
          overtime's), then the whole game's, gone before the stats page
  runs    shots on goal in a row by one team, and three minutes of the game clock without one"""
import math

import rink_highlights as R
import xg

ARRIVES = 0.82                    # of 354 people's passes in the attacking zone with every opponent 22 or more off the line, as he stood and as he moved, 82%
LANE, PASS_SPEED = 22, 4.0        # arrived (37% of those with one within 8; 44 games, 2026-12-04); units a frame, the middle of those passes
POOR, BETTER, OPEN_MAN, REBOUND = 0.25, 0.25, 0.40, 0.35
IN_A_ROW, DROUGHT = (4, 6, 8, 10), 180


def vel(m, f, k):
    b = max(0, f - 8)
    n = max(1, (m["t"][f] - m["t"][b]) / (1000 / 60))
    a0, a1 = R.at(m, b, k), R.at(m, f, k)
    return (a1[0] - a0[0]) / n, (a1[1] - a0[1]) / n


def open_men(m, rom):
    t, out = m["t"], []
    for s in m["shotList"]:
        f, team = s["f"], s["team"]
        if s.get("kind") != "shot" or not s.get("human") or s.get("xg") is None or s["xg"] > POOR or s["result"] == "goal":
            continue
        side, p, best = 1 if xg.attacks_top(m, f, team) else -1, (s["x"], s["y"]), None
        if any(q["team"] == team and 0 < t[q["f"]] - t[f] < 1500 for q in m["shotList"]):
            continue                                                       # a better one came at once
        for k in range(6 * team, 6 * team + 6):
            if m["role"][f * 12 + k] in "0x" or R._slot(m, f, k) == s["idx"] or m["locked"] and locked(m, f, k):
                continue
            a, w, T = R.at(m, f, k), vel(m, f, k), 0
            for _ in range(6):                                             # where a pass meets him
                x, y = a[0] + w[0] * T, a[1] + w[1] * T
                T = math.dist(p, (x, y)) / PASS_SPEED
            if not 12 <= T <= 42 or not 120 < y * side < 250 or abs(x) > 80:
                continue
            v = ((x - p[0]) / T, (y - p[1]) / T)
            gap = 99
            for q in range(6 * (1 - team), 6 * (1 - team) + 6):
                if m["role"][f * 12 + q] == "x":
                    continue
                b, u = R.at(m, f, q), vel(m, f, q)
                for i in range(2, int(T) + 1):
                    z = (p[0] + v[0] * i, p[1] + v[1] * i)
                    gap = min(gap, math.dist(z, (b[0] + u[0] * i, b[1] + u[1] * i)), math.dist(z, b))
            if gap < LANE:
                continue
            c = R.would_be(m, rom, f, k, x, y, p, PASS_SPEED * 4096)
            if c:
                c = tuple(ARRIVES * q for q in c)
                if c[1] >= OPEN_MAN and c[0] - s["xg"] >= BETTER and (best is None or c[1] > best["c"][1]):
                    best = dict(team=team, x=x, y=y, px=p[0], py=p[1], c=c, gap=round(gap), shot=s["xg"])
        if best:
            out.append((f, best))
    return out


def locked(m, f, k):
    on = 0
    for r in m["locked"]:
        if r[0] > f:
            break
        on = r[1]
    return bool(on >> k & 1)


def rebounds(m, rom):
    t, out = m["t"], []
    for s in m["shotList"]:
        if s["result"] != "save" or s.get("after") == "held" or s["team"] not in (0, 1):
            continue
        team, a = s["team"], s.get("resolved") or s["known"]
        if any(q["team"] == team and 0 < t[q["f"]] - t[s["f"]] < 3000 for q in m["shotList"]):
            continue
        side, best = 1 if xg.attacks_top(m, a, team) else -1, None
        for f in range(a, len(t)):
            if t[f] - t[a] > 1000 or 6 * (1 - team) <= m["owner"][f] < 6 * (1 - team) + 6 or m["clock"][f] < 1:
                break
            x, y, z = m["puck"][3 * f:3 * f + 3]
            if f % 3 or not 190 < y * side < 258 or abs(x) > 60 or z > 8 or z < -100:
                continue
            for k in range(6 * team, 6 * team + 6):
                if m["role"][f * 12 + k] in "0x" or locked(m, f, k) or math.dist(R.at(m, f, k), (x, y)) > 20:
                    continue
                sh = dict(f=f, team=team, idx=R._slot(m, f, k), kind="shot", speed=12000, x=x, y=y)
                xg.add_expected_goals(dict(m, shotList=[sh]), stick_rom=rom, lock=True)
                if sh.get("xg") is not None and (best is None or sh["xg"] > best[1]["p"]):
                    best = f, dict(team=team, x=x, y=y, p=sh["xg"])
        if best and best[1]["p"] >= REBOUND:
            p = best[1]["p"]
            best[1]["c"] = (max(0.05, p - 0.1), p, min(0.95, p + 0.1))     # he would have let go at some moment near this one
            out.append(best)
    return out


def why(m, g, b):
    """One reason a goal went in, and the shot's chance (None where the converter has none)."""
    s = max((s for s in m["shotList"] if s["team"] == g["team"] and s["f"] <= g["f"] and s.get("result") == "goal"), key=lambda s: s["f"], default=None)
    if s is None or m["t"][g["f"]] - m["t"][s["f"]] > 3000:
        return None, None
    p, kinds = s.get("xg"), g.get("kinds") or []
    k = next((k for k in range(6 - 6 * g["team"], 12 - 6 * g["team"]) if m["role"][s["f"] * 12 + k] == "0"), None)
    against = False
    if k is not None and g.get("net"):
        vx, gx = vel(m, s["f"], k)[0], R.at(m, s["f"], k)[0]
        against = abs(vx) >= 0.5 and abs(g["net"]["x"] - gx) >= 8 and vx * (g["net"]["x"] - gx) < 0
    for test, text in (("goalie giveaway" in kinds, "GOALIE GAVE IT AWAY"), (k is None, "EMPTY NET"), ((s.get("gOff") or 0) >= R.OUT_OF_POSITION, "GOALIE OUT OF POSITION"),
                       (p is not None and p < 0.2, "LONG ODDS"), ("breakaway" in kinds, "BREAKAWAY"), (against, "GOALIE GOING THE OTHER WAY"),
                       (s.get("rebound"), "REBOUND"), (b["lost"], "LOST PUCK PUNISHED"), (s["kind"] == "one-timer", "ONE-TIMER"),
                       (s.get("move") in ("deke", "cross-crease"), "DEKE"), (s.get("move") == "in close", "IN CLOSE")):
        if test:
            return text, p
    return "GOOD SHOT", p


def maps(m):
    """[(frame, frame play is back, dict)]: each period's shots from 0:00 to the next faceoff; then, for the end of the game, (the last frame of play, the
    frame the game's menu comes, [the last period's or overtime's, the whole game's])."""
    t, per, ab = m["t"], m["period"], m.get("abbr") or [m["team1"], m["team2"]]
    out, shots = [], [s for s in m["shotList"] if s["team"] in (0, 1) and s.get("kind") in ("shot", "one-timer", "pass shot", "deflection") and not R.stray(m, s)]

    def one(title, q):
        pts = []
        for s in q:
            z = -1 if xg.attacks_top(m, s["f"], s["team"]) else 1
            pts.append((s["team"], s["x"] * z, s["y"] * z, s.get("xg"), s["result"] == "goal"))      # every shot turned to attack the same end
        return dict(title=title, abbr=ab, shots=pts, count=[sum(p[0] == i for p in pts) for i in (0, 1)], xg=[sum(p[3] or 0 for p in pts if p[0] == i) for i in (0, 1)],
                    goals=[sum(p[0] == i and p[4] for p in pts) for i in (0, 1)])
    last = 3 if any(m["period"][s["f"]] == 3 for s in shots) or any(p == 3 and 0 < c for p, c in zip(per, m["clock"])) else 2
    ends = [f for f in range(1, len(t)) if m["clock"][f] == 0 and m["clock"][f - 1] > 0]
    for p in range(last):
        end = next((f for f in ends if per[f] == p), None)
        back = end and next((f for f in range(end, len(t)) if m["clock"][f] % 300), None)
        if back:
            out.append((end, back, one(f"{('1ST', '2ND', '3RD')[p]} PERIOD SHOTS", [s for s in shots if per[s["f"]] == p])))
    over = next((f for f in ends if per[f] == last), None)
    if over is None and m["goals"]:                                        # overtime ends with a goal
        over = m["goals"][-1]["f"]
    if over is not None:
        menu = ends[-1] if t[ends[-1]] - t[over] > 5000 else len(t) - 1
        out.append((over, menu, [one("OVERTIME SHOTS" if last == 3 else "3RD PERIOD SHOTS", [s for s in shots if per[s["f"]] == last]), one("FULL GAME SHOTS", shots)]))
    return out


def runs(m):
    """Shots on goal in a row, and a team's three minutes without one (regulation)."""
    ab, out, row, team, last = m.get("abbr") or [m["team1"], m["team2"]], [], 0, None, [0, 0]
    el = lambda f: 300 * m["period"][f] + 300 - m["clock"][f]
    on = {s["f"]: s["team"] for s in m["shotList"] if s.get("counted") and s["team"] in (0, 1)}
    for f in range(len(m["t"])):
        if m["period"][f] > 2 or m["clock"][f] > 300:
            break
        if f in on:
            row = row + 1 if on[f] == team else 1
            team = on[f]
            last[team] = el(f)
            if row in IN_A_ROW:
                out.append((f, dict(text=f"{ab[team]}: LAST {row} SHOTS ON GOAL", team=team)))
        for i in (0, 1):
            if m["clock"][f] > 0 and el(f) - last[i] >= DROUGHT:
                out.append((f, dict(text=f"{ab[i]}: NO SHOT ON GOAL IN {DROUGHT // 60}:{DROUGHT % 60:02d}", team=i)))
                last[i] = el(f) + 10 ** 6                                  # once, until his next shot
    return out


GREEN, PURPLE, SIDE = (0, 130, 50), (150, 30, 160), ((20, 90, 220), (225, 80, 0))


def draw_open(d, e, scr, u):
    a = 255 if u < 0.7 else 255 * (1 - u) / 0.3
    p, q = scr(e["px"], e["py"]), scr(e["x"], e["y"])
    n = max(1, int(math.dist(p, q) / 22))
    for j in range(3, n):
        x, y = p[0] + (q[0] - p[0]) * j / n, p[1] + (q[1] - p[1]) * j / n
        d.ellipse([x - 7, y - 7, x + 7, y + 7], fill=R.rgba((255, 255, 255), a))
        d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=R.rgba(GREEN, a))
    R.dashed_ring(d, *q, GREEN, a)
    R.label(d, e, *q, 11 * R.S, ["OPEN MAN", R.chance(e["c"])], GREEN, a, hold=True)


def draw_rebound(d, e, scr, u):
    a = 255 if u < 0.7 else 255 * (1 - u) / 0.3
    q = scr(e["x"], e["y"])
    R.dashed_ring(d, *q, PURPLE, a)
    R.label(d, e, *q, 11 * R.S, ["REBOUND, NO SHOT", R.chance(e["c"])], PURPLE, a)


def draw_run(d, e, u):
    a = 255 * min(1, u / 0.06, (1 - u) / 0.1)
    w = d.textlength(e["text"], font=R.SMALL) / 2 + 18
    x, y = (350 + 940) / 2, R.H - 40
    d.rounded_rectangle([x - w, y - 22, x + w, y + 22], 12, fill=R.rgba((12, 18, 34), a * 0.9), outline=R.rgba(SIDE[e["team"]], a), width=4)
    d.text((x, y), e["text"], font=R.SMALL, fill=R.rgba((255, 255, 255), a), anchor="mm")


def draw_map(d, e, secs, total):
    """Half a rink a team, each attacking the outer end; a ring a shot, as big as its chance, solid for a goal."""
    al = 255 * max(0, min(1, secs / 0.3, (total - secs) / 0.3))
    w, h = 920, 500
    x0, y0 = (R.W - w) // 2, 60
    d.rounded_rectangle([x0, y0, x0 + w, y0 + h], 18, fill=R.rgba((12, 18, 34), al * 0.94), outline=R.rgba((255, 255, 255), al), width=3)
    d.text((x0 + w / 2, y0 + 24), e["title"], font=R.MID, fill=R.rgba((255, 255, 255), al), anchor="mm")
    k = 1.42
    cx, cy = x0 + w / 2, y0 + 106 + 126 * k
    d.rounded_rectangle([cx - 306 * k, cy - 126 * k, cx + 306 * k, cy + 126 * k], 70 * k, fill=R.rgba((225, 240, 250), al), outline=R.rgba((150, 160, 175), al), width=3)
    for y, c, lw in ((0, (220, 60, 60), 4), (R.ZONE, (60, 90, 210), 5), (-R.ZONE, (60, 90, 210), 5), (R.NET_Y, (220, 60, 60), 2), (-R.NET_Y, (220, 60, 60), 2)):
        e2 = (126 if abs(y) < 200 else 108) * k
        d.line([cx + y * k, cy - e2, cx + y * k, cy + e2], fill=R.rgba(c, al), width=lw)
    for s in (1, -1):
        q = sorted((cx + s * R.NET_Y * k, cx + s * (R.NET_Y + 18) * k))
        d.rectangle([q[0], cy - R.POST * k, q[1], cy + R.POST * k], outline=R.rgba((120, 30, 30), al), width=3)
    for team in (0, 1):
        s = -1 if team == 0 else 1                                        # the home team's shots at the left end, the visitors' at the right
        d.text((x0 + (30 if s < 0 else w - 30), y0 + 66), f"{e['abbr'][team]}  {e['count'][team]} TRIES, {e['goals'][team]} GOAL{'S' * (e['goals'][team] != 1)} ({e['xg'][team]:.1f} EXPECTED)", font=R.SMALL,
               fill=R.rgba(tuple(min(255, c + 70) for c in SIDE[team]), al), anchor="lm" if s < 0 else "rm")
    for team, x, y, p, goal in sorted(e["shots"], key=lambda q: (q[4], -(q[3] or 0))):
        s = -1 if team == 0 else 1
        X, Y = cx - s * y * k, cy - s * x * k
        r = 7 + 22 * math.sqrt(p or 0)
        d.ellipse([X - r, Y - r, X + r, Y + r], fill=R.rgba(SIDE[team], al) if goal else None, outline=R.rgba((15, 20, 35) if goal else SIDE[team], al), width=3 if goal else 5)
    d.text((x0 + w / 2, y0 + h - 18), "BIGGER: A BETTER CHANCE.  SOLID: A GOAL", font=R.SMALL, fill=R.rgba((200, 210, 225), al), anchor="mm")
