"""Avisos de cambio sobre un stream de Redis (viene del localizador, su ADR-0007).

Implementa ``ChangePublisherPort`` y ``ChangeFeedPort`` con el stream
``transcriptor:cambios``:

- ``publish`` agrega un aviso (``XADD``) y deja solo los últimos
  ``STREAM_MAX_LEN`` (aproximado, que es lo barato para Redis);
- ``listen`` lee los nuevos con ``XREAD BLOCK``: cualquier proceso que
  escriba (la API, el trabajador que transcribe, un comando) llega a todos los
  procesos que escuchan;
- ``since`` devuelve los posteriores a un id (``XRANGE``), para que una
  pantalla que se reconecta se ponga al día sin volver a pedir todo.

Se eligió un stream y no ``PUBLISH``/``SUBSCRIBE`` porque guarda los avisos
recientes con un id ordenado: al reconectar no se pierde lo que pasó en
medio, y el id es el mismo en todos los procesos.

Cada aviso guarda solo ids, la etapa del audio y si es del equipo: tipo, id,
dueño, etapa y compartido. **Nunca** el nombre del audio, su texto ni el
nombre de la persona.

Si Redis no responde, ``publish`` lo anota en el log (solo el tipo de error)
y no detiene el trabajo; ``listen`` reintenta con espera creciente.

No hace: no decide quién recibe cada aviso ni habla con la pantalla
(``application/use_cases/changes.py`` y ``api/v1/events.py``).
"""

import asyncio
import json
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.domain.changes import FIRST_EVENT_ID, Change, ChangeKind, newer

logger = logging.getLogger(__name__)

STREAM_KEY = "transcriptor:cambios"
# Avisos que se guardan para ponerse al día. Un día de trabajo intenso deja
# unos cientos (cada audio deja uno por etapa); con 2000 una pantalla puede
# pasar horas desconectada y ponerse al día sin pedir todo.
STREAM_MAX_LEN = 2000
# Cuánto espera cada XREAD antes de volver a preguntar. Corto para notar
# pronto una conexión muerta; los avisos llegan al momento de todos modos.
BLOCK_MILLISECONDS = 5000
# Avisos que se leen de una vez.
READ_COUNT = 100
# Espera entre reintentos si Redis no responde: de 1 s hasta 30 s.
RETRY_FIRST_SECONDS = 1.0
RETRY_MAX_SECONDS = 30.0
_DATA_FIELD = b"d"


def encode(change: Change) -> str:
    """El aviso en JSON compacto (solo ids, la etapa y si es compartido)."""
    return json.dumps(
        {
            "k": change.kind.value,
            "i": change.entity_id,
            "o": change.owner_id,
            "s": change.stage,
            "h": change.shared,
        },
        separators=(",", ":"),
    )


def decode(raw: bytes | str) -> Change | None:
    """Lee un aviso guardado; ``None`` si no tiene la forma esperada."""
    try:
        data = json.loads(raw)
        return Change(
            kind=ChangeKind(data["k"]),
            entity_id=int(data["i"]),
            owner_id=int(data["o"]),
            stage=str(data.get("s", "")),
            shared=bool(data.get("h", False)),
        )
    except (ValueError, KeyError, TypeError):
        return None


def _text(value: bytes | str) -> str:
    return value.decode() if isinstance(value, bytes) else value


def _entries(
    rows: list[tuple[bytes | str, dict[bytes | str, bytes | str]]],
) -> list[tuple[str, Change]]:
    found: list[tuple[str, Change]] = []
    for raw_id, fields in rows:
        raw = fields.get(_DATA_FIELD, fields.get(_DATA_FIELD.decode()))
        change = decode(raw) if raw is not None else None
        if change is None:
            logger.warning(
                "Aviso de cambio con formato inválido", extra={"event_id": _text(raw_id)}
            )
            continue
        found.append((_text(raw_id), change))
    return found


class RedisChangeBus:
    """``ChangePublisherPort`` y ``ChangeFeedPort`` sobre un stream de Redis.

    Args:
        client: Cliente compartido (escribir y leer al momento).
        listener: Cliente propio para ``XREAD BLOCK``: no debe tener un
            ``socket_timeout`` menor que ``block_ms``, y así la espera no
            ocupa una conexión del cliente compartido.
        stream_key: El stream (las pruebas usan uno propio).
        max_len: Avisos que se guardan.
        block_ms: Cuánto espera cada lectura.
        sleep: Cómo esperar entre reintentos (las pruebas lo cambian).
    """

    def __init__(  # noqa: PLR0913 — dos clientes y ajustes por nombre (*).
        self,
        client: Redis,
        listener: Redis | None = None,
        *,
        stream_key: str = STREAM_KEY,
        max_len: int = STREAM_MAX_LEN,
        block_ms: int = BLOCK_MILLISECONDS,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._redis = client
        self._listener = listener or client
        self._key = stream_key
        self._max_len = max_len
        self._block_ms = block_ms
        self._sleep = sleep

    async def publish(self, change: Change) -> None:
        """Ver ``ChangePublisherPort.publish``."""
        try:
            await self._redis.xadd(
                self._key,
                {_DATA_FIELD: encode(change)},
                maxlen=self._max_len,
                approximate=True,
            )
        except (RedisError, OSError) as error:
            # Solo el tipo: la pantalla se pone al día con su revisión periódica.
            logger.warning(
                "No se pudo dejar el aviso de cambio",
                extra={"kind": change.kind.value, "error": type(error).__name__},
            )

    async def latest(self) -> str | None:
        """Ver ``ChangeFeedPort.latest``."""
        rows = await self._redis.xrevrange(self._key, count=1)
        return _text(rows[0][0]) if rows else None

    async def since(self, after: str, limit: int) -> list[tuple[str, Change]] | None:
        """Ver ``ChangeFeedPort.since``."""
        if await self._trimmed_after(after):
            return None
        rows = await self._redis.xrange(self._key, min=f"({after}", max="+", count=limit + 1)
        if len(rows) > limit:
            return None
        return _entries(rows)

    async def _trimmed_after(self, after: str) -> bool:
        # Solo se borran avisos cuando el stream llega a su tope: por debajo
        # de él no falta nada. En el tope, si el más viejo que queda es
        # posterior a «after», pudo borrarse algo que la pantalla no vio.
        if await self._redis.xlen(self._key) < self._max_len:
            return False
        oldest = await self._redis.xrange(self._key, count=1)
        return bool(oldest) and newer(_text(oldest[0][0]), after)

    async def listen(self) -> AsyncGenerator[tuple[str, Change], None]:
        """Ver ``ChangeFeedPort.listen``."""
        last: str | None = None
        wait = RETRY_FIRST_SECONDS
        while True:
            try:
                if last is None:
                    last = await self.latest() or FIRST_EVENT_ID
                response = await self._listener.xread(
                    {self._key: last}, count=READ_COUNT, block=self._block_ms
                )
            except (RedisError, OSError) as error:
                logger.warning(
                    "No se pudo leer el flujo de avisos; se reintenta",
                    extra={"error": type(error).__name__, "retry_seconds": wait},
                )
                await self._sleep(wait)
                wait = min(wait * 2, RETRY_MAX_SECONDS)
                continue
            wait = RETRY_FIRST_SECONDS
            for _stream, rows in response or []:
                if rows:
                    # También si el último venía mal: no se vuelve a leer.
                    last = _text(rows[-1][0])
                for event_id, change in _entries(rows):
                    yield event_id, change
