"""NOSE4Web's automatic goal replay (NHL '94 Genesis, 2026-12-21). Their hooks: Goal's normal path (.7) marks the goal
($FFFD00 = $4752) and freezes recording 10 loops later (replaydelay $A, sf2drec); InProgress .4 (the stoppage over, just
before the faceoff assignment) plays the last 220 records once in a Pausemode-like wrapper, any new A / B / C / START on
pads 1-2 (3-4 with 4-Way Play) ending it.

Goals are forced (the puck put into a net, fights_4on4_check.G94.goal) from a computer game's moment of play.

  cases ROM OUT [--lines]   each situation from the same moment: a goal for each side, in the last second of a period
        (then the intermission and its highlights followed), at the end of the 3rd, an overtime winner, during a delayed
        penalty, a penalty-shot goal, a shootout goal (Shootout mode), and on fight ROMs a goal with pad 1 throwing late
        checks at a visitor (a late-check fight in the stoppage). Logged per case: the mark, replaydelay and sf2drec at
        the goal; the replay's frames and the records it shows (from recbpr at its start: their real time before and
        after the goal, summed from each record's frame count); every replay seen until play goes on (or the menus);
        the sound's loudness before, during and after; the planes, window registers and colours just before the replay
        against after it; pictures.
  skip ROM OUT   the replay ended by A, B, C or START on each pad (EA's 4-Way Play adaptor on, FourWayPlay $D046 1),
        pads 3 and 4 again with FourWayPlay 0, and a direction alone: frames from the press to the end, and whether the
        game is paused after it.

python gen_goal_replay_check.py cases|skip ROM OUT"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lowload  # noqa: E402

SF2, SFL, GMODE, MARK, RDELAY, RECBPR, VCOUNT, PAL = 0xC2EE, 0xC2EC, 0xC2EA, 0xFD00, 0xDEF0, 0xB036, 0xB03E, 0xBD26
SCREEN, GSP, CLOCK, PLAYMODE, FOURWAY = 0xFFF7, 0xC466, 0xC468, 0xD048, 0xD046
NREC, RSIZE = 458, 98


def replaying(e):
    return bool(e.b(SF2) & 8)


def paused(e):
    return bool(e.b(SFL) & 1)


def rec(e):
    return ((e.w(RECBPR) << 16 | e.w(RECBPR + 2)) & 0xFFFF) // RSIZE


def delays(e):
    return [e.b(i * RSIZE + 85) for i in range(NREC)]      # 64 object bytes, 18 pair bytes, puckz, shadow z, lastsfx, then the frames


def planes(e, st=None):
    from gen_qr_check import layout
    from gen_score_logo_check import VRAM_AT
    st = bytes(e.serialize()) if st is None else st
    vr, cram, reg = st[VRAM_AT:VRAM_AT + 0x10000], st[VRAM_AT + 0x10000:VRAM_AT + 0x10080], st[VRAM_AT + 0x10100:VRAM_AT + 0x10120]
    lay = layout(reg)
    w = lay["plane_w"] * lay["plane_h"] * 2
    return dict(a=bytes(vr[lay["plane_a"]:lay["plane_a"] + w]), b=bytes(vr[lay["plane_b"]:lay["plane_b"] + w]),
                win=bytes(vr[lay["window"]:lay["window"] + 64 * 32 * 2]), cram=bytes(cram), win_regs=[lay["win_h"], lay["win_v"]],
                display=lay["display_on"], regs=lay["regs"])


def cells(x, y):
    return [i // 2 for i in range(0, len(x), 2) if x[i:i + 2] != y[i:i + 2]]


def compare(p, q):
    return dict(plane_a=len(cells(p["a"], q["a"])), plane_b=len(cells(p["b"], q["b"])), window=len(cells(p["win"], q["win"])),
                cram=sum(1 for i in range(0, len(p["cram"]), 2) if p["cram"][i:i + 2] != q["cram"][i:i + 2]),
                win_regs=(p["win_regs"], q["win_regs"]), regs_same=p["regs"] == q["regs"], regs=(p["regs"], q["regs"]),
                a_cells=cells(p["a"], q["a"])[:40],
                cram_diff=[(i // 2, p["cram"][i:i + 2].hex(), q["cram"][i:i + 2].hex()) for i in range(0, len(p["cram"]), 2) if p["cram"][i:i + 2] != q["cram"][i:i + 2]][:12])


class Snd:
    def __init__(self, e):
        from gen_qr_check import Sound
        self.s = Sound(e)
        self.s.on = True

    def mark(self):
        return len(self.s.rms)

    def mean(self, a, b):
        v = self.s.rms[a:b]
        return round(float(np.mean(v)), 1) if v else None


def follow(g, out, tag, snd, limit=9000, press=None, after_end=None, until_end=False):
    """From just after a goal (the score changed) until play goes on, the menus, or `limit` frames."""
    e = g.e
    r = dict(case=tag, mark=hex(e.w(MARK)), replaydelay=e.w(RDELAY), drec=bool(e.b(SF2) & 4), gsp=e.w(GSP),
             clock=e.w(CLOCK), score=g.score())
    goal_rec, d0 = rec(e), None
    reps, cur, prev, pre_pl, f, idle = [], None, None, None, 0, 0
    over = None
    hl_score = None
    s0 = snd.mark()
    while f < limit:
        if e.w(MARK) == 0x4752 or prev is None:
            prev = e.serialize()
        hold = []
        if press and cur is not None and press[0] <= f - cur["start"] < press[0] + 3:
            hold = press[1]
        if idle > 2400 and idle % 600 > 594:
            hold = ["START"]
        kw = {"hold": hold} if not press or press[2] == 1 else {f"hold{press[2]}": hold}
        if cur is None and not reps and f >= 300 and not replaying(e):
            from gen_qr_check import image
            last_im = image(e, hold)
        else:
            e.run(1, **kw)
        f += 1
        on = replaying(e)
        if on and cur is None:
            st = e.serialize()
            pre_pl = planes(e, bytes(prev))
            (out / f"{tag}_pre.state").write_bytes(bytes(prev))
            R = rec(e)
            dl = delays(e)
            first = (R - 220) % NREC
            shown = [(first + i) % NREC for i in range(219)]
            before = sum(dl[i] for i in shown if (i - first) % NREC < (goal_rec - first) % NREC)
            prev = None
            cur = dict(start=f, highlight=bool(e.b(GMODE) & 0x10), snd0=snd.mark(), recbpr=R, goal_rec=goal_rec, records_after_goal=(R - goal_rec) % NREC,
                       real_before=round(before / 60, 2), real_after=round((sum(dl[i] for i in shown) - before) / 60, 2),
                       real_shown=round(sum(dl[i] for i in shown) / 60, 2), pre=pre_pl)
            e.screenshot(out / f"{tag}_replay_start.png")
            if f > 301:
                last_im.save(out / f"{tag}_before.png")
        if cur is not None and on and f - cur["start"] in (60, 150):
            e.screenshot(out / f"{tag}_replay_{f - cur['start']}.png")
        if cur is not None and not on and "end" not in cur:
            cur["end"] = f
            cur["frames"] = f - cur["start"]
            cur["sound_during"] = snd.mean(cur["snd0"], snd.mark())
        if cur is not None and "end" in cur and "after" not in cur and not paused(e) and e.sw(PAL) < 0:
            e.run(20)
            f += 20
            cur["after"] = compare(cur.pop("pre"), planes(e))
            if not reps:
                (out / f"{tag}_after.state").write_bytes(bytes(e.serialize()))
            cur["paused_after_120"] = None
            e.screenshot(out / f"{tag}_after.png")
            p = 0
            for k in range(120):
                e.run(1)
                f += 1
                p += paused(e)
                if k == 58:
                    e.screenshot(out / f"{tag}_after60.png")
            cur["paused_after_120"] = p
            del cur["snd0"]
            reps.append(cur)
            cur = None
            if after_end:
                after_end(g)
        run = g.run_()
        idle = 0 if run else idle + 1
        if run and f > 60 and not cur and not until_end:
            r["outcome"] = "play"
            break
        if over is None and e.w(GSP) >= 4 and not e.b(GMODE) & 0x10:
            over = f
            r["game_over_at"] = f
        if over is not None and f - over > 4000:
            r["outcome"] = "game over, 4000 frames of its screens followed"
            break
        if e.b(GMODE) & 0x10:
            r.setdefault("highlight_frames", 0)
            r["highlight_frames"] += 1
            sc = g.score()
            if hl_score is not None and sc != hl_score and sum(sc) > sum(hl_score):
                r.setdefault("highlight_goals", []).append(dict(f=f, mark=hex(e.w(MARK)), drec=bool(e.b(SF2) & 4)))
            hl_score = sc
        else:
            hl_score = None
        if until_end and run and f % 60 == 0:
            g.cpu()
        if until_end and e.w(GSP) != r.setdefault("_gsp", r["gsp"]):
            r.setdefault("periods", []).append((f, e.w(GSP)))
            r["_gsp"] = e.w(GSP)
            if until_end == "period":
                r["outcome"] = "next period"
                break
    else:
        r["outcome"] = "limit"
    r["frames"] = f
    r["replays"] = reps
    r["sound_before"] = snd.mean(max(0, s0 - 60), s0)
    r["sound_after"] = snd.mean(snd.mark() - 120, snd.mark())
    r["gsp_end"], r["clock_end"], r["score_end"] = e.w(GSP), e.w(CLOCK), g.score()
    e.screenshot(out / f"{tag}_end.png")
    r.pop("_gsp", None)
    print(json.dumps({k: v for k, v in r.items() if k != "replays"}), flush=True)
    for x in reps:
        print("   replay", json.dumps({k: v for k, v in x.items() if k != "after"}), "after", json.dumps(x.get("after") and {k: v for k, v in x["after"].items() if k != "regs"}), flush=True)
    with open(out / "cases.jsonl", "a") as fh:
        fh.write(json.dumps(r) + "\n")
    return r


def score_now(g, side, extra=None):
    """The puck into the net `side` defends until the score changes; returns whether it did."""
    s0 = g.score()
    for q in range(240):
        if g.score() != s0:
            return True
        if q % 60 < 2:
            g.goal(side, q == 0)
        if extra:
            extra(q)
        g.e.run(1)
    return g.score() != s0


def moment(g, frames=900):
    for t in range(frames):
        if t % 60 == 0:
            g.cpu()
        g.e.run(1)
    for t in range(3000):
        if g.run_() and not g.penbuf():
            return bytes(g.e.serialize())
        g.e.run(1)
    raise SystemExit("no moment of play")


def steer(g, target):
    """Pad 1's hold toward a record (screen up = +y)."""
    me = g.e.w(0xC320)
    if me > 11:
        return []
    (x, y), (tx, ty) = g.xy(me), g.xy(target)
    h = []
    if ty - y > 6:
        h.append("UP")
    elif y - ty > 6:
        h.append("DOWN")
    if tx - x > 6:
        h.append("RIGHT")
    elif x - tx > 6:
        h.append("LEFT")
    return h


def cases(rom, out, lines):
    from fights_4on4_check import G94
    lowload.gentle()
    out.mkdir(parents=True, exist_ok=True)
    g = G94(rom, 1, lines)
    snd = Snd(g.e)
    fight_rom = Path(rom).stat().st_size > 2 * 1024 * 1024 and b"fight" in Path(rom).name.encode().lower()
    base = moment(g)
    (out / "base.state").write_bytes(base)

    def from_base(gsp=None, clock=None, sc=None):
        g.e.unserialize(base)
        g.cpu()
        if gsp is not None:
            g.e.setw(GSP, gsp)
        if clock is not None:
            g.e.setw(CLOCK, clock)
        if sc is not None:
            g.level(sc)

    for side, name in ((1, "home_goal"), (0, "away_goal")):
        from_base()
        if score_now(g, side):
            follow(g, out, name, snd)
    from_base(clock=3)
    if score_now(g, 1):
        follow(g, out, "period_end_goal", snd, limit=40000, until_end="period")
    from_base(gsp=2, clock=3, sc=(0, 0))
    if score_now(g, 1):
        follow(g, out, "game_end_goal", snd, limit=40000, until_end=True)
    from_base(gsp=2, clock=2, sc=(1, 1))
    for t in range(40000):                              # into overtime, the regulation horn and intermission played
        if t % 60 == 0 and g.run_():
            g.cpu()
        g.e.run(1, hold=["START"] if not g.run_() and t % 600 > 594 else [])
        if g.e.w(GSP) == 3 and g.run_() and g.clock() < 295:
            break
    print("overtime reached:", g.e.w(GSP), g.clock(), g.score())
    if g.e.w(GSP) == 3 and score_now(g, 0):
        follow(g, out, "overtime_winner", snd, limit=40000, until_end=True)
    # a goal during a delayed penalty on a team already short-handed (at full strength the original's PenGoalStuff
    # clears the penalty buffer at a goal, the delayed call with it): a first minor called at once (the guilty team
    # given the puck), served; then a second on the same team, the puck loose (a delayed call), and the other side scores
    from_base()
    k1 = next(k for k in range(6, 12) if 1 <= g.pos(k) <= 5)
    g.e.setw(0xB7AA, k1)
    g.call([k1])
    for t in range(6000):
        if t % 60 == 0:
            g.cpu()
        g.e.run(1)
        if t > 120 and g.run_() and g.tmap(1) == 5:
            break
    g.e.run(120)
    print("short-handed:", g.tmap(0), g.tmap(1), "box", g.boxlist(0), g.boxlist(1))
    k2 = next(k for k in range(6, 12) if 1 <= g.pos(k) <= 5 and k != k1)
    called = []

    def call_minor(q):
        if q == 0:
            g.e.setw(0xB7AA, 0xFFFF)
            g.call([k2])
            called.append(k2)
    if g.tmap(1) == 5 and score_now(g, 1, call_minor):
        follow(g, out, "delayed_penalty_goal", snd, limit=12000)
        print("   after: box", g.boxlist(0), g.boxlist(1), "on ice", g.tmap(0), g.tmap(1))
    if fight_rom:
        from_base()
        g.e.setw(0xC328, 1)
        if score_now(g, 1):
            targets = sorted(range(6, 12), key=lambda k: abs(g.xy(k)[0]) + abs(g.xy(k)[1]))
            tgt = next(k for k in targets if 1 <= g.pos(k) <= 5)
            seen = dict(fight=0)

            e = g.e
            # pad 1 on the home team: its skater skates at a visitor and presses C until the replay or a fight
            from gen_shot_map_pause_check import pads_on
            pads_on(e, 1, 0)
            for t in range(330):
                h = steer(g, tgt)
                me = e.w(0xC320)
                if me <= 11 and abs(g.xy(me)[0] - g.xy(tgt)[0]) + abs(g.xy(me)[1] - g.xy(tgt)[1]) < 40 and t % 24 < 4:
                    h = h + ["C"]
                e.run(1, hold=h)
                if g.fighting():
                    seen["fight"] = seen["fight"] or t
                if replaying(e):
                    break
            print("   late checks: fight from frame", seen["fight"], "fighting now", g.fighting(), "pens", g.penbuf())
            follow(g, out, "fight_after_goal", snd, limit=12000)
    # a penalty-shot goal
    try:
        import ps_fixes_test as F
        import ps_table_test as P
        import random
        for i in range(8):
            P.AWAY = i % 2 == 1
            g.e.unserialize(base)
            if F.award(g.e, base, random.Random(5000 + 97 * i)) is None:
                continue
            if F.run_until(g.e, lambda: g.e.w(P.BA_PS_FLAGS) & F.UNDERWAY, 3000) is None:
                continue
            g.e.run(40)
            side = 0 if P.AWAY else 1                    # the side whose goalie faces the shot
            if score_now(g, side):
                follow(g, out, f"penalty_shot_goal_{i}", snd, limit=6000)
                break
    except Exception as x:                               # noqa: BLE001
        print("penalty shot not tried:", repr(x))


def shootout(rom, out):
    """Shootout mode: goals forced on the first attempts; no replay may come."""
    import gen_ot_check as O
    from emu import Emu
    from fights_4on4_check import G94
    lowload.gentle()
    out.mkdir(parents=True, exist_ok=True)
    e = Emu(rom)
    O.to_setup(e, out)
    e.setw(PLAYMODE, 4)
    g = G94.__new__(G94)
    g.e, g.sm = e, (0xC6CE, 0xCA32)
    snd = Snd(e)
    for n in range(4):
        for t in range(3000):
            if e.b(0xC2F2) & 4:                          # BA_PS_flags bit 2 (its high byte): an attempt is on
                break
            e.run(1, hold=["START"] if t % 300 > 296 else [])
        e.run(60)
        team = e.w(0xD594)
        y = 245 if team == 0 else -245
        s0, got = g.score(), False
        for q in range(200):
            if q % 30 < 2:
                p = 0xB04A + 0x80 * 14
                for a, v in ((0, 3), (0x14, y - (20 if y > 0 else -20)), (0x18, 0), (0x28, 0), (0x2A, 6000 if y > 0 else -6000), (0x5E, 0)):
                    e.setw(p + a, v & 0xFFFF)
                e.setb(p + 0x60, 0xFF)
                for k in (5, 11):
                    e.setw(0xB04A + 0x80 * k, 120)
            e.run(1)
            if g.score() != s0:
                got = True
                break
        r = dict(attempt=n, team=team, team_long=hex(e.l(0xD594)) if hasattr(e, "l") else None, goal=got, mark=hex(e.w(MARK)),
                 drec=bool(e.b(SF2) & 4), goals=[e.w(0xD574), e.w(0xD576)], round=e.w(0xD578))
        rep = 0
        for t in range(1500):
            e.run(1)
            rep += replaying(e)
        r["replay_frames"] = rep
        print(json.dumps(r), flush=True)
        with open(out / "cases.jsonl", "a") as fh:
            fh.write(json.dumps(dict(case="shootout", **r)) + "\n")


def retail(rom, out):
    """Each case's moment before its replay played on the original ROM: pictures 3 and 61 frames on, and its planes,
    colours and registers 3 frames on against the build's 2 frames after its replay."""
    from emu import Emu
    e = Emu(rom)
    for pre in sorted(out.glob("*_pre.state")):
        tag = pre.name[:-len("_pre.state")]
        e.unserialize(pre.read_bytes())
        e.run(3)
        e.screenshot(out / f"{tag}_orig3.png")
        mine = planes(e)
        aft = out / f"{tag}_after.state"
        if aft.exists():
            c = compare(mine, planes(e, aft.read_bytes()))
            c.pop("a_cells")
            print(tag, json.dumps(c))
        e.run(58)
        e.screenshot(out / f"{tag}_orig61.png")


def skip(rom, out):
    import emu
    from fights_4on4_check import G94
    orig = emu.Emu
    emu.Emu = lambda r, **k: orig(r, fourway=True)
    lowload.gentle()
    out.mkdir(parents=True, exist_ok=True)
    g = G94(rom, 2, False)
    e = g.e
    snd = Snd(e)
    base = moment(g)
    e.unserialize(base)
    people(g)
    score_now(g, 1)
    for t in range(3000):
        st = e.serialize()
        e.run(1)
        if replaying(e):
            break
    pre = st
    rows = []
    trials = [(p, b, 1) for p in (1, 2, 3, 4) for b in ("A", "B", "C", "START")] + [(p, b, 0) for p in (3, 4) for b in ("A", "START")] + [(1, "LEFT", 1), (0, None, 1)]
    for p, b, fw in trials:
        e.unserialize(pre)
        e.setw(FOURWAY, fw)
        e.run(1)
        n = 0
        while replaying(e) and n < 40:
            e.run(1)
            n += 1
        hold = [b] if b else []
        kw = {"hold" if p == 1 else f"hold{p}": hold} if p else {}
        k = 0
        while replaying(e) and k < 2000:
            e.run(1, **(kw if k < 3 else {}))
            k += 1
        pz = 0
        for _ in range(200):
            e.run(1)
            pz += paused(e)
        r = dict(pad=p, button=b, fourway=fw, frames_after_press=k, still_on_at_40=n == 40, paused_frames_after=pz,
                 score_after=g.score(), clock_after=e.w(CLOCK), stopped_after=bool(e.b(GMODE) & 1))
        rows.append(r)
        print(json.dumps(r), flush=True)
    # C held on pad 1 from 120 frames before the replay to its end: a press held over from play must not end it;
    # then released and pressed again 60 frames into the replay
    back = None
    e.unserialize(base)
    people(g)
    score_now(g, 1)
    hist = []
    for t in range(3000):
        hist.append(e.serialize())
        e.run(1)
        if replaying(e):
            break
    for label, rel in (("held_through", None), ("held_then_pressed_again", 60)):
        e.unserialize(hist[-120])
        k = n = 0
        while not replaying(e) and k < 400:
            e.run(1, hold=["C"])
            k += 1
        while replaying(e) and n < 2000:
            if rel is None:
                e.run(1, hold=["C"])
            else:
                e.run(1, hold=["C"] if n < rel or n >= rel + 4 else [])
            n += 1
        m = 0
        while not replaying(e) and m < 600:
            e.run(1)
            m += 1
        r = dict(trial=label, frames_to_replay=k, replay_frames_with_c=n, then_replay_after=m if replaying(e) else None, mark=hex(e.w(MARK)), drec=bool(e.b(SF2) & 4), gmode=e.b(GMODE))
        rows.append(r)
        print(json.dumps(r), flush=True)
    (out / "skip.json").write_text(json.dumps(rows, indent=1))


def people(g, pads=(1, 0)):
    """Pad 1 on the home team, pad 2 on none (a game with a person in it: presses are play, not the demo's exit)."""
    g.e.setw(0xC328, pads[0])
    g.e.setw(0xC32A, pads[1])


def stale(rom, out):
    """A button pressed during the goal celebration (before the replay would start): does the faceoff come without the
    replay, is the mark left set, and what happens at the next stoppages."""
    from fights_4on4_check import G94
    lowload.gentle()
    out.mkdir(parents=True, exist_ok=True)
    for pad, button, at, length in ((1, "C", 100, 4), (1, "C", 260, 4), (1, "START", 260, 4), (1, "A", 260, 4), (1, "B", 260, 4),
                                    (2, "C", 260, 4), (1, "C", 0, 400)):
        g = G94(rom, 2, False)
        e = g.e
        e.unserialize(moment(g))
        people(g)
        score_now(g, 1)
        kw = "hold" if pad == 1 else f"hold{pad}"
        log, f, stops, was_st, rep = [], 0, 0, True, False
        while f < 9000 and stops < 4:
            hold = [button] if at <= f < at + length else []
            e.run(1, **{kw: hold})
            f += 1
            if f % 60 == 0:
                people(g)
            r = replaying(e)
            if r and not rep:
                log.append(dict(f=f, ev="replay"))
            if not r and rep:
                log.append(dict(f=f, ev="replay over"))
            rep = r
            st = bool(e.b(GMODE) & 1)
            if st != was_st:
                log.append(dict(f=f, ev="clock stopped" if st else "clock running", mark=hex(e.w(MARK)), drec=bool(e.b(SF2) & 4),
                                score=g.score(), gsp=e.w(GSP)))
                stops += st
                was_st = st
        print(json.dumps(dict(pad=pad, button=button, at=at, length=length, log=log)), flush=True)


def main():
    mode, rom, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    if mode == "cases":
        cases(rom, out, "--lines" in sys.argv)
    elif mode == "shootout":
        shootout(rom, out)
    elif mode == "retail":
        retail(rom, out)
    elif mode == "stale":
        stale(rom, out)
    elif mode == "skip":
        skip(rom, out)


if __name__ == "__main__":
    main()
