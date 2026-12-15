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
  completo, sin repetir las de la zona común y con las letras en orden de
  aparición.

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


def stitch_pieces(
    pieces: Sequence[DiarizedPiece], *, min_seconds: float = MIN_SHARED_SECONDS
) -> tuple[Segment, ...]:
    """Las frases de todos los pedazos en el tiempo del audio completo, con una sola letra por voz.

    Las letras de cada pedazo se pasan a las del anterior con
    ``map_letters`` en su zona común. Cada frase se queda solo en el pedazo
    «dueño» de su punto medio: el corte entre dos pedazos va a la mitad de
    la zona común, así ninguna frase sale dos veces. Al final las letras se
    vuelven a nombrar en orden de aparición.

    Args:
        pieces: Los pedazos en orden, cada uno con su desplazamiento, lo que
            comparte con el anterior y sus frases relativas.
        min_seconds: Lo mínimo que tiene que compartir una pareja de letras.

    Returns:
        Las frases, en orden de tiempo.
    """
    placed: list[Segment] = []
    kept: list[Segment] = []
    for index, piece in enumerate(pieces):
        absolute = [
            replace(s, start=s.start + piece.offset, end=s.end + piece.offset)
            for s in piece.segments
        ]
        zone_start, zone_end = piece.offset, piece.offset + piece.overlap
        if index:
            mapping = map_letters(placed, absolute, zone_start, zone_end, min_seconds=min_seconds)
            absolute = [replace(s, speaker=mapping[s.speaker]) for s in absolute]
        own_start = zone_start + piece.overlap / 2 if index else -math.inf
        following = pieces[index + 1] if index + 1 < len(pieces) else None
        own_end = following.offset + following.overlap / 2 if following else math.inf
        kept.extend(s for s in absolute if own_start <= _midpoint(s) < own_end)
        placed.extend(absolute)
    labels = relabel_speakers([segment.speaker for segment in kept])
    return tuple(replace(s, speaker=label) for s, label in zip(kept, labels, strict=True))
