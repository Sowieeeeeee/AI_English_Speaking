/**
 * Keep a shared AudioContext + media element alive from the Start-button gesture
 * so TTS can play after async LLM/network calls (autoplay policy).
 */
const AudioUnlock = {
  _ctx: null,
  _audio: null,

  async unlock() {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (Ctx && !this._ctx) {
      this._ctx = new Ctx();
    }
    if (this._ctx?.state === "suspended") {
      await this._ctx.resume();
    }

    if (!this._audio) {
      this._audio = new Audio();
    }

    try {
      this._audio.muted = true;
      this._audio.src =
        "data:audio/wav;base64,UklGRigAAABXQVZFZm10IBAAAAABAAEAQB8AAAB9AAACABAAZGF0YQQAAAAAAA==";
      await this._audio.play();
      this._audio.pause();
      this._audio.currentTime = 0;
      this._audio.muted = false;
      this._audio.removeAttribute("src");
      this._audio.load();
    } catch (_) {
      /* ignore */
    }
  },

  getContext() {
    return this._ctx;
  },

  getAudioElement() {
    return this._audio;
  },
};
