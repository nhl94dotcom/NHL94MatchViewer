"""The bench hop freeze (2026-12-04, NHL '94 and '95 Genesis, the originals too): a skater hopping over the boards for a line change whose replacement is called off
before he lands. setpersonel clears newpos / newpnum ($60 / $61) to $FF and, the team's strength just gone down (a penalty), names nobody; assbench's .done then calls
setplayer with player $FF, which walks 32,767 players past the roster: an address error, the game frozen. Found in a computer game on NOSE4Web's all_new_95_retail (an overtime
penalty as two of a side changed). Here it is forced: computer games with line changes on, every second hop's replacement called off as setpersonel does.

python gen_bench_hop_check.py play ROM SEED [HOPS]     until HOPS hops (default 24) or a freeze
python gen_bench_hop_check.py patch ROM OUT            a scratch copy with the trial fix: the `jmp setplayer` goes by a stub (tst.b d3; plus: setplayer as before; minus: pnum = $FF, rts)
python gen_bench_hop_check.py watch ROM SEED off|all|game FRAMES [STATE|- [PNGS]]     every hop followed to its landing, the draws, the SNES hot / cold table (see watch); any of the systems"""
import re
import sys
import zlib

import lowload  # noqa: E402
import ot_4on4_check as O4  # noqa: E402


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


class Hop:
    """A skater's hop fields on either system: the door flag (100 = hopping), the replacement asked for, as signed numbers (-1 none)."""

    def __init__(self, g):
        self.g, self.sn = g, g.kind == "SN"

    def _f(self, k):
        return (self.g.m.w(0x1003 + 2 * k), self.g.m.w(0x1263 + 2 * k)) if self.sn else (self.g.e.w(self.g.rec(k) + 0x40), self.g.e.b(self.g.rec(k) + 0x61))

    def hopping(self, k, known=False):
        """known: already followed; the SNES drops the lock a frame or more before it swaps the men."""
        lock = known and self.sn or self.g.m.w(0x14E3 + 2 * k) if self.sn else self.g.e.b(self.g.rec(k) + 0x62) & 0x20
        return self._f(k)[0] == 0x64 and bool(lock) and self.g.pos(k) >= 0

    def asked(self, k):
        v = self._f(k)[1]
        return -1 if v >= 0x80 else v

    def off(self, k):
        if self.sn:
            self.g.m.setw(0x1243 + 2 * k, 0xFFFF)
            self.g.m.setw(0x1263 + 2 * k, 0xFFFF)
        else:
            self.g.e.setb(self.g.rec(k) + 0x60, 0xFF)
            self.g.e.setb(self.g.rec(k) + 0x61, 0xFF)


def watch(rom, seed, mode, frames, state=None, out=None):
    """mode off (all): every second (every) hop's replacement called off. mode game: nothing forced but a minor called every 12-25 s of play. Every hop followed to its landing:
    the replacement on the ice under his own number, or nobody. Every draw: men on the ice against the game's count, doubles, number 255. SNES: the hot / cold table
    ($1A12, 52 x 12 bytes) compared every frame once a hop was called off."""
    import random
    rnd = random.Random(seed)
    g = O4.make(rom, seed, True, 0)
    if state:
        g.e.unserialize(open(state, "rb").read())
        g.cpu()
    h, c = Hop(g), dict(hops=0, landed=0, wrong=0, called=0, gone=0, stays=0, natural=0, draws=0, short=0, odd=0, minors=0)
    cur, live, last, same, table, notes, due, off_at = {}, 0, None, 0, None, [], rnd.randint(720, 1500), []
    hot = lambda: bytes(b for a in range(0x1A12, 0x1A12 + 624, 2) for b in g.m.w(a).to_bytes(2, "little"))
    f = 0
    while f < frames:
        if f % 60 == 0:
            g.cpu()
            lowload.breathe()
        g.e.run(1)
        f += 1
        run0 = g.run_()
        for k in range(12):
            on = h.hopping(k, k in cur)
            if on and k not in cur and h.asked(k) >= 0:
                c["hops"] += 1
                cur[k] = dict(f=f, want=h.asked(k), was=g.idx(k), forced=False)
                if mode == "all" or mode == "off" and c["hops"] % 2 == 0:
                    h.off(k)
                    cur[k].update(want=-1, forced=True)
                    c["called"] += 1
            elif on and k in cur:
                if h.asked(k) < 0 and g.idx(k) != cur[k]["was"]:              # he lands: the request is cleared as his number changes
                    continue
                if h.asked(k) < 0 <= cur[k]["want"]:
                    c["natural"] += 1
                    notes.append(("called off by the game itself", f, k, g.gsp(), g.clock(), g.run_()))
                cur[k]["want"] = h.asked(k)
            elif k in cur:
                x = cur.pop(k)
                if x["want"] < 0:
                    c["gone"] += g.pos(k) < 0
                    c["stays"] += g.pos(k) >= 0
                    off_at.append(f)
                    if g.pos(k) >= 0:
                        notes.append(("nobody asked for, still on the ice", f, k, g.idx(k), g.pos(k), g.gsp(), g.clock(), run0))
                elif g.idx(k) == x["want"]:
                    c["landed"] += 1
                else:
                    c["wrong"] += 1
                    notes.append(("another man landed", f, k, x, g.idx(k), g.pos(k), g.run_()))
        if h.sn:
            now = hot()
            if table is not None and now != table and len(notes) < 60:
                d = [(i, table[i], now[i]) for i in range(624) if table[i] != now[i]]
                notes.append(("hot / cold table", f, [(f"${0x1A12 + i:04X}", "team", i // 312, "man", i % 312 // 12, "byte", i % 12, a, b) for i, a, b in d[:6]], len(d)))
            table = now
        run = g.run_()
        live = live + 1 if run else 0
        if live == 6:
            c["draws"] += 1
            for t in (0, 1):
                on = [g.idx(k) for k in range(6 * t, 6 * t + 6) if g.pos(k) >= 0]
                if len(on) != g.tmap(t) and len(on) != g.tmap(t) + 1:
                    c["short"] += 1
                    notes.append(("count at the draw", f, t, g.tmap(t), on))
                if len(set(on)) < len(on) or any(i > 25 for i in on):
                    c["odd"] += 1
                    notes.append(("double or no such man at the draw", f, t, on))
        if mode == "game" and run and g.clock() > 5 and not g.penbuf():      # never behind a waiting one: that hangs the originals too
            due -= 1
            if due <= 0:
                t = rnd.randrange(2)
                ks = [k for k in range(6 * t, 6 * t + 6) if g.pos(k) > 0]
                if ks:
                    g.call([rnd.choice(ks)])
                    c["minors"] += 1
                due = rnd.randint(720, 1500)
        s = ([g.xy(k) for k in range(12)], g.clock())
        same, last = same + 1 if s == last else 0, s
        if same in (300, 900):                                                  # our own START below can land as play resumes: the pause menu, not a freeze
            g.e.run(4, hold=["START"])
        if same == 2400:
            notes.append(("FROZEN", f - 2400, "box", [g.boxlist(0), g.boxlist(1)], "waiting", g.penbuf(), "run", run, "on", [[(g.idx(k), g.pos(k)) for k in range(6 * t, 6 * t + 6)] for t in (0, 1)]))
            if out:
                g.e.want_frame = True
                g.e.run(2)
                g.e.screenshot(out + "_frozen.png")
            break
        if f % 600 == 599 and not run:
            g.e.run(4, hold=["START"])
        if out and off_at and f - off_at[-1] in (60, 400) and len(off_at) <= 4:
            g.e.want_frame = True
            g.e.run(1)
            g.e.screenshot(f"{out}_{len(off_at)}_{f - off_at[-1]}.png")
    print(f"{zlib.crc32(open(rom, 'rb').read()):08X} {mode} seed {seed}: {f} frames, period {g.gsp() + 1}, {g.clock()} left, score {g.score()},",
          "FROZEN" if same >= 2400 else "no freeze", c, flush=True)
    for x in notes[:40]:
        print("   ", x)


if __name__ == "__main__":
    if sys.argv[1:2] == ["patch"]:
        patch(*sys.argv[2:4])
    elif sys.argv[1:2] == ["play"]:
        play(sys.argv[2], int(sys.argv[3]), *map(int, sys.argv[4:5]))
    elif sys.argv[1:2] == ["watch"]:
        lowload.gentle()
        watch(sys.argv[2], int(sys.argv[3]), sys.argv[4], int(sys.argv[5]), *[x if x != "-" else None for x in sys.argv[6:8]])
    else:
        print(__doc__)
