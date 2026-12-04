// Carrega bibliotecas pinadas: cópia local (vendor/) primeiro; CDN como alternativa.
export const THREE_VER = "0.160.0", MP_VER = "0.10.14";
const CDN = "https://cdn.jsdelivr.net/npm";
async function tryImport(urls) {
  let err; for (const u of urls) { try { return { mod: await import(/* @vite-ignore */ u), base: u }; } catch (e) { err = e; } }
  throw err;
}
export async function loadThree() {
  return (await tryImport(["/holo/static/vendor/three.module.js", `${CDN}/three@${THREE_VER}/build/three.module.js`])).mod;
}
export async function loadVision() {
  const { mod, base } = await tryImport(["/holo/static/vendor/tasks-vision/vision_bundle.mjs", `${CDN}/@mediapipe/tasks-vision@${MP_VER}/vision_bundle.mjs`]);
  const wasm = base.startsWith("/holo") ? "/holo/static/vendor/tasks-vision/wasm" : `${CDN}/@mediapipe/tasks-vision@${MP_VER}/wasm`;
  return { mod, wasm };
}
