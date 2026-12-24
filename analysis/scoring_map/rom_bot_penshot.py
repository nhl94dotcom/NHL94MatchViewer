"""Penalty shots by the ROM bot (docs/ROM_BOT_PLAN.md, ROM Bot 2), in the harness: the Home skater fouled on a breakaway, the
bot's Python twin on pad 1 shooting; the same moment and seed for every version and goalie. Goalies: cpu (the computer's),
idle (a person's, nothing pressed), bot (the ROM bot's own goalie play on pad 2).

python rom_bot_penshot.py play FIRST N OUT.jsonl [TWIN.py ...]     (more twins, e.g. an earlier rom_bot_brain.py)
python rom_bot_penshot.py report OUT.jsonl ..."""
import importlib.util
import json
import random
import sys
from collections import Counter


def play(first, n, path, twins):
    import lowload
    import ps_fixes_test as F
    import ps_table_test as P
    import rom_bot_brain as W
    from bot_scenario import LIVE_STATES, live_state
    from emu import Emu
    from paths import WORK
    lowload.gentle()
    mods = {"now": W}
    for i, p in enumerate(twins):
        spec = importlib.util.spec_from_file_location(f"twin{i}", p)
        mods[f"twin{i}"] = m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
    e, out = Emu(str(WORK / "nhl94_retail.bin")), open(path, "a")
    bases = [live_state(e, j) for j in range(LIVE_STATES)]
    for i in range(first, first + n):
        r = random.Random(7000 + 31 * i)
        P.AWAY = False
        if F.award(e, bases[i % LIVE_STATES], r) is None:
            continue
        st, seed = e.serialize(), r.getrandbits(32) | 1
        for goalie in ("cpu", "idle", "bot"):
            for name, m in mods.items():
                e.unserialize(st)
                e.setw(0xC328, 1)
                e.setw(0xC32A, 0 if goalie == "cpu" else 2)
                if F.run_until(e, lambda: e.w(P.BA_PS_FLAGS) & F.UNDERWAY, 3000) is None:
                    continue
                e.setl(0xD066, seed)
                bot, keeper, sc, end = m.RomBot(0), W.RomBot(1) if goalie == "bot" else None, e.w(0xC6DA), 0
                ph = Counter()
                for f in range(1500):
                    e.run(1, hold=bot.step(e), hold2=keeper.step(e) if keeper else [])
                    ph[bot.brain.phase] += 1
                    if e.w(0xC6DA) != sc or not e.w(P.BA_PS_FLAGS) & F.UNDERWAY:
                        break
                e.run(40)
                out.write(json.dumps(dict(i=i, goalie=goalie, twin=name, goal=int(e.w(0xC6DA) > sc), f=f, phases=dict(ph),
                                          shots=[q["kind"] for q in bot.log if q["ev"] == "shot"])) + "\n")
                out.flush()
        lowload.breathe()


def report(files):
    q = {(d["goalie"], d["twin"], d["i"]): d for f in files for d in map(json.loads, open(f))}
    for g in ("cpu", "idle", "bot"):
        for t in sorted({k[1] for k in q}):
            v = [d for k, d in q.items() if k[:2] == (g, t)]
            if v:
                by = Counter((d["shots"] or ["none"])[0] for d in v)
                ok = Counter((d["shots"] or ["none"])[0] for d in v if d["goal"])
                print(f"goalie {g:4s} {t:6s} {len(v)} shots, goals {sum(d['goal'] for d in v)} ({100 * sum(d['goal'] for d in v) / len(v):.0f}%); first shot:",
                      ", ".join(f"{a} {ok[a]} of {n}" for a, n in by.most_common()))


if __name__ == "__main__":
    a = sys.argv
    play(int(a[2]), int(a[3]), a[4], a[5:]) if a[1] == "play" else report(a[2:])
