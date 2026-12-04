// Máquina de estados de gestos — lógica pura (sem DOM), testável em Node.
export const DEFAULTS = {
  pinchOn: 0.32, pinchOff: 0.48,   // razão (polegar-indicador)/(tamanho da palma), com histerese
  stableFrames: 3, smooth: 0.5,
  palmHoldMs: 700, fistHoldMs: 600,
  swipeDist: 0.30, swipeWindowMs: 280, swipeCooldownMs: 900,
  stillSpeed: 0.02, stillMs: 1800,
  twoHandStep: 1.4, twoHandCooldownMs: 900,
  lostMs: 700,
};
const d = (a, b) => Math.hypot(a.x - b.x, a.y - b.y, (a.z - b.z) * 0.5);
const TIPS = [[8, 6], [12, 10], [16, 14], [20, 18]];

export function analyzeHand(lm) {
  const scale = d(lm[0], lm[9]) || 1e-6;
  const pinchRatio = d(lm[4], lm[8]) / scale;
  const ext = TIPS.map(([t, p]) => d(lm[t], lm[0]) > d(lm[p], lm[0]) * 1.12);
  const nExt = ext.filter(Boolean).length;
  return { scale, pinchRatio, ext, nExt, cursor: { x: lm[8].x, y: lm[8].y }, center: { x: lm[9].x, y: lm[9].y } };
}

export class GestureEngine {
  constructor(cfg = {}) { this.cfg = { ...DEFAULTS, ...cfg }; this.reset(); }
  reset() { this.h = {}; this.paused = false; this.two = null; this.lastTwo = -Infinity; this.lastSeen = 0; this.lost = false; }
  calibrate(openRatio, pinchedRatio) {
    if (!(openRatio > pinchedRatio * 1.5)) return false;
    this.cfg.pinchOn = pinchedRatio + (openRatio - pinchedRatio) * 0.30;
    this.cfg.pinchOff = pinchedRatio + (openRatio - pinchedRatio) * 0.50;
    return true;
  }
  _state(id) {
    return this.h[id] ||= { pinch: false, pose: "other", cand: "other", candN: 0, since: 0, fired: false,
      cur: null, hist: [], lastSwipe: -Infinity, stillSince: 0 };
  }
  // hands: [{id:'Left'|'Right', lm:[21 pts normalizados, x já espelhado]}]; t em ms
  update(hands, t) {
    const c = this.cfg, ev = [];
    if (!hands.length) {
      if (!this.lost && this.lastSeen && t - this.lastSeen > c.lostMs) { this.reset(); this.lost = true; ev.push({ type: "lost" }); }
      return ev;
    }
    if (this.lost) { this.lost = false; ev.push({ type: "found" }); }
    this.lastSeen = t;
    const seen = new Set();
    for (const hd of hands) {
      const id = hd.id; seen.add(id);
      const s = this._state(id), a = analyzeHand(hd.lm);
      const raw = a.cursor;
      if (!s.cur) s.cur = { ...raw };
      const sp = Math.hypot(raw.x - s.cur.x, raw.y - s.cur.y);
      const al = Math.min(0.95, c.smooth + sp * 4);
      s.cur.x += (raw.x - s.cur.x) * al; s.cur.y += (raw.y - s.cur.y) * al;
      const wasPinch = s.pinch;
      s.pinch = wasPinch ? a.pinchRatio < c.pinchOff : a.pinchRatio < c.pinchOn;
      const cand = s.pinch ? "pinch" : a.nExt >= 4 ? "open" : a.nExt === 0 ? "fist" : (a.ext[0] && a.nExt === 1) ? "point" : "other";
      if (cand === s.cand) s.candN++; else { s.cand = cand; s.candN = 1; }
      if (s.candN >= c.stableFrames && cand !== s.pose) { s.pose = cand; s.since = t; s.fired = false; }
      s.hist.push({ x: a.center.x, y: a.center.y, t });
      while (s.hist.length && t - s.hist[0].t > c.swipeWindowMs) s.hist.shift();
      const first = s.hist[0], dt = Math.max(1, t - first.t) / 1000;
      const speed = Math.hypot(a.center.x - first.x, a.center.y - first.y) / dt;
      if (s.pose !== "pinch") {
        if (speed < c.stillSpeed) {
          if (!s.stillSince) s.stillSince = t;
          if (!this.paused && t - s.stillSince > c.stillMs) { this.paused = true; ev.push({ type: "paused" }); }
        } else { s.stillSince = 0; if (this.paused) { this.paused = false; ev.push({ type: "resumed" }); } }
      } else s.stillSince = 0;
      const base = { hand: id, x: s.cur.x, y: s.cur.y, depth: a.scale };
      ev.push({ type: "cursor", pose: s.pose, ...base });
      if (this.paused) continue;
      if (s.pinch && !wasPinch) ev.push({ type: "pinch_start", ...base });
      else if (s.pinch) ev.push({ type: "pinch_move", ...base });
      else if (wasPinch) ev.push({ type: "pinch_end", ...base });
      if (s.pose === "open" && !s.fired && t - s.since > c.palmHoldMs) { s.fired = true; ev.push({ type: "palm_hold", ...base }); }
      if (s.pose === "fist" && !s.fired && t - s.since > c.fistHoldMs) { s.fired = true; ev.push({ type: "fist_hold", ...base }); }
      if (s.pose === "open" && t - s.lastSwipe > c.swipeCooldownMs && s.hist.length > 1) {
        const dx = a.center.x - first.x, dy = a.center.y - first.y;
        if (Math.abs(dx) > c.swipeDist && Math.abs(dy) < Math.abs(dx) * 0.5) {
          s.lastSwipe = t; s.hist.length = 0; ev.push({ type: "swipe", dir: dx > 0 ? "right" : "left", ...base });
        }
      }
    }
    for (const id of Object.keys(this.h)) if (!seen.has(id)) {
      if (this.h[id].pinch && !this.paused) ev.push({ type: "pinch_end", hand: id, ...this.h[id].cur });
      delete this.h[id];
    }
    if (hands.length === 2 && !this.paused) {
      const [A, B] = hands.map(x => this.h[x.id]);
      const ok = A && B && ((A.pinch && B.pinch) || (A.pose === "open" && B.pose === "open"));
      if (ok) {
        const dist = Math.hypot(A.cur.x - B.cur.x, A.cur.y - B.cur.y);
        if (!this.two) this.two = { base: dist };
        const ratio = dist / Math.max(1e-6, this.two.base);
        ev.push({ type: "two_hand_ratio", ratio });
        if (t - this.lastTwo > c.twoHandCooldownMs) {
          if (ratio > c.twoHandStep) { this.lastTwo = t; this.two = { base: dist }; ev.push({ type: "expand" }); }
          else if (ratio < 1 / c.twoHandStep) { this.lastTwo = t; this.two = { base: dist }; ev.push({ type: "collapse" }); }
        }
      } else this.two = null;
    } else this.two = null;
    return ev;
  }
}
