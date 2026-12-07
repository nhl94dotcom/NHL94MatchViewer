"""NOSE4Web's fight limit line (dd1b331, 2026-12-07): the fight limit's PenSum entry ($14 with NOSE4Web's record:
10 minutes, "Game Misconduct") as the Penalty Summary shows it. gen_instigator_pims_check's ledger run (late checks start
fights) is played until a $14 entry has been in the log for `after` frames and play is running again; then the pause
menu's Penalty Summary is opened and paged to its end, a picture at each step (OUT/page_NN.png), with the log's entries.

python gen_misconduct_screen.py ROM OUT SEED [MODE] [after] [--optfight=DF00]"""
import json
import sys
from pathlib import Path

import lowload
from gen_instigator_pims_check import Ledger
from gen_injury_names_check import pic, cpu, run_, pens
from gen_late_fight_check import PEN_NAMES


class Stop(Exception):
    pass


class Screen(Ledger):
    after, seen, stopped = 300, None, False

    def watch(self):
        super().watch()
        e = self.e
        if self.seen is None and self.events and any(p["code"] == 0x14 for p in self.events[-1].get("pens", [])):
            self.seen = self.frame                    # a new $14 entry seen by the ledger (not left-over bytes before play)
        if self.seen is not None and self.frame - self.seen > self.after and run_(e) and not self.stopped:
            self.stopped = True
            raise Stop


def main():
    rom, out, seed = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3])
    mode = sys.argv[4] if len(sys.argv) > 4 and not sys.argv[4].startswith("--") else "both"
    after = int(sys.argv[5]) if len(sys.argv) > 5 and not sys.argv[5].startswith("--") else 300
    opt = next((int(x.split("=", 1)[1], 16) for x in sys.argv if x.startswith("--optfight=")), 0xF080)
    lowload.gentle()
    out.mkdir(parents=True, exist_ok=True)
    r = Screen(rom, seed, mode, False, False, False, optfight=opt)
    r.after = after
    try:
        r.go(400000)
        print("no Game Misconduct entry in", r.frame, "frames"); return
    except Stop:
        pass
    e = r.e
    from PIL import Image
    cpu(e)
    log = [dict(time=t, mmss=f"{(t // 60)}:{t % 60:02d}", code=f"{c:02X}", name=PEN_NAMES.get(c & 0x7F, hex(c & 0x7F)), team=c >> 7, idx=i) for t, c, i in pens(e)]
    e.run(6, hold=["START"]); e.run(90)
    Image.fromarray(pic(e)).save(out / "menu.png")
    for _ in range(7):
        e.run(4, hold=["DOWN"]); e.run(20)
    e.run(4, hold=["C"]); e.run(90)
    for k in range(len(log) + 6):
        Image.fromarray(pic(e)).save(out / f"page_{k:02d}.png")
        e.run(4, hold=["DOWN"]); e.run(14)
    stats = {t: dict(penalties=e.w((0xC6CE, 0xCA32)[t] + 6), pim=e.w((0xC6CE, 0xCA32)[t] + 8)) for t in (0, 1)}
    (out / "log.json").write_text(json.dumps(dict(rom=Path(rom).name, seed=seed, mode=mode, frame=r.frame, period=e.w(0xC466) + 1,
                                                  clock=e.w(0xC468), log=log, stats=stats, ledger=r.events), indent=0))
    print(json.dumps(log), stats)


if __name__ == "__main__":
    main()
