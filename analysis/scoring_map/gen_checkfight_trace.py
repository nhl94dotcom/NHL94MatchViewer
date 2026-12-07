"""GLHL's checkfight at an injury's stoppage, traced (2026-12-07, for NOSE4Web; the GLHL build's fighting is chaos's
fight tool, its clock test at $200238 two NOPs).

checkcx ($13B16, for opposing players in contact) calls $20012A: checkint, checkcheck, then `jsr $2001DE` (checkfight)
at $200136. In a scratch copy (an injury-prone one: gen_injury_check.patched, every carrier's fall a period injury)
that jsr goes to a stub at $1F0000 which logs, for every call, the frame ($B03E), both records (a3, a2), every value
checkfight's tests read: impact +$32, pflags +$62 (bit 5 pfalock), pflags2 +$63 (bit 4 pf2pen), +$34 (0: a goalie),
gmode $C2EA (bit 4), the puck's pflags2 $B7AD (bit 0: a fight on), gsp $C466, the puck's assignment byte
($38(puck, $36(puck)): $1B puckfaceoff), the Fighting choice $DF00's low byte; then calls checkfight and logs a3's
pflags2 after it (bit 0: a fight started). The log is a ring of 128 32-byte entries at $FFE020 (count word $FFE000,
the entry's pointer $FFE004): $FFE000-$FFF79F is never written by this build in a whole game (gen_ram_use_check.py).
Python takes each call's first failing test in checkfight's order (a3 before a2, as the code).

Played as gen_injured_fight_check's idle mode with --force14-always (every fight rating 14 through stoppages, the pads
never pressed, pad 1 home and pad 2 visitors idle in play so both teams get hurt). Per stoppage: the injured players
(an injury animation, $1AF4 / $145C, at any frame of it) frame by frame (their pflags lock bit, animation, pflags2,
position, roster index, x and y to 16) until the drop, and every checkfight call with its exit.

On a build with NOSE4Web's injuredFightFix (a jsr at $200232: with the clock stopped, either player pf2unav ends
checkfight) that test is taken in its place, after the +$34 tests.

--unlock: at a stoppage an injured player's lock (pflags bit 5) is cleared every frame while he keeps pf2unav: his
lock "ending early", so checkfight's own pfalock test can't stop a call with him and injuredFightFix's test is reached.
MODE victim: pad 1 skates at an injured visitor and checks him (gen_injured_fight_check), with the fight ratings 14.

--contact: from 60 frames into a stoppage, every frame while an injured player (pf2unav, his own record) is on the ice,
the nearest opposing skater (not fighting, penalized or unavailable) is put 6 units beside him, both locks cleared and
both impacts $100 (a late hit's): the case injuredFightFix is for, with every other test of checkfight passed.

python gen_checkfight_trace.py ROM OUT.json FRAMES SEED [idle|victim] [--unlock] [--contact]"""
import json
import struct
import sys
import zlib
from collections import Counter
from pathlib import Path

import gen_injury_check
import lowload
from gen_injured_fight_check import InjRun

SITE, TARGET, STUB = 0x200136, 0x2001DE, 0x1F0000
LOG, CNT, PTR, N, SZ = 0xFFE020, 0xFFE000, 0xFFE004, 128, 32
INJ = {0x1AF4, 0x145C}
GMODE = 0xC2EA
INJ_TEST = False      # set in main: the ROM has NOSE4Web's injuredFightFix (a jsr at $200232, 2026-12-07)


def stub():
    c = bytes.fromhex(
        "48E7C0C0"          # movem.l d0-d1/a0-a1,-(sp)
        "43F8E000"          # lea ($E000).w,a1
        "3011"              # move.w (a1),d0
        "5251"              # addq.w #1,(a1)
        "0240007F"          # andi.w #$7F,d0
        "EB48"              # lsl.w #5,d0
        "43F10020"          # lea $20(a1,d0.w),a1
        "32F8B03E"          # move.w ($B03E).w,(a1)+       0 frame
        "32CB" "32CA"       # move.w a3 / a2,(a1)+         2, 4
        "32EB0032" "32EA0032"   # impacts                  6, 8
        "12EB0062" "12EA0062"   # pflags                   10, 11
        "12EB0063" "12EA0063"   # pflags2                  12, 13
        "32EB0034" "32EA0034"   # +$34                     14, 16
        "12F8C2EA"          # gmode                        18
        "12F8B7AD"          # the puck's pflags2           19
        "32F8C466"          # gsp                          20
        "41F8B74A"          # lea ($B74A).w,a0 (the puck)
        "32280036"          # move.w $36(a0),d1
        "12F01038"          # move.b $38(a0,d1.w),(a1)+    22 the puck's assignment
        "12F8DF01"          # Fighting's low byte          23
        "21C9E004"          # move.l a1,($E004).w
        "4CDF0303"          # movem.l (sp)+,d0-d1/a0-a1
        "4EB9" + f"{TARGET:08X}" +   # jsr checkfight
        "48E78080"          # movem.l d0/a0,-(sp)
        "2078E004"          # movea.l ($E004).w,a0
        "10EB0063"          # move.b $63(a3),(a0)+         24 a3's pflags2 after
        "10BC00A5"          # move.b #$A5,(a0)             25 a mark
        "4CDF0101"          # movem.l (sp)+,d0/a0
        "4E75")             # rts
    return c


def trace_rom(rom, outdir):
    Path(outdir).mkdir(parents=True, exist_ok=True)
    p = Path(gen_injury_check.patched(rom, Path(outdir), False))
    b = bytearray(p.read_bytes())
    assert b[SITE:SITE + 6] == bytes.fromhex("4EB9") + struct.pack(">I", TARGET), b[SITE:SITE + 6].hex()
    c = stub()
    assert all(x == 0xFF for x in b[STUB:STUB + 0x100]) and len(c) < 0x100
    b[STUB:STUB + len(c)] = c
    b[SITE:SITE + 6] = bytes.fromhex("4EB9") + struct.pack(">I", STUB)
    q = p.with_name(p.stem + "_cftrace.bin")
    q.write_bytes(b)
    return str(q), f"{zlib.crc32(b):08X}"


def s16(v):
    return v - 0x10000 if v & 0x8000 else v


def exit_of(x):
    """checkfight's first failing test for a logged call, in the code's order."""
    if x["fight_opt"] == 0:
        return "Fighting off"
    for side in ("a3", "a2"):
        if x[side]["impact"] < 10:
            return f"impact under 10 ({side})"
    for side in ("a3", "a2"):
        if x[side]["pflags"] & 0x20:
            return f"pfalock ({side})"
    for side in ("a3", "a2"):
        if x[side]["pflags2"] & 0x10:
            return f"pf2pen ({side})"
    for side in ("a3", "a2"):
        if x[side]["w34"] == 0:
            return f"+$34 zero ({side})"
    if INJ_TEST and x["gmode"] & 1 and (x["a3"]["pflags2"] & 4 or x["a2"]["pflags2"] & 4):
        return "FIGHT past injuredFightFix" if x["after"] & 1 and not x["a3"]["pflags2"] & 1 else "injured (injuredFightFix)"
    if x["gmode"] & 0x10:
        return "gmode bit 4"
    if x["puck_pf2"] & 1:
        return "the puck's fight flag"
    if x["gsp"] > 2:
        return "gsp > 2"
    if x["puck_ass"] == 0x1B:
        return "puckfaceoff"
    return "FIGHT" if x["after"] & 1 else "ratings (ChkFightValue: no fight)"


class Trace(InjRun):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.cnt = self.e.w(CNT)
        self.calls, self.overflow, self.inj_track, self.cur_stop = [], 0, {}, None
        self.stopn = 0

    def slot_of(self, addr):
        k = (addr - (0xB04A & 0xFFFF)) // 0x80
        return k if 0 <= k < 16 else None

    def watch(self):
        super().watch()
        e = self.e
        if getattr(self, "contact", False) and e.b(GMODE) & 1 and self.cur_stop is not None                 and self.frame - self.cur_stop["f"] >= 60:
            for k in list(self.cur_stop["track"]):    # --contact: a late hit on the injured player, his lock ended
                r = self.rec(k)
                if not e.b(r + 0x63) & 4 or self.pos(k) == 0:
                    continue                          # gone (a substitute has his record) or a goalie
                opp = [j for j in (range(6, 12) if k < 6 else range(6)) if 1 <= self.pos(j) <= 5
                       and not e.b(self.rec(j) + 0x63) & 0x15]
                if not opp:
                    continue
                j = min(opp, key=lambda j: (s16(e.w(self.rec(j))) - s16(e.w(r))) ** 2 + (s16(e.w(self.rec(j) + 0x14)) - s16(e.w(r + 0x14))) ** 2)
                o = self.rec(j)
                e.setw(o, (e.w(r) + 6) & 0xFFFF)          # beside him
                e.setw(o + 0x14, e.w(r + 0x14))
                for q in (r, o):
                    e.setb(q + 0x62, e.b(q + 0x62) & ~0x20)
                    e.setw(q + 0x32, 0x100)
                self.forced = getattr(self, "forced", 0) + 1
        if getattr(self, "unlock", False) and e.b(GMODE) & 1:
            for k in range(12):                       # --unlock: an injured player (pf2unav, in an injury animation or
                r = self.rec(k)                       # once in one this stoppage) is never locked: his lock "ends early"
                if e.b(r + 0x63) & 4 and (e.w(r + 0x58) in INJ or (self.cur_stop and k in self.cur_stop["track"])):
                    e.setb(r + 0x62, e.b(r + 0x62) & ~0x20)
        c = e.w(CNT)
        new = (c - self.cnt) & 0xFFFF
        if new > N:
            self.overflow += new - N
        for i in range(max(0, new - N), new):
            a = LOG + ((self.cnt + i) & (N - 1)) * SZ
            r = bytes(e.b(a + j) for j in range(SZ))       # e.b: work RAM is held as little-endian words
            x = dict(frame=struct.unpack(">H", r[0:2])[0], gmode=r[18], puck_pf2=r[19], gsp=s16(struct.unpack(">H", r[20:22])[0]),
                     puck_ass=r[22], fight_opt=r[23], after=r[24], mark=r[25], stop=self.stopn if self.cur_stop else None)
            for side, off, io, po, wo in (("a3", 2, 6, 10, 14), ("a2", 4, 8, 11, 16)):
                k = self.slot_of(struct.unpack(">H", r[off:off + 2])[0])
                x[side] = dict(slot=k, impact=s16(struct.unpack(">H", r[io:io + 2])[0]), pflags=r[po], pflags2=r[po + 2],
                               w34=s16(struct.unpack(">H", r[wo:wo + 2])[0]),
                               anim=e.w(self.rec(k) + 0x58) if k is not None and k < 12 else None)
            x["exit"] = exit_of(x)
            self.calls.append(x)
        self.cnt = c
        # stoppages and the injured players, frame by frame
        st = e.b(GMODE) & 1
        if st and self.cur_stop is None:
            self.stopn += 1
            self.cur_stop = dict(n=self.stopn, f=self.frame, period=e.w(0xC466) + 1, clock=e.w(0xC468), track={})
        if self.cur_stop is not None:
            for k in range(12):
                anim = e.w(self.rec(k) + 0x58)
                tr = self.cur_stop["track"]
                if anim in INJ or k in tr:
                    row = (e.b(self.rec(k) + 0x62) & 0x20, anim, e.b(self.rec(k) + 0x63), self.pos(k), e.b(self.rec(k) + 0x66),
                           e.w(self.rec(k) + 0x14) // 16 * 16, e.w(self.rec(k) + 0x1C) // 16 * 16)
                    t = tr.setdefault(k, [])
                    if not t or t[-1][1:] != list(row):
                        t.append([self.frame - self.cur_stop["f"], *row])
            if not st:
                self.cur_stop["drop"] = self.frame - self.cur_stop["f"]
                if self.cur_stop["track"]:
                    self.inj_track[self.cur_stop["n"]] = self.cur_stop
                self.cur_stop = None


def main():
    rom, out, FR, seed = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    mode = next((x for x in sys.argv[5:] if not x.startswith("--")), "idle")
    lowload.gentle()
    global INJ_TEST
    INJ_TEST = Path(rom).read_bytes()[0x200232:0x200234] == bytes.fromhex("4EB9")
    out.parent.mkdir(parents=True, exist_ok=True)
    trom, crc = trace_rom(rom, out.parent / out.stem)     # its own folder: runs side by side write their own copies
    r = Trace(trom, seed, mode, False, False, False, optfight=0xDF00, force_always=True)
    r.unlock = "--unlock" in sys.argv
    r.contact = "--contact" in sys.argv
    res = r.go(FR)
    injured_stops = set(r.inj_track)
    by = Counter()
    for x in r.calls:
        if x["stop"] is None:
            continue
        inj = x["stop"] in injured_stops
        with_inj = inj and any(x[s]["slot"] in r.inj_track[x["stop"]]["track"] for s in ("a3", "a2"))
        by[("injury stoppage" if inj else "other stoppage", "with the injured player" if with_inj else "others", x["exit"])] += 1
    summary = dict(rom=Path(rom).name, injured_fight_fix=INJ_TEST, mode=mode, unlock=r.unlock, contact=r.contact, forced_frames=getattr(r, 'forced', 0), trace_rom=Path(trom).name, trace_crc=crc, seed=seed, frames=r.frame, overflow=r.overflow,
                   stoppages=r.stopn, injury_stoppages=len(injured_stops), calls=len(r.calls),
                   exits=[[*k, v] for k, v in sorted(by.items())])
    out.write_text(json.dumps(dict(summary=summary, injured=r.inj_track,
                                   calls=[x for x in r.calls if x["stop"] in injured_stops],
                                   stops=res["stops"]), indent=0))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
