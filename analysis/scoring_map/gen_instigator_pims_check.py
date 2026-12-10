"""NOSE4Web's "instigator minutes to the fighter" (instigatorPims, 2026-12-07, commit 34bc071) and the fight limit's 10
PIMs (Genesis, NHL 94 and GLHL). chaos's patch calls the instigator penalty (PenInst $2A) on a teammate on the ice, who
serves it and gets its minutes. With the option, the teammate still serves it but the minutes, the penalty summary's
player and the referee's call go to the fighter who started the fight: the call ($20052A) puts the fighter's roster
place + 1 in a byte at $FFF7A0 + the teammate's SCnum; .Sa $122F2 swaps the fighter in for a $2A entry, .Sa $12306
sets d0 back to the teammate's for the box. At the fight limit (counts $FFF760 + roster index, + $20 for the
visitors), 10 PIMs go to the team's tmPenmin (+8) and the player's byte at +$102 + roster index, with no summary entry
(dd1b331, 2026-12-07: also the team's tmPenalties (+6) + 1 and a PenSum entry, code $14 "Game Misconduct", 10 minutes;
the ledger keeps tmPenalties, each entry's time word and raw code, and the last entry when a full log overwrites it).

Plays gen_late_fight_check.Run (late checks after the whistle start fights; `both` two at one stoppage; `idle` with
--force14 fights in play) and keeps a ledger: every frame on which a player's PIM byte (team block + $102 + roster
index), a team's tmPenmin, the penalty summary, a team's box (tmpdst words), the $FFF7A0 table or the fight counts
change, with who is fighting. Every frame's play state (the twelve objects' positions and animations, the puck, both
teams' tmap and tmpdst words, clock, period, score, gmode) is hashed into OUT.hash, so two ROMs played on the same seed
can be compared frame by frame: a build whose only change is who gets the minutes plays the same game as its base.

python gen_instigator_pims_check.py ROM OUT.json FRAMES SEED MODE [gen_late_fight_check's flags]
    [--preset=F,I]   (every skater's fight count F and instigator count I ($FFF7F0 + roster index, + $20 visitors;
    NOSE4Web's 2026-12-09 builds) set once in the first period's play: forced second / third fights and instigators)
python gen_instigator_pims_check.py report BASE.json BUILD.json [...]   (pairs: base, build, base, build ...)"""
import hashlib
import json
import sys
from pathlib import Path

import gen_ot_check as G
import lowload
from gen_late_fight_check import Run, PEN_NAMES, s16

TEAM = (0xC6CE, 0xCA32)
F7A0, COUNTS = 0xF7A0, 0xF760
NCOUNTS = 0xD0   # $FFF760-$FFF82F: fight counts $F760, fightMisconduct's marks $F7B0, instigator counts $F7F0 (2026-12-09 builds)


class Ledger(Run):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.events, self.hashes, self.frame = [], bytearray(), 0
        self.last = self.snap()
        orig = self.e.run

        def run(n=1, **kw):
            for _ in range(n):
                orig(1, **kw)
                self.watch()
        self.e.run = run

    def snap(self):
        e = self.e
        return dict(
            pim=[[e.b(TEAM[t] + 0x102 + i) for i in range(26)] for t in (0, 1)],
            penmin=[e.w(TEAM[t] + 8) for t in (0, 1)],
            box=[[e.w(TEAM[t] + 0x66 + 2 * i) for i in range(26)] for t in (0, 1)],
            npen=e.w(0xC5DC) // 4,
            npens=[e.w(TEAM[t] + 6) for t in (0, 1)],
            lastpen=[e.b(0xC5DE + max(0, e.w(0xC5DC) - 4) + j) for j in range(4)],
            f7a0=[e.b(F7A0 + i) for i in range(12)],
            counts=[e.b(COUNTS + i) for i in range(NCOUNTS)])

    def state_hash(self):
        e, r = self.e, self.e.ram
        h = hashlib.blake2b(digest_size=4)
        for k in range(16):                           # 12 players, nets, puck, shadow: X, Y, Z, frame, anim
            a = 0xB04A + 0x80 * k
            h.update(bytes(r[a:a + 0x1C]))
            h.update(bytes(r[a + 0x58:a + 0x5A]))
        for t in (0, 1):
            h.update(bytes(r[TEAM[t] + 0x24:TEAM[t] + 0x28]))          # tmap, goalie
            h.update(bytes(r[TEAM[t] + 0x66:TEAM[t] + 0x66 + 52]))     # tmpdst
        for a in (0xC466, 0xC468, 0xC6DA, 0xCA3E, 0xC2EA):
            h.update(bytes(r[a:a + 2]))
        return h.digest()

    preset = None          # (fight count, instigator count) written once for every skater at the first frame of play

    def watch(self):
        e = self.e
        self.frame += 1
        if self.preset and e.b(0xFFF7) == 0 and e.w(0xC466) == 0 and e.w(0xC468) < 299:
            for t in (0, 1):
                for i in range(26):
                    e.setb(COUNTS + 0x20 * t + i, self.preset[0])
                    e.setb(0xF7F0 + 0x20 * t + i, self.preset[1])
            self.preset = None
            self.last = self.snap()
        self.hashes += self.state_hash()
        if tuple(e.b(x) for x in G.TEAMS) != self.teams:
            return                                    # an intermission highlight of another game: its own stat blocks
        now = self.snap()
        if now == self.last:
            return
        ev = dict(f=self.frame, period=e.w(0xC466) + 1, clock=e.w(0xC468), gmode=e.b(0xC2EA), npen=now["npen"],
                  fighting=[dict(slot=k, team=int(k >= 6), idx=e.b(self.rec(k) + 0x66)) for k in range(12)
                            if e.b(self.rec(k) + 0x63) & 1])
        L = self.last
        for t in (0, 1):
            d = {i: now["pim"][t][i] - L["pim"][t][i] for i in range(26) if now["pim"][t][i] != L["pim"][t][i]}
            if d:
                ev.setdefault("pim", {})[t] = d
            if now["penmin"][t] != L["penmin"][t]:
                ev.setdefault("penmin", {})[t] = [L["penmin"][t], now["penmin"][t]]
            b = {i: [f"{L['box'][t][i]:04X}", f"{now['box'][t][i]:04X}"] for i in range(26) if now["box"][t][i] != L["box"][t][i]}
            if b:
                ev.setdefault("box", {})[t] = b
            ev.setdefault("tmap", {})[t] = e.w(TEAM[t] + 0x24)
        for t in (0, 1):
            if now["npens"][t] != L["npens"][t]:
                ev.setdefault("npens", {})[t] = [L["npens"][t], now["npens"][t]]
        if now["npen"] == L["npen"] and now["lastpen"] != L["lastpen"]:
            ev["lastpen"] = [L["lastpen"], now["lastpen"]]            # the log full: its last entry overwritten
        if now["npen"] != L["npen"]:
            ev["pens"] = [dict(code=c & 0x7F, name=PEN_NAMES.get(c & 0x7F, hex(c & 0x7F)), team=c >> 7, idx=e.b(0xC5DC + 2 + 4 * i + 3),
                               time=e.w(0xC5DC + 2 + 4 * i), raw=c)
                          for i in range(L["npen"], min(now["npen"], 60)) for c in [e.b(0xC5DC + 2 + 4 * i + 2)]]
        if now["f7a0"] != L["f7a0"]:
            ev["f7a0"] = [L["f7a0"], now["f7a0"]]
        if now["counts"] != L["counts"]:
            ev["counts"] = {i: [L["counts"][i], now["counts"][i]] for i in range(NCOUNTS) if now["counts"][i] != L["counts"][i]}
        self.events.append(ev)
        self.last = now


def play():
    rom, out, FR, seed, mode = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
    flags = set(sys.argv[6:])
    opt = next((int(x.split("=", 1)[1], 16) for x in flags if x.startswith("--optfight=")), 0xF080)
    lowload.gentle()
    out.parent.mkdir(parents=True, exist_ok=True)
    r = Ledger(rom, seed, mode, "--lines" in flags, "--ends" in flags, "--force14" in flags, optfight=opt,
               force_always="--force14-always" in flags)
    pre = next((x.split("=", 1)[1] for x in flags if x.startswith("--preset=")), None)
    if pre:
        r.preset = tuple(int(v) for v in pre.split(","))
    res = r.go(FR)
    res.update(rom=Path(rom).name, seed=seed, mode=mode, flags=sorted(flags), ledger=r.events,
               final_pim=r.last["pim"], final_penmin=r.last["penmin"], final_counts=r.last["counts"])
    out.write_text(json.dumps(res, indent=0))
    out.with_suffix(".hash").write_bytes(bytes(r.hashes))


def stoppage_of(d, f):
    return next((st for st in d["stops"] if st["f"] <= f <= st["f"] + st.get("resumed_at", 10 ** 6)), None)


def analyse(d, limit=None):
    """The ledger read for the checks: each instigator call (summary player, the fighters of his team at that stoppage,
    the checker who started it in pair / both modes, who got the minutes, who went to the box and how long he stayed,
    the $FFF7A0 table, both teams' tmap while he sat), PIMs with no summary entry, and the totals."""
    L = d["ledger"]
    calls, unattributed, fights_at = [], [], {}
    for ev in L:
        if ev["fighting"]:
            st = stoppage_of(d, ev["f"])
            fights_at.setdefault(st["f"] if st else ("play", ev["f"] // 600), set()).update((x["team"], x["idx"]) for x in ev["fighting"])
    f7a0_last = None
    for i, ev in enumerate(L):
        if ev.get("f7a0"):
            f7a0_last = (ev["f"], ev["f7a0"][1])
        named = {(p["team"], p["idx"]) for p in ev.get("pens", [])}
        for t, dd in ev.get("pim", {}).items():
            for idx, dv in dd.items():
                if (int(t), int(idx)) not in named:
                    unattributed.append(dict(f=ev["f"], team=int(t), idx=int(idx), delta=dv, period=ev["period"], clock=ev["clock"],
                                             full=ev.get("npen", 0) >= 59, counts=ev.get("counts")))
        for p in ev.get("pens", []):
            if p["code"] != 0x2A:
                continue
            st = stoppage_of(d, ev["f"])
            key = st["f"] if st else ("play", ev["f"] // 600)
            fighters = sorted(idx for t, idx in fights_at.get(key, ()) if t == p["team"])
            checkers = []
            if st:
                for h in st.get("hits", []):
                    side = h["home"] if p["team"] == 0 else h["away"]
                    checkers += [w["key"] & 0x3F for w in side]
            t = p["team"]
            boxed = [int(idx) for idx, (a, b) in ev.get("box", {}).get(str(t), {}).items() if int(b, 16) < 0x8000 and int(a, 16) >= 0x8000]
            stay, tm = None, []
            for b in boxed:                    # how long the boxed one sat, and both teams' tmap meanwhile (in play)
                for ev2 in L[i + 1:]:
                    v = ev2.get("box", {}).get(str(t), {}).get(str(b))
                    if ev2["gmode"] & 1 == 0 and "tmap" in ev2:
                        tm.append((ev2["tmap"]["0"] if "0" in ev2["tmap"] else ev2["tmap"][0], ev2["tmap"]["1"] if "1" in ev2["tmap"] else ev2["tmap"][1]))
                    if v and int(v[1], 16) >= 0x8000:
                        stay = ev2["f"] - ev["f"]
                        break
            calls.append(dict(f=ev["f"], period=ev["period"], clock=ev["clock"], team=t, summary=p["idx"], fighters=fighters,
                              checkers=sorted(set(checkers)), pim={int(k): v for k, v in ev.get("pim", {}).get(str(t), {}).items()},
                              boxed=boxed, stay=stay, tmap=tm, f7a0=f7a0_last, stop=key))
    return dict(calls=calls, unattributed=unattributed, penmin=d["final_penmin"], pim_sum=[sum(v) for v in d["final_pim"]],
                counts={i: v for i, v in enumerate(d["final_counts"]) if v},
                pens={}, fights=sum(len(st.get("fights", [])) for st in d["stops"]))


def report(paths):
    from collections import Counter
    for p in paths:
        d = json.loads(Path(p).read_text())
        a = analyse(d)
        allp = Counter(x["name"] for ev in d["ledger"] for x in ev.get("pens", []))
        print(f"\n== {Path(p).stem}: {len(d['stops'])} stoppages, {a['fights']} fights; penalties {dict(allp)}; team PIM {a['penmin']} "
              f"(player bytes {a['pim_sum']}); fight counts {a['counts']}")
        per_stop = Counter(str(c["stop"]) for c in a["calls"])
        for c in a["calls"]:
            gets = [k for k, v in c["pim"].items()]
            verdict = ("to fighter" if c["summary"] in c["fighters"] else "to teammate")
            served = "fighter" if set(c["boxed"]) & set(c["fighters"]) else ("teammate" if c["boxed"] else "nobody new")
            sh = Counter(f"{x[0]}v{x[1]}" for x in c["tmap"])
            print(f"  P{c['period']} {c['clock']:3d} team {c['team']}: summary {c['summary']} ({verdict}), fighters {c['fighters']}, "
                  f"checkers {c['checkers']}, PIM {c['pim']}, boxed {c['boxed']} ({served}), stay {c['stay']} frames, "
                  f"tmap {dict(sh.most_common(3))}, F7A0 {c['f7a0']}, calls at this stoppage {per_stop[str(c['stop'])]}")
        for u in a["unattributed"]:
            print(f"  PIM without a summary entry: P{u['period']} {u['clock']} team {u['team']} idx {u['idx']} {u['delta']:+d}"
                  + (" (summary full)" if u["full"] else "") + (f" counts {u['counts']}" if u["counts"] else ""))


if __name__ == "__main__":
    report(sys.argv[2:]) if sys.argv[1] == "report" else play()
