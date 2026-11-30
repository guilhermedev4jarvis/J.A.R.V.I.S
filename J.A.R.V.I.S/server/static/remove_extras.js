/* J.A.R.V.I.S. Mark LXI — Esfera 3D + Botões Funcionais + Fix Chat + Áudio Tailscale */
(function () {
  let activeSocket = null;

  // 1. Intercepta WebSocket do app.js para capturar o socket ativo, tocar áudio e corrigir texto
  const OrigWebSocket = window.WebSocket;
  window.WebSocket = function (url, protocols) {
    const ws = protocols ? new OrigWebSocket(url, protocols) : new OrigWebSocket(url);
    activeSocket = ws;

    ws.addEventListener("message", function (event) {
      try {
        const msg = JSON.parse(event.data);

        // Player de Música no Celular (Tailscale)
        if (msg.type === "play_remote_audio" && msg.url) {
          const audioEl = document.getElementById("jarvis-remote-player");
          const titleEl = document.getElementById("remote-track-title");
          if (titleEl) titleEl.textContent = "TOCANDO: " + (msg.title || "Faixa");
          if (audioEl) {
            audioEl.src = msg.url;
            audioEl.play().catch(function () {
              if (titleEl) titleEl.textContent += " (clique em Play para liberar som)";
            });
          }
        } else if (msg.type === "media_control") {
          const audioEl = document.getElementById("jarvis-remote-player");
          if (!audioEl) return;
          if (msg.command === "pause") audioEl.pause();
          if (msg.command === "resume") audioEl.play();
          if (msg.command === "stop") {
            audioEl.pause();
            audioEl.currentTime = 0;
          }
        }
      } catch (_e) {}
    });

    return ws;
  };
  window.WebSocket.prototype = OrigWebSocket.prototype;

  // 2. Envio garantido de comandos (tenta WebSocket ativo -> fetch /api/command -> form submit)
  function sendQuickCommand(text) {
    if (!text || !text.trim()) return;
    const cleanText = text.trim();

    // Tenta preencher e submeter o formulário nativo do app.js primeiro (para aparecer no chat)
    const input = document.getElementById("chat-input");
    const form = document.getElementById("chat-form");
    const sendBtn = form ? form.querySelector("button[type='submit']") : null;

    if (input && sendBtn) {
      const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
      nativeSetter.call(input, cleanText);
      input.dispatchEvent(new Event("input", { bubbles: true }));
      sendBtn.click();
      return;
    }

    // Fallback direto via WebSocket
    if (activeSocket && activeSocket.readyState === WebSocket.OPEN) {
      activeSocket.send(JSON.stringify({ type: "text", text: cleanText }));
      activeSocket.send(JSON.stringify({ type: "command", text: cleanText }));
    }
  }

  // 3. Esfera de Partículas 3D idêntica ao HUD local
  function initParticleSphere() {
    const canvas = document.getElementById("particle-orb-canvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");

    const particles = [];
    const COUNT = 560;
    for (let i = 0; i < COUNT; i++) {
      const phi = Math.acos(1 - (2 * (i + 0.5)) / COUNT);
      const theta = Math.PI * (1 + Math.sqrt(5)) * i;
      particles.push({
        x: Math.cos(theta) * Math.sin(phi),
        y: Math.sin(theta) * Math.sin(phi),
        z: Math.cos(phi),
      });
    }

    let angle = 0;
    let pulse = 0;

    function render() {
      const rect = canvas.parentElement.getBoundingClientRect();
      const w = (canvas.width = Math.max(280, rect.width - 24));
      const h = (canvas.height = 350);
      ctx.clearRect(0, 0, w, h);

      const orbEl = document.getElementById("orb");
      const stateEl = document.getElementById("assistant-state");
      const stateTxt = stateEl ? stateEl.textContent.toUpperCase() : "";
      const isSpeaking =
        (orbEl && (orbEl.classList.contains("speaking") || orbEl.classList.contains("listening"))) ||
        stateTxt.includes("SPEAK") ||
        stateTxt.includes("FALANDO") ||
        stateTxt.includes("LISTEN");

      pulse += isSpeaking ? 0.14 : 0.03;
      const wave = isSpeaking ? Math.sin(pulse) * 8 : Math.sin(pulse) * 1.5;
      const radius = Math.min(w, h) * 0.36 + wave;
      angle += isSpeaking ? 0.015 : 0.0045;

      const cosA = Math.cos(angle);
      const sinA = Math.sin(angle);

      for (let i = 0; i < particles.length; i++) {
        const p = particles[i];
        const rx = p.x * cosA - p.z * sinA;
        const rz = p.z * cosA + p.x * sinA;
        const scale = 2.5 / (2.5 - rz);
        const px = w / 2 + rx * radius * scale;
        const py = h / 2 + p.y * radius * scale;
        const alpha = Math.max(0.18, (rz + 1.2) / 2.2);

        ctx.fillStyle = isSpeaking
          ? `rgba(180, 235, 255, ${alpha})`
          : `rgba(215, 222, 230, ${alpha * 0.88})`;
        const size = rz > 0 ? 1.8 : 1.1;
        ctx.fillRect(px, py, size, size);
      }
      requestAnimationFrame(render);
    }
    render();
  }

  // 4. Corrige palavras coladas nas mensagens do chat automaticamente
  function watchChatSpacing() {
    const box = document.getElementById("messages");
    if (!box) return;
    const obs = new MutationObserver(function () {
      const bubbles = box.querySelectorAll(".message, .msg, p, div");
      bubbles.forEach(function (el) {
        if (el.children.length === 0 && el.textContent && el.textContent.length > 15) {
          // Insere espaço após pontuação colada em letra (ex: "tela,as" -> "tela, as")
          const fixed = el.textContent.replace(/([.,!?;:])([A-Za-zÀ-ÿ])/g, "$1 $2");
          if (fixed !== el.textContent) el.textContent = fixed;
        }
      });
    });
    obs.observe(box, { childList: true, subtree: true, characterData: true });
  }

  // 5. Cliques dos botões + Tecla H + Relógio
  document.addEventListener("click", function (ev) {
    if (ev.target.closest("#btn-toggle-clean")) {
      document.body.classList.toggle("clean-hud");
      return;
    }
    const cmdBtn = ev.target.closest("[data-jarvis-cmd]");
    if (cmdBtn) {
      ev.preventDefault();
      sendQuickCommand(cmdBtn.getAttribute("data-jarvis-cmd"));
      return;
    }
    if (ev.target.closest("#btn-pick-music")) {
      ev.preventDefault();
      const name = window.prompt("Nome da música (ex: My Phonk):");
      if (name && name.trim()) {
        sendQuickCommand("toque a música " + name.trim() + " no player remoto");
      }
      return;
    }
    if (ev.target.closest("#btn-pick-wallpaper")) {
      ev.preventDefault();
      const wp = window.prompt("Nome da imagem para o papel de parede:");
      if (wp && wp.trim()) {
        sendQuickCommand("coloque a imagem " + wp.trim() + " como papel de parede");
      }
    }
  });

  document.addEventListener("keydown", function (ev) {
    if (ev.target && ["INPUT", "TEXTAREA"].includes(ev.target.tagName)) return;
    if (ev.key === "h" || ev.key === "H") {
      document.body.classList.toggle("clean-hud");
    }
  });

  function startClock() {
    const el = document.getElementById("hud-clock");
    if (!el) return;
    const tick = () => (el.textContent = new Date().toLocaleTimeString("pt-BR"));
    tick();
    setInterval(tick, 1000);
  }

  window.addEventListener("DOMContentLoaded", function () {
    initParticleSphere();
    watchChatSpacing();
    startClock();
  });
})();
