// Opt-in diagnostics. Keep only numeric observations and fixed labels in memory.
window.VoiceBenchmark = (() => {
  if (new URLSearchParams(window.location.search).get("benchmark") !== "1") return null;

  const trials = [];
  let sample = 0;
  let pending = null;

  function finish(status) {
    if (!pending) return;
    clearTimeout(pending.timer);
    const { trial } = pending;
    if (performance.now() - trial.end_ms >= 10000) status = "timeout";
    trials.push({ ...trial, status });
    if (trials.length > 100) trials.shift();
    pending = null;
  }

  function commit(end, sent) {
    finish("cancelled");
    const trial = {
      route: "A", source: "player_estimate", sample: ++sample, kind: "normal",
      end_ms: end, commit_ms: sent,
    };
    pending = { trial, generation: null, mock: false };
    pending.timer = setTimeout(() => {
      if (pending?.trial === trial) finish("timeout");
    }, Math.max(0, end + 10000 - performance.now()));
  }

  function receive(message) {
    if (!pending) return;
    const { event, generation } = message;
    if (event === "error") return finish("error");
    if (event === "turn_started" && pending.generation === null) {
      if (!Number.isSafeInteger(generation) || generation < 1) return finish("protocol");
      pending.generation = generation;
      return;
    }
    if (pending.generation === null || generation !== pending.generation) return;
    if (event === "turn_cancelled") return finish("cancelled");
    if (event === "transcription_final" || event === "reply_text") {
      pending.mock ||= message.mock === true;
      return;
    }
    const { trial } = pending;
    if (event === "turn_complete" && trial.rx_ms === undefined) return finish("no_audio");
    if (event !== "reply_audio" || trial.rx_ms !== undefined) return;
    for (const key of ["asr_ms", "llm_ms", "tts_ms"]) {
      const value = message.timings_ms?.[key];
      if (Number.isFinite(value) && value >= 0) trial[key] = value;
    }
    if (!message.audio_base64) return finish("no_audio");
    if (pending.mock || message.mock) return finish("mock");
    trial.rx_ms = performance.now();
  }

  function playback(generation) {
    const current = pending;
    if (!current || current.generation !== generation || current.trial.rx_ms === undefined) return;
    return () => {
      if (current !== pending) return;
      current.trial.play_ms = performance.now();
      finish("ok");
    };
  }

  return {
    commit, receive, playback,
    cancel: () => finish("cancelled"),
    disconnect: () => finish("disconnected"),
    report: () => trials.map(trial => ({ ...trial })),
  };
})();
