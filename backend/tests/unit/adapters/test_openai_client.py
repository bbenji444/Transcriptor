"""El cliente de OpenAI (F7) con un servidor falso: llave, multipart, stream, reintentos y errores.

Nunca llama a la nube. Los errores son el 401 y el 400 por duración grabados
(el 401 con el mensaje cambiado) y los 429 inventados de
``tests/fixtures/openai``; el stream es el del guion sintético
(``diarize-stream-corto-adaptado.sse``) (CLAUDE.md §7).
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import aclosing
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from typing import Any

import httpx2
import pytest

from app.adapters.openai.client import (
    USER_AGENT,
    FormFile,
    OpenAIClient,
    OpenAIError,
    OpenAIFailure,
    OpenAIOptions,
)

pytestmark = pytest.mark.anyio

KEY = "llave-de-prueba-que-no-sirve"
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "openai"
Handler = (
    Callable[[httpx2.Request], httpx2.Response]
    | Callable[[httpx2.Request], Coroutine[None, None, httpx2.Response]]
)
AUDIO = FormFile("audio-7.mp3", b"ID3-audio-sintetico", "audio/mpeg")


def recorded(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / name).read_text("utf-8"))
    return data


class Waits:
    def __init__(self) -> None:
        self.seconds: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.seconds.append(seconds)


def api(handler: Handler, waits: Waits | None = None, **options: Any) -> OpenAIClient:
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    return OpenAIClient(
        client,
        OpenAIOptions(KEY, base_url="https://openai.test/", **options),
        sleep=waits or Waits(),
    )


def replies(
    *responses: httpx2.Response | Exception,
) -> tuple[Callable[[httpx2.Request], httpx2.Response], list[httpx2.Request]]:
    """Un servidor que contesta en orden y guarda lo que recibió."""
    pending = list(responses)
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        reply = pending.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    return handler, seen


OK = httpx2.Response(200, json={"text": "listo"})


async def test_manda_la_llave_solo_en_el_encabezado() -> None:
    handler, seen = replies(OK)

    data = await api(handler).post_json("/v1/responses", {"model": "m"}, timeout=5)

    assert data == {"text": "listo"}
    request = seen[0]
    assert str(request.url) == "https://openai.test/v1/responses"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert request.headers["user-agent"] == USER_AGENT
    assert KEY not in str(request.url)
    assert KEY.encode() not in request.content
    assert json.loads(request.content) == {"model": "m"}


async def test_multipart_repite_keywords_e_include() -> None:
    handler, seen = replies(OK)
    fields = [
        ("model", "gpt-transcribe"),
        ("keywords[]", "el pollo"),
        ("keywords[]", "la merca"),
        ("include[]", "logprobs"),
    ]

    await api(handler).post_form("/v1/audio/transcriptions", fields, AUDIO, timeout=5)

    request = seen[0]
    body = request.content.decode("utf-8", "replace")
    assert request.headers["content-type"].startswith("multipart/form-data")
    assert body.count('name="keywords[]"') == 2
    assert "el pollo" in body
    assert "la merca" in body
    assert body.count('name="include[]"') == 1
    assert 'name="file"; filename="audio-7.mp3"' in body
    assert "ID3-audio-sintetico" in body


async def test_reintenta_429_de_velocidad_respetando_retry_after() -> None:
    rate = recorded("error-429-rate.json")
    later = format_datetime(datetime.now(UTC) + timedelta(seconds=20), usegmt=True)
    handler, seen = replies(
        httpx2.Response(429, json=rate, headers={"Retry-After": "5"}),
        httpx2.Response(429, json=rate, headers={"retry-after-ms": "2500"}),
        httpx2.Response(429, json=rate, headers={"Retry-After": later}),
        OK,
    )
    waits = Waits()

    assert await api(handler, waits).post_json("/v1/responses", {}, timeout=5) == {"text": "listo"}

    assert len(seen) == 4
    # La mayor entre la exponencial (1, 2, 4 s) y la que pidió OpenAI.
    assert waits.seconds[:2] == [5.0, 2.5]
    assert 15 < waits.seconds[2] <= 20


async def test_retry_after_raro_o_enorme() -> None:
    rate = recorded("error-429-rate.json")
    handler, _ = replies(
        httpx2.Response(429, json=rate, headers={"Retry-After": "600"}),
        httpx2.Response(429, json=rate, headers={"Retry-After": "pronto", "retry-after-ms": "x"}),
        httpx2.Response(429, json=rate, headers={"Retry-After": "Mon, 01 Jan 2001 00:00:00"}),
        httpx2.Response(429, json=rate),
        OK,
    )
    waits = Waits()

    await api(handler, waits, max_attempts=5).post_json("/v1/responses", {}, timeout=5)

    # Más de 30 s no se espera; lo que no se entiende, con la exponencial.
    assert waits.seconds == [30.0, 2.0, 4.0, 8.0]


async def test_reintenta_500_503_y_red() -> None:
    handler, seen = replies(
        httpx2.Response(500),
        httpx2.Response(503, text="<html>caído</html>"),
        httpx2.ConnectError("sin red"),
        OK,
    )
    waits = Waits()

    assert await api(handler, waits).post_json("/v1/responses", {}, timeout=5) == {"text": "listo"}

    assert len(seen) == 4
    assert waits.seconds == [1.0, 2.0, 4.0]


async def test_se_rinde_tras_los_intentos() -> None:
    handler, seen = replies(*[httpx2.ReadTimeout("lento") for _ in range(4)])

    with pytest.raises(OpenAIError) as caught:
        await api(handler).post_json("/v1/responses", {}, timeout=5)

    assert caught.value.failure is OpenAIFailure.NETWORK
    assert caught.value.retryable
    assert len(seen) == 4


@pytest.mark.parametrize(
    "body",
    [
        recorded("error-429-quota.json"),
        # Sin saldo prepagado (A11): basta con que lo diga el «code»…
        {"error": {"type": "invalid_request_error", "code": "credit_balance_exhausted"}},
        # …o solo el «type».
        {"error": {"type": "insufficient_quota", "code": None}},
    ],
    ids=["grabado", "credit_balance_exhausted", "solo-type"],
)
async def test_no_reintenta_falta_de_saldo(body: dict[str, Any]) -> None:
    handler, seen = replies(httpx2.Response(429, json=body))

    with pytest.raises(OpenAIError) as caught:
        await api(handler).post_json("/v1/responses", {}, timeout=5)

    assert caught.value.failure is OpenAIFailure.NO_CREDIT
    assert not caught.value.retryable
    assert len(seen) == 1


@pytest.mark.parametrize(
    ("status", "body", "failure"),
    [
        (400, {"error": {"type": "invalid_request_error", "param": "keywords[3]"}}, "bad_request"),
        (401, None, "auth"),
        (403, {"error": "no"}, "auth"),
        (404, {"error": {"code": "model_not_found"}}, "not_found"),
        (413, None, "too_large"),
    ],
)
async def test_no_reintenta_400_401_404_413(
    status: int, body: dict[str, Any] | None, failure: str
) -> None:
    response = httpx2.Response(status, json=body) if body else httpx2.Response(status, text="x")
    handler, seen = replies(response)

    with pytest.raises(OpenAIError) as caught:
        await api(handler).post_form("/v1/audio/transcriptions", [], AUDIO, timeout=5)

    assert caught.value.failure == failure
    assert caught.value.status == status
    assert len(seen) == 1
    if status == 400:
        assert (caught.value.code, caught.value.param) == ("invalid_request_error", "keywords[3]")


async def test_campos_del_error_se_recortan_y_limpian() -> None:
    dirty = {"error": {"code": "Raro <script>" + "x" * 100, "param": 7, "type": "t"}}
    handler, _ = replies(httpx2.Response(400, json=dirty))

    with pytest.raises(OpenAIError) as caught:
        await api(handler).post_json("/v1/responses", {}, timeout=5)

    assert caught.value.code == "aroscript" + "x" * 51
    assert caught.value.param == ""


@pytest.mark.parametrize(
    "response",
    [httpx2.Response(200, text="no es json"), httpx2.Response(200, json=["una", "lista"])],
)
async def test_respuesta_que_no_es_objeto(response: httpx2.Response) -> None:
    handler, _ = replies(response)

    with pytest.raises(OpenAIError) as caught:
        await api(handler).post_json("/v1/responses", {}, timeout=5)

    assert caught.value.failure is OpenAIFailure.BAD_RESPONSE
    assert caught.value.status == 200


async def test_otro_error_de_httpx2_es_respuesta_mala() -> None:
    handler, _ = replies(httpx2.DecodingError("cuerpo roto"))

    with pytest.raises(OpenAIError) as caught:
        await api(handler).post_json("/v1/responses", {}, timeout=5)

    assert caught.value.failure is OpenAIFailure.BAD_RESPONSE


async def test_respeta_el_tope_de_simultaneas() -> None:
    running = 0
    most = 0

    async def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal running, most
        del request
        running += 1
        most = max(most, running)
        for _ in range(5):
            await asyncio.sleep(0)
        running -= 1
        return OK

    client = api(handler, max_concurrency=2)

    await asyncio.gather(*(client.post_json("/v1/responses", {}, timeout=5) for _ in range(6)))

    assert most == 2


def test_la_llave_no_sale_en_el_repr_de_las_opciones() -> None:
    options = OpenAIOptions("sk-prueba-inventada")

    assert "sk-prueba" not in repr(options)
    assert "sk-prueba" not in f"{options}"
    assert "openai.com" in repr(options)


async def test_error_no_trae_mensaje_ni_llave(caplog: pytest.LogCaptureFixture) -> None:
    handler, _ = replies(httpx2.Response(401, json=recorded("error-401.json")))
    caplog.set_level(logging.DEBUG)

    with pytest.raises(OpenAIError) as caught:
        await api(handler).post_json("/v1/responses", {}, timeout=5)

    error = caught.value
    assert (error.failure, error.code) == (OpenAIFailure.AUTH, "invalid_api_key")
    for text in (str(error), repr(error.args)):
        assert "sk-" not in text
        assert "Incorrect" not in text
        assert KEY not in text
    assert caplog.records
    for record in caplog.records:
        # «taskName» («Task-82») lo pone asyncio y no es nuestro.
        extras = {k: v for k, v in record.__dict__.items() if k != "taskName"}
        logged = f"{record.getMessage()} {extras}"
        assert "sk-" not in logged
        assert "Incorrect" not in logged
        assert KEY not in logged


# --- stream (SSE) del diarize ------------------------------------------------------

TRANSCRIPTIONS = "/v1/audio/transcriptions"
STREAM_FIELDS = [("model", "gpt-4o-transcribe-diarize"), ("stream", "true")]
SSE = (FIXTURES / "diarize-stream-corto-adaptado.sse").read_bytes()
SEGMENT = b'data: {"type": "transcript.text.segment", "speaker": "A", "start": 0, "end": 1}\n\n'


def streaming(body: bytes | AsyncIterator[bytes]) -> httpx2.Response:
    return httpx2.Response(200, content=body, headers={"content-type": "text/event-stream"})


async def forever(chunk: bytes = b"", every: float = 3600.0) -> AsyncIterator[bytes]:
    """Un cuerpo que nunca termina: manda ``chunk`` cada ``every`` segundos."""
    while True:
        await asyncio.sleep(every)
        if chunk:
            yield chunk


async def collect(
    client: OpenAIClient, into: list[dict[str, Any]] | None = None, **options: float
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = [] if into is None else into
    stream = client.stream_form(
        TRANSCRIPTIONS, STREAM_FIELDS, AUDIO, **{"deadline": 60.0, **options}
    )
    async with aclosing(stream) as opened:
        async for event in opened:
            events.append(event)
    return events


async def test_stream_lee_los_eventos_hasta_done() -> None:
    # Un comentario antes y un evento después de [DONE] (no se lee). El
    # fixture termina en transcript.text.done, sin [DONE].
    body = b": comentario\n\n" + SSE + b'data: [DONE]\n\ndata: {"type": "despues"}\n\n'
    handler, seen = replies(streaming(body))

    events = await collect(api(handler))

    kinds = [event["type"] for event in events]
    assert kinds[0] == "transcript.text.delta"
    assert kinds[1:-1] == ["transcript.text.segment"] * 12
    assert kinds[-1] == "transcript.text.done"
    assert events[1]["speaker"] == "A"
    assert events[1]["start"] == 0.0
    request = seen[0]
    assert str(request.url) == "https://openai.test/v1/audio/transcriptions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert 'name="stream"\r\n\r\ntrue' in request.content.decode("utf-8", "replace")
    # Cada lectura espera 120 s: el tope del stream, no el de toda la petición.
    assert request.extensions["timeout"]["read"] == 120.0


async def test_stream_que_se_cierra_sin_done_termina() -> None:
    handler, _ = replies(streaming(SEGMENT + SEGMENT))

    events = await collect(api(handler))

    assert [event["speaker"] for event in events] == ["A", "A"]


@pytest.mark.parametrize(
    ("chunk", "every"),
    [(b"", 3600.0), (b": ping\n\n", 0.01)],
    ids=["callado", "solo-comentarios"],
)
async def test_stream_sin_eventos_da_timeout_y_no_reintenta(chunk: bytes, every: float) -> None:
    handler, seen = replies(streaming(forever(chunk, every)))

    with pytest.raises(OpenAIError) as caught:
        await collect(api(handler), read_timeout=0.1)

    assert caught.value.failure is OpenAIFailure.TIMEOUT
    assert not caught.value.retryable
    assert len(seen) == 1


async def test_stream_sin_encabezados_da_timeout_y_no_reintenta() -> None:
    seen: list[httpx2.Request] = []

    async def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        await asyncio.sleep(3600)
        return streaming(SSE)  # pragma: no cover - el tope corta antes

    with pytest.raises(OpenAIError) as caught:
        await collect(api(handler), read_timeout=0.1)

    assert caught.value.failure is OpenAIFailure.TIMEOUT
    assert len(seen) == 1


class SlowUpload(httpx2.AsyncBaseTransport):
    """Un servidor que recibe el archivo despacio (un enlace de subida lento) y luego contesta.

    Recibe el primer pedazo del cuerpo, tarda ``upload_seconds`` en el resto
    y contesta ``reply`` en cuanto termina; ``fail_first`` hace que el primer
    intento se atore a media subida (``WriteTimeout`` de httpx2).
    """

    def __init__(
        self, reply: httpx2.Response, upload_seconds: float, *, fail_first: bool = False
    ) -> None:
        self.reply = reply
        self.upload_seconds = upload_seconds
        self.fail_first = fail_first
        self.requests = 0
        self.received = 0
        self.largest = 0

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self.requests += 1
        assert isinstance(request.stream, httpx2.AsyncByteStream)
        first = True
        async for chunk in request.stream:
            self.received += len(chunk)
            self.largest = max(self.largest, len(chunk))
            if first:
                first = False
                if self.fail_first and self.requests == 1:
                    raise httpx2.WriteTimeout("la subida se atoró")
                await asyncio.sleep(self.upload_seconds)
        return self.reply


async def test_stream_la_subida_lenta_no_cuenta_en_el_tope_de_eventos() -> None:
    # 0.5 s subiendo el archivo, con 0.1 s de tope por evento y 0.3 s de
    # tope total: los dos relojes empiezan cuando OpenAI ya tiene el audio
    # (con un enlace lento la subida de un WAV de 24 MiB tarda minutos).
    server = SlowUpload(streaming(SSE), upload_seconds=0.5)
    client = OpenAIClient(
        httpx2.AsyncClient(transport=server),
        OpenAIOptions(KEY, base_url="https://openai.test/"),
        sleep=Waits(),
    )

    events = await collect(client, read_timeout=0.1, deadline=0.3)

    assert events[-1]["type"] == "transcript.text.done"
    assert server.requests == 1
    assert server.received > len(AUDIO.content)


async def test_el_archivo_se_sube_en_pedazos_de_64_kib() -> None:
    # httpx2 aplica su tope de escritura a cada escritura: con el archivo en
    # una sola (24 MiB), 120 s pedirían más de 1.6 Mbps de subida. En
    # pedazos de 64 KiB el tope solo detecta una subida atorada.
    big = FormFile("audio-7.mp3", b"\0" * (1024 * 1024), "audio/mpeg")
    server = SlowUpload(streaming(SSE), upload_seconds=0.0)
    client = OpenAIClient(
        httpx2.AsyncClient(transport=server),
        OpenAIOptions(KEY, base_url="https://openai.test/"),
        sleep=Waits(),
    )

    events: list[dict[str, Any]] = []
    stream = client.stream_form(TRANSCRIPTIONS, STREAM_FIELDS, big, deadline=60.0)
    async with aclosing(stream) as opened:
        events.extend([event async for event in opened])
    handler, seen = replies(OK)
    await api(handler).post_form(TRANSCRIPTIONS, STREAM_FIELDS, big, timeout=5)

    assert events[-1]["type"] == "transcript.text.done"
    assert server.received > len(big.content)
    assert server.largest <= 64 * 1024
    assert seen[0].content.count(b"\0") == len(big.content)


async def test_stream_subida_atorada_es_de_red_y_se_reintenta() -> None:
    server = SlowUpload(streaming(SSE), upload_seconds=0.0, fail_first=True)
    waits = Waits()
    client = OpenAIClient(
        httpx2.AsyncClient(transport=server),
        OpenAIOptions(KEY, base_url="https://openai.test/"),
        sleep=waits,
    )

    events = await collect(client)

    assert events[-1]["type"] == "transcript.text.done"
    assert server.requests == 2
    assert waits.seconds == [1.0]


async def test_stream_tope_total_corta_aunque_lleguen_eventos() -> None:
    handler, seen = replies(streaming(forever(SEGMENT, every=0.01)))
    events: list[dict[str, Any]] = []

    with pytest.raises(OpenAIError) as caught:
        await collect(api(handler), events, read_timeout=5.0, deadline=0.3)

    assert caught.value.failure is OpenAIFailure.TIMEOUT
    # Los eventos llegaban (nunca se pasó el tope entre dos): cortó el total.
    assert events
    assert len(seen) == 1


async def test_stream_400_lee_el_cuerpo() -> None:
    handler, seen = replies(httpx2.Response(400, json=recorded("error-400-duracion-1510s.json")))

    with pytest.raises(OpenAIError) as caught:
        await collect(api(handler))

    error = caught.value
    assert (error.failure, error.status, error.code) == (
        OpenAIFailure.BAD_REQUEST,
        400,
        "invalid_value",
    )
    assert not error.retryable
    assert len(seen) == 1


@pytest.mark.parametrize(
    ("status", "failure", "attempts"),
    [
        (502, OpenAIFailure.SERVER, 4),
        (429, OpenAIFailure.RATE_LIMIT, 4),
        (400, OpenAIFailure.BAD_REQUEST, 1),
    ],
)
@pytest.mark.parametrize(
    "cut", [httpx2.ReadError("se cayó"), httpx2.DecodingError("roto")], ids=["red", "cuerpo-roto"]
)
async def test_stream_error_con_el_cuerpo_cortado_sale_del_codigo_http(
    status: int, failure: OpenAIFailure, attempts: int, cut: Exception
) -> None:
    # Un proxy o una conexión caída cortan el cuerpo del error a la mitad:
    # la falla sale solo del código HTTP y se reintenta si toca (antes se
    # escapaba un ResponseNotRead de httpx2 y el audio se quedaba atorado).
    async def body() -> AsyncIterator[bytes]:
        yield b'{"error": {"co'
        raise cut

    handler, seen = replies(*[httpx2.Response(status, content=body()) for _ in range(attempts)])
    waits = Waits()

    with pytest.raises(OpenAIError) as caught:
        await collect(api(handler, waits))

    assert (caught.value.failure, caught.value.status, caught.value.code) == (failure, status, "")
    assert len(seen) == attempts


async def test_stream_conexion_rechazada_y_503_si_reintentan() -> None:
    handler, seen = replies(
        httpx2.ConnectError("conexión rechazada"),
        httpx2.Response(503, text="<html>caído</html>"),
        streaming(SSE),
    )
    waits = Waits()

    events = await collect(api(handler, waits))

    assert len(seen) == 3
    # Cada intento manda el archivo completo (httpx2 lo regresa al inicio).
    assert all(request.content.count(AUDIO.content) == 1 for request in seen)
    assert waits.seconds == [1.0, 2.0]
    assert events[-1]["type"] == "transcript.text.done"


async def test_stream_cortado_a_la_mitad_no_reintenta() -> None:
    async def cut(error: Exception) -> AsyncIterator[bytes]:
        yield SEGMENT
        raise error

    handler, seen = replies(
        streaming(cut(httpx2.ReadError("se cayó"))),
        streaming(cut(httpx2.ReadTimeout("lento"))),
        streaming(cut(httpx2.DecodingError("roto"))),
    )
    client = api(handler)
    failures = []
    for _ in range(3):
        events: list[dict[str, Any]] = []
        with pytest.raises(OpenAIError) as caught:
            await collect(client, events)
        assert len(events) == 1
        failures.append(caught.value.failure)

    # Lo ya leído no se puede volver a pedir a la mitad: reintenta el trabajador.
    assert failures == [OpenAIFailure.NETWORK, OpenAIFailure.TIMEOUT, OpenAIFailure.BAD_RESPONSE]
    assert len(seen) == 3


@pytest.mark.parametrize("line", [b"data: no es json\n\n", b"data: [1, 2]\n\n"])
async def test_stream_evento_que_no_es_objeto(line: bytes) -> None:
    handler, _ = replies(streaming(SEGMENT + line))

    with pytest.raises(OpenAIError) as caught:
        await collect(api(handler))

    assert caught.value.failure is OpenAIFailure.BAD_RESPONSE


async def test_stream_otro_error_de_httpx2_al_abrir() -> None:
    handler, seen = replies(httpx2.DecodingError("cuerpo roto"))

    with pytest.raises(OpenAIError) as caught:
        await collect(api(handler))

    assert caught.value.failure is OpenAIFailure.BAD_RESPONSE
    assert len(seen) == 1


async def test_stream_ocupa_un_lugar_del_tope_hasta_cerrarse() -> None:
    opened = asyncio.Event()
    release = asyncio.Event()

    async def slow_body() -> AsyncIterator[bytes]:
        yield SEGMENT
        opened.set()
        await release.wait()
        yield b"data: [DONE]\n\n"

    handler, _ = replies(streaming(slow_body()), OK)
    client = api(handler, max_concurrency=1)
    reading = asyncio.create_task(collect(client))
    await asyncio.wait_for(opened.wait(), timeout=5)

    posting = asyncio.create_task(client.post_json("/v1/responses", {}, timeout=5))
    await asyncio.sleep(0.05)
    assert not posting.done()

    release.set()
    assert len(await reading) == 1
    assert await posting == {"text": "listo"}


async def test_stream_errores_sin_llave_en_los_logs(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    handler, _ = replies(streaming(forever()))

    with pytest.raises(OpenAIError):
        await collect(api(handler), read_timeout=0.05)

    assert "OpenAI dejó de contestar el stream" in caplog.text
    for record in caplog.records:
        extras = {k: v for k, v in record.__dict__.items() if k != "taskName"}
        assert KEY not in f"{record.getMessage()} {extras}"
