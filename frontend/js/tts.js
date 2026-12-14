/**
 * Assistant reply playback: CosyVoice MP3 via Web Audio / unlocked element, or speechSynthesis.
 */
const AssistantTTS = (() => {
  let activeAudio = null;
  let activeSource = null;
  let activeUtterance = null;
  let playing = false;
  let onStateChange = null;

  function base64ToBytes(base64) {
    const binary = atob(base64);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) {
      bytes[i] = binary.charCodeAt(i);
    }
    return bytes;
  }

  function base64ToBlob(base64, mime) {
    return new Blob([base64ToBytes(base64)], { type: mime || "audio/mpeg" });
  }

  function notify() {
    if (typeof onStateChange === "function") {
      onStateChange(playing);
    }
  }

  function stop() {
    if (activeSource) {
      try {
        activeSource.stop();
      } catch (_) {
        /* already stopped */
      }
      activeSource = null;
    }
    if (activeAudio) {
      activeAudio.pause();
      activeAudio.currentTime = 0;
      activeAudio = null;
    }
    if (activeUtterance && window.speechSynthesis) {
      window.speechSynthesis.cancel();
      activeUtterance = null;
    }
    playing = false;
    notify();
  }

  function speakBrowserWait(text) {
    return new Promise((resolve) => {
      if (!window.speechSynthesis || !text?.trim()) {
        resolve();
        return;
      }
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = "en-US";
      utterance.rate = 0.95;
      activeUtterance = utterance;
      playing = true;
      notify();

      const finish = () => {
        if (activeUtterance === utterance) {
          activeUtterance = null;
          playing = false;
          notify();
        }
        resolve();
      };
      utterance.onend = finish;
      utterance.onerror = finish;
      window.speechSynthesis.speak(utterance);
    });
  }

  async function playViaWebAudio(audioBase64, onStart) {
    const ctx = AudioUnlock.getContext?.();
    if (!ctx) {
      throw new Error("AudioContext not unlocked");
    }
    await ctx.resume();
    const bytes = base64ToBytes(audioBase64);
    const buffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
    const audioBuffer = await ctx.decodeAudioData(buffer);
    await new Promise((resolve) => {
      const source = ctx.createBufferSource();
      source.buffer = audioBuffer;
      source.connect(ctx.destination);
      activeSource = source;
      playing = true;
      notify();
      source.onended = () => {
        if (activeSource === source) activeSource = null;
        playing = false;
        notify();
        resolve();
      };
      source.start(0);
      onStart?.();
    });
  }

  function playViaUnlockedElement(audioBase64, mime, textFallback, onStart) {
    const el = AudioUnlock.getAudioElement?.();
    if (!el) return null;

    const url = URL.createObjectURL(base64ToBlob(audioBase64, mime));
    el.src = url;
    activeAudio = el;
    playing = true;
    notify();

    return new Promise((resolve) => {
      const cleanup = () => URL.revokeObjectURL(url);
      const finish = () => {
        if (activeAudio === el) activeAudio = null;
        playing = false;
        notify();
        resolve();
      };
      el.onended = () => {
        cleanup();
        finish();
      };
      el.onerror = () => {
        cleanup();
        activeAudio = null;
        playing = false;
        notify();
        speakBrowserWait(textFallback).then(resolve);
      };
      if (onStart) el.addEventListener("playing", onStart, { once: true });
      el.play().catch(() => {
        cleanup();
        activeAudio = null;
        playing = false;
        notify();
        speakBrowserWait(textFallback).then(resolve);
      });
    });
  }

  function playViaNewAudio(audioBase64, mime, textFallback, onStart) {
    const url = URL.createObjectURL(base64ToBlob(audioBase64, mime));
    const audio = new Audio(url);
    activeAudio = audio;
    playing = true;
    notify();

    return new Promise((resolve) => {
      const cleanup = () => URL.revokeObjectURL(url);
      const finish = () => {
        if (activeAudio === audio) activeAudio = null;
        playing = false;
        notify();
        resolve();
      };
      audio.onended = () => {
        cleanup();
        finish();
      };
      audio.onerror = () => {
        cleanup();
        activeAudio = null;
        playing = false;
        notify();
        speakBrowserWait(textFallback).then(resolve);
      };
      if (onStart) audio.addEventListener("playing", onStart, { once: true });
      audio.play().catch(() => {
        cleanup();
        activeAudio = null;
        playing = false;
        notify();
        speakBrowserWait(textFallback).then(resolve);
      });
    });
  }

  async function playBase64AndWait(audioBase64, mime, textFallback, onStart) {
    try {
      await playViaWebAudio(audioBase64, onStart);
      return;
    } catch (_) {
      /* try unlocked element */
    }
    const el = AudioUnlock.getAudioElement?.();
    if (el) {
      await playViaUnlockedElement(audioBase64, mime, textFallback, onStart);
      return;
    }
    await playViaNewAudio(audioBase64, mime, textFallback, onStart);
  }

  function play(text, audioBase64, mime) {
    void playAndWait(text, audioBase64, mime);
  }

  async function playAndWait(text, audioBase64, mime, onStart) {
    if (activeSource) {
      try {
        activeSource.stop();
      } catch (_) {
        /* ignore */
      }
      activeSource = null;
    }
    if (activeAudio) {
      activeAudio.pause();
      activeAudio = null;
    }
    if (activeUtterance && window.speechSynthesis) {
      window.speechSynthesis.cancel();
      activeUtterance = null;
    }

    const cleaned = (text || "").trim();
    if (!cleaned) {
      playing = false;
      notify();
      return;
    }

    if (audioBase64) {
      try {
        await playBase64AndWait(audioBase64, mime, cleaned, onStart);
        return;
      } catch (_) {
        /* fallback below */
      }
      await playViaNewAudio(audioBase64, mime, cleaned, onStart);
      return;
    }

    await speakBrowserWait(cleaned);
  }

  function isPlaying() {
    return playing;
  }

  function setOnStateChange(handler) {
    onStateChange = handler;
  }

  return { play, playAndWait, stop, isPlaying, setOnStateChange };
})();
