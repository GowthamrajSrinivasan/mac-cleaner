"""Local HTTP server and JSON API for Mac Storage Analyzer & Optimizer."""

from __future__ import annotations

import json
import mimetypes
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .cleaner import clean_paths, reveal_in_finder
from .scanner import (
    format_bytes,
    get_disk_overview,
    scan_directory_and_large_files,
    scan_service_categories,
)

STATIC_DIR = Path(__file__).parent / "static"


class StorageRequestHandler(BaseHTTPRequestHandler):
    """Serves the web dashboard and JSON storage APIs."""

    def log_message(self, format: str, *args) -> None:
        # Keep terminal output clean; only log errors if needed.
        pass

    def _send_json(self, payload: dict | list, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, file_path: Path) -> None:
        if not file_path.exists() or not file_path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
            return
        mime_type, _ = mimetypes.guess_type(str(file_path))
        data = file_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{mime_type or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/":
            self._send_file(STATIC_DIR / "index.html")
            return

        if path.startswith("/static/"):
            rel = path.removeprefix("/static/")
            safe_file = (STATIC_DIR / rel).resolve()
            if STATIC_DIR.resolve() not in safe_file.parents:
                self.send_error(HTTPStatus.FORBIDDEN, "Forbidden")
                return
            self._send_file(safe_file)
            return

        try:
            if path == "/api/overview":
                self._send_json(get_disk_overview("/"))
                return

            if path == "/api/categories":
                cats = scan_service_categories()
                total = sum(c.total_bytes for c in cats)
                self._send_json(
                    {
                        "total_bytes": total,
                        "total_formatted": format_bytes(total),
                        "categories": [c.to_dict() for c in cats],
                    }
                )
                return

            if path == "/api/scan":
                qs = parse_qs(parsed.query)
                target = qs.get("path", [str(Path.home())])[0]
                min_mb = float(qs.get("min_mb", ["50"])[0])
                result = scan_directory_and_large_files(Path(target), min_file_mb=min_mb)
                self._send_json(result)
                return

            self._send_json({"error": "Unknown endpoint"}, status=HTTPStatus.NOT_FOUND)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
            if path == "/api/clean":
                paths = body.get("paths", [])
                permanent = bool(body.get("permanent", False))
                if not isinstance(paths, list) or not paths:
                    self._send_json({"error": "No paths provided"}, status=HTTPStatus.BAD_REQUEST)
                    return
                res = clean_paths(paths, permanent=permanent)
                self._send_json(res)
                return

            if path == "/api/reveal":
                target = body.get("path", "")
                if not target:
                    self._send_json({"error": "No path provided"}, status=HTTPStatus.BAD_REQUEST)
                    return
                reveal_in_finder(target)
                self._send_json({"ok": True})
                return

            self._send_json({"error": "Unknown endpoint"}, status=HTTPStatus.NOT_FOUND)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)


def run_server(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> None:
    """Start the local Mac Storage Analyzer web server."""
    server = ThreadingHTTPServer((host, port), StorageRequestHandler)
    url = f"http://{host}:{port}"
    print(f"Mac Storage Analyzer running at {url}")
    print("Press Ctrl+C to stop.")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Mac Storage Analyzer.")
    finally:
        server.server_close()
