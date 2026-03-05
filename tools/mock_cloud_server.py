from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from itertools import cycle

CATS = cycle([
    {"cat_id": "cow", "confidence": 0.93, "model_version": "mock-v1"},
    {"cat_id": "calico", "confidence": 0.91, "model_version": "mock-v1"},
    {"cat_id": "blue", "confidence": 0.92, "model_version": "mock-v1"},
])


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        content_len = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_len) if content_len else b"{}"
        _ = json.loads(body.decode("utf-8"))

        if self.path == "/identify":
            self._send_json(next(CATS))
            return

        if self.path == "/session/log":
            self._send_json({"ok": True})
            return

        self.send_response(404)
        self.end_headers()

    def log_message(self, format: str, *args) -> None:
        return

    def _send_json(self, payload: dict[str, object]) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main() -> None:
    server = HTTPServer(("127.0.0.1", 8000), Handler)
    print("Mock cloud server running on http://127.0.0.1:8000")
    server.serve_forever()


if __name__ == "__main__":
    main()
