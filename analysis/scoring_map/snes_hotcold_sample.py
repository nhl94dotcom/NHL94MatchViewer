"""The hot / cold table (HotColdTable $1A12, 624 bytes: 52 roster slots x 12 stats) and the RNG words (seed $0792 /
$0794) at the first faceoff of a game started after power-on wait W (frames at the title); one game a process.
python hc_sample.py ROM OUT.jsonl W1 W2 ..."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lowload, menu_shots as M, snes_60fps_cvc as C
rom, out = sys.argv[1], Path(sys.argv[2])
w = int(sys.argv[3]); sw = int(sys.argv[4]) if len(sys.argv) > 4 else 240
lowload.gentle()
e = M.emulator(rom)
m = C.Mem(e, rom)
tmp = out.parent / "_menu"
M.play(e, f"w{w} START w240", tmp)
m.setw(0x34C6, 1)
M.play(e, f"w{sw} START w240 START w200 w2400", tmp)
for _ in range(12):
    c = m.w(C.CLOCK)
    e.run(240)
    if m.w(C.CLOCK) != c and m.w(C.CLOCKSTOP) == 0:
        break
    e.run(4, hold=["START"]); e.run(60)
tab = [m.w(0x1A12 + i) & 0xFF for i in range(624)]
with out.open("a") as fh:
    fh.write(json.dumps(dict(wait=w, setup_wait=sw, table=tab, seed=[m.w(0x0792), m.w(0x0794)], teams=[m.w(0x1C98), m.w(0x1C9A)])) + "\n")
print(w, "cold share", round(sum(v >= 128 for v in tab) / 624, 3))
