import { GestureEngine, analyzeHand } from "../dashboard/static/holographic/js/gestures.js";
import assert from "node:assert/strict";
// mão sintética: pulso (0,0), MCP médio (9) a 0.2 acima; dedos estendidos ou dobrados
function hand(cx, cy, { ext = [1,1,1,1], pinch = false } = {}) {
  const lm = Array.from({ length: 21 }, () => ({ x: cx, y: cy, z: 0 }));
  lm[0] = { x: cx, y: cy + 0.2, z: 0 }; lm[9] = { x: cx, y: cy, z: 0 };
  [[8,6],[12,10],[16,14],[20,18]].forEach(([t,p], i) => {
    lm[p] = { x: cx + i*0.01, y: cy + 0.05, z: 0 };
    lm[t] = { x: cx + i*0.01, y: ext[i] ? cy - 0.15 : cy + 0.1, z: 0 };
  });
  lm[3] = { x: cx - 0.05, y: cy + 0.1, z: 0 };
  lm[4] = pinch ? { x: lm[8].x + 0.005, y: lm[8].y, z: 0 } : { x: cx - 0.15, y: cy, z: 0 };
  return lm;
}
const run = (eng, frames) => frames.flatMap(([hs, t]) => eng.update(hs, t));
const types = ev => ev.map(e => e.type);
let t = 0; const step = 33;
const seq = (h, n) => Array.from({ length: n }, () => [h, (t += step)]);

// 1) pinça: start -> move -> end, sem repetir start
{ const e = new GestureEngine(); t = 0;
  let ev = run(e, [...seq([{id:"Right", lm: hand(.5,.5)}], 5), ...seq([{id:"Right", lm: hand(.5,.5,{pinch:true})}], 6), ...seq([{id:"Right", lm: hand(.5,.5)}], 4)]);
  const ty = types(ev);
  assert.equal(ty.filter(x => x==="pinch_start").length, 1);
  assert.equal(ty.filter(x => x==="pinch_end").length, 1);
  assert.ok(ty.indexOf("pinch_start") < ty.indexOf("pinch_end")); }
// 2) palma aberta mantida dispara palm_hold uma única vez
{ const e = new GestureEngine(); t = 0;
  const ev = run(e, seq([{id:"Right", lm: hand(.5,.5)}], 60));
  assert.equal(types(ev).filter(x => x==="palm_hold").length, 1); }
// 3) punho mantido dispara fist_hold uma vez
{ const e = new GestureEngine(); t = 0;
  const ev = run(e, seq([{id:"Right", lm: hand(.5,.5,{ext:[0,0,0,0]})}], 40));
  assert.equal(types(ev).filter(x => x==="fist_hold").length, 1); }
// 4) swipe lateral com mão aberta (uma vez, respeitando cooldown)
{ const e = new GestureEngine(); t = 0;
  const fr = []; for (let i = 0; i < 10; i++) fr.push([[{id:"Right", lm: hand(.2 + i*0.06, .5)}], (t += step)]);
  const ev = run(e, fr); const sw = ev.filter(x => x.type==="swipe");
  assert.equal(sw.length, 1); assert.equal(sw[0].dir, "right"); }
// 5) duas mãos afastando -> expand; aproximando -> collapse
{ const e = new GestureEngine(); t = 0; const P = (x,y) => hand(x,y,{pinch:true});
  let fr = []; for (let i = 0; i < 6; i++) fr.push([[{id:"Left", lm:P(.4,.5)},{id:"Right", lm:P(.6,.5)}], (t += step)]);
  for (let i = 0; i < 14; i++) fr.push([[{id:"Left", lm:P(.4-i*.02,.5)},{id:"Right", lm:P(.6+i*.02,.5)}], (t += step)]);
  assert.ok(types(run(e, fr)).includes("expand"));
  const e2 = new GestureEngine(); t = 0; fr = [];
  for (let i = 0; i < 6; i++) fr.push([[{id:"Left", lm:P(.2,.5)},{id:"Right", lm:P(.8,.5)}], (t += step)]);
  for (let i = 0; i < 14; i++) fr.push([[{id:"Left", lm:P(.2+i*.03,.5)},{id:"Right", lm:P(.8-i*.03,.5)}], (t += step)]);
  assert.ok(types(run(e2, fr)).includes("collapse")); }
// 6) mão parada pausa e suprime ações; movimento retoma
{ const e = new GestureEngine(); t = 0;
  let ev = run(e, seq([{id:"Right", lm: hand(.5,.5)}], 80));
  assert.ok(types(ev).includes("paused"));
  const fr = []; for (let i = 0; i < 4; i++) fr.push([[{id:"Right", lm: hand(.5 + i*.05,.5)}], (t += step)]);
  assert.ok(types(run(e, fr)).includes("resumed")); }
// 7) tracking perdido -> evento lost; depois found
{ const e = new GestureEngine(); t = 0; run(e, seq([{id:"Right", lm: hand(.5,.5)}], 5));
  let ev = []; for (let i = 0; i < 30; i++) ev.push(...e.update([], (t += step)));
  assert.equal(types(ev).filter(x => x==="lost").length, 1);
  assert.ok(types(e.update([{id:"Right", lm: hand(.5,.5)}], (t += step))).includes("found")); }
// 8) calibração ajusta limiares e rejeita valores incoerentes
{ const e = new GestureEngine(); assert.equal(e.calibrate(0.2, 0.19), false);
  assert.equal(e.calibrate(1.2, 0.1), true); assert.ok(e.cfg.pinchOn < e.cfg.pinchOff && e.cfg.pinchOff < 1.2); }
// 9) pinça instável (1 frame) não conta como pose, mas histerese da pinça é imediata -> sem ruído de pose
{ const e = new GestureEngine(); t = 0;
  const ev = run(e, [...seq([{id:"Right", lm: hand(.5,.5)}], 5), ...seq([{id:"Right", lm: hand(.5,.5,{ext:[0,0,0,0]})}], 1), ...seq([{id:"Right", lm: hand(.5,.5)}], 5)]);
  assert.equal(types(ev).filter(x => x==="fist_hold").length, 0); }
console.log("gestures: 9 testes OK");
