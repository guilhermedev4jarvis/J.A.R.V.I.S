// Rastreamento local de mãos (MediaPipe Hand Landmarker). Nenhum quadro da câmera sai do dispositivo.
import { loadVision } from "./lib.js";
export const BONES = [[0,1],[1,2],[2,3],[3,4],[0,5],[5,6],[6,7],[7,8],[5,9],[9,10],[10,11],[11,12],[9,13],[13,14],[14,15],[15,16],[13,17],[17,18],[18,19],[19,20],[0,17]];
export class HandTracker {
  constructor(onHands, onStatus) { this.onHands = onHands; this.onStatus = onStatus; this.lm = null; this.stream = null; this.running = false; this.last = 0; }
  async init() {
    if (this.lm) return;
    const { mod, wasm } = await loadVision();
    const fileset = await mod.FilesetResolver.forVisionTasks(wasm);
    const mk = delegate => mod.HandLandmarker.createFromOptions(fileset, {
      baseOptions: { modelAssetPath: "/holo/model/hand_landmarker.task", delegate }, runningMode: "VIDEO", numHands: 2,
      minHandDetectionConfidence: 0.6, minHandPresenceConfidence: 0.5, minTrackingConfidence: 0.5 });
    try { this.lm = await mk("GPU"); this.delegate = "GPU"; } catch { this.lm = await mk("CPU"); this.delegate = "CPU"; }
  }
  async start(video, facing = "user") {
    if (this.running) return;
    const mobile = matchMedia("(pointer:coarse)").matches;
    try {
      await this.init();
      this.stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: facing, width: { ideal: mobile ? 480 : 640 }, height: { ideal: mobile ? 360 : 480 }, frameRate: { ideal: 30 } }, audio: false });
    } catch (e) {
      const msg = e.name === "NotAllowedError" ? "Câmera negada pelo navegador." : e.name === "NotFoundError" ? "Nenhuma câmera encontrada." : "Falha no rastreamento: " + (e.message || e.name);
      this.onStatus?.({ ok: false, text: msg }); throw e;
    }
    this.video = video; video.srcObject = this.stream; await video.play();
    this.running = true; this.minDt = mobile ? 1000 / 24 : 1000 / 30; this.onStatus?.({ ok: true, text: `Câmera ativa (${this.delegate})` });
    this.stream.getVideoTracks()[0].addEventListener("ended", () => { this.stop(); this.onStatus?.({ ok: false, text: "Câmera desconectada." }); });
    const loop = () => {
      if (!this.running) return;
      const t = performance.now();
      if (!document.hidden && video.readyState >= 2 && t - this.last >= this.minDt) {
        this.last = t;
        try {
          const r = this.lm.detectForVideo(video, t);
          // o modelo assume imagem espelhada; o vídeo é "normal", então os rótulos vêm invertidos
          const hands = r.landmarks.map((lm, i) => ({
            id: (r.handedness[i]?.[0]?.categoryName === "Left") ? "Right" : "Left",
            lm: lm.map(p => ({ x: 1 - p.x, y: p.y, z: p.z })) }));
          const seen = new Set(); hands.forEach(h => { if (seen.has(h.id)) h.id = h.id === "Left" ? "Right" : "Left"; seen.add(h.id); });
          this.onHands(hands, t);
        } catch (e) { console.warn("detect", e); }
      }
      (video.requestVideoFrameCallback ? video.requestVideoFrameCallback.bind(video) : requestAnimationFrame)(loop);
    };
    loop();
  }
  stop() {   // desliga a câmera de verdade
    this.running = false; this.stream?.getTracks().forEach(t => t.stop()); this.stream = null;
    if (this.video) this.video.srcObject = null; this.onHands([], performance.now());
  }
}
