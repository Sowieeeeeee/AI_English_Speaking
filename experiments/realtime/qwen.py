"""Qwen3.8 Omni Flash Realtime frames for the Beijing workspace endpoint."""

import re
from itertools import count

from .protocol import RealtimeSession


class QwenSession(RealtimeSession):
    route = "C"
    ready_event = "session.updated"
    audio_event = "response.audio.delta"
    auth_errors = RealtimeSession.auth_errors | {"invalidapikey"}
    quota_errors = RealtimeSession.quota_errors | {
        "throttling", "throttling.ratequota", "throttling.allocationquota",
    }

    @staticmethod
    def endpoint(workspace: str) -> str:
        if workspace.isdigit() or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", workspace):
            raise ValueError("expected a single workspace label")
        return (
            f"wss://{workspace}.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime"
            "?model=qwen3.8-omni-flash-realtime"
        )

    def __init__(self, send, *, manual=False, transcribe=False):
        serial = count(1)

        def send_event(frame):
            send({"event_id": f"q_{next(serial)}", **frame})

        super().__init__(send_event, manual=manual, transcribe=transcribe)

    def configuration(self):
        return {
            "modalities": ["text", "audio"],
            "audio": {
                "input": {"format": {"type": "pcm", "sample_rate": 16000}},
                "output": {"format": {"type": "pcm", "sample_rate": self.output_rate}},
            },
            "turn_detection": None if self.manual else {"type": "semantic_vad"},
            "input_audio_transcription": (
                {"model": "qwen3-asr-flash-realtime"} if self.transcribe else None
            ),
        }
