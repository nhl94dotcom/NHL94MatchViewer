"""Who sends a fighter's running box word to the bench at a period's end (NOSE4Web's fightMisconduct, NHL 94 Genesis,
2026-12-09): a scratch copy of a build with every move.w #$FFFE / #$FFFF,$66(An,Xn) (tmpdst) site that
gen_box_write_trace.py knows replaced by a jsr to a stub in unused ROM ($2F0000) that logs the site, An, Xn, the frame
counter ($FFB03E) and 12 longs of the stack (the stub's own return address first, then the callers' frames: return
addresses among saved registers), then does the instruction. Ring of 16 64-byte entries at $FFE100, its offset at
$FFE000 (free on these builds).

play: computer games (gen_gloves_misconduct_check's harness: fight rating 14, 20-minute periods) until a box word
holding more than 5:00 (a misconduct) turns negative before reaching 0; then prints that frame's ring entries, the
marks $FFF7B0-$FFF7EF and the period and clock. Any word that goes negative with no ring entry on that frame is
reported too (a writer the sites don't cover).

python gen_box_clear_trace.py build BUILD OUT_ROM
python gen_box_clear_trace.py play TRACE_ROM OUT SEED"""
import json
import struct
import sys
import zlib
from pathlib import Path

SITES = [0x007808, 0x00C834, 0x0130DA, 0x015986, 0x015A02, 0x015A7C, 0x015AEE]
STUB, SLOT, RING, OFS, ENTRY, NENT = 0x2F0000, 0x80, 0xE100, 0xE000, 0x40, 16
NSTACK = 12
AFTER = 30000          # frames followed after the first misconduct word turns negative


def build(src, dst):
    b = bytearray(open(src, "rb").read())
    assert all(x == 0xFF for x in b[STUB:STUB + SLOT * len(SITES)])
    for k, a in enumerate(SITES, 1):
        op = bytes(b[a:a + 6])
        assert op[1] == 0xBC and op[4] & 0x0F == 0 and op[5] == 0x66, (hex(a), op.hex())
        an, xn = (op[0] >> 1) & 7, (op[4] >> 4) & 7
        assert an != 6 and not (op[4] & 0x80 and xn == 6), "the stub uses a6"
        s = STUB + SLOT * (k - 1)
        code = bytes.fromhex("2F0E" "4DF900FFE100" "DCF900FFE000") + struct.pack(">HH", 0x3CFC, k)
        code += struct.pack(">H", 0x3CC8 | an) + struct.pack(">H", (0x3CC8 if op[4] & 0x80 else 0x3CC0) | xn)
        code += bytes.fromhex("3CF900FFB03E")
        code += bytes.fromhex("3CFC0000")                       # pad to 12 bytes of header
        for j in range(NSTACK):                                 # move.l 4+4j(sp),(a6)+
            code += struct.pack(">HH", 0x2CEF, 4 + 4 * j)
        code += struct.pack(">HHI", 0x0679, ENTRY, 0xFFE000) + struct.pack(">HHI", 0x0279, ENTRY * (NENT - 1), 0xFFE000)
        code += bytes.fromhex("2C5F") + op + bytes.fromhex("4E75")
        assert len(code) <= SLOT and 12 + 4 * NSTACK <= ENTRY
        b[s:s + len(code)] = code
        b[a:a + 6] = struct.pack(">HI", 0x4EB9, s)
        print(f"site {k} ${a:06X} {op.hex().upper()} -> jsr ${s:06X}")
    open(dst, "wb").write(b)
    print("crc %08X" % zlib.crc32(b))


def ring(e, frames):
    out = []
    for i in range(NENT):
        p = RING + ENTRY * i
        site, an, xn, fr = e.w(p), e.w(p + 2), e.w(p + 4), e.w(p + 6)
        if site and fr in frames:
            out.append(dict(site=site, at=f"${SITES[site - 1]:06X}", an=f"{an:04X}", xn=f"{xn:04X}", frame=fr,
                            stack=[f"{e.l(p + 12 + 4 * j):08X}" for j in range(NSTACK)]))
    return out


def play(rom, out, seed):
    import lowload
    import gen_ot_check as G
    from gen_fight_options_check import CLOCK, GMODE, GSP, SCREEN, SEED, TEAMS, boot, rec
    from gen_fight_momentum_check import PERLEN, computer
    lowload.gentle()
    out.mkdir(parents=True, exist_ok=True)
    e = boot(rom, out, False)
    e.setw(PERLEN, 2)
    if not G.into_play(e):
        raise SystemExit("never reached play")
    e.setl(SEED, (0x2545F491 * (seed + 1)) & 0xFFFFFFFF or 1)
    words = lambda: [[e.w(TEAMS[t] + 0x66 + 2 * i) for i in range(26)] for t in (0, 1)]
    prev, peak, fight_at, found, f = words(), {}, None, [], 0
    log = open(out / "trace.jsonl", "w")
    first = None
    while f < 400000 and (first is None or f < first + AFTER):
        if f % 60 == 0:
            computer(e)
        if fight_at is None:
            for k in range(12):
                e.setb(rec(k) + 0x74, 14)
        now = [k for k in range(12) if e.b(rec(k) + 0x63) & 1]
        if now and fight_at is None:
            fight_at = f
        if fight_at is not None and f - fight_at == 12 and len(now) == 2:
            e.setw(rec(now[0]) + 0x44, 3)
            e.setw(rec(now[1]) + 0x44, 5)
        if fight_at is not None and not now and f - fight_at > 60:
            fight_at = None
        still = e.b(SCREEN) not in (0, 0x80)
        e.run(1, hold=["START"] if still and f % 120 < 4 else [])
        f += 1
        cur = words()
        for t in (0, 1):
            for i in range(26):
                a, v = prev[t][i], cur[t][i]
                if not a & 0x8000 and a & 0x7FF:
                    peak[(t, i)] = max(peak.get((t, i), 0), a & 0x7FF)
                if not a & 0x8000 and a & 0x7FF and v & 0x8000:          # a running stay ended early
                    fr = e.w(0xB03E)
                    x = dict(frame=f, team=t, idx=i, before=f"{a:04X}", after=f"{v:04X}", peak=peak.get((t, i)),
                             misconduct=peak.get((t, i), 0) > 300, period=e.w(GSP) + 1, clock=e.w(CLOCK),
                             screen=e.b(SCREEN), stopped=bool(e.b(GMODE) & 1),
                             marks={f"${0xF7B0 + j:04X}": e.b(0xF7B0 + j) for j in range(0x40) if e.b(0xF7B0 + j)},
                             mark_this=e.b(0xF7B0 + i + 0x20 * t),
                             ring=ring(e, {fr, (fr - 1) & 0xFFFF}))
                    x["ring"] = x["ring"][:2]
                    found.append(x)
                    if x["misconduct"] and first is None:
                        first, watch = f, (t, i)
                    log.write(json.dumps(x) + "\n")
                    log.flush()
                    print(json.dumps(x))
                if v & 0x8000 or not v & 0x7FF:
                    peak.pop((t, i), None) if v & 0x8000 else None
        if first is not None and cur[watch[0]][watch[1]] != prev[watch[0]][watch[1]]:
            y = dict(what="watch", frame=f, word=f"{cur[watch[0]][watch[1]]:04X}", period=e.w(GSP) + 1, clock=e.w(CLOCK),
                     screen=e.b(SCREEN), stopped=bool(e.b(GMODE) & 1), counter=e.w(0xB03E))
            log.write(json.dumps(y) + "\n")
            print(json.dumps(y))
        prev = cur
    print("frames", f, "early ends", len(found))


if __name__ == "__main__":
    a = sys.argv
    if len(a) < 4:
        print(__doc__)
    elif a[1] == "build":
        build(a[2], a[3])
    elif a[1] == "play":
        play(a[2], Path(a[3]), int(a[4]))
