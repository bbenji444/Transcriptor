"""Voces dudosas: letras que pueden ser un corte de la máquina (F7, 14/12/2026).

El diarize de OpenAI separa a los hablantes con letras, y a veces le pone
una letra nueva a un pedazo muy corto de otra voz: una llamada de 60 s entre
dos personas salió con 4 letras. Aquí se marca qué letras son dudosas para
avisarle a la IA (``adapters/analysis/insight_prompt.user_text``), que puede
decir con ``same_as`` que una es la misma voz que otra.

Una letra es dudosa si hay 3 letras o más, no es de las 2 con más tiempo y
tiene 2 renglones o menos, o menos del 5 % del tiempo.

Además, un suavizado mínimo (``smooth_doubtful``): si todo lo de una letra
dudosa son pedazos de hasta 1 s y 2 palabras, cada uno entre dos renglones
de una misma letra, esos pedazos toman la letra de sus vecinos (era una
pregunta partida, no otra persona).

Lo usan el prompt del analista (las marca) y el motor OpenAI (suaviza las
frases del diarize). No hace: no toca una voz principal ni una letra
dudosa con algo que no sea un pedazo así (quien contesta y pasa el
teléfono, un tercero que habla poco: pueden ser personas reales); esas se
quedan como están, para que las juzgue la IA (``same_as``).
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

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


@dataclass(frozen=True, slots=True)
class Smoothing:
    """Lo que dejó el suavizado de las voces dudosas.

    Attributes:
        phrases: Las frases, con la letra de sus vecinos en los pedazos
            suavizados y las letras nombradas otra vez en orden de aparición.
        pieces: Cuántos pedazos (tramos de frases seguidas) cambiaron de
            letra; sirve para el log (solo el conteo, nunca el texto).
    """

    phrases: tuple[Segment, ...]
    pieces: int


def smooth_doubtful(phrases: Sequence[Segment]) -> Smoothing:
    """Le da a una voz dudosa que solo son pedazos cortos la letra de sus vecinos.

    Un tramo de frases seguidas de una letra es un pedazo suavizable si:

    - antes y después hay la misma letra;
    - dura hasta ``SMOOTH_MAX_SECONDS``;
    - tiene hasta ``SMOOTH_MAX_WORDS`` palabras.

    Una letra dudosa (``doubtful_speakers`` de los renglones que forman) se
    suaviza solo si **todos** sus tramos son así: entonces es un corte de la
    máquina dentro de la voz de al lado, y cada tramo toma la letra de sus
    vecinos. Si algo suyo no es así (abre la llamada, habla entre dos voces
    distintas, dice más), puede ser una persona real y no se toca nada
    suyo. Todo se decide con las letras del diarize: el orden no cambia el
    resultado, y los vecinos de un pedazo suavizado nunca se suavizan (para
    eso una letra tendría que estar siempre entre dos de la otra y la otra
    entre dos de la una, sin fin).

    Luego las letras se vuelven a nombrar en orden de aparición, para que no
    quede un hueco («A, C» en lugar de «A, B»). La unión de turnos
    (``merge_turns``) junta después el pedazo con sus vecinos.

    Args:
        phrases: Las frases del diarize, en orden de tiempo, con su letra.

    Returns:
        Las mismas frases, con los mismos tiempos y el mismo texto (solo
        cambia la letra de los pedazos suavizados), y cuántos pedazos
        cambiaron. Si no hay ninguno, las frases tal cual.
    """
    doubtful = doubtful_speakers(merge_turns(phrases))
    if not doubtful:
        return Smoothing(tuple(phrases), 0)
    runs = _runs(phrases)
    # De cada tramo suavizable, la letra de sus vecinos; None si no lo es.
    targets: list[str | None] = [None] * len(runs)
    for index in range(1, len(runs) - 1):
        (first, last), before, after = runs[index], runs[index - 1], runs[index + 1]
        neighbour = phrases[before[0]].speaker
        if (
            phrases[after[0]].speaker == neighbour
            and phrases[last - 1].end - phrases[first].start <= SMOOTH_MAX_SECONDS
            and sum(len(phrase.text.split()) for phrase in phrases[first:last]) <= SMOOTH_MAX_WORDS
        ):
            targets[index] = neighbour
    # Una letra dudosa se suaviza solo si todos sus tramos son suavizables.
    kept = {
        phrases[first].speaker
        for (first, _), target in zip(runs, targets, strict=True)
        if target is None
    }
    speakers = [phrase.speaker for phrase in phrases]
    pieces = 0
    for (first, last), target in zip(runs, targets, strict=True):
        letter = phrases[first].speaker
        if target is not None and letter in doubtful and letter not in kept:
            speakers[first:last] = [target] * (last - first)
            pieces += 1
    if not pieces:
        return Smoothing(tuple(phrases), 0)
    labels = relabel_speakers(speakers)
    return Smoothing(
        tuple(
            replace(phrase, speaker=label) for phrase, label in zip(phrases, labels, strict=True)
        ),
        pieces,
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
