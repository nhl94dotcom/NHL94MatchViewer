"""The bot against itself, paired (2026-12-08): two bot_record.py runs with NHL94_BOT_VS (version on pad 1, Home, against
the same version on pad 2 in both, e.g. "89,89" and "97,89"), game n against game n (the same seed and start). Per game
the home side's and the away side's goals and xG (the converter's shotList), one-timers and their goals, and the home
skater's place while the away side carries in the home end (on the carrier, or within 40 of the slot / 80+ from it,
as runs' slot_diag3: people 45% / 18% / 16%); the paired differences with standard errors.

Against the computer the other side carries in the bot's end about 21 s (real) a game; the bot against itself about
34 s, with people's plays (one-timers across, dekes), so a defence change shows here.

Caution (2026-12-09): a changed version plays a different game within seconds (paired net xG correlation 0.07-0.25), so the
pairing removes little; using one baseline for both sides subtracts its luck with opposite signs (STUDY_NOTES).

python bot_vs_compare.py own HOME_DIR AWAY_DIR   (2026-12-09: one version against another, e.g. vs_97_89 and vs_89_97: the version's own
    for minus against, per game, home and away weighed alike; against the same version it would be 0, so no baseline is needed)
python bot_vs_compare.py RUNS_DIR_A RUNS_DIR_B   (folders holding matches/bot_genesis_NN.js)"""
import math
import statistics as S
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import season  # noqa: E402
import xg  # noqa: E402


def place(m):
    """Home skater's shares while the away side carries within 130 of the home goal line: nearest the carrier,
    otherwise within 40 of the slot, otherwise 80+ from it; and the seconds (real) of it."""
    t, own, pos, ctrl = m["t"], m["owner"], m["pos"], m["ctrl"]
    H = dict(near=0, slot=0, far=0, tot=0)
    up = None
    for i in range(1, len(t)):
        if i % 120 == 1 or up is None:
            up = 1 if xg.attacks_top(m, i, 1) else -1
        o = own[i]
        if o is None or not 6 <= o < 12 or t[i] - t[i - 1] > 100:
            continue
        me = next((k for k in range(6) if ctrl[i] >> k & 1), None)
        if me is None:
            continue
        P = lambda k: (pos[(i * 12 + k) * 2], pos[(i * 12 + k) * 2 + 1])
        cx, cy = P(o)
        if not -10 <= 264 - up * cy <= 130:
            continue
        dt = t[i] - t[i - 1]
        H["tot"] += dt
        dme = math.dist(P(me), (cx, cy))
        if dme <= min(math.dist(P(k), (cx, cy)) for k in range(1, 6) if k != me):
            H["near"] += dt
            continue
        ds = math.dist(P(me), (0, up * (264 - 35)))
        H["slot"] += dt * (ds < 40)
        H["far"] += dt * (ds >= 80)
    return H


def game(p):
    m = season.load_match(p)
    row = {}
    for team, side in ((0, "home"), (1, "away")):
        sh = [s for s in m["shotList"] if s["team"] == team]
        ot = [s for s in sh if s["kind"] == "one-timer"]
        row[side + " goals"] = sum(s["result"] == "goal" for s in sh)
        row[side + " xG"] = sum(s.get("xg") or 0 for s in sh)
        row[side + " one-timers"] = len(ot)
        row[side + " one-timer goals"] = sum(s["result"] == "goal" for s in ot)
    H = place(m)
    tot = H["tot"] or 1
    row["away carrying in the home end (s real)"] = H["tot"] / 1000
    row["home skater on the carrier %"] = 100 * H["near"] / tot
    row["home skater within 40 of the slot %"] = 100 * H["slot"] / tot
    row["home skater 80+ from the slot %"] = 100 * H["far"] / tot
    return row


def own(home, away):
    """The version's own minus the other's, per game: at home in HOME_DIR (pad 1), away in AWAY_DIR (pad 2)."""
    rows = {"home": [], "away": []}
    for d, side in ((home, "home"), (away, "away")):
        other = "away" if side == "home" else "home"
        for p in sorted((d / "matches").glob("bot_genesis_*.js")):
            r = game(p)
            rows[side].append({k: r[f"{side} {k}"] - r[f"{other} {k}"] for k in ("goals", "xG", "one-timers", "one-timer goals")}
                              | {f"{k} for": r[f"{side} {k}"] for k in ("goals", "xG")} | {f"{k} against": r[f"{other} {k}"] for k in ("goals", "xG")})
    print(f"{home.name} / {away.name}: {len(rows['home'])} games at home, {len(rows['away'])} away (the version's own minus the other's, a game)\n")
    print("| Per game | at home | away | both | in standard errors |")
    print("|---|---|---|---|---|")
    ms = lambda v: (S.mean(v), S.stdev(v) / math.sqrt(len(v))) if len(v) > 1 else (0, 0)
    for k in rows["home"][0]:
        h, a = [r[k] for r in rows["home"]], [r[k] for r in rows["away"]]
        (mh, sh), (ma, sa) = ms(h), ms(a)
        mb, sb = (mh + ma) / 2, math.hypot(sh, sa) / 2                  # home and away weighed alike: a home edge cancels
        z = f"{mb / sb:+.1f}" if sb and not k.endswith(("for", "against")) else ""
        print(f"| {k} | {mh:+.2f} ±{sh:.2f} | {ma:+.2f} ±{sa:.2f} | {mb:+.2f} ±{sb:.2f} | {z} |")


def main():
    if sys.argv[1] == "own":
        own(Path(sys.argv[2]), Path(sys.argv[3]))
        return
    a, b = Path(sys.argv[1]), Path(sys.argv[2])
    names = sorted(p.name for p in (a / "matches").glob("bot_genesis_*.js") if (b / "matches" / p.name).exists())
    A = [game(a / "matches" / n) for n in names]
    B = [game(b / "matches" / n) for n in names]
    print(f"{a.name} against {b.name}: {len(names)} paired games\n")
    print(f"| Per game | {a.name} | {b.name} | difference | in standard errors |")
    print("|---|---|---|---|---|")
    for k in A[0]:
        va, vb = [r[k] for r in A], [r[k] for r in B]
        d = [y - x for x, y in zip(va, vb)]
        se = S.stdev(d) / math.sqrt(len(d)) if len(d) > 1 else 0
        print(f"| {k} | {S.mean(va):.2f} | {S.mean(vb):.2f} | {S.mean(d):+.2f} ±{se:.2f} | {S.mean(d) / se if se else 0:+.1f} |")


if __name__ == "__main__":
    main()
