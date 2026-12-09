"""El candado de la API: quién hace cada petición (ADR-0042).

Toda ruta bajo ``/api/v1`` pide una de estas dos cosas, salvo las públicas
(``/health``, ``/app-config``, los pasos de ``/auth/login…`` y
``/auth/logout``):

- **cookie de sesión** ``transcriptor_sesion``: el token interno que se abre al
  entrar con usuario, contraseña y código (ADR-0043). Es ``HttpOnly`` (el
  JavaScript no la puede leer), ``SameSite=Strict`` y, en peticiones que
  cambian algo, el encabezado ``Origin`` debe ser el mismo servidor (CSRF);
- **llave de sistema en** ``Authorization: Bearer orc_live_…`` (otros
  programas, como las APIs de OpenAI o Claude; ADR-0042).

Con ``AUTH_MODE=dev`` (la PC y las pruebas) no se pide nada: todo va a
nombre de ``DEV_USER``, con el rol que tiene en la base (superusuario si no
está dada de alta).

Al reconocer a la persona, la guarda en ``request.state.user`` y en el
contexto de la base (seguridad por filas, ``access_scope``).

Detrás del gateway de Oráculo (ADR-0119) cada petición llega con la llave
de la persona en ``Bearer`` y con ``X-Oraculo-*``: un 401 explica que la
llave la da Oráculo, y si la llave no es de quien dice Oráculo queda una
advertencia en el log.

No hace: no revisa llaves ni sesiones por sí mismo (eso es de
``Authenticator``) ni decide qué puede hacer cada rol en cada ruta (lo
piden las rutas con ``require_superuser_user``).
"""

import ipaddress
import logging
from collections.abc import Awaitable, Callable
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Request, Response, status

from app.adapters.persistence.access_scope import set_user_scope
from app.api.errors import error_response
from app.application.use_cases.access import Authenticator, require_superuser
from app.domain.access import AuthUser, Role
from app.domain.errors import (
    AuthenticationRequiredError,
    DomainError,
    ForbiddenError,
    TooManyAttemptsError,
)

API_PREFIX = "/api/v1"
# Nombre propio: con el localizador (8081) en la misma máquina, una cookie
# llamada igual se pisaría, porque el navegador no separa cookies por puerto.
SESSION_COOKIE = "transcriptor_sesion"
# Rutas que se abren sin llave: el diagnóstico (lo usan make status y la
# actualización automática), la configuración pública y entrar/salir.
PUBLIC_PATHS = frozenset(
    {
        f"{API_PREFIX}/health",
        f"{API_PREFIX}/app-config",
        f"{API_PREFIX}/auth/login",
        f"{API_PREFIX}/auth/login/password",
        f"{API_PREFIX}/auth/login/enroll",
        f"{API_PREFIX}/auth/login/enroll/confirm",
        f"{API_PREFIX}/auth/login/code",
        f"{API_PREFIX}/auth/logout",
    }
)
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_BEARER = "bearer "
_NEED_KEY = "Entra con tu usuario y contraseña."
_BAD_ORIGIN = "Petición rechazada: no viene de la pantalla del transcriptor."
_GATEWAY_NEED_KEY = (
    "Oráculo no mandó una llave válida para el transcriptor. "
    "Pide al administrador que revise tu llave en Oráculo."
)
# Encabezados que pone el gateway de Oráculo (ADR-0119). nginx los borra si
# la petición no viene de sus IP. Solo sirven para la bitácora y para saber
# que se entró por Oráculo: quién es la persona lo dice siempre la llave.
ORACULO_USER_HEADER = "x-oraculo-user"
ORACULO_USER_ID_HEADER = "x-oraculo-user-id"
ORACULO_MODULE_HEADER = "x-oraculo-module"
# Parejas (usuario de Oráculo, dueño de la llave) distintas que se recuerdan
# para avisar una sola vez. Con el tope, una avalancha de nombres inventados
# no hace crecer la memoria sin fin; pasado el tope se vuelve a avisar.
_MAX_REPORTED_MISMATCHES = 1000

logger = logging.getLogger(__name__)


def dev_user(username: str) -> AuthUser:
    """La persona fija del modo ``dev`` (superusuario, id 0)."""
    return AuthUser(0, username, username.capitalize(), Role.SUPERUSER)


async def resolve_dev_user(
    username: str, find: Callable[[str], Awaitable[AuthUser | None]]
) -> AuthUser:
    """La persona del modo ``dev`` con su id de verdad en ``users``.

    Lo que corre el reloj (búsquedas automáticas) va a nombre del id que
    está en la base; con el id 0 de ``dev_user`` los avisos en vivo de esas
    corridas no le salían como suyos («mine» falso) y ni «Automáticas» ni el
    historial se actualizaban solos (QA, 04/12/2026).

    También lleva su rol de la base (Benji, 07/12/2026: «quiero verlo como el
    usuario prueba»): con ``DEV_USER=prueba`` se ve la pantalla de una
    persona normal (créditos, sin «Accesos»). Sin la persona en la base queda
    superusuario, como siempre en ``dev``.

    Args:
        username: ``DEV_USER``.
        find: Busca a la persona por su nombre de usuario en la base.

    Returns:
        La persona con el id y el rol de la base, o ``dev_user`` (id 0) si no está
        dada de alta o la base no contesta (la API arranca igual).

    Example:
        >>> # await resolve_dev_user("benji", store_lookup) -> AuthUser(1, "benji", …)
    """
    fallback = dev_user(username)
    try:
        found = await find(username)
    except Exception:  # Sin base al arrancar en la PC: se sigue con el id 0.
        logger.warning("No se pudo leer el id del usuario de desarrollo; se usa el 0")
        return fallback
    if found is None:
        return fallback
    return found


def client_ip(request: Request) -> str | None:
    """IP de quien pide, o ``None`` si no es una IP válida.

    uvicorn ya la toma de ``X-Forwarded-For`` cuando viene de nginx. El
    cliente de pruebas dice ``testclient`` y ``audit_log.ip`` es ``inet``:
    guardar texto rompería la bitácora.
    """
    host = request.client.host if request.client else None
    if host is None:
        return None
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return None


def _same_origin(request: Request) -> bool:
    source = request.headers.get("origin") or request.headers.get("referer")
    if not source:
        return False
    return urlsplit(source).netloc == request.headers.get("host", "")


async def _identify(request: Request) -> AuthUser:
    authenticator: Authenticator = request.app.state.authenticator
    header = request.headers.get("authorization", "")
    if header.lower().startswith(_BEARER):
        return await authenticator.from_bearer(header[len(_BEARER) :].strip(), client_ip(request))
    token = request.cookies.get(SESSION_COOKIE)
    # Sin entrada con contraseña (ADR-0121) solo vale la llave que manda
    # Oráculo en cada petición: una cookie de antes no deja la sesión viva
    # después de salir de Oráculo (ADR-0123). El 401 además la borra.
    if not token or getattr(request.app.state, "password_login", None) is None:
        raise AuthenticationRequiredError(_NEED_KEY)
    if request.method not in _SAFE_METHODS and not _same_origin(request):
        raise ForbiddenError(_BAD_ORIGIN)
    return await authenticator.from_session(token)


def install_auth(app: FastAPI) -> None:
    """Pone el candado a todas las rutas de ``/api/v1`` (menos las públicas).

    Args:
        app: La aplicación; debe tener ``app.state.auth_mode`` y, en modo
            ``keys``, ``app.state.authenticator``.
    """
    app.state.gateway_mismatches = set()

    @app.middleware("http")
    async def auth_guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        path = request.url.path
        if not path.startswith(f"{API_PREFIX}/") or path in PUBLIC_PATHS:
            return await call_next(request)
        if request.app.state.auth_mode == "dev":
            user: AuthUser = request.app.state.dev_auth_user
        else:
            try:
                user = await _identify(request)
            except (AuthenticationRequiredError, TooManyAttemptsError, ForbiddenError) as error:
                return _refusal(_gateway_refusal(request, error))
            _check_gateway_user(request, user)
        request.state.user = user
        # El resto de la petición corre en otra tarea que hereda este contexto.
        set_user_scope(user)
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-store")
        return response


def via_gateway(request: Request) -> bool:
    """Si la petición llegó por el gateway de Oráculo (``/m/transcriptor/``).

    Lo dice ``X-Oraculo-Module``, que nginx solo deja pasar cuando la
    petición viene de las IP de ``ORACULO_GATEWAY_IPS`` (ADR-0119).

    Args:
        request: La petición.

    Returns:
        ``True`` si trae el encabezado del gateway.
    """
    return bool(request.headers.get(ORACULO_MODULE_HEADER, "").strip())


def _oraculo_fields(request: Request) -> dict[str, str]:
    return {
        "oraculo_user": request.headers.get(ORACULO_USER_HEADER, ""),
        "oraculo_user_id": request.headers.get(ORACULO_USER_ID_HEADER, ""),
        "oraculo_module": request.headers.get(ORACULO_MODULE_HEADER, ""),
    }


def _gateway_refusal(request: Request, error: DomainError) -> DomainError:
    """Detrás del gateway, un 401 es culpa de la llave que pegó Oráculo.

    El analista no tiene usuario ni contraseña del monitor que escribir: el
    mensaje lo manda con el administrador de Oráculo. El log dice de quién
    era la petición para que el administrador sepa qué llave revisar.
    """
    if not via_gateway(request) or not isinstance(error, AuthenticationRequiredError):
        return error
    logger.warning(
        "Oráculo mandó una petición sin llave válida del transcriptor",
        extra={**_oraculo_fields(request), "path": request.url.path},
    )
    return AuthenticationRequiredError(_GATEWAY_NEED_KEY)


def _check_gateway_user(request: Request, user: AuthUser) -> None:
    """Avisa en el log si la llave no es de quien dice Oráculo.

    Si el administrador pegó en Oráculo la llave de otra persona, el monitor
    actuaría a nombre de esa otra persona sin que nadie lo note. Quién es la
    persona lo sigue diciendo la llave (los encabezados no la cambian); esto
    solo deja rastro. Se avisa una vez por pareja para no llenar el log con
    cada consulta de avance de una búsqueda.
    """
    oraculo_user = request.headers.get(ORACULO_USER_HEADER, "").strip()
    if not via_gateway(request) or not oraculo_user:
        return
    if oraculo_user.casefold() == user.username.casefold():
        return
    reported: set[tuple[str, str]] = request.app.state.gateway_mismatches
    pair = (oraculo_user, user.username)
    if pair in reported:
        return
    if len(reported) < _MAX_REPORTED_MISMATCHES:
        reported.add(pair)
    logger.warning(
        "La llave que mandó Oráculo es de otra persona del transcriptor",
        extra={**_oraculo_fields(request), "monitor_user": user.username},
    )


def _refusal(error: DomainError) -> Response:
    status_code = status.HTTP_403_FORBIDDEN
    if isinstance(error, AuthenticationRequiredError):
        status_code = status.HTTP_401_UNAUTHORIZED
    elif isinstance(error, TooManyAttemptsError):
        status_code = status.HTTP_429_TOO_MANY_REQUESTS
    response = error_response(status_code, error.code, error.message, error.details)
    if status_code == status.HTTP_401_UNAUTHORIZED:
        # Que el navegador olvide una cookie vencida.
        response.delete_cookie(SESSION_COOKIE, path="/api")
    return response


def get_current_user(request: Request) -> AuthUser:
    """La persona de la petición (la puso el candado).

    Raises:
        AuthenticationRequiredError: Si la ruta no pasó por el candado.
    """
    user: AuthUser | None = getattr(request.state, "user", None)
    if user is None:
        raise AuthenticationRequiredError(_NEED_KEY)
    return user


def require_superuser_user(request: Request) -> AuthUser:
    """Dependencia de las rutas solo para superusuarios.

    Raises:
        ForbiddenError: Si es un usuario normal.
    """
    user = get_current_user(request)
    require_superuser(user)
    return user


CurrentUser = Annotated[AuthUser, Depends(get_current_user)]
SuperUser = Annotated[AuthUser, Depends(require_superuser_user)]
