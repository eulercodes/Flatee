"""`flatee view`: serve the bundled viewer and one pattern.json on localhost (127.0.0.1 only; nothing leaves the machine)."""
import http.server
from pathlib import Path

VIEWER = Path(__file__).parent / "viewer"


def make_server(pattern_path, port=0, host="127.0.0.1"):
    pattern = Path(pattern_path).resolve()
    if not pattern.is_file():
        raise FileNotFoundError(pattern)

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(VIEWER), **kwargs)

        def do_GET(self):
            if self.path.split("?")[0] == "/pattern.json":
                data = pattern.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
                return
            super().do_GET()

        def log_message(self, *args):
            pass

    return http.server.ThreadingHTTPServer((host, port), Handler)
