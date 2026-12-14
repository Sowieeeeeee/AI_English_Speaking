const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

function harness(search = "?benchmark=1") {
  let time = 1000;
  let timer;
  const env = {
    window: { location: { search, protocol: "https:", host: "test.invalid" } },
    performance: { now: () => time },
    URLSearchParams, atob,
    setTimeout(fn) { timer = fn; },
    clearTimeout() { timer = null; },
  };
  const ctx = vm.createContext(env);
  function load(file, name) {
    const code = fs.readFileSync(path.join(__dirname, "../frontend/js", file), "utf8");
    return vm.runInContext(code + "\n" + name, ctx);
  }
  const bench = load("voice-benchmark.js", "window.VoiceBenchmark");
  return { env, bench, load, tick(t) { time = t; }, expire() { timer(); } };
}

for (const enabled of [false, true]) {
  test("RealtimeDuplex keeps the 700 ms silence threshold, benchmark=" + enabled, async () => {
    const h = harness(enabled ? "?benchmark=1" : "");
    const sent = [];
    let socket, processor;
    h.env.WebSocket = class {
      static OPEN = 1;
      readyState = 1;
      constructor(url) {
        this.url = url;
        socket = this;
        queueMicrotask(() => this.onopen());
      }
      send(payload) { if (typeof payload === "string") sent.push(JSON.parse(payload).type); }
      close() {}
    };
    h.env.MicrophoneDevices = {
      requestStream: async () => ({ stream: { getAudioTracks: () => [], getTracks: () => [] } }),
    };
    const node = () => ({ connect() {}, disconnect() {}, gain: {} });
    h.env.AudioContext = class {
      sampleRate = 16000;
      createGain = node;
      createMediaStreamSource = node;
      createScriptProcessor() { return processor = node(); }
      close() {}
    };
    const duplex = h.load("realtime-vad.js", "RealtimeDuplex");
    await duplex.start({ sessionId: "sample" });
    assert.equal(socket.url, "wss://test.invalid/api/realtime/sample" + (enabled ? "?benchmark=1" : ""));
    for (const [t, level] of [[100, 0.1], [400, 0], [1099, 0], [1100, 0]]) {
      h.tick(t);
      processor.onaudioprocess({ inputBuffer: { getChannelData: () => [level] } });
      assert.equal(sent.includes("commit"), t === 1100);
    }
    assert.deepEqual(sent, ["speech_started", "commit"]);
    if (enabled) {
      socket.onclose();
      const [row] = h.bench.report();
      assert.equal(row.commit_ms - row.end_ms, 700);
      assert.equal(row.status, "disconnected");
    } else {
      assert.equal(h.bench, null);
    }
    duplex.stop();
  });
}

function respond(h, generation, data = {}) {
  h.bench.receive({ event: "turn_started", generation });
  h.bench.receive({
    event: "reply_audio", generation, audio_base64: "YQ==", text: "private",
    timings_ms: { asr_ms: 15, llm_ms: 20, tts_ms: 45, content: "private" }, ...data,
  });
  return h.bench.playback(generation);
}

test("successful WebAudio start uses numeric fields only, callbacks are scoped", async () => {
  const h = harness();
  h.bench.commit(100, 800);
  const start = respond(h, 1);
  h.tick(1050);
  h.env.AudioUnlock = { getContext: () => ({
    resume() {}, decodeAudioData() {},
    createBufferSource: () => ({ connect() {}, start() { queueMicrotask(() => this.onended()); } }),
  }) };
  const player = h.load("tts.js", "AssistantTTS");
  await player.playAndWait("private", "YQ==", "audio/mpeg", start);
  start();
  const rows = h.bench.report();
  assert.equal(rows.length, 1);
  assert.equal(rows[0].play_ms, 1050);
  assert.equal(rows[0].rx_ms, 1000);
  assert.equal(rows[0].tts_ms, 45);
  assert.equal(rows[0].status, "ok");
  assert.doesNotMatch(JSON.stringify(rows), /private|YQ==|text|generation/);
  rows[0].status = "edited";
  assert.equal(h.bench.report()[0].status, "ok");
});

test("ignore old playback, duplicates and late packets, reject mock and empty audio", () => {
  const h = harness();
  h.bench.commit(100, 800);
  const old = respond(h, 1);
  h.bench.commit(200, 900);
  old();
  h.bench.receive({ event: "turn_started", generation: 2 });
  h.bench.receive({ event: "turn_cancelled", generation: 1 });
  assert.equal(respond(h, 1), undefined);
  assert.equal(respond(h, 2, { audio_base64: "" }), undefined);
  h.bench.commit(200, 900);
  assert.equal(respond(h, 3, { mock: true }), undefined);
  h.bench.commit(200, 900);
  h.tick(10200);
  h.expire();
  assert.equal(respond(h, 4), undefined);
  assert.equal(h.bench.report().map(t => t.status).join(), "cancelled,no_audio,mock,timeout");
});
