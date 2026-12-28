from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .monitor import NetworkMonitor
from .probers import TargetConfig
from .server import run_dashboard_server


def load_targets_file(path: Path) -> list[TargetConfig]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("Targets JSON must be an array of target objects")
    return [TargetConfig.from_dict(item) for item in data]


def print_cli_table(monitor: NetworkMonitor) -> int:
    snap = monitor.snapshot()
    header = f"{'STATUS':<8} {'NAME':<24} {'PROTO':<6} {'ENDPOINT':<24} {'LATENCY':<10} {'SSL EXP':<10} {'INFO'}"
    print(header)
    print("-" * len(header))
    exit_code = 0
    for item in snap["targets"]:
        t = item["target"]
        latest = item["latest"] or {}
        up = bool(latest.get("up"))
        if not up:
            exit_code = 1
        status = "UP" if up else "DOWN"
        endpoint = f"{t['host']}:{t['port']}"
        lat = f"{latest['latency_ms']:.1f} ms" if latest.get("latency_ms") is not None else "-"
        ssl_days = f"{latest['tls_days_remaining']}d" if latest.get("tls_days_remaining") is not None else "-"
        info = latest.get("error") or (f"HTTP {latest['http_status']}" if latest.get("http_status") else (latest.get("resolved_ip") or ""))
        print(f"{status:<8} {t['name'][:23]:<24} {t['protocol'].upper():<6} {endpoint[:23]:<24} {lat:<10} {ssl_days:<10} {info}")
    return exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="NetPulse Monitor — Multi-protocol network diagnostics & live dashboard")
    parser.add_argument("--config", type=Path, help="Optional JSON file with target definitions")
    parser.add_argument("--once", action="store_true", help="Run a single check pass in the terminal and exit")
    parser.add_argument("--json", action="store_true", help="Print JSON output when used with --once")
    parser.add_argument("--host", default="127.0.0.1", help="Dashboard bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8080, help="Dashboard bind port (default: 8080)")
    parser.add_argument("--interval", type=float, default=20.0, help="Background polling interval in seconds")
    args = parser.parse_args(argv)

    targets = load_targets_file(args.config) if args.config else None
    monitor = NetworkMonitor(targets=targets)

    if args.once:
        monitor.check_all()
        if args.json:
            print(monitor.export_json())
            return 0
        return print_cli_table(monitor)

    run_dashboard_server(monitor, host=args.host, port=args.port, interval_sec=args.interval)
    return 0


if __name__ == "__main__":
    sys.exit(main())
