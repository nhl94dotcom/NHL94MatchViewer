"""The backside floater (deke_run.py plan "best": SCORING_GENESIS_DEKES) played by bot.py's own inputs, version 102's
phase "float", in the retail ROM (2026-12-09, the user: the bot never tries floaters). The bot's skater (record 2)
starts on his forehand wing, 105 up the ice (left-hander 50 to the attacker's left moving right, right-hander 35 to
the right moving left; 1.5 across and 1.5 up a frame, facing the way he goes), Shot Power 20, Shot Accuracy 15, and the
bot is put straight into "float" (its entry test, float_ok, is for games). MOMENTS moments a hand (NHL94_DEKE_MOMENTS);
NHL94_FLOAT_DX=N moves the start N across (+ toward the middle), NHL94_FLOAT_DY=N up the ice; NHL94_FLOAT_L / _R
= "D,lag,hold" retimes a hand. Modes as
bot_deke_check.py: "park" (everyone else away) or "free" (everyone on).

python bot_floater_check.py park|free [version]"""
import os
import random
import sys

from bot import Bot, FLOAT102
from harness import Harness, rec, SHOOTER, PUCKC, SCORE_HOME
from paths import WORK

MOMENTS = int(os.environ.get("NHL94_DEKE_MOMENTS") or 16)
DX = int(os.environ.get("NHL94_FLOAT_DX") or 0)
DY = int(os.environ.get("NHL94_FLOAT_DY") or 0)
START = {"L": (-50, 1), "R": (35, -1)}                     # x, side (+1: from his left going right)
for _h in ("L", "R"):                                       # NHL94_FLOAT_L / _R = "D,lag,hold": a retimed try
    if os.environ.get("NHL94_FLOAT_" + _h):
        FLOAT102[_h].update(zip(("D", "lag", "hold"), map(int, os.environ["NHL94_FLOAT_" + _h].split(","))))


def main():
    mode = sys.argv[1]
    version = int(sys.argv[2]) if len(sys.argv) > 2 else 102
    h = Harness(rom=WORK / "nhl94_retail.bin", state=WORK / "bot_start.state", top=True)
    e = h.e
    res = {}
    for hand in (os.environ.get("NHL94_FLOAT_HANDS") or "LR"):
        x0, side = START[hand]
        g = n = shots = 0
        for p in range(MOMENTS):
            h.setup(x0 + side * DX, 105 + DY, settle=80 + (p * 7) % 15, clock=290 - p)
            e.setb(rec(SHOOTER) + 0x6C, 20)
            e.setb(rec(SHOOTER) + 0x6D, 15)
            b0, a0 = e.b(rec(SHOOTER) + 0x76), e.b(rec(SHOOTER) + 4)
            e.setb(rec(SHOOTER) + 0x76, (b0 | 1) if hand == "L" else (b0 & ~1))
            e.setb(rec(SHOOTER) + 4, (a0 & ~8) if hand == "L" else (a0 | 8))
            e.setb(rec(SHOOTER) + 0x55, 1 if side > 0 else 7)
            e.setw(rec(SHOOTER) + 0x28, round(side * 1.5 * 4096) & 0xFFFF)
            e.setw(rec(SHOOTER) + 0x2A, round(1.5 * 4096) & 0xFFFF)
            e.setl(0xD066, random.Random(p).getrandbits(32))
            bot = Bot(0, version)
            bot.phase, bot.t, bot.float_swing = "float", 0, None
            s0, shot = e.w(SCORE_HOME), None
            for f in range(260):
                if mode == "park":
                    h.park(keep_shooter=shot is None)
                hold = bot.step(e) if e.w(PUCKC) == SHOOTER or bot.phase == "float" else []
                e.run(1, hold=hold)
                if shot is None and e.w(PUCKC) != SHOOTER:
                    shot = f
                if e.w(SCORE_HOME) != s0:
                    g += 1
                    break
                if shot is not None and f > shot + 120:
                    break
            shots += shot is not None
            n += 1
        res[hand] = (g, n)
    print(mode, version, "dx", DX, "dy", DY, "goals / tries", res)


if __name__ == "__main__":
    main()
