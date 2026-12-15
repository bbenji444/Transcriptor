"""Cliente HTTP para la API de OpenAI (F7, ADR-0007).

Reúne lo que CLAUDE.md §6.1 pide a toda llamada externa:

1. **La llave** va solo en el encabezado ``Authorization``: nunca en la URL,
   en un mensaje de error ni en los logs.
2. **Reintentos con espera creciente** (1 s, 2 s, 4 s… hasta 8 s, con
   tenacity) solo ante lo que se arregla solo: 429 por velocidad (respetando
   ``Retry-After``), 500/502/503/504, tiempo agotado y red caída.
3. **Sin reintento** ante falta de saldo (``insufficient_quota``,
   ``credit_balance_exhausted``: reintentar solo gasta tiempo), 400, 401,
   403, 404 ni 413, ni ante un stream que se quedó callado o pasó su tope
   (``TIMEOUT``: reintentar una petición que no contesta solo multiplica la
   espera).
4. **Tope de peticiones simultáneas** por proceso (``OPENAI_MAX_CONCURRENCY``).
5. **Traducción de errores** a ``OpenAIError``: qué pasó (``OpenAIFailure``),
   el código HTTP y los campos ``type``/``code``/``param`` de OpenAI, limpios.
   **Nunca** lee ``error.message``: el 401 repite la llave enmascarada.

Sabe mandar JSON (``/v1/responses``) y formularios multipart con campos
repetidos (``keywords[]``, ``include[]`` de ``/v1/audio/transcriptions``), y
leer en stream (SSE) la respuesta de un formulario (``stream_form``, el
diarize): una petición del diarize sin stream que tarda más de unos 2 min
nunca regresa, y con stream sí (medido el 14/12/2026).

Toma fragmentos de ``monitor-noticias@9e78a4f``
(``backend/app/adapters/providers/http.py``: la espera de ``build_wait``, el
semáforo y la traducción por código; ver docs/piezas-del-localizador.md).

Lo usan los adaptadores ``adapters/transcription/openai.py`` y
``adapters/analysis/openai.py``. No hace: no conoce los modelos ni registra
cuerpos de petición o de respuesta.
"""

import asyncio
import io
import json
import logging
import re
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from enum import StrEnum
from typing import Any

import httpx2
from tenacity import (
    AsyncRetrying,
    RetryCallState,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import APP_VERSION

logger = logging.getLogger(__name__)

# Espera entre reintentos: 1 s, 2 s, 4 s… con tope de 8 s (la del monitor).
_RETRY_WAIT_MIN_SECONDS = 1.0
_RETRY_WAIT_MAX_SECONDS = 8.0
# Más que esto no se espera dentro de una petición: el audio regresa a la
# cola y el trabajador lo reintenta con su propia espera (30 s, 60 s…).
_RETRY_AFTER_MAX_SECONDS = 30.0
_MS_PER_SECOND = 1000.0
# 1 intento + 3 reintentos: con 1 + 2 + 4 s de espera, un tropiezo pasajero
# se libra en menos de 10 s.
_DEFAULT_MAX_ATTEMPTS = 4
# Los códigos con que OpenAI dice «sin saldo» en un 429 (su guía de errores).
_NO_CREDIT = frozenset({"insufficient_quota", "credit_balance_exhausted"})
# type/code/param se recortan y se limpian: son constantes de OpenAI, pero
# vienen de fuera y van a los logs y a las decisiones (``param`` de keywords).
_ERROR_FIELD_CHARS = 64
_ERROR_FIELD_OK = re.compile(r"[^a-z0-9_.\[\]-]")
_AUTH_STATUSES = frozenset({401, 403})
_NOT_FOUND = 404
_TOO_LARGE = 413
_TOO_MANY_REQUESTS = 429
_SERVER_ERROR = 500
_CLIENT_ERROR = 400
# Con este nombre se presenta el módulo; sin él httpx2 manda uno genérico.
USER_AGENT = f"transcriptor/{APP_VERSION}"
# Con stream (medido el 14/12/2026, guion sintético de 21 min): el primer
# evento llegó a los 19 s y nunca pasaron más de 14 s entre dos. 120 s sin
# ningún evento es que OpenAI ya no va a contestar. Cuentan desde que se
# terminó de subir el archivo: la subida depende del enlace, no de OpenAI.
_STREAM_READ_TIMEOUT_SECONDS = 120.0
# Cada evento SSE llega en una línea «data: {...}» y el flujo termina con
# «data: [DONE]» (respuestas grabadas del 14/12/2026).
_SSE_DATA = "data:"
_SSE_DONE = "[DONE]"

Sleep = Callable[[float], Awaitable[None]]
# Las partes de un formulario multipart: campos sin nombre de archivo y el archivo.
_FormParts = list[tuple[str, tuple[str | None, bytes] | tuple[str, io.BytesIO, str]]]


class OpenAIFailure(StrEnum):
    """Qué salió mal al hablar con OpenAI."""

    AUTH = "auth"  # 401, 403
    NO_CREDIT = "no_credit"  # 429 por falta de saldo
    RATE_LIMIT = "rate_limit"  # 429 por velocidad
    SERVER = "server"  # 5xx
    NETWORK = "network"  # tiempo agotado o sin conexión
    NOT_FOUND = "not_found"  # 404 (modelo que ya no existe)
    TOO_LARGE = "too_large"  # 413
    BAD_REQUEST = "bad_request"  # otro 4xx
    BAD_RESPONSE = "bad_response"  # 2xx que no es JSON de objeto
    TIMEOUT = "timeout"  # el stream se quedó callado o pasó su tope total


_RETRYABLE = frozenset({OpenAIFailure.RATE_LIMIT, OpenAIFailure.SERVER, OpenAIFailure.NETWORK})


class OpenAIError(Exception):
    """Una falla de OpenAI, sin el cuerpo ni el mensaje de su respuesta (pueden traer la llave).

    Attributes:
        failure: Qué pasó.
        status: El código HTTP (``None`` si no hubo respuesta).
        code: ``error.code`` o, si no viene, ``error.type``, limpio.
        param: ``error.param``, limpio («keywords», «chunking_strategy»…).
        retry_after: Los segundos que OpenAI pidió esperar en un 429, si los dijo.
    """

    def __init__(
        self,
        failure: OpenAIFailure,
        *,
        status: int | None = None,
        code: str = "",
        param: str = "",
        retry_after: float | None = None,
    ) -> None:
        self.failure = failure
        self.status = status
        self.code = code
        self.param = param
        self.retry_after = retry_after
        super().__init__(f"OpenAI: {failure} (HTTP {status or '-'}, {code or 'sin código'})")

    @property
    def retryable(self) -> bool:
        """Si conviene volver a intentar (velocidad, falla del servidor o de la red)."""
        return self.failure in _RETRYABLE


@dataclass(frozen=True, slots=True)
class OpenAIOptions:
    """Configuración del cliente.

    Attributes:
        api_key: La llave (``OPENAI_API_KEY``, secreta; no sale en el ``repr``).
        base_url: Dirección de la API.
        max_concurrency: Peticiones simultáneas por proceso.
        max_attempts: Intentos en total (1 = sin reintentos).
    """

    # repr=False: un log, un assert o un traceback con variables locales no
    # la imprime (la llave solo viaja en el encabezado Authorization).
    api_key: str = field(repr=False)
    base_url: str = "https://api.openai.com"
    max_concurrency: int = 4
    max_attempts: int = _DEFAULT_MAX_ATTEMPTS


@dataclass(frozen=True, slots=True)
class FormFile:
    """El archivo de un formulario multipart.

    Attributes:
        filename: Su nombre (siempre neutro: ``audio-<id>.<ext>``).
        content: Los bytes.
        mime_type: Su tipo.
    """

    filename: str
    content: bytes
    mime_type: str


def _clean(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return _ERROR_FIELD_OK.sub("", value[:_ERROR_FIELD_CHARS])


def _retry_after(headers: httpx2.Headers) -> float | None:
    """Los segundos de ``retry-after-ms`` o ``Retry-After`` (segundos o fecha HTTP)."""
    # VERIFICAR: que OpenAI mande retry-after-ms (lo mandan otras API; si no
    # viene, se usa Retry-After).
    milliseconds = headers.get("retry-after-ms")
    if milliseconds:
        try:
            return max(0.0, float(milliseconds) / _MS_PER_SECOND)
        except ValueError:
            pass
    value = headers.get("retry-after")
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        return None
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


def _failure(response: httpx2.Response) -> OpenAIError:
    """La falla de una respuesta 4xx o 5xx (sin leer ``error.message``).

    Si el cuerpo no se pudo leer (en el stream, uno cortado a la mitad:
    ``ResponseNotRead``), la falla sale solo del código HTTP.
    """
    status = response.status_code
    try:
        body = response.json()
    except (ValueError, httpx2.StreamError):
        body = None
    error = body.get("error") if isinstance(body, dict) else None
    fields: dict[str, Any] = error if isinstance(error, dict) else {}
    kind, code, param = (
        _clean(fields.get("type")),
        _clean(fields.get("code")),
        _clean(fields.get("param")),
    )
    retry_after: float | None = None
    if status in _AUTH_STATUSES:
        failure = OpenAIFailure.AUTH
    elif status == _NOT_FOUND:
        failure = OpenAIFailure.NOT_FOUND
    elif status == _TOO_LARGE:
        failure = OpenAIFailure.TOO_LARGE
    elif status == _TOO_MANY_REQUESTS:
        if kind in _NO_CREDIT or code in _NO_CREDIT:
            failure = OpenAIFailure.NO_CREDIT
        else:
            failure = OpenAIFailure.RATE_LIMIT
            retry_after = _retry_after(response.headers)
    elif status >= _SERVER_ERROR:
        failure = OpenAIFailure.SERVER
    else:
        failure = OpenAIFailure.BAD_REQUEST
    return OpenAIError(
        failure, status=status, code=code or kind, param=param, retry_after=retry_after
    )


_exponential = wait_exponential(min=_RETRY_WAIT_MIN_SECONDS, max=_RETRY_WAIT_MAX_SECONDS)


def _wait(state: RetryCallState) -> float:
    """La espera antes del siguiente intento: exponencial, o lo que pidió OpenAI tras un 429."""
    base = _exponential(state)
    error = state.outcome.exception() if state.outcome else None
    if (
        isinstance(error, OpenAIError)
        and error.failure is OpenAIFailure.RATE_LIMIT
        and error.retry_after is not None
    ):
        return max(base, min(error.retry_after, _RETRY_AFTER_MAX_SECONDS))
    return base


def _retryable(error: BaseException) -> bool:
    return isinstance(error, OpenAIError) and error.retryable


def _form_parts(fields: Sequence[tuple[str, str]], file: FormFile) -> _FormParts:
    """Los campos y el archivo de un formulario multipart.

    Con data=[...] repetido httpx2 2.13.1 truena (medido el 14/12/2026);
    como archivos sin nombre, cada campo es una parte simple del formulario.
    El archivo va como ``BytesIO``: así httpx2 lo manda en pedazos de 64 KiB
    y su tope de escritura (por escritura) solo corta una subida atorada.
    En bytes iría en una sola escritura, y con un enlace lento el tope
    cortaría una subida que sí avanza. httpx2 lo regresa al inicio en cada
    intento.
    """
    parts: _FormParts = [(name, (None, value.encode())) for name, value in fields]
    parts.append(("file", (file.filename, io.BytesIO(file.content), file.mime_type)))
    return parts


def _transport_failure(error: httpx2.HTTPError) -> OpenAIError:
    """La falla de un error de httpx2 en el stream, sin la excepción original.

    Un tiempo agotado leyendo (``ReadTimeout``) es ``TIMEOUT``: el stream se
    quedó callado. Lo demás de la red (conexión rechazada, sin red, tiempo
    agotado al conectar o una subida atorada, ``WriteTimeout``) es
    ``NETWORK`` y se reintenta.
    """
    if isinstance(error, httpx2.ReadTimeout):
        return OpenAIError(OpenAIFailure.TIMEOUT)
    if isinstance(error, httpx2.TransportError):
        return OpenAIError(OpenAIFailure.NETWORK)
    return OpenAIError(OpenAIFailure.BAD_RESPONSE)


class _UploadWatch(httpx2.AsyncByteStream):
    """El cuerpo de una petición, que avisa cuando se terminó de mandar.

    httpx2 manda todo el cuerpo antes de leer la respuesta: el aviso marca
    cuándo OpenAI ya tiene el audio, y desde ahí corren los topes del stream.
    """

    def __init__(self, body: httpx2.AsyncByteStream, on_sent: Callable[[], None]) -> None:
        self._body = body
        self._on_sent = on_sent

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for chunk in self._body:
            yield chunk
        self._on_sent()

    async def aclose(self) -> None:
        await self._body.aclose()


async def _next_data(lines: AsyncIterator[str]) -> str | None:
    """Lo que trae la siguiente línea ``data:``; ``None`` si el flujo se cerró.

    Las líneas vacías, los comentarios («:») y los demás campos de SSE no
    cuentan como evento.
    """
    while True:
        try:
            line = await anext(lines)
        except StopAsyncIteration:
            return None
        if line.startswith(_SSE_DATA):
            return line[len(_SSE_DATA) :].strip()


class OpenAIClient:
    """Las peticiones a OpenAI, con la llave, reintentos, tope y errores traducidos.

    Args:
        client: Cliente HTTP compartido (la API o el trabajador lo crean y lo cierran).
        options: Llave, dirección, tope de simultáneas e intentos.
        sleep: Función de espera entre intentos; las pruebas la reemplazan.
    """

    def __init__(
        self, client: httpx2.AsyncClient, options: OpenAIOptions, *, sleep: Sleep = asyncio.sleep
    ) -> None:
        self._client = client
        self._base_url = options.base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {options.api_key}", "User-Agent": USER_AGENT}
        self._max_attempts = options.max_attempts
        self._semaphore = asyncio.Semaphore(options.max_concurrency)
        self._sleep = sleep

    async def post_json(
        self, path: str, body: Mapping[str, object], *, timeout: float
    ) -> dict[str, Any]:
        """Manda un cuerpo JSON y devuelve la respuesta como objeto.

        Args:
            path: La ruta («/v1/responses»).
            body: El cuerpo (sin la llave: va en el encabezado).
            timeout: Lo máximo que se espera cada intento, en segundos.

        Returns:
            El objeto JSON de la respuesta.

        Raises:
            OpenAIError: Si OpenAI no respondió bien tras los intentos.
        """
        return await self._send(path, timeout, {"json": dict(body)})

    async def post_form(
        self, path: str, fields: Sequence[tuple[str, str]], file: FormFile, *, timeout: float
    ) -> dict[str, Any]:
        """Manda un formulario multipart con un archivo.

        Los campos van como partes sueltas: así se pueden repetir
        (``keywords[]``, ``include[]``).

        Args:
            path: La ruta («/v1/audio/transcriptions»).
            fields: Pares nombre y valor, en orden; se pueden repetir nombres.
            file: El archivo, que va en el campo ``file``.
            timeout: Lo máximo que se espera cada intento, en segundos.

        Returns:
            El objeto JSON de la respuesta.

        Raises:
            OpenAIError: Si OpenAI no respondió bien tras los intentos.
        """
        return await self._send(path, timeout, {"files": _form_parts(fields, file)})

    async def stream_form(
        self,
        path: str,
        fields: Sequence[tuple[str, str]],
        file: FormFile,
        *,
        deadline: float,
        read_timeout: float = _STREAM_READ_TIMEOUT_SECONDS,
    ) -> AsyncGenerator[dict[str, Any]]:
        """Manda un formulario multipart y lee la respuesta en stream (SSE), evento por evento.

        Cada evento es el JSON de una línea ``data:``; el flujo termina en
        ``data: [DONE]`` o cuando OpenAI lo cierra. Un 4xx o 5xx antes del
        flujo se lee y se reintenta igual que en ``post_form``; ya empezado el
        flujo no se reintenta (lo leído no se puede volver a pedir a la
        mitad: reintenta el trabajador). Ocupa un lugar del tope de
        simultáneas desde el primer intento hasta que se cierra; quien lo lea
        debe cerrarlo (``contextlib.aclosing``).

        Los topes corren desde que se termina de subir el archivo: la subida
        depende del enlace y solo la limita el tope por operación de httpx2
        (una subida atorada es ``NETWORK`` y se reintenta).

        Args:
            path: La ruta («/v1/audio/transcriptions»).
            fields: Pares nombre y valor, en orden (con ``stream=true``).
            file: El archivo, que va en el campo ``file``.
            deadline: El tope total en segundos, desde que se terminó de
                subir el archivo hasta el último evento.
            read_timeout: Lo más que se espera un evento (o los encabezados
                de la respuesta, ya subido el archivo), en segundos.

        Yields:
            Cada evento, en orden.

        Raises:
            OpenAIError: ``TIMEOUT`` si pasan ``read_timeout`` segundos sin
                ningún evento o se pasa el ``deadline``; la falla del 4xx o
                5xx tras los intentos; ``NETWORK`` si el flujo se corta a la
                mitad; ``BAD_RESPONSE`` si un evento no es JSON de objeto.
        """
        parts = _form_parts(fields, file)
        async with self._semaphore:
            response, ends_at = await self._retrying(
                path, lambda: self._open_stream(path, parts, read_timeout, deadline)
            )
            lines = response.aiter_lines()
            try:
                while True:
                    data = await self._stream_data(path, lines, read_timeout, ends_at)
                    if data is None or data == _SSE_DONE:
                        return
                    try:
                        event = json.loads(data)
                    except ValueError:
                        raise OpenAIError(OpenAIFailure.BAD_RESPONSE) from None
                    if not isinstance(event, dict):
                        raise OpenAIError(OpenAIFailure.BAD_RESPONSE)
                    yield event
            finally:
                if isinstance(lines, AsyncGenerator):
                    await lines.aclose()
                await response.aclose()

    async def _open_stream(
        self, path: str, parts: _FormParts, read_timeout: float, deadline: float
    ) -> tuple[httpx2.Response, float]:
        """Un intento de abrir el stream: la respuesta 2xx con el flujo sin leer y cuándo vence.

        Mientras sube el archivo no corre ningún reloj (solo el tope por
        operación de httpx2). Al terminar la subida corren ``read_timeout``
        para los encabezados y ``deadline`` para todo el stream.
        """
        if deadline <= 0:
            # Nada que esperar: no se sube un audio que se cobra y no se lee.
            raise OpenAIError(OpenAIFailure.TIMEOUT)
        loop = asyncio.get_running_loop()
        request = self._client.build_request(
            "POST", self._base_url + path, headers=self._headers, files=parts, timeout=read_timeout
        )
        sent_at: list[float] = []
        try:
            async with asyncio.timeout(None) as clock:

                def sent() -> None:
                    # Además del tope de httpx2 (por lectura), uno del reloj:
                    # cubre también una respuesta que nunca manda sus encabezados.
                    sent_at.append(loop.time())
                    clock.reschedule(sent_at[0] + min(read_timeout, deadline))

                if isinstance(request.stream, httpx2.AsyncByteStream):
                    request.stream = _UploadWatch(request.stream, sent)
                response = await self._client.send(request, stream=True)
        except TimeoutError:
            raise OpenAIError(OpenAIFailure.TIMEOUT) from None
        except httpx2.HTTPError as error:
            raise _transport_failure(error) from None
        if response.status_code >= _CLIENT_ERROR:
            try:
                await response.aread()
            except httpx2.HTTPError:
                # Sin cuerpo que leer: la falla sale solo del código HTTP.
                pass
            finally:
                await response.aclose()
            raise _failure(response)
        # Si la respuesta llegó sin que se terminara de subir, el tope corre desde ya.
        return response, (sent_at[0] if sent_at else loop.time()) + deadline

    async def _stream_data(
        self, path: str, lines: AsyncIterator[str], read_timeout: float, ends_at: float
    ) -> str | None:
        """Lo que trae el siguiente evento, con el tope por evento y el total."""
        remaining = ends_at - asyncio.get_running_loop().time()
        try:
            if remaining <= 0:
                raise OpenAIError(OpenAIFailure.TIMEOUT)
            try:
                # El reloj y no solo httpx2: un comentario («: ping») no cuenta
                # como evento, pero sí le daría vida a la lectura de httpx2.
                async with asyncio.timeout(min(read_timeout, remaining)):
                    return await _next_data(lines)
            except TimeoutError:
                raise OpenAIError(OpenAIFailure.TIMEOUT) from None
            except httpx2.HTTPError as error:
                raise _transport_failure(error) from None
        except OpenAIError as error:
            logger.warning(
                "OpenAI dejó de contestar el stream",
                extra={"endpoint": path, "failure": str(error.failure)},
            )
            raise

    async def _send(self, path: str, timeout: float, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._retrying(path, lambda: self._attempt(path, timeout, payload))

    async def _retrying[T](self, path: str, once: Callable[[], Awaitable[T]]) -> T:
        """Corre ``once`` con los reintentos de tenacity y anota cada error (sin cuerpos)."""
        retrying = AsyncRetrying(
            stop=stop_after_attempt(self._max_attempts),
            retry=retry_if_exception(_retryable),
            wait=_wait,
            sleep=self._sleep,
            reraise=True,
        )
        results: list[T] = []
        async for attempt in retrying:
            with attempt:
                try:
                    results.append(await once())
                except OpenAIError as error:
                    logger.warning(
                        "OpenAI respondió con error",
                        extra={
                            "endpoint": path,
                            "status": error.status,
                            "failure": str(error.failure),
                            "code": error.code,
                            "attempt": attempt.retry_state.attempt_number,
                        },
                    )
                    raise
        if not results:  # pragma: no cover - tenacity siempre corre al menos un intento
            raise OpenAIError(OpenAIFailure.BAD_RESPONSE)
        return results[0]

    async def _attempt(self, path: str, timeout: float, payload: dict[str, Any]) -> dict[str, Any]:
        async with self._semaphore:
            try:
                response = await self._client.post(
                    self._base_url + path, headers=self._headers, timeout=timeout, **payload
                )
            except httpx2.TransportError:
                # Incluye el tiempo agotado: sin stream, un ReadTimeout se
                # reintenta como siempre. Sin la excepción original: arrastra la petición.
                raise OpenAIError(OpenAIFailure.NETWORK) from None
            except httpx2.HTTPError:
                raise OpenAIError(OpenAIFailure.BAD_RESPONSE) from None
        if response.status_code >= _CLIENT_ERROR:
            raise _failure(response)
        try:
            data = response.json()
        except ValueError:
            raise OpenAIError(OpenAIFailure.BAD_RESPONSE, status=response.status_code) from None
        if not isinstance(data, dict):
            raise OpenAIError(OpenAIFailure.BAD_RESPONSE, status=response.status_code)
        return data
