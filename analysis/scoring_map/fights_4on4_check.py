"""NOSE4Web's "Fights 4 on 4" (2026-12-03), NHL '94 on both systems and NHL '95: fighting majors never offset, so each
fighter's team plays a skater short until he comes out; a player hurt in the fight stays out for the game and a
substitute leaves the box for him. (SNES builds from 53256998 on: he comes out himself, plays until the next line change or
whistle, then is out: each hurt fighter's shift is in `own`, and played past a whistle or back on the ice later is a flag.)

states ROM OUTDIR N [lines] [boxed] [hurt]   computer games with fights wanted (the fight ratings up while nobody is in the box; the SNES's loser
                  hurt in every other fight, with hurt in every one; hurt, NHL '94 Genesis: one fighter worn down and always hurt, from a scratch copy) until N fights: each kept as a
                  save state at the restart after it, with the penalty buffer (who was called for what, in order)
play ROM OUTDIR OUT.jsonl [CASE ...]   from each state, the cases below, followed every game second
minors ROM OUT.jsonl   two ordinary minors at one whistle, one a team (the offsetting builds, 2026-12-03)
report OUT.jsonl ...   clock OUT.jsonl ...   (the Genesis power play clock)

Followed: each team's count (tmap), players on the ice, box list with the words, who comes on when a player leaves the
box, hurt players on the ice, doubles, goalies at other positions. Wanted: the count is 6 less the players in the box
(at most 2), players with offsetting majors ($4000) left out. A difference counts when it lasts 3 game seconds of play.

Cases: full (the box times as they are) and, with the fight's times cut to 24 s and any minor's to 34: short; goal (the
side with more skaters scores 6 s in; both sides in turn at even strength); minors (two more of the hurt or first
fighter's team called 4 s in: three in the box; the fight's time ends first); minors_last (the same, the fight's time
ending last); period (12 s left in the period); ot (the same at the end of a tied third); whistle-K (a whistle called
K frames before the first fighter's time ends); pull0 / pull1 (that side a goal down with 0:50 left in the third: its
goalie pulled when the time ends; 0 the hurt or first fighter's side); lines (the fighters' teams' lines changed 3 s
before the end; lines-K.F: F frames after K s are left); lines-0: as he leaves the box; by a hook in a
scratch copy that calls the game's setpersonel, since 2026-12-03 evening: before that the line cases changed nobody in play); change-S (SNES: S game seconds after the hurt fighter has
come out himself); shift-S (the same, then a change every 10 game seconds and on through every period into overtime); again (SNES: a minor on the hurt fighter in his last shift); inst-K / insame-K (an instigator in the box: lines changed with K s left
on his minor, the fighters' times 16 s longer / the same; change-S (SNES): the same S game
seconds after the hurt fighter has come out himself. rest (then on through every period into overtime, 40 s of each, the score held level). At real times: igoal (a goal 6 s in), real3 (two more minors on the hurt or first fighter's team, played out), real3goal (a goal
against them 10 s after all three sit). lonegoal (the others out after 3 s, then a goal against the team short only by the
hurt or first fighter). ord1, ord2, ord2s, ord3 (the box emptied first; one minor, two at one whistle, two 15 s apart,
three; then a goal: no fight; from the first three states). After each goal: who is let out against the least time left
(the first in the list if equal) and the count against a recount. NHL '94 Genesis: the power play clock on the screen
against the time until the two counts are level."""
import json
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lowload  # noqa: E402
import skaters_95_snes_check as K  # noqa: E402

s16 = K.s16


class G94(K.G95):
    """NHL '94 Genesis, with G95's calls."""
    FIGHT, WIN, INST, MINOR, WHISTLE = 0x26, 0x28, 0x2A, 0x1E, 0x0A
    GMODE, LINESAT, PLBUF, OPTLINE, FTYPE, CLK, GP = 0xC2EA, 0x16A, 0xC3A4, 0xD058, 0x74, 0xC468, 0xC466

    def __init__(self, rom, seed, lines):
        import gen_ot_check as O
        from emu import Emu
        e = self.e = Emu(str(rom))
        d = Path(rom).parent / "_boot"
        d.mkdir(exist_ok=True)
        O.to_setup(e, d)
        self.optfight = e.w(0xF080)
        for a, v in ((0xD056, 2), (0xD058, 0 if lines else 1), (0xD050, 0), (0xF080, 1)):
            e.setw(a, v)
        assert O.into_play(e), "never reached play"
        e.setl(0xD066, (0x2545F491 * (seed + 1)) & 0xFFFFFFFF or 1)
        self.sm = (0xC6CE, 0xCA32)
        self.cpu()

    rec = staticmethod(lambda k: 0xB04A + 0x80 * k)
    other = staticmethod(lambda ln: (ln + 1) % 3 if ln < 3 else 7 - ln if ln < 5 else 11 - ln)
    DST, BOX = 0x66, 0x9A
    gsp = lambda s: s.e.w(s.GP)
    clock = lambda s: s.e.w(s.CLK)
    run_ = lambda s: not s.e.b(s.GMODE) & 1 and s.e.b(0xFFF7) == 0 and s.clock() > 0
    pos = lambda s, k: s16(s.e.w(s.rec(k) + 0x34))
    idx = lambda s, k: s.e.b(s.rec(k) + 0x66)
    xy = lambda s, k: (s16(s.e.w(s.rec(k))), s16(s.e.w(s.rec(k) + 0x14)))
    dst = lambda s, t, i: s.e.w(s.sm[t] + s.DST + 2 * i)
    setdst = lambda s, t, i, v: s.e.setw(s.sm[t] + s.DST + 2 * i, v)
    line = lambda s, t: s.e.w(s.sm[t] + 0x16)
    score = lambda s: [s.e.w(a + 0xC) for a in s.sm]

    def cpu(s):
        s.e.setw(0xC328, 0)
        s.e.setw(0xC32A, 0)
        for k in range(12):
            s.e.setb(s.rec(k) + 0x62, s.e.b(s.rec(k) + 0x62) & ~8)

    def boxlist(s, t):
        out = []
        for j in range(26):
            v = s.e.b(s.sm[t] + s.BOX + j)
            if v & 0x80:
                break
            out.append(v // 2)
        return out

    def setline(s, t, v):
        s.e.setw(s.sm[t] + 0x16, v)
        s.e.setw(0xE800 + 2 * t, 1)

    def asked(s, t):
        return s.e.w(0xE800 + 2 * t)

    def lines(s, t):
        return [[s.e.b(s.sm[t] + s.LINESAT + 8 * n + j) - 1 for j in range(7)] for n in range(7)]

    def penbuf(s):
        out = []
        for i in range(8):
            v = s.e.w(s.PLBUF + 2 * i)
            if not v:
                break
            out.append((v >> 8, v & 0x7F))
        return out

    def call(s, ks, code=None):
        at = len(s.penbuf())
        for i, k in enumerate(ks):
            s.e.setw(s.PLBUF + 2 * (at + i), (code or s.MINOR) << 8 | k)
        s.e.setw(s.PLBUF + 2 * (at + len(ks)), 0)
        if not code:
            s.e.setb(0xC300, s.e.b(0xC300) | 2 << (ks[0] >= 6))

    def level(s, d=(0, 0)):
        for a, v in zip(s.sm, d):
            s.e.setw(a + 0xC, v)

    def fighting(s):
        return any(s.e.b(s.rec(k) + 0x63) & 1 for k in range(12))

    def want(s, on, hurt):
        for k in range(12):
            s.e.setb(s.rec(k) + 0x74, 14 if on else 0)
            if hurt is not None:
                s.e.setb(s.rec(k) + 0x75, 0x7F if hurt else 0)

    def hurt(s):
        return [(t, i) for t in (0, 1) for i in s.boxlist(t) if 0 < s.dst(t, i) < 0x8000 and s.dst(t, i) & 0x1000]

    def out_for_game(s, t, i):
        return s.dst(t, i) in (0x1000, 0xFFFC)

    def set_clock(s, v, gsp=None):
        s.e.setw(s.CLK, v)
        if gsp is not None:
            s.e.setw(s.GP, gsp)

    def goal(s, side, first):
        """The puck into the net `side` defends."""
        gk = next((k for k in range(6 * side, 6 * side + 6) if s.pos(k) == 0), None)
        if gk is None:
            return False
        if first:
            s.net = 245 if s.xy(gk)[1] > 0 else -245
        y = s.net
        for k in range(12):
            if s.pos(k) == 0:
                s.e.setw(s.rec(k), 120)
                s.e.setw(s.rec(k) + 0x14, (-200 if y > 0 else 200) & 0xFFFF)
        p = s.rec(14)
        for a, v in ((0, 3), (0x14, y), (0x18, 0), (0x28, 0), (0x2A, 6000 if y > 0 else -6000), (0x5E, 0)):
            s.e.setw(p + a, v & 0xFFFF)
        s.e.setb(p + 0x60, 0xFF)
        return True


class G95(G94):
    GMODE, LINESAT, PLBUF, OPTLINE, CLK, GP = 0xBEF0, 0x16C, 0xBFCE, 0xCC5C, 0xC022, 0xC020
    DST, BOX = 0x68, 0x9C

    def __init__(self, rom, seed, lines):
        import gen95_fight_check as F
        from emu import Emu
        e = self.e = Emu(str(rom))
        F.to_setup(e)
        for o, v in ((3, 0), (6, 2), (7, 0 if lines else 1)):
            e.setb(F.ROW + o, v)
        for _ in range(8):
            e.run(6, hold=["DOWN"])
            e.run(30)
        for _ in range(6):
            if e.b(F.FIGHTROW) == 1:
                break
            e.run(6, hold=["RIGHT"])
            e.run(40)
        e.run(6, hold=["START"]); e.run(300); e.run(6, hold=["START"]); e.run(1860)
        for _ in range(6):
            e.run(6, hold=["START"]); e.run(300)
        e.setl(0xCC6A, (0x2545F491 * (seed + 1)) & 0xFFFFFFFF or 1)
        self.sm = (0xC288, 0xC5EE)
        self.optfight = e.b(F.SETTING)
        self.cpu()

    rec = staticmethod(lambda k: 0xAC62 + 0x80 * k)
    run_ = lambda s: not s.e.w(0xBEF0) & 0x100 and s.clock() > 0

    def cpu(s):
        s.e.setw(0xBF4C, 0)
        s.e.setw(0xBF4E, 0)
        for k in range(12):
            s.e.setb(s.rec(k) + 0x62, s.e.b(s.rec(k) + 0x62) & ~8)

    def call(s, ks, code=None):
        at = len(s.penbuf())
        for i, k in enumerate(ks):
            s.e.setw(s.PLBUF + 2 * (at + i), (code or s.MINOR) << 8 | k)
        s.e.setw(s.PLBUF + 2 * (at + len(ks)), 0)
        if not code:
            s.e.setb(0xBF06, s.e.b(0xBF06) | 2 << (ks[0] >= 6))

    def want(s, on, hurt):
        s.e.setw(0xC028, 60 if on else 0)
        for k in range(12):
            if not on:
                s.e.setb(s.rec(k) + 0x74, 0)

    fighting = lambda s: bool(s.e.b(0xB3C5) & 1)
    hurt = lambda s: []


class SN(G94):
    FIGHT, WIN, INST, MINOR, WHISTLE = 0x2A, 0x2C, 0x2E, 0x20, 0x0A

    def __init__(self, rom, seed, lines):
        import snes_3on3_ot_check as T
        self.T = T
        d = Path(rom).parent / "_boot"
        d.mkdir(exist_ok=True)
        self.e, self.m = T.boot(str(rom), 0, d)
        m = self.m
        assert m is not None, "never reached play"
        self.fi = 0xE74E if m.sa1 else 0xFE80
        m.setw(T.OPTPEN, 2)
        m.setw(T.OPTLINE, 1 if lines else 0)
        m.setw(T.PLAYMODE, 0)
        v = 0x9E377F4A * (seed + 1)
        m.setw(0x792, v & 0xFFFF or 1)
        m.setw(0x794, v >> 16 & 0xFFFF or 1)
        self.optfight = m.w(0xE708) if m.sa1 else None
        self.cpu()

    gsp = lambda s: s.m.w(0x1630)
    other = staticmethod(lambda ln: (ln + 1) % 3 if ln < 3 else 7 - ln if ln < 5 else 11 - ln)
    clock = lambda s: s.m.w(0x1632)
    run_ = lambda s: s.m.w(0x15D6) == 0 and s.clock() > 0
    pos = lambda s, k: s16(s.m.w(0x0F43 + 2 * k))
    idx = lambda s, k: s.m.w(0x12A3 + 2 * k) & 0xFF
    xy = lambda s, k: (s16(s.m.w(0x0D55 + 2 * k)), s16(s.m.w(0x0DB7 + 2 * k)))
    tmap = lambda s, t: s.m.w(0x17A6 + 2 * t)
    goalie = lambda s, t: s16(s.m.w(0x17AA + 2 * t))
    dst = lambda s, t, i: s.m.w(0x1852 + 0x34 * t + 2 * i)
    setdst = lambda s, t, i, v: s.m.setw(0x1852 + 0x34 * t + 2 * i, v)
    line = lambda s, t: s.m.w(0x1796 + 2 * t)
    score = lambda s: [s.m.w(0x178E), s.m.w(0x1790)]

    def lb(s, a):
        return s.m.w(a) & 0xFF

    def cpu(s):
        s.T.cvc.computer_only(s.m)
        if s.m.sa1:
            s.m.setw(0xE708, 0)

    def boxlist(s, t):
        out = []
        for j in range(26):
            v = s.lb(0x18BA + 0x1A * t + j)
            if v & 0x80:
                break
            out.append(v // 2)
        return out

    def setline(s, t, v):
        s.m.setw(0x1796 + 2 * t, v)
        buf, o = (s.m.bw, 0xFF00) if s.m.sa1 else (s.e.ram, 0x1FF00)
        buf[o + 2 * t] = 1

    def asked(s, t):
        return s.m.bw[0xFF00 + 2 * t] if s.m.sa1 else s.e.ram[0x1FF00 + 2 * t]

    def lines(s, t):
        return [[s.lb((0x1CE4, 0x1D1C)[t] + 8 * n + j) - 1 for j in range(7)] for n in range(7)]

    def penbuf(s):
        out = []
        for i in range(8):
            v = s.m.w(0x15DE + 2 * i)
            if not v:
                break
            out.append((v & 0xFF, v >> 8 & 0x7F))
        return out

    def call(s, ks, code=None):
        at = len(s.penbuf())
        for i, k in enumerate(ks):
            s.m.setw(0x15DE + 2 * (at + i), k << 8 | (code or s.MINOR))
        s.m.setw(0x15DE + 2 * (at + len(ks)), 0)

    def level(s, d=(0, 0)):
        for p in range(4):
            for t in (0, 1):
                s.m.setw(0x177E + 4 * p + 2 * t, d[t] if p == 0 else 0)
        for t in (0, 1):
            s.m.setw(0x178E + 2 * t, d[t])

    def fighting(s):
        return any(s.m.w(0x1283 + 2 * k) & 0x400 for k in range(12))

    def want(s, on, hurt):
        f = s.fighting()
        for k in range(12):
            if s.pos(k) > 0:
                s.m.setw(0x1463 + 2 * k, (9 if s.m.sa1 else 14) if on or f else 0)
            if f and hurt is not None:
                s.m.setw(0x1483 + 2 * k, 60 if hurt else 0)

    def hurt(s):
        return [(t, i) for t in (0, 1) for i in s.boxlist(t) if s.lb(s.fi + 26 * t + i)]

    def out_for_game(s, t, i):
        return s.dst(t, i) == 0xFFFC

    def set_clock(s, v, gsp=None):
        s.m.setw(0x1632, v)
        if gsp is not None:
            s.m.setw(0x1630, gsp)

    def goal(s, side, first):
        gk = next((k for k in range(6 * side, 6 * side + 6) if s.pos(k) == 0), None)
        if gk is None:
            return False
        if first:
            s.net = 1 if s.xy(gk)[1] > 0 else -1
        up = s.net

        def put(k, x, y, vy=0):
            for a, v in ((0x0D55, x), (0x0DB7, y), (0x0EC3, 0), (0x0EE3, vy)):
                s.m.setw(a + 2 * k, v & 0xFFFF)
        put(gk, 90, 240 * up)
        put(14, 0, 240 * up, 0x2000 * up)
        for a, v in ((0x0DF9, 0), (0x0AD9, 0xFFFF), (0x0AE7, 0xFFFF)):
            s.m.setw(a, v)
        return True


def line_hook(rom):
    """A scratch copy (SNES) whose ChkOffsides (every step of play) first calls setpersonel for a team whose flag is set (work RAM $7F:FF00 / +2; SA-1 BW-RAM
    $40:FF00): a line change in play at the frame asked for. Setting the team's line alone changes nothing until a whistle."""
    import re
    b = bytearray(Path(rom).read_bytes())
    sa1 = b[0x7FD5] == 0x23
    hx = bytes.fromhex
    site = [x.start() for x in re.finditer(rb"\x64(.)\xa9\x02\x00\x85(.)\x22(...)\x64\2\xa9\x02\x00\x85\1\x22\3\xa9\x54\x00", bytes(b), re.S)]
    lc = b.find(hx("c9010cb0"))                                                         # chk4lc: CompLine, setpersonel, printscores1, CompShoot
    call = re.findall(rb"\x22...\x22(...)\x22...\x5c", bytes(b[lc:lc + 40]), re.S)
    assert len(site) == 1 and len(call) == 1
    at, a2, sp = site[0], b[site[0] + 6], call[0]
    stub, flag = 0xDD000, 0x40FF00 if sa1 else 0x7FFF00
    long_ = lambda o: ((0x80 + o // 0x8000) << 16 | 0x8000 + o % 0x8000).to_bytes(3, "little")
    assert b[stub:stub + 0x100] == hx("ff") * 0x100
    code = hx("08c23048da5a")                                                           # php, rep #$30, pha, phx, phy
    for t in (0, 2):
        f = (flag + t).to_bytes(3, "little")
        body = hx("a900008f") + f + bytes([0xA9, t, 0, 0x85, a2]) + hx("22") + sp        # the flag off, a2 = the team, setpersonel
        code += hx("af") + f + bytes([0xF0, len(body)]) + body
    code += hx("7afa6828") + bytes(b[at:at + 7]) + hx("5c") + long_(at + 7)
    b[stub:stub + len(code)] = code
    b[at:at + 7] = hx("5c") + long_(stub) + hx("eaeaea")
    d = Path(rom).parent / "_hook"
    d.mkdir(exist_ok=True)
    (d / Path(rom).name).write_bytes(b)
    return str(d / Path(rom).name)


def line_hook_gen(rom, g):
    """The same for the Genesis games: ChkOffsides's first instruction (btst #gmoffs,gmode) becomes a call to a stub at the ROM's end. The flags are the words at
    $FFE800 / $FFE802 (never written by the game's own play in these runs)."""
    import re
    b = bytearray(Path(rom).read_bytes())
    hx = bytes.fromhex
    sp = [x.start() for x in re.finditer(rb"\x48\xe7\xfc\xf8(?:\x08\x38\x00...\x67\x00..\x4e\xb9....)?\x36\x6a..\x78\x05\x50\xeb", bytes(b), re.S)]
    gm = g.GMODE.to_bytes(2, "big")
    site = [x.start() for x in re.finditer(rb"\x08\x38\x00." + re.escape(gm) + rb"\x67\x00..(?:\x08\x38\x00...\x66\x00..)?\x32\x7c" + re.escape(g.sm[0].to_bytes(2, "big")), bytes(b), re.S)]
    assert len(sp) == 1 and len(site) == 1, (sp, site)
    stub = len(b) - 0x400
    assert len(set(b[stub:stub + 0x100])) == 1, "the ROM's end isn't free"
    code = b""
    for n, team in enumerate(g.sm):
        fl = (0xE800 + 2 * n).to_bytes(2, "big")
        code += hx("4a78") + fl + hx("6716") + hx("4278") + fl + hx("48e7fffe347c") + team.to_bytes(2, "big") + hx("4eb9") + sp[0].to_bytes(4, "big") + hx("4cdf7fff")
    code += bytes(b[site[0]:site[0] + 6]) + hx("4e75")
    b[stub:stub + len(code)] = code
    b[site[0]:site[0] + 6] = hx("4eb9") + stub.to_bytes(4, "big")
    d = Path(rom).parent / "_hook"
    d.mkdir(exist_ok=True)
    (d / Path(rom).name).write_bytes(b)
    return str(d / Path(rom).name)


def system(rom):
    if str(rom).lower().endswith((".smc", ".sfc")):
        return SN
    b = Path(rom).read_bytes()
    return G94 if b"'94" in b[0x150:0x180] or b"94" in b[0x120:0x180] else G95


def secs(g, t):
    return [(i, g.dst(t, i)) for i in g.boxlist(t)]


def look(g, t):
    R = range(6 * t, 6 * t + 6)
    return dict(tmap=g.tmap(t), gk=g.goalie(t), on=[(g.idx(k), g.pos(k)) for k in R if g.pos(k) >= 0], box=secs(g, t), line=g.line(t))


def wait(g, f, n, each=None):
    for i in range(n):
        if f():
            return True
        if i % 60 == 0:
            g.cpu()
        if each:
            each()
        g.e.run(1, hold=["START"] if i > 900 and i % 400 > 394 and not g.run_() else [])
    return False


def states(rom, out, n, lines, boxed=False, always=False):
    """always (NHL '94 Genesis): from a scratch copy whose fight's loser is always hurt ($20081E, the roll's branch, taken out), Checking left
    alone: at 127 nearly every fight there ends with no loser."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    index, seed, tag = [], 0, ('on' if lines else 'off') + ('b' if boxed else '') + ('h' if always else '')
    play_rom = rom
    snes = system(rom) is SN                       # the SNES's loser is always hurt by his rating alone (want): no copy needed
    if always and not snes:
        b = bytearray(Path(rom).read_bytes())
        assert b[0x20081E:0x200822] == bytes.fromhex('6e000034')
        b[0x20081E:0x200822] = bytes.fromhex('4e714e71')
        play_rom = str(out / (Path(rom).stem + '_hurtcopy_' + tag + '.bin'))
        Path(play_rom).write_bytes(b)
    while len(index) < n and seed < 18:
        g = system(rom)(play_rom, seed, lines)
        print(Path(rom).stem, "seed", seed, "fight option", g.optfight, "lines", lines, flush=True)
        frames = idle = 0
        buf, was, prev, hurt = [], False, [], bool(len(index) % 2 == 0)
        while frames < 60 * 60 * 12 and len(index) < n and g.gsp() < 3:
            empty = not g.boxlist(0) and not g.boxlist(1)
            if boxed and empty and g.run_() and idle == 0 and frames > 300 and not g.penbuf():     # a minor first, then the fight
                t = len(index) // 2 % 2
                sk = [k for k in range(6 * t, 6 * t + 6) if 1 <= g.pos(k) <= 5]
                if sk and g.clock() > 60:
                    g.call(sk[:1])
            if boxed:
                both_ = [v & 0x7FF for t in (0, 1) for _, v in secs(g, t)]
                empty = len(both_) == 1 and 8 < both_[0] < 118
            if frames % 60 == 0:
                g.cpu()
                if g.clock() < 60 and g.run_() and (empty or boxed):
                    g.set_clock(250)
            g.want(empty, True if always and snes else None if always else hurt)
            if always and not snes and frames % 60 == 0:                       # fighting at 14 wears down too slowly for a fall: one of the two is worn down
                two = [k for c, k in g.penbuf() if c == g.FIGHT and k < 12 and 0x1BC8 <= g.e.w(g.rec(k) + 0x58) <= 0x1CA0]
                if len(two) == 2 and g.e.w(g.rec(two[0]) + 0x44) < 0x8000:
                    g.e.setw(g.rec(sorted(two)[len(index) % 2]) + 0x44, 0)
            run = g.run_()
            g.e.run(1, hold=["START"] if idle > 900 and idle % 400 > 394 else [])
            frames += 1
            idle = 0 if run else idle + 1
            p = g.penbuf()
            if len(p) >= len(buf) and p:
                buf = p
                who = [(c, k, int(k >= 6), g.idx(k)) for c, k in p if k < 12]
                if len(who) >= len(prev) or who[0][0] != prev[0][0]:
                    prev = who
            if g.run_() and not was:
                codes = [c for c, *_ in prev]
                if any(c in (g.FIGHT, g.WIN) for c in codes):
                    g.e.run(4)
                    frames += 4
                    if g.run_() and g.boxlist(0) and g.boxlist(1):
                        f = out / f"{Path(rom).stem}_{tag}_{len(index)}.state"
                        f.write_bytes(bytes(g.e.serialize()))
                        r = dict(rom=str(rom), state=f.name, lines=lines, boxed=boxed, pens=prev, hurt=g.hurt(), teams=[look(g, 0), look(g, 1)], clock=g.clock(), gsp=g.gsp(), seed=seed)
                        index.append(r)
                        print(len(index) - 1, "pens", [(hex(c), t, i) for c, _, t, i in prev], "hurt", r["hurt"], [(q["tmap"], len(q["on"]), [(i, hex(v)) for i, v in q["box"]]) for q in r["teams"]], flush=True)
                        hurt = len(index) % 2 == 0
                        for t in (0, 1):                       # the next one: these let out soon
                            for i, v in secs(g, t):
                                g.setdst(t, i, v & 0xF800 | 4)
                buf, prev = [], []
            was = g.run_()
            if frames % 1200 == 0:
                lowload.breathe()
        seed += 1
    (out / f"{Path(rom).stem}_{tag}.json").write_text(json.dumps(index))


CASES = ["full", "short", "goal", "goal2", "minors", "minors_last", "period", "ot", "whistle-40", "whistle-10", "whistle-2", "whistle+3", "pull0", "pull1", "lines", "igoal", "real3", "real3goal", "lonegoal",
         "ord1", "ord2", "ord2s", "ord3"]
GAP = 240                                                     # shift-S: frames of play from one later change to the next
LONG = ("rest", "shift-2", "shift-4", "shift-8")             # on through the periods into overtime
REAL = ("full", "igoal", "real3", "real3goal")                  # the box times as they are


def classof(lines, i):
    c = Counter("D" if j in (1, 2) else "G" if j == 0 else "F" for ln in lines for j, q in enumerate(ln) if q == i)
    return c.most_common(1)[0][0] if c else "-"


def hooked(rom):
    c = system(rom)
    if c is SN:
        return line_hook(rom)
    c.sm = (0xC6CE, 0xCA32) if c is G94 else (0xC288, 0xC5EE)
    return line_hook_gen(rom, c)


def play(rom, d, out, cases):
    d = Path(d)
    for tag in ("off", "on", "onb", "offh", "onh", "onbh"):
        lines = tag[:3] != "off"
        f = d / f"{Path(rom).stem}_{tag}.json"
        if not f.exists():
            continue
        g = system(rom)(hooked(rom), 0, lines)
        for si, r in enumerate(json.loads(f.read_text())):
            st = (d / r["state"]).read_bytes()
            for case in cases or CASES:
                if case.startswith("ord") and (si > 2 or tag not in ("on", "onh")):
                    continue
                g.e.unserialize(st)
                row = one(g, r, si, case)
                row.update(rom=Path(rom).stem, lines=lines, tag=tag, state=si, case=case, pens=r["pens"], hurt=r["hurt"], start=r["teams"])
                with open(out, "a") as fh:
                    fh.write(json.dumps(row) + "\n")
                print(row["rom"], tag, si, case, "hurt", len(r["hurt"]), "flags", dict(Counter(x[0] for x in row["flags"])),
                      "left", [(x["who"], x["word"], x["came"]) for x in row["left"]], row.get("note", ""), flush=True)
                lowload.breathe()


def one(g, r, si, case):
    g.cpu()
    off = lambda: g.want(False, None)
    off()
    hurt = [tuple(h) for h in r["hurt"]]
    fighters = [(t, i) for c, _, t, i in r["pens"] if c in (g.FIGHT, g.WIN)]
    if not hurt and not fighters:
        return dict(flags=[], left=[], rows=[], note="no fighters")
    A = hurt[0][0] if hurt else fighters[0][0]
    ft = 24 if case not in ("minors_last",) else 60
    ordn = case.startswith("ord")
    if ordn:
        for t in (0, 1):
            for i, v in secs(g, t):
                g.setdst(t, i, v & 0xF800 | 1)
        wait(g, lambda: g.run_() and not g.boxlist(0) and not g.boxlist(1) and not g.penbuf() and g.tmap(0) == g.tmap(1) == 6, 20000, off)
        hurt, fighters = [], []
    elif case == "lonegoal":
        for t in (0, 1):
            for i, v in secs(g, t):
                g.setdst(t, i, v & 0xF800 | (60 if (t, i) == (hurt or fighters)[0] else 3))
    elif case not in REAL:
        for t in (0, 1):
            for i, v in secs(g, t):
                g.setdst(t, i, v & 0xF800 | (ft if (t, i) in fighters else 34 if case != "minors_last" else 34))
    inst = [(t, i) for c, _, t, i in r["pens"] if c == g.INST]
    if case.startswith("ins"):
        if not inst or inst[0] in fighters or inst[0][1] not in g.boxlist(inst[0][0]):
            return dict(flags=[], left=[], rows=[], note="no instigator")
        for t in (0, 1):
            for i, v in secs(g, t):
                if (t, i) in fighters or (t, i) in inst:
                    g.setdst(t, i, v & 0xF800 | (24 if case.startswith("insame") or (t, i) in inst else 40))
    base = 4 if case == "ot" or case in LONG else 3
    g.level((1, 1))
    g.set_clock({"full": 480, "period": 12, "ot": 12, "igoal": 480, "real3": 560, "real3goal": 560}.get(case, 250), 2 if case == "ot" else 0 if case == "period" else None)
    if case.startswith("pull"):
        dn = A if case == "pull0" else 1 - A
        g.level((1, 2) if dn == 0 else (2, 1))
        g.set_clock(50, 2)
    out = dict(flags=[], left=[], rows=[], events=[], dbl=[0, 0])
    ice = [set(x[0] for x in look(g, t)["on"]) for t in (0, 1)]
    box = [g.boxlist(t) for t in (0, 1)]
    last, runs, t0, bad, did, f, idle, tail, restarts, was = None, 0, None, Counter(), Counter(), 0, 0, 0, 0, True
    gone, ctl, changes = set(), set(), []

    def change(why):
        """Both teams change lines now (not while the last change asked for hasn't been made: the hook runs only while the puck is followed)."""
        if any(g.asked(t) for t in (0, 1)):
            did["since"] = 0
            return
        c = dict(f=f, why=why, gsp=g.gsp(), clock=g.clock(), run=g.run_(), box=[g.boxlist(0), g.boxlist(1)], on=[[x[0] for x in look(g, t)["on"] if x[1] > 0] for t in (0, 1)], went=[{}, {}], line=[])
        for t in (0, 1):
            ln = g.line(t)
            g.setline(t, g.other(ln))
            c["line"].append([ln, g.other(ln)])
        changes.append(c)
        did["lines"], did["since"] = 1, 0

    k0 = int(case[7:]) if case.startswith("whistle") else None
    target = inst[0] if case.startswith("ins") else (hurt or fighters or [(0, 0)])[0]
    px = None
    if type(g) is G94:
        import gen_long_power_play_check as LP
        px = lambda: LP.Game.pp_pixels(g)
        g.e.want_frame = True
    bgn = None
    three = None
    limit = 60 * 60 * (10 if case in REAL or case in LONG else 4)
    own, gline, stops, was_run = {}, [g.line(0), g.line(1)], 0, True           # hurt fighters who come out themselves (SNES)
    rest_gsp, ot0 = None, None
    pending = []
    armed = None
    while f < limit:
        if f % 60 == 0:
            g.cpu()
            off()
        g.e.run(1, hold=["START"] if idle > 900 and idle % 400 > 394 else [])
        f += 1
        run = g.run_()
        idle = 0 if run else idle + 1
        if g.gsp() >= base + (1 if case == "ot" else 0) and case not in ("ot", "pull0", "pull1"):
            break
        if g.gsp() > 3:
            break
        if run and not was:
            restarts += 1
            did["settle"] = f + 30
            s = [look(g, 0), look(g, 1)]
            out["events"].append(("restart", g.gsp(), g.clock(), [(q["tmap"], len(q["on"]), [(i, f"{v:04X}") for i, v in q["box"]]) for q in s]))
        was = run
        # who left the box
        for t in (0, 1):
            b = g.boxlist(t)
            for i in [x for x in box[t] if x not in b]:
                now = {x[0] for x in look(g, t)["on"]}
                pending.append(dict(f=f, team=t, who=(t, i), word=None, before=sorted(ice[t]), run=run, tmap0=out["rows"][-1][1 + t][0] if out["rows"] else None,
                                    hurt=(t, i) in hurt, fighter=(t, i) in fighters, gk=g.goalie(t), clock=g.clock(), gsp=g.gsp(), others=len(b)))
                if (t, i) in hurt:
                    gone.add((t, i))
                elif (t, i) in fighters:
                    ctl.add((t, i))                         # the fighter who isn't hurt: how an ordinary player fares after the box
            box[t] = b
        for p in list(pending):
            if f >= p["f"] + 3:
                t, i = p["team"], p["who"][1]
                q = look(g, t)
                came = [x for x in q["on"] if x[0] not in p["before"]]
                L = g.lines(t)
                p.update(word=f"{g.dst(t, i):04X}", tmap=q["tmap"], on=len(q["on"]),
                         came=[(x[0], x[1], classof(L, x[0]), x[0] in L[q["line"]] if 0 <= q["line"] < 7 else None, L[q["line"]][x[1]] if 0 <= q["line"] < 7 and 0 <= x[1] < 7 else None, f"{g.dst(t, x[0]):04X}") for x in came],
                         same=p["who"][1] in [x[0] for x in came])
                out["left"].append(p)
                pending.remove(p)
        if not pending:
            for t in (0, 1):
                ice[t] = {x[0] for x in look(g, t)["on"]}
        for p in out["left"]:
            if run and not p["hurt"] and any(x[0] == p["who"][1] for x in look(g, p["team"])["on"]):
                p["played"] = p.get("played", 0) + 1
        if isinstance(g, SN):
            if was_run and not run:
                stops += 1
            for t in (0, 1):
                if g.line(t) != gline[t]:
                    gline[t] = g.line(t)
                    for (tt, i), o in own.items():
                        if tt == t and o["on"] is not None and o["off"] is None and o["line"] is None:
                            o["line"] = f
            for t, i in gone | ctl:
                o = own.setdefault((t, i), dict(out=f, hurt=(t, i) in gone, on=None, off=None, line=None, stops=None, live=0, back=0, boxed=False, past=False, at=None, word=None, run_off=None))
                here = any(x[0] == i for x in look(g, t)["on"])
                o["boxed"] |= o["on"] is not None and i in g.boxlist(t)
                if here and o["on"] is None:
                    o["on"], o["stops"], o["at"] = f, stops, [g.gsp(), g.clock(), run]
                elif here and o["off"] is None:
                    o["live"] += run
                    if run and stops > o["stops"] and not o["past"]:
                        o["past"] = True
                        if o["hurt"]:
                            out["flags"].append(("hurt, played past a whistle", t, i, g.clock(), f"{g.dst(t, i):04X}"))
                elif here:
                    o["back"] += 1
                    if o["back"] == 1 and o["hurt"]:                    # after a new penalty in his last shift he serves it and comes out again
                        out["flags"].append(("hurt, out again after a new penalty" if o["boxed"] else "hurt, back on the ice", t, i, g.gsp(), g.clock(), f"{g.dst(t, i):04X}", run))
                elif o["on"] is not None and o["off"] is None:
                    o["off"], o["run_off"], o["word"], o["stops_off"] = f, run, f"{g.dst(t, i):04X}", stops - o["stops"]
            was_run = run
            S = int(case.split("-")[1]) if case.startswith(("change-", "shift-")) else None
            if S is not None and run and not did["lines"] and any(o["hurt"] and o["on"] is not None and o["off"] is None and o["live"] >= 24 * S for o in own.values()):
                change("after he came out")
            if case == "again" and run and not did["again"]:                      # a minor on the hurt fighter 2 game seconds into his last shift
                for (t, i), o in own.items():
                    k = next((k for k in range(6 * t, 6 * t + 6) if g.pos(k) > 0 and g.idx(k) == i), None)
                    if o["hurt"] and o["on"] is not None and o["off"] is None and o["live"] >= 48 and k is not None:
                        g.call([k])
                        did["again"] = 1
                        out["events"].append(("minor on the hurt fighter", g.gsp(), g.clock()))
            if case.startswith("shift-") and did["lines"] and run:                  # later changes: one every 10 game seconds of play
                did["since"] += 1
                if did["since"] >= GAP and all(not b for b in box):
                    change("later")
        for c in changes:
            if f < c["f"] + 900:
                for t in (0, 1):
                    now = [x[0] for x in look(g, t)["on"] if x[1] > 0]
                    for x in c["on"][t]:
                        if x not in now and str(x) not in c["went"][t]:
                            c["went"][t][str(x)] = [f - c["f"], run]
        for t in (0, 1):
            on_ = [x[0] for x in look(g, t)["on"]]
            if run and len(set(on_)) < len(on_):
                out["dbl"][t] += 1
        if case in LONG and run and (not g.boxlist(0) and not g.boxlist(1)) and runs > 8:          # on through the periods into overtime, 40 s each
            if g.gsp() != rest_gsp:
                rest_gsp = g.gsp()
                g.set_clock(40)
            g.level((1, 1))
            if g.gsp() == 3:
                ot0 = ot0 or f
                if f > ot0 + 24 * 38:
                    break
        for t, i in gone if not isinstance(g, SN) else ():
            if run and any(x[0] == i for x in look(g, t)["on"]):
                bad["hurt on the ice", t] += 1
                if bad["hurt on the ice", t] == 1:
                    out["flags"].append(("hurt on the ice", t, i, g.clock(), f"{g.dst(t, i):04X}"))
        if run and g.clock() != last:
            last = g.clock()
            runs += 1
            s = [look(g, 0), look(g, 1)]
            row = [last] + [(q["tmap"], len(q["on"]), [(i, v & 0x7FF, v >> 12) for i, v in q["box"]], q["gk"]) for q in s] + [g.gsp(), px() if px else None]
            out["rows"].append(row)
            for t, q in enumerate(s):
                n = len([1 for _, v in q["box"] if v & 0x7FF and not v & 0x4000])
                who = [x[0] for x in q["on"]]
                fl = []
                if q["tmap"] == 1:                      # a penalty shot
                    continue
                if q["tmap"] != 6 - min(2, n):
                    fl.append("count wrong")
                if q["tmap"] > 6:
                    fl.append("count over 6")
                if len(who) != q["tmap"]:
                    fl.append("on the ice not the count")
                if len(set(who)) < len(who):
                    fl.append("double")
                if any(x in [i for i, _ in q["box"]] for x in who):
                    fl.append("boxed on the ice")
                if any(x[0] in (0, 1) and x[1] > 0 for x in q["on"]):
                    fl.append("goalie out of goal")
                for x in ("count wrong", "count over 6", "on the ice not the count", "double", "boxed on the ice", "goalie out of goal"):
                    bad[x, t] = bad[x, t] + 1 if x in fl else 0
                    if bad[x, t] == 3:
                        out["flags"].append((x, t, last, q["tmap"], len(who), [(i, f"{v:04X}") for i, v in q["box"]], [x[:2] for x in q["on"]]))
            # the cases' events
            if ordn and not did["ord"] and runs >= 2:
                sk = [k for k in range(6 * A, 6 * A + 6) if 1 <= g.pos(k) <= 5]
                g.call(sk[:1 if case == "ord2s" else int(case[3])])
                did["ord"] = runs
            nb = len(g.boxlist(A))
            if case == "ord2s" and nb == 1 and did["ord2"] == 0 and g.dst(A, g.boxlist(A)[0]) & 0x7FF < 105:
                g.call([next(k for k in range(6 * A, 6 * A + 6) if 1 <= g.pos(k) <= 5)])
                did["ord2"] = 1
            if three is None and (case == "real3goal" and nb >= 3 or ordn and nb >= int(case[3])):
                three = runs
            if three is not None and runs >= three + 10 and not did["goal"] and g.tmap(A) < g.tmap(1 - A) or case == "lonegoal" and runs >= 8 and not did["goal"] and g.tmap(A) < g.tmap(1 - A):
                did["goal"], did["goalside"], did["goalf"], armed = 1, A, f, g.score()
            if (case.startswith("goal") or case == "igoal") and not did["goal"] and runs >= 6:
                a, b = g.tmap(0), g.tmap(1)
                side = 1 if a > b else 0 if b > a else int(case == "goal2")     # the side scored on
                if case == "goal2" and a != b:
                    side = 1 - side
                sc = g.score()
                out["before_goal"] = dict(side=side, tmap=[a, b], box=[secs(g, 0), secs(g, 1)])
                did["goal"], armed = 1, sc
                did["goalside"], did["goalf"] = side, f
            if case in ("minors", "minors_last", "real3", "real3goal") and not did["minors"] and runs >= 4:
                sk = [k for k in range(6 * A, 6 * A + 6) if 1 <= g.pos(k) <= 5]
                g.call(sk[:2])
                did["minors"] = 1
                out["minors"] = [(A, g.idx(k)) for k in sk[:2]]
            if case.startswith(("lines", "inst-", "insame-")) and not did["lines"] and not did.get("linesat"):
                k, _, dly = (case.partition("-")[2] or "3").partition(".")
                if int(k) and g.dst(*target) & 0x7FF == int(k) or not int(k) and target[1] not in g.boxlist(target[0]):
                    did["linesat"] = f
            if did.get("linesat") and not did["lines"] and f >= did["linesat"] + int(dly or 0):
                change("by the box time")
        if armed is not None and g.score() == armed:
            bgn = ([g.tmap(0), g.tmap(1)], [secs(g, 0), secs(g, 1)], [c for c, k in g.penbuf() if k < 12 and c != 0x34 and c >= 0x10])
        if armed is not None and g.score() == armed and f < did["goalf"] + 400:
            if not did["first"] or (f - did["goalf"]) % 60 < 2:
                did["first"] += g.run_() and g.goal(did["goalside"], not did["first"])
        if armed is not None and g.score() != armed and "after_goal" not in out:
            g.e.run(20)
            f += 20
            out["after_goal"] = dict(score=g.score(), was=armed, tmap=[g.tmap(0), g.tmap(1)], box=[secs(g, 0), secs(g, 1)])
            S = 1 if g.score()[0] > armed[0] else 0                           # the side scored on
            cand = [(v & 0x7FF, n, i) for n, (i, v) in enumerate(bgn[1][S]) if not v & 0x4000 and v & 0x7FF]
            pp = bgn[0][1 - S] > bgn[0][S]
            exp = min(cand)[2] if pp and cand else None
            gone_ = [i for i, _ in bgn[1][S] if i not in g.boxlist(S)]
            out["goal"] = dict(side=S, pp=pp, pending=bgn[2], tmap=bgn[0], box=[[(i, f"{v:04X}") for i, v in b] for b in bgn[1]], exp=exp, left=gone_, after=[g.tmap(0), g.tmap(1)],
                               want=6 - min(2, len(cand) - (exp is not None)), word=f"{g.dst(S, exp):04X}" if exp is not None else None, hurt=(S, exp) in hurt,
                               kinds={str(i): "fighter" if (S, i) in fighters else "minor" for _, _, i in cand},
                               ok=gone_ == ([exp] if exp is not None else []) and g.tmap(S) == 6 - min(2, len(cand) - (exp is not None)))
        if case in ("minors", "minors_last") and "minors" in out and not did["cut"] and run and all(i in g.boxlist(A) for _, i in out["minors"]):
            for n, (_, i) in enumerate(out["minors"]):                        # the fight's end first (60, 70 left) or last (12, 20)
                g.setdst(A, i, g.dst(A, i) & 0xF800 | ((40, 50) if case == "minors" else (12, 20))[n])
            did["cut"] = 1
        if k0 is not None and not did["w"]:
            v = g.dst(*target)
            if not did["edge"] and target[1] in g.boxlist(target[0]) and v & 0x7FF == 1 and run:
                did["edge"] = f                                     # a game second is 24 frames: the end comes 24 after this
            if did["edge"] and f >= did["edge"] + 24 + k0:
                g.call([next(k for k in range(12) if g.pos(k) > 0)], g.WHISTLE)
                did["w"] = 1
                out["events"].append(("whistle called", g.clock(), f"{v:04X}"))
        done = not g.boxlist(0) and not g.boxlist(1) and runs > 8 and (not ordn or "goal" in out)
        if done and not pending and case not in LONG:
            tail += 1
            if not did["tw"] and tail >= (2400 if case.startswith(("lines", "change", "ins")) else 300) and run:
                g.call([next(k for k in range(12) if g.pos(k) > 0)], g.WHISTLE)
                did["tw"] = 1
            if tail > (4000 if case == "full" or case.startswith(("lines", "change", "ins")) else 900) and run and did["tw"] and restarts and f > did["settle"]:
                break
            if tail > 7000:
                break
    out["frames"] = f
    g.e.want_frame = False
    out["changes"] = changes
    out["own"] = [dict(who=k, **v) for k, v in own.items()]
    out["end"] = dict(box=[g.boxlist(0), g.boxlist(1)], tmap=[g.tmap(0), g.tmap(1)], on=[len(look(g, t)["on"]) for t in (0, 1)], run=g.run_(), gsp=g.gsp(),
                      hurt=[(t, i, f"{g.dst(t, i):04X}", g.out_for_game(t, i)) for t, i in hurt],
                      fighters=[(t, i, f"{g.dst(t, i):04X}") for t, i in fighters if (t, i) not in hurt])
    return out


def minors(rom, out):
    """Two ordinary minors at one whistle, one on each team; also two on one team and one on the other."""
    g = system(rom)(rom, 7, 1)
    wait(g, g.run_, 9000)
    for trial in range(6):
        wait(g, lambda: g.run_() and not g.boxlist(0) and not g.boxlist(1) and not g.penbuf(), 20000, lambda: g.want(False, None))
        g.set_clock(280)
        g.e.run(100 + 70 * trial)
        if not g.run_():
            continue
        sk = [[k for k in range(6 * t, 6 * t + 6) if 1 <= g.pos(k) <= 5] for t in (0, 1)]
        ks = [sk[trial % 2][0], sk[1 - trial % 2][0]] + ([sk[0][1]] if trial >= 4 else [])
        called = [(int(k >= 6), g.idx(k)) for k in ks]
        g.call(ks)
        wait(g, lambda: not g.run_(), 3000)
        wait(g, g.run_, 9000)
        g.e.run(30)
        s = [look(g, 0), look(g, 1)]
        row = dict(rom=Path(rom).stem, case="two minors" if trial < 4 else "two and one", called=called, tmap=[q["tmap"] for q in s], on=[len(q["on"]) for q in s], box=[[(i, f"{v:04X}") for i, v in q["box"]] for q in s])
        last = t0 = g.clock()
        ends = []
        bx = [g.boxlist(0), g.boxlist(1)]
        for _ in range(60 * 60 * 3):
            g.e.run(1, hold=["START"] if _ % 400 > 394 and not g.run_() else [])
            if _ % 60 == 0:
                g.cpu()
                g.want(False, None)
            for t in (0, 1):
                b = g.boxlist(t)
                for i in set(bx[t]) - set(b):
                    ends.append((t, i, t0 - g.clock(), g.tmap(0), g.tmap(1)))
                bx[t] = b
            if not bx[0] and not bx[1]:
                break
        row["ends"] = ends
        with open(out, "a") as fh:
            fh.write(json.dumps(row) + "\n")
        print(json.dumps(row), flush=True)
        lowload.breathe()


def level(row):
    """Game seconds until the two counts are level, played on from the box lists (None: never uneven)."""
    b = [[[i, v, fl] for i, v, fl in q[2] if v and not fl & 4] for q in row[1:3]]
    n = lambda: [min(2, len(x)) for x in b]
    if n()[0] == n()[1]:
        return None
    for sec in range(1, 4000):
        for x in b:
            run = 0
            for m in x:
                if m[2] & 1:
                    m[1] -= 1
                elif run < 2:
                    run += 1
                    m[1] -= 1
        b = [[m for m in x if m[1] > 0] for x in b]
        if n()[0] == n()[1]:
            return sec
    return None


def lowest(x):
    """GetLowestPen's own sum (scoreboard94.asm), a hurt player's time counted: what the clock should show."""
    S = 1 if x[1][0] < x[2][0] else 2
    short, pp = x[S], x[3 - S]
    d0 = d3 = 0
    for _, v, fl in short[2]:
        if v and not fl & 4:
            d2 = v - d3
            d0, d3 = d0 + d2, d2
    if pp[0] == 6:
        return d0
    d0 -= d3
    for _, v, fl in pp[2]:
        if v and not fl & 4:
            if d0 < v:
                return d0
            d0 += d3
            return d0
    return d0


def clock(files):
    """The Genesis power play clock (screen) against the game's own sum and against `level`, every second of play with uneven counts."""
    import gen_long_power_play_check as LP
    R = [r for f in files for r in map(json.loads, open(f)) if any(x[4] for x in r["rows"])]
    for r in R:
        for x in r["rows"]:
            one_ = [m for q in x[1:3] for m in q[2]]
            if x[4] and len(one_) == 1 and "0008000000080000" in x[4] and x[4].index("0008000000080000") + 2 < len(x[4]):
                i, v = x[4].index("0008000000080000"), one_[0][1]
                for j, c in ((i - 1, v // 60), (i + 1, v % 60 // 10), (i + 2, v % 10)):
                    if c in (5, 6):
                        LP.GLYPH.setdefault(x[4][j], str(c))
    C, ex = Counter(), {}
    for r in R:
        settled, prev = 0, None
        for x in r["rows"]:
            key = (x[1][0], x[2][0], [m[0] for m in x[1][2]], [m[0] for m in x[2][2]])
            settled = settled + 1 if key == prev else 0
            prev = key
            if settled < 4:
                continue
            w, s_ = level(x), LP.shown(x[4])
            hurt = any(m[2] & 1 for q in x[1:3] for m in q[2])
            k = "even" if w is None else "uneven"
            res = "no clock" if s_ is None else "right" if w is not None and abs(w - s_) <= 1 else "as the original's sum" if w is not None and abs(lowest(x) - s_) <= 1 else "wrong"
            C[k, "hurt" if hurt else "", res] += 1
            if (w is None) != (s_ is None) or res == "wrong":
                ex.setdefault((r["state"], r["tag"], r["case"], str([[(m[2], i) for i, m in enumerate(q[2])] for q in x[1:3]])), (x[0], "shown", s_, "level in", w, x[1], x[2]))
    print(dict(C))
    for k, v in list(ex.items())[:30]:
        print(k[:3], v)


def report(files):
    R = [json.loads(x) for f in files for x in open(f)]
    for rom in dict.fromkeys(r["rom"] for r in R):
        Q = [r for r in R if r["rom"] == rom]
        print("=====", rom, len(Q), "runs from", len({(r["tag"], r["state"]) for r in Q}), "fights")
        for hurt in (False, True):
            for case in dict.fromkeys(r["case"] for r in Q):
                q = [r for r in Q if r["case"] == case and bool(r["hurt"]) == hurt]
                if not q:
                    continue
                fl = Counter(x[0] for r in q for x in r["flags"])
                inst = sum(len(r["pens"]) > 2 for r in q)
                L = [x for r in q for x in r["left"]]
                F = [x for x in L if x["hurt"]]
                N = [x for x in L if x["fighter"] and not x["hurt"]]
                print(f"{case:12s} {'hurt' if hurt else 'nobody hurt':11s} {len(q)} runs ({inst} with an instigator) flags {dict(fl)}")
                if N:
                    print("     fighters out:", len(N), "himself on the ice", sum(x["same"] for x in N), "count +1", sum(x["tmap"] - (x["tmap0"] or 0) == 1 for x in N))
                if F:
                    print("     hurt, time over:", len(F), "one on for him", sum(len(x["came"]) == 1 for x in F), "himself", sum(x["same"] for x in F),
                          "word", dict(Counter(x["word"] for x in F)), "class for position", dict(Counter((c[2], "D" if c[1] in (1, 2) else "G" if c[1] == 0 else "F") for x in F for c in x["came"])),
                          "on the current line", dict(Counter(c[3] for x in F for c in x["came"])), "its man there", dict(Counter(c[0] == c[4] for x in F for c in x["came"])), "goalie pulled", sum(x["gk"] < 0 for x in F))
                G = [r["goal"] for r in q if "goal" in r]
                if G:
                    print("     goals", len(G), "right", sum(x["ok"] for x in G), "let out", dict(Counter(("none" if x["exp"] is None else "hurt fighter" if x["hurt"] else x["kinds"][str(x["exp"])]) for x in G)), [x for x in G if not x["ok"]][:2])
                e = Counter(h[3] for r in q for h in r["end"]["hurt"])
                if e:
                    print("     hurt men's words at the end: out for the game", dict(e))


if __name__ == "__main__":
    a = sys.argv[1:]
    lowload.gentle()
    if a[0] == "states":
        states(a[1], a[2], int(a[3]), "lines" in a[4:], "boxed" in a[4:], "hurt" in a[4:])
    elif a[0] == "clock":
        clock(a[1:])
    elif a[0] == "minors":
        minors(a[1], a[2])
    elif a[0] == "play":
        play(a[1], a[2], a[3], a[4:])
    else:
        report(a[1:])
