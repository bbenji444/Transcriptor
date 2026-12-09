"""Carpetas de casos y el trayecto de un número dentro de ellas (F7, ADR-0003).

Benji, 01/12/2026: «lo que queremos es tener el rastreo de todo». Una
carpeta de caso junta los números que se siguen en una investigación, con
su nombre, sus notas y si sigue abierta. Cada número de la carpeta tiene un
**trayecto**: los puntos de sus consultas, en orden, para reproducirlos en el
globo como un recorrido («10:00 aquí → 10:10 allá»).

Benji, 04/12/2026: «el propio sistema va a cargar todas las
geolocalizaciones que tengamos de ese número… arriba del mapa un filtro… de
qué rango a qué rango». Desde entonces el trayecto de un número son **todas**
las consultas que hizo la dueña de la carpeta dentro de un **periodo** de
días (``TrackPeriod``); ya no se ligan consultas a mano.

Aquí viven las reglas que no dependen de la base ni de HTTP:

- qué nombre y qué notas son válidos y los dos estados (abierta, cerrada);
- cómo se limpia un número antes de guardarlo (los 10 dígitos);
- el periodo del trayecto: días de la Ciudad de México, los dos inclusive,
  y su paso a instantes en UTC (``TrackPeriod.window``);
- el resumen de un trayecto: cuántos puntos tienen coordenadas, cuánto se
  recorrió (por el camino más corto sobre la Tierra) y en cuánto tiempo;
- el principio de un número que se escribe en «Agregar número» para
  buscarlo en el historial propio (``history_prefix``);
- qué números deja prendidos cada persona en el mapa de una carpeta y cuál
  es el principal (``CaseView``, Benji, 05/12/2026).

No hace: no lee ni guarda nada (repositorio), no decide quién ve qué
(seguridad por filas, migración 0006) ni consulta a las compañías.
"""

import itertools
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from enum import StrEnum

from app.domain.automatic_lookups import PHONE_DIGITS, clean_phone
from app.domain.errors import CaseValidationError, ScheduleValidationError
from app.domain.lookup import LookupSource, LookupStatus

# Un nombre de carpeta se lee en una línea de la lista («Robo a casa
# habitación, Coyoacán»): 120 caracteres sobran y no rompen la tarjeta.
MAX_NAME_CHARS = 120
# Las notas son un resumen del caso, no un expediente: unas dos cuartillas.
MAX_NOTES_CHARS = 4000
# La etiqueta de un número dentro de la carpeta («Sospechoso 1»), del largo
# de la nota de una búsqueda automática.
MAX_LABEL_CHARS = 80
# Un trayecto se reproduce punto por punto: más de 500 ya no se distinguen en
# la línea de tiempo y la respuesta crecería sin tope. Si el periodo tiene
# más, van las 500 más recientes y la respuesta lo avisa (``truncated``).
MAX_TRACK_POINTS = 500
# Radio medio de la Tierra (IUGG), el mismo que usa la pantalla para medir
# entre zonas (map/zoneLinks.ts).
EARTH_RADIUS_M = 6_371_008.8
# «Agregar número» busca en el historial desde el segundo dígito: con uno
# solo saldría casi todo el historial (Benji, 02/12/2026: «conforme yo voy
# escribiendo el número, me vaya saliendo el dropdown»).
MIN_PREFIX_DIGITS = 2
# Cuántos números del historial se sugieren a la vez: los que caben en el
# desplegable sin desplazarlo; al escribir más dígitos se afina.
MAX_HISTORY_NUMBERS = 8
# Cuántos números prendidos guarda la vista de una carpeta: muchos más de los
# que caben en un mapa (una carpeta de trabajo tiene unos cuantos); solo pone
# tope al cuerpo de la petición.
MAX_VIEW_NUMBERS = 100
_NOT_DIGITS = re.compile(r"[^0-9]")
# La lada de país que se puede escribir al principio (no es parte de los 10).
_COUNTRY_PREFIX = "+52"
_SECONDS_PER_HOUR = 3600
_METERS_PER_KM = 1000
# Las fechas de los mensajes, como las escribe la pantalla (05/12/2026).
_DAY_FORMAT = "%d/%m/%Y"


class CaseStatus(StrEnum):
    """Si la carpeta sigue en trabajo (``cases.status``)."""

    OPEN = "open"
    CLOSED = "closed"


def _invalid(field: str, message: str) -> CaseValidationError:
    # La misma forma que los errores del horario: la pantalla lo pone junto
    # al campo que hay que corregir.
    return CaseValidationError(message, {"problemas": [{"campo": field, "mensaje": message}]})


@dataclass(frozen=True, slots=True)
class CaseDraft:
    """Una carpeta como la pide la persona, ya revisada.

    Attributes:
        name: Nombre de la carpeta (sin espacios a los lados).
        notes: Notas libres.
        status: Abierta o cerrada.
    """

    name: str
    notes: str
    status: CaseStatus = CaseStatus.OPEN

    @classmethod
    def validated(cls, name: str, notes: str, status: CaseStatus) -> "CaseDraft":
        """Revisa lo que mandó la pantalla.

        Args:
            name: El nombre como lo escribió la persona.
            notes: Las notas.
            status: El estado elegido.

        Returns:
            La carpeta lista para guardar.

        Raises:
            CaseValidationError: Con el primer problema y su campo.

        Example:
            >>> CaseDraft.validated("  Caso 7 ", "", CaseStatus.OPEN).name
            'Caso 7'
        """
        clean_name = " ".join(name.split())
        if not clean_name:
            raise _invalid("name", "Ponle un nombre a la carpeta.")
        if len(clean_name) > MAX_NAME_CHARS:
            raise _invalid("name", f"El nombre puede tener hasta {MAX_NAME_CHARS} caracteres.")
        clean_notes = notes.strip()
        if len(clean_notes) > MAX_NOTES_CHARS:
            raise _invalid("notes", f"Las notas pueden tener hasta {MAX_NOTES_CHARS} caracteres.")
        return cls(clean_name, clean_notes, status)


def case_phone(raw: str) -> str:
    """Los 10 dígitos de un número para la carpeta.

    Las mismas reglas que una búsqueda automática (acepta espacios, guiones y
    +52), pero el error es de la carpeta.

    Raises:
        CaseValidationError: Si no quedan 10 dígitos.

    Example:
        >>> case_phone("+52 55 5000-0001")
        '5550000001'
    """
    try:
        return clean_phone(raw)
    except ScheduleValidationError as error:
        raise _invalid("query", error.message) from error


def case_label(raw: str) -> str:
    """La etiqueta de un número en la carpeta, revisada.

    Raises:
        CaseValidationError: Si pasa de ``MAX_LABEL_CHARS``.
    """
    label = " ".join(raw.split())
    if len(label) > MAX_LABEL_CHARS:
        raise _invalid("label", f"La etiqueta puede tener hasta {MAX_LABEL_CHARS} caracteres.")
    return label


def history_prefix(raw: str) -> str:
    """Los dígitos con que empieza un número que se busca en el historial.

    Acepta lo mismo que el buscador mientras se escribe: espacios, guiones,
    paréntesis y el +52 del principio (que no es parte de los 10 dígitos).
    El número completo con «52» sin el «+» (12 dígitos) también vale, igual
    que al agregarlo (``case_phone``): antes, pegarlo así daba error en el
    desplegable aunque «Agregar» sí lo aceptaba.

    Raises:
        CaseValidationError: Si quedan menos de ``MIN_PREFIX_DIGITS`` dígitos
            o más de 10.

    Example:
        >>> history_prefix("+52 55 50")
        '5550'
        >>> history_prefix("52 55 5000 0001")
        '5550000001'
    """
    text = raw.strip()
    if text.startswith(_COUNTRY_PREFIX):
        text = text[len(_COUNTRY_PREFIX) :]
    digits = _NOT_DIGITS.sub("", text)
    country = _COUNTRY_PREFIX.removeprefix("+")
    if len(digits) == PHONE_DIGITS + len(country) and digits.startswith(country):
        digits = digits[len(country) :]
    if len(digits) < MIN_PREFIX_DIGITS:
        raise _invalid("prefix", f"Escribe al menos {MIN_PREFIX_DIGITS} dígitos para buscar.")
    if len(digits) > PHONE_DIGITS:
        raise _invalid("prefix", f"Un número tiene {PHONE_DIGITS} dígitos.")
    return digits


@dataclass(frozen=True, slots=True)
class TrackPeriod:
    """De qué día a qué día se ven las consultas de un número de la carpeta.

    Benji, 04/12/2026: «del 5 de diciembre del 2026 al 8 de diciembre». Son
    días de calendario en la hora de la Ciudad de México y **los dos cuentan
    enteros**: del primer instante de ``from_date`` al último de
    ``to_date``. Un lado en ``None`` no tiene límite; sin ninguno es todo el
    historial del número.

    Attributes:
        from_date: Desde este día (inclusive), o ``None``.
        to_date: Hasta este día (inclusive), o ``None``.

    Raises:
        CaseValidationError: Si ``to_date`` es anterior a ``from_date``
            (campo ``toDate``).

    Example:
        >>> TrackPeriod(date(2026, 12, 5), date(2026, 12, 8)).bounded
        True
    """

    from_date: date | None = None
    to_date: date | None = None

    def __post_init__(self) -> None:
        """Revisa que el periodo tenga sentido."""
        if self.from_date and self.to_date and self.to_date < self.from_date:
            raise _invalid(
                "toDate",
                f"La fecha «hasta» ({self.to_date.strftime(_DAY_FORMAT)}) es anterior "
                f"a la fecha «desde» ({self.from_date.strftime(_DAY_FORMAT)}).",
            )

    @property
    def bounded(self) -> bool:
        """Si tiene al menos un límite (si no, es todo el historial)."""
        return self.from_date is not None or self.to_date is not None

    def window(self, zone: tzinfo) -> tuple[datetime | None, datetime | None]:
        """El periodo como instantes en UTC, para comparar con ``created_at``.

        Las medianoches se calculan en ``zone`` con sus reglas de horario de
        verano (la Ciudad de México lo tuvo hasta 2022) y luego se pasan a
        UTC.

        Args:
            zone: Zona en la que piensa la persona (la Ciudad de México).

        Returns:
            ``(desde, hasta)``: desde la medianoche de ``from_date``
            (inclusive) hasta la medianoche del día siguiente a ``to_date``
            (**exclusive**: las 23:59:59 de ``to_date`` entran y las 00:00
            del día siguiente no). ``None`` donde no hay límite.

        Example:
            Del 1 al 1 de diciembre de 2026 son las 24 horas de ese día en la
            Ciudad de México: de las 06:00 UTC del 1 a las 06:00 UTC del 2.
        """
        since = (
            datetime.combine(self.from_date, time.min, zone).astimezone(UTC)
            if self.from_date
            else None
        )
        # El último día del calendario no tiene «día siguiente»: hasta ahí es
        # lo mismo que sin límite.
        until = (
            datetime.combine(self.to_date + timedelta(days=1), time.min, zone).astimezone(UTC)
            if self.to_date and self.to_date < date.max
            else None
        )
        return since, until


@dataclass(frozen=True, slots=True)
class TrackPoint:
    """Un punto del trayecto: una consulta del número, con o sin coordenadas.

    Attributes:
        lookup_id: La consulta (``lookups.id``).
        at: Cuándo terminó (UTC).
        source: La compañía que respondió.
        status: Cómo terminó.
        lat: Latitud de la antena, o ``None``.
        lng: Longitud de la antena, a la par de ``lat``.
        radius_m: Radio de cobertura, si la compañía lo envió.
        cell_id: La antena.
        automatic: Si la hizo una búsqueda automática.
        lac: Código de área de la antena, si lo envió (reportes, ADR-0005).
        mcc: Código de país de la red.
        mnc: Código de la red.
        imei: El IMEI del equipo, si lo envió (solo para la ficha del
            reporte; nunca a un log).
        device_model: El modelo que dijo la compañía, si lo envió.
    """

    lookup_id: int
    at: datetime
    source: LookupSource
    status: LookupStatus
    lat: float | None
    lng: float | None
    radius_m: float | None
    cell_id: str | None
    automatic: bool
    lac: str | None = None
    mcc: str | None = None
    mnc: str | None = None
    imei: str | None = None
    device_model: str | None = None

    @property
    def located(self) -> bool:
        """Si tiene coordenadas (se dibuja en el globo)."""
        return self.lat is not None and self.lng is not None


@dataclass(frozen=True, slots=True)
class TrackSummary:
    """Lo que dice un trayecto de un vistazo.

    Attributes:
        points: Cuántos puntos tiene (con y sin coordenadas).
        located: Cuántos tienen coordenadas.
        distance_m: Lo recorrido de antena en antena, en metros.
        started_at: El primer punto, o ``None`` si no hay.
        ended_at: El último punto, o ``None`` si no hay.
    """

    points: int
    located: int
    distance_m: float
    started_at: datetime | None
    ended_at: datetime | None

    @property
    def average_kmh(self) -> float | None:
        """Velocidad media entre el primer y el último punto con coordenadas.

        Es una estimación: el teléfono está dentro del radio de cada antena,
        no en la antena.
        """
        if self.started_at is None or self.ended_at is None:
            return None
        hours = (self.ended_at - self.started_at).total_seconds() / _SECONDS_PER_HOUR
        if hours <= 0:
            return None
        return self.distance_m / _METERS_PER_KM / hours


def distance_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Distancia por el camino más corto sobre la Tierra (fórmula de haversine).

    Example:
        >>> round(distance_m(19.4326, -99.1332, 19.4326, -99.1332))
        0
    """
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlmb = math.radians(lng2 - lng1)
    h = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


def summarize(points: Sequence[TrackPoint]) -> TrackSummary:
    """El resumen de un trayecto ya ordenado por hora.

    La distancia suma los tramos entre puntos **con coordenadas**
    consecutivos; los que no tienen se saltan (no hay a dónde ir).

    Args:
        points: Los puntos, del más viejo al más nuevo.

    Returns:
        Cuántos puntos, cuántos con coordenadas, la distancia y las horas
        del primero y el último con coordenadas.
    """
    located = [
        (point.at, point.lat, point.lng)
        for point in points
        if point.lat is not None and point.lng is not None
    ]
    total = sum(
        distance_m(lat1, lng1, lat2, lng2)
        for (_, lat1, lng1), (_, lat2, lng2) in itertools.pairwise(located)
    )
    return TrackSummary(
        points=len(points),
        located=len(located),
        distance_m=total,
        started_at=located[0][0] if located else None,
        ended_at=located[-1][0] if located else None,
    )


def _view_phone(field: str, raw: str) -> str:
    # Las reglas de un número de la carpeta, con el error en el campo que lo trajo.
    try:
        return clean_phone(raw)
    except ScheduleValidationError as error:
        raise _invalid(field, error.message) from error


@dataclass(frozen=True, slots=True)
class CaseView:
    """Qué números de una carpeta deja prendidos una persona en su mapa.

    Benji, 05/12/2026: «si antes de salir de la carpeta dejaste prendido,
    por ejemplo, el morado y el rojo, cuando vuelvas a entrar estén
    prendidos esos dos». Es **de cada persona**: el superusuario que abre la
    carpeta de otra guarda la suya sin cambiar la de la dueña.

    El principal (``watching``, el que sigue la cámara) siempre está
    prendido: si llega fuera de ``shown``, se le suma al principio.

    Attributes:
        shown: Los números prendidos (10 dígitos), sin repetir, en el orden
            en que llegaron.
        watching: El principal, o ``None`` si no se eligió.
    """

    shown: tuple[str, ...] = ()
    watching: str | None = None

    @classmethod
    def validated(cls, shown: Sequence[str], watching: str | None) -> "CaseView":
        """Revisa lo que mandó la pantalla.

        Acepta los números con espacios, guiones o +52 (como al agregarlos)
        y quita los repetidos. No revisa que estén en la carpeta: los que ya
        no estén se ignoran al guardar.

        Args:
            shown: Los números prendidos.
            watching: El principal, o ``None``.

        Returns:
            La vista lista para guardar.

        Raises:
            CaseValidationError: Si un número no tiene 10 dígitos (campo
                ``shown`` o ``watching``) o si son más de
                ``MAX_VIEW_NUMBERS`` (campo ``shown``).

        Example:
            >>> CaseView.validated(["5550000001"], "5550000004").shown
            ('5550000004', '5550000001')
        """
        clean: list[str] = []
        for raw in shown:
            number = _view_phone("shown", raw)
            if number not in clean:
                clean.append(number)
        lead = None if watching is None else _view_phone("watching", watching)
        if lead is not None and lead not in clean:
            clean.insert(0, lead)
        if len(clean) > MAX_VIEW_NUMBERS:
            raise _invalid("shown", f"Se pueden prender hasta {MAX_VIEW_NUMBERS} números.")
        return cls(tuple(clean), lead)
