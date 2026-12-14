"""Motores del resumen con servidores falsos: nunca llaman a la nube (F4).

Las respuestas siguen el formato documentado de la API de mensajes de
Anthropic y de ``/api/chat`` de Ollama, con textos inventados (CLAUDE.md §7).
"""

import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from app.adapters.analysis import build_analyst, build_summarizer
from app.adapters.analysis.extractive import ExtractiveSummarizer
from app.adapters.analysis.llm import (
    ANTHROPIC_VERSION,
    MAX_SUMMARY_TOKENS,
    ClaudeSummarizer,
    OllamaSummarizer,
)
from app.adapters.analysis.openai import OpenAIAnalyst
from app.adapters.analysis.prompt import MAX_TRANSCRIPT_CHARS, SYSTEM_PROMPT, user_prompt
from app.application.ports.summarizer import SummaryInput
from app.core.config import Settings
from app.domain.analysis import Finding, SummarizerUnavailableError
from app.domain.transcription import Segment

pytestmark = pytest.mark.anyio

KEY = "llave-de-prueba"
Handler = Callable[[httpx2.Request], httpx2.Response]
SEGMENTS = (
    Segment("A", 0, 4, "¿Ya llegó el pollo?"),
    Segment("B", 4.5, 9, "Diez kilos. El patrón dice que el jueves."),
    Segment("A", 9.5, 12, "Va."),
    Segment("B", 61, 65, "Y trae el fierro."),
)
SOURCE = SummaryInput(
    SEGMENTS,
    (
        Finding(0, 8, 16, 0, 1, 10, "el pollo", "Cocaína"),
        Finding(1, 5, 10, 4.5, 2, 10, "kilos", ""),
        Finding(1, 12, 21, 4.5, 3, 10, "el patrón", "Jefe"),
        Finding(3, 7, 16, 61, 4, 20, "fierro", "Arma"),
    ),
    {10: "Narcotráfico", 20: "Homicidio y armas"},
)


def client_with(handler: Handler) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(transport=httpx2.MockTransport(handler))


def settings(**values: Any) -> Settings:
    # Explícito: el .env de la máquina puede pedir otro motor o traer llaves.
    base: dict[str, Any] = {
        "transcriber": "fixture",
        "summarizer": "extractive",
        "anthropic_api_key": None,
        "assemblyai_api_key": None,
        "elevenlabs_api_key": None,
        "openai_api_key": None,
    }
    return Settings(postgres_password="x", auth_mode="dev", **{**base, **values})


# --- sin IA ---------------------------------------------------------------------


async def test_extractivo_cuenta_temas_y_cita_los_renglones_con_mas_hallazgos() -> None:
    summary = await ExtractiveSummarizer().summarize(SOURCE)

    assert summary == (
        "Conversación de 2 hablantes (01:05). "
        "Toca: Narcotráfico («el pollo», «kilos», «el patrón»); Homicidio y armas («fierro»). "
        "Lo más relevante: «¿Ya llegó el pollo?» (hablante A, 00:00). "
        "«Diez kilos. El patrón dice que el jueves.» (hablante B, 00:04). "
        "«Y trae el fierro.» (hablante B, 01:01)."
    )
    assert ExtractiveSummarizer().name == "extractivo"


async def test_extractivo_sin_hallazgos_ni_texto() -> None:
    empty = await ExtractiveSummarizer().summarize(SummaryInput((), (), {}))

    assert (
        empty == "Conversación de 0 hablantes (00:00). No se encontraron palabras del diccionario."
    )


# --- la instrucción ---------------------------------------------------------------


def test_la_instruccion_lleva_la_transcripcion_y_lo_detectado() -> None:
    prompt = user_prompt(SOURCE)

    assert "[00:00] A: ¿Ya llegó el pollo?" in prompt
    assert "[01:01] B: Y trae el fierro." in prompt
    assert "- Narcotráfico: «el pollo» (Cocaína)" in prompt
    assert "- Narcotráfico: «kilos»\n" in prompt
    assert "- Homicidio y armas: «fierro» (Arma)" in prompt
    assert "inventes" in SYSTEM_PROMPT


def test_la_instruccion_corta_las_llamadas_largas() -> None:
    long = SummaryInput((Segment("A", 0, 1, "palabra " * 5000),), (), {})

    prompt = user_prompt(long)

    assert "[…la transcripción sigue]" in prompt
    assert "- Ninguna." in prompt
    assert len(prompt) < MAX_TRANSCRIPT_CHARS + 500


# --- Claude -------------------------------------------------------------------------


async def test_claude_manda_la_llave_y_lee_el_texto() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(
            200,
            json={
                "id": "msg_prueba",
                "type": "message",
                "role": "assistant",
                "content": [
                    {"type": "text", "text": "  Dos personas hablan de una entrega. "},
                    {"type": "text", "text": "Mencionan un arma."},
                ],
                "stop_reason": "end_turn",
            },
        )

    summarizer = ClaudeSummarizer(client_with(handler), KEY, "claude-prueba", timeout_seconds=5)
    summary = await summarizer.summarize(SOURCE)

    body = json.loads(seen[0].content)
    assert summary == "Dos personas hablan de una entrega. Mencionan un arma."
    assert str(seen[0].url) == "https://api.anthropic.com/v1/messages"
    assert seen[0].headers["x-api-key"] == KEY
    assert seen[0].headers["anthropic-version"] == ANTHROPIC_VERSION
    assert body["model"] == "claude-prueba"
    assert body["max_tokens"] == MAX_SUMMARY_TOKENS
    assert body["system"] == SYSTEM_PROMPT
    assert body["messages"] == [{"role": "user", "content": user_prompt(SOURCE)}]
    assert summarizer.name == "claude/claude-prueba"


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx2.Response(401, json={"type": "error"}), "rechazó la llave"),
        (httpx2.Response(529, json={"type": "error"}), "no pudo hacer el resumen"),
        (httpx2.Response(200, text="no es json"), "no se entiende"),
        (httpx2.Response(200, json={"content": []}), "vacío"),
        (httpx2.Response(200, json=["raro"]), "vacío"),
    ],
)
async def test_claude_fallas(response: httpx2.Response, message: str) -> None:
    summarizer = ClaudeSummarizer(client_with(lambda _: response), KEY, "claude-prueba")

    with pytest.raises(SummarizerUnavailableError, match=message):
        await summarizer.summarize(SOURCE)


async def test_claude_sin_conexion() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("sin red", request=request)

    summarizer = ClaudeSummarizer(client_with(handler), KEY, "claude-prueba")

    with pytest.raises(SummarizerUnavailableError, match="No se pudo conectar con Claude"):
        await summarizer.summarize(SOURCE)


# --- Ollama -------------------------------------------------------------------------


async def test_ollama_lee_el_mensaje() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(
            200,
            json={
                "model": "modelo-prueba",
                "message": {"role": "assistant", "content": "Hablan de una entrega."},
                "done": True,
            },
        )

    summarizer = OllamaSummarizer(
        client_with(handler), "http://127.0.0.1:11434/", "modelo-prueba", timeout_seconds=5
    )

    summary = await summarizer.summarize(SOURCE)
    body = json.loads(seen[0].content)

    assert summary == "Hablan de una entrega."
    assert str(seen[0].url) == "http://127.0.0.1:11434/api/chat"
    assert body["stream"] is False
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert summarizer.name == "ollama/modelo-prueba"


async def test_ollama_mensaje_raro() -> None:
    summarizer = OllamaSummarizer(
        client_with(lambda _: httpx2.Response(200, json={"message": "texto"})),
        "http://127.0.0.1:11434",
        "modelo-prueba",
        timeout_seconds=5,
    )

    with pytest.raises(SummarizerUnavailableError, match="Ollama respondió un resumen vacío"):
        await summarizer.summarize(SOURCE)


# --- elegir el motor ----------------------------------------------------------------


def test_elige_el_motor_de_la_configuracion() -> None:
    client = client_with(lambda _: httpx2.Response(200))

    assert isinstance(build_summarizer(settings(), client), ExtractiveSummarizer)
    assert isinstance(
        build_summarizer(settings(summarizer="claude", anthropic_api_key=KEY), client),
        ClaudeSummarizer,
    )
    assert isinstance(build_summarizer(settings(summarizer="ollama"), client), OllamaSummarizer)


def test_claude_sin_llave_no_arranca() -> None:
    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY"):
        settings(summarizer="claude")


def test_build_summarizer_openai_da_extractivo() -> None:
    client = client_with(lambda _: httpx2.Response(200))
    configured = settings(summarizer="openai", openai_api_key=KEY)

    # El resumen lo hace el analista; este es solo el respaldo.
    assert isinstance(build_summarizer(configured, client), ExtractiveSummarizer)


def test_build_analyst_solo_con_openai() -> None:
    client = client_with(lambda _: httpx2.Response(200))

    assert build_analyst(settings(), client) is None
    assert build_analyst(settings(summarizer="claude", anthropic_api_key=KEY), client) is None
    analyst = build_analyst(
        settings(summarizer="openai", openai_api_key=KEY, openai_analysis_model="otro"), client
    )
    assert isinstance(analyst, OpenAIAnalyst)
    assert analyst.name == "openai/otro"
    # Si alguien arma la configuración sin validarla, tampoco arranca sin llave.
    unchecked = Settings.model_construct(summarizer="openai", openai_api_key=None)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        build_analyst(unchecked, client)
