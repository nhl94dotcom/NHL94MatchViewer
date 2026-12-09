"""NOSE4Web's two Genesis fighting options of 2026-12-09 (a league request), each against the fighting base build:

  fightGlovesClear   chaos's gloves-and-sticks object (glovestruct $FFBE5C, placed each frame by upgloves at glovecords
                     $FFBEE2, written only as a fight starts) cleared at the faceoff: Endfaceoff's bclr at $FE3A made a
                     jsr to clr.w $BEE2 / bclr / rts (an X of 0 leaves the gloves off the ice).
  fightMisconduct    from a player's Nth fight of a game (below the fight limit) 10 minutes more: PIM, tmPenmin, a
                     PenSum entry $0A, a mark at $FFF7B0 + the count's index; at the whistle the box word (coincidental,
                     not hurt) gets 10 x the Penalty time word ($12310: 60), at most $7FF.

play    computer against computer (gen_fight_options_check's limit harness: every skater's fight rating 14 between
        fights, the fighters' strengths set low once a fight is on), penalties On except offsides, 20-minute periods
        (so 15:00 can run out), line changes Off (--lines: On). Logged:
          fight      each fight: both fighters (team, roster), their fights this game by our own count, the fight-limit
                     counts ($FFF760 + index), the marks $FFF7B0-$FFF7EF, gloves X ($BEE2)
          box        each fighter followed after his fight: the first box word, its largest, game seconds served with the
                     clock running while positive, both teams' tmap over those seconds, the frame he comes back (word
                     negative), whether play was stopped then and how long after his time ran out
                     (an intermission highlight of another game sets every box word to $FFFE and restores it
                     afterwards: a 'back' at an intermission is that, not a return; gen_box_clear_trace.py)
          stats      every change of a team's tmPenalties (+6), tmPenmin (+8) and a player's PIM byte (+$102 + index)
          pens       every new PenSum entry (time, code, team, index)
          marks      every change of $FFF7B0-$FFF7EF (frame, stopped, which bytes)
          gloves     every change of glovecords and of whether the gloves object is off the ice (Zpos high byte $FF,
                     glovestruct + $18), with the clock state, the replay word ($BE1E) and the screen; at every drop
                     (stopped -> running) the gloves' X and Zpos
        Screenshots: the first fights of a game (fight +90, stoppage +300, the drop +30), the side-on box view after a
        second fight, play with a 15:00 fighter in the box, a replay with gloves out.
summary play until a PenSum entry of CODE has been in for 300 frames and play runs, then open the pause menu's Penalty
        Summary and page it to the end (page_NN.png, log.json).

python gen_gloves_misconduct_check.py play ROM OUT GAMES SEED [--lines] [--natural]   (--natural: the fighters' strengths left alone)
python gen_gloves_misconduct_check.py summary ROM OUT SEED CODE(hex)"""
import json
import sys
from collections import Counter
from pathlib import Path

import gen_ot_check as G
import lowload
from gen_fight_options_check import (CLOCK, GMODE, GSP, SCREEN, SEED, SFLAGS_LO, TEAMS, boot, counts, games_loop, rec)
from gen_fight_momentum_check import PERLEN, computer

GLOVES, GLOVECORDS, REPLAY = 0xBE5C, 0xBEE2, 0xBE1E
MARKS, NMARKS = 0xF7B0, 0x40
PENSUM = 0xC5DC
SHOTS_PER_GAME = 40
NATURAL = "--natural" in sys.argv          # fights end on their own (no strengths set)


def pens(e):
    n = e.w(PENSUM)
    if not 0 < n <= 240:
        return []
    return [(e.w(PENSUM + 2 + i), e.b(PENSUM + 4 + i), e.b(PENSUM + 5 + i)) for i in range(0, n, 4)]


def marks(e):
    return [e.b(MARKS + i) for i in range(NMARKS)]


def dst(e, t, i):
    return e.w(TEAMS[t] + 0x66 + 2 * i)


def stats(e):
    return dict(pens=[e.w(TEAMS[t] + 6) for t in (0, 1)], penmin=[e.w(TEAMS[t] + 8) for t in (0, 1)],
                pim=[[e.b(TEAMS[t] + 0x102 + i) for i in range(26)] for t in (0, 1)])


def gloves(e):
    return e.w(GLOVECORDS), e.b(GLOVES + 0x18)


def play(rom, out, n, seed, lines_on):
    lowload.gentle()
    out.mkdir(parents=True, exist_ok=True)
    e = boot(rom, out, lines_on)
    e.setw(PERLEN, 2)                                   # 20 minutes
    if not G.into_play(e):
        raise SystemExit("never reached play")
    e.setl(SEED, (0x2545F491 * (seed + 1)) & 0xFFFFFFFF or 1)
    log = open(out / "log.jsonl", "w")
    shots = Counter()

    def note(**k):
        log.write(json.dumps(k) + "\n")
        log.flush()

    st = dict(game=1, fight_at=None, per_game=Counter(), track=[], stats=stats(e), npens=len(pens(e)), marks=marks(e),
              gl=None, stopped=bool(e.b(GMODE) & 1), due=[], shot_next=None)

    def shoot(name, frame, delay):
        if shots[st["game"]] < SHOTS_PER_GAME:
            shots[st["game"]] += 1
            st["due"].append((frame + delay, f"g{st['game']}_{frame + delay:07d}_{name}.png"))

    def every(game, frame, mine):
        if st["shot_next"]:
            e.screenshot(out / st["shot_next"])
            e.want_frame, st["shot_next"] = False, None
        for item in [x for x in st["due"] if x[0] <= frame + 1]:
            st["due"].remove(item)
            e.want_frame, st["shot_next"] = True, item[1]
        if game != st["game"]:
            st.update(game=game, track=[])
        stopped = bool(e.b(GMODE) & 1)
        clock, gsp, screen = e.w(CLOCK), e.w(GSP), e.b(SCREEN)
        where = dict(game=game, frame=frame, gsp=gsp, clock=clock, stopped=stopped, screen=screen)
        # fights
        if st["fight_at"] is None:
            for k in range(12):
                e.setb(rec(k) + 0x74, 14)
        now = {k for k in range(12) if e.b(rec(k) + 0x63) & 1}
        if now and st["fight_at"] is None:
            st["fight_at"], st["fighters"], st["ids"] = frame, set(now), {}
            st["fight_stopped"] = stopped
            shoot("fight", frame, 90)
        if st["fight_at"] is not None:
            st["fighters"] |= now
            for k in now:
                st["ids"].setdefault(k, (1 if e.b(rec(k) + 0x62) & 0x40 else 0, e.b(rec(k) + 0x66)))
            d = frame - st["fight_at"]
            if d == 12 and len(st["fighters"]) == 2 and not NATURAL:
                lo, hi = sorted(st["fighters"])
                e.setw(rec(lo) + 0x44, 3)
                e.setw(rec(hi) + 0x44, 5)
            if not now and d > 60:
                ids = sorted(st["ids"].values())
                for t, i in ids:
                    st["per_game"][(game, t, i)] += 1
                nth = [st["per_game"][(game, t, i)] for t, i in ids]
                c = counts(e)
                note(what="fight", **where, started_stopped=st["fight_stopped"], length=d, fighters=ids, nth=nth,
                     limit_counts=[c[i + 0x20 * t] for t, i in ids], marks=[(hex(MARKS + j), v) for j, v in enumerate(marks(e)) if v],
                     tmpdst=[f"{dst(e, t, i):04X}" for t, i in ids], gloves=gloves(e))
                for (t, i), k in zip(ids, nth):
                    st["track"].append(dict(game=game, team=t, idx=i, nth=k, end=frame, first=None, peak=0, served=0,
                                            tmap=Counter(), zero_at=None, back=None))
                    if k >= 2:
                        st["want_box_shot"] = True
                st["fight_at"] = None
        # the fighters' box words
        for r in st["track"]:
            if r["back"] is not None or r["game"] != game:
                continue
            v = dst(e, r["team"], r["idx"])
            if v & 0x8000:
                if r["first"] is not None or frame - r["end"] > 3000:
                    r["back"] = dict(frame=frame, stopped=stopped, word=f"{v:04X}", clock=clock, gsp=gsp,
                                     frames_after_zero=None if r["zero_at"] is None else frame - r["zero_at"])
                    note(what="box", **{k: (dict(v2) if isinstance(v2, Counter) else v2) for k, v2 in r.items()})
                continue
            secs = v & 0x0FFF
            if r["first"] is None:
                r["first"] = dict(frame=frame, word=f"{v:04X}", clock=clock, gsp=gsp)
            r["peak"] = max(r["peak"], secs)
            if secs == 0 and r["zero_at"] is None:
                r["zero_at"] = frame
            if not stopped and screen == 0 and secs:
                r["served"] += 1
                r["tmap"][f"{e.w(TEAMS[0] + 0x24)}-{e.w(TEAMS[1] + 0x24)}"] += 1
                if secs > 600 and not r.get("shot"):
                    r["shot"] = True
                    shoot("play_15min_box", frame, 600)
        # the side-on box view after a second fight
        if st.get("want_box_shot") and e.b(SFLAGS_LO) & 0x80:
            st["want_box_shot"] = False
            shoot("boxview", frame, 30)
        # stats, penalty summary, marks
        if frame % 10 == 0 or stopped != st["stopped"]:
            s = stats(e)
            if s != st["stats"]:
                ch = dict(pens=s["pens"] if s["pens"] != st["stats"]["pens"] else None,
                          penmin=s["penmin"] if s["penmin"] != st["stats"]["penmin"] else None,
                          pim={t: {i: [st["stats"]["pim"][t][i], s["pim"][t][i]] for i in range(26) if s["pim"][t][i] != st["stats"]["pim"][t][i]} for t in (0, 1)})
                note(what="stats", **where, **ch)
                st["stats"] = s
            p = pens(e)
            if len(p) < st["npens"]:
                st["npens"] = 0
            for tm, code, i in p[st["npens"]:]:
                note(what="pen", **where, time=tm, code=f"{code & 0x7F:02X}", team=code >> 7, idx=i,
                     tmpdst=f"{dst(e, code >> 7, i):04X}")
            st["npens"] = len(p)
        m = marks(e)
        if m != st["marks"]:
            note(what="marks", **where, changed={hex(MARKS + j): [st["marks"][j], m[j]] for j in range(NMARKS) if m[j] != st["marks"][j]})
            st["marks"] = m
        # gloves
        gx, gz = gloves(e)
        g = (gx, gz == 0xFF, bool(e.w(REPLAY)))
        if g != st["gl"]:
            note(what="gloves", **where, x=gx, zhi=gz, off=gz == 0xFF, replay=bool(e.w(REPLAY)), fight=st["fight_at"] is not None)
            if g[2] and gx and not st.get("replay_shot"):
                st["replay_shot"] = True
                shoot("replay", frame, 60)
            st["gl"] = g
        if st["stopped"] and not stopped:
            note(what="drop", **where, x=gx, zhi=gz)
            if gx or st.get("had_gloves"):
                shoot("drop", frame, 30)
            st["had_gloves"] = False
        if stopped and gx and not st["stopped"]:
            st["had_gloves"] = True
            shoot("stoppage", frame, 300)
        st["stopped"] = stopped

    frames = games_loop(e, n, every, note, max_frames=260000 * n)
    note(what="end", frames=frames)


def summary(rom, out, seed, code):
    """Play until a PenSum entry of CODE has been in 300 frames and play runs; then the pause menu's Penalty Summary."""
    from gen_injury_names_check import pic
    from PIL import Image
    lowload.gentle()
    out.mkdir(parents=True, exist_ok=True)
    e = boot(rom, out, False)
    e.setw(PERLEN, 2)
    if not G.into_play(e):
        raise SystemExit("never reached play")
    e.setl(SEED, (0x2545F491 * (seed + 1)) & 0xFFFFFFFF or 1)
    fight_at, seen, f = None, None, 0
    while f < 600000:
        if f % 60 == 0:
            computer(e)
        if fight_at is None:
            for k in range(12):
                e.setb(rec(k) + 0x74, 14)
        now = [k for k in range(12) if e.b(rec(k) + 0x63) & 1]
        if now and fight_at is None:
            fight_at = f
        if fight_at is not None and f - fight_at == 12 and len(now) == 2:
            e.setw(rec(now[0]) + 0x44, 3)
            e.setw(rec(now[1]) + 0x44, 5)
        if fight_at is not None and not now and f - fight_at > 60:
            fight_at = None
        if seen is None and any(c & 0x7F == code for _, c, _ in pens(e)):
            seen = f
        if seen is not None and f - seen > 300 and not e.b(GMODE) & 1 and e.b(SCREEN) == 0:
            break
        e.run(1)
        f += 1
    else:
        print("no entry", hex(code))
        return
    log = [dict(time=t, mmss=f"{t // 60}:{t % 60:02d}", code=f"{c & 0x7F:02X}", team=c >> 7, idx=i) for t, c, i in pens(e)]
    e.run(6, hold=["START"])
    e.run(90)
    Image.fromarray(pic(e)).save(out / "menu.png")
    for _ in range(7):
        e.run(4, hold=["DOWN"])
        e.run(20)
    e.run(4, hold=["C"])
    e.run(90)
    for k in range(len(log) + 6):
        Image.fromarray(pic(e)).save(out / f"page_{k:02d}.png")
        e.run(4, hold=["DOWN"])
        e.run(14)
    (out / "log.json").write_text(json.dumps(dict(rom=Path(rom).name, seed=seed, frame=f, period=e.w(GSP) + 1, clock=e.w(CLOCK),
                                                  log=log, stats={t: dict(penalties=e.w(TEAMS[t] + 6), penmin=e.w(TEAMS[t] + 8)) for t in (0, 1)}), indent=0))
    print(json.dumps(log))


if __name__ == "__main__":
    a = sys.argv
    if len(a) < 3:
        print(__doc__)
    elif a[1] == "play":
        play(a[2], Path(a[3]), int(a[4]), int(a[5]), "--lines" in a)
    elif a[1] == "summary":
        summary(a[2], Path(a[3]), int(a[4]), int(a[5], 16))
