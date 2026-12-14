"""Los engines de la API y del trabajador no llevan el texto a los errores (CLAUDE.md §6.1).

Si una consulta falla en la base (un bloqueo, un corte, un CHECK), el error
de SQLAlchemy trae sus parámetros; con ellos iría a dar al log el texto
transcrito o corregido. Se prueba contra la base de pruebas real, con un
texto sintético.
"""

from collections.abc import Callable

import pytest
from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.adapters.persistence.access_scope import as_system, create_api_engine, create_worker_engine
from app.core.config import Settings

pytestmark = pytest.mark.anyio

_SECRET = "texto sintético que no va al log"


@pytest.mark.parametrize("build", [create_api_engine, create_worker_engine])
async def test_un_error_de_la_base_no_trae_el_texto(
    settings: Settings, build: Callable[[URL], AsyncEngine]
) -> None:
    engine = build(settings.database_url(test=True))
    try:
        with as_system(), pytest.raises(DBAPIError) as error:
            async with engine.begin() as conn:
                # Falla en la base sin repetir el valor en su mensaje (como un bloqueo).
                await conn.execute(text("SELECT CAST(:text AS text), 1 / 0"), {"text": _SECRET})
    finally:
        await engine.dispose()

    assert _SECRET not in str(error.value)
