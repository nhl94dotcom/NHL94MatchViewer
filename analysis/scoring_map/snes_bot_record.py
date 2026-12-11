"""The SNES bot's games recorded and converted as people's are (2026-12-11, the user: the SNES bot's defence against
people's, "maximize goals scored and minimize goals allowed at the same time", never by stalling). snes_bot_run.game
played as it is (the bot on pad 1 against the computer, the same games by number: paired with snes_bot_run's runs),
and from the end of its setup every frame a sample of snes.BLOCKS as cvc_record keeps them, a full RAM snapshot every
10 s, capture.json; then tools/export_match.py makes the match file. The bot's options from snes_bot_run's switches
(NHL94_SNES_SDEKE=0 ...). One game a process, gentle (lowload).

python snes_bot_record.py OUT GAMES [FIRST]   -> OUT/captures/snesbot_NNN, OUT/matches/snesbot_NNN.js, OUT/games.jsonl"""
import gzip
import json
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tools"))
import lowload  # noqa: E402

FPS = 60


def one(n, out):
    import snes_bot_run as R
    from systems import snes
    folder = out / "captures" / f"snesbot_{n:03d}"
    folder.mkdir(parents=True, exist_ok=True)
    fast = gzip.open(folder / "fast.bin.gz", "wb", compresslevel=3)
    full = gzip.open(folder / "full.bin.gz", "wb", compresslevel=3)
    st = {"frame": 0}

    class Rec:
        """The emulator after setup: every frame written as the helper writes a sample."""

        def __init__(self, e):
            self.e = e

        def __getattr__(self, k):
            return getattr(self.e, k)

        def run(self, frames=1, hold=(), **kw):
            for _ in range(frames):
                r = self.e.run(1, hold=hold, **kw)
                st["frame"] += 1
                ms = st["frame"] * 1000 // FPS
                ram = self.e.ram
                fast.write(struct.pack("<q", ms) + b"".join(bytes(ram[s:s + k]) for s, k in snes.BLOCKS))
                if st["frame"] % (10 * FPS) == 0:
                    full.write(struct.pack("<q", ms) + bytes(ram[:snes.RAM_SIZE]))
            return r

    setup = R.setup

    def recorded_setup(rom, n_):
        e, m, optpen = setup(rom, n_)
        return Rec(e), m, optpen
    R.setup = recorded_setup
    rec = R.game(str(R.SNES_ROM), n)
    fast.close()
    full.close()
    (folder / "capture.json").write_text(json.dumps({"blocks": [list(b) for b in snes.BLOCKS],
                                                     "recorded_by": "snes_bot_record", "system": snes.NAME}))
    rec["folder"] = str(folder)
    rec["samples"] = st["frame"]
    for k in ("swings", "periods", "calls"):
        rec.pop(k, None)
    print(json.dumps(rec))


def main():
    out, games = Path(sys.argv[1]), int(sys.argv[2])
    first = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    lowload.gentle()
    (out / "matches").mkdir(parents=True, exist_ok=True)
    import snes_bot_run as R
    rom = str(R.SNES_ROM)
    for n in range(first, first + games):
        r = subprocess.run([sys.executable, __file__, "--one", str(n), str(out)], capture_output=True, text=True)
        lines = [x for x in r.stdout.splitlines() if x.startswith("{")]
        info = json.loads(lines[-1]) if lines else {"game": n, "error": r.stderr[-400:]}
        if "folder" in info:
            c = subprocess.run([sys.executable, str(ROOT / "tools" / "export_match.py"), info["folder"], "--rom", rom,
                                "--out", str(out / "matches")], capture_output=True, text=True)
            info["converted"] = (c.stdout.strip().splitlines() or [c.stderr[-300:]])[-1]
        with open(out / "games.jsonl", "a") as f:
            f.write(json.dumps(info) + "\n")
        print(json.dumps({k: info.get(k) for k in ("game", "goals", "shots", "converted", "error")}), flush=True)
        lowload.breathe()


if __name__ == "__main__":
    if sys.argv[1] == "--one":
        one(int(sys.argv[2]), Path(sys.argv[3]))
    else:
        main()
