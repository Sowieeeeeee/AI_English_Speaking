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
  let onDeviceInfo = null;
  let onDeviceLost = null;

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
    onDeviceInfo = callbacks.onDeviceInfo;
    onDeviceLost = callbacks.onDeviceLost;

    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error("This browser does not support the microphone.");
    }

    const capture = await MicrophoneDevices.requestStream();
    stream = capture.stream;
    onDeviceInfo?.(MicrophoneDevices.describeStream(stream), {
      usedFallback: capture.usedFallback,
    });
    stream.getAudioTracks().forEach((track) => {
      track.addEventListener("ended", () => {
        if (running) onDeviceLost?.();
      });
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
    onDeviceInfo = null;
    onDeviceLost = null;
  }

  return { start, stop, setPaused, isRunning };
})();

/**
 * Duplex microphone transport. It keeps the input stream alive while the
 * assistant is speaking and sends mono PCM frames over WebSocket. Browser
 * echo cancellation remains enabled on the capture track. The server owns
 * transcript and turn events, while this module only handles media transport
 * and local endpoint detection.
 */
const RealtimeDuplex = (() => {
  const RMS_THRESHOLD = 0.016;
  const SILENCE_MS = 700;
  const MIN_SPEECH_MS = 300;
  const PROCESSOR_BUFFER_SIZE = 2048;

  let running = false;
  let stream = null;
  let context = null;
  let source = null;
  let captureNode = null;
  let muteNode = null;
  let socket = null;
  let speechStartedAt = 0;
  let silenceStartedAt = 0;
  let speechDetected = false;
  let onEvent = null;
  let onPhaseChange = null;
  let onDeviceInfo = null;
  let onDeviceLost = null;

  function isRunning() {
    return running;
  }

  function toPcm16(input) {
    const pcm = new Int16Array(input.length);
    for (let i = 0; i < input.length; i += 1) {
      const sample = Math.max(-1, Math.min(1, input[i]));
      pcm[i] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
    }
    return pcm;
  }

  function resampleTo16k(input, inputRate) {
    if (inputRate === 16000) return input;
    const outputLength = Math.max(1, Math.round(input.length * 16000 / inputRate));
    const output = new Float32Array(outputLength);
    const ratio = inputRate / 16000;
    for (let i = 0; i < outputLength; i += 1) {
      const position = i * ratio;
      const left = Math.floor(position);
      const right = Math.min(left + 1, input.length - 1);
      const weight = position - left;
      output[i] = input[left] * (1 - weight) + input[right] * weight;
    }
    return output;
  }

  function rms(input) {
    let sum = 0;
    for (let i = 0; i < input.length; i += 1) sum += input[i] * input[i];
    return Math.sqrt(sum / Math.max(1, input.length));
  }

  function sendCommand(type) {
    if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type }));
  }

  function handleAudio(input) {
    if (!running || socket?.readyState !== WebSocket.OPEN) return;
    const pcm16k = resampleTo16k(input, context.sampleRate);
    socket.send(toPcm16(pcm16k).buffer);

    const now = performance.now();
    const speaking = rms(input) > RMS_THRESHOLD;
    if (speaking) {
      silenceStartedAt = 0;
      if (!speechDetected) {
        speechDetected = true;
        speechStartedAt = now;
        window.VoiceBenchmark?.cancel();
        sendCommand("speech_started");
        onPhaseChange?.("listening", "Listening — you can interrupt the assistant");
      }
      return;
    }

    if (!speechDetected) return;
    if (!silenceStartedAt) silenceStartedAt = now;
    if (
      now - silenceStartedAt >= SILENCE_MS &&
      silenceStartedAt - speechStartedAt >= MIN_SPEECH_MS
    ) {
      window.VoiceBenchmark?.commit(silenceStartedAt, now);
      speechDetected = false;
      silenceStartedAt = 0;
      sendCommand("commit");
      onPhaseChange?.("processing", "Processing your turn…");
    }
  }

  async function start(options) {
    if (running) return;
    onEvent = options.onEvent;
    onPhaseChange = options.onPhaseChange;
    onDeviceInfo = options.onDeviceInfo;
    onDeviceLost = options.onDeviceLost;
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${protocol}//${window.location.host}/api/realtime/${encodeURIComponent(options.sessionId)}`;
    socket = new WebSocket(window.VoiceBenchmark ? url + "?benchmark=1" : url);
    if (window.VoiceBenchmark) {
      const connection = socket;
      socket.onclose = () => {
        if (socket === connection) window.VoiceBenchmark.disconnect();
      };
    }
    socket.binaryType = "arraybuffer";
    socket.onmessage = (event) => {
      if (typeof event.data !== "string") return;
      try {
        const message = JSON.parse(event.data);
        if (window.VoiceBenchmark && socket !== event.currentTarget) return;
        window.VoiceBenchmark?.receive(message);
        onEvent?.(message);
      } catch (_) {
        onEvent?.({ event: "error", code: "invalid_server_event" });
      }
    };
    await new Promise((resolve, reject) => {
      socket.onopen = resolve;
      socket.onerror = () => reject(new Error("Realtime connection failed."));
    });
    socket.onerror = () => onEvent?.({ event: "error", code: "realtime_transport" });

    try {
      const capture = await MicrophoneDevices.requestStream();
      stream = capture.stream;
      onDeviceInfo?.(MicrophoneDevices.describeStream(stream), {
        usedFallback: capture.usedFallback,
      });
      stream.getAudioTracks().forEach((track) => {
        track.addEventListener("ended", () => {
          if (running) onDeviceLost?.();
        });
      });
      context = new AudioContext();
      source = context.createMediaStreamSource(stream);
      muteNode = context.createGain();
      muteNode.gain.value = 0;
      if (context.audioWorklet) {
        await context.audioWorklet.addModule("/js/pcm-worklet.js?v=01");
        captureNode = new AudioWorkletNode(context, "pcm-capture", {
          numberOfInputs: 1,
          numberOfOutputs: 1,
          outputChannelCount: [1],
        });
        captureNode.port.onmessage = (event) => handleAudio(event.data);
      } else {
        captureNode = context.createScriptProcessor(PROCESSOR_BUFFER_SIZE, 1, 1);
        captureNode.onaudioprocess = (event) =>
          handleAudio(event.inputBuffer.getChannelData(0));
      }
      source.connect(captureNode);
      captureNode.connect(muteNode);
      muteNode.connect(context.destination);
      running = true;
      speechDetected = false;
      silenceStartedAt = 0;
      onPhaseChange?.("listening", "Listening — you can interrupt the assistant");
    } catch (error) {
      stop();
      throw error;
    }
  }

  function stop() {
    running = false;
    speechDetected = false;
    sendCommand("close");
    window.VoiceBenchmark?.cancel();
    if (socket) socket.close();
    socket = null;
    if (captureNode) captureNode.disconnect();
    if (source) source.disconnect();
    if (muteNode) muteNode.disconnect();
    captureNode = null;
    source = null;
    muteNode = null;
    if (context) void context.close();
    context = null;
    if (stream) stream.getTracks().forEach((track) => track.stop());
    stream = null;
    onEvent = null;
    onPhaseChange = null;
    onDeviceInfo = null;
    onDeviceLost = null;
  }

  return { start, stop, isRunning };
})();
