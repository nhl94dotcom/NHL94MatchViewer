"""People's SNES dekes by angle of attack (2026-12-11, the user after two games against SNES Bot 4: "the single most
important thing" is which deke to execute for each angle). snes_deke_inputs.py's dekes (a person's, with his own
controller words), each with where the shooter was 45 samples (0.75 s real) before the release (across from the net's
middle, his right +; out from the goal line; speed in and across), which way he was moving across at the release, and
whether he crossed the middle; goals of attempts, the computer's goalie all through and a person's all through.
Games against the bot (Documents\\NHL94 Bot Games) are left out. Prints aggregates only.

python analysis/snes_deke_angle.py"""
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
import snes_deke_inputs as D  # noqa: E402
from share_game import load_js_object  # noqa: E402
from skill_traits import files, use  # noqa: E402


def collect():
    home = Path.home() / "Documents"
    rows = []
    for fn in files([str(home / "NHL94 Viewer" / "matches"), str(home / "NHL94 Site Games" / "matches")]):
        try:
            m = json.loads(load_js_object(fn))
        except Exception:
            continue
        if m.get("system") != "snes" or not m.get("padSnes"):
            continue
        for d in D.deke_rows(m, fn.stem):
            d.update(D.describe(d))
            tl = d.pop("tl")
            d["ax45"], d["out45"], d["vin45"] = tl[-46]["ax"], tl[-46]["out"], D.smooth(tl, len(tl) - 46, "vin", 6)
            rows.append(d)
    return rows


R = collect()
def cut(x, e, names=None):
    for i, c in enumerate(e):
        if x < c: return i
    return len(e)
AX = [-45, -18, -6, 6, 18, 45]; AXN = ["far left", "left", "a little left", "middle", "a little right", "right", "far right"]
def show(title, rows, key, names):
    g = defaultdict(lambda: [0, 0])
    for r in rows:
        k = key(r)
        if k is None: continue
        g[k][0] += 1; g[k][1] += r["goal"]
    print("\n" + title)
    for k in sorted(g, key=lambda k: (k if not isinstance(k, tuple) else k)):
        n, s = g[k]
        print(f"   {names(k):44s} {s:3d} of {n:3d}  {100*s/n:3.0f}%")
for gk in ("computer", "person"):
    S = [r for r in R if r["gk"] == gk]
    print(f"\n======== goalie: {gk}: {sum(r['goal'] for r in S)} of {len(S)}")
    show("where he was 45 samples before (across, his right +)", S, lambda r: cut(r["ax45"], AX), lambda k: AXN[k])
    show("approach x the way he ended up going across at the release (vx)", S,
         lambda r: (cut(r["ax45"], [-18, -6, 6, 18]), 0 if abs(r["vx"]) < 0.5 else (1 if r["vx"] > 0 else -1)),
         lambda k: ["left (18+)", "a little left", "middle", "a little right", "right (18+)"][k[0]] + " -> " + {0: "straight", 1: "to his right", -1: "to his left"}[k[1]])
    # folded: side = sign of ax45; toward the middle or away
    def fold(r):
        if abs(r["ax45"]) < 6: return None
        s = 1 if r["ax45"] > 0 else -1
        m = -s * r["vx"]
        return (cut(abs(r["ax45"]), [18, 45]), 0 if abs(m) < 0.5 else (1 if m > 0 else -1))
    show("folded: how far off the middle x moving toward the middle or away at the release", S, fold,
         lambda k: ["6-18 off", "18-45 off", "45+ off"][k[0]] + " -> " + {0: "straight in", 1: "cutting to the middle", -1: "going wider"}[k[1]])
    def cross(r):
        if abs(r["ax45"]) < 6: return None
        s = 1 if r["ax45"] > 0 else -1
        return (cut(abs(r["ax45"]), [18, 45]), "crossed the middle" if s * r["ax"] < -4 else "stayed on his side" if s * r["ax"] > 4 else "ended in the middle")
    show("folded: did he cross the net's middle by the release", S, cross, lambda k: ["6-18 off", "18-45 off", "45+ off"][k[0]] + " -> " + k[1])
    show("out 45 samples before", S, lambda r: cut(r["out45"], [60, 80, 100, 130]), lambda k: ["under 60", "60-80", "80-100", "100-130", "130+"][k])
    show("speed in 45 samples before (a frame)", S, lambda r: cut(r["vin45"], [0.5, 1.2, 1.8]), lambda k: ["under 0.5", "0.5-1.2", "1.2-1.8", "1.8+"][k])
    show("shooter beside the goalie at the release x across speed", S,
         lambda r: (cut(r["rel"], [-12, -4, 4, 12]), 0 if abs(r["vx"]) < 0.5 else (1 if r["vx"] > 0 else -1)),
         lambda k: ["12+ to goalie's left", "4-12 left", "in front", "4-12 right", "12+ right"][k[0]] + " moving " + {0: "straight", 1: "right", -1: "left"}[k[1]])
