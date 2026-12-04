// Renderiza diagramas/gráficos a partir de DADOS (nunca HTML). Todo texto via textContent.
const NS = "http://www.w3.org/2000/svg";
const el = (n, a = {}, t) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (t != null) e.textContent = t; return e; };

export function layoutNodes(nodes, edges) {
  const layer = Object.fromEntries(nodes.map(n => [n.id, 0]));
  for (let i = 0; i < nodes.length; i++) {            // relaxamento limitado (tolera ciclos)
    let ch = false;
    for (const e of edges) if (layer[e.to] < layer[e.from] + 1 && layer[e.from] < nodes.length) { layer[e.to] = layer[e.from] + 1; ch = true; }
    if (!ch) break;
  }
  const cols = {}; nodes.forEach(n => (cols[layer[n.id]] ||= []).push(n));
  const W = 150, H = 44, GX = 60, GY = 22, pos = {};
  const nCols = Object.keys(cols).length, maxRows = Math.max(...Object.values(cols).map(c => c.length));
  Object.entries(cols).forEach(([c, list]) => list.forEach((n, i) => {
    pos[n.id] = { x: 10 + c * (W + GX), y: 10 + i * (H + GY) + (maxRows - list.length) * (H + GY) / 2, w: W, h: H };
  }));
  return { pos, width: 20 + nCols * (W + GX) - GX, height: 20 + maxRows * (H + GY) - GY };
}

export function renderDiagram(host, { nodes, edges }) {
  const { pos, width, height } = layoutNodes(nodes, edges);
  const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, class: "diagram", role: "img" });
  const defs = el("defs"), m = el("marker", { id: "arr", viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse" });
  m.append(el("path", { d: "M0 0L10 5L0 10z", fill: "currentColor" })); defs.append(m); svg.append(defs);
  for (const e of edges) {
    const a = pos[e.from], b = pos[e.to]; if (!a || !b) continue;
    const x1 = a.x + a.w, y1 = a.y + a.h / 2, x2 = b.x, y2 = b.y + b.h / 2, mx = (x1 + x2) / 2;
    svg.append(el("path", { d: `M${x1} ${y1}C${mx} ${y1} ${mx} ${y2} ${x2} ${y2}`, class: "edge", "marker-end": "url(#arr)" }));
    if (e.label) svg.append(el("text", { x: mx, y: (y1 + y2) / 2 - 4, class: "elabel", "text-anchor": "middle" }, e.label));
  }
  for (const n of nodes) {
    const p = pos[n.id]; const g = el("g", { class: "node" });
    g.append(el("rect", { x: p.x, y: p.y, width: p.w, height: p.h, rx: 8 }));
    const words = n.label.split(/\s+/), lines = []; let cur = "";
    for (const w of words) { if ((cur + " " + w).trim().length > 20) { lines.push(cur); cur = w; } else cur = (cur + " " + w).trim(); }
    lines.push(cur);
    lines.slice(0, 2).forEach((ln, i, arr) => g.append(el("text", { x: p.x + p.w / 2, y: p.y + p.h / 2 + (i - (arr.length - 1) / 2) * 13 + 4, "text-anchor": "middle" }, ln)));
    svg.append(g);
  }
  host.replaceChildren(svg);
}

export function renderChart(host, { kind, labels, values }) {
  const W = 360, H = 200, pad = 28, max = Math.max(...values, 0) || 1, min = Math.min(...values, 0);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img" });
  const y = v => H - pad - ((v - min) / (max - min || 1)) * (H - pad * 2), step = (W - pad * 2) / values.length;
  svg.append(el("line", { x1: pad, y1: y(Math.max(0, min)), x2: W - pad, y2: y(Math.max(0, min)), class: "axis" }));
  if (kind === "line") {
    const pts = values.map((v, i) => `${pad + step * (i + .5)},${y(v)}`);
    svg.append(el("polyline", { points: pts.join(" "), class: "line", fill: "none" }));
    values.forEach((v, i) => svg.append(el("circle", { cx: pad + step * (i + .5), cy: y(v), r: 3, class: "dot" })));
  } else values.forEach((v, i) => {
    const y0 = y(Math.max(0, min)), y1 = y(v);
    svg.append(el("rect", { x: pad + step * i + step * .15, y: Math.min(y0, y1), width: step * .7, height: Math.abs(y0 - y1), class: "bar", rx: 2 }));
  });
  const every = Math.ceil(values.length / 8);
  labels.forEach((l, i) => { if (i % every === 0) svg.append(el("text", { x: pad + step * (i + .5), y: H - 8, class: "elabel", "text-anchor": "middle" }, l.slice(0, 8))); });
  svg.append(el("text", { x: 4, y: 12, class: "elabel" }, String(max)));
  host.replaceChildren(svg);
}
