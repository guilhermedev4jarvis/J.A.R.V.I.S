// Modo musical: sintetizador Web Audio + cordas virtuais + detecção opcional de palmas.
const INSTR = {
  violao:  { notes: [82.41, 110, 146.83, 196, 246.94, 329.63], type: "sawtooth", cut: 2400, dec: 1.4, label: "Violão" },
  guitarra:{ notes: [82.41, 110, 146.83, 196, 246.94, 329.63], type: "square",   cut: 3800, dec: 1.0, label: "Guitarra" },
  sintetizador: { notes: [261.63, 293.66, 329.63, 392, 440, 523.25, 587.33, 659.25], type: "triangle", cut: 5000, dec: 0.9, label: "Sintetizador" },
  harpa:   { notes: [196, 220, 261.63, 293.66, 329.63, 392, 440, 523.25], type: "sine", cut: 6000, dec: 1.8, label: "Harpa" },
};
export class Music {
  constructor(onPluck) { this.onPluck = onPluck; this.inst = "violao"; this.vol = .6; this.ctx = null; this.last = []; this.active = false; this.clapSens = .5; }
  get strings() { return INSTR[this.inst].notes.length; }
  get instruments() { return Object.entries(INSTR).map(([k, v]) => [k, v.label]); }
  _ctx() { if (!this.ctx) { this.ctx = new AudioContext(); this.master = this.ctx.createGain(); this.master.gain.value = this.vol; this.master.connect(this.ctx.destination); } if (this.ctx.state === "suspended") this.ctx.resume(); return this.ctx; }
  setVolume(v) { this.vol = v; if (this.master) this.master.gain.value = v; }
  pluck(i, vel = 1) {
    const I = INSTR[this.inst], f = I.notes[i]; if (!f) return;
    const now = performance.now(); if (this.last[i] && now - this.last[i] < 90) return; this.last[i] = now;
    const c = this._ctx(), t = c.currentTime, g = c.createGain(), lp = c.createBiquadFilter();
    lp.type = "lowpass"; lp.frequency.setValueAtTime(I.cut * (.5 + vel * .5), t); lp.frequency.exponentialRampToValueAtTime(300, t + I.dec);
    g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(.5 * Math.min(1, .3 + vel), t + .005); g.gain.exponentialRampToValueAtTime(.001, t + I.dec);
    [0, 4].forEach(det => { const o = c.createOscillator(); o.type = I.type; o.frequency.value = f; o.detune.value = det; o.connect(lp); o.start(t); o.stop(t + I.dec + .1); });
    lp.connect(g); g.connect(this.master);
    this.onPluck?.(i, vel);
  }
  // clique de palmas: dois picos de energia separados por 120–700 ms
  async startClap() {
    if (this.clap) return;
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false } });
    const c = new AudioContext(), an = c.createAnalyser(); an.fftSize = 512; c.createMediaStreamSource(stream).connect(an);
    const buf = new Float32Array(an.fftSize); let prev = 0, spikes = [];
    const id = setInterval(() => {
      an.getFloatTimeDomainData(buf); let pk = 0; for (const v of buf) pk = Math.max(pk, Math.abs(v));
      const th = .9 - this.clapSens * .6, now = performance.now();
      if (pk > th && prev <= th && (!spikes.length || now - spikes.at(-1) > 120)) { spikes.push(now); spikes = spikes.filter(s => now - s < 700); if (spikes.length >= 2) { spikes = []; this.onClap?.(); } }
      prev = pk;
    }, 25);
    this.clap = { stream, c, id };
  }
  stopClap() { if (!this.clap) return; clearInterval(this.clap.id); this.clap.stream.getTracks().forEach(t => t.stop()); this.clap.c.close(); this.clap = null; }
}
