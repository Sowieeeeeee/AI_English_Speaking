/**
 * Continuous microphone + silence-based VAD for realtime conversation mode.
 * Detects end of a spoken sentence and emits an audio blob automatically.
 */
const RealtimeVAD = (() => {
  const RMS_THRESHOLD = 0.016;
  const SILENCE_MS = 1100;
  const MIN_SPEECH_MS = 500;
  const MIN_BLOB_BYTES = 200;

  let stream = null;
  let audioContext = null;
  let analyser = null;
  let sourceNode = null;
  let rafId = null;
  let mediaRecorder = null;
  let chunks = [];
  let segmentOpen = false;

  let running = false;
  let paused = false;
  let handling = false;

  let speechDetected = false;
  let speechStartedAt = 0;
  let silenceStartedAt = 0;

  let onUtterance = null;
  let onPhaseChange = null;

  function isRunning() {
    return running;
  }

  function getRms() {
    if (!analyser) return 0;
    const data = new Uint8Array(analyser.fftSize);
    analyser.getByteTimeDomainData(data);
    let sum = 0;
    for (let i = 0; i < data.length; i += 1) {
      const sample = (data[i] - 128) / 128;
      sum += sample * sample;
    }
    return Math.sqrt(sum / data.length);
  }

  function pickMimeType() {
    if (typeof MediaRecorder === "undefined") return "";
    const types = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
    return types.find((t) => MediaRecorder.isTypeSupported(t)) || "";
  }

  function startSegment() {
    if (!stream || segmentOpen) return;
    chunks = [];
    const mimeType = pickMimeType();
    const options = mimeType ? { mimeType } : undefined;
    mediaRecorder = new MediaRecorder(stream, options);
    mediaRecorder.ondataavailable = (e) => {
      if (e.data.size > 0) chunks.push(e.data);
    };
    mediaRecorder.start(120);
    segmentOpen = true;
  }

  function endSegment() {
    return new Promise((resolve) => {
      if (!segmentOpen || !mediaRecorder) {
        resolve(null);
        return;
      }
      const recorder = mediaRecorder;
      segmentOpen = false;
      mediaRecorder = null;
      recorder.onstop = () => {
        const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
        chunks = [];
        resolve(blob.size >= MIN_BLOB_BYTES ? blob : null);
      };
      recorder.stop();
    });
  }

  async function dispatchUtterance(blob) {
    if (!onUtterance || handling) return;
    handling = true;
    paused = true;
    try {
      await onUtterance(blob);
    } finally {
      handling = false;
      paused = false;
      if (running) {
        onPhaseChange?.("listening", "Keep speaking — AI replies after you pause");
      }
    }
  }

  function tick() {
    if (!running) return;

    if (!paused && !handling) {
      const rms = getRms();
      const now = performance.now();
      const speaking = rms > RMS_THRESHOLD;

      if (speaking) {
        if (!speechDetected) {
          speechDetected = true;
          speechStartedAt = now;
          silenceStartedAt = 0;
          startSegment();
          onPhaseChange?.("listening", "Listening…");
        } else {
          silenceStartedAt = 0;
        }
      } else if (speechDetected) {
        if (!silenceStartedAt) silenceStartedAt = now;
        const silenceDuration = now - silenceStartedAt;
        const speechDuration = silenceStartedAt - speechStartedAt;

        if (silenceDuration >= SILENCE_MS && speechDuration >= MIN_SPEECH_MS) {
          speechDetected = false;
          silenceStartedAt = 0;
          void endSegment().then((blob) => {
            if (blob) dispatchUtterance(blob);
          });
        }
      }
    }

    rafId = requestAnimationFrame(tick);
  }

  async function start(callbacks) {
    if (running) return;
    onUtterance = callbacks.onUtterance;
    onPhaseChange = callbacks.onPhaseChange;

    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error("This browser does not support the microphone.");
    }

    stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });

    audioContext = new AudioContext();
    sourceNode = audioContext.createMediaStreamSource(stream);
    analyser = audioContext.createAnalyser();
    analyser.fftSize = 2048;
    sourceNode.connect(analyser);

    running = true;
    paused = false;
    handling = false;
    speechDetected = false;
    onPhaseChange?.("listening", "Start speaking — AI replies after you pause");
    rafId = requestAnimationFrame(tick);
  }

  function setPaused(value) {
    paused = value;
  }

  function stop() {
    running = false;
    paused = false;
    handling = false;
    speechDetected = false;

    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }

    if (mediaRecorder && segmentOpen) {
      try {
        mediaRecorder.stop();
      } catch (_) {
        /* ignore */
      }
    }
    segmentOpen = false;
    mediaRecorder = null;
    chunks = [];

    if (sourceNode) {
      sourceNode.disconnect();
      sourceNode = null;
    }
    analyser = null;

    if (audioContext) {
      void audioContext.close();
      audioContext = null;
    }

    if (stream) {
      stream.getTracks().forEach((t) => t.stop());
      stream = null;
    }

    onUtterance = null;
    onPhaseChange = null;
  }

  return { start, stop, setPaused, isRunning };
})();
