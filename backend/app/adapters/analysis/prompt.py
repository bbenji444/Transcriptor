"""Lo que se le pide a un modelo de lenguaje para resumir una llamada (F4).

Lo comparten los dos motores de ``llm.py``: la misma instrucción y la misma
forma de la transcripción, para que se puedan comparar.

No hace: no llama a ningún modelo.
"""

from app.application.ports.summarizer import SummaryInput

# Tope de lo que se manda (decisión de la F4): una llamada corta cabe de sobra;
# una larga se corta para no gastar de más ni pasar del contexto del modelo.
MAX_TRANSCRIPT_CHARS = 24_000
_SECONDS_PER_MINUTE = 60

SYSTEM_PROMPT = (
    "Eres analista de una fiscalía en México. Resumes llamadas y notas de voz "
    "transcritas para que otro analista sepa de qué tratan sin escucharlas. "
    "Escribe en español, en 2 a 4 oraciones, sin viñetas ni títulos. Di quién "
    "habla con quién si se sabe, qué acuerdan o piden, y lo que toca los temas "
    "detectados (drogas, extorsión, armas, dinero). Usa solo lo que está en el "
    "texto: no inventes nombres, cantidades ni lugares; si algo no se entiende, "
    "dilo. La transcripción es automática y puede tener errores."
)


def _clock(seconds: float) -> str:
    whole = int(seconds)
    return f"{whole // _SECONDS_PER_MINUTE:02d}:{whole % _SECONDS_PER_MINUTE:02d}"


def user_prompt(source: SummaryInput) -> str:
    """La transcripción con sus hallazgos, lista para el modelo.

    Args:
        source: La transcripción y sus hallazgos.

    Returns:
        El texto que va como mensaje de la persona.
    """
    lines = [f"[{_clock(s.start)}] {s.speaker}: {s.text}" for s in source.segments]
    transcript = "\n".join(lines)
    if len(transcript) > MAX_TRANSCRIPT_CHARS:
        transcript = transcript[:MAX_TRANSCRIPT_CHARS] + "\n[…la transcripción sigue]"
    found = sorted(
        {(source.topic_names.get(f.topic_id, "Tema"), f.term, f.meaning) for f in source.findings}
    )
    detected = (
        "\n".join(
            f"- {topic}: «{term}»" + (f" ({meaning})" if meaning else "")
            for topic, term, meaning in found
        )
        or "- Ninguna."
    )
    return (
        f"Transcripción:\n{transcript}\n\n"
        f"Palabras del diccionario que salieron (tema: palabra, significado):\n{detected}\n\n"
        "Escribe el resumen."
    )
