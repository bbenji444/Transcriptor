"""Casos de uso de las carpetas: crear, cambiar, compartir y borrar (F3).

Cada persona crea sus carpetas y las comparte con quien elija del equipo.
Quien la tiene compartida ve la carpeta y sus audios, pero no la cambia;
el superusuario ve todas y tampoco cambia las ajenas (como en el
localizador, su ADR-0003). Cada cambio queda en la bitácora y deja un
aviso en vivo.

No hace: no mete audios a una carpeta (eso es cambiar el audio,
``ManageAudios.update``) ni habla HTTP.
"""

from collections.abc import Sequence

from app.application.audit import Actor, AuditEntry
from app.application.ports.cases import CaseStore
from app.application.ports.changes import ChangePublisherPort
from app.domain.access import AuthUser
from app.domain.cases import Case, CaseDraft, CaseStatus, Person, share_list
from app.domain.changes import Change, ChangeKind
from app.domain.errors import CaseForbiddenError, CaseNotFoundError, CaseValidationError

ACTION_CREATED = "case.created"
ACTION_UPDATED = "case.updated"
ACTION_SHARED = "case.shared"
ACTION_DELETED = "case.deleted"
_NOT_FOUND = "Esa carpeta no existe o no la puedes ver."
_NOT_YOURS = "Solo la dueña de la carpeta puede cambiarla, compartirla o borrarla."


class ManageCases:
    """Las carpetas de cada persona.

    Args:
        store: Las carpetas en la base.
        changes: Dónde se dejan los avisos en vivo.
    """

    def __init__(self, store: CaseStore, changes: ChangePublisherPort) -> None:
        self._store = store
        self._changes = changes

    async def find(self, user: AuthUser, *, mine: bool = False) -> list[Case]:
        """Las carpetas que ve la persona (propias, compartidas y, si es superusuario, todas).

        Args:
            user: Quién pide.
            mine: Solo las propias.

        Returns:
            La que cambió más reciente primero.
        """
        return await self._store.find(user.user_id, mine)

    async def get(self, user: AuthUser, case_id: int) -> Case:
        """Una carpeta.

        Raises:
            CaseNotFoundError: Si no existe o no la ve.
        """
        del user  # Lo decide la seguridad por filas, con el contexto de la petición.
        found = await self._store.get(case_id)
        if found is None:
            raise CaseNotFoundError(_NOT_FOUND)
        return found

    async def create(self, user: AuthUser, name: str, notes: str, ip: str | None) -> Case:
        """Crea una carpeta abierta.

        Raises:
            CaseValidationError: Si el nombre o las notas no sirven.
        """
        draft = CaseDraft.validated(name, notes, CaseStatus.OPEN)
        audit = AuditEntry(Actor(user.username, ip), ACTION_CREATED, {"name": draft.name})
        case = await self._store.add(user.user_id, draft, audit)
        await self._publish(case)
        return case

    async def update(  # noqa: PLR0913 - los campos de la carpeta
        self,
        user: AuthUser,
        case_id: int,
        name: str,
        notes: str,
        status: CaseStatus,
        *,
        ip: str | None,
    ) -> Case:
        """Cambia nombre, notas o estado de una carpeta propia.

        Raises:
            CaseNotFoundError: Si no existe o no la ve.
            CaseForbiddenError: Si no es suya.
            CaseValidationError: Si el nombre o las notas no sirven.
        """
        current = await self._own(user, case_id)
        draft = CaseDraft.validated(name, notes, status)
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_UPDATED,
            {
                "before": {"name": current.name, "status": str(current.status)},
                "after": {"name": draft.name, "status": str(draft.status)},
            },
        )
        case = await self._store.update(case_id, user.user_id, draft, audit)
        if case is None:
            raise CaseNotFoundError(_NOT_FOUND)
        await self._publish(case)
        return case

    async def share(
        self, user: AuthUser, case_id: int, user_ids: Sequence[int], ip: str | None
    ) -> Case:
        """Deja la carpeta compartida exactamente con esas personas.

        Raises:
            CaseNotFoundError: Si no existe o no la ve.
            CaseForbiddenError: Si no es suya.
            CaseValidationError: Si alguna persona no existe o son demasiadas.
        """
        current = await self._own(user, case_id)
        wanted = share_list(user.user_id, user_ids)
        unknown = set(wanted) - await self._store.active_ids(wanted)
        if unknown:
            msg = "Alguna de esas personas no existe o ya no tiene acceso."
            raise CaseValidationError(msg, {"problemas": [{"campo": "shares", "mensaje": msg}]})
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_SHARED,
            {
                "name": current.name,
                "before": [p.id for p in current.shared_with],
                "after": list(wanted),
            },
        )
        case = await self._store.set_shares(case_id, user.user_id, wanted, audit)
        if case is None:
            raise CaseNotFoundError(_NOT_FOUND)
        await self._publish(case)
        return case

    async def delete(self, user: AuthUser, case_id: int, ip: str | None) -> None:
        """Borra una carpeta propia; sus audios se quedan, sueltos.

        Raises:
            CaseNotFoundError: Si no existe o no la ve.
            CaseForbiddenError: Si no es suya.
        """
        current = await self._own(user, case_id)
        audit = AuditEntry(Actor(user.username, ip), ACTION_DELETED, {"name": current.name})
        if not await self._store.delete(case_id, user.user_id, audit):
            raise CaseNotFoundError(_NOT_FOUND)
        await self._changes.publish(Change(ChangeKind.CASE, case_id, user.user_id, "deleted"))

    async def people(self, user: AuthUser) -> list[Person]:
        """Con quién se puede compartir: las demás personas activas."""
        return [p for p in await self._store.people() if p.id != user.user_id]

    async def _own(self, user: AuthUser, case_id: int) -> Case:
        found = await self._store.get(case_id)
        if found is None:
            raise CaseNotFoundError(_NOT_FOUND)
        if found.user_id != user.user_id:
            raise CaseForbiddenError(_NOT_YOURS)
        return found

    async def _publish(self, case: Case) -> None:
        await self._changes.publish(Change(ChangeKind.CASE, case.id, case.user_id))
