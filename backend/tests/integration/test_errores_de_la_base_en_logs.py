"""Un error de la base no deja en los logs los datos de la fila ni los parámetros.

Los parámetros de las sentencias del trabajador llevan el análisis (citas,
apodos), el resumen y los textos transcritos, y el ``DETAIL`` de PostgreSQL
repite la fila que viola un CHECK (CLAUDE.md §6.1).
"""

import json
import logging
import sys
from collections.abc import Callable

import pytest
from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.adapters.persistence.access_scope import (
    as_system,
    create_api_engine,
    create_worker_engine,
)
from app.core.config import Settings
from app.core.logging import JsonFormatter

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

SECRET = "la cita secreta del Chuy"
ENGINES = pytest.mark.parametrize(
    "build", [create_worker_engine, create_api_engine], ids=["trabajador", "api"]
)


async def _fail(build: Callable[[URL], AsyncEngine], settings: Settings) -> DBAPIError:
    engine = build(settings.database_url(test=True))
    try:
        async with engine.connect() as conn:
            await conn.execute(text("CREATE TEMP TABLE t_secret (x text CHECK (length(x) < 3))"))
            with pytest.raises(DBAPIError) as caught:
                await conn.execute(text("INSERT INTO t_secret VALUES (:x)"), {"x": SECRET})
    finally:
        await engine.dispose()
    return caught.value


@ENGINES
async def test_el_engine_no_repite_los_parametros(
    build: Callable[[URL], AsyncEngine], settings: Settings
) -> None:
    error = await _fail(build, settings)

    assert "[SQL parameters hidden due to hide_parameters=True]" in str(error)


@ENGINES
async def test_un_error_sin_la_fila_tampoco_trae_el_texto(
    build: Callable[[URL], AsyncEngine], settings: Settings
) -> None:
    # Como un bloqueo o un corte al guardar una corrección: el mensaje de la
    # base no repite la fila, así que solo hide_parameters esconde el texto.
    engine = build(settings.database_url(test=True))
    try:
        with as_system(), pytest.raises(DBAPIError) as caught:
            async with engine.begin() as conn:
                await conn.execute(text("SELECT CAST(:x AS text), 1 / 0"), {"x": SECRET})
    finally:
        await engine.dispose()

    assert SECRET not in str(caught.value)


@ENGINES
async def test_el_log_no_trae_la_fila_ni_los_parametros(
    build: Callable[[URL], AsyncEngine], settings: Settings
) -> None:
    error = await _fail(build, settings)
    try:
        raise RuntimeError("guardar el análisis") from error
    except RuntimeError:
        record = logging.LogRecord(
            "app", logging.ERROR, __file__, 1, "El análisis falló", None, sys.exc_info()
        )

    line = JsonFormatter().format(record)

    assert SECRET not in line
    exception = json.loads(line)["exception"]
    assert "CheckViolation" in exception
    assert "sqlstate=23514" in exception
    assert "constraint=t_secret_x_check" in exception
    assert "RuntimeError: guardar el análisis" in exception
