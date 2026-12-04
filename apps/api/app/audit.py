import json
from uuid import UUID

from sqlalchemy import text

from app.db.session import platform_session


async def audit(action: str, *, actor_id: UUID | None = None, workspace_id: UUID | None = None,
                entity_type: str | None = None, entity_id: UUID | None = None, details: dict | None = None) -> None:
    async with platform_session() as s:
        await s.execute(
            text(
                "INSERT INTO audit_log (workspace_id, actor_id, action, entity_type, entity_id, details) "
                "VALUES (:ws, :a, :action, :et, :eid, CAST(:d AS jsonb))"
            ),
            {"ws": workspace_id, "a": actor_id, "action": action, "et": entity_type, "eid": entity_id,
             "d": json.dumps(details or {}, default=str)},
        )
