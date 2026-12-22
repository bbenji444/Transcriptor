"""Carpetas de casos: audios de una misma investigación (F3).

Viene de las carpetas del localizador (``localizador@1da3622``
``backend/app/domain/cases.py``: ``CaseStatus``, ``CaseDraft`` y sus
límites), sin lo que allá era de los números y su trayecto en el globo.
Aquí una carpeta junta **audios** y se puede **compartir** con otras
personas del equipo (especificación §6: ``cases`` y ``case_shares``).

Reglas que no dependen de la base ni de HTTP:

- qué nombre y qué notas son válidos y los dos estados (abierta, cerrada);
- con quién se puede compartir (personas distintas de la dueña, sin
  repetir, con tope).

Quién ve qué lo decide la seguridad por filas (migración 0002): la dueña,
las personas con quienes la compartió y los superusuarios. Solo la dueña
la cambia y mete o saca audios (los suyos).

No hace: no lee ni guarda nada (repositorio).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from app.domain.errors import CaseValidationError

# Los mismos del localizador: un nombre se lee en una línea de la lista y
# las notas son un resumen del caso, no un expediente.
MAX_NAME_CHARS = 120
MAX_NOTES_CHARS = 4000
# Con cuántas personas se comparte una carpeta: un equipo de analistas es
# de unas cuantas; el tope solo evita un cuerpo de petición sin fin.
MAX_SHARES = 50


class CaseStatus(StrEnum):
    """Si la carpeta sigue en trabajo (``cases.status``)."""

    OPEN = "open"
    CLOSED = "closed"


def _invalid(field: str, message: str) -> CaseValidationError:
    # La pantalla pone el mensaje junto al campo que hay que corregir.
    return CaseValidationError(message, {"problemas": [{"campo": field, "mensaje": message}]})


@dataclass(frozen=True, slots=True)
class CaseDraft:
    """Una carpeta como la pide la persona, ya revisada.

    Attributes:
        name: Nombre de la carpeta (sin espacios de sobra).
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


def share_list(owner_id: int, user_ids: Sequence[int]) -> tuple[int, ...]:
    """Con quién se comparte, limpio: sin la dueña y sin repetir.

    Args:
        owner_id: La dueña de la carpeta.
        user_ids: Las personas que eligió.

    Returns:
        Los ids, en el orden en que llegaron.

    Raises:
        CaseValidationError: Si son demasiadas.
    """
    clean = tuple(dict.fromkeys(uid for uid in user_ids if uid != owner_id))
    if len(clean) > MAX_SHARES:
        raise _invalid("shares", f"Una carpeta se comparte con hasta {MAX_SHARES} personas.")
    return clean


@dataclass(frozen=True, slots=True)
class Person:
    """Alguien del equipo con quien se puede compartir.

    Attributes:
        id: Su id.
        display_name: Su nombre para mostrar.
    """

    id: int
    display_name: str


@dataclass(frozen=True, slots=True)
class CaseValuation:
    """Cuántos audios de la carpeta hay de cada valoración (F9).

    Attributes:
        high: Con valoración alta.
        medium: Media.
        low: Baja.
        none: Sin interés.
        pending: Sin valorar todavía (en la cola, con error o sin análisis).
    """

    high: int = 0
    medium: int = 0
    low: int = 0
    none: int = 0
    pending: int = 0


@dataclass(frozen=True, slots=True)
class CaseTopic:
    """El tema del diccionario que sale en más audios de la carpeta (F9).

    Attributes:
        name: Su nombre, como quedó guardado en el análisis.
        color: Su color (uno de ``TOPIC_COLORS``).
    """

    name: str
    color: str


@dataclass(frozen=True, slots=True)
class Case:
    """Una carpeta como la ve la pantalla.

    Attributes:
        id: Su número.
        user_id: La dueña.
        owner_name: Nombre de la dueña.
        name: Nombre de la carpeta.
        notes: Notas.
        status: Abierta o cerrada.
        audio_count: Cuántos audios tiene.
        valuation: Cuántos hay de cada valoración (F9).
        duration_seconds: Lo que duran todos juntos (F9).
        top_topic: El tema que sale en más de sus audios, si alguno (F9).
        shared_with: Con quién se comparte.
        created_at: Cuándo se creó.
        updated_at: Último cambio.
    """

    id: int
    user_id: int
    owner_name: str
    name: str
    notes: str
    status: CaseStatus
    audio_count: int
    shared_with: tuple[Person, ...]
    created_at: datetime
    updated_at: datetime
    valuation: CaseValuation = CaseValuation()
    duration_seconds: float = 0.0
    top_topic: CaseTopic | None = None
