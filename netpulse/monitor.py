from __future__ import annotations

from collections import deque
from concurrent.futures import ThreadPoolExecutor
import csv
import io
import json
import math
import threading
from typing import Any

from .probers import ProbeResult, TargetConfig, probe_target


DEFAULT_TARGETS: list[dict[str, Any]] = [
    {"id": "cf-dns", "name": "Cloudflare DNS", "host": "1.1.1.1", "port": 53, "protocol": "tcp"},
    {"id": "google-dns", "name": "Google Public DNS", "host": "8.8.8.8", "port": 53, "protocol": "tcp"},
    {"id": "github-https", "name": "GitHub HTTPS", "host": "github.com", "port": 443, "protocol": "https", "path": "/"},
    {"id": "tuke-https", "name": "TUKE Portal", "host": "www.tuke.sk", "port": 443, "protocol": "https", "path": "/"},
]


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 2)


class NetworkMonitor:
    """Thread-safe multi-target network monitor with rolling metrics and incident log."""

    def __init__(self, targets: list[TargetConfig] | None = None, history_size: int = 60) -> None:
        self._lock = threading.Lock()
        self._history_size = max(5, history_size)
        self._targets: dict[str, TargetConfig] = {}
        self._history: dict[str, deque[ProbeResult]] = {}
        self._incidents: deque[dict[str, Any]] = deque(maxlen=50)

        initial = targets if targets is not None else [TargetConfig.from_dict(t) for t in DEFAULT_TARGETS]
        for target in initial:
            self._targets[target.id] = target
            self._history[target.id] = deque(maxlen=self._history_size)

    def list_targets(self) -> list[TargetConfig]:
        with self._lock:
            return list(self._targets.values())

    def add_target(self, target: TargetConfig) -> None:
        with self._lock:
            self._targets[target.id] = target
            if target.id not in self._history:
                self._history[target.id] = deque(maxlen=self._history_size)

    def remove_target(self, target_id: str) -> bool:
        with self._lock:
            if target_id not in self._targets:
                return False
            del self._targets[target_id]
            self._history.pop(target_id, None)
            return True

    def check_all(self, max_workers: int = 8) -> list[ProbeResult]:
        targets = self.list_targets()
        if not targets:
            return []
        workers = max(1, min(max_workers, len(targets)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(probe_target, targets))

        with self._lock:
            for target, result in zip(targets, results):
                hist = self._history.get(target.id)
                if hist is None:
                    continue
                prev_up = hist[-1].up if hist else None
                hist.append(result)
                if prev_up is not None and prev_up != result.up:
                    self._incidents.appendleft(
                        {
                            "timestamp": result.timestamp,
                            "target_id": target.id,
                            "target_name": target.name,
                            "transition": "RECOVERED" if result.up else "DOWN",
                            "detail": result.error or f"{result.latency_ms} ms",
                        }
                    )
        return results

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            items: list[dict[str, Any]] = []
            up_count = 0
            all_latencies: list[float] = []

            for target_id, target in self._targets.items():
                hist = list(self._history.get(target_id, ()))
                latest = hist[-1] if hist else None
                total_checks = len(hist)
                ok_checks = sum(1 for r in hist if r.up)
                uptime_pct = round((ok_checks / total_checks) * 100.0, 1) if total_checks else None
                latencies = [r.latency_ms for r in hist if r.up and r.latency_ms is not None]
                avg_ms = round(sum(latencies) / len(latencies), 2) if latencies else None
                p95_ms = percentile(latencies, 95.0)

                if latest and latest.up:
                    up_count += 1
                if latest and latest.up and latest.latency_ms is not None:
                    all_latencies.append(latest.latency_ms)

                items.append(
                    {
                        "target": target.to_dict(),
                        "latest": latest.to_dict() if latest else None,
                        "stats": {
                            "checks": total_checks,
                            "uptime_pct": uptime_pct,
                            "avg_latency_ms": avg_ms,
                            "p95_latency_ms": p95_ms,
                            "sparkline_ms": [r.latency_ms or 0.0 for r in hist[-20:]],
                        },
                    }
                )

            return {
                "summary": {
                    "total_targets": len(self._targets),
                    "targets_up": up_count,
                    "targets_down": max(0, len(self._targets) - up_count),
                    "mean_latency_ms": round(sum(all_latencies) / len(all_latencies), 2) if all_latencies else None,
                },
                "targets": items,
                "incidents": list(self._incidents),
            }

    def export_json(self) -> str:
        return json.dumps(self.snapshot(), indent=2, ensure_ascii=False)

    def export_csv(self) -> str:
        snap = self.snapshot()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "target_id",
                "name",
                "protocol",
                "host",
                "port",
                "status",
                "latency_ms",
                "avg_latency_ms",
                "p95_latency_ms",
                "uptime_pct",
                "resolved_ip",
                "http_status",
                "tls_days_remaining",
                "error",
            ]
        )
        for entry in snap["targets"]:
            t = entry["target"]
            latest = entry["latest"] or {}
            stats = entry["stats"]
            status_str = "UNCHECKED" if not latest else ("UP" if latest.get("up") else "DOWN")
            writer.writerow(
                [
                    t["id"],
                    t["name"],
                    t["protocol"],
                    t["host"],
                    t["port"],
                    status_str,
                    latest.get("latency_ms", ""),
                    stats.get("avg_latency_ms", ""),
                    stats.get("p95_latency_ms", ""),
                    stats.get("uptime_pct", ""),
                    latest.get("resolved_ip", ""),
                    latest.get("http_status", ""),
                    latest.get("tls_days_remaining", ""),
                    latest.get("error", ""),
                ]
            )
        return buf.getvalue()
