// Compartilhamento de tela/aba/janela via getDisplayMedia (sempre com autorização do usuário).
export const canShare = () => !!navigator.mediaDevices?.getDisplayMedia;
export class Share {
  constructor() { this.stream = null; this.video = null; }
  async start() {
    if (!canShare()) throw Object.assign(new Error("unsupported"), { name: "Unsupported" });
    this.stream = await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 15 }, audio: false });
    this.video = document.createElement("video"); this.video.muted = true; this.video.playsInline = true; this.video.srcObject = this.stream; await this.video.play();
    this.stream.getVideoTracks()[0].addEventListener("ended", () => this.onEnd?.());
    return this.video;
  }
  frame(maxW = 1280) {
    const v = this.video; if (!v?.videoWidth) return null;
    const k = Math.min(1, maxW / v.videoWidth), c = document.createElement("canvas"); c.width = v.videoWidth * k; c.height = v.videoHeight * k;
    c.getContext("2d").drawImage(v, 0, 0, c.width, c.height); return c.toDataURL("image/jpeg", .7).split(",")[1];
  }
  stop() { this.stream?.getTracks().forEach(t => t.stop()); this.stream = null; this.video = null; }
}
