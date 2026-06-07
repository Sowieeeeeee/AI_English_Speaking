from fastapi import APIRouter

from backend.app.core.context_types import get_context_spec
from backend.app.core.scenario_catalog import list_scenarios
from backend.app.models.schemas import ContextUploadInfo, Scenario

router = APIRouter(prefix="/scenarios", tags=["scenarios"])


def _context_upload_for(scenario_id: str) -> ContextUploadInfo | None:
    spec = get_context_spec(scenario_id)
    if spec is None:
        return None
    return ContextUploadInfo(
        enabled=True,
        context_type=spec.context_type,
        label=spec.label_en,
        hint=spec.hint_en,
        accept=",".join(spec.accept_extensions),
    )


@router.get("", response_model=list[Scenario])
def list_scenario_api() -> list[Scenario]:
    return [
        Scenario(
            id=s.id,
            name=s.name,
            description=s.description,
            role_label=s.role_label,
            theme=s.theme,
            opening_preview=s.opening_reply[:80] + ("…" if len(s.opening_reply) > 80 else ""),
            context_upload=_context_upload_for(s.id),
            is_custom=s.id == "custom",
        )
        for s in list_scenarios()
    ]
