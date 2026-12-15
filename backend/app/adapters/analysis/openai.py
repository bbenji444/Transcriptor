"""Análisis de la llamada con OpenAI (``SUMMARIZER=openai``, F7, ADR-0007).

Una sola petición a ``/v1/responses`` (``gpt-6-luna`` con ``effort: low``,
``store: false`` y JSON estricto) da el resumen, el tema, la categoría, el
papel de cada hablante, los temas de interés con su cita, las posibles claves
nuevas, la valoración propia de la IA y los lugares y horas mencionados.

El ciclo, como el del monitor de noticias (``_complete``):

1. Si el JSON no cumple el esquema, se pide otra vez con el error de
   validación al final (2 intentos). Ese error puede traer pedazos de la
   respuesta: solo regresa a OpenAI y **nunca** va a los logs.
2. Si se cortó por fichas (``max_output_tokens``), se pide una vez más con el
   doble de tope.
3. Un rechazo, otro corte, un JSON que no se entiende o un error de OpenAI dan
   ``SummarizerUnavailableError``: el análisis sigue con el resumen sin IA.

Toma el ciclo de ``monitor-noticias@9e78a4f``
(``backend/app/adapters/llm/openai.py``; ver docs/piezas-del-localizador.md).

No hace: no revisa la propuesta contra el texto (``domain/insight``) ni
registra texto, citas, términos o el error de validación: solo modelo,
fichas e intentos.
"""

import logging
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from app.adapters.analysis.insight_prompt import SCHEMA, SCHEMA_NAME, SYSTEM_PROMPT, user_text
from app.adapters.openai.client import OpenAIClient, OpenAIError, OpenAIFailure
from app.adapters.openai.responses import (
    RESPONSES_PATH,
    RETRY_ERROR_CHARS,
    RETRY_NOTE,
    incomplete_reason,
    output_text,
    refusal_of,
    request_body,
    usage_of,
)
from app.application.ports.call_analyst import CallReading
from app.application.ports.summarizer import SummaryInput
from app.domain.analysis import SummarizerUnavailableError
from app.domain.insight import (
    ProposedEvidence,
    ProposedInsight,
    ProposedMention,
    ProposedSpeaker,
    ProposedTopic,
)

logger = logging.getLogger(__name__)

# Razonamiento + JSON. Con effort low, 37 s de audio usaron 1 184 fichas de
# salida (medido el 14/12/2026): 8 000 dejan lugar a llamadas largas.
_MAX_OUTPUT_TOKENS = 8000
_MAX_OUTPUT_TOKENS_RETRY = 16000
# Como en el monitor: un segundo intento con el error de validación.
_VALIDATION_ATTEMPTS = 2
_CUT_BY_TOKENS = "max_output_tokens"
_MESSAGES = {
    OpenAIFailure.AUTH: "OpenAI rechazó la llave del análisis.",
    OpenAIFailure.NO_CREDIT: "La cuenta de OpenAI no tiene saldo.",
    OpenAIFailure.NOT_FOUND: "OpenAI ya no tiene el modelo OPENAI_ANALYSIS_MODEL.",
}
_OTHER_ERROR = "No se pudo hacer el análisis con OpenAI."

Category = Literal[
    "drug_trafficking",
    "extortion_kidnapping",
    "homicide_weapons",
    "laundering_fraud",
    "fuel_theft",
    "human_trafficking",
    "corruption",
    "other_crime",
    "none",
]
ConfidenceOut = Literal["high", "medium", "low"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _SubjectOut(_Strict):
    title: str
    description: str


class _SpeakerOut(_Strict):
    label: str
    role: Literal["caller", "callee", "participant", "unknown"]
    description: str
    alias: str | None
    alias_confidence: ConfidenceOut
    segment: int
    quote: str
    same_as: str | None


class _TopicOut(_Strict):
    category: Category
    term: str
    meaning: str
    confidence: ConfidenceOut
    segment: int
    quote: str


class _MentionOut(_Strict):
    text: str
    segment: int


class _InsightOut(_Strict):
    """La respuesta de la IA; igual a ``SCHEMA`` (una prueba lo revisa)."""

    subject: _SubjectOut
    category: Category
    summary: str
    speakers: list[_SpeakerOut]
    topics: list[_TopicOut]
    code_suggestions: list[_TopicOut]
    ai_level: Literal["high", "medium", "low", "none"]
    ai_level_reason: str
    places: list[_MentionOut]
    times: list[_MentionOut]


def _topic(out: _TopicOut) -> ProposedTopic:
    return ProposedTopic(
        out.category,
        out.term,
        out.meaning,
        out.confidence,
        ProposedEvidence(out.segment, out.quote),
    )


def _proposal(out: _InsightOut) -> ProposedInsight:
    return ProposedInsight(
        subject_title=out.subject.title,
        subject_description=out.subject.description,
        category=out.category,
        ai_level=out.ai_level,
        ai_level_reason=out.ai_level_reason,
        speakers=tuple(
            ProposedSpeaker(
                s.label,
                s.role,
                s.description,
                s.alias,
                s.alias_confidence,
                ProposedEvidence(s.segment, s.quote),
                s.same_as,
            )
            for s in out.speakers
        ),
        topics=tuple(_topic(t) for t in out.topics),
        code_suggestions=tuple(_topic(t) for t in out.code_suggestions),
        places=tuple(ProposedMention(m.text, m.segment) for m in out.places),
        times=tuple(ProposedMention(m.text, m.segment) for m in out.times),
    )


class OpenAIAnalyst:
    """``CallAnalyst`` sobre la API de respuestas de OpenAI.

    Args:
        api: El cliente de OpenAI (llave, reintentos y tope de simultáneas).
        model: ``OPENAI_ANALYSIS_MODEL``.
        effort: ``OPENAI_ANALYSIS_EFFORT``.
        timeout_seconds: Lo máximo que se espera cada petición
            (``SUMMARY_TIMEOUT_SECONDS``).
    """

    def __init__(
        self, api: OpenAIClient, model: str, *, effort: str, timeout_seconds: float
    ) -> None:
        self._api = api
        self._model = model
        self._effort = effort
        self._timeout = timeout_seconds

    @property
    def name(self) -> str:
        """``openai/<modelo>``."""
        return f"openai/{self._model}"

    async def read(self, source: SummaryInput) -> CallReading:
        """Pide el análisis de la llamada.

        Args:
            source: La transcripción y las palabras del diccionario que salieron.

        Returns:
            El resumen y la propuesta, sin revisar contra el texto.

        Raises:
            SummarizerUnavailableError: Si OpenAI falló, se negó, cortó la
                respuesta o respondió algo que no cumple el esquema.
        """
        prompt = user_text(source)
        text, max_tokens = prompt, _MAX_OUTPUT_TOKENS
        attempts = invalid = input_tokens = output_tokens = reasoning_tokens = 0
        while True:
            attempts += 1
            data = await self._post(text, max_tokens)
            usage = usage_of(data)
            input_tokens += usage.input_tokens
            output_tokens += usage.output_tokens
            reasoning_tokens += usage.reasoning_tokens
            if refusal_of(data):
                msg = "OpenAI no quiso analizar este audio."
                raise SummarizerUnavailableError(msg)
            reason = incomplete_reason(data)
            if reason == _CUT_BY_TOKENS and max_tokens < _MAX_OUTPUT_TOKENS_RETRY:
                max_tokens = _MAX_OUTPUT_TOKENS_RETRY
                continue
            if reason is not None:
                msg = "OpenAI cortó el análisis."
                raise SummarizerUnavailableError(msg)
            try:
                out = _InsightOut.model_validate_json(output_text(data))
            except ValidationError as error:
                invalid += 1
                if invalid >= _VALIDATION_ATTEMPTS:
                    msg = "OpenAI respondió un análisis que no se entiende."
                    raise SummarizerUnavailableError(msg) from None
                text = prompt + RETRY_NOTE.format(error=str(error)[:RETRY_ERROR_CHARS])
                continue
            break
        logger.info(
            "Análisis de OpenAI",
            extra={
                "model": self._model,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "reasoning_tokens": reasoning_tokens,
                "attempts": attempts,
            },
        )
        return CallReading(out.summary, _proposal(out))

    async def _post(self, text: str, max_tokens: int) -> dict[str, Any]:
        body = request_body(
            self._model,
            SYSTEM_PROMPT,
            text,
            name=SCHEMA_NAME,
            schema=SCHEMA,
            effort=self._effort,
            max_output_tokens=max_tokens,
        )
        try:
            return await self._api.post_json(RESPONSES_PATH, body, timeout=self._timeout)
        except OpenAIError as error:
            raise SummarizerUnavailableError(_MESSAGES.get(error.failure, _OTHER_ERROR)) from None
