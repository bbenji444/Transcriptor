"""Voces dudosas: letras que pueden ser un corte de la máquina (F7, 14/12/2026).

El diarize de OpenAI separa a los hablantes con letras, y a veces le pone
una letra nueva a un pedazo muy corto de otra voz: una llamada de 60 s entre
dos personas salió con 4 letras. Aquí se marca qué letras son dudosas para
avisarle a la IA (``adapters/analysis/insight_prompt.user_text``), que puede
decir con ``same_as`` que una es la misma voz que otra.

Una letra es dudosa si hay 3 letras o más, no es de las 2 con más tiempo y
tiene 2 renglones o menos, o menos del 5 % del tiempo.

Además, un suavizado mínimo (``smooth_doubtful``): un pedazo de hasta 1 s y
2 palabras de una letra dudosa, entre dos renglones de la misma letra, toma
esa letra (era una pregunta partida, no otra persona).

Lo usan el prompt del analista (las marca) y el motor OpenAI (suaviza las
frases del diarize). No hace: no junta letras enteras ni toca una voz
principal; lo demás de una letra dudosa se queda como está, para que lo
juzgue la IA (``same_as``).
"""

from collections.abc import Sequence
from dataclasses import replace

from app.domain.alignment import merge_turns, speaking_shares
from app.domain.transcription import Segment, relabel_speakers

# Las constantes se midieron con llamadas reales el 14/12/2026: marcan B y D
# en una llamada de 60 s, A en otra de 6 min y nada en 6 llamadas de 2 voces.
# Con 2 letras es una llamada normal: ninguna es dudosa.
DOUBT_MIN_SPEAKERS = 3
# Las 2 voces con más tiempo son las de la llamada: nunca son dudosas.
MAIN_SPEAKERS = 2
# Fuera de esas 2, es dudosa la que tiene hasta 2 renglones…
DOUBT_MAX_LINES = 2
# …o menos del 5 % del tiempo de habla.
DOUBT_MAX_SHARE = 0.05
# Suavizado: en la llamada de 60 s medida el 14/12/2026, el pedazo de la letra
# dudosa duraba 0.4 s con 2 palabras, en medio de una pregunta. Con estos
# topes, en las llamadas reales medidas solo cambia ese pedazo.
SMOOTH_MAX_SECONDS = 1.0
SMOOTH_MAX_WORDS = 2


def doubtful_speakers(segments: Sequence[Segment]) -> frozenset[str]:
    """Las letras que hablan tan poco que pueden ser un corte de otra voz.

    Args:
        segments: La transcripción, en orden (un renglón por turno).

    Returns:
        Las letras dudosas; vacío con menos de ``DOUBT_MIN_SPEAKERS`` letras.
        Las principales son las ``MAIN_SPEAKERS`` con más tiempo (con más
        renglones si empatan, y si no, las primeras en hablar). Sin tiempo de
        habla (renglones de 0 s) solo cuentan los renglones.
    """
    lines: dict[str, int] = {}
    for segment in segments:
        lines[segment.speaker] = lines.get(segment.speaker, 0) + 1
    if len(lines) < DOUBT_MIN_SPEAKERS:
        return frozenset()
    shares = speaking_shares(segments)
    # sorted es estable: con el mismo tiempo y los mismos renglones queda el
    # orden de aparición.
    ranked = sorted(lines, key=lambda speaker: (-shares.get(speaker, 0.0), -lines[speaker]))
    main = set(ranked[:MAIN_SPEAKERS])
    return frozenset(
        speaker
        for speaker in lines
        if speaker not in main
        and (
            lines[speaker] <= DOUBT_MAX_LINES
            or (bool(shares) and shares.get(speaker, 0.0) < DOUBT_MAX_SHARE)
        )
    )


def smooth_doubtful(phrases: Sequence[Segment]) -> tuple[Segment, ...]:
    """Le da su letra a un pedazo corto de una voz dudosa entre dos de otra voz.

    Un tramo de frases seguidas de una letra dudosa (``doubtful_speakers``
    de los renglones que forman) toma la letra de sus vecinos si:

    - antes y después hay la misma letra;
    - dura hasta ``SMOOTH_MAX_SECONDS``;
    - tiene hasta ``SMOOTH_MAX_WORDS`` palabras.

    Luego las letras se vuelven a nombrar en orden de aparición, para que no
    quede un hueco («A, C» en lugar de «A, B»). La unión de turnos
    (``merge_turns``) junta después el pedazo con sus vecinos.

    Args:
        phrases: Las frases del diarize, en orden de tiempo, con su letra.

    Returns:
        Las mismas frases, con los mismos tiempos y el mismo texto; solo
        cambia la letra de los pedazos suavizados. Si no hay ninguno, las
        frases tal cual.
    """
    doubtful = doubtful_speakers(merge_turns(phrases))
    if not doubtful:
        return tuple(phrases)
    runs = _runs(phrases)
    speakers = [phrase.speaker for phrase in phrases]
    changed = False
    for before, (first, last), after in zip(runs, runs[1:], runs[2:], strict=False):
        letter = phrases[first].speaker
        neighbour = phrases[before[0]].speaker
        if (
            letter in doubtful
            and phrases[after[0]].speaker == neighbour
            and phrases[last - 1].end - phrases[first].start <= SMOOTH_MAX_SECONDS
            and sum(len(phrase.text.split()) for phrase in phrases[first:last]) <= SMOOTH_MAX_WORDS
        ):
            speakers[first:last] = [neighbour] * (last - first)
            changed = True
    if not changed:
        return tuple(phrases)
    labels = relabel_speakers(speakers)
    return tuple(
        replace(phrase, speaker=label) for phrase, label in zip(phrases, labels, strict=True)
    )


def _runs(phrases: Sequence[Segment]) -> list[tuple[int, int]]:
    """Los tramos de frases seguidas de la misma letra, como ``(primera, fin)``."""
    runs: list[tuple[int, int]] = []
    first = 0
    for index in range(1, len(phrases) + 1):
        if index == len(phrases) or phrases[index].speaker != phrases[first].speaker:
            runs.append((first, index))
            first = index
    return runs
