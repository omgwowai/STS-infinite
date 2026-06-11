from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from engine import card_library  # noqa: F401  (import to register all cards)
from engine.abilities import list_abilities
from engine.cards import list_cards
from engine.game import GameState
from engine.relics import list_relics

WEB_DIR = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "web")
)

# Single global session (one player at a time, fine for local use).
STATE = GameState()


class Handler(BaseHTTPRequestHandler):
    def _set_headers(self, status: int = 200, content_type: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def _write_json(self, payload: dict, status: int = 200) -> None:
        self._set_headers(status)
        self.wfile.write(json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._set_headers(204)

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path

        if path == "/state":
            self._write_json(STATE.to_dict())
            return
        if path == "/cards":
            self._write_json({"cards": list_cards()})
            return
        if path == "/abilities":
            self._write_json({"abilities": list_abilities()})
            return
        if path == "/relics":
            self._write_json({"relics": list_relics()})
            return

        # Static files from web/
        self._serve_static(path)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            body = self._read_json()
        except json.JSONDecodeError:
            self._write_json({"error": "invalid json"}, 400)
            return

        if path == "/start":
            deck = body.get("deck") or ["strike"] * 5
            seed = body.get("seed")
            abilities = body.get("abilities") or []
            relics = body.get("relics") or []
            mode = body.get("mode") or "normal"
            if mode not in ("normal", "heart"):
                self._write_json({"error": f"unknown mode: {mode}"}, 400)
                return
            try:
                STATE.start(deck, seed=seed, abilities=abilities, relics=relics, mode=mode)
            except Exception as exc:  # noqa: BLE001
                self._write_json({"error": str(exc)}, 400)
                return
            self._write_json(STATE.to_dict())
            return

        if path == "/play":
            idx = body.get("index")
            if not isinstance(idx, int):
                self._write_json({"error": "missing/invalid 'index'"}, 400)
                return
            target = body.get("target")
            if target is not None and not isinstance(target, int):
                self._write_json({"error": "invalid 'target'"}, 400)
                return
            try:
                STATE.play(idx, target_idx=target)
            except Exception as exc:  # noqa: BLE001
                self._write_json({"error": str(exc), **STATE.to_dict()}, 400)
                return
            self._write_json(STATE.to_dict())
            return

        self._write_json({"error": "not found"}, 404)

    # ------------------------------------------------------------------
    def _serve_static(self, path: str) -> None:
        if path in ("", "/"):
            path = "/index.html"
        # Disallow path traversal
        rel = path.lstrip("/")
        full = os.path.normpath(os.path.join(WEB_DIR, rel))
        if not full.startswith(WEB_DIR) or not os.path.isfile(full):
            self._write_json({"error": "not found"}, 404)
            return
        ctype = "text/plain"
        if full.endswith(".html"):
            ctype = "text/html; charset=utf-8"
        elif full.endswith(".js"):
            ctype = "application/javascript; charset=utf-8"
        elif full.endswith(".css"):
            ctype = "text/css; charset=utf-8"
        with open(full, "rb") as f:
            data = f.read()
        self._set_headers(200, ctype)
        self.wfile.write(data)

    def log_message(self, format: str, *args) -> None:  # silence default access log
        return


def main(host: str = "127.0.0.1", port: int = 8765) -> None:
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"STS infinite tester running at http://{host}:{port}")
    print("打开浏览器访问 http://127.0.0.1:8765 即可游玩。Ctrl+C 退出。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
