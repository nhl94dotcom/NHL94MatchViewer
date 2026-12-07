"""NOSE4Web's fix for "Late checks start fights" with an injured player (2026-12-07, commit 4ab640f): setInjuryType sets
pflags2 bit 2 (pf2unav) on the injured player; the late check code skipped players with pflags2 bit 0 or 4
(moveq #$11) but not bit 2, so a late check on a player lying injured could start a fight. The fix makes both
moveq #$15 (it also skips players going to the bench or to and from the box).

Injury-prone scratch copies (gen_injury_check.patched: every fall of a puck carrier is a period injury) of a build
and its base are played with gen_late_fight_check's late checks after each whistle, the ledger of
gen_instigator_pims_check kept, and per stoppage which players are pf2unav (injured, or on their way off):
  victim   pad 1 (home) skates at an injured visitor (pflags2 bit 2) and checks him; none injured: no checks
  checker  pad 1 is given an injured home skater (if any) and checks the nearest visitor
Pad 1's idle skater (home) and pad 2's (visitors, never pressed) stand still in play, so both teams' carriers get hurt.
  idle     nobody checks (with --force14-always: the GLHL patch's own checkfight at stoppages)
Every fight records each fighter's pflags2 at its start (bit 2: unavailable).

python gen_injured_fight_check.py ROM OUT.json FRAMES SEED MODE [--inj] [gen_late_fight_check's flags]
    (--inj: play the injury-prone copy of ROM, made beside OUT)"""
import json
import sys
from pathlib import Path

import lowload
import gen_injury_check
from gen_instigator_pims_check import Ledger
from gen_late_fight_check import C1P, CONT2

UNAV = 0x04


class InjRun(Ledger):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.e.setw(CONT2, 2)          # pad 2 on the visitors, idle: a visitor stands still to be hurt too

    def unav(self, k):
        return bool(self.e.b(self.rec(k) + 0x63) & UNAV)

    def pick_targets(self, cur):
        cur["unav"] = [dict(slot=k, key=self.key(k), pos=self.pos(k), pflags2=self.e.b(self.rec(k) + 0x63),
                            anim=f"{self.e.w(self.rec(k) + 0x58):04X}") for k in range(12) if self.unav(k)]
        if self.mode == "victim":
            p1 = self.give(1)
            cur["pads"] = [p1, None]
            t = next((k for k in range(6, 12) if self.unav(k) and 1 <= self.pos(k) <= 5), None)
            cur["t1"] = self.key(t) if t is not None else None
            cur["t1_unav"] = t is not None
        elif self.mode == "checker":
            inj = next((k for k in range(6) if self.unav(k) and 1 <= self.pos(k) <= 5), None)
            if inj is not None:
                e, old = self.e, self.pad_rec(1)
                if old is not None and old != inj:
                    e.setb(self.rec(old) + 0x62, e.b(self.rec(old) + 0x62) & ~8)
                e.setb(self.rec(inj) + 0x62, e.b(self.rec(inj) + 0x62) | 8)
                e.setw(C1P, inj)
                t = self.nearest_visitor(inj)
                cur["t1"] = self.key(t) if t is not None else None
            else:
                cur["t1"] = None
            cur["p1_unav"] = inj is not None
            cur["pads"] = [self.pad_rec(1), None]
        else:
            super().pick_targets(cur)

    def give(self, pad, avoid=()):
        k = self.pad_rec(pad)
        if self.mode == "checker" and k is not None and k < 6 and self.unav(k) and 1 <= self.pos(k) <= 5:
            return k                                 # keep the injured skater given at the whistle
        return super().give(pad, avoid)


def main():
    rom, out, FR, seed, mode = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
    flags = set(sys.argv[6:])
    opt = next((int(x.split("=", 1)[1], 16) for x in flags if x.startswith("--optfight=")), 0xF080)
    lowload.gentle()
    out.parent.mkdir(parents=True, exist_ok=True)
    if "--inj" in flags:
        rom = gen_injury_check.patched(rom, out.parent, False)
    r = InjRun(rom, seed, mode if mode != "idle" else "idle", "--lines" in flags, "--ends" in flags, "--force14" in flags,
               optfight=opt, force_always="--force14-always" in flags)
    res = r.go(FR)
    res.update(rom=Path(rom).name, seed=seed, mode=mode, flags=sorted(flags), ledger=r.events,
               final_pim=r.last["pim"], final_penmin=r.last["penmin"], final_counts=r.last["counts"])
    out.write_text(json.dumps(res, indent=0))


if __name__ == "__main__":
    main()
