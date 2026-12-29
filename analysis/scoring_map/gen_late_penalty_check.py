"""NOSE4Web's latePenalty (Genesis, 2026-12-29): a late check can start a fight with a player whose penalty is waiting; he skates to the box once, and the
player's other penalty and the instigator's are called with nobody skating, their time served by a teammate from the bench.

gen_late_fight_check's games (pad 1 checks a penalized visitor after the whistle), with a minor put on a visiting skater every SECS game seconds of play when
nobody has a penalty. Logged: every Penalty Summary entry (frame, screenshot), each skate to the box (the assignment asspenalty), every box word's change,
the box, tmap and skaters a game second at a time, PIM bytes.
  play ROM OUT.json SEED [FRAMES] [--goal] [--both] [--natural] [--secs=N] [--shots]
      --goal: a goal against the short team 15 game seconds into each power play; --both: every other minor on a home skater (nobody checks him);
      --natural: no minors put in (only the game's own); --inplay: nobody checks after whistles, every skater fights at a chance in play instead
  always ROM COPY               a scratch copy in which every fight in play calls an instigator (then: play COPY ... --natural --inplay)
  report OUT.json ... [-v]
python gen_late_penalty_check.py ..."""
import json
import sys
from pathlib import Path

import gen_late_fight_check as L
import gen_ot_check as G
import lowload

PENBUF_CODES = {"minor": 0x04}
TEAMS = (0xC6CE, 0xCA32)
NAMES = {0x26: "fighting", 0x28: "fighting*", 0x2A: "instigator", 0x0A: "misconduct", 0x14: "game misconduct"}


def penbuf():
    import gen_long_power_play_check as P
    return P.PENBUF, P.MINOR


class Run(L.Run):
    def __init__(self, rom, seed, goal, both, secs, shots, out, inplay=False):
        self.force_play = inplay
        super().__init__(rom, seed, "idle" if inplay else "pair", False, False, False, perlen=2, goal_every=secs or 10 ** 6)
        self.goal, self.both, self.shots, self.out = goal, both, shots, out
        self.buf, self.minor = penbuf()
        self.pim0 = self.pims()
        self.sums, self.walks, self.looks, self.forced, self.walking, self.pp, self.nshot = [], [], [], [], {}, 0, 0
        self.lastlook = None
        e = self.e
        run = e.run

        def watched(n=1, **k):
            for _ in range(n):
                run(1, **k)
                self.after()
        e.run = watched
        self.npen, self.t = len(self.pensum()), 0

    def pims(self):
        return [[self.e.b(TEAMS[t] + 0x102 + i) for i in range(26)] for t in (0, 1)]

    def busy(self):
        e = self.e
        return any(e.w(self.buf + 2 * i) for i in range(4)) or any(0 < L.s16(e.w(a + 0x66 + 2 * i)) for a in TEAMS for i in range(26))

    def force_goal(self):
        """(called for three frames every SECS game seconds of play) a minor, as AddPenalty leaves one"""
        e = self.e
        if self.busy() or e.w(L.CLOCK) < 60:
            return
        t = 0 if self.both and len(self.forced) % 2 else 1
        sk = [k for k in range(6 * t, 6 * t + 6) if 1 <= self.pos(k) <= 5 and not e.b(self.rec(k) + 0x63) & 0x12]
        if not sk:
            return
        k = sk[(len(self.forced) * 3 + self.f) % len(sk)]
        e.setw(self.buf, self.minor << 8 | k)
        e.setb(0xC300, e.b(0xC300) | 2 << t)
        e.setb(self.rec(k) + 0x63, e.b(self.rec(k) + 0x63) | 0x10)
        self.forced.append(dict(f=self.t, team=t, idx=e.b(self.rec(k) + 0x66)))

    def after(self):
        e = self.e
        self.t += 1
        if self.force_play:                         # the fight rating: high in play, none at a stoppage
            for k in range(12):
                e.setb(self.rec(k) + 0x74, 0 if e.b(L.GMODE) & 1 else 14)
                e.setb(self.rec(k) + 0x62, e.b(self.rec(k) + 0x62) & ~8)
            e.setw(L.CONT1, 0)                  # both teams the computer's
        n = len(self.pensum())
        if n > self.npen:
            for q in self.pensum()[self.npen:]:
                self.sums.append(dict(f=self.t, clock=e.w(L.CLOCK), stopped=e.b(L.GMODE) & 1, **q))
            self.npen = n
            self.nshot = self.t + 60
        if self.shots and self.t == self.nshot:
            e.screenshot(self.out.with_name(f"{self.out.stem}_{len(self.sums):02d}.png"))
        for k in range(12):
            r = self.rec(k)
            a = e.b(r + 0x38 + min(e.w(r + 0x36), 12)) == 0x0C
            if a and k not in self.walking:
                self.walking[k] = (self.t, self.key(k), e.b(r + 0x66))
            elif not a and k in self.walking:
                f, key, idx = self.walking.pop(k)
                self.walks.append(dict(f=f, end=self.t, team=k // 6, idx=idx))
        if e.b(L.SCREEN) or tuple(e.b(a) for a in G.TEAMS) != self.teams:
            return
        st, c = e.b(L.GMODE) & 1, e.w(L.CLOCK)
        if (st, c) != self.lastlook:
            self.lastlook = (st, c)
            tm = []
            for t in (0, 1):
                a = TEAMS[t]
                q = self.team_state(t)
                lst = []
                for j in range(25):
                    p = e.b(a + 0x9A + j)
                    if p & 0x80:
                        break
                    lst.append(p // 2)
                tm.append(dict(tmap=q["tmap"], n=len(q["on"]), on=[o[2] for o in q["on"]], box={i: f"{v:04X}" for i, v in q["box"].items()}, list=lst))
            self.looks.append(dict(f=self.t, st=st, c=c, t=tm))
            short = [t for t in (0, 1) if tm[t]["tmap"] < tm[1 - t]["tmap"]]
            self.pp = self.pp + 1 if short and not st else 0
            if self.goal and self.pp == 15:
                s = short[0]
                gk = next((k for k in range(6 * s, 6 * s + 6) if self.pos(k) == 0), None)
                if gk is not None:
                    y = 245 if self.xy(gk)[1] > 0 else -245
                    for o in range(12):
                        if self.pos(o) == 0:
                            e.setw(self.rec(o), 120)
                            e.setw(self.rec(o) + 0x14, (-200 if y > 0 else 200) & 0xFFFF)
                    for a, v in ((0, 3), (0x14, y), (0x18, 0), (0x28, 0), (0x2A, 6000 if y > 0 else -6000), (0x5E, 0)):
                        e.setw(L.PUCK + a, v & 0xFFFF)
                    e.setb(L.PUCK + 0x60, 0xFF)


def play(rom, out, seed, *a):
    frames = int(next((x for x in a if x.isdigit()), 26000))
    secs = next((int(x[7:]) for x in a if x.startswith("--secs=")), 25)
    r = Run(rom, int(seed), "--goal" in a, "--both" in a, 0 if "--natural" in a else secs, "--shots" in a, Path(out), "--inplay" in a)
    d = r.go(frames)
    Path(out).write_text(json.dumps(dict(rom=Path(rom).name, args=a, sums=r.sums, walks=r.walks, looks=r.looks, forced=r.forced, stops=d["stops"], frames=r.t,
                                         pim=[[y - x for x, y in zip(*p)] for p in zip(r.pim0, r.pims())], stuck=bool(d["open"] and d["open"].get("stuck")))))


def always(rom, out):
    """A scratch copy in which every fight in play calls an instigator: the roll (HV counter & 3, not the random seed) always passes, and the
    setting "always after the whistle" (which calls none in play) does in play too."""
    b = bytearray(Path(rom).read_bytes())
    at = 0x2004DA
    if b[at + 8:at + 10] == bytes.fromhex("3039"):
        b[at + 18:at + 22] = bytes.fromhex("4e714e71")
    if b[at:at + 2] == bytes.fromhex("4eb9"):
        h = int.from_bytes(b[at + 2:at + 6], "big")
        k = b.find(bytes.fromhex("08380000c2ea67"), h, h + 24)
        if k > 0:
            b[k + 6:k + 8] = bytes.fromhex("4e71")
    s = sum(int.from_bytes(b[k:k + 2], "big") for k in range(0x200, len(b), 2)) & 0xFFFF
    b[0x18E:0x190] = s.to_bytes(2, "big")
    a = Path(rom).read_bytes()
    Path(out).write_bytes(b)
    print(Path(out).name, "changed at", [hex(i) for i in range(0x190, len(a)) if a[i] != b[i]])


def report(*files):
    v = "-v" in files
    tot, bad = {}, []

    def add(k, n=1):
        tot[k] = tot.get(k, 0) + n
    for p in files:
        if p == "-v":
            continue
        d = json.loads(Path(p).read_text())
        name = f"{Path(p).stem}"
        add("stoppages", len(d["stops"]))
        add("stuck", d["stuck"])
        looks = d["looks"]
        # stoppages by the summary's frames: groups of entries with the clock stopped at one time
        groups = []
        for s in d["sums"]:
            if groups and groups[-1][0]["clock"] == s["clock"] and s["f"] - groups[-1][-1]["f"] < 4000:
                groups[-1].append(s)
            else:
                groups.append([s])
        for g in groups:
            f0, f1 = g[0]["f"], g[-1]["f"]
            res = next((q for q in looks if q["f"] > f1 and not q["st"]), None)
            walks = [w for w in d["walks"] if f0 - 5 <= w["f"] <= (res["f"] if res else 10 ** 9)]
            fighters = {(s["team"], s["idx"]) for s in g if s["code"] in (0x26, 0x28)}
            who = {}
            for s in g:
                who.setdefault((s["team"], s["idx"]), []).append(NAMES.get(s["code"], f"{s['code']:02X}"))
            two = [k for k in fighters if len([c for c in who[k] if c not in ("instigator", "misconduct", "game misconduct")]) > 1]
            inst = [s for s in g if s["code"] == 0x2A]
            add("groups")
            kind = ("fight, a fighter with a waiting penalty" if two else "fight" if fighters else "no fight") + (", instigator" if inst else "")
            add(kind)
            per = {}
            for w in walks:
                per[w["team"], w["idx"]] = per.get((w["team"], w["idx"]), 0) + 1
            gaps = [b["f"] - a["f"] for a, b in zip(g, g[1:])]
            line = f"{name} clock {g[0]['clock']}: " + " -> ".join(f"{'HV'[s['team']]}{s['idx']} {NAMES.get(s['code'], hex(s['code']))}" for s in g) + f" | walks {({'HV'[t] + str(i): n for (t, i), n in per.items()})}, gaps {gaps}"
            if fighters:
                for k in fighters:
                    if per.get(k, 0) != 1:
                        bad.append(f"{line}: fighter {k} walked {per.get(k, 0)} times")
            for k, n in per.items():
                if k not in who:
                    add("walked without a penalty of his own (a teammate serving)")
            if res:
                for t in (0, 1):
                    q = res["t"][t]
                    if q["n"] != q["tmap"]:
                        near = [x["t"][t] for x in looks if res["f"] < x["f"] < res["f"] + 200]
                        if not any(x["n"] == x["tmap"] for x in near):
                            bad.append(f"{line}: at the restart {q['n']} on for tmap {q['tmap']} team {t}")
                    if len(set(q["on"])) < len(q["on"]) or len(set(q["list"])) < len(q["list"]):
                        bad.append(f"{line}: twice on the ice or in the box list: {q}")
                    if set(q["on"]) & {int(i) for i in q["box"]}:
                        bad.append(f"{line}: on the ice and in the box: {q}")
                line += f" | restart: home {res['t'][0]['tmap']} box {res['t'][0]['box']}, visitors {res['t'][1]['tmap']} box {res['t'][1]['box']}"
            if v:
                print(line)
        # in play: skaters against tmap, lists, stuck box times
        odd = 0
        for a, b in zip(looks, looks[1:]):
            for t in (0, 1):
                q = b["t"][t]
                odd += not b["st"] and not a["st"] and q["n"] != q["tmap"] and a["t"][t]["n"] == q["n"]
                for i, w in q["box"].items():
                    x = a["t"][t]["box"].get(i)
                    if x and not b["st"] and not a["st"] and a["c"] - b["c"] == 1 and (int(x, 16) & 0x7FF) == (int(w, 16) & 0x7FF) and int(w, 16) & 0x7FF:
                        add("game seconds a box clock stood still")
                if len(set(q["on"])) < len(q["on"]) or len(set(q["list"])) < len(q["list"]):
                    add("looks with a player twice on the ice or in the list")
        add("game seconds with the wrong number of skaters", odd)
        add("game seconds in play", sum(not x["st"] for x in looks))
    print(json.dumps(tot, indent=1))
    print(len(bad), "problems")
    for b in bad[:14]:
        print("  ", b[:520])


if __name__ == "__main__":
    lowload.gentle()
    {"play": play, "always": always, "report": report}[sys.argv[1]](*sys.argv[2:])
