"""``ReportLogPort`` en PostgreSQL: cada reporte queda en la bitácora (F5).

Un renglón en ``audit_log`` con la acción (``report.audio_generated`` o
``report.case_generated``), la entidad (``audios`` o ``cases``, las mismas
de sus repositorios) y el formato. La política de ``audit_log`` deja
escribir a cualquiera que entró.

No hace: no guarda el archivo del reporte (se arma cada vez que se pide).
"""

import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.adapters.persistence.audios_repository import ENTITY_AUDIO
from app.adapters.persistence.cases_repository import ENTITY_CASE
from app.application.audit import AuditEntry
from app.domain.reports import ReportKind

_ENTITY = {ReportKind.AUDIO: ENTITY_AUDIO, ReportKind.CASE: ENTITY_CASE}

_AUDIT = text(
    "INSERT INTO audit_log (user_id, action, entity_type, entity_id, payload, ip) "
    "VALUES (:user_id, :action, :entity_type, :entity_id, CAST(:payload AS jsonb), "
    "CAST(:ip AS inet))"
)


class PostgresReportLog:
    """La bitácora de los reportes.

    Args:
        engine: El motor de la API (con el contexto de quien pide).
    """

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def log(self, kind: ReportKind, entity_id: int, audit: AuditEntry) -> None:
        """Anota el reporte en la bitácora."""
        async with self._engine.begin() as conn:
            await conn.execute(
                _AUDIT,
                {
                    "user_id": audit.actor.user_id,
                    "action": audit.action,
                    "entity_type": _ENTITY[kind],
                    "entity_id": str(entity_id),
                    "payload": json.dumps(dict(audit.payload), ensure_ascii=False, default=str),
                    "ip": audit.actor.ip,
                },
            )
