"""La API de respuestas de OpenAI (``POST /v1/responses``) con JSON estricto (F7, ADR-0007).

Confirmado con la documentación de OpenAI y una respuesta real del 14/12/2026
(gpt-6-luna, audio sintético):

- cuerpo: ``model``, ``instructions``, ``input`` (mensajes), ``reasoning.effort``,
  ``max_output_tokens``, ``store`` y
  ``text.format = {type: "json_schema", name, schema, strict: true}``;
- respuesta: el JSON en ``output[]`` (los de ``type = "message"``) →
  ``content[]`` con ``type = "output_text"``, o ``refusal`` si el modelo se
  niega; antes puede venir un elemento ``reasoning``;
- ``status = "incomplete"`` con ``incomplete_details.reason`` si se cortó;
- uso: ``usage.input_tokens``, ``usage.output_tokens`` (incluye el
  razonamiento) y ``usage.output_tokens_details.reasoning_tokens``.

``store: false`` pide a OpenAI no guardar la conversación para consultarla
después (la transcripción es confidencial).

Toma fragmentos de ``monitor-noticias@9e78a4f``:
``backend/app/adapters/llm/openai.py`` (``request_body``, ``output_text`` y
``usage_of``) y ``backend/app/adapters/llm/common.py`` (``RETRY_NOTE`` y
``RETRY_ERROR_CHARS``, idénticos); ver docs/piezas-del-localizador.md.

Lo usa ``adapters/analysis/openai.py``. No hace: no manda nada (eso es
``OpenAIClient``) ni valida el JSON de la respuesta.
"""

from dataclasses import dataclass
from typing import Any

RESPONSES_PATH = "/v1/responses"
# Lo que se agrega al pedir de nuevo tras un JSON que no cumplió el esquema
# (idéntico al del monitor).
RETRY_NOTE = (
    "\n\nTu respuesta anterior no cumplió el esquema. Error: {error}\n"
    "Responde de nuevo SOLO con el JSON válido."
)
# Cuánto del error de validación se le devuelve a la IA (el del monitor).
RETRY_ERROR_CHARS = 500


@dataclass(frozen=True, slots=True)
class Usage:
    """Las fichas que cobró una respuesta.

    Attributes:
        input_tokens: Las de la petición.
        output_tokens: Las de la respuesta (con el razonamiento).
        reasoning_tokens: Cuántas de las de respuesta fueron razonamiento.
    """

    input_tokens: int
    output_tokens: int
    reasoning_tokens: int


def request_body(  # noqa: PLR0913 - son los campos del cuerpo; con nombre se leen mejor
    model: str,
    instructions: str,
    user_text: str,
    *,
    name: str,
    schema: dict[str, Any],
    effort: str,
    max_output_tokens: int,
) -> dict[str, Any]:
    """El cuerpo de la petición a ``/v1/responses``.

    Args:
        model: El modelo («gpt-6-luna»).
        instructions: La instrucción del sistema.
        user_text: Lo que va como mensaje de la persona.
        name: Nombre del esquema JSON (lo exige el modo estricto).
        schema: El esquema estricto de la respuesta.
        effort: Esfuerzo de razonamiento («none», «low», «medium» o «high»).
        max_output_tokens: Tope de la respuesta (razonamiento incluido).

    Returns:
        El cuerpo JSON.
    """
    return {
        "model": model,
        "instructions": instructions,
        "input": [{"role": "user", "content": user_text}],
        "reasoning": {"effort": effort},
        "max_output_tokens": max_output_tokens,
        "store": False,
        "text": {"format": {"type": "json_schema", "name": name, "schema": schema, "strict": True}},
    }


def _contents(data: dict[str, Any]) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    for item in data.get("output") or []:
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        parts.extend(part for part in item.get("content") or [] if isinstance(part, dict))
    return parts


def output_text(data: dict[str, Any]) -> str:
    """El texto JSON de la respuesta.

    Args:
        data: Respuesta de ``/v1/responses``.

    Returns:
        El texto de la primera parte ``output_text``, o ``""`` si no hay
        (respuesta cortada o rechazo): la validación lo marcará inválido.
    """
    for part in _contents(data):
        if part.get("type") == "output_text":
            return str(part.get("text") or "")
    return ""


def refusal_of(data: dict[str, Any]) -> bool:
    """Si el modelo se negó a responder (alguna parte ``refusal``).

    Args:
        data: Respuesta de ``/v1/responses``.

    Returns:
        ``True`` si hay un rechazo.
    """
    return any(part.get("type") == "refusal" for part in _contents(data))


def incomplete_reason(data: dict[str, Any]) -> str | None:
    """Por qué se cortó la respuesta, si se cortó.

    Args:
        data: Respuesta de ``/v1/responses``.

    Returns:
        ``incomplete_details.reason`` («max_output_tokens», «content_filter»…),
        ``""`` si se cortó sin decir por qué, o ``None`` si no se cortó.
    """
    if data.get("status") != "incomplete":
        return None
    details = data.get("incomplete_details")
    reason = details.get("reason") if isinstance(details, dict) else None
    return str(reason) if reason else ""


def _count(value: object) -> int:
    try:
        return max(0, int(value)) if isinstance(value, int | float | str) else 0
    except ValueError:
        return 0


def usage_of(data: dict[str, Any]) -> Usage:
    """Las fichas que reporta la respuesta.

    Args:
        data: Respuesta de ``/v1/responses``.

    Returns:
        Fichas de entrada, de salida y de razonamiento (0 si no vienen).
    """
    usage = data.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    details = usage.get("output_tokens_details")
    details = details if isinstance(details, dict) else {}
    return Usage(
        _count(usage.get("input_tokens")),
        _count(usage.get("output_tokens")),
        _count(details.get("reasoning_tokens")),
    )
