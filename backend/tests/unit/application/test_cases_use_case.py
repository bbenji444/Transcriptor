"""Casos de uso de las carpetas (F3): crear, cambiar, compartir y borrar; solo la dueña cambia."""

import pytest

from app.application.use_cases.cases import (
    ACTION_CREATED,
    ACTION_DELETED,
    ACTION_SHARED,
    ACTION_UPDATED,
    ManageCases,
)
from app.domain.access import AuthUser, Role
from app.domain.cases import CaseStatus, Person
from app.domain.changes import ChangeKind
from app.domain.errors import CaseForbiddenError, CaseNotFoundError, CaseValidationError
from tests.unit.fake_audios import FakeCases
from tests.unit.fake_changes import FakeChanges

pytestmark = pytest.mark.anyio

JEFA = AuthUser(1, "jefa", "Jefa", Role.SUPERUSER)
ANA = AuthUser(2, "ana", "Ana", Role.USER)
PEPE = AuthUser(3, "pepe", "Pepe", Role.USER)
IP = "198.51.100.7"
PEOPLE = [Person(1, "Jefa"), Person(2, "Ana"), Person(3, "Pepe")]


class World:
    def __init__(self) -> None:
        self.store = FakeCases(PEOPLE, superusers=[JEFA.user_id])
        self.changes = FakeChanges()
        self.manage = ManageCases(self.store, self.changes)

    def as_(self, user: AuthUser) -> ManageCases:
        self.store.viewer = user.user_id
        return self.manage


async def test_crear_y_cambiar_una_carpeta() -> None:
    world = World()
    case = await world.as_(ANA).create(ANA, "  Robo   a casa ", "Notas", IP)

    changed = await world.manage.update(ANA, case.id, "Robo", "", CaseStatus.CLOSED, ip=IP)

    assert (case.name, case.status, case.user_id) == ("Robo a casa", CaseStatus.OPEN, ANA.user_id)
    assert (changed.name, changed.status) == ("Robo", CaseStatus.CLOSED)
    assert [entry.action for _, entry in world.store.audits] == [ACTION_CREATED, ACTION_UPDATED]
    assert world.store.audits[1][1].payload == {
        "before": {"name": "Robo a casa", "status": "open"},
        "after": {"name": "Robo", "status": "closed"},
    }
    assert [(c.kind, c.entity_id) for c in world.changes.published] == [
        (ChangeKind.CASE, case.id),
        (ChangeKind.CASE, case.id),
    ]


async def test_nombre_invalido() -> None:
    with pytest.raises(CaseValidationError):
        await World().as_(ANA).create(ANA, "   ", "", IP)


async def test_compartir_y_quien_ve_que() -> None:
    world = World()
    case = await world.as_(ANA).create(ANA, "Caso", "", IP)

    with pytest.raises(CaseNotFoundError):
        await world.as_(PEPE).get(PEPE, case.id)
    shared = await world.as_(ANA).share(ANA, case.id, [3, 2, 3], IP)
    seen = await world.as_(PEPE).get(PEPE, case.id)

    assert [p.display_name for p in shared.shared_with] == ["Pepe"]
    assert seen.id == case.id
    assert [c.id for c in await world.as_(PEPE).find(PEPE)] == [case.id]
    assert await world.as_(PEPE).find(PEPE, mine=True) == []
    assert world.store.audits[-1][1].action == ACTION_SHARED
    assert world.store.audits[-1][1].payload == {"name": "Caso", "before": [], "after": [3]}
    # Pepe la ve pero no la cambia; la jefa la ve y tampoco.
    with pytest.raises(CaseForbiddenError):
        await world.as_(PEPE).update(PEPE, case.id, "Mía", "", CaseStatus.OPEN, ip=IP)
    with pytest.raises(CaseForbiddenError):
        await world.as_(JEFA).share(JEFA, case.id, [], IP)


async def test_no_comparte_con_quien_no_existe() -> None:
    world = World()
    case = await world.as_(ANA).create(ANA, "Caso", "", IP)

    with pytest.raises(CaseValidationError, match="no existe"):
        await world.manage.share(ANA, case.id, [99], IP)


async def test_borrar_una_carpeta() -> None:
    world = World()
    case = await world.as_(ANA).create(ANA, "Caso", "", IP)

    with pytest.raises(CaseForbiddenError):
        await world.as_(JEFA).delete(JEFA, case.id, IP)
    await world.as_(ANA).delete(ANA, case.id, IP)

    assert await world.manage.find(ANA) == []
    assert world.store.audits[-1][1].action == ACTION_DELETED
    assert world.changes.published[-1].stage == "deleted"
    with pytest.raises(CaseNotFoundError):
        await world.manage.delete(ANA, case.id, IP)


async def test_con_quien_se_puede_compartir_sin_una_misma() -> None:
    people = await World().manage.people(ANA)
    assert [p.id for p in people] == [1, 3]
