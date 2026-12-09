"""Puerto de las carpetas de casos (F3).

``CaseStore`` guarda las carpetas y con quién se comparten, con la
bitácora en la misma transacción. Lee con el contexto de la persona: la
seguridad por filas deja ver las propias, las compartidas con ella y, al
superusuario, todas. Los cambios solo tocan las de ``user_id``.

No hace: no decide quién puede qué (``ManageCases``).
"""

from collections.abc import Sequence
from typing import Protocol

from app.application.audit import AuditEntry
from app.domain.cases import Case, CaseDraft, Person


class CaseStore(Protocol):
    """Dónde viven las carpetas."""

    async def find(self, user_id: int, mine: bool) -> list[Case]:
        """Las carpetas que ve la persona (sin las borradas), la más nueva primero."""
        ...

    async def get(self, case_id: int) -> Case | None:
        """Una carpeta, si la persona la ve y no está borrada."""
        ...

    async def add(self, user_id: int, draft: CaseDraft, audit: AuditEntry) -> Case:
        """Crea una carpeta de ``user_id``."""
        ...

    async def update(
        self, case_id: int, user_id: int, draft: CaseDraft, audit: AuditEntry
    ) -> Case | None:
        """Cambia una carpeta de ``user_id`` (``None`` si no es suya)."""
        ...

    async def delete(self, case_id: int, user_id: int, audit: AuditEntry) -> bool:
        """Borra una carpeta de ``user_id``: deja de compartirse y sus audios quedan sueltos."""
        ...

    async def set_shares(
        self, case_id: int, user_id: int, share_with: Sequence[int], audit: AuditEntry
    ) -> Case | None:
        """Deja la carpeta compartida exactamente con ``share_with``."""
        ...

    async def people(self) -> list[Person]:
        """Las personas activas del módulo (solo id y nombre)."""
        ...

    async def active_ids(self, user_ids: Sequence[int]) -> set[int]:
        """Cuáles de estas personas existen y están activas."""
        ...
