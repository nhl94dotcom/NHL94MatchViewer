"""Person-aimed shots on two SNES ROMs (2026-12-22, NOSE4Web's shots-on-aim option): snes_map_run's job (the shooter
set at a spot with the puck, the goalie settled, then every aim of a wrist shot and a full slapshot, each from
`phases` moments x `seeds` release seeds, the game's own random draws; the goalie as in games with NHL94_SNES_GOALIES)
over a few spots at both nets: far (y 40 and 60: about 228 and 208 out, beyond 200, never perfect on retail) and
near (y 120, 160, 200: about 148, 108 and 68 out), x -60 to 60. Shot Power and Shot Accuracy 13 (the recorded SNES
median). Gentle (lowload, `workers` at once).

python snes_aims_check.py ROM OUT.json [phases seeds workers]     NHL94_SNES_ROM is set from ROM
python snes_aims_check.py report OUT.json ...                       goals by band, kind and aim"""
import json
import os
import sys
from collections import defaultdict

SPOTS_FAR, SPOTS_NEAR = (40, 60), (120, 160, 200)
XS = (-60, -30, 0, 30, 60)


def run(rom, out, phases, seeds, workers):
    os.environ["NHL94_SNES_ROM"] = rom
    from multiprocessing import Pool
    import snes_map_run as M
    jobs = [(net, x, y, phases, seeds) for net in ("top", "bottom") for y in SPOTS_FAR + SPOTS_NEAR for x in XS]
    res = {}
    with Pool(workers, initializer=M._init, initargs=(13, 13)) as pool:
        for key, cell in pool.imap_unordered(M.job, jobs):
            res[key] = cell
            print(key, sum(c["g"] for c in cell.values()), "goals of", sum(c["n"] for c in cell.values()), flush=True)
    open(out, "w").write(json.dumps(res))


def report(files):
    for f in files:
        res = json.load(open(f))
        t = defaultdict(lambda: [0, 0])
        for key, cell in res.items():
            net, x, y = key.split(",")
            band = "far (208-228 out)" if int(y) in SPOTS_FAR else "near (68-148 out)"
            for ka, c in cell.items():
                kind, aim = ka.split(",")
                for k in ((band, kind, "all"), (band, kind, aim), (band, kind, net)):
                    t[k][0] += c["g"]
                    t[k][1] += c["n"]
        print("==", f)
        for band in ("far (208-228 out)", "near (68-148 out)"):
            for kind in ("wrist", "slap"):
                g, n = t[(band, kind, "all")]
                by = " ".join(f"{a}:{t[(band, kind, a)][0]}/{t[(band, kind, a)][1]}" for a in map(str, range(9)))
                nets = " ".join(f"{s} {t[(band, kind, s)][0]}/{t[(band, kind, s)][1]}" for s in ("top", "bottom"))
                print(f"  {band} {kind:5}: goals {g} of {n} ({100 * g / max(1, n):.2f}%); {nets}; by aim {by}")


if __name__ == "__main__":
    if sys.argv[1] == "report":
        report(sys.argv[2:])
    else:
        a = sys.argv[3:]
        run(sys.argv[1], sys.argv[2], int(a[0]) if a else 24, int(a[1]) if len(a) > 1 else 4, int(a[2]) if len(a) > 2 else 2)
