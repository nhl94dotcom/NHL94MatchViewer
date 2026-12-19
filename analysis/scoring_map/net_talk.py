"""What the online bot says in netplay chat (2026-12-19, the user: the bot greets the player, answers its chat commands
and says a few things about the game when it is over). bot_net.py sends it through the NETPLAY_SAY command of a
RetroArch with retroarch_netplay_say.patch; an unpatched one ignores it. The player needs nothing.

A chat line fades over 15 s (real), five show at once, and a 4:3 window cuts a line off after about 39 characters behind
"Bot: " (LIMIT). So: short lines, GAP s apart, never more than SHOWN within FADE s, answers before notes."""
import time

LIMIT = 39
GAP, FADE, SHOWN = 1.0, 15.0, 5


class Talk:
    def __init__(self, cmd, clock=time.monotonic):
        self.cmd, self.clock = cmd, clock
        self.queue, self.times, self.echo, self.hold = [], [], [], 0.0

    def say(self, *lines, first=False, wait=0.0):
        """Queue lines; first: before what is waiting (an answer). wait: seconds before the next line goes."""
        lines = [(line[:LIMIT], first) for line in lines]
        at = next((i for i, (_, answer) in enumerate(self.queue) if not answer), len(self.queue)) if first else len(self.queue)
        self.queue[at:at] = lines
        if wait:
            self.hold = max(self.hold, self.clock() + wait)

    def clear(self):
        self.queue, self.hold = [], 0.0

    def step(self, listening):
        """Send the next line if it is time and somebody is there to read it."""
        now = self.clock()
        if not self.queue or not listening or now < self.hold:
            return None
        self.times = [t for t in self.times if now - t < FADE]
        if self.times and now - self.times[-1] < GAP or len(self.times) >= SHOWN and not self.queue[0][1]:
            return None
        line, _ = self.queue.pop(0)
        self.times.append(now)
        self.echo = (self.echo + [line])[-20:]
        self.cmd.send("NETPLAY_SAY " + line)
        return line

    def own(self, message):
        """Whether a log message (without "[INFO] [Netplay] ") is one of the bot's own lines: nothing to act on, whatever
        it looks like. Each is logged once."""
        for line in self.echo:
            if message.endswith(": " + line):
                self.echo.remove(line)
                return True
        return False


def greeting(name, level, practice, roms):
    hi = f"Hi, {name}! Difficulty: {level} of 100."
    return [hi if len(hi) <= LIMIT else f"Hi! Difficulty: {level} of 100.",
            "Type help in this chat for commands.",
            *(["Practice: hold A to save a moment,", "then tap A to go back to it."] if practice else [])]


def help_lines(practice, roms):
    other = min(roms, key=len) if roms else None
    return ["0 to 100: my difficulty. Example: 60",
            *([f"A ROM's name: switch. Example: {other}"] if other else []),
            *(["Hold A: save a moment. Tap A: go back."] if practice else []),
            "xg: expected goals so far.",
            "notes: your last game's notes again."]


def switching(name):
    return [f"Switching to {name}.", "Open that ROM, then connect again."]


def unknown(text):
    """The answer to a line that looks like a try at a command, or None: people may just be chatting."""
    w = text.strip().lower().lstrip("!/").split()
    if len(w) == 1 and w[0].isascii() and w[0].isdigit() and int(w[0]) > 100:
        return "My difficulty goes from 0 to 100."
    return None


NO_GAME, ADDING, STILL, TOO_SOON = ("No game yet: ask once we're playing.", "One moment: adding up the shots.", "Still adding up the shots.",
                                    "I can't tell yet. Try again soon.")
AGAIN, NO_NOTES = "Type notes to see these again.", "No notes yet: play a whole game first."


def wants_notes(text):
    return text.strip().lower().lstrip("!/") == "notes"


def wants_xg(text):
    return " ".join(text.lower().lstrip("!/ ").rstrip("?. ").split()) in ("xg", "expected goals")


def wants_help(text):
    return text.strip().lower().lstrip("!/") in ("help", "?", "commands")
