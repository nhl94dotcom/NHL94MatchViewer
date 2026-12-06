"""Fill in the missing start of a game recorded from part-way through (2026-12-06: a site replay that would only play
its last period), so the season page and league tables can count it as a whole game. Writes matches/<name>.fill.json,
which tools/season.py's apply_fill adds to the game's summary each time it is read; the summary file itself and the
match file stay the recording's own.

What the missing part gets:
- Exact, from the game's own counts when the recording began (the match file's first stats snapshot): goals, shots on
  goal, checks, passes, attack-zone time, breakaways, one-timers, penalties, faceoffs won. Most of these already cover
  the whole game in the summary (they are the game's running counts); faceoffs won, faceoffs, penalties and the goals
  and one-timer counts beside xG are added here.
- Estimated from each team's other whole games in the same folder and system (a ratio to a count the missing part
  has exactly, shrunk toward the league's ratio by SHRINK games' worth): attempts, xG, high-danger chances, posts,
  dekes ... per shot on goal; goal-type splits per goal; hits that paid off per check; passing details per pass tried;
  possession per attack-zone second; giveaways, takeaways, entries, odd-man rushes ... per game second. A team's
  attempts and xG against are the other team's estimated for (the two sides mirror). Counts are rounded to whole
  numbers, xG kept to 0.001.
- Recomputed: the Deserve to Win meter, from the recorded flurries plus the missing part's estimated chances.
- Players: every skater and goalie who played the whole recorded part gets the missing time on ice (no line changes
  seen); goalies' saves become shots against less goals against (both the game's own, whole game). Goals, assists and
  shots are the game's own whole-game counts already.
- Not filled (the recorded part only): controller habits, pass pairs, the shot map, puck time by position, screen sides.

python tools/fill_partial.py NAME [--period-seconds 300]     (NHL94_HOME picks the game folder; prints the fill)"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import season  # noqa: E402
from systems.common import STAT_FIELDS  # noqa: E402

SHRINK = 3          # games' worth of the league's ratio mixed into a team's own
ANCHORS = {
    # field: (anchor, rounding): what the missing part's value is a ratio to
    "att": ("sog", 0), "posts": ("sog", 0), "tap": ("goals", 0), "tapMiss": ("sog", 0), "assisted": ("sog", 0),
    "dekes": ("sog", [0, 0, 3]), "origin": ("sog", 0), "wrap": ("sog", 0), "reb": ("sog", 0),
    "bigHits": ("checks", 0), "chkGain": ("checks", 0), "chkShot": ("checks", 0), "chkGoal": ("checks", 0), "persHits": ("checks", 0),
    "humanPasses": ("passTried", 0), "bobbled": ("passTried", 0),
    "possZones": ("seconds", 0),
    "give": ("seconds", 0), "take": ("seconds", 0), "toShot": ("seconds", 0), "entries": ("seconds", 0), "oddMan": ("seconds", 0),
    "bumped": ("seconds", 0), "onGoalie": ("seconds", 0), "netsOff": ("seconds", 0), "ownNetsOff": ("seconds", 0),
    "gkGiveGoals": ("seconds", 0), "gTake": ("sa", [0, 0, 3]),
}
# Elements of a list that are goals rather than attempts: these go by goals, not shots
GOAL_PARTS = {"dekes": [1], "origin": [4, 5, 6, 7], "wrap": [1], "reb": [1]}
AGAINST_PARTS = {"reb": [2]}      # rebounds its goalies gave up: by shots against


def anchor_of(t, s, side, name):
    """A team's count that a field is a ratio to, from a whole game's summary."""
    if name == "seconds":
        return s["seconds"]
    if name == "goals":
        return t["gf"]
    return t[name]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--period-seconds", type=int, default=None)
    a = ap.parse_args()
    m = season.load_match(season.MATCHES / f"{a.name}.js")
    fill_path = season.MATCHES / f"{a.name}.fill.json"
    season.summary(a.name)                                                # made or brought up to date (its file: the recording's own)
    s = json.loads((season.MATCHES / f"{a.name}.summary.json").read_text(encoding="utf-8"))
    if s.get("fromStart"):
        sys.exit(f"{a.name} was recorded from the start: nothing to fill")
    system, length = s["system"], a.period_seconds or max(m["clock"])
    p0, c0 = m["period"][0], m["clock"][0]
    missing = p0 * length + (length - c0)
    st = m["stats"]
    start = [st["home"][0], st["away"][0]]
    cnt = lambda side, f: start[side][STAT_FIELDS.index(f)]
    known = [{"sog": cnt(i, "shots"), "goals": cnt(i, "goals"), "fow": cnt(i, "faceoffs"), "checks": cnt(i, "checks"),
              "passTried": cnt(i, "passTried"), "attackZone": cnt(i, "attackZone"), "oneTimerTried": cnt(i, "oneTimerTried"),
              "oneTimerGoals": cnt(i, "oneTimerGoals"), "pen": cnt(i, "penalties"), "pim": cnt(i, "pim"), "seconds": missing}
             for i in (0, 1)]
    for i in (0, 1):
        known[i]["sa"] = known[1 - i]["sog"]
    print(f"{a.name}: {s['abbr'][0]}-{s['abbr'][1]}, recording begins period {p0 + 1} at {c0 // 60}:{c0 % 60:02d}: "
          f"{missing} game s missing; their counts: {known}")

    # Every other whole game of the system in the folder: each team's totals, and the league's
    hist = defaultdict(lambda: defaultdict(lambda: None))
    games = defaultdict(int)
    for path in sorted(season.MATCHES.glob("20*.summary.json")):
        if path.name.startswith(a.name):
            continue
        g = json.loads(path.read_text(encoding="utf-8"))
        if g.get("system") != system or not (g.get("fromStart") and g.get("finished")) or "xg" not in g["teams"][0]:
            continue
        for side in (0, 1):
            t, ab = g["teams"][side], g["abbr"][side]
            for key in (ab, "*"):
                H = hist[key]
                games[key] += 1
                for f in set(ANCHORS) | {"xg", "hd", "flip", "adv", "oneTimerXg"}:
                    if f in t:
                        H[f] = season_add(H[f], t[f])
                for f in ("sog", "sa", "checks", "passTried", "attackZone", "oneTimerTried"):
                    H[f] = (H[f] or 0) + t[f]
                H["goals"] = (H["goals"] or 0) + t["gf"]
                H["seconds"] = (H["seconds"] or 0) + g["seconds"]
    league_games = games["*"] / 2 or 1

    def ratio(team, field, anchor, k=None):
        """The team's field per anchor, shrunk toward the league's by SHRINK games' worth of the anchor."""
        def num(H):
            v = H[field]
            if v is None:
                return 0.0
            return float(v[k]) if k is not None else float(v)
        T, L = hist[team], hist["*"]
        lr = num(L) / L[anchor] if L[anchor] else 0.0
        w = SHRINK * (L[anchor] or 0) / (2 * league_games)
        return (num(T) + w * lr) / ((T[anchor] or 0) + w) if (T[anchor] or 0) + w else lr

    fill = [{}, {}]
    est = [{}, {}]                    # unrounded, for the mirror fields
    for side in (0, 1):
        ab, t = s["abbr"][side], s["teams"][side]
        K = known[side]
        for f, (anc, rnd) in ANCHORS.items():
            if f not in t:
                continue
            v = t[f]
            if isinstance(v, list):
                out = []
                for k in range(len(v)):
                    an = "goals" if k in GOAL_PARTS.get(f, []) else "sa" if k in AGAINST_PARTS.get(f, []) else anc
                    x = ratio(ab, f, an, k) * K[an]
                    r = rnd[k] if isinstance(rnd, list) else rnd
                    out.append(round(x, 3) if r else int(round(x)))
                fill[side][f] = out
            elif isinstance(v, (int, float)):
                x = ratio(ab, f, anc) * K[anc]
                fill[side][f] = int(round(x))
        # xG: for, per shot on goal; hd: for (attempts, goals, shots on goal) per sog / goal / sog
        est[side]["xg"] = ratio(ab, "xg", "sog", 0) * K["sog"]
        est[side]["hd"] = [ratio(ab, "hd", "sog", 0) * K["sog"], ratio(ab, "hd", "goals", 2) * K["goals"], ratio(ab, "hd", "sog", 4) * K["sog"]]
        est[side]["flip"] = [ratio(ab, "flip", "sog", 0) * K["sog"], ratio(ab, "flip", "goals", 1) * K["goals"]]
        est[side]["otxg"] = ratio(ab, "oneTimerXg", "oneTimerTried", 2) * K["oneTimerTried"]
        est[side]["ff"] = ratio(ab, "adv", "sog", 2) * K["sog"]
        fill[side]["fow"] = K["fow"]
        fill[side]["fo"] = known[0]["fow"] + known[1]["fow"]
        fill[side]["pen"], fill[side]["pim"] = K["pen"], K["pim"]
        fill[side]["oneTimerXg"] = [K["oneTimerTried"], K["oneTimerGoals"], round(est[side]["otxg"], 3)]
    for side in (0, 1):
        o = 1 - side
        F, E, EO, K, KO = fill[side], est[side], est[o], known[side], known[o]
        F["attA"] = fill[o]["att"]
        F["postsA"] = fill[o].get("posts", 0)
        F["tapA"] = fill[o].get("tap", 0)
        F["tapMissA"] = fill[o].get("tapMiss", 0)
        F["xg"] = [round(E["xg"], 3), K["goals"], round(EO["xg"], 3), KO["goals"]]
        F["hd"] = [int(round(E["hd"][0])), int(round(EO["hd"][0])), int(round(E["hd"][1])), int(round(EO["hd"][1])),
                   int(round(E["hd"][2])), int(round(EO["hd"][2]))]
        F["flip"] = [int(round(E["flip"][0])), int(round(E["flip"][1])), int(round(EO["flip"][0])), int(round(EO["flip"][1]))]
        if "possZones" in F:
            F["possAtt"], F["possAttAgainst"] = F["possZones"][0], fill[o]["possZones"][0]
        adv = [F["att"], fill[o]["att"], int(round(E["ff"])), int(round(EO["ff"])), K["sog"], KO["sog"], K["goals"], KO["goals"]]
        F["adv"] = adv
        if K["pen"] == KO["pen"] == 0:
            F["advEv"] = adv
        F.pop("persPen", None)

    # Deserve to Win: the recorded flurries plus the missing part's chances (each team's estimated unblocked attempts,
    # each at its mean xG)
    fl = season.deserve.flurries(m)
    reg = [[p for f, team, p in fl if team == side and m["period"][f] < 3] for side in (0, 1)]
    for side in (0, 1):
        n = max(1, int(round(est[side]["ff"])))
        reg[side] += [est[side]["xg"] / n] * n
    dist = [season.deserve.goal_distribution(r) for r in reg]
    dh, da = dist
    p_home = sum(dh[k] * sum(da[:min(k, len(da))]) for k in range(len(dh)))
    p_tie = sum(dh[k] * (da[k] if k < len(da) else 0) for k in range(len(dh)))
    p_away = max(0.0, 1 - p_home - p_tie)
    rate = [sum(r) / (3 * length) for r in reg]
    both, rest = rate[0] + rate[1], season.deserve.OT_SECONDS.get(system, 600)
    import math
    scored = 1 - math.exp(-both * rest) if both else 0
    otw = [scored * rate[i] / both if both else 0 for i in (0, 1)]
    dtw = {"win": [p_home + p_tie * otw[0], p_away + p_tie * otw[1]], "otWin": [p_tie * otw[0], p_tie * otw[1]], "tie": p_tie * (1 - scored)}
    team_set = [{"dtw": [round(dtw["win"][i], 4), round(dtw["otWin"][i], 4), round(dtw["tie"], 4), round(dtw["otWin"][1 - i], 4)]} for i in (0, 1)]

    # Players: the missing time on ice for everyone who played the whole recorded part; goalies' saves
    rec = s["seconds"]
    players = [{}, {}]
    for side in (0, 1):
        for line in s["players"][side]:
            d = {}
            if line.get("toi", 0) >= 0.95 * rec:
                d["toi"] = missing
            if line.get("goalie") and line.get("sa") is not None:
                d["saves"] = line["sa"] - (line.get("ga") or 0)
                d["xga"] = [round(est[1 - side]["xg"], 3), known[1 - side]["goals"]]     # xG against, goals against from those shots
            if d:
                players[side][str(line["idx"])] = d

    out = {"v": s["v"], "teams": fill, "teamSet": team_set, "players": players,
           "set": {"fromStart": True, "seconds": s["seconds"] + missing},
           "about": {"missing": missing, "recordedFrom": [p0, c0], "made": "tools/fill_partial.py",
                     "exact": "goals, shots on goal, checks, passes, attack-zone time, breakaways, one-timers, penalties, faceoffs won",
                     "estimated": "attempts, xG, high danger, posts, dekes, possession, turnovers, entries, rushes, hits that paid off (the teams' other games)",
                     "notFilled": "habits, pass pairs, shot map, puck time by position, screen sides"}}
    fill_path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    for side in (0, 1):
        F = fill[side]
        print(f"{s['abbr'][side]}: attempts {F['att']}, xG {F['xg'][0]}, high danger {F['hd'][0]}, faceoffs won {F['fow']} of {F['fo']}, "
              f"giveaways {F.get('give')}, takeaways {F.get('take')}, entries {F.get('entries')}, odd-man {F.get('oddMan')}")
    print("Deserve to Win (whole game):", team_set[0]["dtw"], "|", team_set[1]["dtw"])
    print("written", fill_path)


def season_add(a, b):
    if isinstance(b, list):
        return [season_add(x, y) for x, y in zip(a or [0] * len(b), b)]
    if isinstance(b, (int, float)):
        return (a or 0) + b
    return a


if __name__ == "__main__":
    main()
