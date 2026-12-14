"""Boson Higgs Realtime 1.5 protocol, with an injected offline message sink."""

from .protocol import Playback, RealtimeSession


class HiggsSession(RealtimeSession):
    route = "B"
    endpoint = "wss://api.boson.ai/v1/realtime?model=higgs-realtime-1.5"
    ready_event = "session.created"
    audio_event = "response.output_audio.delta"
    close_codes = {3000: "auth", 4429: "quota", 1013: "quota", 1009: "protocol"}

    def configuration(self):
        audio_in = {
            "format": {"type": "audio/pcm", "rate": 16000},
            "turn_detection": None if self.manual else {"type": "semantic_vad"},
        }
        if self.transcribe:
            audio_in["transcription"] = {"model": "higgs-stt-3.1"}
        return {
            "output_modalities": ["audio"],
            "max_output_tokens": 512,
            "audio": {
                "input": audio_in,
                "output": {"format": {"type": "audio/pcm", "rate": self.output_rate}},
            },
        }

    def _truncate(self, current: Playback):
        self.truncate_played(current.item_id, current.content_index, current.played_samples)

    def truncate_played(self, item_id: str, content_index: int, samples: int):
        self.send({
            "type": "conversation.item.truncate",
            "item_id": item_id,
            "content_index": content_index,
            "audio_end_ms": samples * 1000 // self.output_rate,
        })
