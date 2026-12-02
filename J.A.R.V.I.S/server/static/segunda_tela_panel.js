/* Protocolo Segunda Tela — HUD leve */
async function jarvisRefreshAbilities() {
  try {
    const r = await fetch('/api/abilities');
    const j = await r.json();
    const el = document.getElementById('abilities-panel');
    if (el) el.textContent = JSON.stringify(j.hardware || j, null, 2);
  } catch (e) {}
}
async function jarvisRefreshBrain() {
  try {
    const r = await fetch('/api/brain/stats');
    const j = await r.json();
    const el = document.getElementById('brain-panel');
    if (el) el.textContent = JSON.stringify(j, null, 2);
  } catch (e) {}
}
setInterval(() => { jarvisRefreshAbilities(); jarvisRefreshBrain(); }, 5000);
