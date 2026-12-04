/**
 * Browser microphone discovery and capture constraints.
 *
 * A USB headset microphone is exposed by the browser as an audioinput
 * device. This module keeps device selection in one place so turn-based
 * recording and realtime PCM capture use the same input device and the same
 * WebRTC audio-processing hints.
 */
const MicrophoneDevices = (() => {
  const STORAGE_KEY = "ai-english-speaking.microphone-device-id";
  const FALLBACK_DEVICE_NAMES = ["Microphone 1", "Microphone 2", "Microphone 3"];

  let selectedDeviceId = readStoredDeviceId();
  let devices = [];
  let devicesChangedHandler = null;
  let deviceChangeBound = false;

  function readStoredDeviceId() {
    try {
      return window.localStorage.getItem(STORAGE_KEY) || "";
    } catch (_) {
      return "";
    }
  }

  function persistSelectedDeviceId() {
    try {
      if (selectedDeviceId) {
        window.localStorage.setItem(STORAGE_KEY, selectedDeviceId);
      } else {
        window.localStorage.removeItem(STORAGE_KEY);
      }
    } catch (_) {
      // Private browsing can disable localStorage. Device selection still works.
    }
  }

  function isSupported() {
    return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  }

  function getSelectedDeviceId() {
    return selectedDeviceId;
  }

  function setSelectedDeviceId(deviceId) {
    selectedDeviceId = deviceId || "";
    persistSelectedDeviceId();
  }

  function getConstraints(deviceId = selectedDeviceId) {
    const audio = {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
      channelCount: { ideal: 1 },
    };

    // An empty ID means that the browser should use the system default input.
    if (deviceId) audio.deviceId = { exact: deviceId };
    return { audio };
  }

  function notifyDevicesChanged() {
    if (devicesChangedHandler) devicesChangedHandler(devices.slice());
  }

  async function enumerate() {
    if (!navigator.mediaDevices?.enumerateDevices) {
      devices = [];
      notifyDevicesChanged();
      return [];
    }

    const allDevices = await navigator.mediaDevices.enumerateDevices();
    devices = allDevices.filter((device) => device.kind === "audioinput");
    notifyDevicesChanged();
    return devices.slice();
  }

  function bindDeviceChange() {
    if (deviceChangeBound || !navigator.mediaDevices?.addEventListener) return;
    navigator.mediaDevices.addEventListener("devicechange", () => {
      void enumerate().catch(() => {
        // A temporary device change should not interrupt an active session.
      });
    });
    deviceChangeBound = true;
  }

  async function startDiscovery(onChange) {
    devicesChangedHandler = onChange || null;
    bindDeviceChange();
    return enumerate();
  }

  async function requestStream() {
    if (!isSupported()) {
      throw new Error("This browser does not support microphone access.");
    }

    const requestedDeviceId = selectedDeviceId;
    try {
      const stream = await navigator.mediaDevices.getUserMedia(
        getConstraints(requestedDeviceId)
      );
      await refreshAfterPermission();
      return { stream, usedFallback: false };
    } catch (error) {
      // A headset can be unplugged after it was selected. Retry once with the
      // system default so the next practice can continue without stale state.
      const canFallback =
        requestedDeviceId &&
        ["NotFoundError", "OverconstrainedError"].includes(error?.name);
      if (!canFallback) throw error;

      setSelectedDeviceId("");
      const stream = await navigator.mediaDevices.getUserMedia(getConstraints(""));
      await refreshAfterPermission();
      return { stream, usedFallback: true };
    }
  }

  async function refreshAfterPermission() {
    try {
      await enumerate();
    } catch (_) {
      // Permission succeeded, so a failed labels refresh should not block audio.
    }
  }

  function describeStream(stream) {
    const track = stream?.getAudioTracks?.()[0];
    const settings = track?.getSettings?.() || {};
    return {
      label: track?.label || "Selected microphone",
      deviceId: settings.deviceId || selectedDeviceId || "",
      sampleRate: settings.sampleRate ?? null,
      channelCount: settings.channelCount ?? null,
      echoCancellation: settings.echoCancellation ?? null,
      noiseSuppression: settings.noiseSuppression ?? null,
      autoGainControl: settings.autoGainControl ?? null,
    };
  }

  function labelForDevice(device, index) {
    if (device.label) return device.label;
    if (device.deviceId === "default") return "System default microphone";
    return FALLBACK_DEVICE_NAMES[index] || `Microphone ${index + 1}`;
  }

  function getDevices() {
    return devices.slice();
  }

  return {
    enumerate,
    getConstraints,
    getDevices,
    getSelectedDeviceId,
    isSupported,
    labelForDevice,
    describeStream,
    requestStream,
    setSelectedDeviceId,
    startDiscovery,
  };
})();
