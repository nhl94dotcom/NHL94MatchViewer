"""People's Genesis goals frame by frame, for the Genesis bot (2026-12-12, the user: mimic how people score, from the
recordings). The SNES bot's frame-by-frame imitation (snes_bot NNPLAY, snes_deke_inputs.py --solo --frames=) scored
4.4 goals a game against SNES Bot 5's 2.6; this is the same library from the Genesis match files' controller bytes
(`pad` / `pad2`, one a sample: $20 C, $10 B, $08 Right, $04 Left, $02 Down, $01 Up).

Every goal a person scored on the computer's goalie with a shot of his own (kind "shot": not a one-timer), the
shooter carrying the puck all the way in: per goal each of the last FRAMES samples as [out, across, speed across,
speed in (over 6 samples), the goalie across, the puck beside him, d-pad side, d-pad in, C], then the presses after
the release; the attacker's frame, mirrored by hand so every shooter is a left-hander.

  python analysis/gen_play_frames.py [FOLDER ...] [--frames=OUT.json] [--any-goalie]

Prints counts only (no names)."""
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
import xg  # noqa: E402
from share_game import load_js_object  # noqa: E402
from skill_traits import files, use  # noqa: E402

K = 12
DIG = "0123456789abcdefghijklmnopqrstuvwxyz"
UP, DOWN, LEFT, RIGHT, C_BIT = 0x01, 0x02, 0x04, 0x08, 0x20
BACK, FRAMES, POST = 90, 70, 12


def rows(m, any_goalie=False):
    N = len(m["t"])
    pos, puck, role, ros, owner = m["pos"], m["puck"], m["role"], m["roster"], m["owner"]
    pads = {m.get("padTeam", -1): m.get("pad"), m.get("pad2Team", -1): m.get("pad2")}
    for s in m["shotList"]:
        team, f = s["team"], s["f"]
        w = pads.get(team)
        if s.get("kind") != "shot" or not s.get("human") or not w or s["result"] != "goal" or f < BACK + 2:
            continue
        gkind = "taken over" if "gTake" in s else ("person" if s.get("gctl") == "human" else "computer")
        if gkind != "computer" and not any_goalie:
            yield None, "goalie " + gkind
            continue
        k = next((k for k in range(team * 6, team * 6 + 6) if ros[f * K + k] in DIG and DIG.index(ros[f * K + k]) == s["idx"]), None)
        gk = next((r for r in range((1 - team) * 6, (1 - team) * 6 + 6) if role[f * K + r] == "0"), None)
        if k is None or gk is None:
            yield None, "no shooter or goalie"
            continue
        if any(owner[q] != k for q in range(f - 50, f - 8)):
            yield None, "not carried in"
            continue
        sg = 1 if xg.attacks_top(m, f, team) else -1
        hm = 1 if m["mirror"][f * K + k] != "1" else -1
        xy = lambda q, r: (pos[(q * K + r) * 2], pos[(q * K + r) * 2 + 1])  # noqa: E731
        press = lambda q: [hm * sg * ((1 if w[q] & RIGHT else 0) - (1 if w[q] & LEFT else 0)),  # noqa: E731
                           sg * ((1 if w[q] & UP else 0) - (1 if w[q] & DOWN else 0)), int(bool(w[q] & C_BIT))]
        fr = []
        for q in range(f - FRAMES, f + 1):
            (x, y), (bx, by), (gx, _) = xy(q, k), xy(q - 6, k), xy(q, gk)
            fr.append([round(264 - sg * y, 1), round(hm * sg * x, 1), round(hm * sg * (x - bx) / 6, 2), round(sg * (y - by) / 6, 2),
                       round(hm * sg * gx, 1), round(hm * sg * (puck[3 * q] - x), 1)] + press(q))
        yield dict(move=str(s.get("move") or s.get("type") or "shot"), fr=fr, post=[press(q) for q in range(f + 1, min(N, f + 1 + POST))]), "kept"


def main(args):
    fout = next((a.split("=", 1)[1] for a in args if a.startswith("--frames=")), None)
    anyg = "--any-goalie" in args
    args = [a for a in args if not a.startswith("--")]
    if not args:
        home = Path.home() / "Documents"
        args = [str(home / "NHL94 Viewer" / "matches"), str(home / "NHL94 Site Games" / "matches")]
    T, why, games = [], Counter(), 0
    for fn in files(args):
        if not use(fn, "genesis"):
            continue
        m = json.loads(load_js_object(fn))
        if m.get("system", "genesis") != "genesis" or not m.get("pad"):
            continue
        games += 1
        for t, reason in rows(m, anyg):
            why[reason] += 1
            if t:
                T.append(t)
    print(f"{games} games with presses; goals by a person's own shot:", dict(why))
    print("by move:", dict(Counter(t["move"] for t in T)))
    rise = [next((i for i in range(1, len(t["fr"])) if t["fr"][i][8] and not t["fr"][i - 1][8]), None) for t in T]
    print("C goes down in the kept frames:", sum(r is not None for r in rise), "of", len(T),
          "; frames before the release (median):", sorted(len(t["fr"]) - 1 - r for t, r in zip(T, rise) if r is not None)[len(T) // 2] if T else None)
    print("C held (samples) from the last press:", dict(sorted(Counter(min(40, sum(1 for r in t["fr"][ri:] + t["post"] if r[-1]) // 5 * 5) for t, ri in zip(T, rise) if ri is not None).items())))
    if fout:
        Path(fout).write_text(json.dumps(T, separators=(",", ":")))
        print(f"{len(T)} goals, {sum(len(t['fr']) for t in T)} frames -> {fout}")


if __name__ == "__main__":
    main(sys.argv[1:])
