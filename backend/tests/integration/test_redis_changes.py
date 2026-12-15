"""Avisos de cambio sobre el Redis de pruebas (``REDIS_TEST_URL``, ADR-0007 del localizador).

Cada prueba usa su propio stream y lo borra al terminar.
"""

import asyncio
import secrets
from collections.abc import AsyncIterator

import pytest
from redis.asyncio import Redis

from app.adapters.cache.redis_changes import RedisChangeBus
from app.domain.changes import Change, ChangeKind

pytestmark = pytest.mark.anyio

OF_ANA = Change(ChangeKind.AUDIO, 41, 5, stage="transcribing")
OF_PEPE = Change(ChangeKind.CASE, 3, 6)
WAIT = 5.0


@pytest.fixture
async def stream_key(test_redis: Redis) -> AsyncIterator[str]:
    key = f"transcriptor:cambios:prueba:{secrets.token_hex(4)}"
    yield key
    await test_redis.delete(key)


async def test_publica_y_se_pone_al_dia_desde_un_id(test_redis: Redis, stream_key: str) -> None:
    bus = RedisChangeBus(test_redis, stream_key=stream_key)
    assert await bus.latest() is None

    await bus.publish(OF_ANA)
    first = await bus.latest()
    await bus.publish(OF_PEPE)

    assert first is not None
    missed = await bus.since(first, limit=10)
    assert missed is not None
    assert [change for _, change in missed] == [OF_PEPE]
    assert await bus.since(first, limit=0) is None
    # Solo ids y la bandera: ni números ni nombres en Redis.
    [(_, fields)] = await test_redis.xrange(stream_key, count=1)
    assert fields == {b"d": b'{"k":"audio","i":41,"o":5,"s":"transcribing","h":false}'}


async def test_si_ya_se_borraron_avisos_pide_resync(test_redis: Redis, stream_key: str) -> None:
    bus = RedisChangeBus(test_redis, stream_key=stream_key, max_len=2)
    await bus.publish(OF_ANA)
    oldest = await bus.latest()
    assert oldest is not None
    # XTRIM aproximado borra por bloques: se fuerza el exacto para la prueba.
    for _ in range(5):
        await bus.publish(OF_PEPE)
    await test_redis.xtrim(stream_key, maxlen=2, approximate=False)

    assert await bus.since(oldest, limit=100) is None


async def test_escucha_lo_que_publica_otro_proceso(test_redis: Redis, stream_key: str) -> None:
    bus = RedisChangeBus(test_redis, stream_key=stream_key, block_ms=200)
    listening = bus.listen()
    first = asyncio.ensure_future(anext(listening))
    await asyncio.sleep(0.3)

    # Como otro proceso: otro publicador sobre el mismo stream.
    await RedisChangeBus(test_redis, stream_key=stream_key).publish(OF_PEPE)

    event_id, change = await asyncio.wait_for(first, WAIT)
    assert change == OF_PEPE
    assert event_id == await bus.latest()
    await listening.aclose()


async def test_sin_redis_publicar_no_detiene_nada() -> None:
    # Un puerto donde nada escucha: el aviso se pierde, la consulta sigue.
    down = Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2)
    try:
        await RedisChangeBus(down, stream_key="transcriptor:cambios:caido").publish(OF_ANA)
    finally:
        await down.aclose()
