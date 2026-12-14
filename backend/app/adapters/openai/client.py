"""Cliente HTTP para la API de OpenAI (F7, ADR-0007).

Reúne lo que CLAUDE.md §6.1 pide a toda llamada externa:

1. **La llave** va solo en el encabezado ``Authorization``: nunca en la URL,
   en un mensaje de error ni en los logs.
2. **Reintentos con espera creciente** (1 s, 2 s, 4 s… hasta 8 s, con
   tenacity) solo ante lo que se arregla solo: 429 por velocidad (respetando
   ``Retry-After``), 500/502/503/504, tiempo agotado y red caída.
3. **Sin reintento** ante falta de saldo (``insufficient_quota``,
   ``credit_balance_exhausted``: reintentar solo gasta tiempo), 400, 401,
   403, 404 ni 413.
4. **Tope de peticiones simultáneas** por proceso (``OPENAI_MAX_CONCURRENCY``).
5. **Traducción de errores** a ``OpenAIError``: qué pasó (``OpenAIFailure``),
   el código HTTP y los campos ``type``/``code``/``param`` de OpenAI, limpios.
   **Nunca** lee ``error.message``: el 401 repite la llave enmascarada.

Sabe mandar JSON (``/v1/responses``) y formularios multipart con campos
repetidos (``keywords[]``, ``include[]`` de ``/v1/audio/transcriptions``).

Toma fragmentos de ``monitor-noticias@9e78a4f``
(``backend/app/adapters/providers/http.py``: la espera de ``build_wait``, el
semáforo y la traducción por código; ver docs/piezas-del-localizador.md).

Lo usan los adaptadores ``adapters/transcription/openai.py`` y
``adapters/analysis/openai.py``. No hace: no conoce los modelos ni registra
cuerpos de petición o de respuesta.
"""

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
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

Sleep = Callable[[float], Awaitable[None]]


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
    """La falla de una respuesta 4xx o 5xx (sin leer ``error.message``)."""
    status = response.status_code
    try:
        body = response.json()
    except ValueError:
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
        # Con data=[...] repetido httpx2 2.13.1 truena (medido el 14/12/2026);
        # como archivos sin nombre, cada campo es una parte simple del formulario.
        parts: list[tuple[str, tuple[str | None, bytes] | tuple[str, bytes, str]]] = [
            (name, (None, value.encode())) for name, value in fields
        ]
        parts.append(("file", (file.filename, file.content, file.mime_type)))
        return await self._send(path, timeout, {"files": parts})

    async def _send(self, path: str, timeout: float, payload: dict[str, Any]) -> dict[str, Any]:
        retrying = AsyncRetrying(
            stop=stop_after_attempt(self._max_attempts),
            retry=retry_if_exception(_retryable),
            wait=_wait,
            sleep=self._sleep,
            reraise=True,
        )
        data: dict[str, Any] | None = None
        async for attempt in retrying:
            with attempt:
                try:
                    data = await self._attempt(path, timeout, payload)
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
        if data is None:  # pragma: no cover - tenacity siempre corre al menos un intento
            raise OpenAIError(OpenAIFailure.BAD_RESPONSE)
        return data

    async def _attempt(self, path: str, timeout: float, payload: dict[str, Any]) -> dict[str, Any]:
        async with self._semaphore:
            try:
                response = await self._client.post(
                    self._base_url + path, headers=self._headers, timeout=timeout, **payload
                )
            except httpx2.TransportError:
                # Incluye el tiempo agotado. Sin la excepción original: arrastra la petición.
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
