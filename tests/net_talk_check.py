"""What the online bot says in netplay chat (analysis/scoring_map/net_talk.py, net_notes.py): line lengths, pacing, its own
lines recognised, and the notes' rules on made-up matches. No RetroArch, ROM or recording needed.

python tests/net_talk_check.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis" / "scoring_map"))
import net_notes as N  # noqa: E402
import net_talk as T  # noqa: E402

failed = 0


def check(ok, what):
    global failed
    failed += not ok
    print("ok  " if ok else "FAIL", what)


class Cmd:
    sent = []

    def send(self, text):
        self.sent.append((now[0], text.removeprefix("NETPLAY_SAY ")))


now = [100.0]
roms = {"nhl94": {}, "gens": {}, "snesfights": {}}
fixed = [*T.greeting("Sam", 100, True, roms), *T.greeting("x" * 32, 100, True, roms), *T.help_lines(True, roms), *T.help_lines(False, {}),
         *T.switching("snesfights"), T.unknown("101"), T.AGAIN, T.NO_NOTES, T.NO_GAME, T.ADDING, T.STILL, T.TOO_SOON, N.xg_line({"xg": 15.9, "axg": 12.3}), "Difficulty 100 from now on.", "We're already on snesfights.",
         "snesfights isn't ready. Try again soon.", "Moment saved. Tap A to go back.", N.result_line(0, 26), N.result_line(4, 4)]
long = [x for x in fixed if len(x) > T.LIMIT]
check(not long, f"every fixed line fits {T.LIMIT} characters {long}")
check(T.unknown("60") is None and T.unknown("nice goal 101") is None and T.unknown("101"), "only a lone number over 100 is corrected")
check(T.wants_help("Help ") and T.wants_help("!help") and not T.wants_help("help me"), "help")
check(all(map(T.wants_xg, ("xg", "XG?", "!xG ", "expected  goals"))) and not T.wants_xg("nice xg"), "xg")
check(T.wants_notes("notes") and not T.wants_notes("nice notes"), "notes")

talk = T.Talk(Cmd(), lambda: now[0])
talk.say(*[f"note {i}" for i in range(7)], wait=3)
check(talk.step(True) is None, "waits before the first line")
now[0] += 3
check(talk.step(False) is None, "says nothing to nobody")
for _ in range(400):
    talk.step(True)
    if len(Cmd.sent) == 2:
        talk.say("answer", first=True) if "answer" not in [x for _, x in Cmd.sent] + [x for x, _ in talk.queue] else None
    now[0] += .1
said = Cmd.sent
check([x for _, x in said] == ["note 0", "note 1", "answer"] + [f"note {i}" for i in range(2, 7)], "answers go first, the rest in order")
check(all(b[0] - a[0] >= T.GAP - .01 for a, b in zip(said, said[1:])), "never closer than GAP")
check(all(sum(t <= u < t + T.FADE - .2 for u, _ in said) <= T.SHOWN for t, _ in said), "never more than fit the screen")
check(talk.own("Bot: note 1") and not talk.own("Bot: note 1") and not talk.own("Sam: hello"), "its own lines known, each once")

shot = lambda team, xg, goal, kind="shot", **more: {"team": team, "xg": xg, "result": "goal" if goal else "save", "kind": kind, "idx": 1, **more}
m = {"system": "snes", "t": list(range(0, 600000, 16)), "goals": [{"team": 1, "f": f} for f in (1000, 5000, 9000)],
     "turnovers": [{"from": 0, "f": 900}, {"from": 0, "f": 4800}, {"from": 0, "f": 8000}], "passes": [],
     "shotList": [shot(0, .02, False) for _ in range(9)] + [shot(0, .02, False, move="EA Special"), shot(0, .72, False)]
     + [shot(1, .5, True, "one-timer") for _ in range(3)], "rosters": [[{"name": "A Goalie"}, {"name": "Joe Sakic"}], []]}
lines = N.notes(m, 0)
check(lines[0] == "Expected goals: you 0.9, me 1.5." and "3 of my 3 goals were one-timers." in lines and "2 of my goals followed pucks you lost." in lines
      and "You: no goals on 9 low-chance shots." in lines and "Get closer, or try a deke." in lines and lines[-1] == "Best miss: Sakic, a 72% chance.", f"the rules: {lines}")
m["system"] = "genesis"
check("Get closer, or pass for a one-timer." in N.notes(m, 0), "the Genesis's advice")
empty = dict(m, shotList=[], goals=[], turnovers=[])
check(N.notes(empty, 0) == ["Expected goals: you 0.0, me 0.0."], "an empty game")
print(f"{failed} failed" if failed else "all passed")
sys.exit(1 if failed else 0)
