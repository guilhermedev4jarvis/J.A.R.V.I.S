/* JarvisOS v2.5 — mode badge, hardware cards, control actions on PWA */
(function () {
  function el(id) { return document.getElementById(id); }
  function authHeaders() {
    const t = localStorage.getItem("jarvis_token") || sessionStorage.getItem("jarvis_token") || "";
    return t ? { Authorization: "Bearer " + t, "Content-Type": "application/json" } : { "Content-Type": "application/json" };
  }
  async function refreshHardware() {
    try {
      const r = await fetch("/api/telemetry", { headers: authHeaders() });
      if (!r.ok) return;
      const d = await r.json();
      const mode = d.operation_mode || "offline";
      const badge = el("mode-badge");
      if (badge) {
        badge.textContent = mode === "online" ? "ONLINE • GEMINI" : "OFFLINE • QWEN RTX 4050";
        badge.className = "mode-badge " + (mode === "online" ? "online" : "offline");
      }
      const hw = d.hardware || {};
      const cpu = hw.cpu || {};
      const gpu = hw.gpu || {};
      const mem = hw.memory || {};
      const dc = hw.datacenter || {};
      if (el("cpu-temp")) el("cpu-temp").textContent = cpu.temp_c != null ? cpu.temp_c + "°C" : (cpu.thermal_status || "—");
      if (el("gpu-temp")) el("gpu-temp").textContent = gpu.temp_c != null ? gpu.temp_c + "°C" : "—";
      if (el("gpu-vram")) el("gpu-vram").textContent = gpu.vram_used_mb != null
        ? (gpu.vram_used_mb / 1024).toFixed(1) + " / " + ((gpu.vram_total_mb || 6144) / 1024).toFixed(1) + " GB" : "—";
      if (el("dc-status")) {
        el("dc-status").textContent = dc.status || (hw.j_drive ? "ONLINE" : "FALLBACK");
        el("dc-status").className = (dc.mounted || hw.j_drive) ? "ok" : "warn";
      }
      if (el("cpu-value") && d.cpu_percent != null) el("cpu-value").textContent = Math.round(d.cpu_percent) + "%";
      if (el("ram-value") && d.ram_percent != null) el("ram-value").textContent = Math.round(d.ram_percent) + "%";
    } catch (e) {}
  }
  async function setMode(mode) {
    await fetch("/api/control-center", {
      method: "POST", headers: authHeaders(),
      body: JSON.stringify({ operation_mode: mode })
    });
    refreshHardware();
  }
  async function gameMode(action) {
    await fetch("/api/system/game-mode", {
      method: "POST", headers: authHeaders(),
      body: JSON.stringify({ action: action || "game_mode", app: "" })
    });
  }
  window.JarvisOSPanel = { refreshHardware, setMode, gameMode };
  document.addEventListener("DOMContentLoaded", function () {
    setInterval(refreshHardware, 3000);
    setTimeout(refreshHardware, 800);
    const on = el("btn-mode-online");
    const off = el("btn-mode-offline");
    const gm = el("btn-game-mode");
    if (on) on.onclick = function () { setMode("online"); };
    if (off) off.onclick = function () { setMode("offline"); };
    if (gm) gm.onclick = function () { gameMode("game_mode"); };
  });
})();
