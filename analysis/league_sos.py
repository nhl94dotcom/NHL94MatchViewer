"""Strength of schedule and a rating that moves while a player is away, for every player in the league result databases
(2026-12-23, asked for by a league member through the user). Both systems, every league, regular season and playoffs; simulated games left out.
The tables have people's names, so they go to %USERPROFILE%\\NHL94_League_Data\\strength_of_schedule only; this prints aggregates.

Three ratings, all on the Elo scale (1500 average, 400 points = 10 to 1 odds):

1. Glicko (Glickman's Glicko-1). Each day is a rating period. RD (the rating's uncertainty) grows while a player is away, from 50 back to
   350 over RD_YEARS years. R moves only when the player plays.
2. The requested strength-of-schedule step:  SoS = sum(R_i * w_i) / sum(w_i)  over every game, R_i the opponent's Glicko rating now,
   w_i = 1 / RD_i^2 (an opponent whose rating is uncertain counts less);  R_final = R + k * (SoS - R),  k = K_SOS.
3. Re-rated from the opponents ("rating now"): each player's rating is the one that best explains all of his own results against his
   opponents' ratings now, his games weighted by age counted back from his own last game (half-life HALF_LIFE years: his recent form, and
   an absent player's games don't fade), with a light pull to 1500 (PRIOR_SD) for players with few games. Solved for everybody at once, so
   when your old opponents win or lose later, your rating moves with them while you are away: the opponents' opponents, all the way down.
   "drift" is how far it moved since your last game, your own games unchanged (the same solve with the opponents' ratings at the quarter
   your last game was in), less the whole pool's move over the same time (the median player then: newcomers are mostly weaker, so the
   players who stay all rise against the 1500 anchor, the average player ever).

Checked by predicting the future: at each quarter from 2016, the next quarter's games between players with 30+ earlier games, from
Glicko's R, R_final and the rating now as each stood at the quarter's start (log loss, lower is better; ties count half).

python analysis/league_sos.py            both systems: the tables and the check
"""
import csv
import math
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from league_flow_study import DATA, FILES, load, result  # noqa: E402

OUT = DATA / "strength_of_schedule"
OUTLIERS = {"SNES_3v3_Pond_Hockey_League", "SNES_3v3_Pond_Hockey_League-A", "SNES_3v3_Pond_Hockey_League-B",
            "Two_Teams_and_Zero_Friends_GENS_S1", "Two_Teams_and_Zero_Friends_SNES_S1"}   # not the same game (coach_rating.py)
Q = math.log(10) / 400
RD_MIN, RD_MAX, RD_YEARS = 50.0, 350.0, 3.0
C2 = (RD_MAX ** 2 - RD_MIN ** 2) / (RD_YEARS * 365.25)      # RD^2 added per day away
K_SOS = 0.2
HALF_LIFE = 2.0
PRIOR_SD = 200.0
MIN_PRIOR = 30


def day(text):
    p = text.replace("-", " ").replace(":", " ").split()
    try:
        return date(int(p[0]), int(p[1]), int(p[2])).toordinal()
    except (ValueError, IndexError):
        return None


def display_names(name):
    """Each lower-cased name's most used spelling."""
    csv.field_size_limit(10 ** 9)
    c = defaultdict(Counter)
    with open(DATA / name, encoding="utf-8", errors="replace", newline="") as fh:
        for r in csv.DictReader(fh):
            for col in ("HomePlayer", "AwayPlayer"):
                c[r[col].strip().lower()][r[col].strip()] += 1
    return {k: v.most_common(1)[0][0] for k, v in c.items()}


def games_of(name):
    gs = []
    for g in load(name):
        d = day(g["date"])
        if g["hp"] and g["ap"] and g["hp"] != g["ap"] and d and g["league"] not in OUTLIERS:
            g["day"] = d
            gs.append(g)
    gs.sort(key=lambda g: (g["day"], g["date"]))
    return gs


# ---- 1. Glicko-1, one rating period a day ----

def g_rd(rd):
    return 1 / math.sqrt(1 + 3 * Q * Q * rd * rd / math.pi ** 2)


def glicko(games, snapshots=()):
    """R, RD (RD as of each player's last game) and last day; with snapshots, {day: (R, RD inflated to that day)} taken before that day's games."""
    R, RD, last = {}, {}, {}
    snaps, want = {}, sorted(snapshots)
    by_day = defaultdict(list)
    for g in games:
        by_day[g["day"]].append(g)
    for d in sorted(by_day):
        while want and want[0] <= d:
            s = want.pop(0)
            snaps[s] = {p: (R[p], min(RD_MAX, math.sqrt(RD[p] ** 2 + C2 * (s - last[p])))) for p in R}
        pre = {}
        for g in by_day[d]:
            for p in (g["hp"], g["ap"]):
                if p not in pre:
                    pre[p] = (R.get(p, 1500.0), min(RD_MAX, math.sqrt(RD[p] ** 2 + C2 * (d - last[p]))) if p in R else RD_MAX)
        acc = defaultdict(lambda: [0.0, 0.0])        # sum g^2 E (1-E), sum g (s - E)
        for g in by_day[d]:
            s = result(g)
            for me, op, sc in ((g["hp"], g["ap"], s), (g["ap"], g["hp"], 1 - s)):
                rm, _ = pre[me]
                ro, rdo = pre[op]
                gg = g_rd(rdo)
                e = 1 / (1 + 10 ** (-gg * (rm - ro) / 400))
                acc[me][0] += gg * gg * e * (1 - e)
                acc[me][1] += gg * (sc - e)
        for p, (v, delta) in acc.items():
            r0, rd0 = pre[p]
            d2 = 1 / (Q * Q * v)
            denom = 1 / rd0 ** 2 + 1 / d2
            R[p] = r0 + Q / denom * delta
            RD[p] = max(RD_MIN, math.sqrt(1 / denom))
            last[p] = d
    for s in want:
        snaps[s] = {p: (R[p], min(RD_MAX, math.sqrt(RD[p] ** 2 + C2 * (s - last[p])))) for p in R}
    return R, RD, last, snaps


def sos_final(games, R, RDnow):
    """The requested step: SoS from the opponents' ratings and RDs now, R_final = R + k (SoS - R)."""
    num, den = defaultdict(float), defaultdict(float)
    for g in games:
        for me, op in ((g["hp"], g["ap"]), (g["ap"], g["hp"])):
            if op in R:
                w = 1 / RDnow[op] ** 2
                num[me] += R[op] * w
                den[me] += w
    sos = {p: num[p] / den[p] for p in den}
    return sos, {p: R[p] + K_SOS * (sos[p] - R[p]) for p in sos}


# ---- 3. re-rated from the opponents ----

def rerate(games, until=None, iters=400):
    """The rating now: each player's own games, weighted back from his own last game, against everyone's ratings, solved together."""
    gs = [g for g in games if until is None or g["day"] < until]
    if not gs:
        return {}, {}, None
    names = sorted({g["hp"] for g in gs} | {g["ap"] for g in gs})
    ix = {p: i for i, p in enumerate(names)}
    h = np.array([ix[g["hp"]] for g in gs])
    a = np.array([ix[g["ap"]] for g in gs])
    d = np.array([g["day"] for g in gs], dtype=float)
    s = np.array([result(g) for g in gs])
    last = np.zeros(len(names))
    np.maximum.at(last, h, d)
    np.maximum.at(last, a, d)
    wh = 0.5 ** ((last[h] - d) / (HALF_LIFE * 365.25))   # weight in the home player's own equation
    wa = 0.5 ** ((last[a] - d) / (HALF_LIFE * 365.25))
    r = np.full(len(names), 1500.0)
    prec = 1 / PRIOR_SD ** 2
    for _ in range(iters):
        p = 1 / (1 + 10 ** (-(r[h] - r[a]) / 400))
        n_ = len(names)
        grad = np.bincount(h, wh * Q * (s - p), n_) - np.bincount(a, wa * Q * (s - p), n_)
        hess = np.bincount(h, wh * Q * Q * p * (1 - p), n_) + np.bincount(a, wa * Q * Q * p * (1 - p), n_)
        grad -= prec * (r - 1500)
        hess += prec
        step = np.clip(grad / hess, -100, 100)
        r += step
        if np.abs(step).max() < 0.01:
            break
    rating = dict(zip(names, r))
    return rating, {p: last[i] for p, i in ix.items()}, (h, a, d, s, wh, wa, names)


def solve_one(my_games, opp_rating):
    """One player's rating from his own (weighted) games against given opponent ratings."""
    r = 1500.0
    for _ in range(100):
        grad, hess = -(r - 1500) / PRIOR_SD ** 2, 1 / PRIOR_SD ** 2
        for op, sc, w in my_games:
            if op not in opp_rating:
                continue
            p = 1 / (1 + 10 ** (-(r - opp_rating[op]) / 400))
            grad += w * Q * (sc - p)
            hess += w * Q * Q * p * (1 - p)
        step = max(-100, min(100, grad / hess))
        r += step
        if abs(step) < 0.01:
            break
    return r


def quarters(first, last_day):
    out = []
    y, m = date.fromordinal(first).year, 1
    while True:
        d = date(y, m, 1).toordinal()
        if d > last_day:
            return out
        if d > first:
            out.append(d)
        m += 3
        if m > 12:
            y, m = y + 1, 1


def logloss(p, s):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -(s * math.log(p) + (1 - s) * math.log(1 - p))


def run(fname, label):
    names = display_names(fname)
    games = games_of(fname)
    today = games[-1]["day"]
    qs = quarters(games[0]["day"], today + 1)
    R, RD, glast, gsnaps = glicko(games, qs + [today + 1])
    RDnow = gsnaps[today + 1]
    RDn = {p: v[1] for p, v in RDnow.items()}
    sos, final = sos_final(games, R, RDn)
    now, last, _ = rerate(games)

    # the rating at each quarter (for drift and the check)
    snap_now = {}
    for qd in qs:
        if qd >= date(2016, 1, 1).toordinal():
            snap_now[qd] = rerate(games, until=qd)[0]

    # drift: my own games as of my last game, against my opponents' ratings at the quarter my last game was in, and now
    mine = defaultdict(list)
    for g in games:
        s = result(g)
        mine[g["hp"]].append((g["ap"], s, g["day"]))
        mine[g["ap"]].append((g["hp"], 1 - s, g["day"]))
    # the whole pool's move from each quarter to now (players come and go, and the 1500 anchor is the average player ever): taken out of
    # drift, so drift is how you moved against the others, the median player who was there then moving 0
    shift = {qd: float(np.median([now[p] - r for p, r in snap.items()])) for qd, snap in snap_now.items()}
    drift = {}
    for p, lst in mine.items():
        later = [qd for qd in snap_now if qd > last[p]]
        if not later:
            continue
        then = snap_now[later[0]]
        w = [(op, sc, 0.5 ** ((last[p] - dd) / (HALF_LIFE * 365.25))) for op, sc, dd in lst]
        then_opp = dict(then)
        then_opp.update({op: now[op] for op, _, _ in lst if op not in then})   # an opponent first seen in that same quarter
        drift[p] = solve_one(w, now) - solve_one(w, then_opp) - shift[later[0]]

    # check: the next quarter's games from each rating as it stood
    seen = Counter()
    ll = defaultdict(float)
    n = 0
    qlist = sorted(snap_now)
    gi = 0
    for qi, qd in enumerate(qlist):
        nxt = qlist[qi + 1] if qi + 1 < len(qlist) else today + 1
        while gi < len(games) and games[gi]["day"] < qd:
            seen[games[gi]["hp"]] += 1
            seen[games[gi]["ap"]] += 1
            gi += 1
        gR = gsnaps[qd]
        gRD = {p: v[1] for p, v in gR.items()}
        gpast = [g for g in games if g["day"] < qd]
        _, gfin = sos_final(gpast, {p: v[0] for p, v in gR.items()}, gRD)
        rn = snap_now[qd]
        j = gi
        while j < len(games) and games[j]["day"] < nxt:
            g = games[j]
            j += 1
            if seen[g["hp"]] < MIN_PRIOR or seen[g["ap"]] < MIN_PRIOR:
                continue
            s = result(g)
            for key, rh, ra in (("glicko R", gR[g["hp"]][0], gR[g["ap"]][0]),
                                ("R_final (SoS step)", gfin.get(g["hp"], 1500), gfin.get(g["ap"], 1500)),
                                ("rating now (re-rated)", rn[g["hp"]], rn[g["ap"]])):
                ll[key] += logloss(1 / (1 + 10 ** (-(rh - ra) / 400)), s)
            n += 1

    # tables
    OUT.mkdir(parents=True, exist_ok=True)
    opp_games = defaultdict(Counter)
    rec = defaultdict(lambda: [0, 0, 0])
    for g in games:
        s = result(g)
        opp_games[g["hp"]][g["ap"]] += 1
        opp_games[g["ap"]][g["hp"]] += 1
        k = tuple(sorted((g["hp"], g["ap"])))
        winner_first = (s == 1) == (g["hp"] == k[0])
        rec[k][2 if s == 0.5 else 0 if winner_first else 1] += 1
    rows = []
    for p in now:
        ops = opp_games[p]
        ng = sum(ops.values())
        sos_now = sum(now[o] * c for o, c in ops.items()) / ng
        rows.append([names.get(p, p), ng, len(ops), date.fromordinal(int(last[p])).isoformat(),
                     round(R[p]), round(RDn[p]), round(sos.get(p, 1500)), round(final.get(p, R[p])),
                     round(now[p]), round(drift.get(p, 0.0), 1), round(sos_now)])
    rows.sort(key=lambda r: -r[8])
    with open(OUT / f"sos_{label}.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["player", "games", "opponents", "last_game", "glicko_R", "glicko_RD_now", "SoS_glicko", "R_final_k0.2",
                     "rating_now", "drift_since_last_game", "SoS_now"])
        w.writerows(rows)
    with open(OUT / f"head_to_head_{label}.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["player", "opponent", "games", "wins", "losses", "ties", "player_rating_now", "opponent_rating_now"])
        for (a_, b_), (wa_, wb_, t_) in sorted(rec.items(), key=lambda kv: -sum(kv[1])):
            for x, y, wx, wy in ((a_, b_, wa_, wb_), (b_, a_, wb_, wa_)):
                w.writerow([names.get(x, x), names.get(y, y), wx + wy + t_, wx, wy, t_, round(now[x]), round(now[y])])

    # aggregates only
    print(f"\n{label}: {len(games)} games, {len(now)} players, {games[0]['date'][:10]} to {games[-1]['date'][:10]}")
    print(f"  check, the next quarter's games between players with {MIN_PRIOR}+ earlier games: {n} games, log loss (lower is better; a coin is 0.693)")
    for key, v in ll.items():
        print(f"    {key:24s} {v / max(1, n):.4f}")
    act = [p for p in now if opp_games[p] and sum(opp_games[p].values()) >= 30]
    dr = np.array([drift[p] for p in act if p in drift and last[p] < today - 365])
    if len(dr):
        print(f"  drift while away, players with 30+ games, away a year or more ({len(dr)}): "
              f"median {np.median(np.abs(dr)):.0f} points either way, 90% within {np.percentile(np.abs(dr), 90):.0f}, largest {np.abs(dr).max():.0f}")
    sv = np.array([sum(now[o] * c for o, c in opp_games[p].items()) / sum(opp_games[p].values()) for p in act])
    print(f"  SoS now, players with 30+ games ({len(act)}): 10th to 90th percentile {np.percentile(sv, 10):.0f} to {np.percentile(sv, 90):.0f}")
    print(f"  tables: {OUT / f'sos_{label}.csv'} and head_to_head_{label}.csv")


def main():
    for fname, label in FILES:
        run(fname, label)


if __name__ == "__main__":
    main()
