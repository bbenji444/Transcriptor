"""Resumen con un modelo de lenguaje: Claude (nube) u Ollama (local) (F4, ADR-0002).

- ``ClaudeSummarizer``: la API de mensajes de Anthropic
  (``POST /v1/messages`` con ``x-api-key`` y ``anthropic-version``). El texto
  de la llamada sale de la red: solo con ``ANTHROPIC_API_KEY`` y la
  aprobación de Benji antes del primer audio real (CLAUDE.md §2.6).
- ``OllamaSummarizer``: un modelo en la propia máquina por la API de Ollama
  (``POST /api/chat`` sin flujo). No sale de la red, pero en CPU tarda.

Los dos usan la misma instrucción (``prompt.py``) y responden igual a las
fallas: si no responden o rechazan la llave, ``SummarizerUnavailableError``
y el análisis usa el resumen sin IA.

No hace: no decide qué motor se usa (``build_summarizer``).
"""

import logging
from typing import Any

import httpx2

from app.adapters.analysis.prompt import SYSTEM_PROMPT, user_prompt
from app.application.ports.summarizer import SummaryInput
from app.domain.analysis import SummarizerUnavailableError

logger = logging.getLogger(__name__)

# Versión de la API de mensajes de Anthropic (su documentación, «Versions»).
ANTHROPIC_VERSION = "2023-06-01"
# Un resumen de 2 a 4 oraciones cabe de sobra en 600 fichas.
MAX_SUMMARY_TOKENS = 600
# Poca variación: el resumen debe pegarse al texto.
TEMPERATURE = 0.2
_AUTH_STATUSES = frozenset({401, 403})


async def _post(  # noqa: PLR0913 - lo que cambia entre Claude y Ollama
    client: httpx2.AsyncClient,
    service: str,
    url: str,
    *,
    headers: dict[str, str],
    body: dict[str, Any],
    timeout: float,
) -> dict[str, Any]:
    try:
        response = await client.post(url, headers=headers, json=body, timeout=timeout)
    except httpx2.HTTPError:
        msg = f"No se pudo conectar con {service} para el resumen."
        raise SummarizerUnavailableError(msg) from None
    if response.status_code in _AUTH_STATUSES:
        msg = f"{service} rechazó la llave del resumen."
        raise SummarizerUnavailableError(msg)
    if response.status_code >= httpx2.codes.BAD_REQUEST:
        logger.warning(
            "El resumen falló", extra={"service": service, "status": response.status_code}
        )
        msg = f"{service} no pudo hacer el resumen."
        raise SummarizerUnavailableError(msg)
    try:
        data = response.json()
    except ValueError:
        msg = f"{service} respondió algo que no se entiende."
        raise SummarizerUnavailableError(msg) from None
    return data if isinstance(data, dict) else {}


def _clean(text: str, service: str) -> str:
    summary = text.strip()
    if not summary:
        msg = f"{service} respondió un resumen vacío."
        raise SummarizerUnavailableError(msg)
    return summary


class ClaudeSummarizer:
    """Resumen con Claude.

    Args:
        client: Cliente HTTP.
        api_key: ``ANTHROPIC_API_KEY``.
        model: ``CLAUDE_MODEL``.
        base_url: Dirección de la API (la de Anthropic).
        timeout_seconds: Lo máximo que se espera.
    """

    def __init__(
        self,
        client: httpx2.AsyncClient,
        api_key: str,
        model: str,
        *,
        base_url: str = "https://api.anthropic.com",
        timeout_seconds: float = 60.0,
    ) -> None:
        self._client = client
        self._model = model
        self._url = f"{base_url.rstrip('/')}/v1/messages"
        self._headers = {"x-api-key": api_key, "anthropic-version": ANTHROPIC_VERSION}
        self._timeout = timeout_seconds

    @property
    def name(self) -> str:
        """``claude/<modelo>``."""
        return f"claude/{self._model}"

    async def summarize(self, source: SummaryInput) -> str:
        """Pide el resumen a Claude.

        Args:
            source: La transcripción y sus hallazgos.

        Returns:
            El resumen.

        Raises:
            SummarizerUnavailableError: Si no respondió, rechazó la llave o respondió vacío.
        """
        data = await _post(
            self._client,
            "Claude",
            self._url,
            headers=self._headers,
            body={
                "model": self._model,
                "max_tokens": MAX_SUMMARY_TOKENS,
                "temperature": TEMPERATURE,
                "system": SYSTEM_PROMPT,
                "messages": [{"role": "user", "content": user_prompt(source)}],
            },
            timeout=self._timeout,
        )
        blocks = data.get("content") or []
        text = "".join(
            str(b.get("text", ""))
            for b in blocks
            if isinstance(b, dict) and b.get("type") == "text"
        )
        return _clean(text, "Claude")


class OllamaSummarizer:
    """Resumen con un modelo de Ollama en la propia máquina.

    Args:
        client: Cliente HTTP.
        base_url: ``OLLAMA_URL``.
        model: ``OLLAMA_MODEL``.
        timeout_seconds: Lo máximo que se espera (en CPU tarda).
    """

    def __init__(
        self, client: httpx2.AsyncClient, base_url: str, model: str, *, timeout_seconds: float
    ) -> None:
        self._client = client
        self._url = f"{base_url.rstrip('/')}/api/chat"
        self._model = model
        self._timeout = timeout_seconds

    @property
    def name(self) -> str:
        """``ollama/<modelo>``."""
        return f"ollama/{self._model}"

    async def summarize(self, source: SummaryInput) -> str:
        """Pide el resumen al modelo local.

        Args:
            source: La transcripción y sus hallazgos.

        Returns:
            El resumen.

        Raises:
            SummarizerUnavailableError: Si Ollama no respondió o respondió vacío.
        """
        data = await _post(
            self._client,
            "Ollama",
            self._url,
            headers={},
            body={
                "model": self._model,
                "stream": False,
                "options": {"temperature": TEMPERATURE},
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt(source)},
                ],
            },
            timeout=self._timeout,
        )
        message = data.get("message") or {}
        return _clean(
            str(message.get("content", "")) if isinstance(message, dict) else "", "Ollama"
        )
