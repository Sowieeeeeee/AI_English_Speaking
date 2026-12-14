let selectedScenarioId = null;
let scenariosById = {};
let scenarioState = {};
let scenarioContextFiles = {};
let scenarioContextPreviewUrls = {};
let isRecording = false;
let recordingBound = false;
let recordingScenarioId = null;
let lastPlaybackTurns = [];
let openingInProgress = false;

let activePlayback = null;
let activePlaybackBtn = null;

function createScenarioState() {
  return {
    sessionId: null,
    sessionMeta: null,
    mode: "turn",
    started: false,
    ended: false,
    playbackUrls: [],
    turns: [],
    realtimeActive: false,
    preparingRealtime: false,
    realtimeReplyText: "",
    realtimeReplyGeneration: 0,
  };
}

function setMicrophoneStatus(text, tone = "") {
  const status = document.getElementById("microphone-status");
  if (!status) return;
  status.className = "hint";
  if (tone) status.classList.add(tone);
  status.textContent = text;
}

function formatMicrophoneInfo(info) {
  if (!info) return "Microphone details unavailable";

  const parts = [info.label || "Selected microphone"];
  if (info.sampleRate) parts.push(`${Math.round(info.sampleRate / 1000)} kHz`);
  if (info.channelCount) parts.push(`${info.channelCount} channel`);
  if (typeof info.echoCancellation === "boolean") {
    parts.push(`AEC ${info.echoCancellation ? "on" : "off"}`);
  }
  if (typeof info.noiseSuppression === "boolean") {
    parts.push(`noise suppression ${info.noiseSuppression ? "on" : "off"}`);
  }
  if (typeof info.autoGainControl === "boolean") {
    parts.push(`AGC ${info.autoGainControl ? "on" : "off"}`);
  }
  return parts.join(" · ");
}

function updateMicrophoneInfo(info, { usedFallback = false } = {}) {
  const details = formatMicrophoneInfo(info);
  if (usedFallback) {
    setMicrophoneStatus(
      `Selected microphone was unavailable. Using system default · ${details}`,
      "warning"
    );
    return;
  }
  setMicrophoneStatus(`Using ${details}`);
}

function renderMicrophoneOptions(devices) {
  const select = document.getElementById("microphone-select");
  if (!select) return;

  const selectedDeviceId = MicrophoneDevices.getSelectedDeviceId();
  select.innerHTML = "";

  const defaultOption = document.createElement("option");
  defaultOption.value = "";
  defaultOption.textContent = "System default microphone";
  select.appendChild(defaultOption);

  devices
    .filter((device) => device.deviceId !== "default")
    .forEach((device, index) => {
      const option = document.createElement("option");
      option.value = device.deviceId;
      option.textContent = MicrophoneDevices.labelForDevice(device, index);
      select.appendChild(option);
    });

  const hasSelectedDevice =
    selectedDeviceId && devices.some((device) => device.deviceId === selectedDeviceId);
  if (hasSelectedDevice) {
    select.value = selectedDeviceId;
  } else {
    if (selectedDeviceId && devices.length) {
      MicrophoneDevices.setSelectedDeviceId("");
    }
    select.value = "";
  }

  select.disabled = !MicrophoneDevices.isSupported();
  if (!devices.length) {
    setMicrophoneStatus(
      "No microphone list is available yet. Allow microphone permission when the practice begins.",
      "warning"
    );
  } else if (!MicrophoneDevices.getSelectedDeviceId()) {
    setMicrophoneStatus("System default microphone selected. A headset mic can be chosen here.");
  }
}

function updateMicrophonePickerState() {
  const select = document.getElementById("microphone-select");
  const refresh = document.getElementById("btn-refresh-microphones");
  const test = document.getElementById("btn-test-microphone");
  if (!select || !refresh || !test) return;
  const active = Object.values(scenarioState).some(
    (state) => state.started && !state.ended
  );
  select.disabled = active || !MicrophoneDevices.isSupported();
  refresh.disabled = active || !MicrophoneDevices.isSupported();
  test.disabled = active || !MicrophoneDevices.isSupported();
}

function setupMicrophonePicker() {
  const select = document.getElementById("microphone-select");
  const refresh = document.getElementById("btn-refresh-microphones");
  const test = document.getElementById("btn-test-microphone");
  if (!select || !refresh || !test) return;

  select.addEventListener("change", () => {
    MicrophoneDevices.setSelectedDeviceId(select.value);
    const selected = select.options[select.selectedIndex]?.textContent || "System default microphone";
    setMicrophoneStatus(`${selected} selected. Start a practice to test it.`);
  });

  refresh.addEventListener("click", async () => {
    refresh.disabled = true;
    setMicrophoneStatus("Refreshing microphone list…");
    try {
      await MicrophoneDevices.enumerate();
      setMicrophoneStatus("Microphone list refreshed. Select the headset mic before starting.");
    } catch (error) {
      setMicrophoneStatus(`Could not list microphones: ${error.message}`, "error");
    } finally {
      updateMicrophonePickerState();
    }
  });

  test.addEventListener("click", async () => {
    test.disabled = true;
    setMicrophoneStatus("Requesting microphone permission…");
    let stream = null;
    try {
      const capture = await MicrophoneDevices.requestStream();
      stream = capture.stream;
      updateMicrophoneInfo(MicrophoneDevices.describeStream(stream), capture);
    } catch (error) {
      setMicrophoneStatus(`Could not access microphone: ${error.message}`, "error");
    } finally {
      stream?.getTracks().forEach((track) => track.stop());
      updateMicrophonePickerState();
    }
  });

  MicrophoneDevices.startDiscovery(renderMicrophoneOptions).catch((error) => {
    setMicrophoneStatus(`Could not list microphones: ${error.message}`, "error");
    updateMicrophonePickerState();
  });
  updateMicrophonePickerState();
}

function getSelectedMode() {
  return document.querySelector('input[name="practice-mode"]:checked')?.value || "turn";
}

function isCustomScenario(scenarioId) {
  return scenariosById[scenarioId]?.is_custom === true;
}

function updateCustomScenarioUI(scenarioId) {
  const section = document.getElementById("section-custom");
  if (!section) return;

  if (!isCustomScenario(scenarioId)) {
    section.classList.add("hidden");
    return;
  }

  section.classList.remove("hidden");
  updateStartButtonState();
}

function updateStartButtonState() {
  const btn = document.getElementById("btn-start");
  if (!btn || !selectedScenarioId) return;

  const state = scenarioState[selectedScenarioId];
  if (state?.started && !state?.ended) {
    btn.disabled = true;
    return;
  }

  if (isCustomScenario(selectedScenarioId)) {
    const desc = document.getElementById("custom-scene-description")?.value.trim() || "";
    btn.disabled = desc.length < 8;
    return;
  }

  btn.disabled = false;
}

function updateContextUploadUI(scenarioId) {
  const section = document.getElementById("section-context");
  const hintEl = document.getElementById("context-hint");
  const fileInput = document.getElementById("context-file");
  const fileNameEl = document.getElementById("context-file-name");
  const clearBtn = document.getElementById("btn-clear-context");
  const scenario = scenariosById[scenarioId];
  const upload = scenario?.context_upload;

  if (!section || !hintEl || !fileInput || !fileNameEl || !clearBtn) return;

  if (!upload?.enabled) {
    section.classList.add("hidden");
    fileInput.value = "";
    fileNameEl.textContent = "No file selected";
    clearBtn.classList.add("hidden");
    return;
  }

  section.classList.remove("hidden");
  hintEl.textContent = `Upload ${upload.label} (${upload.accept}): ${upload.hint}`;
  fileInput.accept = upload.accept || ".txt,.md,.pdf";

  const saved = scenarioContextFiles[scenarioId];
  if (saved) {
    fileNameEl.textContent = saved.name;
    clearBtn.classList.remove("hidden");
  } else {
    fileInput.value = "";
    fileNameEl.textContent = "No file selected";
    clearBtn.classList.add("hidden");
  }
}

function contextLoadedMessage(session) {
  if (!session?.context_loaded) return "";
  const label = scenariosById[session.scenario_id]?.context_upload?.label || "Material";
  const preview = session.context_preview ? ` (${session.context_preview})` : "";
  const method =
    session.extraction_method === "ocr" ? " · OCR" : "";
  return `Loaded ${label}: ${session.context_filename}${method}${preview}`;
}

function contextMaterialLabel(scenarioId) {
  return scenariosById[scenarioId]?.context_upload?.label || "Reference material";
}

function formatFileSize(bytes) {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function contextFileKind(file) {
  const name = (file?.name || "").toLowerCase();
  if (/\.(png|jpe?g|webp)$/i.test(name)) return "image";
  if (/\.pdf$/i.test(name)) return "pdf";
  if (/\.(txt|md)$/i.test(name)) return "text";
  return "unknown";
}

function revokeContextPreviewUrl(scenarioId) {
  const url = scenarioContextPreviewUrls[scenarioId];
  if (!url) return;
  URL.revokeObjectURL(url);
  delete scenarioContextPreviewUrls[scenarioId];
}

function hideContextPanelViews(panel) {
  panel.querySelector(".context-panel-body")?.classList.add("hidden");
  const img = panel.querySelector(".context-panel-image");
  const embed = panel.querySelector(".context-panel-embed");
  if (img) {
    img.classList.add("hidden");
    img.removeAttribute("src");
  }
  if (embed) {
    embed.classList.add("hidden");
    embed.removeAttribute("src");
  }
}

function hideContextPanel() {
  const panel = document.getElementById("context-panel");
  if (!panel) return;
  panel.classList.add("hidden");
  document.body.classList.remove("has-context-panel");
  hideContextPanelViews(panel);
}

async function showContextFilePreview(scenarioId, file) {
  const panel = document.getElementById("context-panel");
  if (!panel || !file) {
    hideContextPanel();
    return;
  }

  revokeContextPreviewUrl(scenarioId);
  hideContextPanelViews(panel);

  const titleEl = panel.querySelector(".context-panel-title");
  const filenameEl = panel.querySelector(".context-panel-filename");
  const metaEl = panel.querySelector(".context-panel-meta");
  const bodyEl = panel.querySelector(".context-panel-body");
  const imgEl = panel.querySelector(".context-panel-image");
  const embedEl = panel.querySelector(".context-panel-embed");
  const kind = contextFileKind(file);

  if (titleEl) titleEl.textContent = contextMaterialLabel(scenarioId);
  if (filenameEl) filenameEl.textContent = file.name;
  if (metaEl) metaEl.textContent = `Original upload · ${formatFileSize(file.size)}`;

  try {
    if (kind === "text" && bodyEl) {
      bodyEl.textContent = await file.text();
      bodyEl.classList.remove("hidden");
    } else if (kind === "image" && imgEl) {
      const url = URL.createObjectURL(file);
      scenarioContextPreviewUrls[scenarioId] = url;
      imgEl.src = url;
      imgEl.classList.remove("hidden");
    } else if (kind === "pdf" && embedEl) {
      const url = URL.createObjectURL(file);
      scenarioContextPreviewUrls[scenarioId] = url;
      embedEl.src = url;
      embedEl.classList.remove("hidden");
    } else if (bodyEl) {
      bodyEl.textContent = "Preview is not available for this file type in the browser.";
      bodyEl.classList.remove("hidden");
    }
  } catch (e) {
    if (bodyEl) {
      bodyEl.textContent = `Could not read file: ${e.message}`;
      bodyEl.classList.remove("hidden");
    }
  }

  document.body.classList.add("has-context-panel");
  panel.classList.remove("hidden");
}

function updateContextPanelForScenario(scenarioId) {
  const file = scenarioContextFiles[scenarioId];
  if (file) {
    void showContextFilePreview(scenarioId, file);
  } else {
    revokeContextPreviewUrl(scenarioId);
    hideContextPanel();
  }
}

function isRealtimeMode(state) {
  return state?.mode === "realtime";
}

function getChatLog(scenarioId) {
  return document.querySelector(`#panel-${scenarioId} .chat-log`);
}

function getPanel(scenarioId) {
  return document.getElementById(`panel-${scenarioId}`);
}

async function initHealth() {
  const el = document.getElementById("health-status");
  try {
    const data = await API.health();
    const asrPart = data.asr_configured
      ? `ASR:Qwen (${data.asr_model || "qwen3-asr-flash"})`
      : "ASR:MOCK";
    const llmPart = data.llm_configured
      ? `LLM:Qwen (${data.llm_model || "qwen-turbo"})`
      : "LLM:MOCK";
    const ttsPart = data.tts_configured
      ? `TTS:CosyVoice (${data.tts_voice || "longanyang"})`
      : "TTS:browser";
    const ocrPart = data.ocr_configured
      ? `OCR:Qwen (${data.ocr_model || "qwen-vl-ocr"})`
      : "OCR:MOCK";
    el.textContent = `OK · ${asrPart} · ${llmPart} · ${ttsPart} · ${ocrPart}`;
    el.classList.add("ok");
  } catch (e) {
    el.textContent = `Service unavailable: ${e.message}`;
  }
}

function buildScenarioPanel(s) {
  const panel = document.createElement("section");
  panel.id = `panel-${s.id}`;
  panel.className = `card scenario-panel hidden theme-${s.theme}`;
  panel.dataset.scenarioId = s.id;
  panel.innerHTML = `
    <div class="scenario-header">
      <h2>${s.name}</h2>
      <p class="scenario-role">Roles: ${s.role_label} ↔ You</p>
      <p class="scenario-hint hint">${s.description}</p>
    </div>
    <p class="hint">Session ID: <code class="session-id">—</code> · Mode: <span class="session-mode">—</span></p>
    <div class="turn-ui">
      <div class="chat-log theme-${s.theme}"></div>
      <div class="record-bar">
        <button type="button" class="btn record btn-record" disabled>Hold to speak</button>
        <span class="record-status"></span>
      </div>
      <p class="hint panel-tip turn-tip">Release to transcribe; tap replay on each turn. Shown in this scenario only.</p>
    </div>
    <div class="realtime-ui hidden">
      <div class="scene-hint-card hidden">
        <p class="scene-hint-title">Scene</p>
        <p class="scene-hint-variant"></p>
        <p class="scene-hint-text"></p>
      </div>
      <div class="realtime-opening-banner hidden">
        <div class="opening-avatar" aria-hidden="true">🔊</div>
        <p class="opening-role"></p>
        <p class="opening-message">Preparing…</p>
      </div>
      <div class="realtime-status phase-ready">
        <span class="realtime-icon">🎤</span>
        <span class="realtime-label">Ready for realtime conversation</span>
      </div>
      <div class="realtime-wave"></div>
      <p class="hint realtime-tip">AI speaks first, then you talk; after a pause, AI replies automatically. Headphones recommended.</p>
    </div>
    <button type="button" class="btn btn-end-scenario">End practice</button>
    <button type="button" class="btn btn-realtime-stop hidden" disabled>Stop conversation</button>
  `;

  panel.querySelector(".btn-end-scenario").addEventListener("click", () => endPractice(s.id));
  panel.querySelector(".btn-realtime-stop").addEventListener("click", () => endPractice(s.id));
  return panel;
}

function applyPanelMode(scenarioId) {
  const panel = getPanel(scenarioId);
  const state = scenarioState[scenarioId];
  if (!panel || !state) return;

  const turnUi = panel.querySelector(".turn-ui");
  const realtimeUi = panel.querySelector(".realtime-ui");
  const realtime = isRealtimeMode(state);

  if (realtime) {
    turnUi.classList.add("hidden");
    realtimeUi.classList.remove("hidden");
  } else {
    turnUi.classList.remove("hidden");
    realtimeUi.classList.add("hidden");
  }

  const modeEl = panel.querySelector(".session-mode");
  if (modeEl) {
    modeEl.textContent = realtime ? "Realtime" : "Turn-based";
  }
}

function renderSceneHint(scenarioId, session) {
  const panel = getPanel(scenarioId);
  if (!panel || !session) return;
  const card = panel.querySelector(".scene-hint-card");
  if (!card) return;

  const description =
    session.scene_description ||
    session.scene_hint ||
    session.practice_hint ||
    "";
  if (!description && !session.variant_label) {
    card.classList.add("hidden");
    return;
  }

  const variantEl = card.querySelector(".scene-hint-variant");
  const textEl = card.querySelector(".scene-hint-text");
  variantEl.textContent = "Scene";
  textEl.textContent = description;
  card.classList.remove("hidden");
}

function setRealtimeOpeningBanner(scenarioId, { role = "", message = "", visible = false } = {}) {
  const panel = getPanel(scenarioId);
  if (!panel) return;
  const banner = panel.querySelector(".realtime-opening-banner");
  if (!banner) return;
  const roleEl = banner.querySelector(".opening-role");
  const msgEl = banner.querySelector(".opening-message");
  if (roleEl) roleEl.textContent = role;
  if (msgEl) msgEl.textContent = message;
  banner.classList.toggle("hidden", !visible);
  banner.classList.toggle("active", visible);
}

function setRealtimeStatus(scenarioId, phase, label) {
  const panel = getPanel(scenarioId);
  if (!panel) return;
  const status = panel.querySelector(".realtime-status");
  const wave = panel.querySelector(".realtime-wave");
  if (!status) return;

  status.className = `realtime-status phase-${phase}`;
  status.querySelector(".realtime-label").textContent = label;

  const icon = status.querySelector(".realtime-icon");
  if (phase === "loading") icon.textContent = "✨";
  else if (phase === "listening") icon.textContent = "🎤";
  else if (phase === "processing") icon.textContent = "⏳";
  else if (phase === "speaking" || phase === "opening") icon.textContent = "🔊";
  else icon.textContent = "💬";

  if (wave) {
    wave.classList.toggle(
      "active",
      phase === "listening" || phase === "speaking" || phase === "opening"
    );
  }
}

function prepareRealtimePracticeShell(scenarioId) {
  document.getElementById("section-practice").classList.remove("hidden");
  document.getElementById("section-summary").classList.add("hidden");
  document.getElementById("transcript-panel").classList.add("hidden");
  switchScenarioPanel(scenarioId);
  setRealtimeOpeningBanner(scenarioId, {
    visible: true,
    role: "",
    message: "Entering scene, generating opening and voice…",
  });
  setRealtimeStatus(scenarioId, "loading", "Loading, please wait…");
}

async function playImmersiveOpening(scenarioId, session) {
  const state = scenarioState[scenarioId];
  const speaker = session.role_label || "Assistant";
  renderSceneHint(scenarioId, session);
  setRealtimeOpeningBanner(scenarioId, {
    visible: true,
    role: speaker,
    message: "Listen to the AI opening first — no need to speak yet",
  });
  setRealtimeStatus(scenarioId, "opening", `${speaker} is speaking — please listen…`);

  pushTurn(state, {
    role: "assistant",
    text: session.opening_reply,
    assistantAudioBase64: session.opening_audio_base64 || "",
    assistantAudioMime: session.opening_audio_mime || "audio/mpeg",
    kind: "opening",
  });

  openingInProgress = true;
  try {
    await AudioUnlock.unlock();
    await new Promise((r) => setTimeout(r, 50));
    await AssistantTTS.playAndWait(
      session.opening_reply,
      session.opening_audio_base64 || "",
      session.opening_audio_mime || "audio/mpeg"
    );
  } finally {
    openingInProgress = false;
  }

  setRealtimeOpeningBanner(scenarioId, { visible: false });
  state.openingPlayed = true;
}

async function loadScenarios() {
  const container = document.getElementById("scenario-list");
  const panelsRoot = document.getElementById("practice-panels");

  try {
    const scenarios = await API.scenarios();
    container.innerHTML = "";
    panelsRoot.innerHTML = "";

    scenarios.forEach((s) => {
      scenarioState[s.id] = createScenarioState();
      scenariosById[s.id] = s;

      const label = document.createElement("label");
      label.className = "scenario-item";
      label.dataset.theme = s.theme;
      const metaLine = s.is_custom
        ? '<span class="meta">Opening and scene generated from your description</span>'
        : "";
      label.innerHTML = `
        <input type="radio" name="scenario" value="${s.id}" />
        <div>
          <strong>${s.name}</strong>
          <span>${s.description}</span>
          ${metaLine}
        </div>
      `;
      label.querySelector("input").addEventListener("change", () => {
        selectedScenarioId = s.id;
        document.querySelectorAll(".scenario-item").forEach((n) => n.classList.remove("selected"));
        label.classList.add("selected");
        updateCustomScenarioUI(s.id);
        updateContextUploadUI(s.id);
        updateContextPanelForScenario(s.id);
        updateStartButtonState();
        switchScenarioPanel(s.id);
      });
      container.appendChild(label);

      panelsRoot.appendChild(buildScenarioPanel(s));
    });

    setupRecording();
  } catch (e) {
    container.textContent = `Failed to load scenarios: ${e.message}`;
  }
}

function stopActivePlayback() {
  AssistantTTS.stop();
  SessionPlayback.stop();
  if (activePlayback) {
    activePlayback.pause();
    activePlayback.currentTime = 0;
    activePlayback = null;
  }
  if (activePlaybackBtn) {
    activePlaybackBtn.classList.remove("playing");
    activePlaybackBtn.textContent = "▶ Replay";
    activePlaybackBtn = null;
  }
}

function revokePlaybackUrls(scenarioId) {
  const state = scenarioState[scenarioId];
  if (!state) return;
  state.playbackUrls.forEach((url) => URL.revokeObjectURL(url));
  state.playbackUrls = [];
  stopActivePlayback();
}

function playRecording(url, btn) {
  if (activePlaybackBtn === btn && activePlayback && !activePlayback.paused) {
    stopActivePlayback();
    return;
  }
  stopActivePlayback();

  const audio = new Audio(url);
  activePlayback = audio;
  activePlaybackBtn = btn;
  btn.classList.add("playing");
  btn.textContent = "■ Stop";

  audio.onended = () => {
    if (activePlaybackBtn === btn) {
      btn.classList.remove("playing");
      btn.textContent = "▶ Replay";
      activePlayback = null;
      activePlaybackBtn = null;
    }
  };

  audio.play().catch(() => {
    stopActivePlayback();
    alert("Could not play recording. Please try again.");
  });
}

function appendBubble(scenarioId, role, text, meta) {
  const log = getChatLog(scenarioId);
  if (!log) return;
  const div = document.createElement("div");
  div.className = `bubble ${role}`;
  div.innerHTML = `<span class="text"></span>${meta ? `<span class="meta">${meta}</span>` : ""}`;
  div.querySelector(".text").textContent = text;
  log.appendChild(div);
  log.scrollTop = log.scrollHeight;
}

function appendAssistantBubble(scenarioId, speaker, text) {
  const log = getChatLog(scenarioId);
  if (!log) return;
  const div = document.createElement("div");
  div.className = "bubble assistant";

  const speakerEl = document.createElement("span");
  speakerEl.className = "speaker";
  speakerEl.textContent = speaker;
  div.appendChild(speakerEl);

  const textSpan = document.createElement("span");
  textSpan.className = "text";
  textSpan.textContent = text;
  div.appendChild(textSpan);

  log.appendChild(div);
  log.scrollTop = log.scrollHeight;
}

function appendUserBubble(scenarioId, text, meta, audioBlob) {
  const log = getChatLog(scenarioId);
  if (!log) return;
  const state = scenarioState[scenarioId];

  const div = document.createElement("div");
  div.className = "bubble user";

  const speakerEl = document.createElement("span");
  speakerEl.className = "speaker";
  speakerEl.textContent = "You";
  div.appendChild(speakerEl);

  const textSpan = document.createElement("span");
  textSpan.className = "text";
  textSpan.textContent = text;
  div.appendChild(textSpan);

  const footer = document.createElement("div");
  footer.className = "bubble-footer";

  if (meta) {
    const metaSpan = document.createElement("span");
    metaSpan.className = "meta";
    metaSpan.textContent = meta;
    footer.appendChild(metaSpan);
  }

  if (audioBlob) {
    const url = URL.createObjectURL(audioBlob);
    state.playbackUrls.push(url);

    const playBtn = document.createElement("button");
    playBtn.type = "button";
    playBtn.className = "btn-playback";
    playBtn.textContent = "▶ Replay";
    playBtn.addEventListener("click", () => playRecording(url, playBtn));
    footer.appendChild(playBtn);
  }

  div.appendChild(footer);
  log.appendChild(div);
  log.scrollTop = log.scrollHeight;
}

function pushTurn(state, turn) {
  state.turns.push(turn);
}

function updatePanelControls(scenarioId) {
  const panel = getPanel(scenarioId);
  const state = scenarioState[scenarioId];
  if (!panel || !state) return;

  const busy = AssistantTTS.isPlaying() || SessionPlayback.isPlaying();
  const canInteract = state.started && !state.ended && !state.ending && state.sessionId && !busy;

  const recordBtn = panel.querySelector(".btn-record");
  if (recordBtn) recordBtn.disabled = !canInteract || isRecording;

  const endBtn = panel.querySelector(".btn-end-scenario");
  const stopBtn = panel.querySelector(".btn-realtime-stop");
  const canEnd = state.started && !state.ended && !state.ending && state.sessionId;
  if (endBtn) endBtn.disabled = !canEnd;
  if (isRealtimeMode(state)) {
    if (endBtn) endBtn.classList.add("hidden");
    if (stopBtn) {
      stopBtn.classList.remove("hidden");
      stopBtn.disabled = !canEnd;
      stopBtn.textContent = "Stop conversation";
    }
  } else {
    if (endBtn) endBtn.classList.remove("hidden");
    if (stopBtn) stopBtn.classList.add("hidden");
  }

  const sessionEl = panel.querySelector(".session-id");
  sessionEl.textContent = state.sessionId || "—";

  if (state.sessionMeta?.practice_hint) {
    panel.querySelector(".scenario-hint").textContent = state.sessionMeta.practice_hint;
  }

  applyPanelMode(scenarioId);
  updateMicrophonePickerState();
}

function switchScenarioPanel(scenarioId) {
  if (!openingInProgress) {
    stopActivePlayback();
  }

  document.querySelectorAll(".scenario-panel").forEach((p) => p.classList.add("hidden"));
  const panel = getPanel(scenarioId);
  if (panel) panel.classList.remove("hidden");

  const state = scenarioState[scenarioId];
  const practiceRoot = document.getElementById("section-practice");

  if (state?.started || state?.preparingRealtime) {
    practiceRoot.classList.remove("hidden");
    document.getElementById("section-summary").classList.add("hidden");
  } else {
    practiceRoot.classList.add("hidden");
  }

  updatePanelControls(scenarioId);
  updateContextPanelForScenario(scenarioId);

  const btnStart = document.getElementById("btn-start");
  if (state?.ended) {
    btnStart.textContent = "Restart scenario";
    btnStart.disabled = false;
  } else if (state?.started) {
    btnStart.textContent = "Practice in progress";
    btnStart.disabled = true;
  } else {
    btnStart.textContent = "Start practice";
    updateStartButtonState();
  }
}

async function startPractice() {
  if (!selectedScenarioId) return;

  const scenarioId = selectedScenarioId;
  const state = scenarioState[scenarioId];
  const btn = document.getElementById("btn-start");
  const mode = getSelectedMode();

  if (state.started && !state.ended) {
    switchScenarioPanel(scenarioId);
    return;
  }

  if (state.ended) {
    const ok = confirm("This will clear the current conversation and start a new session. Continue?");
    if (!ok) return;
    revokePlaybackUrls(scenarioId);
    const log = getChatLog(scenarioId);
    if (log) log.innerHTML = "";
    state.ended = false;
    state.turns = [];
  }

  btn.disabled = true;
  await AudioUnlock.unlock();

  const isRealtime = mode === "realtime";
  if (isRealtime) {
    state.mode = "realtime";
    state.preparingRealtime = true;
    applyPanelMode(scenarioId);
    prepareRealtimePracticeShell(scenarioId);
    btn.textContent = "Preparing…";
  }

  // Check for active (unfinished) session to resume
  let resumeSessionId = null;
  try {
    const activeSessions = await API.listSessions(true);
    const match = activeSessions.find((s) => s.scenario_id === scenarioId);
    if (match) {
      const doResume = confirm(
        `You have an unfinished "${scenarioId}" session (${match.turn_count} turns). Resume where you left off?`
      );
      if (doResume) {
        resumeSessionId = match.session_id;
      }
    }
  } catch (e) {
    // Silently skip resume check
  }

  try {
    let session;

    if (resumeSessionId) {
      session = await API.resumeSession(resumeSessionId);
    } else {
      const contextFile = scenarioContextFiles[scenarioId] || null;
      const customOptions = isCustomScenario(scenarioId)
        ? {
            description: document.getElementById("custom-scene-description")?.value.trim() || "",
            aiRole: document.getElementById("custom-ai-role")?.value.trim() || "",
            userRole: document.getElementById("custom-user-role")?.value.trim() || "",
          }
        : null;
      session = await API.startSession(scenarioId, mode, contextFile, customOptions);
    }

    state.sessionId = session.session_id;
    state.sessionMeta = session;
    state.mode = session.mode || mode;
    state.started = true;
    state.ended = false;
    state.turns = [];
    state.realtimeActive = false;
    state.preparingRealtime = false;

    const log = getChatLog(scenarioId);
    if (log) log.innerHTML = "";

    applyPanelMode(scenarioId);

    if (isRealtimeMode(state)) {
      await playImmersiveOpening(scenarioId, session);
      await beginRealtimeListening(scenarioId);
    } else {
      appendAssistantBubble(scenarioId, session.role_label, session.opening_reply);
      if (
        session.scene_description &&
        (session.context_loaded || isCustomScenario(scenarioId))
      ) {
        appendBubble(scenarioId, "system", session.scene_description);
      } else {
        const contextMsg = contextLoadedMessage(session);
        if (contextMsg) {
          appendBubble(scenarioId, "system", contextMsg);
        }
      }
      appendBubble(
        scenarioId,
        "system",
        resumeSessionId
          ? "Resumed session. Continue where you left off."
          : "This is the dedicated chat for \"" + session.scenario_name + "\". Other scenarios stay separate."
      );
      pushTurn(state, {
        role: "assistant",
        text: session.opening_reply,
        kind: "opening",
      });

      // For resume: restore previous chat bubbles
      if (resumeSessionId) {
        try {
          const summary = await API.getSummary(resumeSessionId);
          summary.turns.forEach((turn) => {
            if (turn.role === "user") {
              appendUserBubble(scenarioId, turn.text, "", null);
            } else if (turn.role === "assistant" && turn.kind !== "opening") {
              appendAssistantBubble(scenarioId, session.role_label, turn.text);
            }
          });
          summary.turns.forEach((turn) => {
            pushTurn(state, { role: turn.role, text: turn.text, kind: turn.kind });
          });
        } catch (e) {
          // If loading history fails, continue with fresh session
        }
      }
    }

    document.getElementById("section-practice").classList.remove("hidden");
    document.getElementById("section-summary").classList.add("hidden");
    document.getElementById("transcript-panel").classList.add("hidden");
    switchScenarioPanel(scenarioId);
    if (isRealtimeMode(state)) {
      btn.textContent = "Practice in progress";
    }
  } catch (e) {
    state.preparingRealtime = false;
    setRealtimeOpeningBanner(scenarioId, { visible: false });
    alert(`Could not start session: ${e.message}`);
    btn.disabled = false;
    btn.textContent = "Start practice";
    switchScenarioPanel(scenarioId);
  }
}

function setRecordStatus(scenarioId, text) {
  const panel = getPanel(scenarioId);
  if (panel) panel.querySelector(".record-status").textContent = text;
}

function setupRecording() {
  if (recordingBound) return;
  recordingBound = true;

  document.getElementById("practice-panels").addEventListener("mousedown", (e) => {
    if (!e.target.classList.contains("btn-record")) return;
    const scenarioId = e.target.closest(".scenario-panel")?.dataset.scenarioId;
    if (scenarioId) startRecord(scenarioId, e.target);
  });

  document.getElementById("practice-panels").addEventListener("mouseup", (e) => {
    if (!e.target.classList.contains("btn-record")) return;
    const scenarioId = e.target.closest(".scenario-panel")?.dataset.scenarioId;
    if (scenarioId) stopRecord(scenarioId, e.target);
  });

  document.addEventListener("mouseup", () => {
    if (!isRecording || !recordingScenarioId) return;
    const state = scenarioState[recordingScenarioId];
    if (isRealtimeMode(state)) return;
    const panel = getPanel(recordingScenarioId);
    const btn = panel?.querySelector(".btn-record");
    if (btn) stopRecord(recordingScenarioId, btn);
  });

  document.getElementById("practice-panels").addEventListener(
    "touchstart",
    (e) => {
      const btn = e.target.closest(".btn-record");
      if (!btn) return;
      e.preventDefault();
      const scenarioId = btn.closest(".scenario-panel")?.dataset.scenarioId;
      if (scenarioId) startRecord(scenarioId, btn);
    },
    { passive: false }
  );

  document.getElementById("practice-panels").addEventListener(
    "touchend",
    (e) => {
      const btn = e.target.closest(".btn-record");
      if (!btn) return;
      e.preventDefault();
      const scenarioId = btn.closest(".scenario-panel")?.dataset.scenarioId;
      if (scenarioId) stopRecord(scenarioId, btn);
    },
    { passive: false }
  );
}

async function startRecord(scenarioId, btn) {
  const state = scenarioState[scenarioId];
  if (isRecording || !state?.sessionId || state.ended || AssistantTTS.isPlaying()) return;
  if (isRealtimeMode(state)) return;
  AssistantTTS.stop();
  if (selectedScenarioId !== scenarioId) {
    selectedScenarioId = scenarioId;
    switchScenarioPanel(scenarioId);
  }
  try {
    await AudioRecorder.start({
      onDeviceInfo: (info, details) => updateMicrophoneInfo(info, details),
    });
    isRecording = true;
    recordingScenarioId = scenarioId;
    btn.classList.add("recording");
    btn.textContent = "Recording…";
    setRecordStatus(scenarioId, "Recording — release to send");
  } catch (e) {
    alert(e.message);
  }
}

async function processDialogueTurn(scenarioId, blob, options = {}) {
  const state = scenarioState[scenarioId];
  const { showBubbles = true, onStatus } = options;
  const sessionId = state.sessionId;
  const result = await API.sendDialogue(sessionId, blob);
  if (state.sessionId !== sessionId || state.ending || state.ended) return;

  pushTurn(state, {
    role: "user",
    text: result.transcript,
    audioBlob: blob,
  });

  if (showBubbles) {
    const mockHint = result.mock_asr
      ? " (MOCK ASR)"
      : result.asr_engine === "qwen"
        ? " (Qwen ASR)"
        : " (cloud ASR)";
    appendUserBubble(scenarioId, result.transcript, mockHint, blob);
  }

  if (result.assistant_reply) {
    pushTurn(state, {
      role: "assistant",
      text: result.assistant_reply,
      assistantAudioBase64: result.assistant_audio_base64,
      assistantAudioMime: result.assistant_audio_mime,
    });

    if (showBubbles) {
      const speaker = result.role_label || state.sessionMeta?.role_label || "Assistant";
      const llmHint = result.mock_llm ? " (MOCK reply)" : " (Qwen)";
      const ttsHint = result.mock_tts ? "" : " 🔊";
      appendAssistantBubble(
        scenarioId,
        `${speaker} ${llmHint}${ttsHint}`,
        result.assistant_reply
      );
    }

    if (onStatus) onStatus("speaking", "AI is speaking…");
    await AssistantTTS.playAndWait(
      result.assistant_reply,
      result.assistant_audio_base64,
      result.assistant_audio_mime
    );
  }

  return result;
}

async function stopRecord(scenarioId, btn) {
  if (!isRecording) return;
  const state = scenarioState[scenarioId];
  if (!state?.sessionId || isRealtimeMode(state)) return;

  isRecording = false;
  recordingScenarioId = null;
  btn.classList.remove("recording");
  btn.textContent = "Hold to speak";
  setRecordStatus(scenarioId, "Transcribing…");
  btn.disabled = true;

  try {
    const blob = await AudioRecorder.stop();
    if (!blob || blob.size < 200) {
      setRecordStatus(scenarioId, "Recording too short — try again.");
      return;
    }
    await processDialogueTurn(scenarioId, blob, { showBubbles: true });
    setRecordStatus(scenarioId, "Done — continue or replay your recording.");
  } catch (e) {
    setRecordStatus(scenarioId, "");
    alert(`Speech recognition failed: ${e.message}`);
  } finally {
    updatePanelControls(scenarioId);
  }
}

async function beginRealtimeListening(scenarioId) {
  const state = scenarioState[scenarioId];
  if (!state?.sessionId || state.ended || !isRealtimeMode(state)) return;

  try {
    await RealtimeDuplex.start({
      sessionId: state.sessionId,
      onEvent: (event) => handleRealtimeEvent(scenarioId, event),
      onDeviceInfo: (info, details) => updateMicrophoneInfo(info, details),
      onDeviceLost: () => {
        setRealtimeStatus(scenarioId, "ready", "Headset microphone disconnected");
        setMicrophoneStatus(
          "The selected microphone was disconnected. Reconnecting with the system default…",
          "warning"
        );
        stopRealtimeListening();
        state.realtimeActive = false;
        updatePanelControls(scenarioId);
        if (state.started && !state.ended) {
          window.setTimeout(() => {
            if (state.started && !state.ended && !state.realtimeActive) {
              void beginRealtimeListening(scenarioId);
            }
          }, 0);
        }
      },
      onPhaseChange: (phase, label) => {
        if (phase === "listening") AssistantTTS.stop();
        setRealtimeStatus(scenarioId, phase, label);
      },
    });
    state.realtimeActive = true;
    setRealtimeStatus(
      scenarioId,
      "listening",
      "AI has opened — speak naturally; interrupt the assistant whenever needed"
    );
    updatePanelControls(scenarioId);
  } catch (e) {
    setRealtimeStatus(scenarioId, "ready", "Microphone unavailable");
    alert(`Could not start realtime mode: ${e.message}`);
  }
}

function handleRealtimeEvent(scenarioId, event) {
  const state = scenarioState[scenarioId];
  if (!state || state.ended) return;

  if (event.event === "transcription_final") {
    appendUserBubble(scenarioId, event.text, "", null);
    pushTurn(state, { role: "user", text: event.text });
    setRealtimeStatus(scenarioId, "processing", "Generating a reply…");
    return;
  }

  if (event.event === "reply_text") {
    state.realtimeReplyText = event.text || "";
    state.realtimeReplyGeneration = event.generation || 0;
    if (state.realtimeReplyText) {
      appendAssistantBubble(
        scenarioId,
        state.sessionMeta?.role_label || "Assistant",
        state.realtimeReplyText
      );
    }
    return;
  }

  if (event.event === "reply_audio") {
    const replyText = state.realtimeReplyText || "";
    if (replyText) {
      pushTurn(state, {
        role: "assistant",
        text: replyText,
        assistantAudioBase64: event.audio_base64,
        assistantAudioMime: event.mime,
      });
    }
    setRealtimeStatus(scenarioId, "speaking", "AI is speaking — interrupt whenever you need");
    void AssistantTTS.playAndWait(
      replyText, event.audio_base64, event.mime, window.VoiceBenchmark?.playback(event.generation)
    );
    return;
  }

  if (event.event === "interrupted" || event.event === "turn_cancelled") {
    AssistantTTS.stop();
    state.realtimeReplyText = "";
    setRealtimeStatus(scenarioId, "listening", "Listening — continue speaking");
    return;
  }

  if (event.event === "turn_complete") {
    setRealtimeStatus(scenarioId, "listening", "Listening — interrupt the assistant whenever needed");
    return;
  }

  if (event.event === "error") {
    setRealtimeStatus(scenarioId, "listening", `Realtime error: ${event.code || "unknown"}`);
  }
}

async function handleRealtimeUtterance(scenarioId, blob) {
  const state = scenarioState[scenarioId];
  if (!state?.realtimeActive || state.ended) return;

  try {
    setRealtimeStatus(scenarioId, "processing", "Processing speech and reply…");
    await processDialogueTurn(scenarioId, blob, {
      showBubbles: false,
      onStatus: (phase, label) => setRealtimeStatus(scenarioId, phase, label),
    });
  } catch (e) {
    setRealtimeStatus(scenarioId, "listening", "Recognition failed — try again");
    console.error(e);
  }
}

function stopRealtimeListening() {
  if (RealtimeDuplex.isRunning()) {
    RealtimeDuplex.stop();
  }
}

function renderStars(score) {
  const full = Math.round(score / 2);
  let stars = "";
  for (let i = 0; i < 5; i++) {
    stars += i < full ? "★" : "☆";
  }
  return stars;
}

// ── Level & streak helpers ────────────────────────────────

function getLevel(avgScore) {
  if (avgScore >= 9) return { emoji: "🏆", label: "Fluent", msg: "Near-native fluency!" };
  if (avgScore >= 7) return { emoji: "🌳", label: "Confident", msg: "Speaking with confidence!" };
  if (avgScore >= 5) return { emoji: "🌿", label: "Growing", msg: "Making good progress!" };
  return { emoji: "🌱", label: "Beginner", msg: "Every conversation makes you better!" };
}

function calcStreak(sessions) {
  if (!sessions || !sessions.length) return 0;
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  let streak = 0;
  for (let d = 0; d < 7; d++) {
    const check = new Date(today);
    check.setDate(check.getDate() - d);
    const checkStr = check.toISOString().slice(0, 10);
    const hasSession = sessions.some((s) => {
      const ended = s.ended_at ? new Date(s.ended_at) : null;
      return ended && ended.toISOString().slice(0, 10) === checkStr && s.turn_count >= 3;
    });
    if (hasSession) streak++;
    else break;
  }
  return streak;
}

function calcTrend(currentAvg, sessions, currentScenarioId) {
  const sameScenario = sessions
    .filter((s) => s.scenario_id === currentScenarioId && s.has_scoring)
    .slice(0, 2);
  if (sameScenario.length < 2) return "";
  try {
    // The second item is the previous session (current not in list yet)
    // We need to fetch saved session to get its score... skip for now
    return "";
  } catch (e) {
    return "";
  }
}

// ── Scoring rendering ──────────────────────────────────────

function renderScoring(scoring, roleLabel) {
  const scoringPanel = document.getElementById("scoring-panel");
  const overallEl = document.getElementById("scoring-overall");
  const turnsEl = document.getElementById("scoring-turns");
  if (!scoringPanel || !overallEl || !turnsEl) return;

  if (!scoring || !scoring.turns || scoring.turns.length === 0) {
    scoringPanel.classList.add("hidden");
    return;
  }

  scoringPanel.classList.remove("hidden");

  const avgOverall = Math.round(
    scoring.turns.reduce((s, t) => s + t.overall, 0) / scoring.turns.length
  );
  const avgGrammar = Math.round(
    scoring.turns.reduce((s, t) => s + t.grammar, 0) / scoring.turns.length
  );
  const avgFluency = Math.round(
    scoring.turns.reduce((s, t) => s + t.fluency, 0) / scoring.turns.length
  );
  const avgRelevance = Math.round(
    scoring.turns.reduce((s, t) => s + t.relevance, 0) / scoring.turns.length
  );
  const avgVocab = Math.round(
    scoring.turns.reduce((s, t) => s + t.vocabulary, 0) / scoring.turns.length
  );

  const level = getLevel(avgOverall);
  const mockBadge = scoring.mock
    ? '<span class="scoring-mock-badge">MOCK scores</span>'
    : "";

  overallEl.innerHTML = `
    <div class="overall-score">${avgOverall} <span style="font-size:1rem;color:var(--muted);">/ 10</span>${mockBadge}</div>
    <div class="overall-stars">${renderStars(avgOverall)}</div>
    <div class="scoring-level">
      <span class="level-emoji">${level.emoji}</span>
      <span class="level-label">${level.label}</span>
      <span class="level-msg">— ${level.msg}</span>
    </div>
    <div class="scoring-dimensions">
      <div class="scoring-dim">
        <div class="dim-label">Grammar</div>
        <div class="dim-value">${avgGrammar}</div>
        <div class="dim-bar"><div class="dim-bar-fill" style="width:${avgGrammar * 10}%"></div></div>
      </div>
      <div class="scoring-dim">
        <div class="dim-label">Fluency</div>
        <div class="dim-value">${avgFluency}</div>
        <div class="dim-bar"><div class="dim-bar-fill" style="width:${avgFluency * 10}%"></div></div>
      </div>
      <div class="scoring-dim">
        <div class="dim-label">Relevance</div>
        <div class="dim-value">${avgRelevance}</div>
        <div class="dim-bar"><div class="dim-bar-fill" style="width:${avgRelevance * 10}%"></div></div>
      </div>
      <div class="scoring-dim">
        <div class="dim-label">Vocabulary</div>
        <div class="dim-value">${avgVocab}</div>
        <div class="dim-bar"><div class="dim-bar-fill" style="width:${avgVocab * 10}%"></div></div>
      </div>
    </div>
  `;

  // Turn-by-turn
  turnsEl.innerHTML = scoring.turns
    .map(
      (t, i) => `
    <div class="scoring-turn ${t.has_chinese ? "has-chinese" : ""}">
      <div class="turn-text">Turn ${i + 1} ${t.has_chinese ? ' <span class="chinese-badge">⚠️ Contains Chinese</span>' : ""}</div>
      <div class="turn-scores">
        <span>Grammar <span class="score-num ${t.grammar < 6 ? "score-low" : ""}">${t.grammar}</span></span>
        <span>Fluency <span class="score-num">${t.fluency}</span></span>
        <span>Relevance <span class="score-num">${t.relevance}</span></span>
        <span>Vocabulary <span class="score-num">${t.vocabulary}</span></span>
        <span>Overall <span class="score-num ${t.overall < 5 ? "score-low" : ""}">${t.overall}/10</span></span>
      </div>
      ${t.has_chinese ? '<div class="turn-chinese-hint">Try expressing entirely in English next time.</div>' : ""}
      ${t.feedback ? `<div class="turn-feedback">${t.feedback}</div>` : ""}
      ${t.correction ? `<div class="turn-correction">💡 Suggested correction:<br><em>"${t.correction}"</em></div>` : ""}
    </div>
  `
    )
    .join("");

  // Summary audio + keywords
  let summaryHtml = "";
  if (scoring.summary_audio_text) {
    summaryHtml += `
    <div class="scoring-summary">
      <div class="summary-header">
        <span>🔈 Spoken Summary</span>
        <button class="btn small btn-play-summary">🔊 Play</button>
      </div>
      <p class="summary-text">${scoring.summary_audio_text}</p>
    </div>`;
  }
  if (scoring.keywords && scoring.keywords.length) {
    summaryHtml += `
    <div class="scoring-keywords">
      <div class="keywords-label">📝 Key words for this scenario:</div>
      <div class="keywords-list">
        ${scoring.keywords.map((kw) => `<span class="keyword-chip">${kw}</span>`).join("")}
      </div>
    </div>`;
  }
  if (summaryHtml) {
    turnsEl.insertAdjacentHTML("beforeend", summaryHtml);
    // Attach summary play button
    const summaryBtn = turnsEl.querySelector(".btn-play-summary");
    if (summaryBtn && scoring.summary_audio_text) {
      const text = scoring.summary_audio_text;
      summaryBtn.addEventListener("click", () => {
        if (SpeechReplay.isSpeaking()) {
          SpeechReplay.stop();
          summaryBtn.textContent = "🔊 Play";
          return;
        }
        summaryBtn.textContent = "⏹ Stop";
        SpeechReplay.speak(text, () => {
          summaryBtn.textContent = "🔊 Play";
        });
      });
    }
  }
}

// ── Speech Replay (browser speechSynthesis) ──────────────

const SpeechReplay = (() => {
  let currentUtterance = null;

  function speak(text, onEnd) {
    stop();
    if (!window.speechSynthesis) return;
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "en-US";
    u.rate = 0.95;
    currentUtterance = u;
    u.onend = () => {
      currentUtterance = null;
      if (onEnd) onEnd();
    };
    u.onerror = () => { currentUtterance = null; if (onEnd) onEnd(); };
    window.speechSynthesis.speak(u);
  }

  function stop() {
    if (window.speechSynthesis) {
      window.speechSynthesis.cancel();
    }
    currentUtterance = null;
  }

  function isSpeaking() {
    return !!currentUtterance && window.speechSynthesis && window.speechSynthesis.speaking;
  }

  return { speak, stop, isSpeaking };
})();

// ── Copy to clipboard ────────────────────────────────────

function copyToClipboard(text) {
  navigator.clipboard.writeText(text).then(() => {
    let toast = document.getElementById("copy-toast");
    if (!toast) {
      toast = document.createElement("div");
      toast.id = "copy-toast";
      toast.className = "copy-toast";
      document.body.appendChild(toast);
    }
    toast.textContent = "Copied!";
    toast.classList.add("show");
    setTimeout(() => toast.classList.remove("show"), 1500);
  }).catch(() => {});
}

// ── Auto-save timer ──────────────────────────────────────


// ── Transcript rendering with replay/copy buttons ────────

function renderTranscript(transcript, roleLabel) {
  const log = document.getElementById("transcript-log");
  log.innerHTML = "";

  transcript.turns.forEach((turn, idx) => {
    const line = document.createElement("div");
    line.className = `transcript-line ${turn.role}`;
    const speaker =
      turn.role === "user" ? "You" : roleLabel || transcript.role_label || "Assistant";

    line.innerHTML = `
      <span class="speaker">${speaker}:</span>
      <span class="text"></span>
      <span class="turn-actions">
        <button class="btn-replay-turn" data-turn-idx="${idx}" title="Replay aloud">🔊</button>
        <button class="btn-copy-turn" data-turn-idx="${idx}" title="Copy text">📋</button>
      </span>`;
    line.querySelector(".text").textContent = turn.text;

    // Replay button
    line.querySelector(".btn-replay-turn").addEventListener("click", function () {
      const btn = this;
      if (SpeechReplay.isSpeaking()) {
        SpeechReplay.stop();
        btn.classList.remove("playing");
        btn.textContent = "🔊";
        return;
      }
      btn.classList.add("playing");
      btn.textContent = "⏹";
      SpeechReplay.speak(turn.text, () => {
        btn.classList.remove("playing");
        btn.textContent = "🔊";
      });
    });

    // Copy button
    line.querySelector(".btn-copy-turn").addEventListener("click", () => {
      copyToClipboard(turn.text);
    });

    log.appendChild(line);
  });
}

async function endPractice(scenarioId) {
  const state = scenarioState[scenarioId];
  if (!state?.sessionId || state.ended || state.ending) return;
  const sessionId = state.sessionId;
  state.ending = true;
  updatePanelControls(scenarioId);

  if (state.realtimeActive) {
    stopRealtimeListening();
    state.realtimeActive = false;
  }

  stopActivePlayback();
  try {
    await API.endSession(sessionId);
    if (state.sessionId !== sessionId) return;
    state.ended = true;
    updatePanelControls(scenarioId);

    const name = state.sessionMeta?.scenario_name || scenariosById[scenarioId]?.name || "this scenario";
    const summaryEl = document.getElementById("summary-content");
    const transcriptPanel = document.getElementById("transcript-panel");
    const scoringPanel = document.getElementById("scoring-panel");

    summaryEl.textContent = `"${name}" practice ended. Analyzing your performance…`;
    document.getElementById("section-summary").classList.remove("hidden");
    document.getElementById("section-history").classList.add("hidden");

    if (isRealtimeMode(state)) {
      const transcript = await API.getTranscript(sessionId);
      renderTranscript(transcript, state.sessionMeta?.role_label);
      transcriptPanel.classList.remove("hidden");
      lastPlaybackTurns = state.turns.slice();
      const playBtn = document.getElementById("btn-play-all");
      playBtn.textContent = "▶ Play full conversation";
    } else {
      transcriptPanel.classList.add("hidden");
      lastPlaybackTurns = [];
    }

    try {
      const summary = await API.getSummary(sessionId);
      summaryEl.textContent = `"${name}" practice ended. Here's your performance review:`;
      if (isRealtimeMode(state)) {
        transcriptPanel.classList.remove("hidden");
      } else {
        renderTranscript(summary, state.sessionMeta?.role_label);
        transcriptPanel.classList.remove("hidden");
      }
      renderScoring(summary.scoring, state.sessionMeta?.role_label);

      // Show streak
      try {
        const allSessions = await API.listSessions();
        const streak = calcStreak(allSessions);
        if (streak > 0) {
          const streakEl = document.getElementById("scoring-turns");
          if (streakEl) {
            streakEl.insertAdjacentHTML(
              "beforeend",
              `<div class="scoring-streak">🔥 ${streak}-day streak! ${streak >= 7 ? "You're on fire!" : streak >= 3 ? "Keep it going!" : "Come back tomorrow!"}</div>`
            );
          }
        }
      } catch (e) {
        // silently skip
      }
    } catch (e) {
      summaryEl.textContent = `"${name}" practice ended. Scoring unavailable: ${e.message}`;
      scoringPanel.classList.add("hidden");
    }

    if (selectedScenarioId === scenarioId) {
      document.getElementById("btn-start").textContent = "Restart scenario";
      document.getElementById("btn-start").disabled = false;
    }
  } catch (e) {
    if (state.sessionId === sessionId) alert(`Could not end session: ${e.message}`);
  } finally {
    if (state.sessionId === sessionId) {
      state.ending = false;
      updatePanelControls(scenarioId);
    }
  }
}

const btnStartPractice = document.getElementById("btn-start");
btnStartPractice.addEventListener("mousedown", () => {
  void AudioUnlock.unlock();
});
btnStartPractice.addEventListener(
  "touchstart",
  () => {
    void AudioUnlock.unlock();
  },
  { passive: true }
);
btnStartPractice.addEventListener("click", startPractice);

document.getElementById("btn-play-all").addEventListener("click", async () => {
  const btn = document.getElementById("btn-play-all");
  if (SessionPlayback.isPlaying()) {
    SessionPlayback.stop();
    btn.textContent = "▶ Play full conversation";
    return;
  }
  if (!lastPlaybackTurns.length) {
    alert("No conversation to play.");
    return;
  }
  btn.textContent = "■ Stop playback";
  try {
    await SessionPlayback.playTimeline(lastPlaybackTurns);
  } catch (e) {
    alert(e.message);
  } finally {
    btn.textContent = "▶ Play full conversation";
  }
});

AssistantTTS.setOnStateChange(() => {
  if (selectedScenarioId) {
    updatePanelControls(selectedScenarioId);
  }
});

setupMicrophonePicker();

const customDescInput = document.getElementById("custom-scene-description");
if (customDescInput) {
  customDescInput.addEventListener("input", () => {
    updateStartButtonState();
  });
}

const contextFileInput = document.getElementById("context-file");
if (contextFileInput) {
  contextFileInput.addEventListener("change", () => {
    if (!selectedScenarioId) return;
    const file = contextFileInput.files?.[0];
    if (file) {
      scenarioContextFiles[selectedScenarioId] = file;
    } else {
      delete scenarioContextFiles[selectedScenarioId];
    }
    updateContextUploadUI(selectedScenarioId);
    updateContextPanelForScenario(selectedScenarioId);
  });
}

const btnClearContext = document.getElementById("btn-clear-context");
if (btnClearContext) {
  btnClearContext.addEventListener("click", () => {
    if (!selectedScenarioId) return;
    delete scenarioContextFiles[selectedScenarioId];
    updateContextUploadUI(selectedScenarioId);
    updateContextPanelForScenario(selectedScenarioId);
  });
}

async function loadHistory() {
  const historySection = document.getElementById("section-history");
  const historyList = document.getElementById("history-list");
  const filterEl = document.getElementById("history-filter");
  if (!historySection || !historyList) return;

  historySection.classList.remove("hidden");
  document.getElementById("section-summary").classList.add("hidden");
  document.getElementById("section-practice").classList.add("hidden");
  historyList.innerHTML = '<p class="placeholder">Loading saved sessions…</p>';

  const filterScenario = filterEl ? filterEl.value : "";

  try {
    const sessions = await API.listSessions();
    const filtered = filterScenario
      ? sessions.filter((s) => s.scenario_id === filterScenario)
      : sessions;

    if (!sessions.length) {
      historyList.innerHTML = '<p class="placeholder">No saved sessions yet. Complete a practice to see it here.</p>';
      return;
    }

    if (!filtered.length) {
      historyList.innerHTML = `<p class="placeholder">No sessions for "${filterScenario}".</p>`;
      return;
    }

    historyList.innerHTML = filtered
      .map((s) => {
        const date = s.ended_at
          ? new Date(s.ended_at).toLocaleString()
          : s.created_at
            ? new Date(s.created_at).toLocaleString()
            : "—";
        const activeBadge = s.ended_at
          ? ""
          : '<span class="history-badge unscored">Active</span>';
        const scoreBadge = s.has_scoring
          ? '<span class="history-badge scored">Scored</span>'
          : "";
        return `
        <div class="history-item" data-session-id="${s.session_id}">
          <div class="history-meta">
            <strong>${s.scenario_id} · ${s.mode} mode</strong>
            <span>${date} · ${s.turn_count} turns ${activeBadge} ${scoreBadge}</span>
          </div>
          <div class="history-actions">
            <button class="btn-history-delete" data-delete-id="${s.session_id}" title="Delete">🗑</button>
          </div>
        </div>`;
      })
      .join("");

    // Click to view session
    historyList.querySelectorAll(".history-item").forEach((item) => {
      item.addEventListener("click", async (e) => {
        if (e.target.closest(".btn-history-delete")) return;
        const sid = item.dataset.sessionId;
        historyList.innerHTML = '<p class="placeholder">Loading session…</p>';
        try {
          const summary = await API.getSavedSession(sid);
          document.getElementById("section-summary").classList.remove("hidden");
          document.getElementById("summary-content").textContent =
            `Saved session: "${summary.scenario_name}" · ${summary.mode} mode`;
          const transcriptPanel = document.getElementById("transcript-panel");
          transcriptPanel.classList.remove("hidden");
          renderTranscript(summary, summary.role_label);
          renderScoring(summary.scoring, summary.role_label);
          document.getElementById("btn-play-all").classList.remove("hidden");
        } catch (err) {
          historyList.innerHTML = `<p class="placeholder">Failed to load session: ${err.message}</p>`;
        }
      });
    });

    // Delete buttons
    historyList.querySelectorAll(".btn-history-delete").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        const sid = btn.dataset.deleteId;
        if (!confirm("Delete this session? This cannot be undone.")) return;
        try {
          await API.deleteSession(sid);
          for (const [scenarioId, state] of Object.entries(scenarioState)) {
            if (state.sessionId !== sid) continue;
            if (state.realtimeActive) stopRealtimeListening();
            revokePlaybackUrls(scenarioId);
            state.sessionId = null;
            state.sessionMeta = null;
            state.started = false;
            state.ended = false;
            state.ending = false;
            state.realtimeActive = false;
            state.turns = [];
            if (selectedScenarioId === scenarioId) switchScenarioPanel(scenarioId);
          }
          loadHistory();
        } catch (err) {
          alert(`Failed to delete: ${err.message}`);
        }
      });
    });
  } catch (e) {
    historyList.innerHTML = `<p class="placeholder">Failed to load history: ${e.message}</p>`;
  }
}

document.getElementById("btn-history").addEventListener("click", loadHistory);

const historyFilterEl = document.getElementById("history-filter");
if (historyFilterEl) {
  historyFilterEl.addEventListener("change", () => loadHistory());
}
const btnRefreshHistory = document.getElementById("btn-refresh-history");
if (btnRefreshHistory) {
  btnRefreshHistory.addEventListener("click", () => loadHistory());
}

initHealth();
loadScenarios();
