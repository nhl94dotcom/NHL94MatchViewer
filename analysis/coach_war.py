"""Wins above replacement for league coaches, a first version (2026-12-01, the user: "a WAR-like metric for the human
coaches"). From the league result database outside the repository (%USERPROFILE%\\NHL94_League_Data); prints aggregates
only, and writes the table with people's names to that folder, never to the repo. Method and results: docs/COACH_WAR.md.

Scope: the Classic leagues (retail rosters: a team means the same team in every season, so its strength can be told
apart from the coach's), regular-season games. A season is a league.

Goals split exactly into shots x goals per shot, so a coach's goals a game above an average coach split into four parts:
  generation   more shots than an average coach would get with that team against that opponent
  finishing    more goals per shot than expected (chance quality and finishing together: the database has no xG)
  suppression  fewer shots against
  keeping      fewer goals per shot against (the goalie: manual in the Genesis leagues, the computer's on the SNES unless a person takes him over; and the chances given up)
Two ridge fits over every game side, one for shots and one for goals per shot (weighted by shots):
  value = mean + attacker's offence - defender's defence + attacking team - defending team + home edge,
each coach's offence and defence being a career term plus a season term (the season's own deviation, pulled harder
toward 0), the team terms shared by all seasons. The career terms link the leagues (the same people play at
several levels and years), so a season is measured on one scale, not against its own league's average.
A part in goals a game: generation = d_shots x league goals per shot; finishing = d_rate x league shots a game; the same
for the defence. Goals above average for the season = (the four parts' sum) x games. Replacement level: the median
first season of coaches new to the Classic leagues (the level that is freely available), in goals a game. Goals to wins:
the slope of a coach-season's win share on its goal difference a game (one goal a game = W wins a game).
WAR = games x (season goals a game - replacement) x W.

Checks: year to year (each part's correlation between a coach's consecutive seasons, 15+ games each), and whether a
season's WAR a game predicts the coach's next season better than his win share does.

python analysis/coach_war.py [genesis|snes]"""
import csv
import statistics as S
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

DATA = Path.home() / "NHL94_League_Data"
CLASSIC = ("classic_spring", "classic_summer", "classic_fall")
OUTLIERS = {"Two_Teams_and_Zero_Friends_GENS_S1", "Two_Teams_and_Zero_Friends_SNES_S1"}
RIDGE_CAREER, RIDGE_SEASON, RIDGE_TEAM = 20.0, 8.0, 50.0       # in games (each game side weighs about 1)
MIN_SEASON = 15                                                 # games for the year-to-year checks


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def order(d):
    parts = [int(p) for p in d.replace("-", " ").replace(":", " ").split() if p.isdigit()]
    return tuple(parts)


def load(system, starts=CLASSIC, playoffs=False):
    name = "All_Games_GENS.csv" if system == "genesis" else "All_Games_SNES.csv"
    csv.field_size_limit(10 ** 9)
    games = []
    with open(DATA / name, encoding="utf-8", errors="replace", newline="") as fh:
        for r in csv.DictReader(fh):
            lg = r["League"]
            if (r.get("sim") == "1" or r["RegOrPlay"] not in (("R", "P") if playoffs else ("R",)) or lg in OUTLIERS
                    or not lg.lower().startswith(starts)):
                continue
            hp, ap = r["HomePlayer"].strip().lower(), r["AwayPlayer"].strip().lower()
            g = dict(date=r["DateTime"], league=lg, hp=hp, ap=ap, ht=r["HomeTeamAbbrev"].strip(), at=r["AwayTeamAbbrev"].strip(),
                     kind=r["RegOrPlay"])
            for k in ("Score", "Shots", "PPGoals", "PPTries", "SHGoals", "FaceoffWins", "PIM", "AttackZoneTime", "PassComps", "PassTries"):
                g["h" + k], g["a" + k] = num(r["Home" + k]), num(r["Away" + k])
            if not hp or not ap or hp == ap or None in (g["hScore"], g["aScore"], g["hShots"], g["aShots"]):
                continue
            games.append(g)
    games.sort(key=lambda g: order(g["date"]))
    return games


class Fit:
    """Ridge over game sides: columns for career offence / defence, season offence / defence, team offence / defence,
    home."""

    def __init__(self, sides):
        self.idx = {}
        for s in sides:
            for key in (("co", s["a"]), ("cd", s["d"]), ("so", s["a"], s["lg"]), ("sd", s["d"], s["lg"]),
                        ("to", s["ta"]), ("td", s["td"])):
                self.idx.setdefault(key, len(self.idx))
        self.home = len(self.idx)
        self.mean = self.home + 1
        self.n = self.mean + 1
        self.rows = []
        for s in sides:
            r = [(self.idx[("co", s["a"])], 1), (self.idx[("so", s["a"], s["lg"])], 1),
                 (self.idx[("cd", s["d"])], -1), (self.idx[("sd", s["d"], s["lg"])], -1),
                 (self.idx[("to", s["ta"])], 1), (self.idx[("td", s["td"])], -1),
                 (self.home, s["home"]), (self.mean, 1)]
            self.rows.append(r)

    def solve(self, y, w):
        A = np.zeros((self.n, self.n))
        b = np.zeros(self.n)
        for r, yi, wi in zip(self.rows, y, w):
            if wi <= 0:
                continue
            for i, vi in r:
                b[i] += wi * vi * yi
                for j, vj in r:
                    A[i, j] += wi * vi * vj
        pen = np.zeros(self.n)
        for key, i in self.idx.items():
            pen[i] = {"co": RIDGE_CAREER, "cd": RIDGE_CAREER, "so": RIDGE_SEASON, "sd": RIDGE_SEASON}.get(key[0], RIDGE_TEAM)
        pen[self.home] = pen[self.mean] = 1e-6
        A[np.diag_indices(self.n)] += pen
        self.beta = np.linalg.solve(A, b)
        return self.beta

    def term(self, kind, coach, lg=None):
        """A coach's offence ('o') or defence ('d') in a season: career + season."""
        c = self.beta[self.idx[("c" + kind, coach)]] if ("c" + kind, coach) in self.idx else 0.0
        s = self.beta[self.idx[("s" + kind, coach, lg)]] if ("s" + kind, coach, lg) in self.idx else 0.0
        return c + s


def main():
    system = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else "genesis"
    group = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--group=")), "classic")
    with_po = "--playoffs" in sys.argv
    starts = tuple(s for part in group.lower().split("+") for s in (CLASSIC if part == "classic" else (part,)))
    # Team terms only in Classic games (retail rosters, the same team every season); in other leagues a coach's roster
    # is part of his number (draft leagues: drafted, by snake draft roughly balanced)
    all_games = load(system, starts, with_po)
    games = [g for g in all_games if g["kind"] == "R"]
    po_games = [g for g in all_games if g["kind"] == "P"]
    sides = []
    for g in games + po_games:
        for home in (1, 0):
            a, d = (g["hp"], g["ap"]) if home else (g["ap"], g["hp"])
            ta, td = (g["ht"], g["at"]) if home else (g["at"], g["ht"])
            if not g["league"].lower().startswith(CLASSIC):
                ta = td = ""
            p, q = ("h", "a") if home else ("a", "h")
            sides.append(dict(a=a, d=d, ta=ta, td=td, lg=g["league"], home=1 if home else -1,
                              shots=g[p + "Shots"], goals=g[p + "Score"]))
    po_sides = sides[2 * len(games):]
    sides = sides[:2 * len(games)]
    print(f"{system} {group}: {len(games)} regular-season games ({len(po_games)} playoff games kept apart), {len({g['league'] for g in games})} leagues, "
          f"{len({s['a'] for s in sides})} coaches, {len({s['ta'] for s in sides})} teams")
    shots = np.array([s["shots"] for s in sides])
    goals = np.array([s["goals"] for s in sides])
    lg_rate = goals.sum() / shots.sum()
    lg_shots = shots.mean()
    print(f"league: {lg_shots:.2f} shots a side a game, {lg_rate:.3f} goals a shot, {goals.mean():.2f} goals")

    F = Fit(sides)
    Fs = F.solve(shots, np.ones(len(sides)))
    bs = F.beta.copy()
    rate = np.where(shots > 0, goals / np.maximum(shots, 1), 0)
    w = shots / lg_shots                                        # a side's goals-per-shot weighs as its shots
    F.solve(rate, w)
    br = F.beta.copy()

    def expect(beta, s):
        """An average coach's value on this side: the teams, home, and the opposing coach (career + season)."""
        F.beta = beta
        get = lambda key: beta[F.idx[key]] if key in F.idx else 0.0
        return (beta[F.mean] + get(("to", s["ta"])) - get(("td", s["td"])) + beta[F.home] * s["home"]
                - F.term("d", s["d"], s["lg"]))

    def opp_attack(beta, s):
        """The opposing attack's expected value against an average coach: the teams, home, and the attacker."""
        F.beta = beta
        get = lambda key: beta[F.idx[key]] if key in F.idx else 0.0
        return (beta[F.mean] + get(("to", s["ta"])) - get(("td", s["td"])) + beta[F.home] * s["home"]
                + F.term("o", s["a"], s["lg"]))

    # What happened, game by game, against what an average coach would expect in his place (his own results are
    # not pulled toward anything: WAR counts the season as played). Goals = shots x rate, split exactly:
    # G - S_e r_e = (S - S_e) r_e  [generation]  +  (G - S r_e)  [finishing]; the same for the side against him.
    seasons = defaultdict(lambda: dict(games=0, wins=0.0, gf=0, ga=0, first=None, gen=0.0, fin=0.0, sup=0.0, kee=0.0, per=[]))
    playoffs = defaultdict(lambda: dict(games=0, wins=0.0, gf=0, ga=0, first=None, gen=0.0, fin=0.0, sup=0.0, kee=0.0, per=[]))
    both = sides + po_sides
    all_g = games + po_games
    for i in range(0, len(both), 2):
        g = all_g[i // 2]
        for me, them in ((both[i], both[i + 1]), (both[i + 1], both[i])):
            s = (seasons if g["kind"] == "R" else playoffs)[(me["a"], me["lg"])]
            s_e, r_e = expect(bs, me), expect(br, me)
            s2_e, r2_e = opp_attack(bs, them), opp_attack(br, them)
            parts = ((me["shots"] - s_e) * r_e, me["goals"] - me["shots"] * r_e, (s2_e - them["shots"]) * r2_e,
                     them["shots"] * r2_e - them["goals"])
            for k, v in zip(("gen", "fin", "sup", "kee"), parts):
                s[k] += v
            s["per"].append(sum(parts))
            s["games"] += 1
            s["wins"] += 1.0 if me["goals"] > them["goals"] else 0.5 if me["goals"] == them["goals"] else 0.0
            s["gf"] += me["goals"]
            s["ga"] += them["goals"]
            s["first"] = s["first"] or order(g["date"])
    for s in list(seasons.values()) + list(playoffs.values()):
        for k in ("gen", "fin", "sup", "kee"):
            s[k] /= s["games"]
        s["total"] = s["gen"] + s["fin"] + s["sup"] + s["kee"]

    # goals to wins: a coach-season's win share on its goal difference a game
    big = [s for s in seasons.values() if s["games"] >= 10]
    x = np.array([(s["gf"] - s["ga"]) / s["games"] for s in big])
    y = np.array([s["wins"] / s["games"] for s in big])
    W = float(np.polyfit(x, y, 1)[0])
    print(f"goals to wins: one goal a game of difference = {W:.3f} wins a game ({1 / W:.2f} goals a game per win a game; "
          f"{len(big)} coach-seasons of 10+ games)")

    # replacement: the median first Classic season of coaches new to them
    firsts = {}
    for (coach, lg), s in seasons.items():
        if coach not in firsts or s["first"] < seasons[(coach, firsts[coach])]["first"]:
            firsts[coach] = lg
    new = [seasons[(c, lg)]["total"] for c, lg in firsts.items() if seasons[(c, lg)]["games"] >= 10]
    rep = S.median(new)
    allw = sorted(s["total"] for s in seasons.values() for _ in range(s["games"]))
    pct = sum(v < rep for v in allw) / len(allw)
    print(f"replacement: {rep:+.3f} goals a game against an average coach (the median of {len(new)} first seasons of "
          f"10+ games); {100 * pct:.0f}% of games are played below it; the 20th percentile of games "
          f"{allw[len(allw) // 5]:+.3f}; all games' mean {S.mean(allw):+.3f}")

    avg = S.mean(allw)
    print(f"WAR counts from the replacement level; WAA (wins above average) from the games' mean ({avg:+.3f}): "
          f"replacement is {(avg - rep) * W * 50:.1f} wins a 50-game season below average")
    for s in list(seasons.values()) + list(playoffs.values()):
        s["gaa"] = s["total"] * s["games"]
        s["war"] = (s["total"] - rep) * s["games"] * W
        s["waa"] = (s["total"] - avg) * s["games"] * W
        s["war_se"] = (S.pstdev(s["per"]) * s["games"] ** 0.5 * W) if s["games"] > 1 else 0.0
        for k in ("gen", "fin", "sup", "kee"):
            s["war_" + k] = s[k] * s["games"] * W
    wars = sorted(s["war"] for s in seasons.values())
    per50 = [50 * s["war"] / s["games"] for s in seasons.values() if s["games"] >= 20]
    print(f"coach-seasons: {len(seasons)}; WAR median {S.median(wars):.2f}, top {wars[-1]:.1f}, bottom {wars[0]:.1f}; "
          f"WAR a 50-game season (20+ games): median {S.median(per50):.1f}, 90th {S.quantiles(per50, n=10)[8]:.1f}, "
          f"10th {S.quantiles(per50, n=10)[0]:.1f}")
    top = sorted((s for s in seasons.values() if s["games"] >= 20), key=lambda s: -s["war"])[:5]
    for s in top:
        print(f"  a top season: {s['games']} games, win share {s['wins'] / s['games']:.2f}, goal difference "
              f"{(s['gf'] - s['ga']) / s['games']:+.2f} a game, WAR {s['war']:.1f} +- {s['war_se']:.1f} (gen {s['war_gen']:.1f} "
              f"fin {s['war_fin']:.1f} sup {s['war_sup']:.1f} kee {s['war_kee']:.1f})")
    print("spread of the parts (sd over coach-seasons of 20+ games, goals a game):",
          {k: round(S.pstdev([s[k] for s in seasons.values() if s["games"] >= 20]), 3) for k in ("gen", "fin", "sup", "kee", "total")})

    # year to year: consecutive seasons of the same coach, 15+ games each
    by_coach = defaultdict(list)
    for (coach, lg), s in seasons.items():
        if s["games"] >= MIN_SEASON:
            by_coach[coach].append(s)
    pairs = []
    for c, ss in by_coach.items():
        ss.sort(key=lambda s: s["first"])
        pairs += list(zip(ss, ss[1:]))
    print(f"year to year ({len(pairs)} pairs of consecutive seasons, {MIN_SEASON}+ games each), correlation:")
    for k in ("gen", "fin", "sup", "kee", "total"):
        a = [p[0][k] for p in pairs]
        b = [p[1][k] for p in pairs]
        print(f"  {k:6} {np.corrcoef(a, b)[0, 1]:.2f}")
    a = [p[0]["wins"] / p[0]["games"] for p in pairs]
    b = [p[1]["wins"] / p[1]["games"] for p in pairs]
    print(f"  next season's win share from: last win share r = {np.corrcoef(a, b)[0, 1]:.2f}, "
          f"last WAR a game r = {np.corrcoef([p[0]['war'] / p[0]['games'] for p in pairs], b)[0, 1]:.2f}, "
          f"last goal difference a game r = {np.corrcoef([(p[0]['gf'] - p[0]['ga']) / p[0]['games'] for p in pairs], b)[0, 1]:.2f}")

    if playoffs:
        out_po = DATA / f"coach_war_{system}_{group}_playoffs.csv"
        with out_po.open("w", newline="", encoding="utf-8") as fh:
            wr = csv.writer(fh)
            wr.writerow(["coach", "league", "games", "win_share", "goal_diff_a_game", "WAR", "WAR_se", "WAA", "WAR_gen", "WAR_fin", "WAR_sup", "WAR_kee"])
            for (coach, lg), s in sorted(playoffs.items(), key=lambda kv: -kv[1]["war"]):
                wr.writerow([coach, lg, s["games"], round(s["wins"] / s["games"], 3), round((s["gf"] - s["ga"]) / s["games"], 2),
                             round(s["war"], 2), round(s["war_se"], 2), round(s["waa"], 2), *(round(s["war_" + k], 2) for k in ("gen", "fin", "sup", "kee"))])
        print("playoffs (regular season's expectations, replacement and goals to wins):", out_po.name)
    out = DATA / f"coach_war_{system}_{group}.csv"
    with out.open("w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(["coach", "league", "games", "win_share", "goal_diff_a_game", "gen", "fin", "sup", "kee",
                     "goals_a_game_vs_avg", "goals_vs_avg", "WAR", "WAR_se", "WAA", "WAR_gen", "WAR_fin", "WAR_sup", "WAR_kee", "WAR_per_50"])
        for (coach, lg), s in sorted(seasons.items(), key=lambda kv: -kv[1]["war"]):
            wr.writerow([coach, lg, s["games"], round(s["wins"] / s["games"], 3), round((s["gf"] - s["ga"]) / s["games"], 2),
                         *(round(s[k], 3) for k in ("gen", "fin", "sup", "kee", "total")), round(s["gaa"], 1),
                         round(s["war"], 2), round(s["war_se"], 2), round(s["waa"], 2), *(round(s["war_" + k], 2) for k in ("gen", "fin", "sup", "kee")),
                         round(50 * s["war"] / s["games"], 2)])
    career = defaultdict(lambda: dict(seasons=0, games=0, war=0.0, var=0.0, waa=0.0, best=-99.0, parts=[0.0] * 4))
    for (coach, lg), s in seasons.items():
        c = career[coach]
        c["seasons"] += 1
        c["games"] += s["games"]
        c["war"] += s["war"]
        c["waa"] += s["waa"]
        c["var"] += s["war_se"] ** 2
        c["best"] = max(c["best"], s["war"])
        for j, k in enumerate(("gen", "fin", "sup", "kee")):
            c["parts"][j] += s["war_" + k]
    po = defaultdict(lambda: dict(games=0, war=0.0, var=0.0, waa=0.0, wins=0.0))
    for (coach, lg), s in playoffs.items():
        q = po[coach]
        q["games"] += s["games"]
        q["war"] += s["war"]
        q["waa"] += s["waa"]
        q["var"] += s["war_se"] ** 2
        q["wins"] += s["wins"]
    out2 = DATA / f"coach_war_{system}_{group}_career.csv"
    with out2.open("w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        head = ["coach", "seasons", "games", "WAR", "WAR_se", "WAA", "WAR_per_50", "best_season_WAR", "WAR_gen", "WAR_fin", "WAR_sup", "WAR_kee"]
        if playoffs:
            head += ["playoff_games", "playoff_win_share", "playoff_WAR", "playoff_WAR_se", "playoff_WAR_per_50",
                     "combined_games", "combined_WAR", "combined_WAR_se", "combined_WAR_per_50"]
        wr.writerow(head)
        for coach, c in sorted(career.items(), key=lambda kv: -(kv[1]["war"] + po[kv[0]]["war"] if playoffs else kv[1]["war"])):
            row = [coach, c["seasons"], c["games"], round(c["war"], 1), round(c["var"] ** 0.5, 1), round(c["waa"], 1),
                   round(50 * c["war"] / c["games"], 2), round(c["best"], 1), *(round(v, 1) for v in c["parts"])]
            if playoffs:
                q = po[coach]
                pg = q["games"]
                row += [pg, round(q["wins"] / pg, 3) if pg else "", round(q["war"], 1), round(q["var"] ** 0.5, 1),
                        round(50 * q["war"] / pg, 2) if pg else "", c["games"] + pg, round(c["war"] + q["war"], 1),
                        round((c["var"] + q["var"]) ** 0.5, 1), round(50 * (c["war"] + q["war"]) / (c["games"] + pg), 2)]
            wr.writerow(row)
    cw = sorted((c["war"] for c in career.values()), reverse=True)
    print(f"careers: {len(career)}; career WAR top {cw[0]:.0f}, 10th {cw[9]:.0f}, median {S.median(cw):.1f}; "
          f"with WAR above 0: {sum(v > 0 for v in cw)}")
    print("private tables:", out.name, out2.name)


if __name__ == "__main__":
    main()
