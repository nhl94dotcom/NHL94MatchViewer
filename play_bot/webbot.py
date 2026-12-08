"""The scripted bot (analysis/scoring_map/bot.py) in the web page (play_bot/index.html), run by Pyodide.

The page copies the game's object records ($FFB000-$FFB8FF, as bot_live.py reads them) out of the emulator's memory
each new frame and calls step(); the bot's buttons come back as a space-separated string. Genesis Plus GX keeps work
RAM in 16-bit words, little-endian on the host: a word at address A is at offset A, a byte at A XOR 1."""
import struct

from bot import Bot, DEFAULT_VERSION

BLOCK = (0xB000, 0x900)


class Live:
    """bot.py's view of the game (b / w / sw at Genesis addresses), over one frame's copy of the block."""

    def __init__(self):
        self.block = bytes(BLOCK[1])
        self.score = {}                         # the score words (0xC6DA Home, 0xCA3E Away), from the page

    def _off(self, a):
        o = a - BLOCK[0]
        if not 0 <= o < BLOCK[1] - 1:
            raise KeyError(f"${a:04X} is outside the block the page reads")
        return o

    def b(self, a):
        return self.block[self._off(a) ^ 1]

    def w(self, a):
        if a in self.score:
            return self.score[a]
        return struct.unpack_from("<H", self.block, self._off(a))[0]

    def sw(self, a):
        return struct.unpack_from("<h", self.block, self._off(a))[0]


live = Live()
bot = None
playing = (None, None)          # (team, version) the bot was made for


def step(block, team, version, home_goals=None, away_goals=None):
    """One frame: block (the page's Uint8Array), the bot's team (0 Home, 1 Away), the version, the score; the buttons
    to hold."""
    global bot, playing
    live.block = bytes(block.to_py()) if hasattr(block, "to_py") else bytes(block)
    live.score = {} if home_goals is None else {0xC6DA: int(home_goals), 0xCA3E: int(away_goals)}
    if bot is None or playing != (team, version):
        bot, playing = Bot(team, version), (team, version)
    return " ".join(bot.step(live))


def reset():
    """A new game (or the page's version changed): the next step makes a fresh bot."""
    global bot
    bot = None
