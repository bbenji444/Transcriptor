"""El diccionario: temas y sus palabras, frases y claves (F4, ADR-0003).

Dos niveles en las mismas tablas:

- **del equipo** (``owner_id`` vacío): los cuatro temas de inicio y lo que
  agreguen los superusuarios; lo usan todos y solo un superusuario lo cambia;
- **personal** (``owner_id`` = la persona): lo que agrega cada analista,
  también dentro de un tema del equipo; solo esa persona lo ve y solo se
  busca en sus audios. Un superusuario puede pasarlo al equipo.

Cada entrada es una palabra, una frase o una clave con, si se quiere, su
significado («el pollo» = cocaína). Aquí se revisa lo que escribe la persona
y se calcula la forma normalizada con la que se busca y se evita repetir.

``transcription_hints`` ordena las entradas para dárselas al motor de
transcripción como pistas (F7): así escribe bien los nombres y las claves.

Lo usan ``application/use_cases/dictionary.py``, el análisis
(``domain/analysis.py``) y el trabajador (las pistas). No hace: no busca en
el texto ni guarda nada.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from app.domain.errors import ConflictError, ForbiddenError, InvalidRequestError, NotFoundError
from app.domain.transcription import normalize_words

# Topes de lo que se escribe (decisión de la F4): un tema es un nombre corto;
# una clave, unas cuantas palabras; el significado, una explicación breve.
MAX_TOPIC_NAME_CHARS = 60
MAX_TERM_CHARS = 80
MAX_TERM_WORDS = 8
MAX_MEANING_CHARS = 200

# Colores de los temas: la paleta de estados de Oráculo, mate (especificación
# §9). Los cuatro de inicio usan los cuatro primeros; los propios, cian.
TOPIC_COLORS = ("violet", "amber", "red", "green", "cyan", "slate")
DEFAULT_TOPIC_COLOR = "cyan"


class KeywordKind(StrEnum):
    """Qué es la entrada (solo para mostrarla; se busca igual)."""

    WORD = "word"
    PHRASE = "phrase"
    CODE = "code"


class DictionaryNotFoundError(NotFoundError):
    """El tema o la palabra no existe o la persona no lo ve."""

    code = "dictionary_not_found"


class DictionaryForbiddenError(ForbiddenError):
    """Lo ve, pero no lo puede cambiar (es del equipo o de otra persona)."""

    code = "dictionary_forbidden"


class DictionaryValidationError(InvalidRequestError):
    """El tema o la palabra no cumple sus reglas (nombre vacío, muy largo…)."""

    code = "invalid_dictionary"


class KeywordTakenError(ConflictError):
    """Esa palabra ya está en ese tema (sin contar mayúsculas ni acentos)."""

    code = "keyword_taken"


class TopicNameTakenError(ConflictError):
    """Ya hay un tema con ese nombre a la vista de la persona."""

    code = "topic_name_taken"


def _collapse(text: str) -> str:
    return " ".join(text.split())


def normalized_term(term: str) -> str:
    """La forma con la que se busca y se evita repetir una palabra.

    Args:
        term: La palabra, frase o clave como la escribió la persona.

    Returns:
        Las palabras sin mayúsculas, acentos ni puntuación, separadas por un espacio.

    Example:
        >>> normalized_term("  El POLLO! ")
        'el pollo'
    """
    return " ".join(normalize_words(term))


@dataclass(frozen=True, slots=True)
class TopicDraft:
    """Un tema como lo pide la persona, ya revisado."""

    name: str
    color: str

    @classmethod
    def validated(cls, name: str, color: str) -> "TopicDraft":
        """Revisa nombre y color.

        Args:
            name: El nombre como lo escribió la persona.
            color: Uno de ``TOPIC_COLORS``.

        Returns:
            El tema listo para guardar.

        Raises:
            DictionaryValidationError: Si el nombre está vacío o es muy largo, o el color no existe.
        """
        clean = _collapse(name)
        if not clean:
            msg = "Escribe el nombre del tema."
            raise DictionaryValidationError(msg, {"field": "name"})
        if len(clean) > MAX_TOPIC_NAME_CHARS:
            msg = f"El nombre del tema puede tener hasta {MAX_TOPIC_NAME_CHARS} letras."
            raise DictionaryValidationError(msg, {"field": "name"})
        if color not in TOPIC_COLORS:
            msg = "Elige uno de los colores de la lista."
            raise DictionaryValidationError(msg, {"field": "color"})
        return cls(clean, color)


@dataclass(frozen=True, slots=True)
class KeywordDraft:
    """Una palabra, frase o clave como la pide la persona, ya revisada."""

    term: str
    normalized: str
    meaning: str
    kind: KeywordKind

    @classmethod
    def validated(cls, term: str, meaning: str, kind: str) -> "KeywordDraft":
        """Revisa la entrada y calcula su forma normalizada.

        Args:
            term: La palabra, frase o clave.
            meaning: Qué significa (puede ir vacío).
            kind: ``word``, ``phrase`` o ``code``.

        Returns:
            La entrada lista para guardar.

        Raises:
            DictionaryValidationError: Si no tiene letras, es muy larga o el tipo no existe.
        """
        clean = _collapse(term)
        normalized = normalized_term(clean)
        if not normalized:
            msg = "Escribe la palabra, frase o clave (con letras o números)."
            raise DictionaryValidationError(msg, {"field": "term"})
        if len(clean) > MAX_TERM_CHARS or len(normalized.split()) > MAX_TERM_WORDS:
            msg = f"La clave puede tener hasta {MAX_TERM_WORDS} palabras y {MAX_TERM_CHARS} letras."
            raise DictionaryValidationError(msg, {"field": "term"})
        clean_meaning = _collapse(meaning)
        if len(clean_meaning) > MAX_MEANING_CHARS:
            msg = f"El significado puede tener hasta {MAX_MEANING_CHARS} letras."
            raise DictionaryValidationError(msg, {"field": "meaning"})
        try:
            parsed_kind = KeywordKind(kind)
        except ValueError:
            msg = "Elige si es palabra, frase o clave."
            raise DictionaryValidationError(msg, {"field": "kind"}) from None
        return cls(clean, normalized, clean_meaning, parsed_kind)


@dataclass(frozen=True, slots=True)
class Keyword:
    """Una palabra, frase o clave de un tema.

    Attributes:
        id: Identificador.
        topic_id: Su tema.
        owner_id: ``None`` si es del equipo; si no, de quién es.
        term: Como se escribió.
        normalized: Como se busca.
        meaning: Qué significa (puede ir vacío).
        kind: Palabra, frase o clave.
        created_by_name: Quién la agregó («Sistema» para las de inicio).
        created_at: Cuándo.
    """

    id: int
    topic_id: int
    owner_id: int | None
    term: str
    normalized: str
    meaning: str
    kind: KeywordKind
    created_by_name: str
    created_at: datetime

    @property
    def shared(self) -> bool:
        """Si es del equipo."""
        return self.owner_id is None


@dataclass(frozen=True, slots=True)
class Topic:
    """Un tema con las palabras que la persona ve.

    Attributes:
        id: Identificador.
        name: Nombre («Narcotráfico»).
        color: Uno de ``TOPIC_COLORS``.
        owner_id: ``None`` si es del equipo; si no, de quién es.
        owner_name: Nombre de quien lo creó, si es personal.
        keywords: Las palabras que la persona ve (del equipo y suyas).
    """

    id: int
    name: str
    color: str
    owner_id: int | None
    owner_name: str
    keywords: tuple[Keyword, ...]

    @property
    def shared(self) -> bool:
        """Si es del equipo."""
        return self.owner_id is None


# Qué pistas van primero (F7): una clave («el pollo») es lo que más le cuesta
# al motor y lo que más importa escribir bien; una palabra suelta, lo que menos.
_HINT_KIND_ORDER = {KeywordKind.CODE: 0, KeywordKind.PHRASE: 1, KeywordKind.WORD: 2}


def transcription_hints(keywords: Sequence[Keyword], owner_id: int) -> tuple[str, ...]:
    """Las palabras que se dan al motor como pistas, de la más útil a la menos.

    Primero las personales del dueño, luego las del equipo; dentro de cada grupo,
    claves, frases y palabras; sin repetir (por ``normalized``). El motor
    puede tener un tope (``OPENAI_MAX_KEYWORDS``): así lo que se queda fuera
    es lo menos útil.

    Args:
        keywords: Las del equipo y las personales del dueño (``KeywordSource``).
        owner_id: El dueño del audio.

    Returns:
        Los términos como se escribieron, en orden.
    """
    ordered = sorted(
        keywords,
        key=lambda k: (k.owner_id != owner_id, _HINT_KIND_ORDER[k.kind], k.term.casefold()),
    )
    seen: set[str] = set()
    hints: list[str] = []
    for keyword in ordered:
        if keyword.normalized in seen:
            continue
        seen.add(keyword.normalized)
        hints.append(keyword.term)
    return tuple(hints)
