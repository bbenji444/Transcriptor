"""Lo que el diccionario aprende de los audios ya analizados (F9, ADR-0014).

Dos cosas, sin volver a analizar nada ni llamar a ningún servicio:

- **cuántos audios** traen cada palabra del diccionario (``KeywordUsage``),
  para que se vea cuáles sirven y cuáles nunca han salido;
- las **claves sugeridas**: las posibles claves que el análisis de cada
  audio dejó anotadas (``code_suggestions``) y que nadie ha pasado al
  diccionario, juntas en una sola bandeja para aceptarlas o descartarlas
  con un clic en vez de escribirlas a mano (Benji, 22/12/2026: «la gente
  tiene que poner muchas palabras de manera manual»).

Dos sugerencias son la misma si se escriben igual sin contar mayúsculas,
acentos ni signos (``normalized_term``, como en el diccionario).

Lo usa ``DictionaryInsightsView``. No hace: no lee la base ni decide quién
ve qué (eso lo hace la seguridad por filas al leer los audios).
"""

from collections.abc import Iterable
from dataclasses import dataclass

from app.domain.dictionary import normalized_term

# Cuántas sugerencias se mandan a la bandeja: las que caben en una pantalla
# sin volverla otra lista que revisar (decisión de la F9).
MAX_SUGGESTIONS = 30


@dataclass(frozen=True, slots=True)
class KeywordUsage:
    """En cuántos audios salió una palabra de un tema."""

    topic_id: int
    term: str
    audios: int


@dataclass(frozen=True, slots=True)
class RawSuggestion:
    """Una posible clave como quedó anotada en el análisis de un audio."""

    audio_id: int
    term: str
    meaning: str


@dataclass(frozen=True, slots=True)
class Suggestion:
    """Una clave sugerida, ya junta con sus repeticiones.

    Attributes:
        term: Como salió en el audio más reciente.
        normalized: Sin mayúsculas, acentos ni signos.
        meaning: Lo que podría significar (puede ir vacío).
        audios: En cuántos audios distintos salió.
        audio_id: El audio más reciente donde salió, para ir a escucharla.
    """

    term: str
    normalized: str
    meaning: str
    audios: int
    audio_id: int


def collect_suggestions(
    raw: Iterable[RawSuggestion], known: frozenset[str], dismissed: frozenset[str]
) -> list[Suggestion]:
    """Junta las sugerencias repetidas y quita las que ya no hacen falta.

    Args:
        raw: Las anotadas en los audios, de la más reciente a la más vieja.
        known: Formas normalizadas que ya están en el diccionario que ve la persona.
        dismissed: Formas normalizadas que la persona descartó.

    Returns:
        Hasta ``MAX_SUGGESTIONS``, primero las que salen en más audios y,
        a igual cuenta, por orden alfabético.
    """
    first: dict[str, RawSuggestion] = {}
    audios: dict[str, set[int]] = {}
    for item in raw:
        normalized = normalized_term(item.term)
        if not normalized or normalized in known or normalized in dismissed:
            continue
        first.setdefault(normalized, item)
        audios.setdefault(normalized, set()).add(item.audio_id)
    found = [
        Suggestion(
            term=item.term.strip(),
            normalized=normalized,
            meaning=item.meaning.strip(),
            audios=len(audios[normalized]),
            audio_id=item.audio_id,
        )
        for normalized, item in first.items()
    ]
    found.sort(key=lambda s: (-s.audios, s.normalized))
    return found[:MAX_SUGGESTIONS]
