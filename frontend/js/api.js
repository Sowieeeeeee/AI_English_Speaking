function formatApiDetail(detail, fallback = "Request failed") {
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object" && item.msg) return item.msg;
        return JSON.stringify(item);
      })
      .join("; ");
  }
  if (detail && typeof detail === "object" && detail.msg) return detail.msg;
  return fallback;
}

const API = {
  async get(path) {
    const res = await fetch(path);
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(formatApiDetail(err.detail, res.statusText || `HTTP ${res.status}`));
    }
    return res.json();
  },

  async post(path, body) {
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(formatApiDetail(err.detail, res.statusText || `HTTP ${res.status}`));
    }
    return res.json();
  },

  health() {
    return this.get("/api/health");
  },

  scenarios() {
    return this.get("/api/scenarios");
  },

  async startSession(scenarioId, mode = "turn", contextFile = null, customOptions = null) {
    const form = new FormData();
    form.append("scenario_id", scenarioId);
    form.append("mode", mode);
    if (contextFile) {
      form.append("context_file", contextFile, contextFile.name);
    }
    if (customOptions) {
      form.append("custom_scene_description", customOptions.description || "");
      if (customOptions.aiRole) form.append("custom_ai_role", customOptions.aiRole);
      if (customOptions.userRole) form.append("custom_user_role", customOptions.userRole);
    }

    const res = await fetch("/api/session/start", {
      method: "POST",
      body: form,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(formatApiDetail(err.detail, res.statusText || `HTTP ${res.status}`));
    }
    return res.json();
  },

  getTranscript(sessionId) {
    return this.get(`/api/session/${sessionId}/transcript`);
  },

  getSummary(sessionId) {
    return this.get(`/api/session/${sessionId}/summary`);
  },

  listSessions(activeOnly = false) {
    const qs = activeOnly ? "?active=true" : "";
    return this.get(`/api/sessions${qs}`);
  },

  getSavedSession(sessionId) {
    return this.get(`/api/sessions/${sessionId}`);
  },

  deleteSession(sessionId) {
    return fetch(`/api/sessions/${sessionId}`, { method: "DELETE" }).then((r) => {
      if (!r.ok) throw new Error("Failed to delete session");
      return r.json();
    });
  },

  autoSave(sessionId) {
    return this.post(`/api/session/${sessionId}/autosave`, {});
  },

  resumeSession(sessionId) {
    return this.post(`/api/session/${sessionId}/resume`, {});
  },

  endSession(sessionId) {
    return this.post("/api/session/end", { session_id: sessionId });
  },

  async sendDialogue(sessionId, audioBlob) {
    const form = new FormData();
    form.append("session_id", sessionId);
    form.append("audio", audioBlob, "recording.webm");

    const res = await fetch("/api/dialogue", {
      method: "POST",
      body: form,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(formatApiDetail(err.detail, res.statusText || `HTTP ${res.status}`));
    }
    return res.json();
  },
};
