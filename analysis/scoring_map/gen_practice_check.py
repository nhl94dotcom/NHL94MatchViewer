"""NOSE4Web's Practice play mode (2026-12-21, NHL 94 Genesis trial builds *_practice1.bin): Play Mode's sixth choice,
Practice, a shootout that never ends with the home team always shooting and its five shooters in turn.

Modes (ROM OUT):
  menu      Game Setup's Play Mode line cycled RIGHT through every choice twice, then LEFT twice: OptPlayMode, the
            three options a Shootout sets for itself (user records, penalties, line changes) and their saved copies
            after each press, a picture of each. The options are first set away from their defaults, so a restore shows.
  play      Practice started from Game Setup (Players: PLAYERS=one_home|one_away|two|none): the Shootout SetUp screen
            before the first shot (pictures), then ATTEMPTS attempts with a goal forced on every other one: per attempt
            the shooting team, homeshootnum, the shooter's roster slot and name, the goalie, the score; that it never
            ends; save RAM before and after (records). Then End Practice from the pause menu: where it lands, the
            Play Mode shown, and a new Practice and a Regular Season game started from there, clean.
  shootout  Shootout mode played to its end (goals forced by a pattern that ties after the regular rounds, so sudden
            death comes): rounds, the end, where it lands. The same on any ROM, retail included.
  playoffs  Playoffs started; the first game played into play, ended 1-0 by the clock, and the series screen after it.
  season_after  practice3: a Practice, End Practice, a Regular Season game tied at the 3rd's end on a season-shootout
            build: the mark, its shootout to the end, its pause list (no End Practice). --control: no Practice first.

python gen_practice_check.py MODE ROM OUT [PLAYERS] [ATTEMPTS]"""
import json
import sys
from pathlib import Path

import lowload
from emu import Emu

PLAYMODE, TMPPLAY, FOURWAY = 0xD048, 0xD074, 0xD046
OPTS = {"userrec": 0xD054, "pen": 0xD056, "line": 0xD058}
WATCH = {"players": 0xD04A, "goalie": 0xD052}
TMPS = {"userrec": 0xD05E, "pen": 0xD060, "line": 0xD062}
HOMESHOOT, SHOOTTEAM, GMODE2, BAPS, MARK = 0xD586, 0xD594, 0xC2FA, 0xC2F2, 0xFD02
GSP, CLOCK, SCREEN, SFLAGS, HMG, AWG = 0xC466, 0xC468, 0xFFF7, 0xC2EC, 0xC6DA, 0xCA3E
OBJ = 0xB04A


def to_setup(e):
    e.run(900)
    e.run(4, hold=["START"])
    e.run(120)
    e.run(4, hold=["START"])
    e.run(320)


def press(e, b, n=1, wait=26):
    for _ in range(n):
        e.run(4, hold=[b])
        e.run(wait)


def opts(e):
    return dict(mode=e.w(PLAYMODE), tmpmode=e.w(TMPPLAY), **{k: e.w(a) for k, a in WATCH.items()}, **{k: e.w(a) for k, a in OPTS.items()},
                **{"tmp_" + k: e.w(a) for k, a in TMPS.items()})


def sram(e):
    """Battery save RAM as the core keeps it (libretro memory 0)."""
    import ctypes as C
    p = e.lib.retro_get_memory_data(0)
    n = e.lib.retro_get_memory_size(0)
    return bytes(C.string_at(p, n)) if p and n else b""


PLAYERS = {"none": 0, "one_home": 1, "one_away": 2, "two": 4}
BA_TEAM, BA_SKTR, BA_GOALIE = 0xD404, 0xD406, 0xD408
HSGOALS, ASGOALS, SROUND, HSHOOTERS, ASHOOTERS = 0xD574, 0xD576, 0xD578, 0xD57A, 0xD588
OPTNOP, GMODE1, GMODE2W = 0xD04A, 0xD05A, 0xD05C


class Shot:
    def __init__(self, e, out):
        self.e, self.out, self.n = e, out, 0

    def pic(self, name):
        self.n += 1
        self.e.screenshot(self.out / f"{self.n:03d}_{name}.png")


def wait_menu(e, limit=3000):
    """Until a pause-style menu is up (sfpz) with the pads read: frames waited, or None."""
    for t in range(limit):
        if e.b(SFLAGS) & 1:
            e.run(60)
            return t
        e.run(1)
    return None


def state_line(e):
    return dict(gsp=e.w(GSP), gmode2=f"{e.b(GMODE2):02X}", baps=f"{e.b(BAPS):02X}", team=e.w(SHOOTTEAM),
                homeshootnum=e.w(HOMESHOOT), mark=f"{e.w(MARK):04X}", screen=e.b(SCREEN), sfpz=e.b(SFLAGS) & 1,
                score=[e.w(HMG), e.w(AWG)], mode=e.w(PLAYMODE), tmpmode=e.w(TMPPLAY))


def menu(rom, out):
    e = Emu(rom)
    to_setup(e)
    start = opts(e)
    print("at Game Setup:", json.dumps(start), flush=True)
    # the options a Shootout overrides set away from what they were, through the menu's own RAM
    for k, a in OPTS.items():
        e.setw(a, e.w(a) ^ 1)
    set_to = opts(e)
    print("options set to:", json.dumps(set_to), flush=True)
    rows = []
    step = 0
    for b, n in (("RIGHT", 12), ("LEFT", 12)):
        for i in range(n):
            before = e.w(PLAYMODE)
            for _ in range(4):                 # a lost press is pressed again
                press(e, b)
                if e.w(PLAYMODE) != before:
                    break
            step += 1
            o = opts(e)
            e.screenshot(out / f"menu_{step:02d}_{b}_{o['mode']}.png")
            rows.append(dict(step=step, press=b, **o))
            print(json.dumps(rows[-1]), flush=True)
    back = {k: e.w(a) for k, a in OPTS.items()}
    print("options at the end:", back, "as set:", {k: set_to[k] for k in OPTS}, flush=True)
    (out / "menu.json").write_text(json.dumps(dict(start=start, set_to=set_to, rows=rows), indent=1))


def roster(e, scnum):
    return e.b(OBJ + 0x80 * scnum + 0x66) if 0 <= scnum < 12 else None


def lists(e):
    return dict(home=[e.w(HSHOOTERS + 2 * i) for i in range(6)], away=[e.w(ASHOOTERS + 2 * i) for i in range(6)])


def goto_mode(e, want):
    for _ in range(12):
        if e.w(PLAYMODE) == want:
            return True
        press(e, "RIGHT")
    return e.w(PLAYMODE) == want


def set_players(e, want):
    """The Players line (the menu's second) pressed RIGHT until it shows `want`, then back up to Play Mode."""
    press(e, "DOWN")
    for _ in range(14):
        if e.w(OPTNOP) == want:
            break
        press(e, "RIGHT")
    press(e, "UP")
    return e.w(OPTNOP) == want


def force_goal(e, team):
    """The puck into the net the shooting team attacks (the goalie moved aside), as gen_goal_replay_check's shootout."""
    y = 245 if team == 0 else -245
    p = OBJ + 0x80 * 14
    for a, v in ((0, 3), (0x14, y - (20 if y > 0 else -20)), (0x18, 0), (0x28, 0), (0x2A, 6000 if y > 0 else -6000), (0x5E, 0)):
        e.setw(p + a, v & 0xFFFF)
    e.setb(p + 0x60, 0xFF)
    for k in (5, 11):
        e.setw(OBJ + 0x80 * k, 120)


def attempt(e, i, shooter_pad, force):
    """One attempt: waits for it to start, then a forced goal or a shot (C on the shooter's pad), until it ends."""
    for t in range(4000):
        if e.b(BAPS) & 4 and not e.b(SFLAGS) & 1:
            break
        e.run(1, hold=["START"] if t % 400 == 399 and e.b(SFLAGS) & 1 else [])
    else:
        return dict(i=i, started=False, **state_line(e))
    e.run(30)
    r = dict(i=i, started=True, team=e.w(SHOOTTEAM), ba_team=e.w(BA_TEAM), homeshootnum=e.w(HOMESHOOT), round=e.w(SROUND),
             shooter_scnum=e.w(BA_SKTR), shooter=roster(e, e.w(BA_SKTR)), goalie_scnum=e.w(BA_GOALIE),
             goalie=roster(e, e.w(BA_GOALIE)), goals_before=[e.w(HSGOALS), e.w(ASGOALS)], score_before=[e.w(HMG), e.w(AWG)],
             goaliemodes=[e.w(GMODE1), e.w(GMODE2W)], ctrl=[f"{e.b(OBJ + 0x80 * k + 0x62) & 8 and 1}" for k in range(12)])
    s0 = [e.w(HMG), e.w(AWG)]
    for t in range(3000):
        if force and t % 30 < 2:
            force_goal(e, r["team"])
        kw = {}
        if not force and shooter_pad and 60 <= t < 64:
            kw = {"hold" if shooter_pad == 1 else "hold2": ["C"]}
        e.run(1, **kw)
        if not e.b(BAPS) & 4:
            break
    r.update(frames=t, goal=[e.w(HMG), e.w(AWG)] != s0, score_after=[e.w(HMG), e.w(AWG)], goals_after=[e.w(HSGOALS), e.w(ASGOALS)],
             gmode2=f"{e.b(GMODE2):02X}", mark=f"{e.w(MARK):04X}")
    return r


def into_menu(e, sh, name):
    t = wait_menu(e)
    sh.pic(name)
    return t


def end_practice(e, sh, tag):
    """START during an attempt, then the pause list's last item (End Practice) with C."""
    for t in range(4000):
        if e.b(BAPS) & 4 and not e.b(SFLAGS) & 1:
            break
        e.run(1)
    e.run(60)
    press(e, "START")
    wait_menu(e)
    sh.pic(f"{tag}_pause_menu")
    press(e, "DOWN", 6)
    sh.pic(f"{tag}_pause_last_item")
    press(e, "C")
    e.run(400)
    sh.pic(f"{tag}_after_end_practice")
    return state_line(e)


def play(rom, out, players, attempts):
    e = Emu(rom)
    sh = Shot(e, out)
    to_setup(e)
    s0 = sram(e)
    ok = goto_mode(e, 5)
    set_players(e, PLAYERS[players])
    sh.pic("setup_practice")
    print("Practice chosen:", ok, "players", e.w(OPTNOP), json.dumps(opts(e)), flush=True)
    press(e, "START")
    print("intermission menu after", into_menu(e, sh, "first_menu"), "frames:", json.dumps(state_line(e)), flush=True)
    # Shootout SetUp
    press(e, "DOWN")
    press(e, "C")
    e.run(90)
    sh.pic("setup_screen")
    l0 = lists(e)
    press(e, "C")
    e.run(40)
    sh.pic("setup_list")
    press(e, "DOWN")
    press(e, "C")
    e.run(40)
    sh.pic("setup_after_pick")
    l1 = lists(e)
    press(e, "RIGHT")
    press(e, "C")
    e.run(40)
    sh.pic("setup_goalie_list")
    press(e, "DOWN")
    press(e, "C")
    e.run(40)
    sh.pic("setup_after_goalie_pick")
    l2 = lists(e)
    print("shooter lists: at first", l0, "after the slot-0 pick", l1, "after the goalie pick", l2, flush=True)
    press(e, "START")
    into_menu(e, sh, "menu_after_setup")
    press(e, "UP")
    press(e, "C")
    shooter_pad = {"one_home": 1, "two": 1}.get(players, 0)
    rows = []
    for i in range(attempts):
        r = attempt(e, i, shooter_pad, force=i % 2 == 0)
        rows.append(r)
        print(json.dumps(r), flush=True)
        if not r["started"]:
            sh.pic(f"not_started_{i}")
            break
        if i < 2:
            e.run(5)
            sh.pic(f"after_attempt_{i}")
    over = [r for r in rows if r.get("gmode2") and int(r["gmode2"], 16) & 8]
    print("ended (gmode2 bit 3) after any attempt:", bool(over), flush=True)
    after = end_practice(e, sh, "end1")
    print("after End Practice:", json.dumps(after), json.dumps(opts(e)), flush=True)
    s1 = sram(e)
    print("save RAM:", len(s0), "bytes;", "unchanged" if s0 == s1 else f"{sum(a != b for a, b in zip(s0, s1))} bytes changed", flush=True)
    # a new Practice from there
    press(e, "START")
    into_menu(e, sh, "second_practice_menu")
    print("second Practice, its menu:", json.dumps(state_line(e)), flush=True)
    press(e, "C")
    r = attempt(e, 0, shooter_pad, force=False)
    print("second Practice, first attempt:", json.dumps(r), flush=True)
    after2 = end_practice(e, sh, "end2")
    print("after the second End Practice:", json.dumps(after2), flush=True)
    # a Regular Season game from there
    goto_mode(e, 0)
    set_players(e, PLAYERS[players])
    sh.pic("setup_regular")
    print("Regular Season chosen:", json.dumps(opts(e)), flush=True)
    for k in range(60):
        if e.b(SCREEN) == 0 and not e.b(SFLAGS) & 1 and not e.b(0xC2EA) & 1:
            break
        press(e, "START", wait=60)
    e.run(300)
    sh.pic("regular_game")
    print("Regular Season game:", json.dumps(state_line(e)), "gmode", e.b(0xC2EA), "clock", e.w(CLOCK), flush=True)
    s2 = sram(e)
    (out / "play.json").write_text(json.dumps(dict(players=players, rows=rows, lists=[l0, l1, l2], after=after, after2=after2,
                                                   sram_same=s0 == s1), indent=1))


def pausing(rom, out, players, mode=5):
    """When does START pause a Practice (or Shootout) attempt: START pressed at each moment of an attempt, from the
    same state, held 4 and 12 frames, on pad 1 and pad 2."""
    e = Emu(rom)
    to_setup(e)
    goto_mode(e, mode)
    set_players(e, PLAYERS[players])
    press(e, "START")
    wait_menu(e)
    press(e, "C")
    for t in range(4000):
        if e.b(BAPS) & 4 and not e.b(SFLAGS) & 1:
            break
        e.run(1)
    print("attempt live at", t, json.dumps(state_line(e)), flush=True)
    base = bytes(e.serialize())
    res = []
    for at in (0, 30, 90, 150, 240, 330):
        for hold, pad in ((4, 1), (12, 1), (4, 2)):
            e.unserialize(base)
            e.run(at) if at else None
            live = bool(e.b(BAPS) & 4)
            e.run(hold, **{"hold" if pad == 1 else "hold2": ["START"]})
            got = None
            for k in range(120):
                if e.b(SFLAGS) & 1:
                    got = k
                    break
                e.run(1)
            res.append((at, hold, pad, live, got))
    for r in res:
        print("START at %3d frames, held %2d, pad %d, attempt live %s: paused after %s" % r, flush=True)


def shootout(rom, out, pattern="tie"):
    """Shootout mode (Demo players: the computer shoots both ways): goals forced on every attempt of the regular rounds
    (a tie), then sudden death with the home side's goal forced and the visitors' left to the computer, until it ends."""
    e = Emu(rom)
    sh = Shot(e, out)
    to_setup(e)
    goto_mode(e, 4)
    set_players(e, 0)
    press(e, "START")
    wait_menu(e)
    sh.pic("shootout_menu")
    press(e, "C")
    rows, regular = [], None
    for i in range(40):
        rnd = e.w(SROUND)
        if regular is None and i >= 2 and rnd > rows[-1]["round"] and rows[-1]["team"] == 1:
            pass
        team_next = e.w(SHOOTTEAM)
        if pattern == "home":                  # the home side's goals forced, the visitors' left to the computer
            force = team_next == 0
        else:
            force = True if len(rows) < 2 * 5 else team_next == 0
        r = attempt(e, i, 0, force)
        rows.append(r)
        print(json.dumps({k: r.get(k) for k in ("i", "started", "team", "round", "homeshootnum", "shooter", "goals_after", "gmode2", "frames")}), flush=True)
        if not r["started"]:
            break
        if int(r.get("gmode2", "0"), 16) & 8:
            e.run(200)
            sh.pic("shootout_over")
            for t in range(3000):
                e.run(1)
                if e.b(SCREEN) == 15 or (t > 600 and e.b(SFLAGS) & 1 == 0 and e.b(SCREEN) != 0):
                    break
            e.run(200)
            sh.pic("after_shootout")
            print("shootout over after attempt", i, "goals", [e.w(HSGOALS), e.w(ASGOALS)], "then:", json.dumps(state_line(e)), flush=True)
            break
    (out / "shootout.json").write_text(json.dumps(rows, indent=1))


def playoffs(rom, out):
    """New Playoffs, One - Home: into the first game, ended 1-0 at the end of the 3rd, the screens after it."""
    e = Emu(rom)
    sh = Shot(e, out)
    to_setup(e)
    goto_mode(e, 2)
    set_players(e, 1)
    sh.pic("setup_playoffs")
    print("mode", json.dumps(opts(e)), flush=True)
    for k in range(80):
        if e.b(SCREEN) == 0 and not e.b(SFLAGS) & 1:
            c = e.w(CLOCK)
            e.run(60)
            if e.w(CLOCK) != c:
                break
        if k in (0, 1, 2, 3):
            sh.pic(f"before_play_{k}")
        press(e, "START", wait=60)
    sh.pic("playoff_game")
    print("in play:", json.dumps(state_line(e)), "teams", e.b(0xC6F7), e.b(0xCA5B), flush=True)
    e.setw(GSP, 2)
    e.setw(CLOCK, 3)
    e.setw(HMG, 1)
    e.setw(AWG, 0)
    n = 0
    for t in range(12000):
        e.run(1)
        if t % 600 == 0:
            n += 1
            sh.pic(f"after_end_{n:02d}")
        if t % 300 == 299 and e.w(GSP) >= 4:
            e.run(4, hold=["START"])
    print("after:", json.dumps(state_line(e)), flush=True)


def goalies(rom, out, mode, players, manual, fourway=False, pause_item=False, after=False):
    """Who has the goalie in an attempt: OptGoalie, goaliemode1/2 and every record's person flag, for a Play Mode and
    Players choice; with `manual` the Goalies line (the menu's sixth) pressed to Manual Control first."""
    e = Emu(rom, fourway=fourway)
    sh = Shot(e, out)
    to_setup(e)
    goto_mode(e, mode)
    set_players(e, PLAYERS[players])
    if manual:
        press(e, "DOWN", 5)
        for _ in range(3):
            if e.w(0xD052) == 0:
                break
            press(e, "RIGHT")
        press(e, "UP", 5)
    sh.pic(f"setup_{mode}_{players}_{manual}")
    g0 = e.w(0xD052)
    press(e, "START")
    wait_menu(e)
    press(e, "C")
    for i in range(3 if pause_item == "twice" else 2):
        for t in range(4000):
            if e.b(BAPS) & 4 and not e.b(SFLAGS) & 1:
                break
            e.run(1)
        e.run(60)
        if pause_item and (i == 1 or (i == 2 and pause_item == "twice")):
            # the pause list's Manual / Auto Goalie item (the sixth) chosen by pad 1, then Resume Game
            before = [e.w(GMODE1), e.w(GMODE2W)]
            press(e, "START")
            wait_menu(e)
            press(e, "DOWN", 5)
            sh.pic(f"pause_goalie_item_{mode}_{players}")
            press(e, "C")
            e.run(30)
            sh.pic(f"pause_goalie_item_after_{mode}_{players}")
            mid = [e.w(GMODE1), e.w(GMODE2W)]
            press(e, "UP", 5)
            press(e, "C")
            for t in range(300):
                if not e.b(SFLAGS) & 1:
                    break
                e.run(1)
            e.run(30)
            print(f"   pause item: goaliemodes {before} -> {mid} in the menu, back in play {[e.w(GMODE1), e.w(GMODE2W)]}", flush=True)
        print(f"mode {mode} {players} manual={manual} 4-way={e.w(FOURWAY)} OptNOP={e.w(OPTNOP)}: OptGoalie at setup {g0}, now {e.w(0xD052)}; attempt {i} team {e.w(SHOOTTEAM)}",
              "goaliemodes", [e.w(GMODE1), e.w(GMODE2W)], "person flags",
              "".join("1" if e.b(OBJ + 0x80 * k + 0x62) & 8 else "0" for k in range(12)), "cont1/2", e.w(0xC328), e.w(0xC32A), flush=True)
        force_goal(e, e.w(SHOOTTEAM))
        for t in range(3000):
            e.run(1)
            if not e.b(BAPS) & 4:
                break
    if not after:
        return
    end_practice(e, sh, f"goalies_{players}")
    print("   after End Practice: mode", e.w(PLAYMODE), "OptGoalie", e.w(0xD052), "OptNOP", e.w(OPTNOP), flush=True)
    goto_mode(e, 0)
    set_players(e, PLAYERS[players])
    g = e.w(0xD052)
    for k in range(60):
        if e.b(SCREEN) == 0 and not e.b(SFLAGS) & 1 and not e.b(0xC2EA) & 1:
            break
        press(e, "START", wait=60)
    e.run(120)
    print(f"   Regular Season, Goalies {g}: goaliemodes {[e.w(GMODE1), e.w(GMODE2W)]}, gmode2 {e.b(GMODE2):02X}", flush=True)
    # out of the game (START, the pause list's last item is not an exit here: reset to Game Setup instead)
    e.reset() if hasattr(e, "reset") else None


def after_shootout(rom, out, players, fourway=False):
    """A normal Shootout's goalie modes for a Players choice, from power-on, after a Practice was looked at in the menu."""
    e = Emu(rom, fourway=fourway)
    to_setup(e)
    goto_mode(e, 5)
    goto_mode(e, 4)
    set_players(e, PLAYERS[players])
    g = e.w(0xD052)
    press(e, "START")
    wait_menu(e)
    press(e, "C")
    for t in range(4000):
        if e.b(BAPS) & 4 and not e.b(SFLAGS) & 1:
            break
        e.run(1)
    e.run(60)
    print(f"Shootout {players} 4-way={e.w(FOURWAY)}, Goalies {g}: goaliemodes {[e.w(GMODE1), e.w(GMODE2W)]}", flush=True)


def season_after(rom, out, control=False, attempts=3):
    """practice3 (2026-12-22): a Practice, End Practice, then a Regular Season game tied 1-1 with 3 s left in overtime on a build
    whose tied season games go to a shootout: the mark $FFFD02 at each step, the shootout attempt by attempt to its end,
    the pause list in its first attempt (pictures: no End Practice), where it lands. --control: no Practice first."""
    e = Emu(rom)
    sh = Shot(e, out)
    to_setup(e)
    log = {"control": control}
    if not control:
        goto_mode(e, 5)
        set_players(e, 1)
        press(e, "START")
        into_menu(e, sh, "practice_menu")
        press(e, "C")
        log["practice"] = [attempt(e, i, 1, force=i % 2 == 0) for i in range(attempts)]
        log["after_end_practice"] = end_practice(e, sh, "end")
        print("Practice:", json.dumps([{k: r.get(k) for k in ("i", "team", "goal", "mark")} for r in log["practice"]]),
              "after End Practice:", json.dumps(log["after_end_practice"]), flush=True)
    goto_mode(e, 0)
    set_players(e, 1)
    sh.pic("setup_regular")
    log["setup"] = opts(e)
    for k in range(80):
        if e.b(SCREEN) == 0 and not e.b(SFLAGS) & 1:
            c = e.w(CLOCK)
            e.run(60)
            if e.w(CLOCK) != c:
                break
        press(e, "START", wait=60)
    log["in_play"] = dict(**state_line(e), clock=e.w(CLOCK))
    print("Regular Season game in play:", json.dumps(log["in_play"]), flush=True)
    e.setw(GSP, 3)                              # overtime, 3 s left at 1-1 (gen_shootout_check's "tie")
    e.setw(CLOCK, 3)
    e.setw(HMG, 1)
    e.setw(AWG, 1)
    ot_set, seen = True, []
    for t in range(30000):
        e.run(1)
        g2 = e.b(GMODE2)
        line = (e.w(GSP), g2 & 1, e.b(SCREEN), e.b(SFLAGS) & 1)
        if not seen or seen[-1][1:] != line:
            seen.append((t, *line))
        if g2 & 1:
            break
        if e.w(GSP) == 3 and e.b(SCREEN) == 0 and not ot_set and e.w(CLOCK) > 10:
            e.setw(CLOCK, 3)                    # overtime too, if it comes, ends tied
            ot_set = True
        if t % 300 == 299:                      # a menu (the intermission's, a pause): C plays on; other screens: START
            e.run(4, hold=["C"] if e.b(SFLAGS) & 1 else ["START"] if e.b(SCREEN) != 0 else [])
    log["to_shootout"] = seen
    log["shootout_start"] = dict(**state_line(e), frame=t)
    print("to the shootout (frame, gsp, shootout bit, screen, sfpz):", seen, flush=True)
    print("shootout bit at", t, json.dumps(log["shootout_start"]), flush=True)
    e.run(200)
    sh.pic("shootout_start")
    rows = []
    for i in range(30):
        for k in range(3000):                   # an intermission-style menu: C plays on
            if e.b(BAPS) & 4 and not e.b(SFLAGS) & 1:
                break
            if e.b(SFLAGS) & 1 and k % 200 == 100:
                press(e, "C")
            e.run(1)
        if i == 0:                              # the pause list of a season shootout's attempt
            e.run(60)
            press(e, "START")
            wait_menu(e)
            sh.pic("pause_menu")
            log["pause_mark"] = f"{e.w(MARK):04X}"
            press(e, "DOWN", 8)
            sh.pic("pause_after_8_downs")
            press(e, "UP", 8)
            press(e, "START")
            e.run(60)
        team = e.w(SHOOTTEAM)
        r = attempt(e, i, 1 if team == 0 else 0, force=team == 0)
        rows.append(r)
        print(json.dumps({k: r.get(k) for k in ("i", "started", "team", "round", "goal", "goals_after", "gmode2", "mark", "frames")}), flush=True)
        if not r["started"] or int(r.get("gmode2", "0"), 16) & 8:
            break
    log["attempts"] = rows
    ends = []
    for t in range(6000):
        e.run(1)
        if t % 600 == 0:
            sh.pic(f"after_{t // 600:02d}")
            ends.append(dict(t=t, **state_line(e)))
        if t % 300 == 299 and e.b(SCREEN) != 0 and e.b(SFLAGS) & 1 == 0:
            e.run(4, hold=["START"])
    log["after"] = ends
    print("after the shootout:", json.dumps(ends[-1]), flush=True)
    (out / "season_after.json").write_text(json.dumps(log, indent=1))


def main():
    mode, rom, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    lowload.gentle()
    out.mkdir(parents=True, exist_ok=True)
    if mode == "menu":
        menu(rom, out)
    elif mode == "pausing":
        pausing(rom, out, sys.argv[4] if len(sys.argv) > 4 else "one_home", int(sys.argv[5]) if len(sys.argv) > 5 else 5)
    elif mode == "shootout":
        shootout(rom, out, sys.argv[4] if len(sys.argv) > 4 else "tie")
    elif mode == "playoffs":
        playoffs(rom, out)
    elif mode == "goalies":
        goalies(rom, out, int(sys.argv[4]), sys.argv[5], "--manual" in sys.argv, "--fourway" in sys.argv,
                "twice" if "--pause-twice" in sys.argv else "--pause" in sys.argv, "--after" in sys.argv)
    elif mode == "after_shootout":
        after_shootout(rom, out, sys.argv[4], "--fourway" in sys.argv)
    elif mode == "season_after":
        season_after(rom, out, "--control" in sys.argv)
    elif mode == "play":
        play(rom, out, sys.argv[4] if len(sys.argv) > 4 else "one_home", int(sys.argv[5]) if len(sys.argv) > 5 else 14)


if __name__ == "__main__":
    main()
