"""Unir los hablantes de un audio largo que el diarize separó por pedazos (F7, ADR-0007).

gpt-4o-transcribe-diarize no acepta más de 1400 s por petición (medido el
14/12/2026), así que un audio más largo se le manda en pedazos que se
enciman unos segundos. Cada pedazo pone sus letras desde «A» sin saber de
los otros: la voz que en uno es «A» en el siguiente puede ser «B». Aquí se
juntan:

- ``map_letters``: qué letra del pedazo siguiente es qué letra del
  anterior, por los segundos que comparten en la zona donde se enciman
  (medido el 14/12/2026: emparejar por tiempo sí sirve;
  ``known_speaker_references`` revolvió las letras);
- ``stitch_pieces``: las frases de todos los pedazos en el tiempo del audio
  completo, sin repetir ni perder las de la zona común (el paso de un pedazo
  al otro va en un hueco donde ninguno de los dos tiene habla) y con las
  letras en orden de aparición.

Lo usa el motor OpenAI (``adapters/transcription/openai.py``). No hace: no
corta el audio ni llama a nadie; tampoco reconoce voces, solo compara
tiempos.
"""

import itertools
import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace

from app.domain.transcription import Segment, relabel_speakers, speaker_label

# Lo mínimo que dos letras tienen que hablar a la vez en la zona común para
# ser la misma voz. Medido el 14/12/2026 con el guion sintético de 21 min:
# con 20 s de zona común las parejas correctas compartieron 3.7 s o más y
# las equivocadas nada.
MIN_SHARED_SECONDS = 2.0
# Con hasta 6 letras se prueban todas las asignaciones (como
# _EXACT_MAPPING_MAX_LABELS de domain/alignment.py); con más, se escoge a lo
# voraz, de la pareja que más comparte a la que menos.
_EXACT_MAX_LETTERS = 6


@dataclass(frozen=True, slots=True)
class DiarizedPiece:
    """Un pedazo del audio con lo que separó el diarize.

    Attributes:
        offset: Segundo del audio completo donde empieza el pedazo.
        overlap: Segundos del inicio que comparte con el pedazo anterior
            (0 en el primero).
        segments: Sus frases, con tiempos relativos al pedazo y las letras
            que les puso el diarize.
    """

    offset: float
    overlap: float
    segments: tuple[Segment, ...]


def _shared_seconds(
    prev: Sequence[Segment], nxt: Sequence[Segment], zone_start: float, zone_end: float
) -> dict[tuple[str, str], float]:
    """Los segundos que habla cada pareja (letra siguiente, letra anterior) dentro de la zona."""
    inside_prev = [s for s in prev if s.end > zone_start and s.start < zone_end]
    shared: dict[tuple[str, str], float] = {}
    for after in nxt:
        if after.end <= zone_start or after.start >= zone_end:
            continue
        for before in inside_prev:
            seconds = min(after.end, before.end, zone_end) - max(
                after.start, before.start, zone_start
            )
            if seconds > 0:
                pair = (after.speaker, before.speaker)
                shared[pair] = shared.get(pair, 0.0) + seconds
    return shared


def _exact(pairs: Mapping[tuple[str, str], float]) -> dict[str, str]:
    """La asignación uno a uno de suma máxima, probando todas."""
    after = sorted({n for n, _ in pairs})
    # None: esa letra se queda sin pareja (recibe una nueva).
    options: list[str | None] = [*sorted({p for _, p in pairs}), *[None] * len(after)]
    best: dict[str, str] = {}
    best_sum = -math.inf
    for choice in itertools.permutations(options, len(after)):
        total = sum(pairs.get((n, p), 0.0) for n, p in zip(after, choice, strict=True) if p)
        if total > best_sum:
            best_sum = total
            best = {n: p for n, p in zip(after, choice, strict=True) if p and (n, p) in pairs}
    return best


def _greedy(pairs: Mapping[tuple[str, str], float]) -> dict[str, str]:
    """De la pareja que más comparte a la que menos, sin repetir letras."""
    chosen: dict[str, str] = {}
    for (after, before), _ in sorted(pairs.items(), key=lambda item: (-item[1], item[0])):
        if after not in chosen and before not in chosen.values():
            chosen[after] = before
    return chosen


def _new_letter(used: Collection[str]) -> str:
    """La primera letra («A», «B»… «A2») que nadie usa."""
    index = 0
    while speaker_label(index) in used:
        index += 1
    return speaker_label(index)


def map_letters(
    prev: Sequence[Segment],
    nxt: Sequence[Segment],
    zone_start: float,
    zone_end: float,
    *,
    min_seconds: float = MIN_SHARED_SECONDS,
) -> dict[str, str]:
    """Qué letra del pedazo anterior le toca a cada letra del siguiente.

    Arma cuántos segundos hablan a la vez cada letra de ``nxt`` y cada una
    de ``prev`` dentro de la zona común, y escoge la asignación uno a uno
    que más segundos junta. Una pareja que comparte menos de
    ``min_seconds`` no se junta: esa letra (y la que no aparece en la zona)
    recibe una nueva que no usa nadie en ``prev``.

    Args:
        prev: Las frases de antes, en el tiempo del audio completo y con
            sus letras definitivas (pueden ser las de todos los pedazos
            anteriores: así las letras nuevas no chocan con ninguna).
        nxt: Las frases del pedazo siguiente, en el tiempo del audio
            completo y con las letras que les puso el diarize.
        zone_start: Segundo donde empieza la zona común.
        zone_end: Segundo donde termina.
        min_seconds: Lo mínimo que tiene que compartir una pareja.

    Returns:
        De cada letra de ``nxt``, su letra en ``prev`` o una nueva.
    """
    shared = _shared_seconds(prev, nxt, zone_start, zone_end)
    pairs = {pair: seconds for pair, seconds in shared.items() if seconds >= min_seconds}
    letters = max(len({n for n, _ in pairs}), len({p for _, p in pairs}))
    chosen = _exact(pairs) if letters <= _EXACT_MAX_LETTERS else _greedy(pairs)
    used = {segment.speaker for segment in prev} | set(chosen.values())
    mapping: dict[str, str] = {}
    for segment in nxt:
        letter = segment.speaker
        if letter in mapping:
            continue
        if letter in chosen:
            mapping[letter] = chosen[letter]
        else:
            mapping[letter] = _new_letter(used)
            used.add(mapping[letter])
    return mapping


def _midpoint(segment: Segment) -> float:
    return (segment.start + segment.end) / 2


def _handover(
    prev: Sequence[Segment], nxt: Sequence[Segment], zone_start: float, zone_end: float
) -> float:
    """Dónde se pasa de un pedazo al siguiente: el centro del hueco más ancho sin habla de los dos.

    Cada diarize parte las frases a su manera (respuestas grabadas del
    14/12/2026: una frase de 3 s en un pedazo eran dos en el otro). En un
    lugar donde ninguno de los dos tiene habla ninguna frase queda partida
    entre los dos pedazos, así que no sale dos veces ni se pierde. Si no hay
    hueco en toda la zona, el paso va donde termina (el corte, que
    ``silence_cuts`` buscó en un silencio).
    """
    spans = sorted(
        (max(s.start, zone_start), min(s.end, zone_end))
        for s in [*prev, *nxt]
        if s.end > zone_start and s.start < zone_end
    )
    widest, handover = 0.0, zone_end
    cursor = zone_start
    for start, end in [*spans, (zone_end, zone_end)]:
        if start - cursor > widest:
            widest, handover = start - cursor, (cursor + start) / 2
        cursor = max(cursor, end)
    return handover


def stitch_pieces(
    pieces: Sequence[DiarizedPiece], *, min_seconds: float = MIN_SHARED_SECONDS
) -> tuple[Segment, ...]:
    """Las frases de todos los pedazos en el tiempo del audio completo, con una sola letra por voz.

    Las letras de cada pedazo se pasan a las del anterior con
    ``map_letters`` en su zona común. El paso de un pedazo al siguiente va
    en el hueco más ancho de la zona común donde ninguno de los dos tiene
    habla (``_handover``): las frases de antes son del pedazo anterior y las
    de después, del siguiente (cada una según su punto medio). Así una frase
    que los dos diarize partieron distinto sale una sola vez y completa. Al
    final las letras se vuelven a nombrar en orden de aparición.

    Args:
        pieces: Los pedazos en orden, cada uno con su desplazamiento, lo que
            comparte con el anterior y sus frases relativas.
        min_seconds: Lo mínimo que tiene que compartir una pareja de letras.

    Returns:
        Las frases, en orden de tiempo.
    """
    absolute = [
        [replace(s, start=s.start + piece.offset, end=s.end + piece.offset) for s in piece.segments]
        for piece in pieces
    ]
    # El paso entre el pedazo i - 1 y el i va en la zona común del i.
    handovers = [
        _handover(absolute[i - 1], absolute[i], piece.offset, piece.offset + piece.overlap)
        for i, piece in enumerate(pieces)
        if i
    ]
    bounds = [-math.inf, *handovers, math.inf]
    placed: list[Segment] = []
    kept: list[Segment] = []
    for index, piece in enumerate(pieces):
        phrases = absolute[index]
        if index:
            zone_start, zone_end = piece.offset, piece.offset + piece.overlap
            mapping = map_letters(placed, phrases, zone_start, zone_end, min_seconds=min_seconds)
            phrases = [replace(s, speaker=mapping[s.speaker]) for s in phrases]
        own_start, own_end = bounds[index], bounds[index + 1]
        kept.extend(s for s in phrases if own_start <= _midpoint(s) < own_end)
        placed.extend(phrases)
    labels = relabel_speakers([segment.speaker for segment in kept])
    return tuple(replace(s, speaker=label) for s, label in zip(kept, labels, strict=True))
