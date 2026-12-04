// Painéis flutuantes 3D (CSS 3D) — arrastar, redimensionar, minimizar, fechar (com desfazer).
let uid = 0;
export class PanelManager {
  constructor(stage, { onDetail, onChange } = {}) {
    this.stage = stage; this.panels = new Map(); this.selected = null; this.trash = [];
    this.onDetail = onDetail || (() => {}); this.onChange = onChange || (() => {});
    this.zTop = 10;
  }
  _spawnPos(w, h) {
    const n = this.panels.size, r = this.stage.getBoundingClientRect();
    return { x: Math.max(8, Math.min(r.width - w - 8, r.width / 2 - w / 2 + ((n % 5) - 2) * 36)),
             y: Math.max(8, Math.min(r.height - 80, r.height / 2 - h / 2 + ((n % 4) - 1.5) * 30)) };
  }
  add({ title, kind = "text", build, parent = null, w, h }) {
    const mobile = this.stage.clientWidth < 700;
    w = w || (mobile ? Math.min(this.stage.clientWidth - 16, 360) : kind === "text" ? 380 : 440);
    h = h || (mobile ? 260 : 300);
    const id = "p" + (++uid), p = { id, title, kind, w, h, z: 0, minimized: false, big: false, parent, ...this._spawnPos(w, h) };
    const e = document.createElement("section"); e.className = "panel"; e.dataset.id = id; e.dataset.kind = kind;
    const head = document.createElement("header"), tt = document.createElement("span"); tt.className = "ptitle"; tt.textContent = title;
    const mk = (cls, label, aria) => { const b = document.createElement("button"); b.className = cls; b.textContent = label; b.setAttribute("aria-label", aria); b.addEventListener("pointerdown", ev => ev.stopPropagation()); return b; };
    const bMin = mk("pmin", "–", "Minimizar"), bX = mk("pclose", "×", "Fechar");
    bMin.onclick = () => this.minimize(id); bX.onclick = () => this.close(id);
    if (parent && this.panels.has(parent)) { const t = document.createElement("small"); t.className = "pparent"; t.textContent = "↳ " + this.panels.get(parent).title; head.append(tt, t); } else head.append(tt);
    head.append(bMin, bX);
    const body = document.createElement("div"); body.className = "pbody";
    const grip = document.createElement("div"); grip.className = "pgrip"; grip.setAttribute("aria-label", "Redimensionar");
    e.append(head, body, grip); this.stage.append(e);
    p.el = e; p.body = body; this.panels.set(id, p);
    build?.(body, p);
    this._bindPointer(p, head, grip);
    this.select(id); this._apply(p); this.onChange(); return p;
  }
  addTextPanel({ title, text, sections, parent }) {
    return this.add({ title, kind: "text", parent, build: body => {
      if (text) for (const line of text.split(/\n+/)) { const pp = document.createElement("p"); pp.textContent = line; body.append(pp); }
      for (const s of sections || []) {
        const d = document.createElement("details"); d.className = "sec";
        const sm = document.createElement("summary"); sm.textContent = s.heading;
        const more = document.createElement("button"); more.className = "more"; more.textContent = "＋ detalhar";
        const bd = document.createElement("div"); bd.className = "secbody"; bd.textContent = s.body || "";
        more.addEventListener("click", ev => { ev.preventDefault(); ev.stopPropagation(); this.onDetail(this.selected, s.heading); more.disabled = true; more.textContent = "pedido…"; setTimeout(() => { more.disabled = false; more.textContent = "＋ detalhar"; }, 8000); });
        sm.append(more); d.append(sm, bd); body.append(d);
      }
    }});
  }
  get(id) { return this.panels.get(id); }
  _apply(p) {
    const s = p.el.style;
    s.width = p.w + "px"; s.height = p.minimized ? "" : p.h + "px";
    s.transform = `translate3d(${p.x}px,${p.y}px,${p.z}px)`;
    p.el.classList.toggle("min", p.minimized); p.el.classList.toggle("sel", this.selected === p.id);
  }
  select(id) {
    this.selected = id; const p = this.panels.get(id);
    this.panels.forEach(q => { q.z = q.id === id ? 50 : Math.max(-120, (q.z || 0) - 6); q.el.style.zIndex = q.id === id ? ++this.zTop : ""; this._apply(q); });
    return p;
  }
  move(id, x, y) { const p = this.panels.get(id); if (!p) return; const r = this.stage.getBoundingClientRect();
    p.x = Math.max(-p.w * .6, Math.min(r.width - p.w * .4, x)); p.y = Math.max(0, Math.min(r.height - 40, y)); this._apply(p); }
  resize(id, w, h) { const p = this.panels.get(id); if (!p) return; p.w = Math.max(220, Math.min(this.stage.clientWidth - 8, w)); p.h = Math.max(120, Math.min(this.stage.clientHeight - 8, h)); this._apply(p); }
  scaleBy(id, f) { const p = this.panels.get(id); if (p) this.resize(id, p.w * f, p.h * f); }
  minimize(id) { const p = this.panels.get(id); if (!p) return; p.minimized = !p.minimized; this._apply(p); this.onChange(); }
  close(id) { const p = this.panels.get(id); if (!p) return; p.onClose?.(); p.el.classList.add("closing");
    this.trash.push(p); if (this.trash.length > 10) this.trash.shift();
    this.panels.delete(id); if (this.selected === id) this.selected = [...this.panels.keys()].at(-1) || null;
    setTimeout(() => p.el.remove(), 180); this.onChange(); }
  restore() { const p = this.trash.pop(); if (!p) return false; p.el.classList.remove("closing"); this.stage.append(p.el); this.panels.set(p.id, p); this.select(p.id); this.onChange(); return true; }
  closeSecondary() { const keep = this.selected || [...this.panels.keys()].at(-1); [...this.panels.keys()].forEach(i => i !== keep && this.close(i)); }
  closeAll() { [...this.panels.keys()].forEach(i => this.close(i)); }
  expand() { const p = this.panels.get(this.selected); if (!p) return; p.big = true; p.minimized = false; this.resize(p.id, p.w * 1.35, p.h * 1.35); }
  collapse() { const p = this.panels.get(this.selected); if (!p) return; if (p.w > 300 && p.big) { p.big = false; this.resize(p.id, p.w / 1.35, p.h / 1.35); } else this.minimize(p.id); }
  panelAt(x, y) { const e = document.elementFromPoint(x, y)?.closest?.(".panel"); return e ? e.dataset.id : null; }
  _bindPointer(p, head, grip) {
    let mode = null, sx, sy, ox, oy, ow, oh;
    const down = m => ev => { if (ev.button > 0) return; ev.preventDefault(); this.select(p.id); mode = m; sx = ev.clientX; sy = ev.clientY; ox = p.x; oy = p.y; ow = p.w; oh = p.h; (ev.target.setPointerCapture?.(ev.pointerId)); };
    head.addEventListener("pointerdown", down("move")); grip.addEventListener("pointerdown", down("size"));
    p.el.addEventListener("pointerdown", () => this.select(p.id));
    const mv = ev => { if (!mode) return; const dx = ev.clientX - sx, dy = ev.clientY - sy; mode === "move" ? this.move(p.id, ox + dx, oy + dy) : this.resize(p.id, ow + dx, oh + dy); };
    const up = () => { mode = null; };
    head.addEventListener("pointermove", mv); grip.addEventListener("pointermove", mv);
    head.addEventListener("pointerup", up); grip.addEventListener("pointerup", up); head.addEventListener("pointercancel", up); grip.addEventListener("pointercancel", up);
  }
}
