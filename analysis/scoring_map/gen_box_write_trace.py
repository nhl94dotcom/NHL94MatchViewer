"""A scratch copy of a Genesis NHL '94 build (retail layout: GLHL and NOSE4Web's builds of it) whose box-word writes and
lineup requests are logged, for gen_fight_options_check.py limit with NHL94_PCRING=1 (2026-12-06, the fight limit v4).

Sites 1-7: every move.w #$FFFE / #$FFFF,$66(An,Xn) (tmpdst): $007808, $00C834, $0130DA, $015986 SetupPenaltyShot,
$015A02 forcepldata, $015A7C ResetBench, $015AEE setplayer: replaced by jsr to a stub at $2F0000 (unused ROM) that
logs site, team struct, roster offset, sort object a3, frame counter ($FFB03E), d4, a2, a0, then does the instruction.
Sites 8, 9: setpersonel's newpnum writes ($0157D8, $015820: move.b d5,$61(An) + clr.b 0(a4,d4.w)), logged with the
player's box word at that moment. The log is a ring of 64 16-byte entries at $FFE100, its offset at $FFE000 (free RAM
on these builds). The addresses are asserted: another build needs them found again.

python gen_box_write_trace.py BUILD OUT_ROM"""
import sys, struct, zlib
src, dst = sys.argv[1], sys.argv[2]
b = bytearray(open(src, 'rb').read())
SITES = [0x007808, 0x00C834, 0x0130DA, 0x015986, 0x015A02, 0x015A7C, 0x015AEE]
STUB = 0x2F0000
assert all(x == 0xFF for x in b[STUB:STUB + 0x40 * len(SITES)])
for k, a in enumerate(SITES, 1):
    op = bytes(b[a:a + 6])
    assert op[1] == 0xBC and op[4] & 0x0F == 0 and op[5] == 0x66, (hex(a), op.hex())
    an, xn = (op[0] >> 1) & 7, (op[4] >> 4) & 7
    s = STUB + 0x40 * (k - 1)
    code = bytes.fromhex('2F0E' '4DF900FFE100' 'DCF900FFE000') + struct.pack('>HH', 0x3CFC, k)
    code += struct.pack('>H', 0x3CC8 | an) + struct.pack('>H', 0x3CC0 | xn) + bytes.fromhex('3CCB' '3CF900FFB03E')
    code += bytes.fromhex('3CC4' '3CCA' '3CC8')      # d4, a2, a0
    code += bytes.fromhex('067900100' '0FFE000'.replace(' ', '')) if False else bytes.fromhex('0679001000FFE000')
    code += bytes.fromhex('027903F000FFE000' '2C5F') + op + bytes.fromhex('4E75')
    assert len(code) <= 0x40
    b[s:s + len(code)] = code
    b[a:a + 6] = struct.pack('>HI', 0x4EB9, s)
    print(f'site {k} ${a:06X} {op.hex().upper()} -> jsr ${s:06X}')
open(dst, 'wb').write(b)
print('crc %08X' % zlib.crc32(b))

# setpersonel's newpnum writes (move.b d5,$61(An) + clr.b 0(a4,d4.w)): site, a2, d5 (player - 1), the sort object,
# frame, his box word at that moment, d4. Replaced by jsr + nop; the stub does both instructions.
b = bytearray(open(dst, 'rb').read())
for k, a in ((8, 0x0157D8), (9, 0x015820)):
    op = bytes(b[a:a + 8])
    assert op[2:] == bytes.fromhex('006142344000') and op[0] in (0x17, 0x11), op.hex()
    an = (op[0] >> 1) & 7
    s = STUB + 0x400 + 0x80 * (k - 8)
    code = bytes.fromhex('2F0E' '4DF900FFE100' 'DCF900FFE000') + struct.pack('>HH', 0x3CFC, k)
    code += bytes.fromhex('3CCA' '3CC5') + struct.pack('>H', 0x3CC8 | an) + bytes.fromhex('3CF900FFB03E')
    code += bytes.fromhex('2F00' '3005' 'D040' '3CF20066' '201F')      # his box word: $66(a2,d5*2)
    code += bytes.fromhex('3CC4' '3CFC0000')
    code += bytes.fromhex('0679001000FFE000' '027903F000FFE000' '2C5F') + op + bytes.fromhex('4E75')
    assert len(code) <= 0x80 and all(x == 0xFF for x in b[s:s + 0x80])
    b[s:s + len(code)] = code
    b[a:a + 8] = struct.pack('>HIH', 0x4EB9, s, 0x4E71)
    print(f'site {k} ${a:06X} {op.hex().upper()} -> jsr ${s:06X}')
open(dst, 'wb').write(b)
print('crc %08X' % zlib.crc32(b))
