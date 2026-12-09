"""Avisos de cambio para que la pantalla se actualice sola (ADR-0007).

Benji, 04/12/2026: una búsqueda automática corrió a las 12:50 en el
servidor y la pantalla no la mostró hasta recargar. Desde entonces, cada vez
que algo cambia en el servidor (termina una consulta, corre una automática,
se guarda una carpeta) se deja un **aviso de cambio**: qué tipo de cosa
cambió, su id y de quién es. La pantalla, al recibirlo, vuelve a pedir lo
que muestra de ese tipo; el aviso no trae los datos.

Aquí viven las reglas que no dependen de Redis ni de HTTP:

- los tipos de cambio y la forma del aviso;
- **quién puede recibirlo**: el dueño, y los superusuarios (que ven todo);
- el id de cada aviso en el flujo (``<milisegundos>-<secuencia>``, el formato
  de los streams de Redis) y cómo se comparan.

Un aviso **nunca** lleva el número consultado, ubicaciones, nombres ni
correos: solo ids (CLAUDE.md §8).

No hace: no guarda ni reparte avisos (``adapters/cache/redis_changes.py`` y
``application/use_cases/changes.py``).
"""

import re
from dataclasses import dataclass
from enum import StrEnum

from app.domain.access import AuthUser

# El formato de id de un stream de Redis: milisegundos y secuencia.
_EVENT_ID = re.compile(r"^(\d{1,20})-(\d{1,20})$")
# El id «antes de todo»: un flujo vacío o una pantalla que aún no vio nada.
FIRST_EVENT_ID = "0-0"


class ChangeKind(StrEnum):
    """Qué tipo de cosa cambió (es la llave que usa la pantalla)."""

    LOOKUP = "lookup"
    AUTOMATIC = "automatic"
    CASE = "case"


@dataclass(frozen=True, slots=True)
class Change:
    """Un aviso de cambio.

    Attributes:
        kind: Qué tipo de cosa cambió.
        entity_id: Su id (de la bitácora, de la búsqueda automática o de la
            carpeta).
        owner_id: Id de la persona dueña; decide quién recibe el aviso y
            nunca sale del servidor.
        automatic: Si la consulta la hizo una búsqueda automática (solo
            para ``lookup``).
        located: Si la consulta trajo ubicación (solo para ``lookup``; el
            globito del historial cuenta solo esas).
    """

    kind: ChangeKind
    entity_id: int
    owner_id: int
    automatic: bool = False
    located: bool = False

    def visible_to(self, user: AuthUser) -> bool:
        """Si la persona puede recibir este aviso.

        Es la misma regla de la seguridad por filas de la base: cada quien ve
        lo suyo y el superusuario, todo.
        """
        return user.is_superuser or user.user_id == self.owner_id

    def public(self, user: AuthUser) -> dict[str, object]:
        """Lo que se manda a la pantalla de ``user``: ids y banderas, nada más.

        Args:
            user: Quién lo recibe (para decirle si es suyo).

        Returns:
            ``{"type", "id", "mine", "automatic", "located"}``.
        """
        return {
            "type": self.kind.value,
            "id": self.entity_id,
            "mine": user.user_id == self.owner_id,
            "automatic": self.automatic,
            "located": self.located,
        }


def parse_event_id(text: str | None) -> tuple[int, int] | None:
    """Convierte un id del flujo en algo que se puede comparar.

    Args:
        text: El id (``"1733338200000-0"``), o ``None``.

    Returns:
        ``(milisegundos, secuencia)``, o ``None`` si no tiene ese formato.
    """
    if text is None:
        return None
    match = _EVENT_ID.match(text.strip())
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2))


def newer(event_id: str, than: str) -> bool:
    """Si ``event_id`` va después de ``than`` en el flujo (ids válidos)."""
    left, right = parse_event_id(event_id), parse_event_id(than)
    if left is None or right is None:
        msg = "Id de aviso con formato inválido."
        raise ValueError(msg)
    return left > right
