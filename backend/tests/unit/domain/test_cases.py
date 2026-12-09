"""Reglas de las carpetas de casos, del periodo y del resumen de un trayecto (F7)."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.domain.cases import (
    MAX_LABEL_CHARS,
    MAX_NAME_CHARS,
    MAX_NOTES_CHARS,
    MAX_VIEW_NUMBERS,
    CaseDraft,
    CaseStatus,
    CaseView,
    TrackPeriod,
    TrackPoint,
    case_label,
    case_phone,
    distance_m,
    history_prefix,
    summarize,
)
from app.domain.errors import CaseValidationError
from app.domain.lookup import LookupSource, LookupStatus

T0 = datetime(2026, 12, 1, 16, 0, tzinfo=UTC)
# La zona en la que piensa la persona (la del caso de uso, ``MEXICO_CITY``).
CDMX = ZoneInfo("America/Mexico_City")
# Puntos ficticios alrededor del Zócalo (no son datos de nadie).
ZOCALO = (19.4326, -99.1332)
BELLAS_ARTES = (19.4352, -99.1412)


def _point(minutes: int, coords: tuple[float, float] | None) -> TrackPoint:
    lat, lng = coords if coords else (None, None)
    return TrackPoint(
        lookup_id=minutes + 1,
        at=T0 + timedelta(minutes=minutes),
        source=LookupSource.A,
        status=LookupStatus.FOUND if coords else LookupStatus.FOUND_WITHOUT_COORDINATES,
        lat=lat,
        lng=lng,
        radius_m=800.0,
        cell_id="1001",
        automatic=False,
    )


def _campo(error: pytest.ExceptionInfo[CaseValidationError]) -> str:
    problems = error.value.details["problemas"]
    assert isinstance(problems, list)
    return str(problems[0]["campo"])


def test_el_nombre_se_limpia_y_la_carpeta_queda_como_se_pidio() -> None:
    draft = CaseDraft.validated("  Robo   en  Centro ", "  notas  ", CaseStatus.CLOSED)

    assert draft == CaseDraft("Robo en Centro", "notas", CaseStatus.CLOSED)


def test_sin_nombre_o_demasiado_largo_dice_el_campo() -> None:
    with pytest.raises(CaseValidationError) as empty:
        CaseDraft.validated("   ", "", CaseStatus.OPEN)
    with pytest.raises(CaseValidationError) as long_name:
        CaseDraft.validated("x" * (MAX_NAME_CHARS + 1), "", CaseStatus.OPEN)
    with pytest.raises(CaseValidationError) as long_notes:
        CaseDraft.validated("Caso", "x" * (MAX_NOTES_CHARS + 1), CaseStatus.OPEN)

    assert _campo(empty) == "name"
    assert _campo(long_name) == "name"
    assert _campo(long_notes) == "notes"


def test_el_numero_se_limpia_como_en_el_buscador() -> None:
    assert case_phone("+52 55 5000-0001") == "5550000001"
    with pytest.raises(CaseValidationError) as error:
        case_phone("555")
    assert _campo(error) == "query"
    assert error.value.code == "invalid_case"


def test_la_etiqueta_tiene_tope() -> None:
    assert case_label("  Sospechoso   1 ") == "Sospechoso 1"
    with pytest.raises(CaseValidationError):
        case_label("x" * (MAX_LABEL_CHARS + 1))


def test_la_distancia_entre_el_zocalo_y_bellas_artes() -> None:
    meters = distance_m(*ZOCALO, *BELLAS_ARTES)

    # ~0.9 km en línea recta (medido en un mapa).
    assert 850 < meters < 950
    assert distance_m(*ZOCALO, *ZOCALO) == 0


def test_el_resumen_salta_los_puntos_sin_coordenadas() -> None:
    points = [_point(0, ZOCALO), _point(5, None), _point(10, BELLAS_ARTES), _point(20, ZOCALO)]

    summary = summarize(points)

    assert summary.points == 4
    assert summary.located == 3
    expected = 2 * distance_m(*ZOCALO, *BELLAS_ARTES)
    assert summary.distance_m == pytest.approx(expected)
    assert summary.started_at == T0
    assert summary.ended_at == T0 + timedelta(minutes=20)
    # ~1.8 km en 20 minutos: unos 5.4 km/h.
    assert summary.average_kmh == pytest.approx(expected / 1000 * 3)


def test_un_trayecto_vacio_o_de_un_instante_no_tiene_velocidad() -> None:
    assert summarize([]).average_kmh is None
    assert summarize([]).started_at is None
    assert summarize([_point(0, ZOCALO), _point(0, BELLAS_ARTES)]).average_kmh is None


def test_el_principio_de_un_numero_para_buscar_en_el_historial() -> None:
    assert history_prefix("55") == "55"
    assert history_prefix(" +52 (55) 50-00 ") == "555000"
    assert history_prefix("5550000001") == "5550000001"
    with pytest.raises(CaseValidationError) as short:
        history_prefix("+52 5")
    with pytest.raises(CaseValidationError) as long:
        history_prefix("55500000011")

    assert _campo(short) == "prefix"
    assert _campo(long) == "prefix"


def test_el_numero_completo_con_52_sin_mas_se_busca_como_al_agregarlo() -> None:
    # «Agregar número» acepta «52 55 5000 0001» (``case_phone``); el
    # desplegable del historial no debe rechazar lo mismo con un 422.
    pasted = "52 55 5000 0001"

    assert case_phone(pasted) == "5550000001"
    assert history_prefix(pasted) == "5550000001"


def _inside(period: TrackPeriod, moment: datetime) -> bool:
    """Si un instante entra en el periodo, como lo filtra la base."""
    since, until = period.window(CDMX)
    return (since is None or moment >= since) and (until is None or moment < until)


def test_el_periodo_va_de_la_medianoche_de_la_ciudad_de_mexico_a_la_del_dia_siguiente() -> None:
    # Benji, 04/12/2026: «del 5 de diciembre del 2026 al 8 de diciembre».
    period = TrackPeriod(date(2026, 12, 5), date(2026, 12, 8))

    since, until = period.window(CDMX)

    # Sin horario de verano desde 2022: la Ciudad de México va a UTC-6.
    assert since == datetime(2026, 12, 5, 6, 0, tzinfo=UTC)
    assert until == datetime(2026, 12, 9, 6, 0, tzinfo=UTC)
    assert period.bounded


def test_los_dos_dias_del_periodo_cuentan_enteros() -> None:
    period = TrackPeriod(date(2026, 12, 5), date(2026, 12, 8))

    def cdmx(day: int, hour: int, minute: int, second: int = 0) -> datetime:
        return datetime(2026, 12, day, hour, minute, second, tzinfo=CDMX)

    assert _inside(period, cdmx(5, 0, 0))
    assert _inside(period, cdmx(8, 23, 59))
    assert _inside(period, cdmx(8, 23, 59, 59))
    assert not _inside(period, cdmx(4, 23, 59, 59))
    assert not _inside(period, cdmx(9, 0, 0))


def test_un_solo_dia_son_sus_24_horas() -> None:
    period = TrackPeriod(date(2026, 12, 1), date(2026, 12, 1))

    assert period.window(CDMX) == (
        datetime(2026, 12, 1, 6, 0, tzinfo=UTC),
        datetime(2026, 12, 2, 6, 0, tzinfo=UTC),
    )


def test_con_horario_de_verano_la_medianoche_cae_a_otra_hora_utc() -> None:
    # La Ciudad de México tuvo horario de verano hasta el 30/10/2022: en
    # julio de 2022 iba a UTC-5 y la medianoche eran las 05:00 UTC.
    period = TrackPeriod(date(2022, 7, 1), date(2022, 7, 1))

    assert period.window(CDMX) == (
        datetime(2022, 7, 1, 5, 0, tzinfo=UTC),
        datetime(2022, 7, 2, 5, 0, tzinfo=UTC),
    )
    # El día que terminó (30/10/2022) tuvo 25 horas: de UTC-5 a UTC-6.
    since, until = TrackPeriod(date(2022, 10, 30), date(2022, 10, 30)).window(CDMX)
    assert since is not None
    assert until is not None
    assert until - since == timedelta(hours=25)


def test_sin_un_lado_el_periodo_no_tiene_limite_de_ese_lado() -> None:
    assert TrackPeriod().window(CDMX) == (None, None)
    assert not TrackPeriod().bounded
    assert TrackPeriod(from_date=date(2026, 12, 5)).window(CDMX) == (
        datetime(2026, 12, 5, 6, 0, tzinfo=UTC),
        None,
    )
    assert TrackPeriod(to_date=date(2026, 12, 8)).window(CDMX) == (
        None,
        datetime(2026, 12, 9, 6, 0, tzinfo=UTC),
    )
    assert TrackPeriod(to_date=date(2026, 12, 8)).bounded


def test_el_ultimo_dia_del_calendario_no_se_desborda() -> None:
    # No hay «día siguiente» al 31/12/9999: hasta ahí es sin límite.
    since, until = TrackPeriod(date.max, date.max).window(CDMX)

    assert since == datetime.combine(date.max, time.min, CDMX).astimezone(UTC)
    assert until is None


def test_un_periodo_al_reves_dice_el_campo_y_las_dos_fechas() -> None:
    with pytest.raises(CaseValidationError) as backwards:
        TrackPeriod(date(2026, 12, 8), date(2026, 12, 5))

    assert _campo(backwards) == "toDate"
    problems = backwards.value.details["problemas"]
    assert isinstance(problems, list)
    message = str(problems[0]["mensaje"])
    assert "05/12/2026" in message
    assert "08/12/2026" in message


def test_la_vista_limpia_los_numeros_y_quita_los_repetidos() -> None:
    view = CaseView.validated(["55 5000 0001", "+52 5550000004", "5550000001"], "5550000004")

    assert view == CaseView(("5550000001", "5550000004"), "5550000004")


def test_el_principal_siempre_va_prendido() -> None:
    assert CaseView.validated(["5550000001"], "5550006666").shown == ("5550006666", "5550000001")
    assert CaseView.validated([], None) == CaseView()


def test_la_vista_dice_que_numero_esta_mal_y_pone_tope() -> None:
    with pytest.raises(CaseValidationError) as shown:
        CaseView.validated(["555"], None)
    with pytest.raises(CaseValidationError) as watching:
        CaseView.validated(["5550000001"], "12")
    too_many = [f"55500{index:05d}" for index in range(MAX_VIEW_NUMBERS + 1)]
    with pytest.raises(CaseValidationError) as many:
        CaseView.validated(too_many, None)

    assert _campo(shown) == "shown"
    assert _campo(watching) == "watching"
    assert _campo(many) == "shown"
    assert str(MAX_VIEW_NUMBERS) in many.value.message
