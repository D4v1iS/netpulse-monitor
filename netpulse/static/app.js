const DEFAULT_PORTS = { https: 443, http: 80, tcp: 80, dns: 53 };

document.getElementById('tProto').addEventListener('change', (e) => {
  const portInput = document.getElementById('tPort');
  portInput.value = DEFAULT_PORTS[e.target.value] || 443;
});

function buildSparklineSvg(points, isUp) {
  if (!points || points.length < 2) {
    return '<svg class="sparkline" viewBox="0 0 200 36"></svg>';
  }
  const max = Math.max(...points, 1);
  const min = Math.min(...points, 0);
  const span = Math.max(max - min, 1);
  const coords = points.map((val, idx) => {
    const x = (idx / (points.length - 1)) * 196 + 2;
    const y = 32 - ((val - min) / span) * 26;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  const stroke = isUp ? '#38bdf8' : '#ef4444';
  return `
    <svg class="sparkline" viewBox="0 0 200 36" preserveAspectRatio="none">
      <polyline fill="none" stroke="${stroke}" stroke-width="2" points="${coords.join(' ')}" />
    </svg>
  `;
}

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function renderDashboard(data) {
  const s = data.summary;
  document.getElementById('kpiTotal').textContent = s.total_targets;
  document.getElementById('kpiUp').textContent = s.targets_up;
  document.getElementById('kpiDown').textContent = s.targets_down;
  document.getElementById('kpiLatency').textContent =
    s.mean_latency_ms != null ? `${s.mean_latency_ms} ms` : '-';

  const grid = document.getElementById('targetsGrid');
  grid.innerHTML = data.targets
    .map((entry) => {
      const t = entry.target;
      const latest = entry.latest || {};
      const st = entry.stats || {};
      const up = Boolean(latest.up);
      const badgeClass = up ? 'badge-up' : 'badge-down';
      const badgeLabel = latest.timestamp ? (up ? 'UP' : 'DOWN') : 'PENDING';
      const latency = latest.latency_ms != null ? `${latest.latency_ms} ms` : '-';
      const p95 = st.p95_latency_ms != null ? `${st.p95_latency_ms} ms` : '-';
      const uptime = st.uptime_pct != null ? `${st.uptime_pct}%` : '-';
      const extra = latest.tls_days_remaining != null
        ? `TLS valid: ${latest.tls_days_remaining}d`
        : (latest.http_status ? `HTTP ${latest.http_status}` : (latest.resolved_ip || ''));

      return `
        <article class="target-card">
          <div class="card-top">
            <div>
              <div class="card-title">${escapeHtml(t.name)}</div>
              <div class="card-sub">${escapeHtml(t.protocol.toUpperCase())} · ${escapeHtml(t.host)}:${t.port}</div>
            </div>
            <span class="badge ${badgeClass}">${badgeLabel}</span>
          </div>
          <div class="metrics-row">
            <div><span>Last RTT</span><strong>${latency}</strong></div>
            <div><span>P95 RTT</span><strong>${p95}</strong></div>
            <div><span>Uptime</span><strong>${uptime}</strong></div>
          </div>
          ${buildSparklineSvg(st.sparkline_ms, up)}
          <div class="card-foot">
            <span>${escapeHtml(latest.error || extra)}</span>
            <button class="remove-btn" data-remove="${escapeHtml(t.id)}">Remove</button>
          </div>
        </article>
      `;
    })
    .join('');

  grid.querySelectorAll('[data-remove]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.getAttribute('data-remove');
      const res = await fetch(`/api/targets/${encodeURIComponent(id)}`, { method: 'DELETE' });
      if (res.ok) renderDashboard(await res.json());
    });
  });

  const incList = document.getElementById('incidentList');
  if (!data.incidents || data.incidents.length === 0) {
    incList.innerHTML = '<li class="muted">No state transitions recorded yet.</li>';
  } else {
    incList.innerHTML = data.incidents
      .map(
        (inc) =>
          `<li><strong>[${escapeHtml(inc.transition)}]</strong> ${escapeHtml(inc.target_name)} — ${escapeHtml(inc.detail)} <span class="muted">(${escapeHtml(inc.timestamp)})</span></li>`
      )
      .join('');
  }
}

async function fetchStatus() {
  const res = await fetch('/api/status');
  if (res.ok) renderDashboard(await res.json());
}

document.getElementById('refreshBtn').addEventListener('click', async () => {
  const btn = document.getElementById('refreshBtn');
  btn.disabled = true;
  btn.textContent = 'Probing...';
  try {
    const res = await fetch('/api/check', { method: 'POST' });
    if (res.ok) renderDashboard(await res.json());
  } finally {
    btn.disabled = false;
    btn.textContent = 'Run Probe Now';
  }
});

document.getElementById('addTargetForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const payload = {
    name: document.getElementById('tName').value.trim(),
    host: document.getElementById('tHost').value.trim(),
    protocol: document.getElementById('tProto').value,
    port: Number(document.getElementById('tPort').value),
  };
  const res = await fetch('/api/targets', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (res.ok) {
    e.target.reset();
    document.getElementById('tPort').value = 443;
    renderDashboard(await res.json());
  }
});

fetchStatus();
setInterval(fetchStatus, 10000);
