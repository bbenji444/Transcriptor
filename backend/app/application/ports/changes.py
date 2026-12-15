"""Puertos de los avisos de cambio (ADR-0007 del localizador).

- ``ChangePublisherPort``: deja un aviso cuando algo cambia (lo usan la
  subida de audios, el trabajador, las carpetas y el diccionario).
- ``ChangeFeedPort``: lee el flujo de avisos de **todos** los procesos: el
  último id, lo que pasó después de un id (para ponerse al día al
  reconectar) y los que van llegando.

Hoy los dos los resuelve un stream de Redis
(``adapters/cache/redis_changes.py``).

No hace: no decide quién recibe cada aviso (``Change.visible_to``) ni
conoce HTTP.
"""

from collections.abc import AsyncGenerator
from typing import Protocol

from app.domain.changes import Change


class ChangePublisherPort(Protocol):
    """Quien deja los avisos de cambio."""

    async def publish(self, change: Change) -> None:
        """Deja un aviso.

        Nunca lanza: si no se puede dejar, se anota en el log y la
        operación que cambió algo sigue como si nada (la pantalla se
        actualiza igual con su revisión periódica).

        Args:
            change: Qué cambió.
        """
        ...


class ChangeFeedPort(Protocol):
    """El flujo de avisos, compartido por todos los procesos."""

    async def latest(self) -> str | None:
        """El id del último aviso, o ``None`` si el flujo está vacío."""
        ...

    async def since(self, after: str, limit: int) -> list[tuple[str, Change]] | None:
        """Los avisos posteriores a ``after``, del más viejo al más nuevo.

        Args:
            after: El último id que vio la pantalla.
            limit: Cuántos como máximo.

        Returns:
            Los avisos, o ``None`` si ya no se puede saber todo lo que pasó
            (se borraron avisos viejos o hay más de ``limit``): la pantalla
            debe volver a pedir todo.
        """
        ...

    def listen(self) -> AsyncGenerator[tuple[str, Change], None]:
        """Los avisos que van llegando, para siempre (hasta que lo cancelen).

        Si el flujo se cae, reintenta solo y sigue desde el último que vio.
        """
        ...
