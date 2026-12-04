// Cliente Gemini Live via backend (/ws/holo). A chave nunca chega ao navegador.
const WORKLET = `class P extends AudioWorkletProcessor{constructor(){super();this.b=[];this.r=sampleRate/16000;this.p=0}
process(i){const c=i[0][0];if(!c)return true;for(let k=0;k<c.length;k++){this.p+=1;if(this.p>=this.r){this.p-=this.r;this.b.push(Math.max(-1,Math.min(1,c[k])))}}
if(this.b.length>=1600){const o=new Int16Array(this.b.length);for(let k=0;k<o.length;k++)o[k]=this.b[k]*32767;this.port.postMessage(o.buffer,[o.buffer]);this.b=[]}return true}}
registerProcessor('pcm16k',P)`;

export class LiveClient {
  constructor(handlers) { this.h = handlers; this.ws = null; this.wantOn = false; this.retry = 0; this.mic = null; this.vol = 1; this.playing = []; this.level = 0; }
  _emit(n, ...a) { try { this.h[n]?.(...a); } catch (e) { console.error(e); } }
  connect(token) {
    this.token = token; this.wantOn = true;
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = this.ws = new WebSocket(`${proto}://${location.host}/ws/holo?token=${encodeURIComponent(token)}`);
    ws.binaryType = "arraybuffer";
    ws.onopen = () => { this.retry = 0; this._emit("state", "connecting"); };
    ws.onmessage = ev => {
      if (typeof ev.data !== "string") return this._play(ev.data);
      let m; try { m = JSON.parse(ev.data); } catch { return; }
      if (m.type === "interrupted") this.flush();
      this._emit(m.type, m);
    };
    ws.onclose = ev => {
      this.ws = null;
      if (!this.wantOn) return;
      if (ev.code === 4001) return this._emit("error", { code: "auth", text: "Sessão inválida. Faça login novamente." });
      if (ev.code === 4029) return this._emit("error", { code: "busy", text: "Limite de sessões simultâneas." });
      this._emit("state", "reconnecting");
      setTimeout(() => this.wantOn && this.connect(this.token), Math.min(1000 * 2 ** this.retry++, 15000));
    };
    ws.onerror = () => {};
  }
  get online() { return this.ws?.readyState === 1; }
  sendJSON(o) { if (this.online) this.ws.send(JSON.stringify(o)); return this.online; }
  sendText(t) { return this.sendJSON({ type: "text", text: t }); }
  sendImage(b64) { return this.sendJSON({ type: "image", data: b64 }); }
  toolResult(id, name, result) { this.sendJSON({ type: "tool_result", id, name, result }); }
  confirm(id, ok) { this.sendJSON({ type: "confirm", id, ok }); }
  close() { this.wantOn = false; this.stopMic(); this.flush(); this.ws?.close(); }

  async startMic(deviceId) {
    if (this.mic) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { deviceId: deviceId ? { exact: deviceId } : undefined, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      const ctx = new AudioContext(); await ctx.resume();
      const url = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
      await ctx.audioWorklet.addModule(url); URL.revokeObjectURL(url);
      const src = ctx.createMediaStreamSource(stream), node = new AudioWorkletNode(ctx, "pcm16k"), an = ctx.createAnalyser(); an.fftSize = 512;
      node.port.onmessage = e => { if (this.online && this.ws.bufferedAmount < 262144) this.ws.send(e.data); };
      src.connect(node); src.connect(an);
      const buf = new Uint8Array(an.fftSize);
      this._lv = setInterval(() => { an.getByteTimeDomainData(buf); let s = 0; for (const v of buf) s += (v - 128) ** 2; this.level = Math.min(1, Math.sqrt(s / buf.length) / 40); }, 60);
      this.mic = { stream, ctx, node };
      this._emit("mic", true);
    } catch (e) { this._emit("error", { code: "mic", text: e.name === "NotAllowedError" ? "Microfone negado pelo navegador." : "Microfone indisponível: " + e.message }); }
  }
  stopMic() {
    if (!this.mic) return;
    clearInterval(this._lv); this.level = 0;
    this.mic.stream.getTracks().forEach(t => t.stop()); this.mic.ctx.close(); this.mic = null;
    this.sendJSON({ type: "audio_end" }); this._emit("mic", false);
  }
  // reprodução 24 kHz PCM16
  _ensureOut() {
    if (this.out) return;
    this.out = new AudioContext({ sampleRate: 24000 }); this.gain = this.out.createGain(); this.gain.gain.value = this.vol; this.gain.connect(this.out.destination); this.t = 0;
    if (this.sinkId && this.out.setSinkId) this.out.setSinkId(this.sinkId).catch(() => {});
  }
  _play(ab) {
    this._ensureOut(); const c = this.out; if (c.state === "suspended") c.resume();
    const i16 = new Int16Array(ab, 0, ab.byteLength >> 1), f = new Float32Array(i16.length);
    for (let k = 0; k < f.length; k++) f[k] = i16[k] / 32768;
    const b = c.createBuffer(1, f.length, 24000); b.copyToChannel(f, 0);
    const s = c.createBufferSource(); s.buffer = b; s.connect(this.gain);
    this.t = Math.max(this.t, c.currentTime + 0.03); s.start(this.t); this.t += b.duration;
    this.playing.push(s); s.onended = () => { this.playing = this.playing.filter(x => x !== s); if (!this.playing.length) this._emit("speaking", false); };
    this._emit("speaking", true);
  }
  flush() { this.playing.forEach(s => { try { s.stop(); } catch {} }); this.playing = []; if (this.out) this.t = this.out.currentTime; this._emit("speaking", false); }
  setVolume(v) { this.vol = v; if (this.gain) this.gain.gain.value = v; }
  async setSink(id) { this.sinkId = id; if (this.out?.setSinkId) await this.out.setSinkId(id).catch(() => {}); }
}
