"""La bitácora de los reportes, contra el PostgreSQL de pruebas (F5).

- cada reporte deja un renglón en ``audit_log`` con su acción, la entidad
  (``audios`` o ``cases``), el id, el formato y desde dónde se pidió;
- quien no es superusuario también puede anotarlo (política de ``audit_log``);
- en «Bitácora» caen en el grupo «Reportes».
"""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.adapters.persistence.access_scope import as_user, create_api_engine
from app.adapters.persistence.audit_trail_repository import PostgresAuditTrail
from app.adapters.persistence.reports_repository import PostgresReportLog
from app.application.audit import Actor, AuditEntry
from app.application.use_cases.reports import ACTION_AUDIO_REPORT, ACTION_CASE_REPORT
from app.core.config import Settings
from app.domain.access import AuthUser, Role
from app.domain.audit_trail import AuditGroup, AuditQuery
from app.domain.reports import ReportKind

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

BACKEND_DIR = Path(__file__).resolve().parents[2]
ANA = "prueba-reporte-ana"


def _empty(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM audit_log WHERE user_id = :a"), {"a": ANA})
        conn.execute(text("DELETE FROM users WHERE username = :a"), {"a": ANA})


@pytest.fixture
def sync_engine(settings: Settings) -> Iterator[Engine]:
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("ALEMBIC_TARGET", "test")
        command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    engine = create_engine(settings.database_url(test=True))
    _empty(engine)
    yield engine
    _empty(engine)
    engine.dispose()


@pytest.fixture
def ana(sync_engine: Engine) -> AuthUser:
    with sync_engine.begin() as conn:
        user_id = conn.execute(
            text(
                "INSERT INTO users (username, display_name, role, created_by) "
                "VALUES (:u, 'Ana Reportes', 'user', 'prueba') RETURNING id"
            ),
            {"u": ANA},
        ).scalar_one()
    return AuthUser(int(user_id), ANA, "Ana Reportes", Role.USER)


@pytest.fixture
async def engine(settings: Settings, sync_engine: Engine) -> AsyncIterator[AsyncEngine]:
    async_engine = create_api_engine(settings.database_url(test=True))
    yield async_engine
    await async_engine.dispose()


async def test_cada_reporte_queda_en_la_bitacora(
    ana: AuthUser, engine: AsyncEngine, sync_engine: Engine, test_engine: AsyncEngine
) -> None:
    log = PostgresReportLog(engine)
    actor = Actor(ana.username, "198.51.100.7")

    with as_user(ana):
        await log.log(
            ReportKind.AUDIO,
            12,
            AuditEntry(actor, ACTION_AUDIO_REPORT, {"format": "pdf", "name": "llamada ñandú.wav"}),
        )
        await log.log(
            ReportKind.CASE,
            3,
            AuditEntry(actor, ACTION_CASE_REPORT, {"format": "html", "name": "Robo", "audios": 4}),
        )

    with sync_engine.begin() as conn:
        rows = conn.execute(
            text(
                "SELECT action, entity_type, entity_id, payload, host(ip) AS ip "
                "FROM audit_log WHERE user_id = :a ORDER BY id"
            ),
            {"a": ANA},
        ).all()
    assert [tuple(row) for row in rows] == [
        (
            ACTION_AUDIO_REPORT,
            "audios",
            "12",
            {"format": "pdf", "name": "llamada ñandú.wav"},
            "198.51.100.7",
        ),
        (
            ACTION_CASE_REPORT,
            "cases",
            "3",
            {"format": "html", "name": "Robo", "audios": 4},
            "198.51.100.7",
        ),
    ]
    events = await PostgresAuditTrail(test_engine).events(
        AuditQuery(AuditGroup.REPORTS, actor=ANA), 10
    )
    assert [(e.action, e.actor_name) for e in events] == [
        (ACTION_CASE_REPORT, "Ana Reportes"),
        (ACTION_AUDIO_REPORT, "Ana Reportes"),
    ]
