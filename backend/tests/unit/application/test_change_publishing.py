"""Quién deja avisos de cambio y con qué (ADR-0007).

Benji, 04/12/2026: una automática corrió en el servidor y la pantalla no la
mostró hasta recargar. Cada consulta guardada (a mano o automática, también
cancelada), cada corrida del reloj y cada cambio a una automática o a una
carpeta deja un aviso con **solo ids**.
"""

import asyncio
from datetime import date, datetime

import pytest

from app.application.clock import MEXICO_CITY
from app.application.ports.lookup_source import LookupSourcePort
from app.application.use_cases.automatic_clock import RunAutomaticLookups
from app.application.use_cases.automatic_lookups import (
    AutomaticLookupForm,
    ManageAutomaticLookups,
)
from app.application.use_cases.cases import CaseForm, ManageCases
from app.application.use_cases.lookup import LookupRequest, RunLookup
from app.domain.access import AuthUser, Role
from app.domain.automatic_lookups import ScheduledLookup
from app.domain.changes import Change, ChangeKind
from app.domain.lookup import LookupSource, SourceRecord
from app.domain.schedule import RunSchedule
from tests.unit.fake_automatic import FakeAutomaticStore, FakeRuns, FakeScope
from tests.unit.fake_cases import FakeCaseStore
from tests.unit.fake_changes import FakeChanges
from tests.unit.fake_lookup import FakeClock, FakeLimiter, FakeLog, FakeSource, ScriptedSource

pytestmark = pytest.mark.anyio

ANA = AuthUser(5, "ana", "Ana", Role.USER)
IP = "198.51.100.7"
# El número demo de la presentación (simulado, nunca una consulta real).
DEMO = "5550006666"
POINT = SourceRecord(lat="19.4326", lng="-99.1332")
NOW = datetime(2026, 12, 1, 8, 0, tzinfo=MEXICO_CITY)
SCHEDULED = ScheduledLookup(
    lookup_id=7,
    user_id=ANA.user_id,
    query=DEMO,
    source=LookupSource.A,
    note="Demo",
    schedule=RunSchedule((420, 900, 1380)),
    ends_on=date(2026, 12, 7),
    notify_email=False,
    active_since=datetime(2026, 12, 1, 6, 0, tzinfo=MEXICO_CITY),
)


def _run_lookup(changes: FakeChanges, source: LookupSourcePort | None = None) -> RunLookup:
    return RunLookup(
        source or FakeSource({DEMO: POINT}),
        FakeLog(),
        FakeLimiter(),
        FakeClock(),
        changes,
    )


async def test_una_consulta_a_mano_deja_su_aviso_sin_el_numero() -> None:
    changes = FakeChanges()

    outcome = await _run_lookup(changes).run(ANA, LookupRequest(LookupSource.A, DEMO))

    assert changes.published == [
        Change(ChangeKind.LOOKUP, outcome.lookup_id, ANA.user_id, located=True)
    ]
    assert DEMO not in repr(changes.published)


async def test_una_consulta_de_automatica_lo_dice_en_su_aviso() -> None:
    changes = FakeChanges()
    request = LookupRequest(LookupSource.A, DEMO, automatic_lookup_id=SCHEDULED.lookup_id)

    await _run_lookup(changes).run(ANA, request)

    [change] = changes.published
    assert change.automatic is True


async def test_una_consulta_cancelada_tambien_deja_aviso() -> None:
    changes = FakeChanges()
    source = ScriptedSource({LookupSource.A: "wait"})
    run = _run_lookup(changes, source)

    task = asyncio.create_task(run.run(ANA, LookupRequest(LookupSource.A, DEMO)))
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert [change.kind for change in changes.published] == [ChangeKind.LOOKUP]


async def test_el_reloj_avisa_al_empezar_y_al_terminar_cada_corrida() -> None:
    changes = FakeChanges()
    runs = FakeRuns(scheduled=[SCHEDULED], owners={ANA.user_id: (ANA, None)})
    clock = RunAutomaticLookups(
        runs,
        _run_lookup(changes),
        FakeScope(),
        lambda: datetime(2026, 12, 1, 15, 2, tzinfo=MEXICO_CITY),
        changes=changes,
    )

    await asyncio.gather(*await clock.tick())

    automatic = Change(ChangeKind.AUTOMATIC, SCHEDULED.lookup_id, ANA.user_id)
    lookup = Change(ChangeKind.LOOKUP, 1, ANA.user_id, automatic=True, located=True)
    # «En curso», la consulta guardada y la corrida terminada.
    assert changes.published == [automatic, lookup, automatic]


async def test_el_reloj_avisa_la_corrida_omitida() -> None:
    changes = FakeChanges()
    runs = FakeRuns(scheduled=[SCHEDULED], owners={ANA.user_id: (ANA, None)})
    clock = RunAutomaticLookups(
        runs,
        _run_lookup(changes),
        FakeScope(),
        lambda: datetime(2026, 12, 1, 16, 0, tzinfo=MEXICO_CITY),
        changes=changes,
    )

    assert await clock.tick() == []

    assert changes.published == [Change(ChangeKind.AUTOMATIC, SCHEDULED.lookup_id, ANA.user_id)]


async def test_crear_cambiar_y_borrar_una_automatica_avisan() -> None:
    changes = FakeChanges()
    manage = ManageAutomaticLookups(FakeAutomaticStore(NOW), lambda: NOW, changes)
    form = AutomaticLookupForm(
        query=DEMO,
        source=LookupSource.A,
        note="Demo",
        times=(900,),
        days=(),
        ends_on=date(2026, 12, 7),
        notify_email=False,
        is_active=True,
    )

    view = await manage.create(ANA, IP, form)
    lookup_id = view.stored.lookup_id
    await manage.update(ANA, IP, lookup_id, form)
    await manage.delete(ANA, IP, lookup_id)

    assert changes.published == [Change(ChangeKind.AUTOMATIC, lookup_id, ANA.user_id)] * 3


async def test_cada_cambio_a_una_carpeta_avisa_con_su_id() -> None:
    changes = FakeChanges()
    automatic = FakeAutomaticStore(NOW)
    cases = ManageCases(
        FakeCaseStore(), ManageAutomaticLookups(automatic, lambda: NOW, changes), changes
    )

    case_id = (await cases.create(ANA, IP, CaseForm("Demo", ""))).summary.case_id
    await cases.update(ANA, IP, case_id, CaseForm("Demo 2", ""))
    await cases.add_number(ANA, IP, case_id, DEMO)
    _, follow = await cases.follow(
        ANA,
        IP,
        case_id,
        AutomaticLookupForm(
            DEMO, LookupSource.A, "", (540, 600, 660), (), date(2026, 12, 7), False, True
        ),
    )
    await cases.rename_number(ANA, IP, case_id, DEMO, "Demo — Galaxy S23")
    await cases.remove_number(ANA, IP, case_id, DEMO)
    await cases.delete(ANA, IP, case_id)

    case = Change(ChangeKind.CASE, case_id, ANA.user_id)
    automatic_change = Change(ChangeKind.AUTOMATIC, follow.stored.lookup_id, ANA.user_id)
    assert changes.published == [case, case, case, automatic_change, case, case, case, case]
