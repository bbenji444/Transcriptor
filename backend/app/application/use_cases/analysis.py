"""Analizar una transcripción: hallazgos, nivel de interés y resumen (F4).

Lo llama el trabajador (``TranscribeAudios``) al terminar de transcribir y
cuando alguien pide «Volver a analizar». Usa las palabras del equipo y las
del dueño del audio (ADR-0003).

El resumen nunca tumba el análisis: si el motor con IA no responde, se usa
el resumen sin IA y se anota así en ``summary_engine``.

No hace: no guarda nada (eso lo hace el trabajador con ``AudioJobs``) ni
transcribe.
"""

import logging
from collections.abc import Sequence

from app.application.ports.dictionary import KeywordSource
from app.application.ports.summarizer import Summarizer, SummaryInput
from app.domain.analysis import (
    AudioAnalysis,
    FindingView,
    SummarizerUnavailableError,
    TopicResult,
    find_keywords,
    interest,
)
from app.domain.dictionary import DEFAULT_TOPIC_COLOR
from app.domain.transcription import Segment

logger = logging.getLogger(__name__)

# Así queda anotado un resumen hecho por el respaldo cuando la IA falló.
FALLBACK_SUFFIX = " (sin IA: el motor no respondió)"


class AnalyzeTranscript:
    """Analiza una transcripción con el diccionario del dueño del audio.

    Args:
        keywords: De dónde salen las palabras (como el sistema).
        summarizer: El motor del resumen (``SUMMARIZER``).
        fallback: El resumen sin IA, por si el otro falla.
    """

    def __init__(
        self, keywords: KeywordSource, summarizer: Summarizer, fallback: Summarizer
    ) -> None:
        self._keywords = keywords
        self._summarizer = summarizer
        self._fallback = fallback

    async def analyze(
        self, audio_id: int, owner_id: int, segments: Sequence[Segment], language: str = "es"
    ) -> AudioAnalysis:
        """Busca las palabras, calcula el nivel y hace el resumen.

        Args:
            audio_id: El audio (solo para el log).
            owner_id: Su dueño: se usan sus palabras personales.
            segments: La transcripción.
            language: Idioma del audio.

        Returns:
            El análisis listo para guardar.
        """
        keywords = await self._keywords.keywords_for(owner_id)
        findings = find_keywords(segments, keywords)
        level = interest(findings)
        styles = await self._keywords.topic_styles(sorted({f.topic_id for f in findings}))
        names = {topic_id: name for topic_id, (name, _) in styles.items()}

        def style(topic_id: int) -> tuple[str, str]:
            return styles.get(topic_id, ("Tema borrado", DEFAULT_TOPIC_COLOR))

        source = SummaryInput(segments, findings, names, language)
        try:
            summary = await self._summarizer.summarize(source)
            engine = self._summarizer.name
        except SummarizerUnavailableError:
            logger.warning(
                "El resumen con IA falló; se usa el resumen sin IA", extra={"audio_id": audio_id}
            )
            summary = await self._fallback.summarize(source)
            engine = self._fallback.name + FALLBACK_SUFFIX
        return AudioAnalysis(
            level=level.level,
            label=level.label,
            summary=summary,
            summary_engine=engine,
            topics=tuple(
                TopicResult(t.topic_id, *style(t.topic_id), t.hits, t.distinct, t.score)
                for t in level.topics
            ),
            findings=tuple(
                FindingView(
                    segment=f.segment,
                    start=f.start,
                    end=f.end,
                    seconds=f.seconds,
                    term=f.term,
                    meaning=f.meaning,
                    topic_id=f.topic_id,
                    topic_name=style(f.topic_id)[0],
                    color=style(f.topic_id)[1],
                )
                for f in findings
            ),
        )
