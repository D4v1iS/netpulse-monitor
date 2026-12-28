from __future__ import annotations

from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time
from urllib.parse import urlparse

from .monitor import NetworkMonitor
from .probers import TargetConfig

STATIC_DIR = Path(__file__).resolve().parent / "static"


class NetPulseRequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, monitor: NetworkMonitor, **kwargs) -> None:
        self.monitor = monitor
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def log_message(self, fmt: str, *args) -> None:
        return

    def _send_bytes(self, status: int, content_type: str, payload: bytes, extra_headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for key, val in extra_headers.items():
                self.send_header(key, val)
        self.end_headers()
        self.wfile.write(payload)

    def _send_json(self, status: int, obj: object) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, "application/json; charset=utf-8", body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/status":
            self._send_json(HTTPStatus.OK, self.monitor.snapshot())
            return
        if parsed.path == "/api/export.json":
            payload = self.monitor.export_json().encode("utf-8")
            self._send_bytes(
                HTTPStatus.OK,
                "application/json; charset=utf-8",
                payload,
                {"Content-Disposition": 'attachment; filename="netpulse-report.json"'},
            )
            return
        if parsed.path == "/api/export.csv":
            payload = self.monitor.export_csv().encode("utf-8")
            self._send_bytes(
                HTTPStatus.OK,
                "text/csv; charset=utf-8",
                payload,
                {"Content-Disposition": 'attachment; filename="netpulse-report.csv"'},
            )
            return
        super().do_GET()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/check":
            self.monitor.check_all()
            self._send_json(HTTPStatus.OK, self.monitor.snapshot())
            return
        if parsed.path == "/api/targets":
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
            try:
                data = json.loads(raw_body)
                target = TargetConfig.from_dict(data)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self.monitor.add_target(target)
            self.monitor.check_all()
            self._send_json(HTTPStatus.CREATED, self.monitor.snapshot())
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/targets/"):
            target_id = parsed.path.removeprefix("/api/targets/").strip()
            removed = self.monitor.remove_target(target_id)
            if not removed:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown target"})
                return
            self._send_json(HTTPStatus.OK, self.monitor.snapshot())
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})


def run_dashboard_server(monitor: NetworkMonitor, host: str = "127.0.0.1", port: int = 8080, interval_sec: float = 20.0) -> None:
    stop_event = threading.Event()

    def background_poller() -> None:
        monitor.check_all()
        while not stop_event.wait(interval_sec):
            monitor.check_all()

    poller = threading.Thread(target=background_poller, daemon=True)
    poller.start()

    handler = partial(NetPulseRequestHandler, monitor=monitor)
    with ThreadingHTTPServer((host, port), handler) as httpd:
        print(f"NetPulse Monitor running at http://{host}:{port} (polling every {interval_sec:.0f}s)")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nShutting down NetPulse Monitor...")
        finally:
            stop_event.set()
