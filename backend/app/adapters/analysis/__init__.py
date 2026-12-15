"""Motores del resumen y el analista con IA (especificación §7, ADR-0002 y ADR-0007).

``build_summarizer`` elige uno según ``SUMMARIZER``:

- ``extractive``: sin IA (siempre disponible; el de las pruebas y el respaldo);
- ``claude``: Claude por su API, con ``ANTHROPIC_API_KEY``;
- ``ollama``: un modelo local en ``OLLAMA_URL``;
- ``openai``: el resumen lo hace el analista (``build_analyst``); aquí queda
  el extractivo, que solo se usa si el analista no está.

``build_analyst`` arma el analista de OpenAI con ``SUMMARIZER=openai`` (F7).

No hace: nada fuera de elegir; cada motor vive en su archivo.
"""

import httpx2

from app.adapters.analysis.extractive import ExtractiveSummarizer
from app.adapters.analysis.llm import ClaudeSummarizer, OllamaSummarizer
from app.adapters.analysis.openai import OpenAIAnalyst
from app.adapters.openai.client import OpenAIClient, OpenAIOptions
from app.application.ports.call_analyst import CallAnalyst
from app.application.ports.summarizer import Summarizer
from app.core.config import Settings


def build_summarizer(settings: Settings, client: httpx2.AsyncClient) -> Summarizer:
    """El motor del resumen que pide la configuración.

    Con ``SUMMARIZER=openai`` el resumen lo hace el analista (``build_analyst``)
    y este es solo el respaldo: el extractivo.

    Args:
        settings: Configuración del backend.
        client: Cliente HTTP para Claude u Ollama.

    Returns:
        El motor listo.

    Raises:
        ValueError: Si falta la llave de Claude (la configuración ya la exige).
    """
    if settings.summarizer == "claude":
        key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else ""
        if not key:
            msg = "Falta ANTHROPIC_API_KEY en .env."
            raise ValueError(msg)
        return ClaudeSummarizer(
            client, key, settings.claude_model, timeout_seconds=settings.summary_timeout_seconds
        )
    if settings.summarizer == "ollama":
        return OllamaSummarizer(
            client,
            settings.ollama_url,
            settings.ollama_model,
            timeout_seconds=settings.summary_timeout_seconds,
        )
    return ExtractiveSummarizer()


def build_analyst(settings: Settings, client: httpx2.AsyncClient) -> CallAnalyst | None:
    """El analista con IA (``SUMMARIZER=openai``), o ``None`` si no se usa.

    Args:
        settings: Configuración del backend.
        client: Cliente HTTP compartido.

    Returns:
        El analista de OpenAI, o ``None`` con otro ``SUMMARIZER``.

    Raises:
        ValueError: Si falta ``OPENAI_API_KEY`` (la configuración ya la exige).
    """
    if settings.summarizer != "openai":
        return None
    key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else ""
    if not key:
        msg = "Falta OPENAI_API_KEY en .env."
        raise ValueError(msg)
    api = OpenAIClient(
        client,
        OpenAIOptions(key, settings.openai_base_url, settings.openai_max_concurrency),
    )
    return OpenAIAnalyst(
        api,
        settings.openai_analysis_model,
        effort=settings.openai_analysis_effort,
        timeout_seconds=settings.summary_timeout_seconds,
    )
