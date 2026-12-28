from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import socket
import threading
import unittest

from netpulse.monitor import NetworkMonitor, percentile
from netpulse.probers import TargetConfig, probe_target


class _HealthHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def do_GET(self) -> None:
        status = 503 if self.path == "/fail" else 200
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"ok")


class NetPulseTestSuite(unittest.TestCase):
    def test_target_config_validation(self) -> None:
        cfg = TargetConfig.from_dict({"name": "Local DNS", "host": "127.0.0.1", "protocol": "dns"})
        self.assertEqual(cfg.port, 53)
        self.assertEqual(cfg.protocol, "dns")
        with self.assertRaises(ValueError):
            TargetConfig.from_dict({"host": "127.0.0.1", "protocol": "ftp"})

    def test_tcp_probe_against_ephemeral_server(self) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(2)
        port = srv.getsockname()[1]

        def accept_once() -> None:
            conn, _ = srv.accept()
            conn.close()

        t = threading.Thread(target=accept_once, daemon=True)
        t.start()
        try:
            target = TargetConfig(id="tcp-local", name="Local TCP", host="127.0.0.1", port=port, protocol="tcp")
            res = probe_target(target)
            self.assertTrue(res.up)
            self.assertIsNotNone(res.latency_ms)
        finally:
            srv.close()

    def test_http_probe_and_monitor_metrics(self) -> None:
        httpd = HTTPServer(("127.0.0.1", 0), _HealthHandler)
        port = httpd.server_port
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            ok_target = TargetConfig(id="web-ok", name="Local Web OK", host="127.0.0.1", port=port, protocol="http", path="/")
            fail_target = TargetConfig(id="web-fail", name="Local Web 503", host="127.0.0.1", port=port, protocol="http", path="/fail")

            mon = NetworkMonitor(targets=[ok_target, fail_target], history_size=10)
            mon.check_all()
            snap = mon.snapshot()

            self.assertEqual(snap["summary"]["total_targets"], 2)
            self.assertEqual(snap["summary"]["targets_up"], 1)
            self.assertEqual(snap["summary"]["targets_down"], 1)

            csv_text = mon.export_csv()
            self.assertIn("web-ok", csv_text)
            self.assertIn("UP", csv_text)
            self.assertIn("DOWN", csv_text)

            parsed_json = json.loads(mon.export_json())
            self.assertEqual(parsed_json["summary"]["targets_up"], 1)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_percentile_calculation(self) -> None:
        self.assertIsNone(percentile([], 95))
        self.assertEqual(percentile([10.0, 20.0, 30.0, 40.0, 100.0], 95), 100.0)


if __name__ == "__main__":
    unittest.main()
