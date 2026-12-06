const formatBytes = (bytes) => {
  if (bytes === null || bytes === undefined) return "Pendiente";
  if (bytes === 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let idx = 0;
  let val = bytes;
  while (val >= 1024 && idx < units.length - 1) {
    val /= 1024;
    idx++;
  }
  return `${val.toFixed(idx === 0 ? 0 : 2)} ${units[idx]}`;
};

const shortHash = (h) => (h ? `${h.slice(0, 12)}…` : "—");

// Navegación entre vistas
document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
    btn.classList.add("active");
    const viewId = `view-${btn.dataset.view}`;
    document.getElementById(viewId).classList.add("active");
    if (btn.dataset.view === "dashboard") loadDashboard();
    if (btn.dataset.view === "upload") loadDocuments();
    if (btn.dataset.view === "results") loadResults();
    if (btn.dataset.view === "audit") loadAudit();
  });
});

async function loadDashboard() {
  const res = await fetch("/api/dashboard");
  const data = await res.json();
  document.getElementById("kpi-docs").textContent = data.total_documents_registered;
  document.getElementById("kpi-ok").textContent = data.successful_operations;
  document.getElementById("kpi-fail").textContent = data.failed_operations;
  document.getElementById("kpi-pct").textContent = `${data.average_reduction_pct}%`;
  document.getElementById("kpi-orig-gb").textContent = `${data.original_gb} GB`;
  document.getElementById("kpi-final-gb").textContent = `${data.final_gb} GB`;
  document.getElementById("kpi-saved").textContent = formatBytes(data.saved_bytes);

  document.getElementById("tel-cpu").textContent = `${data.telemetry.cpu_percent}%`;
  document.getElementById("tel-ram").textContent = `${data.telemetry.ram_percent}%`;
  document.getElementById("tel-rss").textContent = `${data.telemetry.process_rss_mb} MB`;

  const tbody = document.getElementById("recent-activity-body");
  if (!data.recent_activity.length) {
    tbody.innerHTML = '<tr><td colspan="6" class="muted">Sin actividad registrada aún.</td></tr>';
    return;
  }
  tbody.innerHTML = data.recent_activity
    .map(
      (a) => `<tr>
        <td>${new Date(a.timestamp_utc).toLocaleString()}</td>
        <td>${a.actor}</td>
        <td>${a.action}</td>
        <td>${a.detected_format || "—"}</td>
        <td>${a.technique || "—"}</td>
        <td><span class="badge ${a.outcome === "published" || a.outcome === "ready" ? "ok" : "medium"}">${a.outcome}</span></td>
      </tr>`
    )
    .join("");
}

async function loadDocuments() {
  const res = await fetch("/api/documents");
  const docs = await res.json();
  const tbody = document.getElementById("estimation-body");
  if (!docs.length) {
    tbody.innerHTML = '<tr><td colspan="8" class="muted">Carga archivos para analizar su estructura real.</td></tr>';
    return;
  }
  tbody.innerHTML = docs
    .map((d) => {
      const est = d.estimate || {};
      const estSize = est.estimated_size !== null && est.estimated_size !== undefined
        ? formatBytes(est.estimated_size)
        : "Pendiente";
      const saved = est.saved_bytes !== null && est.saved_bytes !== undefined
        ? `${formatBytes(est.saved_bytes)} (${est.reduction_pct || 0}%)`
        : "Pendiente";
      const risk = d.risk_level || "blocked";
      const disabled = !d.lossless_supported ? "disabled" : "";
      return `<tr>
        <td><input type="checkbox" class="doc-chk" value="${d.document_id}" ${disabled} /></td>
        <td title="${(d.blockers || []).join("; ")}">${d.filename}</td>
        <td><span class="mono">${d.detected_format}</span></td>
        <td>${formatBytes(d.original_size)}</td>
        <td>${estSize}</td>
        <td>${saved}</td>
        <td>${est.technique || "none"}</td>
        <td><span class="badge ${risk}">${risk}</span> <span class="muted">(${est.confidence || "unknown"})</span></td>
      </tr>`;
    })
    .join("");
}

async function uploadFileList(fileList) {
  if (!fileList || !fileList.length) return;
  const statusEl = document.getElementById("upload-status");
  statusEl.textContent = `Subiendo y analizando ${fileList.length} archivo(s)...`;
  const form = new FormData();
  for (const file of fileList) {
    form.append("files", file);
  }
  const res = await fetch("/api/files/upload", { method: "POST", body: form });
  const data = await res.json();
  statusEl.textContent = `Registrados: ${data.registered.length} · Errores: ${data.errors.length}`;
  await loadDocuments();
  await loadDashboard();
}

const dropzone = document.getElementById("dropzone");
dropzone.addEventListener("dragover", (e) => { e.preventDefault(); dropzone.classList.add("dragover"); });
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
dropzone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropzone.classList.remove("dragover");
  uploadFileList(e.dataTransfer.files);
});
document.getElementById("file-input").addEventListener("change", (e) => uploadFileList(e.target.files));
document.getElementById("folder-input").addEventListener("change", (e) => uploadFileList(e.target.files));

document.getElementById("chk-select-all").addEventListener("change", (e) => {
  document.querySelectorAll(".doc-chk:not(:disabled)").forEach((chk) => {
    chk.checked = e.target.checked;
  });
});

function getSelectedDocIds() {
  return Array.from(document.querySelectorAll(".doc-chk:checked")).map((c) => c.value);
}

document.getElementById("btn-simulate-selected").addEventListener("click", async () => {
  const ids = getSelectedDocIds();
  if (!ids.length) return alert("Selecciona al menos un archivo compatible.");
  const box = document.getElementById("progress-box");
  const fill = document.getElementById("progress-fill");
  const label = document.getElementById("progress-label");
  box.classList.remove("hidden");

  for (let i = 0; i < ids.length; i++) {
    label.textContent = `Simulando (Modo 2) archivo ${i + 1} de ${ids.length}...`;
    fill.style.width = `${Math.round(((i + 1) / ids.length) * 100)}%`;
    await fetch(`/api/files/estimate/${ids[i]}?mode=simulation`, { method: "POST" });
  }
  label.textContent = "Simulación completada.";
  await loadDocuments();
});

document.getElementById("btn-process-selected").addEventListener("click", async () => {
  const ids = getSelectedDocIds();
  if (!ids.length) return alert("Selecciona al menos un archivo compatible.");
  const box = document.getElementById("progress-box");
  const fill = document.getElementById("progress-fill");
  const label = document.getElementById("progress-label");
  const timeEl = document.getElementById("progress-time");
  box.classList.remove("hidden");
  fill.style.width = "35%";
  label.textContent = `Procesando y validando ${ids.length} archivo(s)...`;
  const t0 = performance.now();

  const preserveMeta = document.getElementById("chk-preserve-meta").checked;
  const res = await fetch("/api/process", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      document_ids: ids,
      allow_lossy: false,
      preserve_metadata: preserveMeta,
    }),
  });
  const data = await res.json();
  fill.style.width = "100%";
  timeEl.textContent = `${((performance.now() - t0) / 1000).toFixed(2)}s`;
  label.textContent = `Lote ${data.status}: ${data.completed_files} completados, ${data.failed_files} fallidos.`;
  await loadDashboard();
  await loadResults();
});

async function loadResults() {
  const res = await fetch("/api/results");
  const rows = await res.json();
  const tbody = document.getElementById("results-body");
  if (!rows.length) {
    tbody.innerHTML = '<tr><td colspan="8" class="muted">Aún no hay archivos procesados.</td></tr>';
    return;
  }
  tbody.innerHTML = rows
    .map(
      (r) => `<tr>
        <td>${r.filename}</td>
        <td class="mono">${r.detected_format}</td>
        <td>${formatBytes(r.original_size)}</td>
        <td>${formatBytes(r.final_size)}</td>
        <td>${formatBytes(r.saved_bytes)} (${r.reduction_pct}%)</td>
        <td><span class="badge ${r.validation_passed ? "ok" : "err"}">${r.validation_passed ? "Válido" : "Fallido"}</span></td>
        <td class="mono" title="${r.sha256_output || ""}">${shortHash(r.sha256_output)}</td>
        <td>${r.downloadable ? `<a class="btn secondary" href="/api/results/${r.job_id}/download">Descargar</a>` : '<span class="muted">Sin cambio</span>'}</td>
      </tr>`
    )
    .join("");
}

async function loadAudit() {
  const params = new URLSearchParams();
  const actor = document.getElementById("filter-actor").value.trim();
  const fmt = document.getElementById("filter-format").value.trim();
  const outcome = document.getElementById("filter-outcome").value.trim();
  if (actor) params.set("actor", actor);
  if (fmt) params.set("detected_format", fmt);
  if (outcome) params.set("outcome", outcome);

  const res = await fetch(`/api/audit?${params.toString()}`);
  const rows = await res.json();
  const tbody = document.getElementById("audit-body");
  if (!rows.length) {
    tbody.innerHTML = '<tr><td colspan="7" class="muted">Sin registros de auditoría.</td></tr>';
    return;
  }
  tbody.innerHTML = rows
    .map(
      (r) => `<tr>
        <td>${new Date(r.timestamp_utc).toLocaleString()}</td>
        <td>${r.actor}</td>
        <td>${r.action}</td>
        <td class="mono">${r.detected_format || "—"}</td>
        <td>${r.technique || "—"}</td>
        <td><span class="badge ${r.outcome === "published" || r.outcome === "ready" ? "ok" : "medium"}">${r.outcome}</span></td>
        <td class="mono" title="${r.hash_before || ""}">${shortHash(r.hash_before)}</td>
      </tr>`
    )
    .join("");
}

document.getElementById("btn-refresh-dashboard").addEventListener("click", loadDashboard);
document.getElementById("btn-refresh-results").addEventListener("click", loadResults);
document.getElementById("btn-filter-audit").addEventListener("click", loadAudit);

loadDashboard();
setInterval(loadDashboard, 10000);
