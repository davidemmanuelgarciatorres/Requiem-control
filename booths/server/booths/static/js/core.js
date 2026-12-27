// Núcleo visual. Su estado siempre refleja lo que ocurre de verdad; no se mueve por adornar.
const COLORS = { idle: "79,216,235", listening: "126,240,190", thinking: "79,216,235", speaking: "140,200,255",
  waiting: "255,190,92", error: "255,120,110" };
const SPEED = { idle: 0.15, listening: 0.5, thinking: 1.6, speaking: 0.8, waiting: 0.1, error: 0.05 };

export class CoreVisual {
  constructor(canvas) {
    this.canvas = canvas;
    this.state = "idle";
    this.level = 0; // volumen del micrófono, 0–1
    this.phase = 0;
    this.last = 0;
    this.still = matchMedia("(prefers-reduced-motion: reduce)");
    new ResizeObserver(() => { this.resize(); this.draw(); }).observe(canvas);
    requestAnimationFrame((t) => this.frame(t));
  }
  set(state) { this.state = state; if (this.still.matches) this.draw(); }
  resize() {
    const d = Math.min(devicePixelRatio || 1, 2);
    this.canvas.width = this.canvas.clientWidth * d;
    this.canvas.height = this.canvas.clientHeight * d;
  }
  frame(t) {
    if (!this.canvas.isConnected) return;
    if (!this.still.matches && !document.hidden) {
      this.phase += Math.min((t - this.last) / 1000, 0.1) * SPEED[this.state];
      this.draw(t / 1000);
    }
    this.last = t;
    requestAnimationFrame((n) => this.frame(n));
  }
  draw(t = 0) {
    const c = this.canvas.getContext("2d"), w = this.canvas.width, r = w / 2, rgb = COLORS[this.state];
    if (!w) return;
    c.clearRect(0, 0, w, this.canvas.height);
    c.save();
    c.translate(r, this.canvas.height / 2);
    const breath = this.state === "listening" ? this.level : this.state === "speaking" ? 0.35 + 0.3 * Math.sin(t * 9) * Math.sin(t * 3.7)
      : 0.12 + 0.08 * Math.sin(t * 1.4);
    const glow = c.createRadialGradient(0, 0, 0, 0, 0, r * 0.62);
    glow.addColorStop(0, `rgba(${rgb},${0.5 + breath * 0.4})`);
    glow.addColorStop(0.4, `rgba(${rgb},.14)`);
    glow.addColorStop(1, `rgba(${rgb},0)`);
    c.fillStyle = glow;
    c.beginPath(); c.arc(0, 0, r * 0.62, 0, 7); c.fill();
    c.fillStyle = `rgb(${rgb})`;
    c.beginPath(); c.arc(0, 0, r * (0.13 + breath * 0.07), 0, 7); c.fill();
    c.lineCap = "round";
    const arc = (radius, width, parts, fill, dir, alpha) => {
      c.strokeStyle = `rgba(${rgb},${alpha})`;
      c.lineWidth = r * width;
      const step = (Math.PI * 2) / parts;
      for (let i = 0; i < parts; i++) {
        const a = i * step + this.phase * dir;
        c.beginPath(); c.arc(0, 0, r * radius, a, a + step * fill); c.stroke();
      }
    };
    arc(0.38, 0.018, 3, 0.62, 1, 0.75);
    arc(0.55, 0.03, 2, 0.7, -0.6, 0.9);
    arc(0.72, 0.01, 5, 0.8, 0.4, 0.45);
    c.lineWidth = r * 0.008;
    for (let i = 0; i < 72; i++) {
      const a = (i / 72) * Math.PI * 2, on = this.state === "thinking" ? (i / 72 + this.phase * 0.25) % 1 : 0.25;
      const len = 0.03 + (this.state === "listening" ? this.level * 0.09 * Math.abs(Math.sin(i * 1.7 + t * 6)) : 0);
      c.strokeStyle = `rgba(${rgb},${0.15 + on * 0.5})`;
      c.beginPath();
      c.moveTo(Math.cos(a) * r * 0.86, Math.sin(a) * r * 0.86);
      c.lineTo(Math.cos(a) * r * (0.86 + len), Math.sin(a) * r * (0.86 + len));
      c.stroke();
    }
    c.restore();
  }
}
