// Voz con las API del navegador. En Chrome el reconocimiento envía el audio a Google; se avisa en Ajustes.
import { prefs } from "./lib.js";

const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
export const canListen = Boolean(Recognition);
export const canSpeak = "speechSynthesis" in window;

export const plainSpeech = (text) => text
  .replace(/```[\s\S]*?```/g, " (hay un bloque de código en pantalla) ")
  .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1").replace(/https?:\/\/\S+/g, " enlace ")
  .replace(/[*_`#>|]/g, "").replace(/^\s*[-•]\s+/gm, "").trim();

export class Voice {
  constructor({ onstate, onpartial, onfinal, onerror }) {
    Object.assign(this, { onstate, onpartial, onfinal, onerror });
    this.listening = false;
    this.speaking = false;
    this.token = 0;
    this.silences = 0;
  }
  voices() {
    return canSpeak ? speechSynthesis.getVoices().filter((v) => v.lang.toLowerCase().startsWith("es")) : [];
  }
  listen() {
    if (!canListen) { this.onerror("Este navegador no reconoce voz. En Android funciona Chrome, o la app."); return; }
    this.shutUp();
    if (this.listening) return;
    const r = this.rec = new Recognition();
    r.lang = prefs.get("lang", navigator.language.startsWith("es") ? navigator.language : "es-MX");
    r.interimResults = true;
    let final = "", failed = false;
    r.onstart = () => { this.listening = true; this.onstate("listening"); };
    r.onresult = (e) => {
      final = "";
      let partial = "";
      for (const res of e.results) (res.isFinal ? (final += res[0].transcript) : (partial += res[0].transcript));
      this.onpartial((final + " " + partial).trim());
    };
    r.onerror = (e) => {
      if (e.error === "no-speech" || e.error === "aborted") return;
      failed = true;
      this.onerror({ "not-allowed": "Falta permiso para usar el micrófono.", network: "El reconocimiento de voz necesita conexión.",
        "audio-capture": "No encuentro ningún micrófono." }[e.error] || "No pude escucharte.");
    };
    r.onend = () => {
      this.listening = false;
      this.onstate("idle");
      if (final.trim()) { this.silences = 0; this.onfinal(final.trim()); return; }
      this.onpartial("");
      // Manos libres: un silencio se perdona, dos seguidos lo apagan. Nunca queda escuchando sin fin.
      if (this.handsFree && !failed && !this.aborted && ++this.silences < 2) this.listen();
      else this.handsFree = false;
      this.onstate("idle");
    };
    this.aborted = false;
    try { r.start(); } catch { this.onerror("El micrófono está ocupado."); }
  }
  stopListening() { this.aborted = true; this.rec?.abort(); }
  speak(text) {
    if (!canSpeak) return Promise.resolve();
    this.shutUp();
    const mine = ++this.token;
    // Por frases: Chrome corta los textos largos hacia los 15 segundos.
    const parts = plainSpeech(text).match(/[^.!?\n]+[.!?]*\s*/g)?.map((p) => p.trim()).filter(Boolean) || [];
    const wanted = prefs.get("voice", "");
    const voice = this.voices().find((v) => v.voiceURI === wanted) || this.voices()[0];
    return new Promise((resolve) => {
      const next = () => {
        if (mine !== this.token) { resolve(false); return; }
        const part = parts.shift();
        if (!part) { this.speaking = false; this.onstate("idle"); resolve(true); return; }
        const u = new SpeechSynthesisUtterance(part);
        if (voice) { u.voice = voice; u.lang = voice.lang; } else u.lang = "es";
        u.rate = prefs.get("rate", 1);
        u.pitch = prefs.get("pitch", 0.9);
        u.volume = prefs.get("volume", 1);
        u.onend = next;
        u.onerror = () => { if (mine === this.token) { this.speaking = false; this.onstate("idle"); } resolve(false); };
        speechSynthesis.speak(u);
      };
      if (parts.length) { this.speaking = true; this.onstate("speaking"); }
      next();
    });
  }
  shutUp() {
    this.token++;
    if (canSpeak) speechSynthesis.cancel();
    if (this.speaking) { this.speaking = false; this.onstate("idle"); }
  }
}
