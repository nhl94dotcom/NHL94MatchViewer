"""People's SNES dekes, press by press (2026-12-10, the user: "study the humans carefully and try to figure out the
optimal way of making the dekes work", for the SNES bot).

snes_deke_study.py has the state at the release (the goalie off the line from the puck to the net decides it:
10+ units 63%, under 3 units 3%); snes_deke_setup.py the second before. This one follows each deke by a person
over its last 1.5 s (real) sample by sample with the shooter's own controller (the match file's padSnes words):
the d-pad in his frame (in toward the net, out, to his right, to his left), A (the shot) pressed and held, the
shooter's place and speed, the goalie's place against him and how far the goalie is off the line from the puck to
the net. Goals against misses, by who had the goalie (the computer all through, a person all through, taken over).

  python analysis/snes_deke_inputs.py [FOLDER ...] [--list] [--templates=OUT.json] [--solo --frames=OUT.json [--person]]     (default: the library and the Site Games folder)

--frames: the goals frame by frame, for the bots to follow; --person: the ones past a person's goalie, not the computer's.
Prints aggregates only."""
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
import xg  # noqa: E402
from share_game import load_js_object  # noqa: E402
from skill_traits import files, use  # noqa: E402

K = 12
DIG = "0123456789abcdefghijklmnopqrstuvwxyz"
UP, DOWN, LEFT, RIGHT, A_BIT = 0x0800, 0x0400, 0x0200, 0x0100, 0x0080
BACK = 90                                     # samples (about 1.5 s real) before the release


def words_of(m, which):
    """The controller's word at every sample."""
    rows, N = m["padSnes"], len(m["t"])
    out, j, w = [0] * N, 0, 0
    for q in range(N):
        while j < len(rows) and rows[j][0] <= q:
            w = rows[j][1 + which]
            j += 1
        out[q] = w
    return out


SOLO = False                                  # --solo: every carried shot (kind "shot"), not only those marked deke


def deke_rows(m, name):
    N = len(m["t"])
    pos, puck, role, ros = m["pos"], m["puck"], m["role"], m["roster"]
    teams = {m.get("padTeam", -1): 0, m.get("pad2Team", -1): 1}
    W = {}
    for s in m["shotList"]:
        if (s.get("kind") != "shot" if SOLO else s.get("move") != "deke") or not s.get("human") or s["team"] not in teams:
            continue
        team, f = s["team"], s["f"]
        if f < BACK + 2:
            continue
        k = next((k for k in range(team * 6, team * 6 + 6) if ros[f * K + k] in DIG and DIG.index(ros[f * K + k]) == s["idx"]), None)
        gk = next((r for r in range((1 - team) * 6, (1 - team) * 6 + 6) if role[f * K + r] == "0"), None)
        if k is None or gk is None:
            continue
        which = teams[team]
        if which not in W:
            W[which] = words_of(m, which)
        w = W[which]
        sg = 1 if xg.attacks_top(m, f, team) else -1
        xy = lambda q, r: (pos[(q * K + r) * 2], pos[(q * K + r) * 2 + 1])  # noqa: E731
        tl = []
        for q in range(f - BACK, f + 1):
            x, y = xy(q, k)
            gx, gy = xy(q, gk)
            px, py = puck[3 * q], puck[3 * q + 1]
            # the goalie off the line from the puck to the net's middle (0, 264 sg)
            lx, ly = 0 - px, 264 * sg - py
            L = math.hypot(lx, ly) or 1
            goff = abs((gx - px) * ly - (gy - py) * lx) / L
            word = w[q]
            dl = (1 if word & RIGHT else 0) - (1 if word & LEFT else 0)
            du = (1 if word & UP else 0) - (1 if word & DOWN else 0)
            tl.append(dict(q=q, ax=sg * x, out=264 - sg * y, pax=sg * px, pout=264 - sg * py, gax=sg * gx, gout=264 - sg * gy, goff=goff,
                           side=sg * dl, din=sg * du, a=bool(word & A_BIT), owner=m["owner"][q]))
        for i in range(1, len(tl)):
            dt = max(1e-3, (m["t"][tl[i]["q"]] - m["t"][tl[i - 1]["q"]]) / (1000 / 60))
            tl[i]["vx"] = (tl[i]["ax"] - tl[i - 1]["ax"]) / dt
            tl[i]["vin"] = -(tl[i]["out"] - tl[i - 1]["out"]) / dt
        tl[0]["vx"], tl[0]["vin"] = tl[1]["vx"], tl[1]["vin"]
        post = []
        for q in range(f + 1, min(N, f + 7)):
            word = w[q]
            post.append([sg * ((1 if word & RIGHT else 0) - (1 if word & LEFT else 0)),
                         sg * ((1 if word & UP else 0) - (1 if word & DOWN else 0)), int(bool(word & A_BIT))])
        gkind = "taken over" if "gTake" in s else ("person" if s.get("gctl") == "human" else "computer")
        if SOLO and any(m["owner"][q] != k for q in range(f - 50, f - 8)):
            continue                                   # he carried it all the way in (the owner lapses in the wind-up)
        yield dict(game=name, move=str(s.get("move") or s.get("type") or "shot"), goal=s["result"] == "goal", gk=gkind, left=m["mirror"][f * K + k] != "1", xg=s.get("xg", 0), tl=tl, post=post, aim=(s.get("aim") or {}).get("d"))


def smooth(tl, i, key, n=3):
    lo = max(0, i - n + 1)
    return sum(r[key] for r in tl[lo:i + 1]) / (i + 1 - lo)


def describe(d):
    tl = d["tl"]
    R = tl[-1]
    # the A press that let it go: the last rise of A before or at the release
    rise = next((i for i in range(len(tl) - 1, 0, -1) if tl[i]["a"] and not tl[i - 1]["a"]), None)
    a_before = len(tl) - 1 - rise if rise is not None else None
    a_held = 0
    if rise is not None:
        j = rise
        while j < len(tl) and tl[j]["a"]:
            j += 1
        a_held = j - rise
    # the sideways press: the last change of the side d-pad before the release, and which way against the shooter's
    # place (toward the middle or away) and against the goalie (the side the goalie is NOT on)
    sidechg = next((i for i in range(len(tl) - 1, 0, -1) if tl[i]["side"] != tl[i - 1]["side"] and tl[i]["side"] != 0), None)
    side = R["side"] if R["side"] else (tl[sidechg]["side"] if sidechg is not None else 0)
    rel = R["ax"] - R["gax"]                               # + the shooter to the goalie's (attacker's) right
    return dict(
        out=R["out"], ax=R["ax"], vx=smooth(tl, len(tl) - 1, "vx", 6), vin=smooth(tl, len(tl) - 1, "vin", 6),
        goff=R["goff"], gout=R["gout"], rel=rel,
        goff30=tl[-31]["goff"], out30=tl[-31]["out"], out60=tl[-61]["out"], ax60=tl[-61]["ax"], rel60=tl[-61]["ax"] - tl[-61]["gax"],
        vin60=smooth(tl, len(tl) - 61, "vin", 6), vx60=smooth(tl, len(tl) - 61, "vx", 6),
        a_before=a_before, a_held=a_held, a_out=tl[rise]["out"] if rise is not None else None,
        a_goff=tl[rise]["goff"] if rise is not None else None,
        side_at_rel=R["side"], din_at_rel=R["din"], side=side,
        side_before=(len(tl) - 1 - sidechg) if sidechg is not None else None,
        side_out=tl[sidechg]["out"] if sidechg is not None else None,
        side_vs_goalie=(0 if side == 0 else (1 if side * (R["ax"] - R["gax"]) > 0 else -1)),   # + away from the goalie
        side_vs_mid=(0 if side == 0 or abs(R["ax"]) < 4 else (1 if side * R["ax"] < 0 else -1)),  # + toward the middle
        hand_side=side,
    )


def band(v, edges):
    if v is None:
        return "none"
    for a, b in zip(edges, edges[1:]):
        if a <= v < b:
            return f"{a}-{b}"
    return f"{edges[-1]}+" if v >= edges[-1] else f"<{edges[0]}"


def table(rows, title, key, edges=None, minimum=8):
    print(f"\n{title}")
    g = defaultdict(list)
    for r in rows:
        v = r[key]
        g[band(v, edges) if edges else v].append(r)
    rank = lambda b: (["none"] + [f"<{edges[0]}"] + [f"{x}-{y}" for x, y in zip(edges, edges[1:])] + [f"{edges[-1]}+"]).index(b) if edges else (b is None, b if b is not None else 0)  # noqa: E731
    order = sorted(g, key=rank)
    for b in order:
        L = g[b]
        if len(L) < minimum:
            continue
        gl = sum(x["goal"] for x in L)
        print(f"   {str(b):>10}: {len(L):4d} dekes, {gl:3d} goals ({100 * gl / len(L):3.0f}%)")


TEMPLATE = 45                                 # samples of presses kept before the release (+ 6 after)


def templates(rows_with_tl, out_path):
    """People's goals by the deke against the computer's goalie as press templates for the SNES bot (snes_bot SDEKE
    "templates"): the state 45 samples before the release (out, across, speed in and across over 6 samples, the puck
    beside the skater), in the attacker's frame mirrored so the skater moves to +across, and each sample's presses from
    there to 6 after the release (side +1 = the way he moved, din +1 = in, a). `left`: the shooter's hand in that
    mirrored frame (a left-hander moving to his left is stored as a right-hander moving to his right): the match
    file's mirror flag is the player's hand (drawn mirrored = right-handed), fixed all game."""
    T = []
    for d in rows_with_tl:
        if not d["goal"] or d["gk"] != "computer":
            continue
        tl = d["tl"]
        i0 = len(tl) - 1 - TEMPLATE
        st = tl[i0]
        vx = (st["ax"] - tl[i0 - 6]["ax"]) / 6
        vin = -(st["out"] - tl[i0 - 6]["out"]) / 6
        mir = 1 if vx >= 0 else -1
        T.append(dict(move=d.get("move"), left=d["left"] == (mir == 1), out=st["out"], ax=mir * st["ax"], vx=mir * vx, vin=vin, puck=mir * (st["pax"] - st["ax"]),
                      gax=mir * st["gax"], press=[[mir * r["side"], r["din"], int(r["a"])] for r in tl[i0:]]
                      + [[mir * x, y, z] for x, y, z in d["post"]],
                      path=[[r["out"], mir * r["ax"], round(r["goff"], 1), mir * (r["pax"] - r["ax"]), mir * r["gax"]] for r in tl[i0:]]))
    Path(out_path).write_text(json.dumps(T))
    print(f"{len(T)} templates -> {out_path}")


FRAMES = 70                                   # samples kept before the release for the frame library


def frames(rows_with_tl, out_path, gk="computer"):
    """The same goals frame by frame for the SNES bot's frame-by-frame imitation (snes_bot NNPLAY): per goal, each of
    the last FRAMES samples as [out, across, speed across, speed in (over 6 samples), the goalie across, the puck
    beside him, d-pad side, d-pad in, A], then the presses after the release; all in the attacker's frame mirrored by
    HAND so every shooter is a left-hander (a right-hander's left is stored as right)."""
    T = []
    for d in rows_with_tl:
        if not d["goal"] or d["gk"] != gk:
            continue
        tl, hm = d["tl"], (1 if d["left"] else -1)
        i0 = max(6, len(tl) - 1 - FRAMES)
        fr = []
        for i in range(i0, len(tl)):
            r, b = tl[i], tl[i - 6]
            fr.append([round(r["out"], 1), round(hm * r["ax"], 1), round(hm * (r["ax"] - b["ax"]) / 6, 2), round(-(r["out"] - b["out"]) / 6, 2),
                       round(hm * r["gax"], 1), round(hm * (r["pax"] - r["ax"]), 1), hm * r["side"], r["din"], int(r["a"])])
        T.append(dict(move=d.get("move"), fr=fr, post=[[hm * x, y, z] for x, y, z in d["post"]]))
    Path(out_path).write_text(json.dumps(T, separators=(",", ":")))
    print(f"{len(T)} goals, {sum(len(t['fr']) for t in T)} frames -> {out_path}")


def main(args):
    global SOLO
    SOLO = "--solo" in args
    lst = "--list" in args
    tout = next((a.split("=", 1)[1] for a in args if a.startswith("--templates=")), None)
    fout = next((a.split("=", 1)[1] for a in args if a.startswith("--frames=")), None)
    flags = args
    args = [a for a in args if not a.startswith("--")]
    if not args:
        home = Path.home() / "Documents"
        args = [str(home / "NHL94 Viewer" / "matches"), str(home / "NHL94 Site Games" / "matches")]
    rows, full = [], []
    for fn in files(args):
        if not use(fn, "snes"):
            continue
        m = json.loads(load_js_object(fn))
        if m.get("system") != "snes" or not m.get("padSnes"):
            continue
        for d in deke_rows(m, fn.stem):
            d.update(describe(d))
            if tout or fout:
                full.append(dict(d))
            del d["tl"]
            rows.append(d)
    if tout:
        templates(full, tout)
    if fout:
        frames(full, fout, "person" if "--person" in flags else "computer")
    print(f"{len(rows)} dekes by people, {sum(r['goal'] for r in rows)} goals")
    for gk in ("computer", "person", "taken over"):
        L = [r for r in rows if r["gk"] == gk]
        print(f"   goalie {gk}: {len(L)}, {sum(r['goal'] for r in L)} goals")
    C = [r for r in rows if r["gk"] == "computer"]
    P = [r for r in rows if r["gk"] == "person"]
    for name, S in (("THE COMPUTER'S GOALIE ALL THROUGH", C), ("A PERSON'S GOALIE ALL THROUGH", P)):
        print(f"\n===== {name}: {len(S)} dekes, {sum(r['goal'] for r in S)} goals")
        table(S, "goalie off the line at the release", "goff", [0, 3, 6, 10, 15, 25])
        table(S, "goalie off the line 0.5 s (real) before", "goff30", [0, 3, 6, 10, 15, 25])
        table(S, "out at the release", "out", [0, 25, 35, 45, 55, 70, 90])
        table(S, "out 1 s (real) before", "out60", [0, 60, 80, 100, 120, 150, 250])
        table(S, "across at the release (his right +)", "ax", [-120, -40, -20, -8, 8, 20, 40, 120])
        table(S, "across 1 s before (his right +)", "ax60", [-120, -40, -20, -8, 8, 20, 40, 120])
        table(S, "shooter beside the goalie at the release (his right +)", "rel", [-80, -25, -12, -4, 4, 12, 25, 80])
        table(S, "speed in at the release (a frame)", "vin", [-3, 0, 0.75, 1.5, 2.25, 4])
        table(S, "speed across at the release (his right +)", "vx", [-4, -1.5, -0.5, 0.5, 1.5, 4])
        table(S, "speed in 1 s before", "vin60", [-3, 0, 1, 1.5, 2, 4])
        table(S, "A pressed, samples before the release", "a_before", [0, 3, 6, 10, 15, 25, 60, 99])
        table(S, "A held (samples)", "a_held", [0, 3, 6, 10, 20, 99])
        table(S, "out when A went down", "a_out", [0, 30, 40, 50, 60, 75, 100])
        table(S, "goalie off the line when A went down", "a_goff", [0, 3, 6, 10, 15, 25])
        table(S, "side d-pad held at the release (his right +)", "side_at_rel")
        table(S, "in d-pad at the release (+ in)", "din_at_rel")
        table(S, "the last sideways press: samples before the release", "side_before", [0, 6, 12, 20, 30, 45, 60, 91])
        table(S, "out at the last sideways press", "side_out", [0, 40, 55, 70, 85, 100, 130, 250])
        table(S, "sideways press against the goalie (+ away from him)", "side_vs_goalie")
        table(S, "sideways press against the middle (+ toward it)", "side_vs_mid")
    if lst:
        for r in sorted(C, key=lambda r: -r["goal"]):
            print({k: (round(v, 1) if isinstance(v, float) else v) for k, v in r.items()})
    return rows


if __name__ == "__main__":
    main(sys.argv[1:])
