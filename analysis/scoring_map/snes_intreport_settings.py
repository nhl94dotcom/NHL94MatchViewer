"""The SNES intermission report's settings for one ROM (2026-11-28): every address romhacks/intreport94s_patch.asm
needs, found in the ROM's own bytes (snes_code_find: the retail code, or the NHL94SNES-SA1 2 MB build's, with its
addresses masked; each must be found exactly once), the low-RAM offset read from the found code (SA-1: + $6000), the
team records' bank from the team list (tools/systems/snes_layout), NewTicker3Pos from its two position records and
the 26 spaces after them. Prints the asar -D settings (the RAM block is given separately).

python snes_intreport_settings.py ROM [REF_2MB_BUILD]"""
import re
import sys
from pathlib import Path

import snes_code_find as F

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "systems"))
import snes_layout  # noqa: E402

RETAIL = {"INTTICKER": 0x9FA37A, "TICK": 0x9FA393, "TICKDONE": 0x9FA3BA, "PRINT": 0x9EC7BE, "FRAMER": 0x9D8000,
          "GOALIES": 0x9ED300, "PLAYERREC": 0x9FC732, "INTERMISSION": 0x9FA2A6}
TWO_MB = {"INTTICKER": 0x9FA3F7, "TICK": 0x9FA410, "TICKDONE": 0x9FA437, "PRINT": 0x9EC828, "FRAMER": 0x9D8000,
          "GOALIES": 0x9ED385, "PLAYERREC": 0x9FC856, "INTERMISSION": 0x9FA323}


def rom_bytes(path):
    b = Path(path).read_bytes()
    return b[512:] if len(b) % 0x8000 == 512 else b


def settings(rom, ref_retail, ref_2mb=None):
    out = {}
    for k, a in RETAIL.items():
        got = None
        for n in (16, 12, 8):                     # the longest pattern first, from either reference
            for ref, ra in ((ref_retail, a), (ref_2mb, TWO_MB.get(k))):
                if ref is None:
                    continue
                h = F.find(ref, ra, rom, n)
                if len(h) == 1:
                    got = h[0]
                    break
            if got is not None:
                break
        if got is None:
            raise SystemExit(f"{k} not found once")
        out[k] = got
    tick = F.fo(out["TICK"])
    if rom[tick] != 0xAD or rom[tick + 3] != 0xF0:
        raise SystemExit("IntermissionTick does not start lda.w demoflag / beq")
    done = tick + 5 + (rom[tick + 4] - 0x100 if rom[tick + 4] & 0x80 else rom[tick + 4])
    if F.fo(out["TICKDONE"]) != done:             # IntermissionTick's beq goes to IntermissionTick_done
        raise SystemExit("IntermissionTick_done is not where IntermissionTick's beq goes")
    demo = int.from_bytes(rom[tick + 1:tick + 3], "little")
    out["LOW"] = demo - 0x0D2F
    k = out["INTTICKER"]
    jsl = bytes([0x22, k & 0xFF, (k >> 8) & 0xFF, k >> 16])
    i = F.fo(out["INTERMISSION"])
    site = rom.find(jsl, i, i + 0x100)
    if site < 0 or rom.find(jsl, site + 1, i + 0x100) >= 0:
        raise SystemExit("Intermission's jsl Intermission_ticker not found once")
    out["HOOKA"] = F.ad(site)
    out["HOOKB"] = out["TICK"]
    # tickerstart: IntermissionTick's lda.l after the jsl NewTicker2_next (retail $7E35DC)
    ops = F.operands(ref_retail, RETAIL["TICK"], rom, out["TICK"], 14)
    if ops is None and ref_2mb is not None:
        ops = F.operands(ref_2mb, TWO_MB["TICK"], rom, out["TICK"], 14)
    if ops is None:
        raise SystemExit("IntermissionTick's code differs from both references: TICKSTART not read")
    longs = [v for mn, mode, v in ops if mode == "abl" and mn == "lda"]
    out["TICKSTART"] = longs[0]
    pos = re.compile(rb"\x05\x00.\x02\x17\x05\x00.\x02\x17\x1c\x00" + b" " * 26, re.S)
    hits = [m.start() for m in pos.finditer(rom)]
    if len(hits) != 1:
        raise SystemExit(f"NewTicker3Pos found {len(hits)} times")
    out["NT3POS"] = F.ad(hits[0])
    out["TEAMBANK"] = snes_layout.layout(rom).team_list >> 16
    out["SA1"] = snes_layout.is_sa1(rom)
    return out


def defines(s):
    keys = ["LOW", "TICKSTART", "HOOKA", "HOOKB", "INTTICKER", "TICKDONE", "PRINT", "FRAMER", "GOALIES", "PLAYERREC",
            "NT3POS", "TEAMBANK"]
    return [f"-D{k}=${s[k]:X}" for k in keys]


if __name__ == "__main__":
    ref = Path.home() / "NHL94_scoring_map" / "intreport" / "sa1src"
    s = settings(rom_bytes(sys.argv[1]), rom_bytes(ref / "lst" / "nhl94snes.sfc"),
                 rom_bytes(sys.argv[2]) if len(sys.argv) > 2 else rom_bytes(ref / "output" / "nhl94snes.sfc"))
    print(Path(sys.argv[1]).name, "SA-1" if s["SA1"] else "", " ".join(defines(s)))
