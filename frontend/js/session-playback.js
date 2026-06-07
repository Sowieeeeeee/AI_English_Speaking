/**
 * Play back a full practice session in timeline order (user audio + assistant TTS).
 */
const SessionPlayback = (() => {
  let activeAudio = null;
  let stopped = false;

  function stop() {
    stopped = true;
    AssistantTTS.stop();
    if (activeAudio) {
      activeAudio.pause();
      activeAudio.currentTime = 0;
      activeAudio = null;
    }
  }

  function playBlob(blob) {
    return new Promise((resolve, reject) => {
      if (stopped || !blob) {
        resolve();
        return;
      }
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      activeAudio = audio;
      const cleanup = () => URL.revokeObjectURL(url);

      audio.onended = () => {
        cleanup();
        if (activeAudio === audio) activeAudio = null;
        resolve();
      };
      audio.onerror = () => {
        cleanup();
        if (activeAudio === audio) activeAudio = null;
        reject(new Error("Could not play recording segment."));
      };
      audio.play().catch((err) => {
        cleanup();
        if (activeAudio === audio) activeAudio = null;
        reject(err);
      });
    });
  }

  async function playTimeline(turns) {
    stop();
    stopped = false;

    for (const turn of turns) {
      if (stopped) break;
      if (turn.role === "user" && turn.audioBlob) {
        await playBlob(turn.audioBlob);
      } else if (turn.role === "assistant") {
        await AssistantTTS.playAndWait(
          turn.text,
          turn.assistantAudioBase64 || "",
          turn.assistantAudioMime || "audio/mpeg"
        );
      }
    }
    stop();
  }

  function isPlaying() {
    return !!activeAudio || AssistantTTS.isPlaying();
  }

  return { playTimeline, stop, isPlaying };
})();
