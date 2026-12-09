"""``GET /api/v1/events``: avisos en vivo para que la pantalla se actualice sola.

Viene del localizador (su ADR-0007). Esta ruta deja una conexión abierta
(*Server-Sent Events*, ``text/event-stream``) por la que el servidor avisa
cada cambio que la persona puede ver: así la cola «En proceso» avanza sola
mientras el trabajador transcribe.

- ``event: change`` con ``{"type", "id", "mine", "stage"}``: qué tipo de
  cosa cambió (``audio``, ``case`` o ``dictionary``), su id y, si es un
  audio, su etapa. **Nunca** el nombre del audio, su texto ni nombres: la
  pantalla vuelve a pedir lo suyo por las rutas de siempre, que aplican sus
  permisos;
- ``event: ready``: ya está conectada; su ``id`` es desde dónde sigue;
- ``event: resync``: se perdieron avisos; volver a pedir todo;
- ``: ping`` cada ``EVENTS_HEARTBEAT_SECONDS``, para que nadie corte una
  conexión callada.

Pasa por el mismo candado que las demás rutas (cookie o llave). Cada
conexión dura a lo más ``EVENTS_STREAM_MAX_SECONDS``; la pantalla se
reconecta con ``?after=<último id>`` y recibe lo que pasó en medio.

Lleva ``X-Accel-Buffering: no`` para que nginx entregue cada aviso al
momento (y ``nginx/transcriptor.conf.template`` apaga el búfer de esta ruta).

No hace: no decide qué avisos ve cada quien (``Change.visible_to``) ni lee
el flujo (``ChangeHub``).
"""

import json
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import StreamingResponse

from app.api.auth import CurrentUser
from app.api.errors import error_responses
from app.application.use_cases.changes import ChangeHub, Notice, NoticeKind
from app.domain.access import AuthUser
from app.domain.errors import ServiceUnavailableError

router = APIRouter(prefix="/events", tags=["avisos en vivo"])

MEDIA_TYPE = "text/event-stream"
# Un id del stream de Redis («1733338200000-0»): milisegundos y secuencia.
EVENT_ID_PATTERN = r"^\d{1,20}-\d{1,20}$"
_EVENT_ID_MAX_CHARS = 41
_PING = b": ping\n\n"
_UNAVAILABLE = "Los avisos en vivo no están disponibles; la pantalla se actualiza cada minuto."
# Que ningún intermediario guarde ni junte los avisos: nginx los manda al
# momento (X-Accel-Buffering) y el navegador nunca los reutiliza.
_HEADERS = {
    "Cache-Control": "no-store",
    "X-Accel-Buffering": "no",
}


@dataclass(frozen=True, slots=True)
class EventsTiming:
    """Tiempos del flujo (de ``Settings``; las pruebas los acortan).

    Attributes:
        heartbeat_seconds: Cada cuánto un ``ping`` si no pasa nada.
        max_seconds: Cuánto dura cada conexión.
    """

    heartbeat_seconds: float
    max_seconds: float


def get_change_hub(request: Request) -> ChangeHub:
    """El repartidor armado al arrancar (las pruebas lo reemplazan).

    Raises:
        ServiceUnavailableError: Si la API arrancó sin avisos.
    """
    hub: ChangeHub | None = getattr(request.app.state, "change_hub", None)
    if hub is None:
        raise ServiceUnavailableError(_UNAVAILABLE)
    return hub


def get_events_timing(request: Request) -> EventsTiming:
    """Los tiempos del flujo (los pone ``create_app``)."""
    timing: EventsTiming = request.app.state.events_timing
    return timing


Hub = Annotated[ChangeHub, Depends(get_change_hub)]
Timing = Annotated[EventsTiming, Depends(get_events_timing)]


def format_notice(notice: Notice, user: AuthUser) -> bytes:
    """Una cosa del flujo en el formato de Server-Sent Events.

    Args:
        notice: Lo que se manda.
        user: Quién lo recibe (para ``mine``).

    Returns:
        Los bytes del evento, terminados en línea vacía.
    """
    if notice.kind is NoticeKind.PING:
        return _PING
    data: dict[str, object] = {}
    if notice.change is not None:
        data = notice.change.public(user)
    lines = []
    if notice.event_id is not None:
        lines.append(f"id: {notice.event_id}")
    lines.append(f"event: {notice.kind.value}")
    lines.append(f"data: {json.dumps(data, separators=(',', ':'))}")
    return ("\n".join(lines) + "\n\n").encode()


async def stream_notices(  # noqa: PLR0913 — la petición, quién, desde dónde y los tiempos.
    request: Request,
    hub: ChangeHub,
    user: AuthUser,
    after: str | None,
    timing: EventsTiming,
    *,
    clock: Callable[[], float] = time.monotonic,
) -> AsyncIterator[bytes]:
    """El cuerpo de la respuesta: avisos hasta el tope de tiempo o la desconexión.

    Args:
        request: La petición (para notar que el navegador se fue).
        hub: El repartidor.
        user: Quién está conectado.
        after: El último id que vio, si reconecta.
        timing: Los tiempos del flujo.
        clock: Reloj en segundos (las pruebas lo cambian).

    Yields:
        Cada evento ya en formato de Server-Sent Events.
    """
    deadline = clock() + timing.max_seconds
    notices = hub.watch(user, after, timing.heartbeat_seconds)
    try:
        async for notice in notices:
            yield format_notice(notice, user)
            # El ping llega a más tardar cada heartbeat_seconds: el tope se
            # revisa seguido aunque no pase nada.
            if clock() >= deadline or await request.is_disconnected():
                break
    finally:
        await notices.aclose()


@router.get(
    "",
    summary="Avisos en vivo (Server-Sent Events)",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {MEDIA_TYPE: {}},
            "description": "Flujo de avisos: change, ready, resync y ping.",
        },
        **error_responses(503),
    },
)
async def events(  # noqa: PLR0913 — la petición, quién, sus dependencias y el cursor.
    request: Request,
    user: CurrentUser,
    hub: Hub,
    timing: Timing,
    *,
    after: Annotated[
        str | None,
        Query(
            pattern=EVENT_ID_PATTERN,
            max_length=_EVENT_ID_MAX_CHARS,
            description="Último id recibido, para ponerse al día al reconectar.",
        ),
    ] = None,
    last_event_id: Annotated[str | None, Header(max_length=_EVENT_ID_MAX_CHARS)] = None,
) -> StreamingResponse:
    """Abre el flujo de avisos de cambio de lo que la persona puede ver.

    Solo trae ids: la pantalla vuelve a pedir los datos por las rutas de
    siempre. Si reconecta con ``after`` (o ``Last-Event-ID``, el que manda
    el navegador solo), primero recibe lo que se perdió.
    """
    return StreamingResponse(
        stream_notices(request, hub, user, after or last_event_id, timing),
        media_type=MEDIA_TYPE,
        headers=_HEADERS,
    )
