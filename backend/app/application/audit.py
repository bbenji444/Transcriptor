"""Bitácora de auditoría: quién hizo qué (especificación §16, CLAUDE.md §8).

Los casos de uso deciden **qué** se registra y con qué datos; el repositorio
lo guarda en la misma transacción que el cambio, para que nunca quede un
cambio sin su registro ni un registro sin su cambio.

No hace: no escribe en la base (eso lo hacen los repositorios).
"""

from collections.abc import Mapping
from dataclasses import dataclass

# Las acciones de acceso (``user.created``, ``key.revoked``...) las definen sus
# casos de uso. Las del monitor (conceptos, búsquedas, reportes, horarios) no
# se copiaron: este módulo no las tiene.


@dataclass(frozen=True, slots=True)
class Actor:
    """Quién hace el cambio.

    Attributes:
        user_id: Usuario (``DEV_USER`` en ``AUTH_MODE=dev``).
        ip: IP de la petición, o ``None`` si no vino por HTTP.
    """

    user_id: str
    ip: str | None = None


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """Un registro para la bitácora. El repositorio agrega la entidad y su id.

    Attributes:
        actor: Quién.
        action: Qué (``user.created``...).
        payload: Datos del cambio, por ejemplo ``{"before": ..., "after": ...}``.
    """

    actor: Actor
    action: str
    payload: Mapping[str, object]
