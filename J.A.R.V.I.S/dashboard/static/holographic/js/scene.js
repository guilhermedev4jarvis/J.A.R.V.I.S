// Fundo 3D (Three.js): partículas, grade, esqueleto das mãos e cordas musicais. Falha de WebGL não derruba o app.
import { loadThree } from "./lib.js";
import { BONES } from "./hands.js";
export class Scene {
  async init(canvas) {
    try { this.T = await loadThree(); } catch (e) { this.failed = "Three.js indisponível (sem rede e sem vendor/)"; return false; }
    const T = this.T, mobile = matchMedia("(pointer:coarse)").matches;
    try { this.r = new T.WebGLRenderer({ canvas, alpha: true, antialias: !mobile, powerPreference: "high-performance" }); }
    catch (e) { this.failed = "WebGL indisponível"; return false; }
    this.r.setPixelRatio(Math.min(devicePixelRatio, mobile ? 1.5 : 2));
    this.s = new T.Scene(); this.cam = new T.PerspectiveCamera(55, 1, 0.1, 100); this.cam.position.z = 6;
    const n = mobile ? 500 : 1600, pos = new Float32Array(n * 3);
    for (let i = 0; i < n * 3; i += 3) { pos[i] = (Math.random() - .5) * 30; pos[i + 1] = (Math.random() - .5) * 18; pos[i + 2] = (Math.random() - .5) * 20 - 4; }
    const g = new T.BufferGeometry(); g.setAttribute("position", new T.BufferAttribute(pos, 3));
    this.pts = new T.Points(g, new T.PointsMaterial({ color: 0x4fd8ff, size: 0.045, transparent: true, opacity: .7, depthWrite: false }));
    this.s.add(this.pts);
    const grid = new T.GridHelper(40, 40, 0x0b5a7a, 0x082a3c); grid.position.y = -5; grid.material.transparent = true; grid.material.opacity = .45; this.s.add(grid);
    this.hands = [0, 1].map(() => {
      const seg = new T.LineSegments(new T.BufferGeometry(), new T.LineBasicMaterial({ color: 0x7df9ff, transparent: true, opacity: .9 }));
      seg.geometry.setAttribute("position", new T.BufferAttribute(new Float32Array(BONES.length * 6), 3));
      const dots = new T.Points(new T.BufferGeometry(), new T.PointsMaterial({ color: 0xffffff, size: .09 }));
      dots.geometry.setAttribute("position", new T.BufferAttribute(new Float32Array(21 * 3), 3));
      seg.visible = dots.visible = false; this.s.add(seg, dots); return { seg, dots };
    });
    this.strings = []; this.show = true; this.mode = "chat";
    addEventListener("resize", () => this.resize()); this.resize();
    this.t0 = performance.now(); this._loop(); return true;
  }
  resize() { if (!this.r) return; const w = innerWidth, h = innerHeight; this.r.setSize(w, h, false); this.cam.aspect = w / h; this.cam.updateProjectionMatrix(); }
  // landmarks normalizados (x já espelhado) -> espaço da cena
  toWorld(p) { const h = 2 * Math.tan(this.cam.fov * Math.PI / 360) * this.cam.position.z; return [(p.x - .5) * h * this.cam.aspect, (.5 - p.y) * h, -p.z * 6]; }
  setHands(hands) {
    this.hands.forEach((hh, i) => {
      const hd = hands[i]; hh.seg.visible = hh.dots.visible = !!hd && this.show; if (!hd) return;
      const w = hd.lm.map(p => this.toWorld(p)), a = hh.seg.geometry.attributes.position.array, d = hh.dots.geometry.attributes.position.array;
      BONES.forEach(([x, y], k) => { a.set(w[x], k * 6); a.set(w[y], k * 6 + 3); }); w.forEach((p, k) => d.set(p, k * 3));
      hh.seg.geometry.attributes.position.needsUpdate = hh.dots.geometry.attributes.position.needsUpdate = true;
    });
  }
  setStrings(defs) {   // defs: [{y (0..1 tela), x0, x1, color}]
    const T = this.T; if (!T) return;
    this.strings.forEach(s => { this.s.remove(s.line); s.line.geometry.dispose(); }); this.strings = [];
    defs.forEach(d => {
      const g = new T.BufferGeometry(), N = 40; g.setAttribute("position", new T.BufferAttribute(new Float32Array(N * 3), 3));
      const line = new T.Line(g, new T.LineBasicMaterial({ color: d.color || 0xffd36e })); this.s.add(line);
      const [ax, ay] = this.toWorld({ x: d.x0, y: d.y, z: 0 }), [bx] = this.toWorld({ x: d.x1, y: d.y, z: 0 });
      this.strings.push({ line, ax, bx, y: ay, amp: 0, N });
    });
  }
  pluck(i, a = 1) { if (this.strings[i]) this.strings[i].amp = Math.min(.6, a * .4); }
  _loop = () => {
    requestAnimationFrame(this._loop); if (document.hidden) return;
    const t = (performance.now() - this.t0) / 1000;
    this.pts.rotation.y = t * 0.02; this.pts.position.y = Math.sin(t * .2) * .2;
    this.strings.forEach(s => {
      const a = s.line.geometry.attributes.position.array; s.amp *= .96;
      for (let k = 0; k < s.N; k++) { const u = k / (s.N - 1); a[k * 3] = s.ax + (s.bx - s.ax) * u; a[k * 3 + 1] = s.y + Math.sin(u * Math.PI) * s.amp * Math.sin(t * 60 + u * 9); a[k * 3 + 2] = 0; }
      s.line.geometry.attributes.position.needsUpdate = true;
    });
    this.r.render(this.s, this.cam);
  };
}
