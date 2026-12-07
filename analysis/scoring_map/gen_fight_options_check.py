"""NOSE4Web's three Genesis options of 2026-12-06 (league requests), each against its base build:

lines   "Computer's most rested line": CompLine's even-strength part (.nopwr $F7CA) takes the line of 0-2 with the
        highest getlinee ($12EB4; a tie keeps the lower line). The computer on both sides, line changes On (OptLine
        $D058 = 0), penalties On Except Off-sides, 5-minute periods, GAMES games one after another. Each frame of play
        with the clock running: both teams' tmline (team struct +$16), strength (tmap +$24 each side) and the energy of
        the team's five skaters on the ice (tmpde, +$32 + 2 x roster index). Out: seconds by line at even strength,
        home and away, and the energy on the ice.
limit   "Fight limit": after N fights a player is out for the game (count bytes $FFF760 + roster index, + $20 for the
        visitors; tmpdst $112C at the Nth). gen_fight_once_check's computer games: every skater's fighting rating held
        at 14 between fights (nearly every hard hit a fight), the fighters' strengths set low once a fight is on. The
        count bytes are set to $FF at Game Setup (StartGame must clear them). Logged: each fight with both fighters'
        counts and tmpdst words, the count bytes at each game start, each second of play any player past the limit on
        the ice (a violation), both teams' on-ice skaters against tmap, the penalty summary's fighting majors.
        Also (v3, 2026-12-06): every out player's tmpdst as its kind changes ("out tmpdst"); how long a fighter who
        reached the limit stays on the ice and whether a whistle came first ("limit off", "ON AFTER WHISTLE"); each
        second, players on the ice against tmap and tmap against the box list (tmboxlist +$9A: entries whose tmpdst
        lacks the coincidental $4000 and the limit's $1000 make a team short, at most two) ("strength"); any penalty to a player at the
        limit and both teams' tmap for the next 150 game s ("penalty at limit", "after limit penalty").
banner  "Fight banner fix": penalties On (with offsides, OptPen 1), pad 1 skating at a visitor after each whistle and
        checking (gen_late_fight_check's pair mode: the build's late checks start fights), so fights start during the
        referee's signals. Each fight: the whistle's cause (a goal: the score changed; else RefPen / RefCnt / RefStep
        $C3F4 / $C3F0 / $C3F2 as they went), the referee state every frame for WINDOW frames, screenshots at +2, +20,
        +45, +70, +88 frames and then every 30 to +600 (the banner, then the fighting majors' calls). After the game's
        final whistle, a screenshot every 60 frames for 8000 frames (the three stars), START pressed on still screens.

python gen_fight_options_check.py lines ROM OUT GAMES [SEED]
python gen_fight_options_check.py limit ROM OUT GAMES N [--preload] [--lines]   (--preload: every count set to N-1 at each game's first frame of play, after StartGame's clear is checked; --lines: line changes On)
python gen_fight_options_check.py banner ROM OUT SEED [FRAMES]"""
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

import gen_ot_check as G
import lowload
from emu import Emu
from gen_fight_momentum_check import CLOCK, GSP, SCREEN, computer, rec, OPTPEN, OPTLINE, PERLEN, SEED

TEAMS = (0xC6CE, 0xCA32)
GMODE, COUNTS, NCOUNT = 0xC2EA, 0xF760, 0x40
REFCNT, REFSTEP, REFPEN = 0xC3F0, 0xC3F2, 0xC3F4
SFLAGS_LO = 0xC2ED        # sflags' low byte: bit 7 sfhor (the side-on view: the penalty box)
SFLAGS2_LO = 0xC2EF       # sflags2's low byte: bit 7 sf2offsig (the little offside ref is up), bit 1 sf2refref (PushRef wrote the ref map)
PEN_OFFSIDE = 0x10
FORCE_OFFSIDE = bool(os.environ.get("NHL94_FORCE_OFFSIDE"))   # a teammate moved offside as the carrier comes up the ice
WINDOW = 1500             # frames followed after a fight starts: the calls and the penalty box view
HMGOALS, AWGOALS = 0xC6DA, 0xCA3E
PENSUM = 0xC5DC


def s16(v):
    return v - 0x10000 if v & 0x8000 else v


def counts(e):
    return [e.b(COUNTS + i) for i in range(NCOUNT)]


def penalties(e):
    n = e.w(PENSUM)
    out = []
    if 0 < n <= 240:
        for i in range(n // 4):
            code = e.b(PENSUM + 4 + 4 * i)
            out.append((code & 0x7F, code >> 7, e.b(PENSUM + 5 + 4 * i)))
    return out


def majors(e):
    """Fighting majors so far this game by (team, roster index), from the penalty summary."""
    return Counter((t, who) for rule, t, who in penalties(e) if rule in (0x26, 0x28))


def f750(e):
    """$F750-$F75F: fight momentum's team word and timer ($F750, $F752), one fight a game's marks from $F754."""
    return {"momentum team": f"{e.w(0xF750):04X}", "momentum timer": e.sw(0xF752) if hasattr(e, "sw") else e.w(0xF752),
            "marks F754-F75F": [e.b(0xF754 + i) for i in range(12)]}


def team_of(e, k):
    return 1 if e.b(rec(k) + 0x62) & 0x40 else 0


def on_ice(e, t):
    """A team's records on the ice: (record, position, roster index)."""
    return [(k, e.b(rec(k) + 0x35), e.b(rec(k) + 0x66)) for k in range(6 * t, 6 * t + 6) if e.b(rec(k) + 0x35) != 0xFF]


BOXLIST = 0x9A


def boxlist(e, t):
    """The roster players in a team's penalty box, with their tmpdst words: every roster place whose word is positive
    (tmboxlist, ram94's +$9A, is used by no code: its bytes are left over)."""
    out = []
    for i in range(26):
        v = e.w(TEAMS[t] + 0x66 + 2 * i)
        if 0 < v < 0x8000:
            out.append((i, v))
    return out


PCRING = bool(os.environ.get("NHL94_PCRING"))   # a trace ROM (fl4_trace/make_trace_rom.py): box-word writes logged at $FFE100
RING_SITES = {1: "$007808", 2: "$00C834", 3: "$0130DA", 4: "$015986 SetupPenaltyShot", 5: "$015A02 forcepldata",
              6: "$015A7C ResetBench", 7: "$015AEE setplayer", 8: "$0157D8 setpersonel pass 1",
              9: "$015820 setpersonel pass 2"}


def ring_new(e, st):
    """Each frame: the trace ROM's new setpersonel entries (sites 8, 9: a2, d5 = player - 1, sort object, frame
    counter, his box word then, d4), kept per (team, roster) as the last lineup write for that player."""
    ptr = e.w(0xE000) & 0x3F0
    last = st.get("ring_ptr", 0)
    i = last
    while i != ptr:
        a = 0xE100 + i
        site = e.w(a)
        if site in (8, 9):
            a2, d5, obj, fr, word, d4 = (e.w(a + 2 * j) for j in range(1, 7))
            t = 0 if a2 == TEAMS[0] else 1 if a2 == TEAMS[1] else None
            if t is not None:
                st.setdefault("lineup", {})[(t, d5)] = dict(site=RING_SITES[site], frame=fr, word_then=f"{word:04X}",
                                                             sort_object=(obj - 0xB04A) // 0x80, d4=d4, clock=e.w(CLOCK))
        i = (i + 16) & 0x3F0
    st["ring_ptr"] = ptr


def ring(e, frames):
    """The trace ROM's log entries written in the given frame-counter values ($FFB03E)."""
    out = []
    for i in range(64):
        a = 0xE100 + 16 * i
        site, an, xn, a3, fr, d4, a2, a0 = (e.w(a + 2 * j) for j in range(8))
        if site in RING_SITES and site < 8 and fr in frames:
            obj = (a3 - 0xB04A) // 0x80 if 0xB04A <= a3 < 0xB04A + 12 * 0x80 and (a3 - 0xB04A) % 0x80 == 0 else None
            out.append(dict(site=RING_SITES[site], team_struct=f"{an:04X}", roster=xn // 2, sort_object=obj,
                            object_team=team_of(e, obj) if obj is not None else None, d4=d4, a2=f"{a2:04X}",
                            a0=f"{a0:04X}", frame=fr))
    return out


def dst_kind(v):
    return f"{v:04X}" if v & 0x8000 else f"{v & 0xF000:04X}+"


def boot(rom, out, lines_on):
    e = Emu(rom)
    G.to_setup(e, out)
    e.setw(OPTPEN, 2)
    e.setw(OPTLINE, 0 if lines_on else 1)
    e.setw(PERLEN, 0)
    return e


def games_loop(e, n, every_frame, note, max_frames=None):
    """gen_fight_once_check's game loop: the computer on both sides, START on still screens; calls every_frame(game,
    frame, mine) after each frame; counts games by the period going back to 1 after a period 3."""
    ours = tuple(e.b(a) for a in G.TEAMS)
    game, frame, still, last_clk, prev_gsp, late = 1, 0, 0, None, e.w(GSP), False
    note(what="game start", game=game)
    while game <= n and frame < (max_frames or 60 * 60 * 40 * n):
        mine = tuple(e.b(a) for a in G.TEAMS) == ours
        if frame % 60 == 0:
            computer(e)
            c = e.w(CLOCK)
            still = still + 1 if c == last_clk else 0
            last_clk = c
            if frame % 3600 == 0:
                lowload.breathe()
        e.run(1, hold=["START"] if (still >= 8 and e.b(SCREEN) not in (0, 0x80) and frame % 60 < 4) else [])
        frame += 1
        every_frame(game, frame, mine)
        gsp = e.w(GSP)
        if mine and gsp != prev_gsp:
            if gsp >= 2:
                late = True
            if gsp == 0 and late:
                game += 1
                late = False
                if game > n:
                    break
                note(what="game start", game=game)
        if mine:
            prev_gsp = gsp
    return frame


def lines(rom, out, n, seed):
    lowload.gentle()
    out.mkdir(parents=True, exist_ok=True)
    e = boot(rom, out, True)
    if not G.into_play(e):
        raise SystemExit("never reached play")
    e.setl(SEED, (0x2545F491 * (seed + 1)) & 0xFFFFFFFF or 1)
    log = open(out / "lines.jsonl", "w")

    def note(**k):
        log.write(json.dumps(k) + "\n")
        log.flush()

    secs = defaultdict(Counter)          # (game, team) -> {"even L" | "pp L" | "pk L" | "other L": frames}
    energy = defaultdict(lambda: [0.0, 0])  # (team, line) at even strength: summed mean energy of the five, frames
    changes = Counter()
    prev = [None, None]

    def every(game, frame, mine):
        if not mine or e.b(SCREEN) != 0 or e.b(GMODE) & 1:
            return
        tm = [e.w(TEAMS[t] + 0x24) for t in (0, 1)]
        for t in (0, 1):
            line = e.w(TEAMS[t] + 0x16)
            kind = "even" if tm[0] == tm[1] else "pp" if tm[t] > tm[1 - t] else "pk"
            secs[(game, t)][f"{kind} {line}"] += 1
            if line != prev[t]:
                changes[(t, kind)] += 1
                prev[t] = line
            if kind == "even":
                sk = [idx for k, pos, idx in on_ice(e, t) if 1 <= pos <= 5]
                if sk:
                    en = sum(e.w(TEAMS[t] + 0x32 + 2 * i) for i in sk) / len(sk)
                    energy[(t, line)][0] += en
                    energy[(t, line)][1] += 1

    frames = games_loop(e, n, every, note)
    res = dict(rom=Path(rom).name, games=n, seed=seed, frames=frames,
               seconds={f"g{g} {'home' if t == 0 else 'away'}": {k: round(v / 60, 1) for k, v in sorted(c.items())} for (g, t), c in sorted(secs.items())},
               energy={f"{'home' if t == 0 else 'away'} line {l}": round(s / max(1, c)) for (t, l), (s, c) in sorted(energy.items())},
               changes={f"{'home' if t == 0 else 'away'} {k}": v for (t, k), v in sorted(changes.items())})
    tot = defaultdict(Counter)
    for (g, t), c in secs.items():
        for k, v in c.items():
            if k.startswith("even"):
                tot["home" if t == 0 else "away"][k] += v
    res["even_share"] = {side: {k: round(100 * v / sum(c.values()), 1) for k, v in sorted(c.items())} for side, c in tot.items()}
    (out / "lines.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(dict(rom=res["rom"], even_share=res["even_share"], energy=res["energy"]), indent=1))


def limit(rom, out, n, N, preload=False, lines_on=False):
    lowload.gentle()
    out.mkdir(parents=True, exist_ok=True)
    e = boot(rom, out, lines_on)
    if PCRING:
        e.setw(0xE000, 0)
    for i in range(NCOUNT):
        e.setb(COUNTS + i, 0xFF)
    if not G.into_play(e):
        raise SystemExit("never reached play")
    e.setl(SEED, 0x2545F491)
    log = open(out / "limit.jsonl", "w")

    def note(**k):
        log.write(json.dumps(k) + "\n")
        log.flush()
        if k["what"] in ("game start", "fight", "VIOLATION", "end", "RETURN WRITE", "ON AFTER WHISTLE", "SHORTER THAN BOX", "penalty at limit", "after limit penalty", "limit off"):
            print(k, flush=True)

    st = dict(fight_at=None, fighters=set(), out=set(), tally=Counter(), pen_seen=0, prev=counts(e), game=1,
              strength=Counter(), seen_viol=set(), per_game=Counter(), last_major={}, left=set(), reach={}, kinds={},
              boxcheck=Counter(), seen_short=set(), watch=[])

    def every(game, frame, mine):
        if game != st["game"]:
            st.update(game=game, out=set(), seen_viol=set())   # (left is keyed by game)
            note(what="counts at game start", game=game, counts=counts(e))
            st["prev"] = counts(e)
        if not preload and game not in st.setdefault("pre", set()) and mine and e.b(SCREEN) == 0 and not e.b(GMODE) & 1:
            c0 = counts(e)
            note(what="counts at first play", game=game, cleared=not any(c0), counts=c0, f750=f750(e))
            st["pre"].add(game)
            st["prev"] = c0
        if preload and game not in st.setdefault("pre", set()) and mine and e.b(SCREEN) == 0 and not e.b(GMODE) & 1:
            c0 = counts(e)                                # the first frame of play: StartGame has cleared them?
            note(what="counts at first play", game=game, cleared=not any(c0), counts=c0, f750=f750(e))
            for i in range(NCOUNT):
                e.setb(COUNTS + i, N - 1)                 # every player one fight from the limit
            st["pre"].add(game)
            st["prev"] = counts(e)
        if st["fight_at"] is None:
            for k in range(12):
                e.setb(rec(k) + 0x74, 14)
        now = {k for k in range(12) if e.b(rec(k) + 0x63) & 1}
        if now and st["fight_at"] is None:
            st["fight_at"], st["fighters"], st["ids"] = frame, set(now), {}
            st["maj_before"] = majors(e)
        if st["fight_at"] is not None:
            st["fighters"] |= now
            for k in now:                                # who they are as the fight starts (records change hands after)
                st["ids"].setdefault(k, (team_of(e, k), e.b(rec(k) + 0x66)))
            d = frame - st["fight_at"]
            if d == 12 and len(st["fighters"]) == 2:
                lo, hi = sorted(st["fighters"])
                e.setw(rec(lo) + 0x44, 3)
                e.setw(rec(hi) + 0x44, 5)
            if not now and d > 60:
                ids = sorted(st["ids"].values())
                cs = [e.b(COUNTS + idx + 0x20 * t) for t, idx in ids]
                dst = [e.w(TEAMS[t] + 0x66 + 2 * idx) for t, idx in ids]
                st["tally"]["fights"] += 1
                for (t, idx), c in zip(ids, cs):
                    st["per_game"][(game, t, idx)] += 1
                    if c >= N:
                        if (t, idx) not in st["out"]:
                            st["reach"][(game, t, idx)] = dict(frame=frame, whistle=False, restarted=False)
                        st["out"].add((t, idx))
                note(what="fight", game=game, gsp=e.w(GSP), clock=e.w(CLOCK), fighters=ids, counts=cs,
                     tmpdst=[f"{v:04X}" for v in dst], fights_this_game=[st["per_game"][(game, t, idx)] for t, idx in ids],
                     f750=f750(e))
                st.setdefault("pending", []).append((frame + 1200, game, ids, st["maj_before"]))
                st["fight_at"] = None
        for item in [x for x in st.get("pending", []) if x[0] <= frame]:   # did each fighter get a major for it?
            st["pending"].remove(item)
            _, g0, ids, before = item
            if g0 == game:
                now_m = majors(e)
                got = [now_m[i] - before[i] for i in ids]
                for i, gm in zip(ids, got):
                    st["last_major"][(game,) + tuple(i)] = gm
                st["tally"]["fighters with a major"] += sum(1 for x in got if x)
                st["tally"]["fighters without a major"] += sum(1 for x in got if not x)
                note(what="fight majors", game=game, fighters=ids, majors=got,
                     tmpdst=[f"{e.w(TEAMS[t] + 0x66 + 2 * idx):04X}" for t, idx in ids],
                     counts=[e.b(COUNTS + idx + 0x20 * t) for t, idx in ids])
        if frame % 30 == 0:
            pens = penalties(e)
            if len(pens) < st["pen_seen"]:
                st["pen_seen"] = 0
            for rule, team, who in pens[st["pen_seen"]:]:
                if e.b(COUNTS + who + 0x20 * team) >= N and mine:
                    note(what="penalty at limit", game=game, gsp=e.w(GSP), clock=e.w(CLOCK), rule=hex(rule), team=team,
                         roster=who, count=e.b(COUNTS + who + 0x20 * team), tmap=[e.w(TEAMS[u] + 0x24) for u in (0, 1)],
                         box=[[(i, f"{v:04X}") for i, v in boxlist(e, u)] for u in (0, 1)])
                    st["watch"].append(dict(game=game, frame=frame, rule=hex(rule), team=team, roster=who, secs=Counter()))
                    st["tally"][f"penalties at the limit {hex(rule)}"] += 1
                st["tally"]["fighting majors" if rule in (0x26, 0x28) else "instigator" if rule == 0x2A else "other penalties"] += 1
            st["pen_seen"] = len(pens)
        mk = [e.b(0xF754 + i) for i in range(8)]
        if mk != st.get("marks"):                        # one fight a game's marks, as they change
            if st.get("marks") is not None:
                note(what="marks", game=game, frame=frame, gsp=e.w(GSP), clock=e.w(CLOCK), screen=e.b(SCREEN),
                     gmode=e.b(GMODE), marks=mk, counts_zero=not any(counts(e)))
            st["marks"] = mk
        c = counts(e)
        if c != st["prev"]:
            note(what="counts", game=game, frame=frame, screen=e.b(SCREEN), gsp=e.w(GSP), clock=e.w(CLOCK), changed={hex(COUNTS + i): [st["prev"][i], c[i]] for i in range(NCOUNT) if c[i] != st["prev"][i]})
            st["prev"] = c
        stopped = bool(e.b(GMODE) & 1)
        if PCRING:
            ring_new(e, st)
        for (t, idx) in st["out"]:                      # each frame: the moment an out player's word goes negative
            v = e.w(TEAMS[t] + 0x66 + 2 * idx)
            pv = st.setdefault("dst_prev", {}).get((t, idx))
            if pv is not None and v != pv and v & 0x8000 and not pv & 0x8000:
                note(what="RETURN WRITE", game=game, frame=frame, team=t, roster=idx, was=f"{pv:04X}", now=f"{v:04X}",
                     clock=e.w(CLOCK), gsp=e.w(GSP), gmode=f"{e.b(GMODE):02X}", screen=e.b(SCREEN),
                     refpen=f"{e.w(REFPEN):04X}", refcnt=e.sw(REFCNT), score=[e.w(HMGOALS), e.w(AWGOALS)],
                     tmline=[e.w(TEAMS[u] + 0x16) for u in (0, 1)], tmap=[e.w(TEAMS[u] + 0x24) for u in (0, 1)],
                     on_ice=idx in {i for k, pos, i in on_ice(e, t)}, since_whistle=frame - st.get("whistle_at", frame),
                     box=[[(i, f"{w:04X}") for i, w in boxlist(e, u)] for u in (0, 1)],
                     holders=[(k, team_of(e, k)) for k in range(12) if e.b(rec(k) + 0x66) == idx and e.b(rec(k) + 0x35) != 0xFF],
                     ring=ring(e, {e.w(0xB03E), (e.w(0xB03E) - 1) & 0xFFFF}) if PCRING else None,
                     lineup_write=st.get("lineup", {}).get((t, idx)) if PCRING else None)
            st["dst_prev"][(t, idx)] = v
        if stopped and not st.get("was_stopped"):
            st["whistle_at"] = frame
        st["was_stopped"] = stopped
        for key, r in st["reach"].items():           # a fighter who reached the limit: until he is off the ice
            if "off" in r or key[0] != game:
                continue
            if stopped:
                r["whistle"] = True
            elif r["whistle"]:
                r["restarted"] = True
        if frame % 60 == 0 and mine:
            for (t, idx) in st["out"]:                  # out players' tmpdst, as its kind changes
                v = e.w(TEAMS[t] + 0x66 + 2 * idx)
                kd = dst_kind(v)
                if st["kinds"].get((game, t, idx)) != kd:
                    note(what="out tmpdst", game=game, gsp=e.w(GSP), clock=e.w(CLOCK), team=t, roster=idx,
                         was=st["kinds"].get((game, t, idx)), now=f"{v:04X}", screen=e.b(SCREEN), stopped=stopped)
                    st["kinds"][(game, t, idx)] = kd
            for (g, t, idx), r in st["reach"].items():
                if "off" in r or g != game:
                    continue
                here = {i for k, pos, i in on_ice(e, t)}
                if idx not in here:
                    r["off"] = frame
                    note(what="limit off", game=game, team=t, roster=idx, game_s=round((frame - r["frame"]) / 24, 1),
                         whistle_first=r["whistle"], clock=e.w(CLOCK), stopped=stopped, tmpdst=f"{e.w(TEAMS[t] + 0x66 + 2 * idx):04X}")
                    st["tally"]["limit off " + ("at or after a whistle" if r["whistle"] else "in running play")] += 1
                elif r["restarted"] and not r.get("flag"):
                    r["flag"] = True
                    note(what="ON AFTER WHISTLE", game=game, team=t, roster=idx, clock=e.w(CLOCK),
                         game_s=round((frame - r["frame"]) / 24, 1), tmpdst=f"{e.w(TEAMS[t] + 0x66 + 2 * idx):04X}")
                    st["tally"]["on after a whistle"] += 1
            for w in list(st["watch"]):                 # both teams' strength after a penalty to a player at the limit
                if w["game"] != game or frame - w["frame"] > 150 * 24:
                    st["watch"].remove(w)
                    note(what="after limit penalty", **{k: v for k, v in w.items() if k != "secs"},
                         seconds_by_tmap={k: v for k, v in sorted(w["secs"].items())})
                elif e.b(SCREEN) == 0 and not stopped:
                    w["secs"][f"home {e.w(TEAMS[0] + 0x24)} away {e.w(TEAMS[1] + 0x24)}"] += 1
        if frame % 60 == 0 and mine and e.b(SCREEN) == 0 and not e.b(GMODE) & 1:
            for t in (0, 1):                              # the box against tmap, and the ice against tmap
                bl = boxlist(e, t)
                short = sum(1 for i, v in bl if not v & 0x8000 and not v & 0x5000 and v & 0xFFF)   # $4000 coincidental, $1000 the limit's mark: neither makes a team short
                expect = 6 - min(2, short)
                tm, n_ice = e.w(TEAMS[t] + 0x24), len(on_ice(e, t))
                st["boxcheck"]["tmap = box" if tm == expect else "tmap < box" if tm < expect else "tmap > box"] += 1
                st["boxcheck"]["ice = tmap" if n_ice == tm else "ice < tmap" if n_ice < tm else "ice > tmap"] += 1
                if (tm < expect or n_ice < tm) and (game, t, tm, expect, n_ice) not in st["seen_short"]:
                    st["seen_short"].add((game, t, tm, expect, n_ice))
                    note(what="SHORTER THAN BOX", game=game, team=t, clock=e.w(CLOCK), gsp=e.w(GSP), tmap=tm, from_box=expect,
                         on_ice=n_ice, box=[(i, f"{v:04X}") for i, v in bl])
                if tm > expect and (game, t, tm, expect, "over") not in st["seen_short"]:
                    st["seen_short"].add((game, t, tm, expect, "over"))
                    note(what="tmap over box", game=game, team=t, clock=e.w(CLOCK), gsp=e.w(GSP), tmap=tm, from_box=expect,
                         on_ice=n_ice, box=[(i, f"{v:04X}") for i, v in bl])
            for t in (0, 1):
                ice = on_ice(e, t)
                sk = sum(1 for k, pos, idx in ice if 1 <= pos <= 5)
                tm = e.w(TEAMS[t] + 0x24)
                st["strength"][f"{'home' if t == 0 else 'away'} skaters {sk} tmap {tm}"] += 1
                here = {idx for k, pos, idx in ice}
                for t2, idx in st["out"]:                # gone from the ice since reaching the limit (a fight in
                    if t2 == t and idx not in here:      # running play: he skates on until the whistle sends him off)
                        st["left"].add((game, t, idx))
                for k, pos, idx in ice:
                    if (t, idx) in st["out"] and (game, t, idx) in st["left"] and (game, t, idx) not in st["seen_viol"]:
                        st["seen_viol"].add((game, t, idx))
                        note(what="VIOLATION", game=game, gsp=e.w(GSP), clock=e.w(CLOCK), team=t, roster=idx, pos=pos,
                             tmpdst=f"{e.w(TEAMS[t] + 0x66 + 2 * idx):04X}", count=e.b(COUNTS + idx + 0x20 * t),
                             majors_this_game=majors(e)[(t, idx)], fights_this_game=st["per_game"][(game, t, idx)],
                             last_fight_major=st["last_major"].get((game, t, idx)))
                for t2, idx in st["out"]:
                    if t2 == t:
                        st["tally"]["seconds checked, out players"] += 1

    frames = games_loop(e, n, every, note)
    top = Counter()
    for (g, t, idx), v in st["per_game"].items():
        top[v] += 1
    note(what="end", frames=frames, **st["tally"], fights_per_player_game=dict(sorted(top.items())),
         strength=dict(sorted(st["strength"].items())), boxcheck=dict(st["boxcheck"]))


def banner(rom, out, seed, frames):
    import gen_late_fight_check as L
    lowload.gentle()
    out.mkdir(parents=True, exist_ok=True)
    sys.argv[2] = str(out / "x")                     # Run's to_setup writes beside it
    r = L.Run(rom, seed, "pair", False, False, False, optpen=1)   # penalties On, offsides too (set before the game starts)
    e = r.e
    note_gmode = e.b(GMODE)                          # btst #gmoffs tests this byte: $20 = offsides on
    log = open(out / "banner.jsonl", "w")

    def note(**k):
        log.write(json.dumps(k) + "\n")
        log.flush()
        if k["what"] != "ref":
            print(k, flush=True)

    SHOTS = [2, 20, 45, 70, 88] + list(range(100, 300, 10)) + list(range(300, 601, 30))
    st = dict(f=0, fighting=False, fight=0, start=None, stop_f=None, score=None, refs=[], whistle=None)
    orig = e.run

    def run(n=1, **kw):
        orig(n, **kw)
        st["f"] += n
        f = st["f"]
        stopped = e.b(GMODE) & 1
        play = e.b(SCREEN) == 0
        if stopped and st["stop_f"] is None and play:
            st.update(stop_f=f, whistle=dict(gsp=e.w(GSP), clock=e.w(CLOCK), score_before=st["score"], gmode=e.b(GMODE),
                                             ref=[], codes=[]))
        if stopped and st["whistle"] is not None and e.w(REFPEN) not in st["whistle"]["codes"]:
            st["whistle"]["codes"].append(e.w(REFPEN))     # every call the referee makes at this stoppage
        if st["stop_f"] is not None and f - st["stop_f"] == 100:     # the referee's window: what was called
            st["nstop"] = st.get("nstop", 0) + 1
            e.screenshot(out / f"stop{st['nstop']:02d}_P{e.w(GSP) + 1}_{e.w(CLOCK)}.png")
        if st["stop_f"] is not None and f - st["stop_f"] <= 180 and f - st["stop_f"] in (1, 10, 30, 60, 90, 120, 180):
            st["whistle"]["ref"].append([f - st["stop_f"], e.w(REFPEN), s16(e.w(REFCNT)), s16(e.w(REFSTEP))])
        if not stopped:
            st["stop_f"] = None
            st["score"] = [e.w(HMGOALS), e.w(AWGOALS)]
        if e.b(GMODE) & 0x40 and st.get("final") is None:   # the game's final whistle: the screens after it
            st["final"] = f
            note(what="final whistle", f=f, ref=[e.w(REFPEN), s16(e.w(REFCNT)), s16(e.w(REFSTEP))])
        if st.get("final") is not None and (f - st["final"]) % 30 == 0 and f - st["final"] <= 3000:
            e.screenshot(out / f"final_{(f - st['final']) // 30:03d}.png")
        if FORCE_OFFSIDE and play and not stopped and e.b(rec(14) + 0x60) == 0 and f - st.get("forced", -9999) > 900:
            k = e.b(rec(14) + 0x61)                      # the carrier: send a teammate over the blue line ahead of him
            if k < 12:
                vy, py = s16(e.w(rec(k) + 0x2A)), s16(e.w(rec(k) + 0x14))
                if abs(py) < 0x40 and abs(vy) > 300:
                    up = vy > 0
                    mate = next((j for j in (range(6) if k < 6 else range(6, 12)) if j != k and 2 < e.b(rec(j) + 0x35) < 6
                                 and e.b(rec(j) + 0x35) != 0xFF), None)
                    if mate is not None:
                        st["forced"], st["hold"] = f, (mate, 0x90 if up else -0x90 & 0xFFFF, k)
                        st["nforced"] = st.get("nforced", 0) + 1
        if st.get("hold"):                               # keep him there until the puck crosses the line (ChkOffsides
            mate, y, k = st["hold"]                      # flags a team only if one is past it at that moment)
            py = s16(e.w(rec(14) + 0x14))
            if stopped or not play or f - st["forced"] > 400 or abs(py) > 0x60 or e.b(rec(14) + 0x61) != k:
                st["hold"] = None
            else:
                for off in (0x14, 0x20):                 # now and the previous frame's copy
                    e.setw(rec(mate) + off, y)
                e.setw(rec(mate) + 0x2A, 0)
        fighting = any(e.b(rec(k) + 0x63) & 1 for k in range(12))
        if fighting and not st["fighting"] and play:
            if st["start"] is not None:                  # the last fight's record, cut short by this one
                note(what="ref", n=st["fight"], refs=st["refs"], sflags2=st["sf2"], cut_at=f - st["start"])
            st["fight"] += 1
            sc = [e.w(HMGOALS), e.w(AWGOALS)]
            w = st["whistle"] or {}
            cause = ("goal" if w.get("score_before") and sc != w.get("score_before") else "clock running" if not stopped
                     else "offside" if PEN_OFFSIDE in w.get("codes", []) else "other whistle")
            st["offside_fight"] = cause == "offside"
            st["sf2"] = []
            st["start"] = f
            st["refs"] = []
            note(what="fight", n=st["fight"], f=f, cause=cause, since_whistle=(f - st["stop_f"]) if st["stop_f"] else None,
                 whistle=w, ref_now=[e.w(REFPEN), s16(e.w(REFCNT)), s16(e.w(REFSTEP))], gsp=e.w(GSP), clock=e.w(CLOCK), score=sc)
        st["fighting"] = fighting
        if st["start"] is not None:
            d = f - st["start"]
            if d <= WINDOW:
                st["refs"].append([d, e.w(REFPEN), s16(e.w(REFCNT)), s16(e.w(REFSTEP)), int(fighting)])
                b = e.b(SFLAGS2_LO)
                v = [b >> 7 & 1, b >> 1 & 1, e.b(SFLAGS_LO) >> 7 & 1]
                if not st["sf2"] or st["sf2"][-1][1:4] != v:  # the little ref's flag and a ref-map write, as they change
                    st["sf2"].append([d] + v + [s16(e.w(REFCNT))])
            if st.get("offside_fight") and d <= 700 and d % 5 == 0:
                e.screenshot(out / f"offside{st['fight']:02d}_{d:03d}.png")
            if d in SHOTS and st["fight"] <= 14:
                e.screenshot(out / f"fight{st['fight']:02d}_{d:03d}.png")
            if d == WINDOW:
                note(what="ref", n=st["fight"], refs=st["refs"], sflags2=st["sf2"])
                st["start"] = None

    e.run = run
    res = r.go(frames)
    note(what="game over", forced_offsides=st.get("nforced", 0), gmode_at_start=hex(note_gmode), offsides_on=bool(note_gmode & 0x20), frames=res["frames"], stops=len(res["stops"]), pens=[p for p in res["final_pens"]][:40])
    # the three stars and the screens after the game
    for i in range(8000):
        orig(1, hold=["START"] if i % 600 in range(300, 304) else [])
        if i % 60 == 0:
            e.screenshot(out / f"end_{i // 60:03d}.png")
    note(what="done")


if __name__ == "__main__":
    cmd, rom, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    if cmd == "lines":
        lines(rom, out, int(sys.argv[4]), int(sys.argv[5]) if len(sys.argv) > 5 else 0)
    elif cmd == "limit":
        limit(rom, out, int(sys.argv[4]), int(sys.argv[5]), "--preload" in sys.argv, "--lines" in sys.argv)
    elif cmd == "banner":
        banner(rom, out, int(sys.argv[4]), int(sys.argv[5]) if len(sys.argv) > 5 else 200000)
