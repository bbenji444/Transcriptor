"""Voces dudosas: letras que pueden ser un corte de la máquina (F7, 14/12/2026).

El diarize de OpenAI separa a los hablantes con letras, y a veces le pone
una letra nueva a un pedazo muy corto de otra voz: una llamada de 60 s entre
dos personas salió con 4 letras. Aquí se marca qué letras son dudosas para
avisarle a la IA (``adapters/analysis/insight_prompt.user_text``), que puede
decir con ``same_as`` que una es la misma voz que otra.

Una letra es dudosa si hay 3 letras o más, no es de las 2 con más tiempo y
tiene 2 renglones o menos, o menos del 5 % del tiempo.

Lo usa el prompt del analista. No hace: no junta letras ni cambia la
transcripción.
"""

from collections.abc import Sequence

from app.domain.alignment import speaking_shares
from app.domain.transcription import Segment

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
