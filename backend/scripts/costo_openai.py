"""Lo que cobra OpenAI, medido con el ``usage`` de cada respuesta (F7, ADR-0007).

``comparar_motores`` y ``evaluar_ia`` cuelgan ``UsageMeter`` de su cliente
HTTP (``event_hooks``) para sumar lo que dice cada respuesta de OpenAI que
costó, sin tocar los adaptadores:

- ``/v1/audio/transcriptions``: gpt-transcribe cobra por duración
  (``usage.type = "duration"``, en segundos); gpt-4o-transcribe-diarize, por
  fichas de audio y de texto (``usage.type = "tokens"``). Medido el 14/12/2026
  (``tests/fixtures/openai/``).
- ``/v1/responses``: fichas de entrada (las de caché más baratas) y de salida,
  razonamiento incluido.

No hace: no lee ni guarda el texto de las respuestas (solo ``usage`` y
``model``) ni la llave; no llama a nadie.
"""

import json
from dataclasses import dataclass
from typing import Any

import httpx2

TRANSCRIPTIONS_PATH = "/v1/audio/transcriptions"
RESPONSES_PATH = "/v1/responses"
SECONDS_PER_MINUTE = 60
TOKENS_PER_MILLION = 1_000_000
# Precios de la página de OpenAI del 14/12/2026, los mismos con que se midió
# el costo de la F7 (diseño A1 y A4). VERIFICAR con la factura: cambian.
# gpt-transcribe cobra por minuto de audio.
TEXT_USD_PER_MINUTE = 0.0045
# gpt-4o-transcribe-diarize (y los gpt-4o-*-transcribe) cobran por fichas, en
# USD por millón: audio de entrada, texto de entrada y texto de salida.
AUDIO_INPUT_USD_PER_MTOK = 6.0
TEXT_INPUT_USD_PER_MTOK = 2.5
TEXT_OUTPUT_USD_PER_MTOK = 10.0
# Análisis (/v1/responses), en USD por millón: entrada, entrada de caché y salida.
ANALYSIS_USD_PER_MTOK = {"gpt-6-luna": (0.10, 0.01, 0.50)}


@dataclass(slots=True)
class Spend:
    """Lo que se gastó en una o varias respuestas.

    Attributes:
        requests: Respuestas con ``usage``.
        usd: Costo en dólares (``None`` si alguna no tiene precio conocido).
        billed_seconds: Segundos de audio cobrados por duración.
        input_tokens: Fichas de entrada (audio y texto).
        output_tokens: Fichas de salida (con el razonamiento).
        reasoning_tokens: Cuántas de las de salida fueron razonamiento.
    """

    requests: int = 0
    usd: float | None = 0.0
    billed_seconds: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0

    def add(self, other: "Spend") -> None:
        """Suma otro gasto a este.

        Args:
            other: El gasto que se suma.
        """
        self.requests += other.requests
        self.usd = None if self.usd is None or other.usd is None else self.usd + other.usd
        self.billed_seconds += other.billed_seconds
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.reasoning_tokens += other.reasoning_tokens


def _int(data: dict[str, Any], *keys: str) -> int:
    value: Any = data
    for key in keys:
        value = value.get(key) if isinstance(value, dict) else None
    return int(value) if isinstance(value, int | float) else 0


def transcription_spend(usage: dict[str, Any]) -> Spend:
    """Lo que costó una transcripción, según su ``usage``.

    Args:
        usage: El objeto ``usage`` de la respuesta.

    Returns:
        El gasto; con ``usd = None`` si el tipo de cobro no se conoce.
    """
    if usage.get("type") == "duration":
        seconds = float(usage.get("seconds") or 0)
        return Spend(1, seconds / SECONDS_PER_MINUTE * TEXT_USD_PER_MINUTE, seconds)
    if usage.get("type") == "tokens":
        audio = _int(usage, "input_token_details", "audio_tokens")
        text = _int(usage, "input_token_details", "text_tokens")
        output = _int(usage, "output_tokens")
        usd = (
            audio * AUDIO_INPUT_USD_PER_MTOK
            + text * TEXT_INPUT_USD_PER_MTOK
            + output * TEXT_OUTPUT_USD_PER_MTOK
        ) / TOKENS_PER_MILLION
        return Spend(1, usd, input_tokens=_int(usage, "input_tokens"), output_tokens=output)
    return Spend(1, None)


def analysis_spend(model: str, usage: dict[str, Any]) -> Spend:
    """Lo que costó un análisis de ``/v1/responses``, según su ``usage``.

    Args:
        model: El modelo que respondió («gpt-6-luna-2026-…» o «gpt-6-luna»).
        usage: El objeto ``usage`` de la respuesta.

    Returns:
        El gasto; con ``usd = None`` si el modelo no tiene precio aquí.
    """
    tokens_in = _int(usage, "input_tokens")
    cached = _int(usage, "input_tokens_details", "cached_tokens")
    tokens_out = _int(usage, "output_tokens")
    # La respuesta trae el modelo con fecha («gpt-6-luna-2026-11-20»).
    prices = next((p for name, p in ANALYSIS_USD_PER_MTOK.items() if model.startswith(name)), None)
    usd = None
    if prices is not None:
        price_in, price_cached, price_out = prices
        usd = (
            (tokens_in - cached) * price_in + cached * price_cached + tokens_out * price_out
        ) / TOKENS_PER_MILLION
    return Spend(
        1,
        usd,
        input_tokens=tokens_in,
        output_tokens=tokens_out,
        reasoning_tokens=_int(usage, "output_tokens_details", "reasoning_tokens"),
    )


class UsageMeter:
    """Suma el ``usage`` de las respuestas de OpenAI que pasan por un cliente HTTP.

    Se cuelga así: ``httpx2.AsyncClient(event_hooks={"response": [meter.on_response]})``.
    Los scripts mandan un audio a la vez, así que ``take`` después de cada uno
    da lo que costó ese audio (las dos peticiones del híbrido incluidas).
    """

    def __init__(self) -> None:
        self._spend = Spend()

    async def on_response(self, response: httpx2.Response) -> None:
        """Lee el ``usage`` de una respuesta exitosa de OpenAI.

        Args:
            response: La respuesta (el gancho la recibe antes que el adaptador).
        """
        path = response.request.url.path
        if response.status_code != httpx2.codes.OK or not path.endswith(
            (TRANSCRIPTIONS_PATH, RESPONSES_PATH)
        ):
            return
        await response.aread()
        try:
            data = json.loads(response.content)
        except ValueError:
            return
        usage = data.get("usage") if isinstance(data, dict) else None
        if not isinstance(usage, dict):
            return
        if path.endswith(RESPONSES_PATH):
            self._spend.add(analysis_spend(str(data.get("model") or ""), usage))
        else:
            self._spend.add(transcription_spend(usage))

    def take(self) -> Spend:
        """Lo gastado desde la última vez, y empieza de cero.

        Returns:
            El gasto acumulado.
        """
        spend, self._spend = self._spend, Spend()
        return spend
