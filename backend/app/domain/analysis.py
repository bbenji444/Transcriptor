"""El análisis de una transcripción: hallazgos y nivel de interés (F4, ADR-0003).

Busca las palabras del diccionario en cada segmento:

- sin distinguir mayúsculas ni acentos (``normalize_words``: «Cocaína» y
  «cocaina» son lo mismo; la «ñ» se respeta);
- con plurales simples: «kilo» encuentra «kilos» y «cuota», «cuotas»;
- con el artículo de entrada flexible, porque la gente no siempre lo dice
  igual: si después del artículo quedan dos palabras o más, el artículo es
  opcional («el cuerno de chivo» marca «cuerno de chivo»); si queda una
  sola, el artículo puede cambiar por otro determinante o una palabra de
  cantidad («del pollo», «ese pollo», «puros verdes»), y la palabra sola
  cuenta en el número de la clave («pagar cuota», «Sí, patrón»), salvo un
  color o el verbo de «lo …»: «los verdes» no marca «ojos verdes», donde la
  palabra sola es un adjetivo de lo que va antes (``_DETERMINERS``,
  ``_ADJECTIVES``);
- sin encimar: si dos claves caen en las mismas palabras gana la más larga
  («diez kilos» antes que «kilos»).

Cada hallazgo guarda en qué segmento y en qué letras cae, para resaltarlo en
la pantalla y en el reporte, y en qué segundo, para saltar ahí.

Con los hallazgos se calcula el nivel de interés de 0 a 100 por tema y en
total (``interest``). Las cuentas están en las constantes de abajo; son una
decisión de la F4, no una medición: se ajustan cuando Benji las vea con
audios de verdad.

No hace: no lee la base ni llama a la IA (el resumen es otro puerto; lo que
dice la IA se revisa en ``domain/insight.py``).
"""

import math
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from app.domain.dictionary import Keyword
from app.domain.errors import ServiceUnavailableError
from app.domain.transcription import Segment

if TYPE_CHECKING:
    # Solo para la anotación: insight.py importa InterestLabel de aquí.
    from app.domain.insight import AiInsight

# Artículos que pueden ir al inicio de una clave («el pollo», «los verdes»).
# «lo» con una sola palabra después es casi siempre un pronombre y un verbo
# («lo levantamos»).
_LEADING_ARTICLES = frozenset({"el", "la", "los", "las", "lo", "un", "una", "unos", "unas"})
_PRONOUN_ARTICLE = "lo"
# Lo que puede ocupar el lugar del artículo cuando a la clave solo le queda
# una palabra: el artículo pegado a la preposición («del», «al»), otro
# artículo («las verdes»), los demostrativos, los posesivos, «otro» y las
# palabras de cantidad («puros verdes», «muchos verdes», «dos verdes»; sin
# «cuántos», «más» ni «todo», que van con un color de verdad: «más verde»,
# «todo verde»). Son palabras normalizadas (sin acentos), como las de
# ``tokenize``. Las cifras («2 verdes») también cuentan.
_DETERMINERS = _LEADING_ARTICLES | frozenset(
    {
        "del",
        "al",
        "este",
        "esta",
        "estos",
        "estas",
        "ese",
        "esa",
        "esos",
        "esas",
        "aquel",
        "aquella",
        "aquellos",
        "aquellas",
        "mi",
        "mis",
        "tu",
        "tus",
        "su",
        "sus",
        "nuestro",
        "nuestra",
        "nuestros",
        "nuestras",
        "otro",
        "otra",
        "otros",
        "otras",
        "puro",
        "pura",
        "puros",
        "puras",
        "mucho",
        "mucha",
        "muchos",
        "muchas",
        "poco",
        "poca",
        "pocos",
        "pocas",
        "varios",
        "varias",
        "algunos",
        "algunas",
        "tantos",
        "tantas",
        "bastantes",
        "demasiados",
        "demasiadas",
        "dos",
        "tres",
        "cuatro",
        "cinco",
        "seis",
        "siete",
        "ocho",
        "nueve",
        "diez",
    }
)
# Palabras que solas, después de otra, suelen ser un adjetivo de lo que va
# antes y no la clave: «los verdes» (militares) marcaba «ojos verdes» y daba
# Narcotráfico con nivel 39 en 2 de 17 llamadas reales (medido el
# 14/12/2026); «la blanca», igual con «camioneta blanca». Son los colores
# en singular (``_is_color`` reconoce el plural). Una clave de artículo y
# una de estas palabras, o de «lo» y un verbo, solo cuenta sin su artículo
# después de un determinante (``_DETERMINERS``); las demás («el rescate»,
# «la cuota», «el patrón») cuentan también solas, como «pagar cuota» o
# «Sí, patrón» (revisión del 15/12/2026: pedir determinante a todas dejaba
# de marcar 9 de las 12 claves de inicio con artículo).
_ADJECTIVES = frozenset(
    {
        "verde",
        "blanco",
        "blanca",
        "negro",
        "negra",
        "rojo",
        "roja",
        "azul",
        "gris",
        "amarillo",
        "amarilla",
        "morado",
        "morada",
        "guero",
        "guera",
        "prieto",
        "prieta",
    }
)
# Cómo termina el plural de un color: «verdes», «blancas», «azules».
_PLURAL_ENDINGS = ("", "s", "es")
# Desde cuántas palabras después del artículo este se puede quitar sin más:
# dos ya no se confunden con un adjetivo suelto («cuerno de chivo»).
_MIN_WORDS_WITHOUT_ARTICLE = 2
# Plural simple del español: «-es» tras consonante («cargadores») o «-s»
# tras vocal («kilos»). Las palabras de menos de 5 letras se dejan igual
# para no confundir «es», «más» o «tres» con otra cosa.
_MIN_LEN_FOR_ES = 5
_MIN_LEN_FOR_S = 5
_VOWELS = frozenset("aeiou")

# Nivel de interés de un tema: crece con las claves distintas que salen y,
# menos, con las repeticiones; nunca llega a 100 con una sola. Con
# _TOPIC_SCALE = 2: 1 clave → 39, 2 → 63, 3 → 78, 4 → 86.
_TOPIC_SCALE = 2.0
_REPEAT_WEIGHT = 0.5
# El total es el del tema más alto, más un poco por cada tema más que salga.
_EXTRA_TOPIC_BONUS = 5
_MAX_LEVEL = 100
# Cortes para la etiqueta que se muestra (la maqueta dice «ALTO»).
_LOW_FROM = 1
_MEDIUM_FROM = 40
_HIGH_FROM = 70


class InterestLabel(StrEnum):
    """El nivel de interés en palabras."""

    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass(frozen=True, slots=True)
class Token:
    """Una palabra del texto con su lugar en el texto original."""

    word: str
    start: int
    end: int


def _letters(char: str) -> str:
    """Las letras con las que cuenta un carácter («Á» → «a»); vacío si no es letra ni número."""
    letters = []
    for piece in char.casefold():
        base = piece if piece == "ñ" else unicodedata.normalize("NFD", piece)[0]
        if base.isalnum():
            letters.append(base)
    return "".join(letters)


def tokenize(text: str) -> list[Token]:
    """Las palabras del texto normalizadas, con su posición en el original.

    Usa las mismas reglas que ``normalize_words``, pero recuerda dónde empieza
    y termina cada palabra en el texto tal como lo escribió el motor.

    Args:
        text: Lo que dijo alguien en un segmento.

    Returns:
        Las palabras con su inicio y fin (posiciones de ``text``).

    Example:
        >>> [(t.word, t.start, t.end) for t in tokenize("¿Llegó el POLLO?")]
        [('llego', 1, 6), ('el', 7, 9), ('pollo', 10, 15)]
    """
    tokens: list[Token] = []
    current: list[str] = []
    start = 0
    for index, char in enumerate(text):
        # Un acento suelto (texto descompuesto) es parte de la palabra.
        if unicodedata.category(char) == "Mn":
            continue
        letters = _letters(char)
        if letters:
            if not current:
                start = index
            current.append(letters)
        elif current:
            tokens.append(Token("".join(current), start, index))
            current = []
    if current:
        tokens.append(Token("".join(current), start, len(text)))
    return tokens


def stem(word: str) -> str:
    """La palabra sin su plural simple, para que «kilos» encuentre «kilo».

    Args:
        word: Una palabra ya normalizada.

    Returns:
        La palabra en singular si termina en un plural simple; si no, igual.

    Example:
        >>> [stem(w) for w in ("kilos", "cargadores", "cuotas", "tres", "es")]
        ['kilo', 'cargador', 'cuota', 'tres', 'es']
    """
    if len(word) >= _MIN_LEN_FOR_ES and word.endswith("es") and word[-3] not in _VOWELS:
        return word[:-2]
    if len(word) >= _MIN_LEN_FOR_S and word.endswith("s") and word[-2] in _VOWELS:
        return word[:-1]
    return word


@dataclass(frozen=True, slots=True)
class _Pattern:
    """Las palabras (ya sin plural) que marcan una clave.

    ``after``: las palabras con que tiene que ir justo antes en el renglón
    (``None``: con cualquiera o al inicio). ``alone``: si no va después de
    una de ellas, cuenta igual dicha exactamente así (sin cambiar de número),
    en cualquier lugar.
    """

    keyword: Keyword
    words: tuple[str, ...]
    after: frozenset[str] | None = None
    alone: tuple[str, ...] | None = None

    def fits(self, stems: Sequence[str], words: Sequence[str], index: int) -> bool:
        """Si el patrón empieza en la palabra ``index`` del renglón."""
        end = index + len(self.words)
        if tuple(stems[index:end]) != self.words:
            return False
        if self.after is None or (index > 0 and _determines(words[index - 1], self.after)):
            return True
        return self.alone is not None and tuple(words[index:end]) == self.alone


def _determines(word: str, determiners: frozenset[str]) -> bool:
    """Si la palabra puede ocupar el lugar del artículo (un determinante o una cifra)."""
    return word in determiners or word.isdigit()


def _is_color(word: str) -> bool:
    """Si la palabra normalizada es un color, en singular o en plural («verdes», «azules»).

    No usa ``stem``: «verdes» queda en «verd» y «verde» se queda igual.
    """
    return any(word.removesuffix(ending) in _ADJECTIVES for ending in _PLURAL_ENDINGS)


def _patterns(keywords: Iterable[Keyword]) -> list[_Pattern]:
    """Los patrones de cada clave: la clave tal cual y, si empieza con artículo, sin él.

    Sin el artículo, lo que queda vale siempre si tiene dos palabras o más.
    Si es una sola, vale después de un determinante o una palabra de cantidad
    (``_DETERMINERS``: «del pollo», «esos verdes», «puros verdes») y, si no
    es un color (``_ADJECTIVES``) ni el verbo de «lo …», también sola, en
    cualquier lugar, dicha en el número de la clave: «pagar cuota», «Sí,
    patrón». Así «los verdes» no marca «ojos verdes», «lo levantamos» no
    marca «ya levantamos la cosecha» y «el pollo» no marca «¿cuántos
    pollos…?» de un cruce, donde el artículo que falta decía el número.
    """
    patterns: list[_Pattern] = []
    for keyword in keywords:
        said = tuple(keyword.normalized.split())
        words = tuple(stem(w) for w in said)
        if not words:
            continue
        patterns.append(_Pattern(keyword, words))
        if len(words) > 1 and words[0] in _LEADING_ARTICLES:
            rest = words[1:]
            if len(rest) >= _MIN_WORDS_WITHOUT_ARTICLE:
                patterns.append(_Pattern(keyword, rest))
            elif words[0] == _PRONOUN_ARTICLE or _is_color(said[1]):
                patterns.append(_Pattern(keyword, rest, _DETERMINERS))
            else:
                patterns.append(_Pattern(keyword, rest, _DETERMINERS, said[1:]))
    # La más larga primero: «diez kilos» gana a «kilos».
    patterns.sort(key=lambda p: -len(p.words))
    return patterns


@dataclass(frozen=True, slots=True)
class Finding:
    """Una palabra del diccionario dicha en el audio.

    Attributes:
        segment: Posición del segmento en la transcripción (desde 0).
        start: Primera letra del hallazgo en el texto del segmento.
        end: Una después de la última.
        seconds: Segundo del audio en que empieza el segmento.
        keyword_id: La palabra del diccionario.
        topic_id: Su tema.
        term: Como está en el diccionario.
        meaning: Su significado (puede ir vacío).
    """

    segment: int
    start: int
    end: int
    seconds: float
    keyword_id: int
    topic_id: int
    term: str
    meaning: str


def find_keywords(segments: Sequence[Segment], keywords: Iterable[Keyword]) -> list[Finding]:
    """Busca las palabras del diccionario en la transcripción.

    Args:
        segments: La transcripción, en orden.
        keywords: Las palabras que aplican a este audio (del equipo y del dueño).

    Returns:
        Los hallazgos en orden de aparición, sin encimarse.
    """
    patterns = _patterns(keywords)
    findings: list[Finding] = []
    for position, segment in enumerate(segments):
        tokens = tokenize(segment.text)
        words = [t.word for t in tokens]
        stems = [stem(word) for word in words]
        index = 0
        while index < len(tokens):
            match = next((p for p in patterns if p.fits(stems, words, index)), None)
            if match is None:
                index += 1
                continue
            last = tokens[index + len(match.words) - 1]
            findings.append(
                Finding(
                    segment=position,
                    start=tokens[index].start,
                    end=last.end,
                    seconds=segment.start,
                    keyword_id=match.keyword.id,
                    topic_id=match.keyword.topic_id,
                    term=match.keyword.term,
                    meaning=match.keyword.meaning,
                )
            )
            index += len(match.words)
    return findings


@dataclass(frozen=True, slots=True)
class TopicScore:
    """Cuánto toca el audio un tema.

    Attributes:
        topic_id: El tema.
        hits: Cuántas veces salieron sus palabras.
        distinct: Cuántas palabras distintas salieron.
        score: Nivel de 0 a 100.
    """

    topic_id: int
    hits: int
    distinct: int
    score: int


@dataclass(frozen=True, slots=True)
class Interest:
    """El nivel de interés del audio.

    Attributes:
        level: De 0 a 100.
        label: En palabras (ninguno, bajo, medio, alto).
        topics: Los temas que salieron, del más alto al más bajo.
    """

    level: int
    label: InterestLabel
    topics: tuple[TopicScore, ...]


def _topic_score(hits: int, distinct: int) -> int:
    weight = distinct + _REPEAT_WEIGHT * (hits - distinct)
    return round(_MAX_LEVEL * (1 - math.exp(-weight / _TOPIC_SCALE)))


def label_for(level: int) -> InterestLabel:
    """La etiqueta de un nivel.

    Args:
        level: De 0 a 100.

    Returns:
        Ninguno (0), bajo, medio o alto.
    """
    if level >= _HIGH_FROM:
        return InterestLabel.HIGH
    if level >= _MEDIUM_FROM:
        return InterestLabel.MEDIUM
    if level >= _LOW_FROM:
        return InterestLabel.LOW
    return InterestLabel.NONE


def interest(findings: Sequence[Finding]) -> Interest:
    """El nivel de interés por tema y en total.

    Args:
        findings: Los hallazgos del audio.

    Returns:
        El nivel total, su etiqueta y el de cada tema que salió.
    """
    hits: dict[int, int] = {}
    distinct: dict[int, set[int]] = {}
    for finding in findings:
        hits[finding.topic_id] = hits.get(finding.topic_id, 0) + 1
        distinct.setdefault(finding.topic_id, set()).add(finding.keyword_id)
    topics = sorted(
        (
            TopicScore(topic_id, hits[topic_id], len(ids), _topic_score(hits[topic_id], len(ids)))
            for topic_id, ids in distinct.items()
        ),
        key=lambda t: (-t.score, -t.hits, t.topic_id),
    )
    if not topics:
        return Interest(0, InterestLabel.NONE, ())
    level = min(_MAX_LEVEL, topics[0].score + _EXTRA_TOPIC_BONUS * (len(topics) - 1))
    return Interest(level, label_for(level), tuple(topics))


class SummarizerUnavailableError(ServiceUnavailableError):
    """El motor del resumen no respondió o rechazó la llave (se usa el resumen sin IA)."""

    code = "summarizer_unavailable"


@dataclass(frozen=True, slots=True)
class TopicResult:
    """Un tema en el análisis guardado de un audio.

    Lleva nombre y color copiados: si después se borra o cambia el tema, el
    análisis viejo se sigue leyendo igual hasta que se vuelva a analizar.
    """

    topic_id: int | None
    name: str
    color: str
    hits: int
    distinct: int
    score: int


@dataclass(frozen=True, slots=True)
class FindingView:
    """Un hallazgo guardado, con el nombre y el color de su tema."""

    segment: int
    start: int
    end: int
    seconds: float
    term: str
    meaning: str
    topic_id: int | None
    topic_name: str
    color: str


@dataclass(frozen=True, slots=True)
class AudioAnalysis:
    """El análisis de un audio, como se guarda y se muestra.

    Attributes:
        level: Nivel de interés de 0 a 100.
        label: En palabras.
        summary: El resumen.
        summary_engine: Quién lo hizo («extractivo», «claude/…»).
        topics: Los temas que salieron, del más alto al más bajo.
        findings: Los hallazgos en orden.
        analyzed_at: Cuándo (``None`` antes de guardarlo).
        insight: Lo que dijo la IA, ya revisado contra el texto (F7); ``None``
            sin ``SUMMARIZER=openai`` o si la IA falló.
    """

    level: int
    label: InterestLabel
    summary: str
    summary_engine: str
    topics: tuple[TopicResult, ...]
    findings: tuple[FindingView, ...]
    analyzed_at: datetime | None = None
    insight: "AiInsight | None" = None
