"""Juntar el texto de un motor con los hablantes y tiempos de otro (híbrido, F7, ADR-0007).

OpenAI tiene dos modelos que se complementan: gpt-transcribe escribe mejor
(acepta las claves del diccionario como pistas) pero no dice quién habla ni
cuándo; gpt-4o-transcribe-diarize separa a los hablantes con sus tiempos,
pero escribe peor en llamadas telefónicas. El híbrido toma el texto del
primero y lo reparte en las frases del segundo alineando palabra por palabra
(como un ``diff``): cada palabra del texto cae en la frase del diarize donde
está su pareja.

Aquí también viven las cuentas que usan el híbrido y la comparación de
motores:

- ``text_words`` y ``join_words``: las palabras del texto con la seguridad
  del motor, y el texto unido con sus dudas;
- ``merge_turns``: junta las frases seguidas del mismo hablante en turnos;
- ``speaking_shares``: cuánto habla cada quien;
- ``speaker_attribution``: qué parte de las palabras del guion quedó con su
  hablante correcto (la medida del informe de la API).

Lo usan el motor ``adapters/transcription/openai.py`` y los scripts de
comparación. No hace: no llama a ningún motor ni lee archivos.
"""

import itertools
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher

from app.domain.transcription import Doubt, Segment, normalize_words

# Un tramo del diarize que el texto no trae, desde 4 palabras, se conserva:
# gpt-transcribe a veces se salta o corta una frase; un tramo más corto
# suele ser una muletilla que el texto decidió que no se dijo.
ORPHAN_MIN_WORDS = 4
# Con menos de la mitad de coincidencia los dos textos no se parecen (uno
# de los motores se equivocó de audio o alucinó): se usa solo el diarize.
MIN_ALIGNMENT = 0.5
# Un tramo cambiado se alinea por dentro (parecido palabra por palabra) hasta
# 40 000 parejas posibles (~0.34 s medido, 204 × 196 palabras): un tramo más grande es que los
# textos ya no se parecen, y ahí MIN_ALIGNMENT decide.
_INSIDE_MAX_PAIRS = 40_000
# Frases del mismo hablante con una pausa de hasta 1.5 s forman un turno: el
# diarize parte en cada coma y la pantalla se llenaría de renglones cortos.
TURN_GAP_SECONDS = 1.5
# Un turno más largo se parte, para poder saltar a la mitad de un monólogo.
TURN_MAX_SECONDS = 30.0
# Menos de 50 % de seguridad = palabra dudosa (A10: se subraya para revisarla).
DOUBT_BELOW = 0.5
# Con hasta 6 etiquetas se prueban todas las formas de emparejarlas (como el
# script del informe); con más, las combinaciones se disparan y se asignan
# de la pareja más frecuente a la menos.
_EXACT_MAPPING_MAX_LABELS = 6
# Etiqueta de relleno: un hablante de la hipótesis que no es nadie del guion.
_NOBODY = "?"
_WORD = re.compile(r"\S+")
# Prefijo de la llave de una «palabra» que solo es puntuación: así no empata
# con otra puntuación distinta ni con todo lo demás.
_PUNCTUATION_KEY = "\x00"
# Quién habla en un texto sin hablantes (como los demás motores de un hablante).
_ONLY_SPEAKER = "A"


@dataclass(frozen=True, slots=True)
class TextWord:
    """Una palabra del texto con la seguridad del motor (``None`` si no la dio).

    Attributes:
        text: La palabra tal como la escribió el motor (con su puntuación).
        probability: De 0 a 1; ``None`` si el motor no la dio.
    """

    text: str
    probability: float | None = None


@dataclass(frozen=True, slots=True)
class HybridResult:
    """El híbrido armado.

    Attributes:
        segments: Frases con hablante, tiempos, el texto del motor de texto y sus dudas.
        matched_ratio: Parte de las palabras del diarize que encontró su pareja (0 a 1).
        orphan_words: Palabras del diarize que se conservaron porque el texto no las traía.
    """

    segments: tuple[Segment, ...]
    matched_ratio: float
    orphan_words: int


def text_words(text: str, tokens: Sequence[tuple[str, float]] = ()) -> list[TextWord]:
    """Las palabras del texto, con la seguridad del motor si la dio.

    La seguridad de una palabra es la de su ficha menos segura: basta una
    sílaba dudosa para dudar de la palabra.

    Args:
        text: El texto completo del motor.
        tokens: Sus fichas con su ``logprob`` (``include[]=logprobs`` de
            OpenAI). Si no vienen, o juntas no dan exactamente ``text``, las
            palabras quedan sin seguridad.

    Returns:
        Las palabras, en orden.
    """
    spans = [(match.start(), match.end(), match.group()) for match in _WORD.finditer(text)]
    if not tokens or "".join(token for token, _ in tokens) != text:
        return [TextWord(word) for _, _, word in spans]
    lowest: list[float | None] = [None] * len(spans)
    position = 0
    first = 0
    for token, logprob in tokens:
        start, end = position, position + len(token)
        position = end
        if not token.strip():
            continue
        while first < len(spans) and spans[first][1] <= start:
            first += 1
        index = first
        while index < len(spans) and spans[index][0] < end:
            current = lowest[index]
            lowest[index] = logprob if current is None else min(current, logprob)
            index += 1
    return [
        TextWord(word, None if low is None else math.exp(low))
        for (_, _, word), low in zip(spans, lowest, strict=True)
    ]


def _key(word: str) -> str:
    return " ".join(normalize_words(word)) or _PUNCTUATION_KEY + word


def join_words(words: Sequence[TextWord]) -> tuple[str, tuple[Doubt, ...]]:
    """Las palabras unidas por un espacio, con sus dudas en letras de ese texto.

    La usa también el modo «solo texto» del motor, que no pasa por el híbrido.

    Args:
        words: Las palabras, en orden (``text_words``).

    Returns:
        El texto y las palabras con menos de ``DOUBT_BELOW`` de seguridad.
    """
    doubts: list[Doubt] = []
    offset = 0
    for word in words:
        if word.probability is not None and word.probability < DOUBT_BELOW:
            doubts.append(Doubt(offset, offset + len(word.text), word.probability))
        offset += len(word.text) + 1
    return " ".join(word.text for word in words), tuple(doubts)


def _fill_owners(owners: list[int | None]) -> list[int]:
    """Una palabra sin frase toma la del renglón anterior; la primera, la del siguiente."""
    following = next((owner for owner in owners if owner is not None), 0)
    filled: list[int] = []
    for owner in owners:
        current = owner if owner is not None else (filled[-1] if filled else following)
        filled.append(current)
    return filled


def _similarity(left: str, right: str) -> float:
    """Qué tanto se parecen dos llaves de palabra (0 a 1), letra por letra."""
    return SequenceMatcher(a=left, b=right, autojunk=False).ratio()


def _align_inside(
    diar_keys: Sequence[str], text_keys: Sequence[str]
) -> list[tuple[int | None, int | None]]:
    """Empareja por parecido las palabras de un tramo que cambió.

    Es una alineación en orden (como la del ``diff``, pero por parecido y
    no por igualdad): maximiza la suma de parecidos sin cruzar parejas.

    Args:
        diar_keys: Las llaves de las palabras del diarize del tramo.
        text_keys: Las llaves de las palabras del texto del mismo tramo.

    Returns:
        Los pasos en orden: ``(i, j)`` es una pareja, ``(i, None)`` una
        palabra del diarize sin pareja y ``(None, j)`` una del texto sin pareja.
    """
    rows, cols = len(diar_keys), len(text_keys)
    sim = [[_similarity(d, t) for t in text_keys] for d in diar_keys]
    best = [[0.0] * (cols + 1) for _ in range(rows + 1)]
    for i in range(1, rows + 1):
        for j in range(1, cols + 1):
            best[i][j] = max(best[i - 1][j], best[i][j - 1], best[i - 1][j - 1] + sim[i - 1][j - 1])
    steps: list[tuple[int | None, int | None]] = []
    i, j = rows, cols
    while i > 0 or j > 0:
        if (
            i > 0
            and j > 0
            and sim[i - 1][j - 1] > 0
            and (best[i][j] == best[i - 1][j - 1] + sim[i - 1][j - 1])
        ):
            steps.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i > 0 and (j == 0 or best[i][j] == best[i - 1][j]):
            steps.append((i - 1, None))
            i -= 1
        else:
            steps.append((None, j - 1))
            j -= 1
    steps.reverse()
    return steps


def _place_replace(
    diar: Sequence[tuple[int, str]],
    words: Sequence[TextWord],
    diar_keys: Sequence[str],
    text_keys: Sequence[str],
    span: tuple[int, int, int, int],
) -> tuple[list[tuple[int | None, TextWord]], int, int]:
    """Acomoda un tramo que cambió (un «replace» del ``diff``).

    Si el diarize trae ``ORPHAN_MIN_WORDS`` palabras o más de sobra, cada
    palabra del texto va a la frase de su pareja por parecido y las del
    diarize sin pareja se conservan como huérfanas si forman un tramo de
    ``ORPHAN_MIN_WORDS`` o más (la misma regla que un «delete»). Si no, se
    reparte en orden, como siempre.

    Args:
        diar: Las palabras del diarize con el índice de su frase.
        words: Las palabras del texto.
        diar_keys: Las llaves de ``diar``.
        text_keys: Las llaves de ``words``.
        span: El tramo ``(a0, a1, b0, b1)`` del ``diff``.

    Returns:
        Las palabras acomodadas (frase o ``None``), las parejas y las huérfanas.
    """
    a0, a1, b0, b1 = span
    if (a1 - a0) - (b1 - b0) < ORPHAN_MIN_WORDS or (a1 - a0) * (b1 - b0) > _INSIDE_MAX_PAIRS:
        # El tramo que cambió va a las frases del tramo equivalente del
        # diarize; si el texto trae más palabras, las de sobra a la última.
        last = a1 - a0 - 1
        blind: list[tuple[int | None, TextWord]] = [
            (diar[a0 + min(k, last)][0], words[b0 + k]) for k in range(b1 - b0)
        ]
        return blind, min(a1 - a0, b1 - b0), 0
    # El texto se saltó una frase y además escribió distinta una palabra de
    # la orilla: repartir a ciegas tiraría la frase. Se empareja por parecido
    # y lo del diarize que sobra se trata como un «delete».
    placed: list[tuple[int | None, TextWord]] = []
    pairs = orphans = 0
    run: list[int] = []
    for i, j in [*_align_inside(diar_keys[a0:a1], text_keys[b0:b1]), (None, None)]:
        if i is not None and j is None:
            run.append(a0 + i)
            continue
        if len(run) >= ORPHAN_MIN_WORDS:
            orphans += len(run)
            placed.extend((diar[k][0], TextWord(diar[k][1])) for k in run)
        run = []
        if j is None:
            continue
        if i is None:
            placed.append((None, words[b0 + j]))
        else:
            pairs += 1
            placed.append((diar[a0 + i][0], words[b0 + j]))
    return placed, pairs, orphans


def merge_hybrid(phrases: Sequence[Segment], words: Sequence[TextWord]) -> HybridResult:
    """Reparte las palabras del texto en las frases del diarize.

    Args:
        phrases: Las frases del diarize, con hablante y tiempos.
        words: Las palabras del motor de texto (``text_words``).

    Returns:
        Las frases con el texto del motor de texto. Si los dos textos no se
        parecen (menos de ``MIN_ALIGNMENT``), las frases del diarize tal cual.
        Lo que el texto se saltó (un «delete» del ``diff``, o lo que sobra
        del diarize en un tramo cambiado), desde ``ORPHAN_MIN_WORDS``
        palabras, se conserva con las palabras del diarize en su frase.
    """
    diar = [(index, word) for index, phrase in enumerate(phrases) for word in phrase.text.split()]
    if not diar:
        if not words:
            return HybridResult((), 0.0, 0)
        text, doubts = join_words(words)
        return HybridResult((Segment(_ONLY_SPEAKER, 0.0, 0.0, text, doubts),), 0.0, 0)
    if not words:
        return HybridResult(tuple(phrases), 0.0, 0)
    diar_keys = [_key(word) for _, word in diar]
    text_keys = [_key(word.text) for word in words]
    matcher = SequenceMatcher(a=diar_keys, b=text_keys, autojunk=False)
    placed: list[tuple[int | None, TextWord]] = []
    matched = orphans = 0
    for tag, a0, a1, b0, b1 in matcher.get_opcodes():
        if tag == "equal":
            matched += a1 - a0
            placed.extend((diar[a0 + k][0], words[b0 + k]) for k in range(b1 - b0))
        elif tag == "replace":
            inside, pairs, kept = _place_replace(
                diar, words, diar_keys, text_keys, (a0, a1, b0, b1)
            )
            placed.extend(inside)
            matched += pairs
            orphans += kept
        elif tag == "insert":
            placed.extend((None, words[b0 + k]) for k in range(b1 - b0))
        elif a1 - a0 >= ORPHAN_MIN_WORDS:
            orphans += a1 - a0
            placed.extend((diar[a0 + k][0], TextWord(diar[a0 + k][1])) for k in range(a1 - a0))
    ratio = matched / len(diar)
    if ratio < MIN_ALIGNMENT:
        return HybridResult(tuple(phrases), ratio, 0)
    owners = _fill_owners([owner for owner, _ in placed])
    groups: dict[int, list[TextWord]] = {}
    for owner, (_, word) in zip(owners, placed, strict=True):
        groups.setdefault(owner, []).append(word)
    segments: list[Segment] = []
    for index, phrase in enumerate(phrases):
        if index in groups:
            text, doubts = join_words(groups[index])
            segments.append(Segment(phrase.speaker, phrase.start, phrase.end, text, doubts))
    return HybridResult(tuple(segments), ratio, orphans)


def merge_turns(
    segments: Sequence[Segment],
    *,
    max_gap: float = TURN_GAP_SECONDS,
    max_seconds: float = TURN_MAX_SECONDS,
) -> tuple[Segment, ...]:
    """Junta las frases seguidas del mismo hablante en turnos.

    Una frase se pega a la anterior si es del mismo hablante, la pausa entre
    las dos es de hasta ``max_gap`` y el turno no pasa de ``max_seconds``.
    Las dudas de la frase pegada se recorren a su lugar en el texto unido.

    Args:
        segments: Las frases, en orden de tiempo.
        max_gap: Pausa máxima entre frases del mismo turno, en segundos.
        max_seconds: Lo más que dura un turno.

    Returns:
        Los turnos.
    """
    merged: list[Segment] = []
    for segment in segments:
        if merged:
            prev = merged[-1]
            if (
                segment.speaker == prev.speaker
                and segment.start - prev.end <= max_gap
                and segment.end - prev.start <= max_seconds
            ):
                shift = len(prev.text) + 1
                moved = tuple(
                    Doubt(d.start + shift, d.end + shift, d.probability) for d in segment.doubts
                )
                merged[-1] = Segment(
                    prev.speaker,
                    prev.start,
                    max(prev.end, segment.end),
                    f"{prev.text} {segment.text}",
                    prev.doubts + moved,
                )
                continue
        merged.append(segment)
    return tuple(merged)


def speaking_shares(segments: Sequence[Segment]) -> dict[str, float]:
    """Qué parte del tiempo habla cada quien.

    Args:
        segments: Los renglones con su hablante y tiempos.

    Returns:
        De cada hablante, su parte de 0 a 1; vacío si no hay tiempo que repartir.
    """
    totals: dict[str, float] = {}
    for segment in segments:
        totals[segment.speaker] = totals.get(segment.speaker, 0.0) + max(
            0.0, segment.end - segment.start
        )
    whole = sum(totals.values())
    if whole <= 0:
        return {}
    return {speaker: seconds / whole for speaker, seconds in totals.items()}


def _best_hits(counts: dict[tuple[str, str], int], hyp: list[str], ref: list[str]) -> int:
    """Los aciertos con el mejor mapeo de etiquetas de la hipótesis a las del guion."""
    if len(hyp) <= _EXACT_MAPPING_MAX_LABELS:
        best = 0
        for choice in itertools.permutations(ref + [_NOBODY] * len(hyp), len(hyp)):
            hits = sum(counts.get(pair, 0) for pair in zip(hyp, choice, strict=True))
            best = max(best, hits)
        return best
    used_hyp: set[str] = set()
    used_ref: set[str] = set()
    hits = 0
    for (label, truth), count in sorted(counts.items(), key=lambda item: -item[1]):
        if label in used_hyp or truth in used_ref:
            continue
        used_hyp.add(label)
        used_ref.add(truth)
        hits += count
    return hits


def speaker_attribution(reference: Sequence[tuple[str, str]], segments: Sequence[Segment]) -> float:
    """Qué parte de las palabras del guion quedó con su hablante correcto.

    Las letras del motor no tienen por qué coincidir con las del guion (su
    «A» puede ser la «B» del guion): se usa el mapeo que más aciertos da.
    Es el mismo cálculo de ``speaker_accuracy`` del informe de la API.

    Args:
        reference: El guion: pares ``(hablante, texto)``.
        segments: Lo que dio el motor.

    Returns:
        Aciertos entre palabras del guion, de 0 a 1 (0 si el guion no tiene palabras).
    """
    ref = [(word, speaker) for speaker, text in reference for word in normalize_words(text)]
    if not ref:
        return 0.0
    hyp = [(word, s.speaker) for s in segments for word in normalize_words(s.text)]
    matcher = SequenceMatcher(
        a=[word for word, _ in ref], b=[word for word, _ in hyp], autojunk=False
    )
    counts: dict[tuple[str, str], int] = {}
    for block in matcher.get_matching_blocks():
        for k in range(block.size):
            pair = (hyp[block.b + k][1], ref[block.a + k][1])
            counts[pair] = counts.get(pair, 0) + 1
    hyp_labels = sorted({speaker for _, speaker in hyp})
    ref_labels = sorted({speaker for _, speaker in ref})
    return _best_hits(counts, hyp_labels, ref_labels) / len(ref)
