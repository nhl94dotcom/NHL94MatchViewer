"""Serve the repository on localhost for the web bot page (play_bot/), with a ROM at /test_rom.bin (and /test_rom.sfc, for a SNES ROM) for
tests/webbot_check.mjs (the page loads ?rom= only from localhost). The ROM stays on this computer.

python tests/webbot_serve.py ROM [PORT]      (port 8094 by default; Ctrl+C stops)"""
import http.server
import sys
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Handler(http.server.SimpleHTTPRequestHandler):
    rom = None

    def do_GET(self):
        if self.path.split("?")[0] in ("/test_rom.bin", "/test_rom.sfc"):      # the SNES page needs the extension
            data = Path(self.rom).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        super().do_GET()

    def log_message(self, *a):
        pass


def main():
    Handler.rom = sys.argv[1]
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8094
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(ROOT)))
    print(f"http://localhost:{port}/play_bot/   (test: ?rom=/test_rom.bin)", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
