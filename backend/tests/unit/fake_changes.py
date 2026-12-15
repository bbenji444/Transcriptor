"""Avisos de cambio en memoria para las pruebas (ADR-0007 del localizador).

- ``FakeChanges``: el publicador; guarda lo que se publicó.
- ``FakeFeed``: un flujo con ids ``"<n>-0"`` que se puede escribir desde la
  prueba (``add``) y que ``listen`` entrega conforme llega.
"""

import asyncio
from collections.abc import AsyncGenerator

from app.domain.changes import Change, newer


class FakeChanges:
    """``ChangePublisherPort`` que solo anota."""

    def __init__(self) -> None:
        self.published: list[Change] = []

    async def publish(self, change: Change) -> None:
        self.published.append(change)


class FakeFeed:
    """``ChangeFeedPort`` en memoria.

    Args:
        trimmed_before: Si se pide ``since`` con un id anterior a este, se
            responde ``None`` (como si Redis ya hubiera borrado esos avisos).
    """

    def __init__(self, trimmed_before: str | None = None) -> None:
        self.entries: list[tuple[str, Change]] = []
        self._trimmed_before = trimmed_before
        self._arrivals: asyncio.Queue[tuple[str, Change]] = asyncio.Queue()
        self.fail_listen = 0

    def add(self, change: Change) -> str:
        event_id = f"{len(self.entries) + 1}-0"
        self.entries.append((event_id, change))
        self._arrivals.put_nowait((event_id, change))
        return event_id

    async def latest(self) -> str | None:
        return self.entries[-1][0] if self.entries else None

    async def since(self, after: str, limit: int) -> list[tuple[str, Change]] | None:
        if self._trimmed_before is not None and newer(self._trimmed_before, after):
            return None
        found = [entry for entry in self.entries if newer(entry[0], after)]
        return None if len(found) > limit else found

    async def listen(self) -> AsyncGenerator[tuple[str, Change], None]:
        if self.fail_listen > 0:
            self.fail_listen -= 1
            msg = "falla de prueba"
            raise RuntimeError(msg)
        while True:
            yield await self._arrivals.get()
