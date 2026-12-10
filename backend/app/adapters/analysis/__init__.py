"""Motores del resumen (especificación §7, ADR-0002).

``build_summarizer`` elige uno según ``SUMMARIZER``:

- ``extractive``: sin IA (siempre disponible; el de las pruebas y el respaldo);
- ``claude``: Claude por su API, con ``ANTHROPIC_API_KEY``;
- ``ollama``: un modelo local en ``OLLAMA_URL``.

No hace: nada fuera de elegir; cada motor vive en su archivo.
"""

import httpx2

from app.adapters.analysis.extractive import ExtractiveSummarizer
from app.adapters.analysis.llm import ClaudeSummarizer, OllamaSummarizer
from app.application.ports.summarizer import Summarizer
from app.core.config import Settings


def build_summarizer(settings: Settings, client: httpx2.AsyncClient) -> Summarizer:
    """El motor del resumen que pide la configuración.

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
