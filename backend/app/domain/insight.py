"""Lo que la IA dice de una llamada, ya revisado contra el texto (F7, ADR-0007).

La IA propone (``Proposed*``, tal como llega: sus renglones empiezan en 1);
aquí se descarta lo que no está en la transcripción y queda lo que se guarda
y se muestra (``AiInsight``: los renglones empiezan en 0, como los hallazgos).
Es el «aterrizaje» que impide que la IA meta en el expediente algo que nadie
dijo:

- una cita tiene que estar palabra por palabra (sin acentos ni mayúsculas,
  con ``phrase_found``) en el renglón que dice la IA o en uno vecino, porque
  a veces se equivoca de renglón por uno;
- el papel de un hablante solo vale si su letra existe en la transcripción;
  su apodo, solo con evidencia directa (``alias_said_directly``): otra letra
  lo dice (se dirige a esa persona) o la propia letra se presenta con él
  («soy Beto», «habla el Chato»); un nombre que solo dice la propia letra
  sin presentarse es de otra persona. Sin apodo, su confianza es baja. Si
  la IA dice que es la misma voz que otra letra (``same_as``), esa otra
  letra tiene que existir y no ser la suya;
- un tema vale si su cita aterriza y su término está en la cita o en el
  renglón;
- una clave sugerida además no puede estar ya en el diccionario.

La categoría y la valoración van juntas («ante señales, al menos baja,
nunca ninguna», ``_signals_floor``): si la IA dice «none» pero da un tema
con categoría de delito, la llamada toma la del primero (el más grave), y
si valoró la llamada sin darle categoría, queda en «otro posible delito»;
con una categoría de delito, la valoración es al menos «low».

Lo que no aterriza se cuenta en ``discarded`` para mostrarlo, y por lista
en ``discarded_by_list`` (solo para el log). Un hablante cuya cita no
aterriza se conserva sin cita (y la cita cuenta como descartada). Lo
repetido y lo que pasa de los topes se quita sin contarlo: no es algo que la
IA haya inventado.

Un lugar o una hora que no aterriza pero es el minuto de su renglón (o de
uno vecino), la marca «(00:12)» con que la IA recibe cada renglón, tampoco
es un invento: es un eco del reloj (``clock_echoes``). Se quita sin contarlo
como descartado (medido con llamadas reales el 14/12/2026: en 1 de 9
corridas la IA puso esa marca como hora en cada renglón).

No hace: no llama a la IA ni guarda nada.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from app.domain.analysis import InterestLabel
from app.domain.dictionary import MAX_MEANING_CHARS, MAX_TERM_CHARS, MAX_TERM_WORDS
from app.domain.transcription import Segment, line_clock, normalize_words, phrase_found

# La forma del JSON que se guarda en analyses.insight (migración 0004).
INSIGHT_VERSION = 1
# Topes de lo que se muestra (decisión de la F7): el título cabe en una línea
# de la tarjeta del tema; lo demás, en un párrafo corto.
MAX_SUBJECT_TITLE_CHARS = 80
MAX_SUBJECT_DESCRIPTION_CHARS = 400
MAX_ROLE_DESCRIPTION_CHARS = 120
MAX_ALIAS_CHARS = 60
MAX_REASON_CHARS = 300
# El motivo cuando ``_signals_floor`` sube la valoración de «none» a «low»:
# el de la IA justificaba «none» y se lee junto a «Valoración: Baja»
# (revisión del 15/12/2026). Neutros: sin nombrar cómo se hizo.
RAISED_REASON = "Hay una señal débil: «{term}»."
RAISED_REASON_WITHOUT_TERM = "Hay una señal débil de un posible delito."
# El resumen pide de 3 a 5 oraciones (unas 400 a 800 letras): 1 200 deja
# margen y frena uno desbocado o inducido por lo que se dijo en el audio. El
# motor de Claude lo topaba con MAX_SUMMARY_TOKENS = 600.
MAX_SUMMARY_CHARS = 1200
# El significado de un tema de la IA puede ser más largo que el de una clave
# del diccionario (MAX_MEANING_CHARS): explica el contexto de la llamada.
MAX_TOPIC_MEANING_CHARS = 300
MAX_AI_TOPICS = 12
MAX_CODE_SUGGESTIONS = 10
MAX_MENTIONS = 10  # por lista (lugares, horas)
MAX_QUOTE_WORDS = 40  # una cita más larga no es una cita
QUOTE_NEIGHBORS = 1  # la IA a veces se equivoca de renglón por uno
_ELLIPSIS = "…"
# Las listas de la propuesta donde algo se puede descartar, en el orden del
# desglose del log «Análisis con IA revisado» (en category y ai_level, un
# valor que no existe).
DISCARD_LISTS = (
    "category",
    "ai_level",
    "speakers",
    "topics",
    "code_suggestions",
    "places",
    "times",
)
# La forma de la marca de un renglón («00:12», «1:00:12»), como la escribe
# line_clock; con o sin los paréntesis con que la recibe la IA.
_CLOCK_SHAPE = re.compile(r"\(?(?:\d{1,2}:)?\d{1,2}:\d{2}\)?")
# Lo que dice quien se presenta justo antes de su nombre, ya normalizado
# («soy Beto», «soy yo, Lupe», «habla el Chato», «aquí el Flaco», «me llamo
# Toño», «mi nombre es…», «le atiende Leti»). Sin eso, un nombre que solo
# dice la propia letra es de a quien le habla o de quien habla. Medido con
# 17 llamadas reales el 14/12/2026: de 10 apodos guardados, la regla quita
# 3 (2 que la letra le decía a la otra persona y 1 dicho en tercera persona)
# y deja 7. «llamo» solo con «me» antes (revisión del 15/12/2026): «ahorita
# te llamo, Beto» se despide de Beto.
_INTRODUCTIONS = (
    ("soy",),
    ("soy", "yo"),
    ("habla",),
    ("aqui",),
    ("me", "llamo"),
    ("nombre", "es"),
    ("atiende",),
)
# «Aquí» presenta solo si el nombre va justo después, sin pausa, y cierra la
# frase («Aquí el Flaco.», «Aquí Beto, ¿qué onda?»): «Aquí, Chuy, ya
# llegamos» le habla a Chuy y «Aquí Chuy dice que sí» habla de alguien que
# está al lado (revisión del 15/12/2026).
_HERE = ("aqui",)
# El artículo que puede ir entre la presentación y el apodo («habla el Chato»).
_ALIAS_ARTICLES = frozenset({"el", "la"})


class CrimeCategory(StrEnum):
    """La categoría de la conversación o de un tema (la que propone la IA)."""

    DRUG_TRAFFICKING = "drug_trafficking"
    EXTORTION_KIDNAPPING = "extortion_kidnapping"
    HOMICIDE_WEAPONS = "homicide_weapons"
    LAUNDERING_FRAUD = "laundering_fraud"
    FUEL_THEFT = "fuel_theft"
    HUMAN_TRAFFICKING = "human_trafficking"
    CORRUPTION = "corruption"
    OTHER_CRIME = "other_crime"
    NONE = "none"


class SpeakerRole(StrEnum):
    """El papel de una voz en la llamada."""

    CALLER = "caller"
    CALLEE = "callee"
    PARTICIPANT = "participant"
    UNKNOWN = "unknown"


class Confidence(StrEnum):
    """Qué tan segura está la IA de lo que dice."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


# --- Lo que propone la IA (tal como llega; «segment» empieza en 1) ---


@dataclass(frozen=True, slots=True)
class ProposedEvidence:
    """Una cita que da la IA: el renglón (desde 1) y el texto copiado."""

    segment: int
    quote: str


@dataclass(frozen=True, slots=True)
class ProposedSpeaker:
    """El papel de una voz según la IA (``same_as``: otra letra que cree que es la misma voz)."""

    label: str
    role: str
    description: str
    alias: str | None
    alias_confidence: str
    evidence: ProposedEvidence
    same_as: str | None = None


@dataclass(frozen=True, slots=True)
class ProposedTopic:
    """Un tema de interés o una clave sugerida (tienen la misma forma)."""

    category: str
    term: str
    meaning: str
    confidence: str
    evidence: ProposedEvidence


@dataclass(frozen=True, slots=True)
class ProposedMention:
    """Un lugar o una hora mencionados, con su renglón (desde 1)."""

    text: str
    segment: int


@dataclass(frozen=True, slots=True)
class ProposedInsight:
    """Todo lo que propone la IA de una llamada, todavía sin revisar."""

    subject_title: str
    subject_description: str
    category: str
    ai_level: str
    ai_level_reason: str
    speakers: tuple[ProposedSpeaker, ...]
    topics: tuple[ProposedTopic, ...]
    code_suggestions: tuple[ProposedTopic, ...]
    places: tuple[ProposedMention, ...]
    times: tuple[ProposedMention, ...]


# --- Lo que se guarda y se muestra («segment» empieza en 0, como los hallazgos) ---


@dataclass(frozen=True, slots=True)
class Evidence:
    """Una cita que sí está en la transcripción.

    Attributes:
        segment: El renglón donde está (desde 0).
        seconds: El inicio de ese renglón, para saltar ahí.
        quote: La cita, como la copió la IA.
    """

    segment: int
    seconds: float
    quote: str


@dataclass(frozen=True, slots=True)
class ConversationSubject:
    """El tema de la conversación: un título corto y una explicación."""

    title: str
    description: str


@dataclass(frozen=True, slots=True)
class SpeakerProfile:
    """El papel de una voz, revisado (sin cita si la de la IA no aterrizó).

    ``same_as`` es otra letra de la transcripción que, según la IA, es
    posiblemente la misma voz (el diarize la partió); ``None`` si no.
    """

    label: str
    role: SpeakerRole
    description: str
    alias: str | None
    alias_confidence: Confidence
    evidence: Evidence | None
    same_as: str | None = None


@dataclass(frozen=True, slots=True)
class AiTopic:
    """Un tema de interés o una clave sugerida, con su cita revisada."""

    category: CrimeCategory
    term: str
    meaning: str
    confidence: Confidence
    evidence: Evidence


@dataclass(frozen=True, slots=True)
class Mention:
    """Un lugar o una hora que sí se dijeron, con su renglón (desde 0) y su segundo."""

    text: str
    segment: int
    seconds: float


@dataclass(frozen=True, slots=True)
class AiInsight:
    """Lo que la IA dijo de la llamada, ya revisado contra el texto.

    Attributes:
        version: La forma del JSON guardado (``INSIGHT_VERSION``).
        subject: El tema de la conversación (título vacío si la IA no lo dijo).
        category: La categoría principal.
        ai_level: La valoración propia de la IA (misma escala que el nivel del
            diccionario, otra fuente).
        ai_level_reason: Por qué.
        speakers: El papel de cada letra, en orden de letra.
        topics: Los temas de interés, de lo más grave a lo menos.
        code_suggestions: Posibles claves que no están en el diccionario.
        places: Los lugares mencionados.
        times: Las fechas u horas mencionadas.
        discarded: Datos de la IA que no se pudieron aterrizar.
        clock_echoes: Lugares u horas que eran el minuto de su renglón (no
            cuentan en ``discarded``). No se guarda: solo va al log.
        discarded_by_list: ``discarded`` desglosado por lista
            (``DISCARD_LISTS``, en ese orden). No se guarda: solo va al log.
    """

    version: int
    subject: ConversationSubject
    category: CrimeCategory
    ai_level: InterestLabel
    ai_level_reason: str
    speakers: tuple[SpeakerProfile, ...]
    topics: tuple[AiTopic, ...]
    code_suggestions: tuple[AiTopic, ...]
    places: tuple[Mention, ...]
    times: tuple[Mention, ...]
    discarded: int
    clock_echoes: int = 0
    discarded_by_list: tuple[tuple[str, int], ...] = ()


def clip(text: str, limit: int) -> str:
    """El texto en una línea, cortado en palabra con «…» si pasa del tope.

    Args:
        text: Lo que escribió la IA.
        limit: Cuántas letras caben como máximo (con el «…»).

    Returns:
        El texto sin espacios repetidos ni en las orillas, de ``limit`` letras o menos.

    Example:
        >>> clip("  Entrega   de diez kilos en la bodega ", 20)
        'Entrega de diez…'
    """
    clean = " ".join(text.split())
    if len(clean) <= limit:
        return clean
    cut = clean.rfind(" ", 0, limit - 1)
    if cut <= 0:
        cut = limit - 1
    return clean[:cut].rstrip() + _ELLIPSIS


def locate_evidence(evidence: ProposedEvidence, segments: Sequence[Segment]) -> Evidence | None:
    """Busca una cita de la IA en su renglón o en uno vecino.

    Es la regla del aterrizaje para cada cita; ``scripts/evaluar_ia.py`` la
    usa también para contar cuántas citas aterrizan antes de descartar.

    Args:
        evidence: La cita y su renglón como los dice la IA (desde 1).
        segments: La transcripción, en orden.

    Returns:
        La cita con su renglón (desde 0) y su segundo, o ``None`` si no está
        en el texto o no es una cita (vacía o de más de ``MAX_QUOTE_WORDS``
        palabras).
    """
    quote = evidence.quote
    if not 1 <= len(normalize_words(quote)) <= MAX_QUOTE_WORDS:
        return None
    index = evidence.segment - 1
    candidates = [index]
    for distance in range(1, QUOTE_NEIGHBORS + 1):
        candidates += [index - distance, index + distance]
    for position in candidates:
        if 0 <= position < len(segments) and phrase_found(quote, segments[position].text):
            return Evidence(position, segments[position].start, quote.strip())
    return None


def is_clock_echo(mention: ProposedMention, segments: Sequence[Segment]) -> bool:
    """Si una mención es la marca de su renglón (o de uno vecino) y no algo dicho.

    Cada renglón llega a la IA con el minuto en que empieza («[4] (00:12) A:
    …»), y a veces la IA lo copia como si fuera una hora mencionada.

    Args:
        mention: El lugar o la hora como lo dice la IA (renglón desde 1).
        segments: La transcripción, en orden.

    Returns:
        ``True`` si el texto tiene forma de reloj y es ``line_clock`` del
        renglón que dice la IA o de uno a ``QUOTE_NEIGHBORS`` de distancia.
    """
    text = mention.text.strip()
    if not _CLOCK_SHAPE.fullmatch(text):
        return False
    clock = text.strip("()")
    index = mention.segment - 1
    return any(
        0 <= position < len(segments) and line_clock(segments[position].start) == clock
        for position in range(index - QUOTE_NEIGHBORS, index + QUOTE_NEIGHBORS + 1)
    )


def _key(text: str) -> str:
    return " ".join(normalize_words(text))


def _words_and_pauses(text: str) -> tuple[list[str], list[bool]]:
    """Las palabras normalizadas y, de cada una, si después hay puntuación o se acaba el texto.

    Las palabras son las mismas de ``normalize_words``: el texto se parte
    por espacios y cada pedazo se normaliza aparte.
    """
    words: list[str] = []
    pauses: list[bool] = []
    for chunk in text.split():
        found = normalize_words(chunk)
        if pauses and not chunk[0].isalnum():
            pauses[-1] = True
        if not found:
            continue
        words.extend(found)
        # Dentro de un pedazo, lo que separa dos palabras es puntuación.
        pauses.extend([True] * (len(found) - 1))
        pauses.append(not chunk[-1].isalnum())
    if pauses:
        pauses[-1] = True
    return words, pauses


def _introduces(words: Sequence[str], pauses: Sequence[bool], start: int, size: int) -> bool:
    """Si las palabras antes de ``start`` presentan el apodo de ``size`` palabras.

    «soy», «habla el», «me llamo»…; «aquí», solo pegado al apodo y con el
    apodo al final de la frase (``_HERE``).
    """
    before = list(words[:start])
    if words[start] not in _ALIAS_ARTICLES and before and before[-1] in _ALIAS_ARTICLES:
        before.pop()
    for intro in _INTRODUCTIONS:
        if len(before) < len(intro) or tuple(before[-len(intro) :]) != intro:
            continue
        if intro != _HERE:
            return True
        joined = not any(pauses[len(before) - 1 : start])
        if joined and pauses[start + size - 1]:
            return True
    return False


def alias_said_directly(alias: str, label: str, segments: Sequence[Segment]) -> bool:
    """Si hay evidencia directa de que ``alias`` es el apodo de la letra ``label``.

    Vale si otra letra lo dice (le habla a esa persona o habla de ella)
    sin que sea su propia presentación, o si la propia letra se presenta
    con él («soy Beto», «habla el Chato», «me llamo Toño», «Aquí el
    Flaco.»). Un nombre que la propia letra dice sin presentarse es de otra
    persona: «ahorita te llamo, Beto», «Aquí, Chuy, ya llegamos» o «Aquí
    Chuy dice que sí».

    Args:
        alias: El apodo que propone la IA.
        label: La letra a la que se lo pone.
        segments: La transcripción, en orden.

    Returns:
        ``True`` si algún renglón lo respalda; ``False`` si no o si el apodo
        no tiene palabras.

    Example:
        >>> said = (Segment("A", 0, 1, "¿Qué onda, Chuy?"), Segment("B", 1, 2, "Soy Beto."))
        >>> alias_said_directly("Chuy", "B", said), alias_said_directly("Chuy", "A", said)
        (True, False)
        >>> alias_said_directly("Beto", "B", said)
        True
    """
    target = normalize_words(alias)
    if not target:
        return False
    size = len(target)
    for segment in segments:
        words, pauses = _words_and_pauses(segment.text)
        starts = [i for i in range(len(words) - size + 1) if words[i : i + size] == target]
        if not starts:
            continue
        introduced = any(_introduces(words, pauses, start, size) for start in starts)
        if (segment.speaker == label) == introduced:
            return True
    return False


def _signals_floor(
    category: CrimeCategory, level: InterestLabel, topics: Sequence[AiTopic], reason: str
) -> tuple[CrimeCategory, InterestLabel, str]:
    """La categoría y la valoración, juntas: ante señales, al menos baja, nunca ninguna.

    Medido el 14/12/2026: en 1 de 17 llamadas reales y en 1 de 15 guiones
    la IA valoró «low» y dejó la categoría en «none».

    Si la valoración sube de «none» a «low», el motivo de la IA (que
    justificaba «none» y se muestra junto a la valoración) cambia por uno
    neutro que concuerde: la señal del primer tema de delito o, sin tema,
    una señal de posible delito (revisión del 15/12/2026).

    Args:
        category: La categoría que dio la IA (ya revisada).
        level: La valoración que dio la IA (ya revisada).
        topics: Los temas que aterrizaron, de lo más grave a lo menos.
        reason: El motivo de la valoración que dio la IA.

    Returns:
        La categoría (la del primer tema de delito, u «otro posible delito»
        si la IA valoró la llamada sin darle categoría), la valoración (al
        menos «low» con una categoría de delito) y su motivo. Sin señales,
        los mismos.
    """
    flagged = next((t for t in topics if t.category is not CrimeCategory.NONE), None)
    if category is CrimeCategory.NONE:
        if flagged is not None:
            category = flagged.category
        elif level is not InterestLabel.NONE:
            category = CrimeCategory.OTHER_CRIME
    if category is not CrimeCategory.NONE and level is InterestLabel.NONE:
        level = InterestLabel.LOW
        reason = (
            RAISED_REASON.format(term=flagged.term)
            if flagged is not None
            else RAISED_REASON_WITHOUT_TERM
        )
    return category, level, reason


class _Grounder:
    """Revisa una propuesta contra los renglones y cuenta lo que descarta."""

    def __init__(self, segments: Sequence[Segment]) -> None:
        self.segments = segments
        self.by_list = dict.fromkeys(DISCARD_LISTS, 0)
        self.clock_echoes = 0

    @property
    def discarded(self) -> int:
        return sum(self.by_list.values())

    def drop(self, kind: str) -> None:
        """Cuenta un dato descartado de la lista ``kind`` (una de ``DISCARD_LISTS``)."""
        self.by_list[kind] += 1

    def locate(self, evidence: ProposedEvidence) -> Evidence | None:
        """La cita en su renglón o en uno vecino; ``None`` si no está o no es una cita."""
        return locate_evidence(evidence, self.segments)

    def category(self, value: str) -> CrimeCategory:
        try:
            return CrimeCategory(value)
        except ValueError:
            self.drop("category")
            return CrimeCategory.OTHER_CRIME

    def level(self, value: str) -> InterestLabel:
        try:
            return InterestLabel(value)
        except ValueError:
            self.drop("ai_level")
            return InterestLabel.NONE

    def speakers(self, proposed: Iterable[ProposedSpeaker]) -> tuple[SpeakerProfile, ...]:
        labels = {s.speaker for s in self.segments}
        profiles: dict[str, SpeakerProfile] = {}
        for speaker in proposed:
            label = speaker.label.strip()
            if label not in labels:
                self.drop("speakers")
                continue
            if label in profiles:
                continue
            alias = " ".join((speaker.alias or "").split())[:MAX_ALIAS_CHARS].strip() or None
            if alias is not None and not alias_said_directly(alias, label, self.segments):
                self.drop("speakers")
                alias = None
            evidence = self.locate(speaker.evidence)
            if evidence is None:
                self.drop("speakers")
            same_as = (speaker.same_as or "").strip() or None
            if same_as is not None and (same_as == label or same_as not in labels):
                self.drop("speakers")
                same_as = None
            profiles[label] = SpeakerProfile(
                label=label,
                role=_enum(SpeakerRole, speaker.role, SpeakerRole.UNKNOWN),
                description=clip(speaker.description, MAX_ROLE_DESCRIPTION_CHARS),
                alias=alias,
                # Sin apodo no hay de qué estar seguro.
                alias_confidence=(
                    _enum(Confidence, speaker.alias_confidence, Confidence.LOW)
                    if alias is not None
                    else Confidence.LOW
                ),
                evidence=evidence,
                same_as=same_as,
            )
        return tuple(profiles[label] for label in sorted(profiles))

    def topics(
        self, proposed: Iterable[ProposedTopic], *, meaning_chars: int, kind: str = "topics"
    ) -> list[AiTopic]:
        """Los temas que aterrizan, sin repetir por (término, renglón), en el orden de la IA.

        Lo que no aterriza cuenta como descartado de la lista ``kind``.
        """
        topics: list[AiTopic] = []
        seen: set[tuple[str, int]] = set()
        for topic in proposed:
            evidence = self.locate(topic.evidence)
            term = " ".join(topic.term.split())
            if evidence is None or not (
                phrase_found(term, evidence.quote)
                or phrase_found(term, self.segments[evidence.segment].text)
            ):
                self.drop(kind)
                continue
            key = (_key(term), evidence.segment)
            if key in seen:
                continue
            seen.add(key)
            topics.append(
                AiTopic(
                    category=_enum(CrimeCategory, topic.category, CrimeCategory.OTHER_CRIME),
                    term=term,
                    meaning=clip(topic.meaning, meaning_chars),
                    confidence=_enum(Confidence, topic.confidence, Confidence.LOW),
                    evidence=evidence,
                )
            )
        return topics

    def suggestions(
        self, proposed: Iterable[ProposedTopic], known_terms: Iterable[str]
    ) -> tuple[AiTopic, ...]:
        """Las claves sugeridas que aterrizan, no están en el diccionario y caben en él.

        Una sola vez cada clave (la primera que dio la IA): ``topics`` deja
        pasar la misma con citas de dos renglones, y cada sugerencia es una
        entrada del diccionario. La repetida no cuenta como descartada.
        """
        known = {_key(term) for term in known_terms}
        kept: list[AiTopic] = []
        seen: set[str] = set()
        for topic in self.topics(
            proposed, meaning_chars=MAX_MEANING_CHARS, kind="code_suggestions"
        ):
            if _key(topic.term) in seen:
                continue
            if (
                _key(topic.term) in known
                or len(topic.term) > MAX_TERM_CHARS
                or len(normalize_words(topic.term)) > MAX_TERM_WORDS
            ):
                self.drop("code_suggestions")
                continue
            seen.add(_key(topic.term))
            kept.append(topic)
        return tuple(kept[:MAX_CODE_SUGGESTIONS])

    def mentions(self, proposed: Iterable[ProposedMention], kind: str) -> tuple[Mention, ...]:
        """Los lugares u horas que sí se dijeron, sin repetir, hasta ``MAX_MENTIONS``.

        Un eco del reloj (``is_clock_echo``) se quita y se cuenta aparte; lo
        demás que no aterriza cuenta como descartado de la lista ``kind``.
        """
        mentions: list[Mention] = []
        seen: set[tuple[str, int]] = set()
        for mention in proposed:
            evidence = self.locate(ProposedEvidence(mention.segment, mention.text))
            if evidence is None:
                if is_clock_echo(mention, self.segments):
                    self.clock_echoes += 1
                else:
                    self.drop(kind)
                continue
            key = (_key(evidence.quote), evidence.segment)
            if key in seen:
                continue
            seen.add(key)
            mentions.append(Mention(evidence.quote, evidence.segment, evidence.seconds))
        return tuple(mentions[:MAX_MENTIONS])


def _enum[E: StrEnum](kind: type[E], value: str, default: E) -> E:
    try:
        return kind(value)
    except ValueError:
        return default


def ground_insight(
    proposal: ProposedInsight, segments: Sequence[Segment], known_terms: Iterable[str]
) -> AiInsight:
    """Revisa lo que propone la IA contra la transcripción (el «aterrizaje»).

    Args:
        proposal: Lo que respondió la IA.
        segments: La transcripción que analizó, en orden.
        known_terms: Las palabras del diccionario que aplican al audio (para no
            sugerir las que ya están).

    Returns:
        Solo lo que está en el texto, con los topes aplicados, la cuenta de
        lo descartado (en total y por lista) y la de los ecos del reloj.
    """
    grounder = _Grounder(segments)
    category = grounder.category(proposal.category)
    ai_level = grounder.level(proposal.ai_level)
    speakers = grounder.speakers(proposal.speakers)
    topics = grounder.topics(proposal.topics, meaning_chars=MAX_TOPIC_MEANING_CHARS)
    suggestions = grounder.suggestions(proposal.code_suggestions, known_terms)
    places = grounder.mentions(proposal.places, "places")
    times = grounder.mentions(proposal.times, "times")
    category, ai_level, reason = _signals_floor(
        category, ai_level, topics, proposal.ai_level_reason
    )
    return AiInsight(
        version=INSIGHT_VERSION,
        subject=ConversationSubject(
            title=clip(proposal.subject_title, MAX_SUBJECT_TITLE_CHARS),
            description=clip(proposal.subject_description, MAX_SUBJECT_DESCRIPTION_CHARS),
        ),
        category=category,
        ai_level=ai_level,
        ai_level_reason=clip(reason, MAX_REASON_CHARS),
        speakers=speakers,
        topics=tuple(topics[:MAX_AI_TOPICS]),
        code_suggestions=suggestions,
        places=places,
        times=times,
        discarded=grounder.discarded,
        clock_echoes=grounder.clock_echoes,
        discarded_by_list=tuple(grounder.by_list.items()),
    )
