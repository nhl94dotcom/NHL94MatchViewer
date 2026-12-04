"""The bench hop freeze (2026-12-04, NHL '94 and '95 Genesis, the originals too): a skater hopping over the boards for a line change whose replacement is called off
before he lands. setpersonel clears newpos / newpnum ($60 / $61) to $FF and, the team's strength just gone down (a penalty), names nobody; assbench's .done then calls
setplayer with player $FF, which walks 32,767 players past the roster: an address error, the game frozen. Found in a computer game on NOSE4Web's all_new_95_retail (an overtime
penalty as two of a side changed). Here it is forced: computer games with line changes on, every second hop's replacement called off as setpersonel does.

python gen_bench_hop_check.py play ROM SEED [HOPS]     until HOPS hops (default 24) or a freeze
python gen_bench_hop_check.py patch ROM OUT            a scratch copy with the trial fix: the `jmp setplayer` goes by a stub (tst.b d3; plus: setplayer as before; minus: pnum = $FF, rts)"""
import re
import sys
import zlib

import ot_4on4_check as O4


def patch(src, dst):
    b = bytearray(open(src, "rb").read())
    m = re.findall(rb"\x16\x2b\x00\x61\x61\x00..\x4e\xf9(....)", bytes(b), re.S)
    at = re.search(rb"\x16\x2b\x00\x61\x61\x00..\x4e\xf9", bytes(b), re.S).end()
    assert len(m) == 1
    stub = len(b) - 0x100
    assert len(set(b[stub:stub + 18])) == 1, "the ROM's end isn't free"
    b[at:at + 4] = stub.to_bytes(4, "big")
    b[stub:stub + 18] = bytes.fromhex("4a036b064ef9") + m[0] + bytes.fromhex("174300664e75") + b[stub + 16:stub + 18]
    for s in ("8ab9f121", "366a73f5"):                                      # the original's own checksum test
        q = b.find(bytes.fromhex("0c80" + s))
        if q > 0:
            b[q + 6:q + 8] = b"\x4e\x71"
    open(dst, "wb").write(b)
    print(f"jmp at ${at - 2:X}, setplayer ${int.from_bytes(m[0], 'big'):X}, stub ${stub:X}")


def play(rom, seed, want=24):
    g = O4.make(rom, seed, True, 0)
    e, f, hops, off, last, same, done = g.e, 0, 0, 0, None, 0, set()
    while f < 60 * 60 * 20 and hops < want:
        for k in range(12):
            r = g.rec(k)
            if e.w(r + 0x40) == 0x64 and e.b(r + 0x62) & 0x20 and g.pos(k) >= 0 and e.w(r + 0x58) and (k, f // 200) not in done and e.b(r + 0x61) != 0xFF:
                done.add((k, f // 200))
                hops += 1
                if hops % 2 == 0:
                    e.setb(r + 0x60, 0xFF)
                    e.setb(r + 0x61, 0xFF)
                    off += 1
        if f % 60 == 0:
            g.cpu()
        e.run(1)
        f += 1
        s = [g.xy(k) for k in range(12)], g.clock(), e.w(0xBD18)
        same, last = same + 1 if s == last else 0, s
        if same > 2400:
            break
        if f % 600 == 599 and not g.run_():
            e.run(4, hold=["START"])
    print(f"{zlib.crc32(open(rom, 'rb').read()):08X} seed {seed}: {hops} hops, {off} called off, {f} frames,", f"FROZEN since frame {f - 2400}" if same > 2400 else "no freeze")


if __name__ == "__main__":
    if sys.argv[1:2] == ["patch"]:
        patch(*sys.argv[2:4])
    elif sys.argv[1:2] == ["play"]:
        play(sys.argv[2], int(sys.argv[3]), *map(int, sys.argv[4:5]))
    else:
        print(__doc__)
