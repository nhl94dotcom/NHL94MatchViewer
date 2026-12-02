"""The helper recording a Genesis game played in a web page (2026-12-02, a trial): tools/systems/browser.py finds the emulator in the
browser's process; everything after that is the helper as it is. Its own home folder (argument 1) and port 9495; stops after one
converted game or SECONDS (argument 2). python tests/helper_browser.py HOME [SECONDS] [PID]: PID, the
test browser's process, keeps the search out of any other browser that is open."""
import json
import os
import sys
import threading
import time
import urllib.request
from pathlib import Path

HOME = Path(sys.argv[1])
LIMIT = int(sys.argv[2]) if len(sys.argv) > 2 else 1800
for sub in ("matches", "captures", "sprites", "roms", "shared"):
    (HOME / sub).mkdir(parents=True, exist_ok=True)
os.environ.update(NHL94_HOME=str(HOME), NHL94_PORT="9495")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import nhl94_helper as H  # noqa: E402
import systems  # noqa: E402
from systems import browser  # noqa: E402

browser.ONLY = int(sys.argv[3]) if len(sys.argv) > 3 else None
systems.attach = browser.attach
sys.argv = [sys.argv[0], "--no-browser"]
threading.Thread(target=H.main, daemon=True).start()
t0, last = time.time(), None
while time.time() - t0 < LIMIT:
    time.sleep(2)
    try:
        s = json.loads(urllib.request.urlopen("http://localhost:9495/api/state").read())
    except OSError:
        continue
    line = (s["state"], s["detail"])
    if line != last or int(time.time() - t0) % 60 < 2:
        print(f"{time.time() - t0:5.0f} s", line, (s.get("game") or {}).get("clock"), flush=True)
        last = line
    if s["games"]:
        print("games:", [(g["name"], g["score"], g["seconds"]) for g in s["games"]])
        break
