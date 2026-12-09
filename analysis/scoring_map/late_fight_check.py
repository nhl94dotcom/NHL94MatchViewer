"""NOSE4Web's "Late checks start fights" on NHL '95 and the SNES (2026-12-04; the NHL '94 Genesis one: gen_late_fight_check.py): the same skater's second check on the same
opponent in one stoppage starts a fight. Whole games, a pad's skater checking after each whistle; every landed check is kept in a ledger of our own (a burst that ends on an
opponent whose impact count rises or whose animation changes on that frame, the clock stopped), and each fight is held against it.

python late_fight_check.py play ROM OUT.jsonl SEED CAUSES PLANS [FLAG ...]      CAUSES and PLANS are lists (a,b,c), one after the other stoppage by stoppage
  causes  whistle (called in play) goal pen (a minor) horn (the period's clock run out) ps (a penalty shot) none (whatever the game brings)
  plans   near (A checks V twice, put beside him whenever he is far) pair (the same skating there, as a person would) one (a single check) again (the last stoppage's two, once more)
          victims (A checks V1 once, then V2) two (A checks V, then B does) goalie boxed (V just penalized) both (pads 1 and 2: A and V are people's) idle
  flags   lines (line changes on) tie (level into overtime) off (Fighting Off) after (SNES 2 MB / SA-1: After Whistle) once (the build has one fight a game) play (fights in play wanted too)
          stops=N (default 40) react=F (frames before the pad moves, default 0) nolate (the horn's checks start nothing: the SNES)
          plans seek / seekA (2026-12-09): wait (up to 600 frames) for a skater the game itself marks unavailable (pf2unav: going to the bench or box,
            injured); seek: the nearest opponent A checks him twice; seekA: he is A and checks the nearest opponent twice (cur["seek"]: when, who, pflags)
          unav=V|A (2026-12-09, NOSE4Web's injured-player fix: from 2 frames after the whistle the victim V or the checker A is kept unavailable,
            pf2unav: NHL '95 pflags2 +$63 bit 2, SNES pflags $1000, as setInjuryType and the bench / box assignments set it)
          Every landed check also records whether each of the two was unavailable then (hits_unav: [t, x, y, x unav, y unav]; on a fight's first frame or the next the fight's own marks show: leave those out).
python late_fight_check.py report OUT.jsonl ..."""
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fights_4on4_check as F  # noqa: E402
import lowload  # noqa: E402
import ot_4on4_check as O4  # noqa: E402

s16 = F.s16


class Game:
    def __init__(self, rom, seed, flags):
        self.g = g = O4.make(rom, seed, "lines" in flags, 0)
        self.sn, self.e = g.kind == "SN", g.e
        self.ok = (0x18, 0x1A) if self.sn else (1, 5)                          # the puck on pucknorm / punflip: late checks count
        if self.sn:
            self.opt = 1 if "off" in flags else 2 if "after" in flags else 0
            self.menu = g.m.sa1 or "2mb" in str(rom)                              # McMarkis's Fighting line: 0 On, 1 Off, 2 After Whistle
            if self.menu:
                real = g.cpu
                g.cpu = lambda: (real(), g.m.setw(0xE708, self.opt))
                g.cpu()
            self.struck = ()
            self.tab, self.ntab = (0x58A0 if g.m.sa1 else 0xFED0), 18
            self.burst = 0xF342 if not str(rom).count("2mb") and not g.m.sa1 else 0xE8E2 if g.m.sa1 else 0xE8D8          # SPAburst on the 1 MB, SA-1 and 2 MB builds
        else:
            import gen95_fight_check as B
            self.B = B
            self.e.setb(B.SETTING, 0 if "off" in flags else 1)
            self.tab, self.ntab, self.burst = 0xF75C, 28, 0x11AE
            self.struck = (0xDAC, 0xDDE)                                          # the checker after contact: a burst already touching him goes there within a frame

    def option(self):
        return (self.g.m.w(0xE708) if self.menu else None) if self.sn else self.e.b(self.B.SETTING)

    def table(self):
        if not self.sn:
            return bytes(self.e.b(self.tab + i) for i in range(self.ntab))
        buf = self.g.m.bw if self.g.m.sa1 else self.e.ram
        return bytes(buf[self.tab + i] for i in range(self.ntab))

    def flags(self, k):
        return self.g.m.w(0x1283 + 2 * k) if self.sn else self.e.b(self.g.rec(k) + 0x62) << 8 | self.e.b(self.g.rec(k) + 0x63)

    fights = lambda s, k: bool(s.flags(k) & (0x400 if s.sn else 1))
    boxed = lambda s, k: bool(s.flags(k) & (0x4000 if s.sn else 0x10))
    unav = lambda s, k: bool(s.flags(k) & (0x1000 if s.sn else 0x04))

    def set_unav(self, k):
        if self.sn:
            self.g.m.setw(0x1283 + 2 * k, self.g.m.w(0x1283 + 2 * k) | 0x1000)
        else:
            self.e.setb(self.g.rec(k) + 0x63, self.e.b(self.g.rec(k) + 0x63) | 0x04)
    impact = lambda s, k: s.g.m.w(0x0F23 + 2 * k) if s.sn else s.e.w(s.g.rec(k) + 0x32)
    other = lambda s, k: s.g.m.w(0x0F03 + 2 * k) if s.sn else s.e.w(s.g.rec(k) + 0x2E)
    anim = lambda s, k: s.g.m.w(0x11A3 + 2 * k) if s.sn else s.e.w(s.g.rec(k) + 0x58)
    ass = lambda s: s.g.m.w(0x0B99) if s.sn else s.e.b(0xB362 + 0x38 + s.e.w(0xB362 + 0x36))
    side_on = lambda s: bool(s.g.m.w(0x15DA) if s.sn else s.e.b(0xBEF2) & 0x80)
    who = lambda s, k: (int(k >= 6), s.g.idx(k))

    def vel(self, k):
        return (s16(self.g.m.w(0x0EC3 + 2 * k)), s16(self.g.m.w(0x0EE3 + 2 * k))) if self.sn else (s16(self.e.w(self.g.rec(k) + 0x28)), s16(self.e.w(self.g.rec(k) + 0x2A)))

    def place(self, k, x, y):
        for a, b, v in ((0x0D55, 0, x), (0x0DB7, 0x14, y)):
            if self.sn:
                self.g.m.setw(a + 2 * k, v & 0xFFFF)
            else:
                self.e.setw(self.g.rec(k) + b, v & 0xFFFF)

    def lay(self, pads):
        """pads {0 / 1: skater}; everyone else the computer's."""
        if self.sn:
            import snes_fight_pads_check as P
            P.lay(self.g.m, {p: (int(k >= 6), k) for p, k in pads.items()})
            return
        self.g.cpu()
        for p, k in pads.items():
            self.e.setw(0xBF4C + 2 * p, 1 + int(k >= 6))
            self.e.setw(0xBF44 + 2 * p, k)
            self.e.setb(self.g.rec(k) + 0x62, self.e.b(self.g.rec(k) + 0x62) | 8)

    def has(self, p):
        """Pad p's skater."""
        if self.sn:
            v = self.g.m.w(0x19EC + 2 * p)
            return v // 2 if v < 24 else None
        v = s16(self.e.w(0xBF44 + 2 * p))
        return v if 0 <= v < 12 and self.e.w(0xBF4C + 2 * p) else None

    def owner(self, k):
        """The pad a fighter answers to (SNES: playerpad; the pads' own skater words move on during a fight)."""
        if self.sn:
            v = self.g.m.w(0x19D4 + 2 * k)
            return v // 2 if v < 10 else None
        return next((p for p in (0, 1) if self.has(p) == k), None)

    def over(self):
        return bool(self.g.m.w(0x15D4) & 0x40 if self.sn else self.e.b(0xBEF0) & 0x40)


def steer(G, me, tg, t, hold, near):
    (mx, my), (tx, ty) = G.g.xy(me), G.g.xy(tg)
    if near and t % 40 == 2 and (tx - mx) ** 2 + (ty - my) ** 2 > 3600:
        G.place(me, tx + (-34 if tx > 0 else 34), ty)
        mx, my = G.g.xy(me)
    vx, vy = G.vel(me)
    dx, dy = tx - mx, ty - my
    ax, ay = dx - 10 * vx / 4096, dy - 10 * vy / 4096
    hold += ["RIGHT"] * (ax > 5) + ["LEFT"] * (ax < -5) + ["UP"] * (ay > 5) + ["DOWN"] * (ay < -5)
    if dx * dx + dy * dy < 1000 and t % 12 < 4:
        hold.append("A" if G.sn else "C")


def play(rom, out, seed, causes, plans, flags):
    lowload.gentle()
    opt = dict(x.split("=") for x in flags if "=" in x)
    flags = {x for x in flags if "=" not in x}
    want, react = int(opt.get("stops", 40)), int(opt.get("react", 0))
    G = Game(rom, seed, flags)
    g, e, rnd = G.g, G.e, random.Random(seed)
    name, n, f, live, cur, last, fought, stray = Path(rom).stem, 0, 0, 0, None, None, set(), 0
    prev, pa, older = [None] * 12, None, [None] * 12
    fh = open(out, "a")

    def write(r):
        fh.write(json.dumps(dict(rom=name, seed=seed, flags=sorted(flags), **r)) + "\n")
        fh.flush()

    was_f = []
    infight = None
    goalside = None
    horned = set()
    while n < want and f < 60 * 60 * 90:
        run, hold, hold2 = g.run_(), [], []
        now_f = [k for k in range(12) if G.fights(k)]
        if run:
            if cur is not None:
                live += 1
                if live == 6:                                                   # six frames into play: how it came back
                    q = [F.look(g, t) for t in (0, 1)]
                    cur.update(resumed=f - cur["f"], table_drop=any(G.table()), tmap=[x["tmap"] for x in q], on=[sum(p > 0 for _, p in x["on"]) for x in q],
                               gk=[x["gk"] for x in q], box=[x["box"] for x in q], option=G.option())
                    write(cur)
                    last, cur, n = cur, None, n + 1
            else:
                live += 1
            if f % 60 == 0 and live > 5:
                g.cpu()
            if "play" in flags:
                g.want(live > 30 and not g.boxlist(0) and not g.boxlist(1), None)
            if "tie" in flags and f % 30 == 0 and (n == 0 or causes[n % len(causes)] != "goal"):
                g.level()
            c = causes[n % len(causes)]
            if cur is None and live > 90 and not g.penbuf() and not O4.shot_state(g):
                if c == "whistle" and live == 100:
                    g.call([14], g.WHISTLE)
                elif c == "pen" and live == 100:
                    t = rnd.randrange(2)
                    g.call([rnd.choice([k for k in range(6 * t, 6 * t + 6) if 1 <= g.pos(k) <= 5])])
                elif c == "ps" and live == 100 and g.clock() > 20:
                    O4.penalty_shot(g, rnd.randrange(2))
                elif c == "goal" and (live % 60 < 2 if G.sn else live % 6 == 0):
                    goalside = rnd.randrange(2) if goalside is None else goalside
                    g.goal(goalside, live < 106 or not hasattr(g, 'net'))
                elif c == "horn" and live == 100:
                    g.set_clock(3)
            if live == 2400 and cur is None and c != "none":                     # the cause didn't take: the horn
                g.set_clock(3)
        else:
            if cur is None or cur.get("resumed"):
                live = 0
                buf, goalside = g.penbuf(), None
                if hasattr(g, 'net'):
                    del g.net
                cur = dict(n=n, f=f, gsp=g.gsp(), clock=g.clock(), cause=causes[n % len(causes)], plan=plans[n % len(plans)], calls=buf, score=g.score(),
                           hits=[], hits_unav=[], fights=[], pens=[], ass=[], tab=[], ps=False, fought=sorted(fought))
                A = V = B = V2 = None
            live = 0 if cur is None else live
            live = 0
            t = f - cur["f"]
            a = G.ass()
            if not cur["ass"] or cur["ass"][-1][1] != a:
                cur["ass"].append([t, a])
            tab = G.table()
            if (any(tab) or cur["tab"]) and (not cur["tab"] or cur["tab"][-1][1] != tab.hex()):
                cur["tab"].append([t, tab.hex()])
            cur["ps"] = cur["ps"] or O4.shot_state(g)
            pb = [list(x) for x in g.penbuf()]
            if not cur["pens"] or cur["pens"][-1][1] != pb:
                cur["pens"].append([t, pb])
            # the checks that landed: a skater's burst ended on an opponent this frame, an impact count up or the opponent's animation changed: a lunge over a man already down isn't one (the states as they stood the frame before)
            st = [(G.anim(k), G.boxed(k), g.pos(k), G.impact(k)) for k in range(12)]
            for x in range(12):
                y = (G.other(x) // 2 if G.sn else G.other(x)) if t else 99
                if y < 12 and (x < 6) != (y < 6) and prev[x] and prev[y] and (prev[x][0] == G.burst or st[x][0] in G.struck and prev[x][0] not in G.struck) and st[x][0] != G.burst and (G.impact(x) > prev[x][3] or G.impact(y) > prev[y][3] or st[y][0] != prev[y][0]):
                    (ax, ay), (bx, by) = g.xy(x), g.xy(y)
                    if (ax - bx) ** 2 + (ay - by) ** 2 < 1600:
                        cur["hits_unav"].append([t, x, y, G.unav(x), G.unav(y)])
                        cur["hits"].append([t, x, y, G.who(x), G.who(y), pa, [f"{st[x][0]:X}", f"{st[y][0]:X}"], [(older[q] or prev[q])[1] for q in (x, y)], [prev[x][2], prev[y][2]], G.side_on(), bool(was_f) and (infight is None or t - infight["t"] > 1), O4.shot_state(g), G.over(), tab.hex()[:24]])
            prev, pa, older = st, a, prev
            if now_f and not was_f:
                infight = dict(t=t, unav=[G.unav(k) for k in now_f], who=now_f, ids=[G.who(k) for k in now_f], anims=[f"{G.anim(k):X}" for k in now_f], ass=a, pads=[G.has(0), G.has(1)], kept=True, plan=[A, V], owners=[G.owner(k) for k in now_f])
                cur["fights"].append(infight)
                if len(now_f) == 2 and t > 2 and not any(h[0] >= t - 1 for h in cur["hits"]):          # the second check went straight into the fight
                    x, y = now_f if A is None or now_f[0] in (A, B) else now_f[::-1]
                    cur["hits"].append([t, x, y, G.who(x), G.who(y), pa, ["fight", ""], [(older[q] or prev[q])[1] for q in (x, y)], [5, 5], G.side_on(), False, O4.shot_state(g), G.over(), tab.hex()[:24]])
            if infight and now_f:
                infight["len"] = t - infight["t"]
                if cur["plan"] == "both" and any(G.owner(k) != q for k, q in zip(infight["who"], infight["owners"]) if k in now_f):
                    infight["kept"] = False
            # the plan
            plan = cur["plan"]
            if plan in ("seek", "seekA") and A is None and 2 <= t < 600:
                cand = [k for k in range(12) if 1 <= g.pos(k) <= 5 and G.unav(k)]
                if cand:
                    u = cand[0]
                    opp = [k for k in range(6 * (u < 6), 6 * (u < 6) + 6) if 1 <= g.pos(k) <= 5 and not G.boxed(k) and not G.unav(k)]
                    if opp:
                        o = min(opp, key=lambda k: sum((p - q) ** 2 for p, q in zip(g.xy(k), g.xy(u))))
                        A, V = (o, u) if plan == "seek" else (u, o)
                        B = V2 = None
                        cur.update(side=int(A >= 6), ids=[G.who(A), G.who(V)], slots=[A, V], seek=[t, G.who(u), f"{G.flags(u):04X}"])
            if t == 2 + react and plan not in ("idle", "seek", "seekA"):
                sk = lambda q, boxed=False: [k for k in range(6 * q, 6 * q + 6) if 1 <= g.pos(k) <= 5 and G.boxed(k) == boxed]
                side = n % 2 if plan != "again" else (last or {}).get("side", 0)
                d = lambda x, y: sum((p - q) ** 2 for p, q in zip(g.xy(x), g.xy(y)))
                c, v = sk(side), sk(1 - side)
                if plan == "goalie":
                    v = [k for k in range(6 - 6 * side, 12 - 6 * side) if g.pos(k) == 0]
                if plan == "boxed":
                    for q in (1 - side, side):
                        if sk(q, True):
                            side, v, c = 1 - q, sk(q, True), sk(1 - q)
                            break
                if plan == "again" and last and last.get("ids"):
                    c = [k for k in c if list(G.who(k)) == list(last["ids"][0])]
                    v = [k for k in v if list(G.who(k)) == list(last["ids"][1])]
                if c and v:
                    A, V = min(((x, y) for x in c for y in v), key=lambda p: d(*p))
                    rest = [k for k in c if k != A]
                    B = min(rest, key=lambda k: d(k, V)) if rest else None
                    rest = [k for k in v if k != V]
                    V2 = min(rest, key=lambda k: d(A, k)) if rest else None
                    cur.update(side=side, ids=[G.who(A), G.who(V)], slots=[A, V])
            if A is not None and not now_f and not cur["fights"] and t < 900 and not G.side_on() and g.pos(A) > 0 and (a in G.ok or plan == "goalie"):
                mine = lambda x, y: sum((h[1], h[2]) == (x, y) for h in cur["hits"])
                me, tg = A, V
                done = {"one": mine(A, V) >= 1, "again": mine(A, V) >= 1}.get(plan, False)
                if plan == "victims" and mine(A, V):
                    tg, done = V2, V2 is None or mine(A, V2) >= 1
                if plan == "two" and mine(A, V):
                    me, done = B, B is None or mine(B, V) >= 1
                if not done and tg is not None and g.pos(me) > 0 and (g.pos(tg) > 0 or plan == "goalie"):
                    G.lay({0: me, 1: tg} if plan == "both" else {0: me})
                    steer(G, me, tg, t, hold, plan != "pair")
                elif t % 30 == 0:
                    g.cpu()
            elif now_f and plan == "both":
                p = t // 12 % 3
                hold, hold2 = [["B", "C", "B"][p] if not G.sn else ["B", "B", "Y"][p]] if t % 12 < 4 else [], ["B"] if (t + 6) % 14 < 4 else []
            elif (t % 60 == 0 and t > 900) or (now_f and not plan == "both" and t % 60 == 0):
                g.cpu()
            if opt.get("unav") and A is not None and t >= 2 and not now_f and not cur["fights"]:
                q = V if opt["unav"] == "V" else A
                if q is not None and g.pos(q) > 0:
                    G.set_unav(q)
                    cur["unav_set"] = [G.who(q)]
            if t > 1000 and t % 300 > 294 and not now_f:
                hold = ["START"]
            if now_f:
                fought |= {G.who(k) for k in now_f}
            if t > 14000 or (t > 4500 and G.over()):
                cur["end"] = "game over" if G.over() else "STUCK"
                write(cur)
                break
        was_f = now_f
        if g.gsp() >= 3 and n >= want - 1 and "tie" in flags:
            pass
        e.run(1, **{"hold": hold, **({"hold2": hold2} if hold2 else {})})
        f += 1
        if f % 3600 == 0:
            lowload.breathe()
    write(dict(done=True, stops=n, frames=f, option=G.option(), optstart=getattr(G, "opt", None)))


def judge(r):
    """What the ledger says: the pair whose second check counted, and when. A check counts with the puck on pucknorm / punflip, off the side-on screen, no fight on, no goalie,
    nobody of the two penalized, in regulation, no penalty shot, the game not over."""
    sn = not r["rom"].startswith(("late95", "all_new"))
    okay = (0x18, 0x1A) if sn else (1, 5)
    c = Counter()
    if r["gsp"] > 2 or "off" in r["flags"] or sn and r["ps"]:
        return None, c
    for h in r["hits"]:
        t, x, y, ix, iy, a, an, box, pos, side, inf, ps, over, _ = h
        if a in okay and not any(box) and min(pos) > 0 and not side and not inf and not ps and not over and not (sn and r["clock"] == 0):
            c[(x, y)] += 1
            if c[(x, y)] == 2:
                once = "once" in r["flags"] and any(list(i) in [list(q) for q in r["fought"]] for i in (ix, iy))
                if not once:
                    return h, c
    return None, c


def report(files):
    rows = [json.loads(x) for fn in files for x in open(fn)]
    by = defaultdict(list)
    for r in rows:
        by[r["rom"]].append(r)
    for rom, R in by.items():
        S = [r for r in R if "n" in r]
        print(f"\n===== {rom}: {len(S)} stoppages in {sum('done' in r for r in R)} games; option words {Counter(str(r.get('option')) for r in S)}")
        tab, bad = defaultdict(Counter), []
        inst, plays = Counter(), Counter()
        fought, at = set(), None
        for r in S:                                                             # who has fought this game, from the fights' own pairs (a period number that falls: a new game)
            if at and (at[0] != (r["seed"], r["flags"]) or r["n"] <= at[1] or r["gsp"] < at[2]):
                fought = set()
            at = ((r["seed"], r["flags"]), r["n"], r["gsp"])
            r["fought"] = [list(i) for i in fought]
            fought |= {tuple(i) for x in r["fights"] for i in x["ids"]}
        for r in S:
            h, c = judge(r)
            fl = [x for x in r["fights"] if x["t"] > 2]
            k = (r["plan"], r["cause"] if r["gsp"] < 3 else "overtime")
            T = tab[k]
            T["stops"] += 1
            T["landed"] += len(r["hits"])
            T["pair twice"] += h is not None
            T["fight"] += bool(fl)
            for x in r["fights"]:
                minors = [p for p in r["pens"] if any(q[0] == (0x2E if not rom.startswith(("late95", "all_new")) else 0x2A) for q in p[1])]
                q = next((q for p in minors for q in p[1] if q[0] in (0x2A, 0x2E)), None) if minors else None
                kind = "late" if x["t"] > 2 else "in play"
                lead = None if q is None or not h else "checker's side" if (q[1] >= 6) == (h[1] >= 6) else "other side"
                inst[kind, "minor" if q else "none", lead] += 1
                codes = {y[0] for p in r["pens"] for y in p[1]}
                plays[kind, "majors", sum(1 for p in max((p[1] for p in r["pens"]), key=len) if p[0] in (0x26, 0x28, 0x2A, 0x2C))] += 1
            if bool(h) != bool(fl) or h and fl and {h[1], h[2]} != set(fl[0]["who"]):
                bad.append((r["seed"], r["n"], r["plan"], r["cause"], "gsp", r["gsp"], "clock", r["clock"], "ledger", h and h[:3], "fights", [(x["t"], x["who"]) for x in fl], "hits", [(q[0], q[1], q[2], q[5], q[7], q[8]) for q in r["hits"]][:6]))
            if r.get("end") and r["end"] != "game over":
                bad.append((r["seed"], r["n"], "STUCK", r["plan"], r["cause"]))
            if r.get("table_drop"):
                bad.append((r["seed"], r["n"], "table not clear at the drop"))
            if "on" in r and min(r["tmap"]) > 1 and any(o != m - (gk > 0 and 0) for o, m, gk in zip(r["on"], r["tmap"], r["gk"])) and any(abs(o - (m - 1)) > 0 for o, m in zip(r["on"], r["tmap"])):
                bad.append((r["seed"], r["n"], "on the ice", r["on"], "counts", r["tmap"], "goalies", r["gk"], [len(b) for b in r["box"]], "fight" if r["fights"] else ""))
        for k in sorted(tab):
            print(f"  {k[0]:8} {k[1]:9}", dict(tab[k]))
        print("  penalties for fights:", dict(inst), dict(plays))
        L = [x for r in S for x in r["fights"] if x["t"] > 2]
        if L:
            v = sorted(x["t"] for x in L)
            print(f"  late fights begin {v[0]}-{v[-1]} frames after the whistle (middle {v[len(v) // 2]}); longest stoppage {max(r.get('resumed', 0) for r in S)}; both pads kept", Counter(x["kept"] for r in S for x in r["fights"] if r["plan"] == "both"))
        w = [next((y[0] for y in r["ass"] if y[1] not in ((0x18, 0x1A) if not rom.startswith(("late95", "all_new")) else (1, 5))), None) for r in S if not r["fights"] and r["cause"] == "whistle"]
        w = sorted(x for x in w if x)
        if w:
            print(f"  an ordinary whistle's window (no fight): {w[0]}-{w[-1]} frames, middle {w[len(w) // 2]}")
        print("  MISMATCHES", len(bad))
        for b in bad[:25]:
            print("   ", *b)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
    elif sys.argv[1] == "play":
        play(sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5].split(","), sys.argv[6].split(","), sys.argv[7:])
    else:
        report(sys.argv[2:])
