"""Textos y cifras del reporte en español, con las palabras de la pantalla (F5).

Los rótulos son los de ``frontend/src/ui/texts.ts`` («Hablante A»,
«Listo», «Alto · 82»), para que el reporte diga lo mismo que la pantalla.
Las fechas van en hora de la Ciudad de México. Lo de la IA (F7): las
categorías, los papeles, la confianza y el color de cada hablante, con los
textos de ``INSIGHT_TEXTS`` y los colores de ``ui/insight.ts`` y
``ui/audios.ts``. La corrección a mano (F7, parte 2): la marca de cada
renglón corregido y la nota del encabezado, con las letras unidas.

Ningún texto dice cómo ni con qué se hizo algo (regla de Benji,
11-12/12/2026): sin «IA», proveedor, modelo ni «motor»; eso queda en los
logs y en la bitácora de superusuarios.

No hace: no decide qué va en el reporte ni lo dibuja.
"""

import math
from collections.abc import Sequence
from datetime import datetime

from app.application.clock import MEXICO_CITY
from app.domain.analysis import InterestLabel
from app.domain.audios import AudioStatus
from app.domain.corrections import MergedSpeaker
from app.domain.insight import Confidence, CrimeCategory, SpeakerProfile, SpeakerRole

_SECONDS_PER_MINUTE = 60
_SECONDS_PER_HOUR = 3600
_BYTES_PER_KB = 1024
_BYTES_PER_MB = 1024 * 1024

# Las etapas, como en ``texts.ts`` (audio.status).
STATUS_NAMES = {
    AudioStatus.QUEUED: "En cola",
    AudioStatus.TRANSCRIBING: "Transcribiendo",
    AudioStatus.DIARIZING: "Separando hablantes",
    AudioStatus.ANALYZING: "Analizando",
    AudioStatus.DONE: "Listo",
    AudioStatus.FAILED: "Falló",
}

# El nivel de interés en palabras (especificación §2 y ADR-0003).
INTEREST_NAMES = {
    InterestLabel.HIGH: "Alto",
    InterestLabel.MEDIUM: "Medio",
    InterestLabel.LOW: "Bajo",
    InterestLabel.NONE: "Sin hallazgos",
}

# La valoración del análisis, como ``INSIGHT_TEXTS.aiLevels`` de la pantalla:
# «Valoración» es femenino («Valoración: Alta»), el nivel no («Interés alto»).
AI_LEVEL_NAMES = {
    InterestLabel.HIGH: "Alta",
    InterestLabel.MEDIUM: "Media",
    InterestLabel.LOW: "Baja",
    InterestLabel.NONE: "Ninguna",
}

# Los idiomas que pueden salir del motor; el resto va con su código.
_LANGUAGES = {"es": "Español", "en": "Inglés", "pt": "Portugués", "fr": "Francés"}

# Las categorías de la IA, como ``INSIGHT_TEXTS.categories`` de la pantalla.
CATEGORY_NAMES = {
    CrimeCategory.DRUG_TRAFFICKING: "Narcotráfico",
    CrimeCategory.EXTORTION_KIDNAPPING: "Extorsión y secuestro",
    CrimeCategory.HOMICIDE_WEAPONS: "Homicidio y armas",
    CrimeCategory.LAUNDERING_FRAUD: "Lavado y fraude",
    CrimeCategory.FUEL_THEFT: "Robo de combustible",
    # El valor guardado sigue siendo HUMAN_TRAFFICKING; cubre también el
    # tráfico de migrantes (revisión de 17 llamadas reales, 14/12/2026).
    CrimeCategory.HUMAN_TRAFFICKING: "Trata o tráfico de personas",
    CrimeCategory.CORRUPTION: "Corrupción",
    CrimeCategory.OTHER_CRIME: "Otro posible delito",
    CrimeCategory.NONE: "Sin relación con delitos",
}

# El color de cada categoría, el mismo mapa que ``CATEGORY_COLOR`` de la
# pantalla (los colores de los temas del diccionario).
CATEGORY_COLORS = {
    CrimeCategory.DRUG_TRAFFICKING: "violet",
    CrimeCategory.EXTORTION_KIDNAPPING: "amber",
    CrimeCategory.HOMICIDE_WEAPONS: "red",
    CrimeCategory.LAUNDERING_FRAUD: "green",
    CrimeCategory.FUEL_THEFT: "cyan",
    CrimeCategory.HUMAN_TRAFFICKING: "red",
    CrimeCategory.CORRUPTION: "amber",
    CrimeCategory.OTHER_CRIME: "slate",
    CrimeCategory.NONE: "slate",
}

# El papel de cada voz, como ``INSIGHT_TEXTS.roles``; «unknown» no se escribe.
ROLE_NAMES = {
    SpeakerRole.CALLER: "Quien llama",
    SpeakerRole.CALLEE: "Quien contesta",
    SpeakerRole.PARTICIPANT: "Participa",
    SpeakerRole.UNKNOWN: "",
}

# La confianza de la IA en palabras.
CONFIDENCE_NAMES = {
    Confidence.HIGH: "Alta",
    Confidence.MEDIUM: "Media",
    Confidence.LOW: "Baja",
}

# Los colores de los hablantes, iguales a la pantalla (``SPEAKER_COLORS`` de
# ``frontend/src/ui/audios.ts``): mate, azul acero y ocre los dos primeros.
SPEAKER_COLORS = ("#4a90b8", "#b8864a", "#6f9e6a", "#8f7bb8", "#b86a6a", "#7d9aa3")
# Bytes de una unidad UTF-16 (lo que cuenta ``charCodeAt`` en JavaScript).
_UTF16_UNIT = 2
_PERCENT = 100

# El resumen que no hace una IA (arma frases con los hallazgos). Cuando la IA
# no responde, el motor guardado es «extractivo (sin IA: …)»: por eso se
# compara el principio y no la cadena entera (A14-1).
_EXTRACTIVE = "extractivo"


def clock_text(seconds: float) -> str:
    """Un segundo del audio como en el reproductor: «01:05» o «1:02:03».

    Args:
        seconds: Segundos desde el inicio.

    Returns:
        Minutos y segundos (con horas si pasa de una).
    """
    whole = max(0, int(seconds))
    hours, rest = divmod(whole, _SECONDS_PER_HOUR)
    minutes, secs = divmod(rest, _SECONDS_PER_MINUTE)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def mexico_datetime(value: datetime | None) -> str:
    """Una fecha como «09/12/2026 14:32», en hora de la Ciudad de México.

    Args:
        value: La fecha (con zona).

    Returns:
        El texto, o «—» si no hay fecha.
    """
    if value is None:
        return "—"
    return value.astimezone(MEXICO_CITY).strftime("%d/%m/%Y %H:%M")


def size_text(size_bytes: int) -> str:
    """El tamaño del archivo: «812 KB» o «4.6 MB».

    Args:
        size_bytes: Bytes.

    Returns:
        El tamaño redondeado.
    """
    if size_bytes >= _BYTES_PER_MB:
        return f"{size_bytes / _BYTES_PER_MB:.1f} MB"
    return f"{max(1, round(size_bytes / _BYTES_PER_KB))} KB"


def status_name(status: AudioStatus) -> str:
    """La etapa del audio en palabras («Listo»)."""
    return STATUS_NAMES[status]


def interest_name(label: InterestLabel | None) -> str:
    """El nivel en palabras («Alto»); sin análisis, «Sin análisis»."""
    if label is None:
        return "Sin análisis"
    return INTEREST_NAMES[label]


def interest_text(level: int | None, label: InterestLabel | None) -> str:
    """El nivel como en la lista de «Audios»: «Alto · 82».

    Args:
        level: De 0 a 100.
        label: El nivel en palabras.

    Returns:
        El texto; «Sin hallazgos» o «Sin análisis» sin cifra.
    """
    if level is None or label is None or label is InterestLabel.NONE:
        return interest_name(label)
    return f"{INTEREST_NAMES[label]} · {level}"


def speaker_name(letter: str) -> str:
    """«Hablante A», como en la pantalla."""
    return f"Hablante {letter}"


def speaker_title(letter: str, profile: SpeakerProfile | None, name: str = "") -> str:
    """El hablante con su nombre o su papel: «A · Juan Pérez», «A · Quien llama» o «Hablante A».

    Args:
        letter: La letra del hablante.
        profile: Lo que dijo la IA de esa voz, si dijo algo.
        name: El nombre que le puso la persona (16/12/2026); gana sobre el papel.

    Returns:
        El título, como ``speakerTitle`` de la pantalla.
    """
    if name:
        return f"{letter} · {name}"
    role = ROLE_NAMES[profile.role] if profile else ""
    return f"{letter} · {role}" if role else speaker_name(letter)


def same_voice_text(letter: str) -> str:
    """La nota de una voz que la IA cree que es otra letra, como ``INSIGHT_TEXTS.sameAs``.

    Args:
        letter: La otra letra.

    Returns:
        «posiblemente la misma voz que A».
    """
    return f"posiblemente la misma voz que {letter}"


def speaker_color(letter: str) -> str:
    """El color de un hablante, con la regla de ``speakerColor`` de la pantalla.

    «A» el primero, «B» el segundo…; uno que no sea una letra (o pase de los
    colores) toma uno fijo por la suma de sus códigos.

    Args:
        letter: La letra (o el texto) del hablante.

    Returns:
        El color ``#rrggbb``.
    """
    key = letter.strip().upper()
    index = ord(key) - ord("A") if len(key) == 1 else -1
    if index < 0 or index >= len(SPEAKER_COLORS):
        # La suma de sus unidades UTF-16, como ``charCodeAt`` en la pantalla.
        units = key.encode("utf-16-le")
        index = sum(
            int.from_bytes(units[i : i + _UTF16_UNIT], "little")
            for i in range(0, len(units), _UTF16_UNIT)
        )
    return SPEAKER_COLORS[index % len(SPEAKER_COLORS)]


def category_name(code: CrimeCategory) -> str:
    """La categoría de la IA en palabras («Narcotráfico»)."""
    return CATEGORY_NAMES[code]


def percent_text(share: float) -> str:
    """Una parte (de 0 a 1) como «58 %», redondeada como la pantalla.

    ``Math.round`` sube los medios («0.5» da 1); ``round`` de Python los
    lleva al par, así que se suma medio y se corta. Quien habla, aunque
    sea muy poco, no habla «0 %»: es «<1 %» (como ``INSIGHT_TEXTS.sharePercent``).
    """
    percent = _rounded_percent(share)
    return "<1 %" if share > 0 and percent < 1 else f"{percent} %"


def share_title(who: str, share: float) -> str:
    """«A · Quien llama habla el 58 % del tiempo», o «… menos del 1 % …».

    Como ``INSIGHT_TEXTS.shareTitle`` de la pantalla.
    """
    percent = _rounded_percent(share)
    if share > 0 and percent < 1:
        return f"{who} habla menos del 1 % del tiempo"
    return f"{who} habla el {percent} % del tiempo"


def _rounded_percent(share: float) -> int:
    return math.floor(min(max(share, 0.0), 1.0) * _PERCENT + 0.5)


def speakers_text(count: int) -> str:
    """«1 hablante» o «2 hablantes»."""
    return "1 hablante" if count == 1 else f"{count} hablantes"


def language_name(code: str) -> str:
    """El idioma en palabras («Español»); si no se conoce, su código."""
    return _LANGUAGES.get(code, code or "—")


def summary_note(engine: str) -> str:
    """La nota del resumen, como ``summaryNote`` de la pantalla.

    No dice con qué se hizo (regla de Benji, 11-12/12/2026): el resumen
    breve dice que junta las frases con más hallazgos y el otro pide
    revisarlo contra el audio.

    Args:
        engine: El motor del resumen como lo guarda la base («claude/…»,
            «extractivo» o el respaldo «extractivo (sin IA: …)»).

    Returns:
        «Resumen breve: las frases con más hallazgos.» si es el extractivo
        (también el de respaldo), «Revísalo contra el audio.» si no, o vacío
        si no hay motor.
    """
    if not engine:
        return ""
    if engine.startswith(_EXTRACTIVE):
        return "Resumen breve: las frases con más hallazgos."
    return "Revísalo contra el audio."


def edited_by_text(name: str, when: datetime) -> str:
    """Quién corrigió un renglón y cuándo, como el tooltip de la pantalla.

    Args:
        name: El nombre de quien lo corrigió (vacío si ya no está).
        when: Cuándo (con zona).

    Returns:
        «Por Ana López el 14/12/2026 13:05».
    """
    return f"Por {name or '—'} el {mexico_datetime(when)}"


def edited_note(count: int) -> str:
    """La nota del encabezado de un audio con renglones corregidos a mano.

    Args:
        count: Cuántos renglones (1 o más).

    Returns:
        «2 renglones corregidos a mano; el texto original se conserva en el
        sistema.» o su singular.
    """
    lines = count_text(count, "renglón corregido", "renglones corregidos")
    return f"{lines} a mano; el texto original se conserva en el sistema."


def joined_note(count: int) -> str:
    """La nota del encabezado de un audio con renglones unidos a mano (F8, ADR-0009).

    Args:
        count: Cuántos renglones llevan una unión (1 o más).

    Returns:
        «2 renglones unidos a mano; los renglones originales se conservan en
        el sistema.» o su singular.
    """
    lines = count_text(count, "renglón unido", "renglones unidos")
    return f"{lines} a mano; los renglones originales se conservan en el sistema."


def merged_note(merged: Sequence[MergedSpeaker]) -> str:
    """La nota del encabezado de un audio con letras unidas a mano (ADR-0008).

    No dice cómo se unieron (regla de Benji, 11-12/12/2026), solo qué letra
    pasó a cuál; cada renglón unido ya lleva su marca de «corregido a mano».

    Args:
        merged: Las letras de la máquina que ya no hablan, con las letras a
            las que pasaron sus renglones (``merged_speakers`` del dominio).

    Returns:
        «Letras unidas a mano: C → A.», «…: C → A; D → B.» o, si una letra
        quedó repartida, «…: C → A y B.»; vacío si no hay ninguna.
    """
    if not merged:
        return ""
    parts = "; ".join(f"{item.letter} → {_joined(item.into)}" for item in merged)
    return f"Letras unidas a mano: {parts}."


def _joined(letters: Sequence[str]) -> str:
    """«A», «A y B», «A, B y D»."""
    if len(letters) == 1:
        return letters[0]
    return f"{', '.join(letters[:-1])} y {letters[-1]}"


def stale_note(count: int) -> str:
    """La nota de un audio con renglones que cambiaron después del último análisis.

    Args:
        count: Cuántos renglones (1 o más).

    Returns:
        «1 renglón cambió después del último análisis; sus hallazgos y sus
        citas no se marcan hasta que el análisis se rehaga.» o su plural,
        como ``ANALYSIS_TEXTS.staleNote`` de la pantalla.
    """
    if count == 1:
        lines = "1 renglón cambió"
    else:
        lines = f"{count_text(count, 'renglón', 'renglones')} cambiaron"
    return (
        f"{lines} después del último análisis; sus hallazgos y sus citas "
        "no se marcan hasta que el análisis se rehaga."
    )


def count_text(count: int, one: str, many: str) -> str:
    """«1 hallazgo», «3 hallazgos».

    Args:
        count: Cuántos.
        one: La palabra en singular.
        many: En plural.

    Returns:
        La cifra con su palabra.
    """
    return f"{count} {one if count == 1 else many}"
