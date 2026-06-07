import io

from fastapi.testclient import TestClient


def post_start_session(
    client: TestClient,
    scenario_id: str = "interview",
    mode: str = "turn",
    *,
    context_bytes: bytes | None = None,
    context_filename: str = "upload.txt",
    custom_description: str = "",
    custom_ai_role: str = "",
    custom_user_role: str = "",
):
    data = {"scenario_id": scenario_id, "mode": mode}
    if custom_description:
        data["custom_scene_description"] = custom_description
    if custom_ai_role:
        data["custom_ai_role"] = custom_ai_role
    if custom_user_role:
        data["custom_user_role"] = custom_user_role
    files = None
    if context_bytes is not None:
        files = {
            "context_file": (context_filename, io.BytesIO(context_bytes), "text/plain"),
        }
    return client.post("/api/session/start", data=data, files=files)
