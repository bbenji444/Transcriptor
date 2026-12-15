"""Analizar una transcripción: hallazgos, nivel de interés y resumen (F4 y F7).

Lo llama el trabajador (``TranscribeAudios``) al terminar de transcribir y
cuando alguien pide «Volver a analizar». Usa las palabras del equipo y las
del dueño del audio (ADR-0003).

Con un analista con IA (``SUMMARIZER=openai``, ADR-0007) una sola llamada da
el resumen y lo que la IA propone (tema, papeles, temas y claves); la
propuesta se revisa contra el texto (``ground_insight``) antes de guardarla,
y el resumen se recorta a ``MAX_SUMMARY_CHARS``.

El resumen nunca tumba el análisis: si la IA no responde, se usa el resumen
sin IA, se anota así en ``summary_engine`` y no se guarda nada de la IA.

No hace: no guarda nada (eso lo hace el trabajador con ``AudioJobs``) ni
transcribe. Nunca registra en el log el texto, las citas ni los términos.
"""

import logging
from collections.abc import Sequence

from app.application.ports.call_analyst import CallAnalyst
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
from app.domain.insight import MAX_SUMMARY_CHARS, AiInsight, clip, ground_insight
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
        analyst: La IA que lee la llamada (``SUMMARIZER=openai``); si está,
            se usa en lugar de ``summarizer``.
    """

    def __init__(
        self,
        keywords: KeywordSource,
        summarizer: Summarizer,
        fallback: Summarizer,
        analyst: CallAnalyst | None = None,
    ) -> None:
        self._keywords = keywords
        self._summarizer = summarizer
        self._fallback = fallback
        self._analyst = analyst

    async def analyze(
        self, audio_id: int, owner_id: int, segments: Sequence[Segment], language: str = "es"
    ) -> AudioAnalysis:
        """Busca las palabras, calcula el nivel y hace el resumen (y, con IA, su análisis).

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
        insight: AiInsight | None = None
        try:
            if self._analyst is not None:
                reading = await self._analyst.read(source)
                # max_output_tokens no basta: lo comparte con todo el JSON.
                summary = clip(reading.summary, MAX_SUMMARY_CHARS)
                if not summary:
                    msg = "La IA respondió un resumen vacío."
                    raise SummarizerUnavailableError(msg)
                insight = ground_insight(reading.proposal, segments, (k.term for k in keywords))
                engine = self._analyst.name
            else:
                summary = await self._summarizer.summarize(source)
                engine = self._summarizer.name
        except SummarizerUnavailableError as error:
            logger.warning(
                "El análisis con IA falló; se usa el resumen sin IA",
                # Qué pasó y con qué servicio: solo aquí, nunca en pantalla.
                extra={"audio_id": audio_id, "detail": error.message},
            )
            summary = await self._fallback.summarize(source)
            engine = self._fallback.name + FALLBACK_SUFFIX
            insight = None
        if insight is not None:
            # Solo conteos: la categoría ya dice de qué trata la llamada. El
            # desglose por lista y los ecos del reloj (la IA copió el minuto
            # del renglón como hora) dicen de dónde salen los descartados.
            logger.info(
                "Análisis con IA revisado",
                extra={
                    "audio_id": audio_id,
                    "speakers": len(insight.speakers),
                    "topics": len(insight.topics),
                    "suggestions": len(insight.code_suggestions),
                    "discarded": insight.discarded,
                    "discarded_by_list": dict(insight.discarded_by_list),
                    "clock_echoes": insight.clock_echoes,
                },
            )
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
            insight=insight,
        )
