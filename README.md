# NetPulse Monitor

Lightweight, zero-dependency **multi-protocol network & endpoint health monitor** built with Python 3. Includes a concurrent probe engine (`TCP`, `HTTP`, `HTTPS`, `DNS`, and `TLS/SSL` certificate expiry inspection), a terminal CLI mode, and a live dark-mode web telemetry dashboard with SVG latency sparklines and CSV/JSON exports.

## Key Features

- **Multi-Protocol Probing:** Concurrent checks using `ThreadPoolExecutor` for TCP socket handshakes, HTTP/HTTPS status & RTT latency, DNS resolution timing, and SSL/TLS days-until-expiry inspection.
- **Rolling Telemetry & Incident Detection:** Ring-buffer history per endpoint computing uptime %, mean latency, **P95 RTT**, and automatic `UP` / `DOWN` state transition logs.
- **Live Web Dashboard & REST API:** Built-in `ThreadingHTTPServer` serving a dark-mode monitoring UI (`http://127.0.0.1:8080`) with dynamic target management and one-click **CSV / JSON** report exports.
- **Zero External Dependencies:** Runs out-of-the-box on any standard Python 3.10+ installation (Linux, Windows, macOS).

## Quick Start

```bash
git clone https://github.com/D4v1iS/netpulse-monitor.git
cd netpulse-monitor

# 1. Run a one-shot diagnostic table in the terminal:
python -m netpulse --once

# 2. Launch the live web dashboard on http://127.0.0.1:8080:
python -m netpulse --port 8080 --interval 20

# 3. Use a custom targets configuration file:
python -m netpulse --config targets.example.json --once
```

## Example CLI Output

```text
STATUS   NAME                     PROTO  ENDPOINT                 LATENCY    SSL EXP    INFO
---------------------------------------------------------------------------------------------------
UP       Cloudflare DNS           TCP    1.1.1.1:53               11.4 ms    -          1.1.1.1
UP       Google Public DNS        TCP    8.8.8.8:53               14.8 ms    -          8.8.8.8
UP       GitHub HTTPS             HTTPS  github.com:443           78.2 ms    64d        HTTP 200
UP       TUKE Portal              HTTPS  www.tuke.sk:443          24.5 ms    112d       HTTP 200
```

## REST API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/status` | Snapshot of rolling stats, sparkline series, and incidents |
| `POST` | `/api/check` | Trigger an immediate concurrent probe across all targets |
| `POST` | `/api/targets` | Register a new endpoint (`name`, `host`, `protocol`, `port`) |
| `DELETE` | `/api/targets/<id>` | Remove a monitored endpoint by ID |
| `GET` | `/api/export.csv` | Download current health telemetry as CSV |
| `GET` | `/api/export.json` | Download full snapshot as formatted JSON |

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## License

Released under the [MIT License](LICENSE).
