from __future__ import annotations

from typing import Any

from .config import settings
from .db import execute, fetchall, jsonb


def record(
    action: str,
    *,
    document_id: str | None = None,
    version_id: str | None = None,
    payload: dict[str, Any] | None = None,
    document_sha256: str | None = None,
    output_sha256: str | None = None,
    delivery: str = "local-store",
) -> None:
    execute(
        """
        insert into events (
          action, actor, document_id, version_id, payload,
          document_sha256, output_sha256, delivery
        ) values (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            action,
            settings.denpdf_actor,
            document_id,
            version_id,
            jsonb(payload or {}),
            document_sha256,
            output_sha256,
            delivery,
        ),
    )


def list_events(document_id: str | None = None, limit: int = 200) -> list[dict]:
    if document_id:
        return fetchall(
            """
            select id, at, document_id, version_id, action, actor, payload,
                   document_sha256, output_sha256, delivery
            from events
            where document_id = %s
            order by id desc
            limit %s
            """,
            (document_id, limit),
        )
    return fetchall(
        """
        select id, at, document_id, version_id, action, actor, payload,
               document_sha256, output_sha256, delivery
        from events
        order by id desc
        limit %s
        """,
        (limit,),
    )
