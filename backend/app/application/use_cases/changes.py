"""Repartir los avisos de cambio a cada pantalla conectada (ADR-0007 del localizador).

Cada proceso de la API escucha **una sola vez** el flujo de avisos
(``ChangeFeedPort.listen``) y lo reparte a las pantallas conectadas a
``GET /api/v1/events``, cada una con su fila de espera. Así, con 20
pantallas abiertas sigue habiendo una sola conexión a Redis escuchando.

Para cada pantalla (``ChangeHub.watch``):

1. si trae el último id que vio (al reconectar), primero recibe lo que se
   perdió mientras estaba desconectada; si eso ya no se puede saber, recibe
   ``resync`` (volver a pedir todo);
2. recibe ``ready`` con el id actual del flujo (desde ahí sigue);
3. luego, cada aviso que **puede ver** (``Change.visible_to``: lo suyo o,
   si es superusuario, todo), y un ``ping`` cada tanto si no pasa nada;
4. si se atora (su fila se llena), recibe ``resync`` en lugar de los avisos
   que se perdieron.

Al apagar la API (``close``) todas las pantallas terminan su flujo, para que
uvicorn pueda reiniciar sin esperar a que se desconecten solas.

También trae ``NO_CHANGES``, el publicador que no hace nada, para los casos
de uso armados sin avisos (pruebas y comandos).

El log nunca lleva números ni ubicaciones; los avisos solo traen ids.

No hace: no conoce HTTP (el formato del flujo es de ``api/v1/events.py``)
ni Redis.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum

from app.application.ports.changes import ChangeFeedPort
from app.domain.access import AuthUser
from app.domain.changes import FIRST_EVENT_ID, Change, newer, parse_event_id

logger = logging.getLogger(__name__)

# Avisos pendientes por pantalla. Una tanda grande (50 números de una lista)
# deja unos 100 avisos casi a la vez; 256 los aguanta. Más que eso es una
# pantalla atorada: se le pide volver a pedir todo (resync).
DEFAULT_QUEUE_SIZE = 256
# Cuántos avisos perdidos se mandan al reconectar. Más que eso sale más
# barato volver a pedir todo.
DEFAULT_REPLAY_LIMIT = 500
# Espera antes de volver a escuchar si la escucha falló por algo inesperado.
RESTART_SECONDS = 5.0


class NoticeKind(StrEnum):
    """Qué recibe la pantalla."""

    READY = "ready"
    CHANGE = "change"
    RESYNC = "resync"
    PING = "ping"


@dataclass(frozen=True, slots=True)
class Notice:
    """Una cosa que se le manda a la pantalla.

    Attributes:
        kind: Qué es.
        event_id: Id del flujo (en ``ready``, ``change`` y ``resync``).
        change: El aviso (solo en ``change``).
    """

    kind: NoticeKind
    event_id: str | None = None
    change: Change | None = None


class NoChanges:
    """Publicador que no hace nada (casos de uso armados sin avisos)."""

    async def publish(self, change: Change) -> None:
        """No deja ningún aviso."""
        del change


NO_CHANGES = NoChanges()


@dataclass(eq=False, slots=True)
class _Subscription:
    queue: asyncio.Queue[tuple[str, Change] | None]
    overflowed: bool = field(default=False)


class ChangeHub:
    """Reparte los avisos del flujo a las pantallas conectadas.

    Args:
        feed: El flujo de avisos de todos los procesos.
        queue_size: Avisos pendientes por pantalla antes de pedirle ``resync``.
        replay_limit: Avisos perdidos que se mandan al reconectar.
        sleep: Cómo esperar antes de volver a escuchar (las pruebas lo cambian).
    """

    def __init__(
        self,
        feed: ChangeFeedPort,
        *,
        queue_size: int = DEFAULT_QUEUE_SIZE,
        replay_limit: int = DEFAULT_REPLAY_LIMIT,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._feed = feed
        self._sleep = sleep
        self._queue_size = queue_size
        self._replay_limit = replay_limit
        self._subscriptions: set[_Subscription] = set()
        self._closed = False

    @property
    def watchers(self) -> int:
        """Cuántas pantallas están conectadas a este proceso."""
        return len(self._subscriptions)

    async def run(self) -> None:
        """Escucha el flujo y reparte cada aviso; corre hasta que lo cancelen.

        El flujo reintenta solo si Redis se cae; si aun así falla algo
        inesperado, se anota y se vuelve a escuchar tras ``RESTART_SECONDS``
        (sin esto, las pantallas dejarían de recibir avisos sin que nadie
        lo note).
        """
        while True:
            try:
                async for event_id, change in self._feed.listen():
                    self.dispatch(event_id, change)
            except Exception:
                logger.exception("Falló la escucha de avisos de cambio; se reintenta")
            await self._sleep(RESTART_SECONDS)

    def dispatch(self, event_id: str, change: Change) -> None:
        """Pone un aviso en la fila de cada pantalla conectada.

        Si una fila está llena, esa pantalla queda marcada para ``resync``.
        """
        for subscription in self._subscriptions:
            try:
                subscription.queue.put_nowait((event_id, change))
            except asyncio.QueueFull:
                subscription.overflowed = True

    def close(self) -> None:
        """Termina el flujo de todas las pantallas (al apagar la API)."""
        self._closed = True
        for subscription in self._subscriptions:
            # Una fila llena ya tiene con qué despertar; al despertar ve
            # _closed y termina.
            if not subscription.queue.full():
                subscription.queue.put_nowait(None)

    async def watch(
        self, user: AuthUser, after: str | None, heartbeat_seconds: float
    ) -> AsyncGenerator[Notice, None]:
        """Lo que recibe una pantalla, hasta que se desconecte o se cierre.

        Args:
            user: Quién está conectado (decide qué avisos ve).
            after: El último id que vio, si reconecta; ``None`` si es nueva.
            heartbeat_seconds: Cada cuánto se manda ``ping`` si no pasa nada.

        Yields:
            ``change`` y ``resync`` perdidos (si reconecta), ``ready`` y
            luego ``change``, ``resync`` o ``ping`` conforme pasan.
        """
        if self._closed:
            return
        subscription = _Subscription(asyncio.Queue(maxsize=self._queue_size))
        # Primero se escucha y luego se lee el flujo: lo que llegue en medio
        # queda en la fila y se descarta si ya se mandó (por su id).
        self._subscriptions.add(subscription)
        try:
            cursor = await self._feed.latest() or FIRST_EVENT_ID
            if after is not None:
                missed = await self._missed(after)
                if missed is None:
                    yield Notice(NoticeKind.RESYNC, cursor)
                else:
                    for event_id, change in missed:
                        if newer(event_id, cursor):
                            cursor = event_id
                        if change.visible_to(user):
                            yield Notice(NoticeKind.CHANGE, event_id, change)
            yield Notice(NoticeKind.READY, cursor)
            async for notice in self._live(subscription, user, cursor, heartbeat_seconds):
                yield notice
        finally:
            self._subscriptions.discard(subscription)

    async def _missed(self, after: str) -> list[tuple[str, Change]] | None:
        if parse_event_id(after) is None:
            return None
        return await self._feed.since(after, self._replay_limit)

    async def _live(
        self,
        subscription: _Subscription,
        user: AuthUser,
        cursor: str,
        heartbeat_seconds: float,
    ) -> AsyncIterator[Notice]:
        while not self._closed:
            try:
                item = await asyncio.wait_for(subscription.queue.get(), heartbeat_seconds)
            except TimeoutError:
                yield Notice(NoticeKind.PING)
                continue
            if item is None or self._closed:
                return
            if subscription.overflowed:
                cursor = _drain(subscription, item[0], cursor)
                logger.warning("Una pantalla se atoró con los avisos; se le pide resync")
                yield Notice(NoticeKind.RESYNC, cursor)
                continue
            event_id, change = item
            if not newer(event_id, cursor):
                continue
            cursor = event_id
            if change.visible_to(user):
                yield Notice(NoticeKind.CHANGE, event_id, change)


def _drain(subscription: _Subscription, first_id: str, cursor: str) -> str:
    """Vacía la fila de una pantalla atorada y devuelve el id más nuevo visto."""
    subscription.overflowed = False
    newest = first_id if newer(first_id, cursor) else cursor
    while not subscription.queue.empty():
        item = subscription.queue.get_nowait()
        if item is not None and newer(item[0], newest):
            newest = item[0]
    return newest
