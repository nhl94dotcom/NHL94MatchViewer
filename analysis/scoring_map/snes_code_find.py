"""Find a routine of one NHL '94 SNES build in another build by its code (2026-11-28, for the SNES intermission report
on the 32-team builds): the reference bytes decoded as 65816 instructions (opcode table from the NHL94SNES-SA1
disassembler's tools/disasm65816.py; 16-bit A and X/Y at the start, rep / sep followed), opcodes, direct-page and
immediate operands kept, absolute and long addresses (which move between builds) left free; the target searched for
that pattern. find(ref_rom, ref_address, target_rom, n) -> [target addresses]; operands(...) the target's values of
the masked fields (e.g. a RAM address the code reads), in order.

python snes_code_find.py REF_ROM ADDRESS TARGET_ROM [N_INSTRUCTIONS]"""
import re
import sys
from pathlib import Path

DIS = Path.home() / "NHL94_disasm" / "NHL94SNES-SA1" / "tools" / "disasm65816.py"
_src = DIS.read_text()
_ns = {}
exec(_src[:_src.index("rom=open(sys.argv[1]")].replace("import sys, os, collections", "import os, collections"), _ns)
M, SZ = _ns["M"], _ns["SZ"]
ADDR = {"abs", "abx", "aby", "ind", "iax", "ial", "abl", "alx"}


def fo(a):
    return ((a >> 16) & 0x7F) * 0x8000 + (a & 0x7FFF)


def ad(o):
    return 0x800000 | ((o // 0x8000) << 16) | (0x8000 + o % 0x8000)


def decode(rom, at, n, m16=True, x16=True):
    """[(offset, length, mode, mnemonic)] for n instructions from file offset at."""
    out, p = [], at
    for _ in range(n):
        mn, mode = M[rom[p]]
        size = SZ.get(mode, 0)
        if mode == "immM":
            size = 2 if m16 else 1
        elif mode == "immX":
            size = 2 if x16 else 1
        out.append((p, 1 + size, mode, mn))
        if mn == "rep":
            m16 = m16 or bool(rom[p + 1] & 0x20)
            x16 = x16 or bool(rom[p + 1] & 0x10)
        elif mn == "sep":
            m16 = m16 and not rom[p + 1] & 0x20
            x16 = x16 and not rom[p + 1] & 0x10
        p += 1 + size
    return out


def pattern(rom, at, n):
    ins = decode(rom, at, n)
    parts, fields = [], []
    for p, ln, mode, mn in ins:
        parts.append(re.escape(rom[p:p + 1]))
        if ln > 1:
            if mode in ADDR:
                parts.append(b"(" + b"." * (ln - 1) + b")")
                fields.append((mn, mode))
            else:
                parts.append(re.escape(rom[p + 1:p + ln]))
    return re.compile(b"".join(parts), re.S), fields


def find(ref, ref_address, target, n=12):
    pat, _ = pattern(ref, fo(ref_address), n)
    return [ad(m.start()) for m in pat.finditer(target)]


def operands(ref, ref_address, target, target_address, n=12):
    pat, fields = pattern(ref, fo(ref_address), n)
    m = pat.match(target, fo(target_address))
    return [(mn, mode, int.from_bytes(g, "little")) for (mn, mode), g in zip(fields, m.groups())] if m else None


if __name__ == "__main__":
    ref, a, tgt = Path(sys.argv[1]).read_bytes(), int(sys.argv[2], 16), Path(sys.argv[3]).read_bytes()
    n = int(sys.argv[4]) if len(sys.argv) > 4 else 12
    hits = find(ref, a, tgt, n)
    print([hex(h) for h in hits])
    for h in hits[:3]:
        print(hex(h), [(mn, hex(v)) for mn, _, v in operands(ref, a, tgt, h, n)])
