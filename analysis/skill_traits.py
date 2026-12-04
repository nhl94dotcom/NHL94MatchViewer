"""What do the better players do (2026-12-04, the user)? Both systems (--snes for the SNES). A battery of habits measured for each person in each recorded game with people on both sides, then three questions
of each habit: does it go with better chances than the opponent's in the same game, does it repeat for the same person, and does it hold in games that played no part in finding it.

  measure OUT.jsonl MATCHES_FOLDER_OR_FILE ...    a row per side and game (only numbers, team abbreviations and the match's name)
  report ROWS.jsonl [--fresh=TEXT,TEXT] [--who=FILE] [--ratings=FILE]     rows whose source holds one of the TEXTs are the fresh games: kept out of the finding. FILE (private): {match: [home, away]},
                                                  who it was / his strength (recorded_coaches.ratings): then each habit's rank correlation with strength over people, his mean over his games
Units are the rink's (3 = 1 ft). Times are real seconds (the reactions, holds and air times are split-second ones); lengths of play in game seconds where said.
Live play only (the clock running). "His skater": the one the person controls, not the goalie.

  carrying   his carrier's speed, how often he changes direction, how near the nearest opponent is, time in the slot, how long he keeps the puck, pucks lost per minute carried
  passing    how long he held it first, the share inside 0.6 s, how open the receiver was at the release, forward passes
  value      a map of what having the puck at a spot is worth (xG for less against in the next 15 game seconds, from the library's games): what his carries and his passes added per minute
  shots      how open the shooter was, how far the puck had moved sideways in the second before, how far the goalie was off the line, seconds since getting the puck
  defence    his skater's distance to the puck, the share of time he controls the man nearest the puck, goal-side of it, within 30 of the carrier, switches a minute and what each gained, idle pad
  loose      pucks nobody holds for 0.3 s or more: won against what the two nearest skaters' distances say (a logistic curve over every game); how soon the pad points at it"""
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
from export_match import actions, own_end  # noqa: E402
from reaction_times import direction, within  # noqa: E402
from share_game import load_js_object  # noqa: E402

K, NET = 12, 268


def files(args):
    for a in args:
        p = Path(a)
        for f in (sorted(p.glob("*.js")) if p.is_dir() else [p]):
            if f.name != "season.js":
                yield f


def use(f, system="genesis"):
    s = f.with_name(f.stem + ".summary.json")
    if not s.exists():
        return True                                                      # a converted test game without a summary: the caller named it
    s = json.loads(s.read_text(encoding="utf-8"))
    return s.get("system", "genesis") == system and not s.get("bot") and all(s["humans"]) and s["finished"] and s["fromStart"]


def measure(m, source, name):
    t = np.array(m["t"], float) / 1000
    N = len(t)
    pos = np.array(m["pos"], float).reshape(N, K, 2)
    P = np.array(m["puck"], float).reshape(N, 3)
    own, ctrl, clock, per = (np.array(m[k]) for k in ("owner", "ctrl", "clock", "period"))
    role = np.array(list(m["role"])).reshape(N, K)
    h = 33
    live = np.zeros(N, bool)
    live[h:-h] = (clock[2 * h:] != clock[:-2 * h]) & (per[2 * h:] == per[:-2 * h])
    dt = np.minimum(np.diff(t, append=t[-1]), 0.1)
    on = (role != "x")
    skater = on & (role != "0")
    ends = {}
    for p in np.unique(per):
        f = int(np.nonzero(per == p)[0][len(np.nonzero(per == p)[0]) // 2])
        ends[p] = (own_end(m, f, 0), own_end(m, f, 1))
    e = np.array([[ends[p][0] or 0, ends[p][1] or 0] for p in per], float)
    live &= (e[:, 0] != 0) & (e[:, 1] != 0)
    w = 12                                                               # speeds over 12 samples (0.2 s)
    vel = np.zeros_like(pos)
    vel[w:] = (pos[w:] - pos[:-w]) / np.maximum(t[w:] - t[:-w], 1e-3)[:, None, None]
    sp = np.hypot(vel[..., 0], vel[..., 1])
    sp[sp > 400] = np.nan
    dp = np.hypot(pos[..., 0] - P[:, None, 0], pos[..., 1] - P[:, None, 1])
    xg = lambda s: 0 if s["result"] == "blocked" else s.get("xg") or 0
    shots = [s for s in m["shotList"] if s["team"] in (0, 1)]
    act = actions(m)
    fallen = set().union(*(act[k] for k in ("fall", "down", "injured", "knocked") if k in act))
    A_ = m["anim"]
    up = lambda f, k: A_[(f * K + k) * 4:(f * K + k) * 4 + 4] not in fallen
    vp = np.zeros((N, 2))
    vp[4:] = (P[4:, :2] - P[:-4, :2]) / np.maximum(t[4:] - t[:-4], 1e-3)[:, None]
    pads = {m.get("padTeam", 0): m.get("pad") or [], m.get("pad2Team", 1): m.get("pad2") or []}
    fut = np.zeros((N, 2))                                               # xG each team makes in the next 6 s (15 game s), same period
    for s in shots:
        a = np.searchsorted(t, t[s["f"]] - 6)
        sel = np.arange(a, s["f"] + 1)
        fut[sel[per[sel] == per[s["f"]]], s["team"]] += xg(s)
    rows = []
    for tm in (0, 1):
        r, oth = {}, 1 - tm
        mine, his = slice(tm * 6, tm * 6 + 6), slice(oth * 6, oth * 6 + 6)
        ay = NET * e[:, oth]                                             # the net it attacks
        dy = NET * e[:, tm]
        cs = np.full(N, -1)
        for k in range(tm * 6, tm * 6 + 6):
            cs[((ctrl >> k) & 1 == 1) & on[:, k]] = k
        ii = np.arange(N)
        isg = (cs >= 0) & (role[ii, np.maximum(cs, 0)] == "0")
        sk = (cs >= 0) & ~isg
        cx = pos[ii, np.maximum(cs, 0)]
        csp = sp[ii, np.maximum(cs, 0)]
        pad = np.array(pads.get(tm) or [0] * N)[:N]
        if len(pad) < N:
            pad = np.zeros(N, int)
        arrows = pad & 15
        T = lambda q: float(dt[q].sum())
        od = np.where(skater[:, his][:, :], np.hypot(pos[:, his, 0] - cx[:, None, 0], pos[:, his, 1] - cx[:, None, 1]), 1e9).min(1)
        # ---- carrying
        car = live & sk & (own == cs)
        ct = T(car)
        r["min_puck"] = ct / 60
        r["carry: speed"] = float(np.nanmean(csp[car]))
        r["carry: share slow (under 60 a second)"] = float(np.nanmean(csp[car] < 60))
        ch = np.zeros(N, bool)
        ch[1:] = (arrows[1:] != arrows[:-1])
        r["carry: direction changes a second"] = float((ch & car).sum() / ct)
        r["carry: nearest opponent"] = float(np.median(np.minimum(od[car], 200)))
        r["carry: share with an opponent within 30"] = float((od[car] < 30).mean())
        oy, ox = np.abs(ay - cx[:, 1]), np.abs(cx[:, 0])
        az = car & (np.abs(P[:, 1] - ay) < 180)
        r["carry: attacking zone, share in the slot"] = float(((ox < 45) & (oy < 100))[az].mean())
        r["carry: attacking zone, share by the boards (90+ out)"] = float((ox > 90)[az].mean())
        seg = np.flatnonzero(np.diff(np.r_[0, car.astype(int), 0]))
        cc = [(a, b) for a, b in zip(seg[::2], seg[1::2]) if t[b - 1] - t[a] > 0.1]
        r["carry: length"] = float(np.mean([t[b - 1] - t[a] for a, b in cc]))
        lost = [x for x in m["turnovers"] if x["from"] == tm]
        r["pucks lost a minute with it"] = len(lost) / (ct / 60)
        # ---- passing
        ps = [p for p in m["passes"] if p["team"] == tm and p.get("human") and p["result"] != "pass shot" and live[min(p["f"], N - 1)]]
        hold, openr, fwd, lead, plist = [], [], [], [], []
        for p in ps:
            f = p["f"] - 1
            o = own[f]
            if o < 0 or o // 6 != tm:
                f -= 2
                o = own[f]
            if o < 0 or o // 6 != tm:
                continue
            g = f
            while g > 0 and own[g] == o and f - g < 600:
                g -= 1
            hold.append(t[f] - t[g])
            if p["result"] in ("completed", "one-timer"):
                to = [k for k in range(tm * 6, tm * 6 + 6) if m["roster"][f * K + k] == "0123456789abcdefghijklmnopqrstuvwxyz"[p["to"]]] if p["to"] is not None and p["to"] >= 0 else []
                if to:
                    q = pos[f, to[0]]
                    openr.append(min(150, min([math.hypot(*(pos[f, k] - q)) for k in range(oth * 6, oth * 6 + 6) if skater[f, k]] or [150])))
            g2 = min(N - 1, p["f"] + 5)
            vx, vy = vp[g2]
            best = None
            if math.hypot(vx, vy) > 40:
                for k in range(tm * 6, tm * 6 + 6):
                    if k == o or not on[f, k]:
                        continue
                    qx, qy = pos[f, k] - P[f, :2]
                    L = math.hypot(qx, qy)
                    if L < 15:
                        continue
                    ang = math.degrees(math.acos(max(-1, min(1, (qx * vx + qy * vy) / L / math.hypot(vx, vy)))))
                    if ang < 25 and (best is None or ang + L / 40 < best[0]):
                        best = (ang + L / 40, k, L)
            if best:
                k, L = best[1], best[2]
                gap = 100.0
                ax, by = P[f, :2]
                for j in range(oth * 6, oth * 6 + 6):
                    if on[f, j]:
                        ux, uy = pos[f, k] - P[f, :2]
                        u = max(0.0, min(1.0, ((pos[f, j, 0] - ax) * ux + (pos[f, j, 1] - by) * uy) / (L * L)))
                        if u > 0.05:
                            gap = min(gap, math.hypot(pos[f, j, 0] - ax - u * ux, pos[f, j, 1] - by - u * uy))
                ro = min([150.0] + [math.hypot(*(pos[f, j] - pos[f, k])) for j in range(oth * 6, oth * 6 + 6) if skater[f, j]])
                po = min([150.0] + [math.hypot(*(pos[f, j] - pos[f, o])) for j in range(oth * 6, oth * 6 + 6) if skater[f, j]])
                zone = 0 if abs(P[f, 1] - dy[f]) < 180 else 2 if abs(P[f, 1] - ay[f]) < 180 else 1
                plist.append([round(L), round(gap), round(ro), round(po), zone, int(p["result"] in ("completed", "one-timer")), int(p["result"] == "intercepted"), round(hold[-1], 2)])
            fwd.append(abs(ay[f] - p["y1"]) < abs(ay[f] - p["y0"]) - 25)
        r["pass: seconds held first"] = float(np.median(hold)) if hold else np.nan
        r["pass: share within 0.6 s"] = float(np.mean([x < 0.6 for x in hold])) if hold else np.nan
        r["pass: receiver's nearest opponent"] = float(np.mean(openr)) if openr else np.nan
        r["pass: share forward"] = float(np.mean(fwd)) if fwd else np.nan
        r["pass: completed"] = float(np.mean([p["result"] in ("completed", "one-timer") for p in ps])) if ps else np.nan
        r["pass: a minute with the puck"] = len(ps) / (ct / 60)
        r["pass: share with nobody to aim at"] = 1 - len(plist) / max(1, len(hold))
        # ---- an opponent comes within 30 of his carrier (he wasn't within 45 in the 0.3 s before): the next 1.5 s
        res, f, away2 = defaultdict(int), 20, []
        near = car & (od < 30)
        while f < N - 100:
            if near[f] and (od[f - 18:f] > 30).all() and car[f - 18:f].all():
                o, g = own[f], f
                while g < N - 1 and t[g] - t[f] < 1.5 and own[g] == o and live[g]:
                    g += 1
                if own[g] == o and t[g] - t[f] >= 1.5:
                    res["kept"] += 1
                elif any(p["team"] == tm and abs(p["f"] - g) <= 3 for p in m["passes"]):
                    q = next(p for p in m["passes"] if p["team"] == tm and abs(p["f"] - g) <= 3)
                    res["passed on"] += q["result"] in ("completed", "one-timer")
                    res["passed away"] += q["result"] not in ("completed", "one-timer")
                elif any(abs(x["f"] - g) <= 3 for x in shots if x["team"] == tm):
                    res["shot"] += 1
                elif live[g]:
                    q = g
                    while q < N - 1 and own[q] < 0 and live[q]:
                        q += 1
                    res["kept" if own[q] >= 0 and own[q] // 6 == tm else "knocked off it"] += 1
                i0, i1 = f, min(g, f + 30)
                away2.append(float(ch[i0:i1].sum() / max(0.1, t[i1] - t[i0])))
                f = g + 1
            else:
                f += 1
        n = sum(res.values())
        for k in ("kept", "passed on", "passed away", "shot", "knocked off it"):
            r[f"pressed: {k}"] = res[k] / n if n else np.nan
        r["pressed: times a minute with it"] = n / (ct / 60)
        r["pressed: direction changes a second then"] = float(np.mean(away2)) if away2 else np.nan
        # ---- shots (no penalty shots)
        S = [s for s in shots if s["team"] == tm and s["f"] < N and live[s["f"]]]
        so, sw, sg, sd, sq, gm, off0, spd = [], [], [], [], [], [], [], []
        for s in S:
            f = s["f"]
            near = [math.hypot(pos[f, k, 0] - s["x"], pos[f, k, 1] - s["y"]) for k in range(oth * 6, oth * 6 + 6) if skater[f, k]]
            so.append(min(100, min(near or [100])))
            g = np.searchsorted(t, t[f] - 1)
            sw.append(min(250, np.ptp(P[g:f + 1, 0])))
            if s.get("gOff") is not None:
                sg.append(min(60, s["gOff"]))
            gk = [k for k in range(oth * 6, oth * 6 + 6) if role[f, k] == "0"]
            if gk:
                gm.append(min(80, np.ptp(pos[g:f + 1, gk[0], 0])))
            spd.append(float(np.nan_to_num(sp[f, own[max(0, f - 3)]])) if own[max(0, f - 3)] >= 0 else np.nan)
            sd.append(math.hypot(s["x"], s["y"] - ay[f]))
            o = own[max(0, f - 2)]
            k = f - 2
            while k > 0 and own[k] == o and f - k < 600:
                k -= 1
            sq.append(t[f] - t[k])
        mean = lambda v: float(np.mean(v)) if len(v) else np.nan
        r["shot: shooter's nearest opponent"], r["shot: puck's sideways travel in the second before"], r["shot: goalie off the line"] = mean(so), mean(sw), mean(sg)
        r["shot: goalie's own travel in the second before"], r["shot: shooter's speed"] = mean(gm), float(np.nanmean(spd)) if np.isfinite(spd).any() else np.nan
        dk = [x for x in S if x.get("move") == "deke"]
        r["shot: share dekes"], r["shot: xG of a deke"] = len(dk) / max(1, len(S)), mean([xg(x) for x in dk])
        r["shot: share one-timers"], r["shot: xG of a one-timer"] = mean([x["kind"] == "one-timer" for x in S]), mean([xg(x) for x in S if x["kind"] == "one-timer"])
        r["shot: xG an attempt"] = mean([xg(x) for x in S])
        r["shot: share taken over by a person in net mid-shot"] = mean(["gTake" in x for x in S])
        r["shot: share from within 110 out"] = mean([x < 110 for x in sd])
        r["shot: share after a teammate's pass"] = mean(["assist" in x for x in S])
        r["shot: a minute with the puck"] = len(S) / (ct / 60)
        r["shot: distance"], r["shot: share within 0.6 s of getting the puck"] = mean(sd), mean([x < 0.6 for x in sq])
        # ---- defending: the other team's skater or goalie has it
        d = live & (own >= oth * 6) & (own < oth * 6 + 6)
        ds = d & sk
        md = np.where(skater[:, mine], dp[:, mine], 1e9)
        cd = dp[ii, np.maximum(cs, 0)]
        r["min_def"] = T(d) / 60
        r["defend: his skater's distance to the puck"] = float(np.median(cd[ds]))
        r["defend: controls the man nearest the puck"] = float((cd <= md.min(1) + 0.5)[ds].mean())
        out_p, out_c = np.abs(P[:, 1] - dy), np.abs(cx[:, 1] - dy)
        r["defend: his skater goal-side of the puck"] = float((out_c < out_p)[ds].mean())
        r["defend: within 30 of the puck"] = float((cd < 30)[ds].mean())
        oz = ds & (out_p < 180)
        r["defend own zone: his skater in the slot"] = float(((ox < 45) & (out_c < 110))[oz].mean())
        r["defend own zone: within 30 of the puck"] = float((cd < 30)[oz].mean())
        r["defend: his skater's speed"] = float(np.nanmean(csp[ds]))
        r["defend: no direction held"] = float((arrows == 0)[ds].mean())
        r["defend: direction changes a second"] = float((ch & ds).sum() / T(ds))
        sws = np.flatnonzero((cs[1:] != cs[:-1]) & ds[1:] & ds[:-1]) + 1
        r["defend: switches a minute"] = len(sws) / (T(d) / 60)
        r["defend: a switch brings him nearer the puck by"] = mean([cd[f - 1] - cd[f] for f in sws])
        r["defend: share of switches from caught up ice to goal-side, less the reverse"] = mean([(out_c[f] < out_p[f]) * 1.0 - (out_c[f - 1] < out_p[f - 1]) for f in sws])
        # chasing: the carrier within 60 and his skater closing on him
        r["defend: pucks won a minute"] = sum(x["from"] == oth for x in m["turnovers"]) / (T(d) / 60)
        r["defend: pucks won by his own skater, share"] = mean([bool(cs[max(0, x["f"] - 12)] == own[x["f"]]) for x in m["turnovers"] if x["from"] == oth and x["f"] < N])
        # ---- loose pucks
        L = live & (own < 0)
        sgm = np.flatnonzero(np.diff(np.r_[0, L.astype(int), 0]))
        races, react = [], []
        away = np.array(sorted([p["f"] for p in m["passes"]] + [x["f"] for x in shots]) or [-99])      # a pass or a shot on its way isn't a race
        for a, b in zip(sgm[::2], sgm[1::2]):
            if t[min(b, N - 1)] - t[a] < 0.3 or a == 0 or b >= N or own[b] < 0 or not live[a - 1] or np.abs(away - a).min() <= 12:
                continue
            f = min(a + 12, b - 1)
            tx, ty = P[f, 0] + 0.35 * vp[f, 0], P[f, 1] + 0.35 * vp[f, 1]
            x = [min([1e9] + [math.hypot(pos[f, k, 0] - tx, pos[f, k, 1] - ty) for k in range(q * 6, q * 6 + 6) if skater[f, k] and k != own[a - 1] and up(f, k)]) for q in (tm, oth)]
            if max(x) > 1e8:
                continue
            races.append([float(x[1] - x[0]), int(own[b] // 6 == tm), int(bool(sk[f]) and cd[f] <= x[0] + .5)])
            if sk[a] and cd[a] < 150 and not within(direction(int(arrows[a])), P[a, 0] - cx[a, 0], P[a, 1] - cx[a, 1]):
                for g in range(a, min(N, a + 95)):
                    if t[g] - t[a] > 1.5:
                        break
                    if within(direction(int(arrows[g])), P[g, 0] - cx[g, 0], P[g, 1] - cx[g, 1]):
                        react.append(t[g] - t[a])
                        break
        r["loose: seconds until he heads for it"] = float(np.median(react)) if react else np.nan
        r["loose: he controls the nearest man"] = mean([x[2] for x in races])
        react = []
        for x in m["turnovers"]:
            f = x["f"]
            if x["from"] == tm and f < N and sk[f] and live[f] and cd[f] < 200 and not within(direction(int(arrows[f])), P[f, 0] - cx[f, 0], P[f, 1] - cx[f, 1]):
                for g in range(f, min(N, f + 95)):
                    c = cs[g]
                    if c >= 0 and within(direction(int(arrows[g])), P[g, 0] - pos[g, c, 0], P[g, 1] - pos[g, c, 1]):
                        react.append(t[g] - t[f])
                        break
        r["lost it: seconds until he heads for the puck"] = float(np.median(react)) if react else np.nan
        # ---- the goalie
        A = [s for s in shots if s["team"] == oth and s["f"] < N]
        r["goalie: share of shots faced with him in net"] = mean([bool(isg[s["f"]]) for s in A])
        r["goalie: share of the other team's time"] = float(isg[d].mean())
        # ---- the value of having the puck: samples for the map, and his carries and passes for later
        val = []
        pick = np.flatnonzero(live & (own >= tm * 6) & (own < tm * 6 + 6))[::15]
        for f in pick:
            val.append([round(float(P[f, 0] * np.sign(ay[f]))), round(float(NET * 2 - abs(ay[f] - P[f, 1])) if abs(ay[f] - P[f, 1]) < 600 else 0), round(float(fut[f, tm] - fut[f, oth]), 3)])
        spot = lambda x, y, f: [round(float(x * np.sign(ay[f]))), round(float(NET * 2 - abs(ay[f] - y)))]
        acts = [["carry"] + spot(*P[a, :2], a) + spot(*P[b - 1, :2], b - 1) for a, b in cc]
        acts += [["pass" if p["result"] in ("completed", "one-timer") else "lost"] + spot(p["x0"], p["y0"], min(p["f"], N - 1)) + spot(p["x1"], p["y1"], min(p["f"], N - 1)) for p in ps]
        acts += [["turnover"] + spot(x["x"], x["y"], min(x["f"], N - 1)) + [0, 0] for x in lost if x.get("how") != "pass picked off"]
        rows.append({"source": source, "name": name, "team": tm, "abbr": m["abbr"][tm], "opp": m["abbr"][oth], "goals": m["score"][2 * (N - 1) + tm], "xg": round(sum(xg(s) for s in shots if s["team"] == tm), 3),
                     "attempts": len(S), "m": r, "races": races, "plist": plist, "val": val, "acts": acts})
    for a in (0, 1):
        rows[a]["xga"], rows[a]["ga"] = rows[1 - a]["xg"], rows[1 - a]["goals"]
    return rows


def spear(x, y):
    rk = lambda v: np.argsort(np.argsort(v)).astype(float)
    a, b = rk(np.asarray(x)), rk(np.asarray(y))
    return float(np.corrcoef(a, b)[0, 1]) if a.std() and b.std() else np.nan


def report(args):
    fresh = [x for a in args if a.startswith("--fresh=") for x in a[8:].split(",")]
    who = json.loads(Path(next(a[6:] for a in args if a.startswith("--who="))).read_text()) if any(a.startswith("--who=") for a in args) else {}
    R = [json.loads(x) for a in args if not a.startswith("--") for x in open(a)]
    new = lambda q: any(x in q["source"] for x in fresh)
    lib = [q for q in R if not new(q)]
    # the value map: net xG in the next 15 game s by where the puck is (from his own net 0 to the other 536, x as he attacks up), neighbours lent in
    S, C = np.zeros((10, 14)), np.zeros((10, 14))
    cell = lambda x, y: (min(9, max(0, int((x + 150) // 30))), min(13, max(0, int(y // 40))))
    for q in lib:
        for x, y, v in q["val"]:
            S[cell(x, y)] += v
            C[cell(x, y)] += 1
    V = np.zeros_like(S)
    for i in range(10):
        for j in range(14):
            a = np.s_[max(0, i - 1):i + 2, max(0, j - 1):j + 2]
            V[i, j] = (S[a].sum() + 3 * S[i, j]) / max(1, C[a].sum() + 3 * C[i, j])
    v = lambda x, y: V[cell(x, y)]
    print("value of having the puck (net xG, next 15 game s), by distance from his own goal line:", " ".join(f"{(S[:, j].sum() / max(1, C[:, j].sum())):+.3f}" for j in range(14)))
    # loose pucks: the chance to win by how much nearer his nearest man is
    X = np.array([[x[0], x[1]] for q in lib for x in q["races"]])
    z, b = np.clip(X[:, 0], -80, 80), 0.0
    for _ in range(30):
        pr = 1 / (1 + np.exp(-b * z))
        b += ((X[:, 1] - pr) * z).sum() / (pr * (1 - pr) * z * z).sum()
    print(f"loose pucks: {len(X) // 2} races; 20 units nearer wins {100 / (1 + math.exp(-20 * b)):.0f}%")
    # passes: the chance one gets there from its length, the lane's gap, how open the man is, the pressure on the passer, the zone
    feat = lambda z: np.c_[np.ones(len(z)), z[:, 0] / 100, (z[:, 0] / 100) ** 2, np.minimum(z[:, 1], 40) / 20, (np.minimum(z[:, 1], 40) / 20) ** 2, np.minimum(z[:, 2], 100) / 50, np.minimum(z[:, 3], 80) / 40, z[:, 4] == 0, z[:, 4] == 2]
    Z = np.array([x for q in lib for x in q["plist"]], float)
    F, w = feat(Z), np.zeros(9)
    for _ in range(25):
        pr = 1 / (1 + np.exp(-F @ w))
        w += np.linalg.solve((F * (pr * (1 - pr))[:, None]).T @ F + np.eye(9), F.T @ (Z[:, 5] - pr) - w)
    pr = 1 / (1 + np.exp(-F @ w))
    print(f"passes at a man: {len(Z)}, {100 * Z[:, 5].mean():.0f}% got there; by the model's fifths:", " ".join(f"{100 * pr[i].mean():.0f}/{100 * Z[i, 5].mean():.0f}" for i in np.array_split(np.argsort(pr), 5)))
    for q in R:
        z = np.array(q["plist"], float)
        e = 1 / (1 + np.exp(-feat(z) @ w))
        q["m"].update({"pass choice: the chance his passes had": float(e.mean()), "pass choice: share under 50%": float((e < 0.5).mean()), "pass choice: share under 50%, own and neutral zones": float((e[z[:, 4] < 2] < 0.5).mean()),
                       "pass choice: share under 50%, attacking zone": float((e[z[:, 4] == 2] < 0.5).mean()) if (z[:, 4] == 2).any() else np.nan,
                       "pass execution: completed above that": float((z[:, 5] - e).mean()), "pass choice: length": float(z[:, 0].mean()), "pass choice: the lane's gap": float(z[:, 1].mean()), "pass choice: with an opponent within 30": float((z[:, 3] < 30).mean())})
        rush = z[:, 7] < 0.6
        q["m"]["pass choice: chance of those inside 0.6 s less the later ones"] = float(e[rush].mean() - e[~rush].mean()) if rush.any() and (~rush).any() else np.nan
    for q in R:
        d, M = defaultdict(list), q["m"]
        for k, x0, y0, x1, y1 in q["acts"]:
            d[k].append(v(x1, y1) - v(x0, y0) if k in ("carry", "pass") else -v(-x1, 536 - y1) - v(x0, y0) if k == "lost" else -v(-x0, 536 - y0) - v(x0, y0))
        for k, n in (("carry", "value: added by carrying, a minute with it"), ("pass", "value: added by completed passes, a minute with it"), ("lost", "value: lost by passes picked off, a minute with it"), ("turnover", "value: lost by other lost pucks, a minute with it")):
            M[n] = sum(d[k]) / M["min_puck"]
        M["value: all of it, a minute with it"] = sum(sum(x) for x in d.values()) / M["min_puck"]
        M["loose: won above what the distances say, of 100"] = 100 * float(np.mean([w - 1 / (1 + math.exp(-b * max(-80, min(80, x)))) for x, w, _ in q["races"]])) if q["races"] else np.nan
        M["loose: his nearest man is the nearer by"] = float(np.mean([max(-80, min(80, x[0])) for x in q["races"]])) if q["races"] else np.nan
    G = defaultdict(dict)
    for q in R:
        G[q["source"], q["name"]][q["team"]] = q
    A = [g for g in G.values() if not new(g[0])]
    B = [g for g in G.values() if new(g[0])]
    rng = np.random.default_rng(1)
    names = [k for k in R[0]["m"] if not k.startswith("min_")]
    dx = lambda Z: np.array([g[0]["xg"] - g[1]["xg"] for g in Z])
    dm = lambda Z, k: np.array([(g[0]["m"].get(k) or 0) - (g[1]["m"].get(k) or 0) if np.isfinite(g[0]["m"].get(k, np.nan)) and np.isfinite(g[1]["m"].get(k, np.nan)) else 0 for g in Z])
    ya, yb = dx(A), dx(B)
    null = np.sort([max(abs(spear(dm(A, k), p)) for k in names) for p in (rng.permutation(ya) * rng.choice([-1, 1], len(ya)) for _ in range(200))])
    print(f"{len(A)} games to look in, {len(B)} fresh ones. {len(names)} habits; the strongest link chance gives among that many: {null[100]:.2f} (median), {null[190]:.2f} (1 time in 20)")
    P = defaultdict(list)
    for q in R:
        w = who.get(q["name"], [None, None])[q["team"]]
        if w:
            P[w].append(q)
    P = {k: x for k, x in P.items() if len(x) >= 3}
    rep = {}
    for k in names:                                                      # how much of the spread is between people (intraclass correlation)
        g = [np.array([q["m"][k] for q in x if np.isfinite(q["m"].get(k, np.nan))]) for x in P.values()]
        g = [x for x in g if len(x) >= 3]
        n, a = sum(map(len, g)), len(g)
        if a < 3:
            rep[k] = np.nan
            continue
        mu = np.concatenate(g).mean()
        msb, msw = sum(len(x) * (x.mean() - mu) ** 2 for x in g) / (a - 1), sum(((x - x.mean()) ** 2).sum() for x in g) / (n - a)
        n0 = (n - sum(len(x) ** 2 for x in g) / n) / (a - 1)
        rep[k] = (msb - msw) / (msb + (n0 - 1) * msw)
    rate = json.loads(Path(next(a[10:] for a in args if a.startswith("--ratings="))).read_text()) if any(a.startswith("--ratings=") for a in args) else {}
    by = defaultdict(list)
    for q in R:
        x = (rate.get(q["name"]) or [None, None])[q["team"]]
        if x and not new(q):
            by[x].append(q)
    by = {k: x for k, x in by.items() if len(x) >= 2}

    def strength(k):
        z = [(x, np.nanmean([q["m"].get(k, np.nan) for q in g])) for x, g in by.items()]
        z = [a for a in z if np.isfinite(a[1])]
        return spear([a[0] for a in z], [a[1] for a in z]) if len(z) > 4 else np.nan
    if by:
        print("rated people with two or more games:", {k: len(x) for k, x in sorted(by.items())}, "; a rank correlation of", round(float(np.sort([abs(spear(np.arange(len(by)), rng.permutation(len(by)))) for _ in range(4000)])[3800]), 2), "comes by chance 1 time in 20 for one habit")
    print("people with three or more games:", {k: len(x) for k, x in P.items()})
    print(f"{'habit':78}{'link':>6}{'fresh':>7}{'repeats':>9}{'strength':>9} | mean, side with the better chances / the other (first games) | fresh")
    for k in sorted(names, key=lambda k: -abs(spear(dm(A, k), ya))):
        def mm(Z, y):
            w = [g[0 if d > 0 else 1]["m"].get(k, np.nan) for g, d in zip(Z, y)]
            l = [g[1 if d > 0 else 0]["m"].get(k, np.nan) for g, d in zip(Z, y)]
            return f"{np.nanmean(w):8.2f} /{np.nanmean(l):8.2f}"
        print(f"{k[:77]:78}{spear(dm(A, k), ya):+6.2f}{spear(dm(B, k), yb) if B else 0:+7.2f}{rep[k]:9.2f}{strength(k):+9.2f} | {mm(A, ya)} | {mm(B, yb) if B else ''}")
    if who:
        print("\nby person (mean):", " ".join(f"{k}({len(x)})" for k, x in P.items()))
        for k in names:
            print(f"{k[:70]:72}" + "".join(f"{np.nanmean([q['m'].get(k, np.nan) for q in x]):9.2f}" for x in P.values()))


def main():
    cmd, args = sys.argv[1], sys.argv[2:]
    system = "snes" if "--snes" in args else "genesis"
    args = [a for a in args if a != "--snes"]
    if cmd == "measure":
        out = Path(args[0])
        done = {json.loads(x)["name"] for x in open(out)} if out.exists() else set()
        with open(out, "a") as fh:
            for f in files(args[1:]):
                if f.stem in done or not use(f, system):
                    continue
                m = json.loads(load_js_object(f))
                for r in measure(m, f.parent.parent.name, f.stem):
                    fh.write(json.dumps(r) + "\n")
                fh.flush()
                print(f.stem, flush=True)
    if cmd == "report":
        report(args)


if __name__ == "__main__":
    main()
