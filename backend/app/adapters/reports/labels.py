"""Textos, fechas y cifras en español que comparten el PDF y el HTML (ADR-0005).

Adaptado de ``labels.py`` del reporte del monitor (``mexico_datetime`` y
``mexico_time``, sin cambios). Lo demás es del localizador: los nombres de
las compañías y de cada estado de una consulta (los mismos de la pantalla),
y cómo se escriben distancias, velocidades, coordenadas y el número.

Lo usan ``render.py`` (filtros de la plantilla) y ``interactive.py`` (los
datos del HTML), para que una consulta se describa igual en los dos
formatos y en la pantalla.

No hace: no arma ningún documento.
"""

import math
from datetime import date, datetime

from app.application.clock import MEXICO_CITY
from app.domain.cases import TrackPeriod
from app.domain.lookup import LookupSource, LookupStatus

# Los nombres que ve el analista (especificación §7.1 y
# ``frontend/src/services/lookups.ts``).
SOURCE_LABEL = {LookupSource.A: "Telcel", LookupSource.B: "Altán"}
# Las mismas palabras que el detalle del historial de la pantalla
# (``ui/history.ts``, ``historyStatusDetail``; «Exitoso» si trajo punto).
STATUS_LABEL = {
    LookupStatus.FOUND: "Exitoso",
    LookupStatus.FOUND_WITHOUT_COORDINATES: "Sin coordenadas",
    LookupStatus.NOT_FOUND: "Fuera de alcance",
    LookupStatus.SOURCE_ERROR: "Error en la consulta",
    LookupStatus.CANCELLED: "Cancelada",
}
_METERS_PER_KM = 1000
# Debajo de un kilómetro se dice en metros («850 m»): «0.9 km» se lee peor.
_KM_FROM_M = 1000
# Debajo de 100 km/h la velocidad lleva un decimal, como en la pantalla
# (``formatSpeed`` de ``ui/trajectory.ts``).
_SPEED_DECIMAL_BELOW_KMH = 100
_MINUTES_PER_HOUR = 60
_HOURS_PER_DAY = 24
# Un número de México tiene 10 dígitos: «55 5000 6666».
_PHONE_DIGITS = 10
# Seis decimales de grado son ~10 cm: más que eso es ruido.
_COORD_DECIMALS = 6
# Los días del periodo, como los escribe la pantalla.
_DAY_FORMAT = "%d/%m/%Y"
_WHOLE_HISTORY = "Todo el historial"


def mexico_datetime(value: datetime | None) -> str:
    """Fecha y hora en la Ciudad de México ("16/10/2026 11:38").

    Args:
        value: Momento con zona horaria, o ``None``.

    Returns:
        El texto, o "Sin fecha".
    """
    if value is None:
        return "Sin fecha"
    return value.astimezone(MEXICO_CITY).strftime("%d/%m/%Y %H:%M")


def mexico_time(value: datetime | None) -> str:
    """Hora en la Ciudad de México ("07:00").

    Args:
        value: Momento con zona horaria, o ``None``.

    Returns:
        El texto, o "sin hora".
    """
    if value is None:
        return "sin hora"
    return value.astimezone(MEXICO_CITY).strftime("%H:%M")


def mexico_seconds(value: datetime | None) -> str:
    """Fecha y hora con segundos ("16/10/2026 11:38:05"), para la tabla de consultas."""
    if value is None:
        return "Sin fecha"
    return value.astimezone(MEXICO_CITY).strftime("%d/%m/%Y %H:%M:%S")


def source_name(value: LookupSource | str) -> str:
    """El nombre de la compañía ("Telcel"), o el id si no se conoce."""
    try:
        return SOURCE_LABEL[LookupSource(value)]
    except ValueError:
        return str(value)


def status_name(value: LookupStatus | str) -> str:
    """Cómo terminó la consulta, en palabras de la pantalla."""
    try:
        return STATUS_LABEL[LookupStatus(value)]
    except ValueError:
        return str(value)


def distance_text(meters: float | None) -> str:
    """Una distancia legible ("850 m", "12.4 km"); "—" si no hay.

    Example:
        >>> distance_text(12400)
        '12.4 km'
    """
    if meters is None:
        return "—"
    if meters < _KM_FROM_M:
        return f"{meters:,.0f} m"
    return f"{meters / _METERS_PER_KM:,.1f} km"


def speed_text(kmh: float | None) -> str:
    """Una velocidad estimada, escrita como en la pantalla.

    Sigue a ``formatSpeed`` de ``frontend/src/ui/trajectory.ts``: un decimal
    debajo de 100 km/h y entero de ahí para arriba. Sin decimal, un promedio
    lento (33.2 km en dos días) salía «0 km/h», como si no se hubiera movido.

    Args:
        kmh: Kilómetros por hora, o ``None`` si no se pudo estimar.

    Returns:
        El texto ("38.4 km/h", "120 km/h"), o "—" si no hay velocidad.

    Example:
        >>> speed_text(0.66)
        '0.7 km/h'
    """
    if kmh is None or not math.isfinite(kmh):
        return "—"
    if kmh < _SPEED_DECIMAL_BELOW_KMH:
        return f"{kmh:,.1f} km/h"
    return f"{kmh:,.0f} km/h"


def hours_text(hours: float | None) -> str:
    """Un lapso legible ("45 min", "3 h 20 min", "2 d 4 h"); "—" si no hay.

    Example:
        >>> hours_text(3 + 1 / 3)
        '3 h 20 min'
    """
    if hours is None:
        return "—"
    minutes = round(hours * _MINUTES_PER_HOUR)
    if minutes < _MINUTES_PER_HOUR:
        return f"{minutes} min"
    whole_hours, rest = divmod(minutes, _MINUTES_PER_HOUR)
    if whole_hours < _HOURS_PER_DAY:
        return f"{whole_hours} h {rest} min" if rest else f"{whole_hours} h"
    days, left = divmod(whole_hours, _HOURS_PER_DAY)
    return f"{days} d {left} h" if left else f"{days} d"


def meters_text(meters: float) -> str:
    """Un radio en metros enteros, como se elige en la pantalla («500 m», «1,500 m»).

    Example:
        >>> meters_text(1500.0)
        '1,500 m'
    """
    return f"{round(meters):,} m"


def _day(value: date) -> str:
    return value.strftime(_DAY_FORMAT)


def period_text(period: TrackPeriod) -> str:
    """El periodo de un reporte, solo (en una celda o un dato).

    Returns:
        «Del 01/12/2026 al 04/12/2026», «Desde el 01/12/2026», «Hasta el
        04/12/2026» o «Todo el historial».

    Example:
        >>> period_text(TrackPeriod(date(2026, 12, 1), date(2026, 12, 4)))
        'Del 01/12/2026 al 04/12/2026'
    """
    start, end = period.from_date, period.to_date
    if start and end:
        return f"Del {_day(start)} al {_day(end)}"
    if start:
        return f"Desde el {_day(start)}"
    if end:
        return f"Hasta el {_day(end)}"
    return _WHOLE_HISTORY


def period_phrase(period: TrackPeriod) -> str:
    """El periodo dentro de una frase, después de «Periodo:».

    Igual que ``period_text`` pero en minúscula, porque sigue a los dos
    puntos («Periodo: del 01/12/2026 al 04/12/2026», «Periodo: todo el
    historial»). Antes «Todo el historial» se quedaba con mayúscula y no
    cuadraba con los demás (revisión del 05/12/2026).

    Example:
        >>> period_phrase(TrackPeriod(date(2026, 12, 1), None))
        'desde el 01/12/2026'
    """
    text = period_text(period)
    return text[0].lower() + text[1:]


def coords_text(lat: float | None, lng: float | None) -> str:
    """Las coordenadas como las copia el analista ("19.432600, -99.133200")."""
    if lat is None or lng is None:
        return "Sin coordenadas"
    return f"{lat:.{_COORD_DECIMALS}f}, {lng:.{_COORD_DECIMALS}f}"


def phone_text(query: str) -> str:
    """El número con espacios ("55 5000 6666"), como la pantalla.

    Example:
        >>> phone_text("5550006666")
        '55 5000 6666'
    """
    if len(query) != _PHONE_DIGITS or not query.isdigit():
        return query
    return f"{query[:2]} {query[2:6]} {query[6:]}"
