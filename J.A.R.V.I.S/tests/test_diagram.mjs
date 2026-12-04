import assert from "node:assert/strict";
globalThis.document = { createElementNS: () => ({ setAttribute() {}, append() {} }) };
const { layoutNodes } = await import("../dashboard/static/holographic/js/diagram.js");
const nodes = ["a","b","c","d"].map(id => ({ id, label: id }));
let r = layoutNodes(nodes, [{from:"a",to:"b"},{from:"b",to:"c"},{from:"a",to:"d"}]);
assert.ok(r.pos.a.x < r.pos.b.x && r.pos.b.x < r.pos.c.x && r.pos.d.x === r.pos.b.x);
assert.notEqual(r.pos.b.y, r.pos.d.y);
r = layoutNodes(nodes, [{from:"a",to:"b"},{from:"b",to:"a"},{from:"b",to:"c"}]);   // ciclo não trava
assert.ok(Number.isFinite(r.width) && Object.keys(r.pos).length === 4);
console.log("diagram: OK");
