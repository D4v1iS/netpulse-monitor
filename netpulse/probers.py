from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import socket
import ssl
import time
import urllib.error
import urllib.request
from typing import Any


@dataclass(frozen=True)
class TargetConfig:
    id: str
    name: str
    host: str
    port: int = 443
    protocol: str = "https"  # "tcp" | "http" | "https" | "dns"
    path: str = "/"
    timeout: float = 4.0

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "TargetConfig":
        proto = str(raw.get("protocol", "https")).lower().strip()
        if proto not in {"tcp", "http", "https", "dns"}:
            raise ValueError(f"Unsupported protocol: {proto}")
        default_port = {"https": 443, "http": 80, "dns": 53, "tcp": 80}[proto]
        host = str(raw["host"]).strip()
        if not host:
            raise ValueError("Host must not be empty")
        port = int(raw.get("port", default_port))
        if not (1 <= port <= 65535):
            raise ValueError(f"Invalid port: {port}")
        target_id = str(raw.get("id") or f"{proto}-{host}-{port}").strip()
        name = str(raw.get("name") or f"{host}:{port} ({proto.upper()})").strip()
        return cls(
            id=target_id,
            name=name,
            host=host,
            port=port,
            protocol=proto,
            path=str(raw.get("path", "/")) or "/",
            timeout=float(raw.get("timeout", 4.0)),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ProbeResult:
    target_id: str
    timestamp: str
    up: bool
    latency_ms: float | None
    resolved_ip: str | None = None
    http_status: int | None = None
    tls_days_remaining: int | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def resolve_dns(host: str) -> tuple[str | None, float | None, str | None]:
    start = time.perf_counter()
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        ip = infos[0][4][0] if infos else None
        return ip, elapsed_ms, None
    except OSError as exc:
        return None, None, str(exc)


def inspect_tls_expiry_days(host: str, port: int, timeout: float) -> int | None:
    ctx = ssl.create_default_context()
    with socket.create_connection((host, port), timeout=timeout) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as tls_sock:
            cert = tls_sock.getpeercert()
            not_after = cert.get("notAfter") if cert else None
            if not not_after:
                return None
            expires_ts = ssl.cert_time_to_seconds(str(not_after))
            expires_dt = datetime.fromtimestamp(expires_ts, tz=timezone.utc)
            delta = expires_dt - datetime.now(timezone.utc)
            return max(0, delta.days)


def probe_target(target: TargetConfig) -> ProbeResult:
    now_iso = _utc_now_iso()
    ip, dns_ms, dns_err = resolve_dns(target.host)

    if target.protocol == "dns":
        if dns_err or ip is None:
            return ProbeResult(
                target_id=target.id,
                timestamp=now_iso,
                up=False,
                latency_ms=None,
                error=dns_err or "DNS lookup returned no records",
            )
        return ProbeResult(
            target_id=target.id,
            timestamp=now_iso,
            up=True,
            latency_ms=dns_ms,
            resolved_ip=ip,
        )

    if dns_err:
        return ProbeResult(
            target_id=target.id,
            timestamp=now_iso,
            up=False,
            latency_ms=None,
            error=f"DNS failure: {dns_err}",
        )

    if target.protocol == "tcp":
        start = time.perf_counter()
        try:
            with socket.create_connection((target.host, target.port), timeout=target.timeout):
                latency = round((time.perf_counter() - start) * 1000.0, 2)
            return ProbeResult(
                target_id=target.id,
                timestamp=now_iso,
                up=True,
                latency_ms=latency,
                resolved_ip=ip,
            )
        except OSError as exc:
            return ProbeResult(
                target_id=target.id,
                timestamp=now_iso,
                up=False,
                latency_ms=None,
                resolved_ip=ip,
                error=str(exc),
            )

    # HTTP / HTTPS probe
    scheme = target.protocol
    default_port = 443 if scheme == "https" else 80
    port_part = "" if target.port == default_port else f":{target.port}"
    path_part = target.path if target.path.startswith("/") else f"/{target.path}"
    url = f"{scheme}://{target.host}{port_part}{path_part}"

    req = urllib.request.Request(
        url,
        headers={"User-Agent": "NetPulse-Monitor/1.0 (+https://github.com/D4v1iS/netpulse-monitor)"},
        method="GET",
    )
    start = time.perf_counter()
    http_status: int | None = None
    err_msg: str | None = None
    up = False

    try:
        with urllib.request.urlopen(req, timeout=target.timeout) as resp:
            http_status = int(resp.status)
            up = 200 <= http_status < 400
    except urllib.error.HTTPError as exc:
        http_status = int(exc.code)
        exc.close()
        up = 200 <= http_status < 400
        if not up:
            err_msg = f"HTTP {http_status}"
    except Exception as exc:
        err_msg = str(exc)

    latency = round((time.perf_counter() - start) * 1000.0, 2) if up or http_status else None

    tls_days: int | None = None
    if scheme == "https" and up:
        try:
            tls_days = inspect_tls_expiry_days(target.host, target.port, target.timeout)
        except Exception:
            tls_days = None

    return ProbeResult(
        target_id=target.id,
        timestamp=now_iso,
        up=up,
        latency_ms=latency,
        resolved_ip=ip,
        http_status=http_status,
        tls_days_remaining=tls_days,
        error=err_msg,
    )
