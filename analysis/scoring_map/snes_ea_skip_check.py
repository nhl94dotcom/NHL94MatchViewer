"""A SNES ROM without the EA Sports screen: do the title and Game Setup look and sound as they do with the screen kept?

python snes_ea_skip_check.py play ROM OUT FRAMES [START_FRAME]     from power-on, every frame's picture, the sound and the frames that are black
python snes_ea_skip_check.py compare OFF_OUT SKIP_OUT              the skip's frames against the original's, lined up at the title's first picture

START_FRAME: START pressed there (6 frames). Each run writes OUT.npz (pictures 5 bits a colour, sound 32 kHz) and prints the lit stretches."""
import ctypes as C
import sys
from pathlib import Path

import numpy as np


def play(rom, out, frames, start=None):
    import lowload
    import menu_shots
    lowload.gentle()
    e = menu_shots.emulator(rom)
    snd, pics, marks = [], [], []
    CB = C.CFUNCTYPE(C.c_size_t, C.POINTER(C.c_int16), C.c_size_t)

    def heard(d, n):
        snd.append(np.ctypeslib.as_array(d, (n * 2,)).copy())
        return n
    cb = CB(heard)
    e.lib.retro_set_audio_sample_batch(cb)
    e.want_frame = True
    for f in range(int(frames)):
        e.run(1, hold=["START"] if start and int(start) <= f < int(start) + 6 else ())
        data, w, h, pitch = e.frame
        pics.append(np.frombuffer(data, np.uint16).reshape(h, pitch // 2)[:224, :w][:, ::w // 256].copy())
        marks.append(sum(map(len, snd)) // 2)
        if f % 4 == 0:
            lowload.breathe()
    p = np.stack(pics)
    np.savez_compressed(out, pics=p, sound=np.concatenate(snd), marks=marks)
    print(Path(out).stem, "lit:", stretches(p))


def stretches(p):
    lit, out, a = p.reshape(len(p), -1).any(1), [], None
    for i, v in enumerate(list(lit) + [False]):
        if v and a is None:
            a = i
        if not v and a is not None:
            out.append((a, i - 1))
            a = None
    return out


def compare(off, skip):
    a, b = (np.load(x) for x in (off, skip))
    p, q = a["pics"], b["pics"]
    i, j = stretches(p)[-1 if len(stretches(p)) == 2 else 1][0], stretches(q)[0][0]
    n = min(len(p) - i, len(q) - j)
    d = (p[i:i + n] != q[j:j + n]).reshape(n, -1).sum(1)
    print(Path(skip).stem, f"title from frame {j} (original {i}); {n} frames compared, {int((d > 0).sum())} differ, most pixels {d.max()}, first at +{int(np.argmax(d > 0)) if d.any() else None}")
    s, t = a["sound"].reshape(-1, 2)[a["marks"][i]:], b["sound"].reshape(-1, 2)[b["marks"][j]:]
    m = min(len(s), len(t))
    s, t = s[:m].astype(float).mean(1), t[:m].astype(float).mean(1)
    rms = lambda x: float(np.sqrt((x ** 2).mean()))
    print("   sound, loudness each 2 s, original:", [round(rms(s[k:k + 64000])) for k in range(0, m, 64000)])
    print("                                 skip:", [round(rms(t[k:k + 64000])) for k in range(0, m, 64000)], "identical:", bool((s == t).all()))


if __name__ == "__main__":
    dict(play=play, compare=compare)[sys.argv[1]](*sys.argv[2:])
