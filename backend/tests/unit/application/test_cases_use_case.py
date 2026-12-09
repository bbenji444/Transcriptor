"""``ManageCases``: propias, ajenas solo para leer, números, trayecto y seguimiento."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from app.application.audit import AuditEntry
from app.application.clock import MEXICO_CITY
from app.application.ports.cases import CaseNumber
from app.application.use_cases.automatic_lookups import AutomaticLookupForm, ManageAutomaticLookups
from app.application.use_cases.cases import (
    ACTION_CLOSED,
    ACTION_CREATED,
    ACTION_DELETED,
    ACTION_FOLLOW_STARTED,
    ACTION_NUMBER_ADDED,
    ACTION_NUMBER_REMOVED,
    ACTION_NUMBER_RENAMED,
    ACTION_REOPENED,
    ACTION_UPDATED,
    CaseForm,
    ManageCases,
    follow_note,
)
from app.domain.access import AuthUser, Role
from app.domain.automatic_plan import IntervalRequest, ScheduleMode
from app.domain.cases import (
    MAX_LABEL_CHARS,
    MAX_TRACK_POINTS,
    CaseStatus,
    CaseView,
    TrackPeriod,
    TrackPoint,
)
from app.domain.errors import (
    CaseClosedError,
    CaseForbiddenError,
    CaseNotFoundError,
    CaseValidationError,
    ScheduleValidationError,
)
from app.domain.lookup import LookupSource, LookupStatus
from tests.unit.fake_automatic import FakeAutomaticStore
from tests.unit.fake_cases import NOW, FakeCaseStore

pytestmark = pytest.mark.anyio

ANA = AuthUser(7, "ana", "Ana", Role.USER)
IP = "198.51.100.7"
LOCAL_NOW = datetime(2026, 12, 1, 8, 0, tzinfo=MEXICO_CITY)
NUMBER = "5550000001"


@pytest.fixture
def store() -> FakeCaseStore:
    return FakeCaseStore()


@pytest.fixture
def automatic() -> FakeAutomaticStore:
    return FakeAutomaticStore(LOCAL_NOW)


@pytest.fixture
def cases(store: FakeCaseStore, automatic: FakeAutomaticStore) -> ManageCases:
    return ManageCases(store, ManageAutomaticLookups(automatic, lambda: automatic.now))


async def _new(cases: ManageCases, name: str = "Robo en Centro") -> int:
    return (await cases.create(ANA, IP, CaseForm(name, "Notas"))).summary.case_id


async def test_crear_ver_y_listar_una_carpeta(cases: ManageCases, store: FakeCaseStore) -> None:
    detail = await cases.create(
        ANA, IP, CaseForm("  Robo   en Centro ", "Notas", CaseStatus.CLOSED)
    )

    assert detail.summary.draft.name == "Robo en Centro"
    # Una carpeta nueva siempre empieza abierta, aunque pidan otra cosa.
    assert detail.summary.status is CaseStatus.OPEN
    assert [item.case_id for item in await cases.visible()] == [detail.summary.case_id]
    assert store.audits[-1].action == ACTION_CREATED
    assert store.audits[-1].payload == {"nombre": "Robo en Centro", "estado": "open"}


async def test_cerrar_reabrir_y_cambiar_quedan_en_la_bitacora(
    cases: ManageCases, store: FakeCaseStore
) -> None:
    case_id = await _new(cases)

    await cases.update(ANA, IP, case_id, CaseForm("Robo", "", CaseStatus.CLOSED))
    await cases.update(ANA, IP, case_id, CaseForm("Robo", "", CaseStatus.OPEN))
    renamed = await cases.update(ANA, IP, case_id, CaseForm("Robo 2", "", CaseStatus.OPEN))

    assert [audit.action for audit in store.audits[1:]] == [
        ACTION_CLOSED,
        ACTION_REOPENED,
        ACTION_UPDATED,
    ]
    assert renamed.summary.draft.name == "Robo 2"


async def test_la_carpeta_de_otro_se_ve_pero_no_se_cambia(
    cases: ManageCases, store: FakeCaseStore
) -> None:
    foreign = store.seed_foreign()

    seen = await cases.get(foreign)
    with pytest.raises(CaseForbiddenError):
        await cases.update(ANA, IP, foreign, CaseForm("Mía", ""))
    with pytest.raises(CaseForbiddenError):
        await cases.add_number(ANA, IP, foreign, NUMBER)
    with pytest.raises(CaseForbiddenError):
        await cases.delete(ANA, IP, foreign)

    assert seen.summary.own is False
    assert store.audits == []


async def test_una_carpeta_que_no_existe_es_404(cases: ManageCases) -> None:
    with pytest.raises(CaseNotFoundError):
        await cases.get(99)
    with pytest.raises(CaseNotFoundError):
        await cases.update(ANA, IP, 99, CaseForm("x", ""))


async def test_agregar_y_quitar_numeros_solo_con_numero_y_etiqueta(
    cases: ManageCases, store: FakeCaseStore
) -> None:
    # Benji, 04/12/2026: ya no se eligen consultas del historial; la carpeta
    # carga sola todas las del número.
    case_id = await _new(cases)

    added = await cases.add_number(ANA, IP, case_id, "55 5000-0001", label="Sospechoso")
    again = await cases.add_number(ANA, IP, case_id, NUMBER)
    removed = await cases.remove_number(ANA, IP, case_id, NUMBER)

    assert added.summary.numbers == (NUMBER,)
    assert added.numbers[0].label == "Sospechoso"
    # Volver a agregarlo no borra su etiqueta.
    assert again.numbers[0].label == "Sospechoso"
    assert removed.summary.numbers == ()
    added_audit = store.audits[1]
    assert added_audit.action == ACTION_NUMBER_ADDED
    # Nunca el número completo en la bitácora, y ya sin consultas ligadas.
    assert added_audit.payload == {"numero": "55 •••• 0001"}
    assert store.audits[-1].action == ACTION_NUMBER_REMOVED
    with pytest.raises(CaseNotFoundError):
        await cases.remove_number(ANA, IP, case_id, NUMBER)


async def test_un_numero_dice_cuantas_geos_tiene_y_la_primera_y_la_ultima(
    cases: ManageCases, store: FakeCaseStore
) -> None:
    case_id = await _new(cases)
    store.points[NUMBER] = [
        _point(1, 0, lat=19.40),
        _point(2, 10, lat=None),
        _point(3, 30, lat=19.44),
    ]

    detail = await cases.add_number(ANA, IP, case_id, NUMBER)

    (number,) = detail.numbers
    # Las geos son las consultas con coordenadas (la 2 no cuenta).
    assert (number.geos, number.first_at, number.last_at) == (
        2,
        NOW,
        NOW + timedelta(minutes=30),
    )


async def test_una_carpeta_cerrada_no_cambia_sus_numeros(cases: ManageCases) -> None:
    case_id = await _new(cases)
    await cases.update(ANA, IP, case_id, CaseForm("Robo", "", CaseStatus.CLOSED))

    with pytest.raises(CaseClosedError):
        await cases.add_number(ANA, IP, case_id, NUMBER)


async def test_un_numero_invalido_no_llega_a_la_base(
    cases: ManageCases, store: FakeCaseStore
) -> None:
    case_id = await _new(cases)

    with pytest.raises(CaseValidationError):
        await cases.add_number(ANA, IP, case_id, "123")

    assert store.items[case_id].numbers == {}


async def test_borrar_la_deja_fuera_de_la_lista(cases: ManageCases, store: FakeCaseStore) -> None:
    case_id = await _new(cases)

    await cases.delete(ANA, IP, case_id)

    assert await cases.visible() == []
    assert store.audits[-1].action == ACTION_DELETED


def _point(lookup_id: int, minutes: int, *, lat: float | None) -> TrackPoint:
    return TrackPoint(
        lookup_id=lookup_id,
        at=NOW + timedelta(minutes=minutes),
        source=LookupSource.A,
        status=LookupStatus.FOUND,
        lat=lat,
        lng=-99.1332 if lat is not None else None,
        radius_m=None,
        cell_id=None,
        automatic=False,
    )


async def test_el_trayecto_trae_todas_las_consultas_del_numero(
    cases: ManageCases, store: FakeCaseStore
) -> None:
    # Benji, 04/12/2026: «el propio sistema va a cargar todas las
    # geolocalizaciones que tengamos de ese número».
    case_id = await _new(cases)
    await cases.add_number(ANA, IP, case_id, NUMBER)
    store.points[NUMBER] = [
        _point(1, 0, lat=19.40),
        _point(2, 10, lat=19.43),
        _point(3, 20, lat=None),
        _point(4, 30, lat=19.44),
    ]

    everything = await cases.track(case_id, "+52 55 5000 0001")

    assert [point.lookup_id for point in everything.points] == [1, 2, 3, 4]
    assert everything.summary.points == 4
    assert everything.summary.located == 3
    assert everything.period == TrackPeriod()
    assert everything.truncated is False
    assert store.last_window == (None, None)
    with pytest.raises(CaseNotFoundError):
        await cases.track(case_id, "5550000004")


async def test_el_periodo_son_dias_de_la_ciudad_de_mexico_completos(
    cases: ManageCases, store: FakeCaseStore
) -> None:
    case_id = await _new(cases)
    await cases.add_number(ANA, IP, case_id, NUMBER)
    # NOW es el 01/12/2026 10:00 en la Ciudad de México (16:00 UTC).
    store.points[NUMBER] = [
        _point(1, -24 * 60, lat=19.40),  # 30/11 10:00
        _point(2, 0, lat=19.41),  # 01/12 10:00
        _point(3, 14 * 60 - 1, lat=19.42),  # 01/12 23:59
        _point(4, 14 * 60, lat=19.43),  # 02/12 00:00
    ]
    day = date(2026, 12, 1)

    found = await cases.track(case_id, NUMBER, TrackPeriod(day, day))

    assert [point.lookup_id for point in found.points] == [2, 3]
    assert found.period == TrackPeriod(day, day)
    assert store.last_window == (
        datetime(2026, 12, 1, 6, 0, tzinfo=UTC),
        datetime(2026, 12, 2, 6, 0, tzinfo=UTC),
    )


async def test_con_mas_consultas_de_las_que_caben_van_las_mas_recientes(
    cases: ManageCases, store: FakeCaseStore
) -> None:
    case_id = await _new(cases)
    await cases.add_number(ANA, IP, case_id, NUMBER)
    store.points[NUMBER] = [
        _point(index, index, lat=19.43) for index in range(1, MAX_TRACK_POINTS + 2)
    ]

    found = await cases.track(case_id, NUMBER)

    assert found.truncated is True
    assert len(found.points) == MAX_TRACK_POINTS
    # La más vieja se queda fuera; van en orden de hora.
    assert found.points[0].lookup_id == 2
    assert found.points[-1].lookup_id == MAX_TRACK_POINTS + 1


# El seguimiento usa el mismo formulario que «Automáticas» (04/12/2026).
FOLLOW = AutomaticLookupForm(
    query=NUMBER,
    source=LookupSource.A,
    note="",
    times=(540, 600, 660),
    days=(),
    ends_on=date(2026, 12, 7),
    notify_email=False,
    is_active=True,
)
# Ocho horas fijas, una cada hora desde las 00:00: el máximo de un día.
EIGHT_TIMES = tuple(range(0, 8 * 60, 60))


def _follow(**changes: Any) -> AutomaticLookupForm:
    return replace(FOLLOW, **changes)


async def test_el_seguimiento_crea_una_busqueda_automatica_con_la_nota_del_caso(
    cases: ManageCases, store: FakeCaseStore, automatic: FakeAutomaticStore
) -> None:
    case_id = await _new(cases, "Robo en Centro")
    await cases.add_number(ANA, IP, case_id, NUMBER)

    detail, created = await cases.follow(
        ANA, IP, case_id, _follow(query="+52 55 5000 0001", is_active=False)
    )

    draft = created.stored.draft
    assert draft.note == "Caso: Robo en Centro"
    assert draft.schedule.times == (540, 600, 660)
    assert draft.query == NUMBER
    # Un seguimiento siempre empieza prendido.
    assert draft.is_active is True
    assert detail.numbers[0].follow is not None
    assert detail.numbers[0].follow.automatic_lookup_id == created.stored.lookup_id
    assert store.audits[-1].action == ACTION_FOLLOW_STARTED
    assert store.audits[-1].payload == {
        "numero": "55 •••• 0001",
        "busqueda_automatica": created.stored.lookup_id,
    }
    assert len(automatic.items) == 1


async def test_el_seguimiento_acepta_todo_lo_de_automaticas(
    cases: ManageCases, automatic: FakeAutomaticStore
) -> None:
    # Cada X minutos, días, rango de fechas, correos y una nota propia.
    case_id = await _new(cases, "Robo en Centro")
    await cases.add_number(ANA, IP, case_id, NUMBER)

    _, created = await cases.follow(
        ANA,
        IP,
        case_id,
        _follow(
            note="  Vigilar de noche ",
            times=(),
            mode=ScheduleMode.INTERVAL,
            interval=IntervalRequest(start=1200, every=120, count=3),
            days=(1, 3, 5),
            starts_on=date(2026, 12, 2),
            report_emails=("ana@example.com",),
            notify_email=True,
        ),
    )

    draft = created.stored.draft
    assert draft.note == "Vigilar de noche"
    assert draft.schedule.times == (0, 1200, 1320)
    assert draft.schedule.days == (1, 3, 5)
    assert draft.starts_on == date(2026, 12, 2)
    assert draft.report_emails == ("ana@example.com",)
    assert draft.notify_email is True


async def test_el_seguimiento_respeta_el_numero_y_ya_no_tiene_tope(
    cases: ManageCases, automatic: FakeAutomaticStore
) -> None:
    case_id = await _new(cases)

    with pytest.raises(CaseNotFoundError):
        await cases.follow(ANA, IP, case_id, _follow())
    await cases.add_number(ANA, IP, case_id, NUMBER)
    # Ya no hay tope al día ni de fecha de fin (ADR-0009): 8 + 8 en dos
    # números (el mismo no se puede seguir dos veces) y fin en marzo de 2027.
    await cases.add_number(ANA, IP, case_id, OTHER)
    await cases.follow(ANA, IP, case_id, _follow(times=EIGHT_TIMES))
    # Las horas fijas encimadas siguen sin poderse (ese modo ya no lo ofrece
    # la pantalla; para eso está «desde, hasta y cada cuánto»).
    with pytest.raises(ScheduleValidationError):
        await cases.follow(ANA, IP, case_id, _follow(query=OTHER, times=(540, 555)))
    await cases.follow(
        ANA, IP, case_id, _follow(query=OTHER, times=EIGHT_TIMES, ends_on=date(2027, 3, 1))
    )

    assert len(automatic.items) == 2


async def test_el_seguimiento_solo_en_carpeta_propia_y_abierta(
    cases: ManageCases, store: FakeCaseStore, automatic: FakeAutomaticStore
) -> None:
    foreign = store.seed_foreign()
    with pytest.raises(CaseForbiddenError):
        await cases.follow(ANA, IP, foreign, _follow())
    case_id = await _new(cases)
    await cases.add_number(ANA, IP, case_id, NUMBER)
    await cases.update(ANA, IP, case_id, CaseForm("Robo en Centro", "", CaseStatus.CLOSED))
    with pytest.raises(CaseClosedError):
        await cases.follow(ANA, IP, case_id, _follow())
    assert automatic.items == {}


async def test_no_se_sigue_dos_veces_un_numero_con_seguimiento_prendido(
    cases: ManageCases, automatic: FakeAutomaticStore
) -> None:
    # Doble clic en «Seguir»: el segundo no debe crear otra búsqueda que
    # siga consultando sin verse en la carpeta.
    case_id = await _new(cases)
    await cases.add_number(ANA, IP, case_id, NUMBER)
    await cases.follow(ANA, IP, case_id, _follow())

    with pytest.raises(CaseValidationError, match="ya tiene un seguimiento"):
        await cases.follow(ANA, IP, case_id, _follow())
    assert len(automatic.items) == 1


async def test_si_el_numero_se_quita_a_la_mitad_la_busqueda_no_queda_huerfana(
    cases: ManageCases, store: FakeCaseStore, automatic: FakeAutomaticStore
) -> None:
    case_id = await _new(cases)
    await cases.add_number(ANA, IP, case_id, NUMBER)

    async def gone(case_id: int, query: str, automatic_lookup_id: int, audit: AuditEntry) -> bool:
        del case_id, query, automatic_lookup_id, audit
        return False

    store.set_follow = gone  # type: ignore[method-assign]  # simula la carrera con «Quitar»

    with pytest.raises(CaseNotFoundError):
        await cases.follow(ANA, IP, case_id, _follow())
    assert automatic.items == {}


# --- «Editar» la etiqueta de un número (04/12/2026) --------------------------


async def test_editar_la_etiqueta_de_un_numero(cases: ManageCases, store: FakeCaseStore) -> None:
    case_id = await _new(cases)
    await cases.add_number(ANA, IP, case_id, NUMBER, label="Sospechoso 1")

    detail = await cases.rename_number(ANA, IP, case_id, "+52 55 5000 0001", "  Demo   Galaxy ")

    assert detail.numbers[0].label == "Demo Galaxy"
    assert store.audits[-1].action == ACTION_NUMBER_RENAMED
    assert store.audits[-1].payload == {"numero": "55 •••• 0001", "etiqueta": "Demo Galaxy"}
    # Vacía la quita.
    cleared = await cases.rename_number(ANA, IP, case_id, NUMBER, "")
    assert cleared.numbers[0].label == ""


async def test_editar_la_etiqueta_revisa_largo_numero_y_carpeta(
    cases: ManageCases, store: FakeCaseStore
) -> None:
    case_id = await _new(cases)
    await cases.add_number(ANA, IP, case_id, NUMBER, label="Sospechoso 1")
    audits = len(store.audits)

    with pytest.raises(CaseValidationError):
        await cases.rename_number(ANA, IP, case_id, NUMBER, "x" * (MAX_LABEL_CHARS + 1))
    with pytest.raises(CaseValidationError):
        await cases.rename_number(ANA, IP, case_id, "123", "Otro")
    with pytest.raises(CaseNotFoundError):
        await cases.rename_number(ANA, IP, case_id, OTHER, "Otro")
    with pytest.raises(CaseForbiddenError):
        await cases.rename_number(ANA, IP, store.seed_foreign(), NUMBER, "Otro")
    await cases.update(ANA, IP, case_id, CaseForm("Robo en Centro", "", CaseStatus.CLOSED))
    audits += 1
    with pytest.raises(CaseClosedError):
        await cases.rename_number(ANA, IP, case_id, NUMBER, "Otro")

    assert len(store.audits) == audits
    assert (await cases.get(case_id)).numbers[0].label == "Sospechoso 1"


def test_la_nota_del_seguimiento_se_recorta() -> None:
    assert follow_note("x" * 200) == "Caso: " + "x" * 74


# --- «Agregar número» con el historial propio (02/12/2026) -------------------

OTHER = "5550000004"


async def test_el_desplegable_sugiere_numeros_del_historial_por_su_principio(
    cases: ManageCases, store: FakeCaseStore
) -> None:
    case_id = await _new(cases)
    await cases.add_number(ANA, IP, case_id, NUMBER)
    store.history = {
        NUMBER: [_point(1, 0, lat=19.43), _point(2, 5, lat=None)],
        OTHER: [_point(3, 30, lat=19.44)],
        "5560000001": [_point(4, 40, lat=19.45)],
    }

    found = await cases.history_numbers(case_id, "+52 55 500")

    # El consultado más recientemente primero; el que ya está lo dice.
    assert [(item.query, item.in_case) for item in found] == [(OTHER, False), (NUMBER, True)]
    assert (found[1].lookups, found[1].located) == (2, 1)
    with pytest.raises(CaseValidationError):
        await cases.history_numbers(case_id, "5")
    with pytest.raises(CaseValidationError):
        await cases.history_numbers(case_id, "555 000 000 12")


async def test_el_historial_de_una_carpeta_ajena_no_se_busca(
    cases: ManageCases, store: FakeCaseStore
) -> None:
    foreign = store.seed_foreign()

    with pytest.raises(CaseForbiddenError):
        await cases.history_numbers(foreign, "55")
    with pytest.raises(CaseNotFoundError):
        await cases.history_numbers(99, "55")


async def test_el_filtro_de_ubicacion_del_desplegable(
    cases: ManageCases, store: FakeCaseStore
) -> None:
    case_id = await _new(cases)
    # NUMBER con una consulta con coordenadas y otra sin ellas; OTHER, solo sin.
    store.history = {
        NUMBER: [_point(1, 1, lat=19.43), _point(2, 2, lat=None)],
        OTHER: [_point(7, 7, lat=None)],
    }

    located = await cases.history_numbers(case_id, "5550", located=True)
    unlocated = await cases.history_numbers(case_id, "5550", located=False)

    assert [item.query for item in located] == [NUMBER]
    assert [item.query for item in unlocated] == [OTHER, NUMBER]


async def test_la_vista_arranca_vacia_y_guarda_los_prendidos(
    cases: ManageCases, store: FakeCaseStore
) -> None:
    # Benji, 05/12/2026: «si dejé prendidos el morado y el rojo, al volver
    # estén prendidos esos dos».
    case_id = await _new(cases)
    for query in (NUMBER, "5550000004", "5550006666"):
        await cases.add_number(ANA, IP, case_id, query)
    audits = len(store.audits)

    first = await cases.view(case_id)
    saved = await cases.save_view(case_id, ["5550006666", "55 5000 0001"], "5550000001")
    again = await cases.view(case_id)

    assert first == CaseView()
    assert set(saved.shown) == {"5550006666", NUMBER}
    assert saved.watching == NUMBER
    assert again == saved
    # No cambia el caso: no va a la bitácora.
    assert len(store.audits) == audits


async def test_la_vista_ignora_numeros_que_ya_no_estan(
    cases: ManageCases, store: FakeCaseStore
) -> None:
    case_id = await _new(cases)
    await cases.add_number(ANA, IP, case_id, NUMBER)
    await cases.add_number(ANA, IP, case_id, "5550000004")
    await cases.save_view(case_id, [NUMBER, "5550000004"], "5550000004")

    await cases.remove_number(ANA, IP, case_id, "5550000004")
    after = await cases.view(case_id)
    unknown = await cases.save_view(case_id, ["5550009999"], "5550009999")

    assert after == CaseView((NUMBER,), None)
    assert unknown == CaseView()


async def test_la_vista_vale_en_ajenas_y_cerradas_pero_no_en_invisibles(
    cases: ManageCases, store: FakeCaseStore
) -> None:
    foreign = store.seed_foreign()
    store.items[foreign].numbers[NUMBER] = CaseNumber(NUMBER, "", NOW, 0, None, None, None)
    closed = await _new(cases, "Cerrada")
    await cases.add_number(ANA, IP, closed, NUMBER)
    await cases.update(ANA, IP, closed, CaseForm("Cerrada", "", CaseStatus.CLOSED))

    in_foreign = await cases.save_view(foreign, [NUMBER], NUMBER)
    in_closed = await cases.save_view(closed, [NUMBER], None)

    assert in_foreign == CaseView((NUMBER,), NUMBER)
    assert in_closed == CaseView((NUMBER,), None)
    with pytest.raises(CaseNotFoundError):
        await cases.view(999)
    with pytest.raises(CaseNotFoundError):
        await cases.save_view(999, [NUMBER], None)
    with pytest.raises(CaseValidationError):
        await cases.save_view(closed, ["123"], None)
