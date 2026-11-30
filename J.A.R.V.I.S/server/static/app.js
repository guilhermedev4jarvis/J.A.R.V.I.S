(() => {
'use strict';
const $ = (id) => document.getElementById(id);
const login = $('login'), app = $('app'), loginForm = $('login-form');
let token = sessionStorage.getItem('jarvis_remote_token') || '';
let ws = null, audioCtx = null, micStream = null, processor = null, micSource = null;
let continuous = false, recording = false, nextPlayAt = 0, pendingConfirmation = null;
let installPrompt = null, reconnectTimer = null;
const toast = (message) => {
const el = $('toast');
if (!el) return;
el.textContent = message;
el.classList.add('show');
setTimeout(() => el.classList.remove('show'), 2600);
};
const authHeaders = () => ({ 'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json' });
async function api(path, options) {
options = options || {};
const response = await fetch(path, Object.assign({}, options, { headers: Object.assign({}, authHeaders(), options.headers || {}) }));
if (response.status === 401) logout();
if (!response.ok) {
let detail = 'HTTP ' + response.status;
try { detail = (await response.json()).detail || detail; } catch (err) {}
throw new Error(detail);
}
return response.json();
}
function showApp() {
login.classList.add('hidden');
app.classList.remove('hidden');
connect();
refreshMissions();
refreshEvents();
}
function logout() {
stopMic().catch(function() {});
if (ws) ws.close();
ws = null;
sessionStorage.removeItem('jarvis_remote_token');
token = '';
app.classList.add('hidden');
login.classList.remove('hidden');
$('connection').classList.remove('online');
$('connection').innerHTML = ' DESCONECTADO';
}
loginForm.addEventListener('submit', async (e) => {
e.preventDefault();
$('login-error').textContent = '';
const value = $('access-token').value.trim();
try {
const res = await fetch('/api/login', {
method: 'POST',
headers: { 'Content-Type': 'application/json' },
body: JSON.stringify({ token: value })
});
if (!res.ok) throw new Error('Token invalido ou servidor indisponivel.');
token = value;
sessionStorage.setItem('jarvis_remote_token', token);
showApp();
} catch (err) {
$('login-error').textContent = err.message;
}
});
$('logout').addEventListener('click', logout);
if (token) showApp();
function wsSend(data) {
if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(data));
}
function connect() {
if (!token) return;
if (ws) { try { ws.close(); } catch (err) {} }
const scheme = location.protocol === 'https:' ? 'wss:' : 'ws:';
ws = new WebSocket(scheme + '//' + location.host + '/ws');
ws.onopen = () => wsSend({ type: 'auth', token: token });
ws.onmessage = (event) => { try { handleMessage(JSON.parse(event.data)); } catch (err) {} };
ws.onclose = () => {
$('connection').classList.remove('online');
$('connection').innerHTML = ' RECONEXAO';
$('assistant-state').textContent = 'OFFLINE';
$('voice-state').textContent = 'CONEXAO ENCERRADA';
if (token) { clearTimeout(reconnectTimer); reconnectTimer = setTimeout(connect, 2500); }
};
ws.onerror = () => toast('Falha no WebSocket remoto.');
}
function handleMessage(msg) {
switch (msg.type) {
case 'auth_ok':
$('connection').classList.add('online');
$('connection').innerHTML = ' CONECTADO';
$('voice-state').textContent = 'CANAL REMOTO ATIVO';
toast('Conexao com o J.A.R.V.I.S. estabelecida.');
break;
case 'telemetry': updateTelemetry(msg); break;
case 'user_message': addMessage('user', msg.text); break;
case 'user_transcript': addMessage('user', msg.text); break;
case 'assistant_delta': appendAssistant(msg.text); break;
case 'assistant_text': addMessage('jarvis', msg.text); break;
case 'assistant_audio': playPCM(msg.audio, msg.sample_rate || 24000); break;
case 'play_remote_audio': {
const audio = $('jarvis-remote-player');
const title = $('remote-track-title');
if (title) title.textContent = 'Tocando agora: ' + (msg.title || 'Faixa');
if (audio && msg.url) {
audio.src = msg.url;
audio.load();
audio.play().catch(function() {
if (title) title.textContent += ' (toque em Play abaixo para iniciar)';
toast('Toque em Play no card de Audio Remoto.');
});
}
break;
}
case 'media_control': {
const audio = $('jarvis-remote-player');
if (audio) {
if (msg.command === 'pause') audio.pause();
if (msg.command === 'resume') audio.play();
if (msg.command === 'stop') { audio.pause(); audio.currentTime = 0; }
}
break;
}
case 'phone_auth_required': toast(msg.detail || 'Verificacao no celular exigida!'); runPhoneTripleAuth(); break;
      case 'confirmation_pending': showConfirmation(msg); break;
case 'confirmation_closed': closeConfirmation(msg.id); break;
case 'vision_image': displayVision(msg); break;
case 'error': toast(msg.message || 'Erro no servidor remoto.'); break;
case 'turn_complete': $('voice-state').textContent = 'RESPOSTA CONCLUIDA'; break;
default: break;
}
}
function updateTelemetry(data) {
const cpu = Number(data.cpu_percent), ram = Number(data.ram_percent);
if (Number.isFinite(cpu)) { $('cpu-value').textContent = cpu.toFixed(0) + '%'; $('cpu-bar').style.width = Math.max(0, Math.min(100, cpu)) + '%'; }
if (Number.isFinite(ram)) { $('ram-value').textContent = ram.toFixed(0) + '%'; $('ram-bar').style.width = Math.max(0, Math.min(100, ram)) + '%'; }
const state = String(data.state || 'offline').toUpperCase();
$('assistant-state').textContent = state;
$('engine-value').textContent = state;
$('engine-detail').textContent = data.session_ready ? 'Motor principal conectado' : 'Aguardando sessao ativa';
$('orb').className = 'orb ' + (state === 'SPEAKING' ? 'speaking' : state === 'LISTENING' ? 'listening active' : state === 'THINKING' ? 'active' : '');
$('voice-state').textContent = state === 'SPEAKING' ? 'SINTETIZANDO RESPOSTA' : state === 'THINKING' ? 'PROCESSANDO COMANDO' : state === 'LISTENING' ? 'ESCUTANDO' : 'PRONTO';
}
function addMessage(who, text) {
if (!text) return;
const box = $('messages');
const empty = box.querySelector('.empty-state');
if (empty) empty.remove();
const item = document.createElement('div');
item.className = 'message ' + who;
const label = document.createElement('small');
label.textContent = who === 'user' ? 'OPERADOR' : 'J.A.R.V.I.S.';
const body = document.createElement('div');
body.textContent = String(text);
item.append(label, body);
box.append(item);
box.scrollTop = box.scrollHeight;
}
let assistantPending = null;
function appendAssistant(text) {
if (!text) return;
if (!assistantPending || !assistantPending.isConnected) {
const box = $('messages');
const empty = box.querySelector('.empty-state');
if (empty) empty.remove();
const item = document.createElement('div');
item.className = 'message jarvis';
const label = document.createElement('small');
label.textContent = 'J.A.R.V.I.S.';
const body = document.createElement('div');
item.append(label, body);
box.append(item);
assistantPending = body;
}
const chunk = String(text);
const prev = assistantPending.textContent;
const needSpace = prev.length > 0 && !/\s$/.test(prev) && !/^\s/.test(chunk) && !/^[.,!?;:)]/.test(chunk);
assistantPending.textContent += (needSpace ? ' ' : '') + chunk;
$('messages').scrollTop = $('messages').scrollHeight;
}
function sendChat(text) {
const clean = String(text || '').trim();
if (!clean) return;
if (!ws || ws.readyState !== WebSocket.OPEN) { toast('Sem conexao com o servidor.'); return; }
wsSend({ type: 'chat', text: clean });
addMessage('user', clean);
assistantPending = null;
}
$('chat-form').addEventListener('submit', (e) => {
e.preventDefault();
sendChat($('chat-input').value);
$('chat-input').value = '';
});
if ($('btn-pick-music')) {
$('btn-pick-music').addEventListener('click', () => {
const name = prompt('Nome da musica (ex: My Phonk):');
if (name && name.trim()) sendChat('Use a ferramenta remote_music_player para tocar: ' + name.trim());
});
}
if ($('btn-pause-music')) {
$('btn-pause-music').addEventListener('click', () => { const a = $('jarvis-remote-player'); if (a) a.pause(); });
}
if ($('btn-resume-music')) {
$('btn-resume-music').addEventListener('click', () => { const a = $('jarvis-remote-player'); if (a && a.src) a.play(); });
}
async function ensureAudioContext() {
if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
if (audioCtx.state === 'suspended') await audioCtx.resume();
}
function floatToPCM16(floatSamples) {
const out = new Int16Array(floatSamples.length);
for (let i = 0; i < floatSamples.length; i++) {
const s = Math.max(-1, Math.min(1, floatSamples[i]));
out[i] = s < 0 ? s * 32768 : s * 32767;
}
return out;
}
function downsample(input, inRate, outRate) {
if (inRate === outRate) return input;
const ratio = inRate / outRate, length = Math.floor(input.length / ratio), result = new Float32Array(length);
for (let i = 0; i < length; i++) {
const start = Math.floor(i * ratio), end = Math.min(input.length, Math.floor((i + 1) * ratio));
let sum = 0;
for (let j = start; j < end; j++) sum += input[j];
result[i] = sum / Math.max(1, end - start);
}
return result;
}
async function startMic() {
if (recording) return;
if (!ws || ws.readyState !== WebSocket.OPEN) throw new Error('WebSocket nao conectado.');
await ensureAudioContext();
micStream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
micSource = audioCtx.createMediaStreamSource(micStream);
processor = audioCtx.createScriptProcessor(2048, 1, 1);
processor.onaudioprocess = (event) => {
if (!recording || !ws || ws.readyState !== WebSocket.OPEN) return;
const data = event.inputBuffer.getChannelData(0);
const pcm = floatToPCM16(downsample(data, audioCtx.sampleRate, 16000));
if (pcm.length) ws.send(pcm.buffer);
};
micSource.connect(processor);
processor.connect(audioCtx.destination);
recording = true;
wsSend({ type: 'audio_start' });
$('mic').classList.add('recording');
$('mic-label').textContent = 'CAPTURANDO AUDIO';
$('orb').classList.add('listening');
}
async function stopMic() {
if (!recording && !micStream) return;
recording = false;
try { if (processor) { processor.disconnect(); processor.onaudioprocess = null; } } catch (err) {}
try { if (micSource) micSource.disconnect(); } catch (err) {}
try { if (micStream) micStream.getTracks().forEach(t => t.stop()); } catch (err) {}
processor = micSource = micStream = null;
wsSend({ type: 'audio_end' });
$('mic').classList.remove('recording');
$('mic-label').textContent = continuous ? 'MODO CONTINUO ATIVO' : 'APERTAR PARA FALAR';
}
  const micButton = $('mic');
  micButton.style.touchAction = 'none';
  micButton.style.userSelect = 'none';
  micButton.addEventListener('contextmenu', (e) => e.preventDefault());
  micButton.addEventListener('click', async (e) => {
    if (continuous) return;
    e.preventDefault();
    if (!recording) {
      try {
        await startMic();
        $('mic-label').textContent = 'OUVINDO... (TOQUE P/ ENVIAR)';
      } catch (err) {
        toast(err.message || 'Microfone indisponivel.');
      }
    } else {
      await stopMic();
      $('mic-label').textContent = 'APERTAR PARA FALAR';
    }
  });
$('continuous').addEventListener('click', async () => {
continuous = !continuous;
$('continuous').setAttribute('aria-pressed', String(continuous));
if (continuous) {
try { await startMic(); $('mic-label').textContent = 'MODO CONTINUO ATIVO'; }
catch (err) { continuous = false; $('continuous').setAttribute('aria-pressed', 'false'); toast(err.message); }
} else {
await stopMic();
$('mic-label').textContent = 'APERTAR PARA FALAR';
}
});
$('interrupt').addEventListener('click', () => { wsSend({ type: 'interrupt' }); toast('Interrupcao solicitada.'); });
function playPCM(encoded, sampleRate) {
if (!encoded) return;
ensureAudioContext().then(() => {
const raw = atob(encoded), bytes = new Uint8Array(raw.length);
for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
const samples = new Int16Array(bytes.buffer, bytes.byteOffset, Math.floor(bytes.byteLength / 2));
if (!samples.length) return;
const buffer = audioCtx.createBuffer(1, samples.length, sampleRate);
const channel = buffer.getChannelData(0);
for (let i = 0; i < samples.length; i++) channel[i] = samples[i] / 32768;
const source = audioCtx.createBufferSource();
source.buffer = buffer;
source.connect(audioCtx.destination);
const now = audioCtx.currentTime;
nextPlayAt = Math.max(now + 0.02, nextPlayAt);
source.start(nextPlayAt);
nextPlayAt += buffer.duration;
}).catch(function() {});
}
async function captureVision(source) {
try {
const data = await api('/api/vision', { method: 'POST', body: JSON.stringify({ source: source, analyze: false }) });
displayVision(data);
toast(source === 'screen' ? 'Captura da tela recebida.' : 'Frame da webcam recebido.');
} catch (err) { toast(err.message); }
}
function displayVision(data) {
if (!data.image_base64) return;
$('vision-image').src = 'data:' + (data.mime_type || 'image/jpeg') + ';base64,' + data.image_base64;
$('vision-image').classList.remove('hidden');
$('vision-placeholder').classList.add('hidden');
$('vision-label').textContent = 'SOURCE: ' + String(data.source || 'REMOTE').toUpperCase();
}
$('screen-shot').addEventListener('click', () => captureVision('screen'));
$('webcam-shot').addEventListener('click', () => captureVision('webcam'));

  async function syncAuthModeLabel() {
    try {
      const d = await api('/api/auth/mode');
      const btn = $('btn-auth-mode');
      if (btn) btn.textContent = 'MODO AUTH: ' + (d.mode === 'celular' ? 'SEMPRE CELULAR' : 'SEMPRE PC');
    } catch (e) {}
  }
  if ($('btn-auth-mode')) {
    syncAuthModeLabel();
    $('btn-auth-mode').addEventListener('click', async () => {
      try {
        const cur = await api('/api/auth/mode');
        const next = cur.mode === 'celular' ? 'computador' : 'celular';
        const res = await api('/api/auth/mode', { method: 'POST', body: JSON.stringify({ mode: next }) });
        $('btn-auth-mode').textContent = 'MODO AUTH: ' + (res.mode === 'celular' ? 'SEMPRE CELULAR' : 'SEMPRE PC');
        toast('Modo de verificacao alterado para: ' + res.mode.toUpperCase());
        addMessage('jarvis', 'Protocolo de seguranca alterado: verificacao sempre pelo ' + res.mode.toUpperCase() + '.');
      } catch (err) { toast(err.message); }
    });
  }
  async function runPhoneTripleAuth() {
    try {
      const pwd = prompt('ETAPA 1/3 - Digite sua SENHA MESTRA do J.A.R.V.I.S.:');
      if (!pwd) return;
      const human = confirm('ETAPA 2/3 - CONFIRMACAO HUMANA: Voce confirma ser o operador humano autorizando esta acao?');
      if (!human) { toast('Confirmacao humana cancelada.'); return; }
toast('ETAPA 3/3 - Abrindo camera frontal para reconhecimento facial...');
const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user' }, audio: false });
const video = document.createElement('video');
video.srcObject = stream;
video.muted = true;
await video.play();
await new Promise(r => setTimeout(r, 350));
const canvas = document.createElement('canvas');
canvas.width = video.videoWidth || 480;
canvas.height = video.videoHeight || 360;
canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
stream.getTracks().forEach(t => t.stop());
const b64 = canvas.toDataURL('image/jpeg', 0.9);
const res = await api('/api/biometric/triple', {
method: 'POST',
body: JSON.stringify({ password: pwd, human_confirmed: true, image_base64: b64 })
});
toast('VERIFICACAO TRIPLA APROVADA! Score: ' + res.score);
addMessage('jarvis', 'Autenticacao tripla pelo celular concluida (Senha + Humano + Facial score ' + res.score + '). Acoes criticas liberadas.');
} catch (err) {
toast('Falha na verificacao: ' + (err.message || err));
}
}
if ($('btn-triple-auth')) {
$('btn-triple-auth').addEventListener('click', runPhoneTripleAuth);
}


  if ($('btn-face-auth')) {
    $('btn-face-auth').addEventListener('click', async () => {
      try {
        toast('Abrindo camera frontal do celular para verificacao facial...');
        const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user' }, audio: false });
        const video = document.createElement('video');
        video.srcObject = stream;
        video.muted = true;
        await video.play();
        await new Promise(r => setTimeout(r, 350));
        const canvas = document.createElement('canvas');
        canvas.width = video.videoWidth || 480;
        canvas.height = video.videoHeight || 360;
        canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
        stream.getTracks().forEach(t => t.stop());
        const b64 = canvas.toDataURL('image/jpeg', 0.9);
        const res = await api('/api/biometric/face', { method: 'POST', body: JSON.stringify({ image_base64: b64 }) });
        if (res.accepted) {
          toast('BIOMETRIA APROVADA! Score: ' + res.score);
          addMessage('jarvis', 'Identidade facial confirmada pelo celular (score ' + res.score + '). Sessao autorizada, Senhor.');
        } else {
          toast('Rosto recusado: ' + (res.detail || 'nao corresponde'));
        }
      } catch (err) {
        toast('Erro na biometria facial: ' + (err.message || err));
      }
    });
  }

function showConfirmation(msg) {
pendingConfirmation = msg;
$('approval-title').textContent = msg.title || 'Aprovacao necessaria';
$('approval-detail').textContent = msg.detail || 'Uma acao sensivel esta aguardando sua confirmacao.';
$('approval-modal').classList.remove('hidden');
}
function closeConfirmation(id) {
if (!pendingConfirmation || !id || pendingConfirmation.id === id) {
$('approval-modal').classList.add('hidden');
pendingConfirmation = null;
}
}
async function answerApproval(approved) {
if (!pendingConfirmation) return;
const current = pendingConfirmation;
try {
await api('/api/confirmation/' + encodeURIComponent(current.id), { method: 'POST', body: JSON.stringify({ approved: approved }) });
toast(approved ? 'Acao aprovada.' : 'Acao recusada.');
} catch (err) { toast(err.message); }
closeConfirmation(current.id);
}
$('approve').addEventListener('click', () => answerApproval(true));
$('decline').addEventListener('click', () => answerApproval(false));
async function refreshMissions() {
try {
const data = await api('/api/missions');
const box = $('missions');
box.replaceChildren();
if (!data.missions.length) { box.innerHTML = 'Nenhuma missao registrada.'; return; }
data.missions.forEach(m => {
const row = document.createElement('div'); row.className = 'mission-row';
const title = document.createElement('strong'); title.textContent = m.name || m.id;
const meta = document.createElement('div'); meta.className = 'mission-meta';
const id = document.createElement('span'); id.textContent = m.id;
const state = document.createElement('span'); state.className = 'mission-status'; state.textContent = m.status;
meta.append(id, state); row.append(title, meta); box.append(row);
});
} catch (err) {}
}
async function refreshEvents() {
try {
const data = await api('/api/security/events');
const box = $('security-events');
box.replaceChildren();
if (!data.events.length) { box.innerHTML = 'Nenhum evento recente.'; return; }
data.events.slice().reverse().forEach(ev => {
const row = document.createElement('div'); row.className = 'event-row';
const title = document.createElement('strong'); title.textContent = ev.event || 'EVENTO';
const meta = document.createElement('small'); meta.textContent = new Date(Number(ev.ts || Date.now() / 1000) * 1000).toLocaleString();
row.append(title, meta); box.append(row);
});
} catch (err) {}
}
$('refresh-missions').addEventListener('click', refreshMissions);
setInterval(() => { if (token) { refreshMissions(); refreshEvents(); } }, 12000);
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    installPrompt = e;
    if ($('install')) $('install').textContent = 'INSTALAR APP';
  });
  if ($('install')) {
    $('install').addEventListener('click', async () => {
      if (installPrompt) {
        installPrompt.prompt();
        await installPrompt.userChoice;
        installPrompt = null;
        toast('Atalho criado com sucesso!');
        return;
      }
      const isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent);
      if (isIOS) {
        alert('Para criar o atalho no iPhone/iPad:\n1. Toque no icone Compartilhar (quadrado com seta para cima) na barra do Safari.\n2. Role e toque em Adicionar a Tela de Inicio.');
      } else {
        alert('Para criar o atalho:\n- Celular (Chrome/Edge): toque nos 3 pontinhos -> Adicionar a tela inicial / Instalar aplicativo.\n- PC (Chrome/Edge): clique no icone de instalacao na barra de endereco ou Menu -> Instalar pagina como app.');
      }
    });
  }
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/service-worker.js').catch(function() {});
document.addEventListener('visibilitychange', () => { if (document.hidden && recording && !continuous) stopMic(); });
})();