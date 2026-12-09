"""Revisores de salud contra servicios reales (base de pruebas y Redis de pruebas)."""

import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from app.adapters.health.postgres_probe import REQUIRED_EXTENSIONS, PostgresHealthProbe
from app.adapters.health.redis_probe import RedisHealthProbe
from app.domain.health import ComponentStatus

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def test_postgres_reporta_version_16_y_las_extensiones_que_se_piden(
    test_engine: AsyncEngine,
) -> None:
    result = await PostgresHealthProbe(test_engine).check()

    assert result.status is ComponentStatus.OK, result.detail
    assert result.info["postgres"].startswith("16.")
    assert set(REQUIRED_EXTENSIONS) <= set(result.info)


async def test_redis_responde_con_su_version(test_redis: Redis) -> None:
    result = await RedisHealthProbe(test_redis).check()

    assert result.status is ComponentStatus.OK, result.detail
    assert result.info["version"]
