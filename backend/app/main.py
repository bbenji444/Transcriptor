"""Punto de entrada de la API FastAPI del transcriptor.

Arma la aplicación: configuración, logs, conexiones (PostgreSQL y Redis), los
casos de uso que usan los routers y las rutas de ``/api/v1``. Lo arranca
uvicorn (``make up``): ``uvicorn app.main:app``.

Sigue la forma de ``app/main.py`` del localizador, con lo que este módulo
usa: el diagnóstico (``/health``), el acceso con llave (ingreso, sesiones,
«Accesos» y su bitácora), los créditos por minuto de audio (ADR-0005), los
audios y las carpetas (F3), el diccionario y el análisis (F4), los
reportes en PDF y HTML (F5) y los avisos en vivo a la pantalla. La
transcripción no corre aquí: la hace el trabajador (``app/worker.py``, desde
la F3), que toma los audios de la cola.

No hace: no tiene lógica de negocio; solo conecta piezas.
"""

import asyncio
import signal
import threading
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import FrameType

from fastapi import FastAPI
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from app.adapters.cache.redis_changes import RedisChangeBus
from app.adapters.cache.redis_sessions import (
    RedisLoginLimiter,
    RedisLoginTicketStore,
    RedisSessionStore,
)
from app.adapters.health.app_probe import AppHealthProbe
from app.adapters.health.postgres_probe import PostgresHealthProbe
from app.adapters.health.redis_probe import RedisHealthProbe
from app.adapters.media.pyav_probe import PyAvProbe
from app.adapters.persistence.access_repository import PostgresAccessStore
from app.adapters.persistence.access_scope import create_api_engine
from app.adapters.persistence.audios_repository import PostgresAudioStore
from app.adapters.persistence.audit_trail_repository import PostgresAuditTrail
from app.adapters.persistence.cases_repository import PostgresCases
from app.adapters.persistence.credits_repository import PostgresCredits
from app.adapters.persistence.dictionary_repository import (
    PostgresDictionary,
    PostgresDictionaryInsights,
)
from app.adapters.persistence.reports_repository import PostgresReportLog
from app.adapters.reports.render import ReportRenderer
from app.adapters.security.qr import SegnoQrRenderer
from app.adapters.security.secret_box import AesGcmSecretBox
from app.adapters.storage.audio_vault import build_vault
from app.adapters.transcription import transcriber_name, transcriber_separates_speakers
from app.api.auth import dev_user, install_auth, resolve_dev_user
from app.api.errors import register_error_handlers
from app.api.v1 import OPENAPI_TAGS, api_router
from app.api.v1.app_config import AppConfigOut
from app.api.v1.events import EventsTiming
from app.application.ports.changes import ChangePublisherPort
from app.application.use_cases.access import AccessAdmin, Authenticator, SessionPolicy
from app.application.use_cases.audios import AudioSettings, ManageAudios
from app.application.use_cases.audit_trail import ReadAuditTrail
from app.application.use_cases.cases import ManageCases
from app.application.use_cases.changes import ChangeHub
from app.application.use_cases.check_health import CheckSystemHealth
from app.application.use_cases.corrections import CorrectTranscript
from app.application.use_cases.credits import ManageCredits
from app.application.use_cases.dictionary import ManageDictionary
from app.application.use_cases.dictionary_insights import DictionaryInsightsView
from app.application.use_cases.login import PasswordLogin
from app.application.use_cases.reports import GenerateReports
from app.core.config import APP_VERSION, Settings, get_settings
from app.core.logging import configure_logging
from app.domain.access import AuthUser
from app.domain.audios import AudioLimits

API_PREFIX = "/api/v1"

# Pimienta del modo dev cuando el .env no trae una: las llaves que se creen en
# la PC no sirven en el servidor (allá la pimienta es otra y secreta).
_DEV_PEPPER = b"solo-desarrollo-no-usar-en-servidor"
_SECONDS_PER_HOUR = 3600
_SECONDS_PER_MINUTE = 60


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _user_finder(store: PostgresAccessStore) -> Callable[[str], Awaitable[AuthUser | None]]:
    """Busca a una persona por su nombre de usuario (para ``resolve_dev_user``)."""

    async def find(username: str) -> AuthUser | None:
        credentials = await store.find_credentials(username)
        return credentials.user if credentials else None

    return find


def _wire_access(app: FastAPI, settings: Settings, engine: AsyncEngine, redis: Redis) -> None:
    """Entrar con llave (o contraseña y código), sesiones y «Accesos».

    Igual que ``_wire_access`` del monitor, sin el envío con que empieza cada
    persona nueva: este módulo no tiene envíos.
    """
    pepper = (
        settings.auth_key_pepper.get_secret_value().encode()
        if settings.auth_key_pepper
        else _DEV_PEPPER
    )
    store = PostgresAccessStore(engine)
    sessions = RedisSessionStore(redis)
    app.state.access_admin = AccessAdmin(store, sessions, pepper, _utc_now)
    app.state.audit_trail = ReadAuditTrail(PostgresAuditTrail(engine))
    if settings.auth_mode != "keys":
        return
    limiter = RedisLoginLimiter(
        redis,
        settings.auth_login_max_failures,
        settings.auth_login_window_minutes * _SECONDS_PER_MINUTE,
    )
    policy = SessionPolicy(
        max_seconds=int(settings.auth_session_hours * _SECONDS_PER_HOUR),
        idle_seconds=settings.auth_session_idle_minutes * _SECONDS_PER_MINUTE,
        recheck_seconds=settings.auth_session_recheck_seconds,
    )
    app.state.authenticator = Authenticator(
        store=store,
        sessions=sessions,
        limiter=limiter,
        pepper=pepper,
        policy=policy,
        clock=_utc_now,
    )
    # Sin PASSWORD_LOGIN no se arma: entrar solo con la llave que manda
    # Oráculo (ADR-0121 del monitor).
    if settings.password_login:
        app.state.password_login = PasswordLogin(
            store=store,
            sessions=sessions,
            tickets=RedisLoginTicketStore(redis),
            limiter=limiter,
            box=AesGcmSecretBox(pepper),
            qr=SegnoQrRenderer(),
            policy=policy,
            clock=_utc_now,
        )


def _wire_audios(
    app: FastAPI,
    settings: Settings,
    engine: AsyncEngine,
    credit_gate: ManageCredits,
    changes: ChangePublisherPort,
) -> None:
    """Audios (subir, ver, escuchar), carpetas (F3), diccionario (F4) y reportes (F5).

    La transcripción no corre aquí: la API deja el audio en la cola y el
    trabajador (``app/worker.py``) lo toma.
    """
    app.state.audios = ManageAudios(
        store=PostgresAudioStore(engine),
        vault=build_vault(settings),
        probe=PyAvProbe(),
        credit_gate=credit_gate,
        changes=changes,
        settings=AudioSettings(
            limits=AudioLimits.of(settings.audio_max_mb, settings.audio_max_minutes),
            retention_days=settings.audio_retention_days,
            engine=transcriber_name(settings),
            separates_speakers=transcriber_separates_speakers(settings),
        ),
        clock=_utc_now,
    )
    # La corrección a mano de la transcripción (F7, parte 2).
    app.state.corrections = CorrectTranscript(PostgresAudioStore(engine), changes)
    app.state.cases = ManageCases(PostgresCases(engine), changes)
    app.state.dictionary = ManageDictionary(PostgresDictionary(engine), changes)
    app.state.dictionary_insights = DictionaryInsightsView(
        PostgresDictionary(engine), PostgresDictionaryInsights(engine)
    )
    app.state.reports = GenerateReports(
        audios=PostgresAudioStore(engine),
        cases=PostgresCases(engine),
        documents=ReportRenderer(),
        log=PostgresReportLog(engine),
        clock=_utc_now,
    )


def _close_streams_on_exit(hub: ChangeHub) -> Callable[[], None]:
    """Cierra los flujos de avisos en cuanto uvicorn recibe la orden de apagarse.

    uvicorn espera a que terminen las conexiones abiertas **antes** de correr
    el cierre del ``lifespan``. Un flujo de avisos no termina solo, así que
    sin esto cada reinicio (``--reload`` en la PC, ``make down`` o un
    despliegue) esperaría hasta ``EVENTS_STREAM_MAX_SECONDS``. Se encadena
    al manejador que puso uvicorn (que sigue haciendo lo suyo).

    Args:
        hub: El repartidor de avisos.

    Returns:
        Con qué volver a dejar los manejadores como estaban.
    """
    # signal.signal solo funciona en el hilo principal (uvicorn corre ahí;
    # las pruebas con TestClient no).
    if threading.current_thread() is not threading.main_thread():
        return lambda: None
    loop = asyncio.get_running_loop()
    handled = (signal.SIGINT, signal.SIGTERM)
    previous = {sig: signal.getsignal(sig) for sig in handled}

    def on_exit(sig: int, frame: FrameType | None) -> None:
        loop.call_soon_threadsafe(hub.close)
        before = previous[signal.Signals(sig)]
        if callable(before):
            before(sig, frame)
        elif before == signal.SIG_DFL:
            signal.signal(sig, signal.SIG_DFL)
            signal.raise_signal(sig)

    for sig in handled:
        signal.signal(sig, on_exit)

    def restore() -> None:
        for sig, handler in previous.items():
            signal.signal(sig, handler)

    return restore


def _start_live_updates(
    app: FastAPI, settings: Settings, redis: Redis
) -> tuple[RedisChangeBus, Callable[[], Awaitable[None]]]:
    """Avisos en vivo (ADR-0007 del localizador): el stream de Redis y quien lo reparte.

    Todos los procesos escriben y leen el mismo stream. La lectura bloquea
    hasta 5 s, así que va en un cliente propio, sin el ``socket_timeout``
    corto del compartido.

    Args:
        app: La aplicación (guarda el repartidor en ``app.state.change_hub``).
        settings: La configuración.
        redis: El cliente compartido (para publicar).

    Returns:
        Dónde publicar los avisos y con qué detener todo al apagar.
    """
    listener = Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=settings.health_check_timeout_seconds,
    )
    bus = RedisChangeBus(redis, listener)
    hub = ChangeHub(bus)
    app.state.change_hub = hub
    task = asyncio.create_task(hub.run(), name="avisos-en-vivo")
    restore_signals = _close_streams_on_exit(hub)

    async def stop() -> None:
        # Los flujos ya se cerraron con la señal; por si se apagó de otro
        # modo, se cierran aquí también.
        hub.close()
        restore_signals()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await listener.aclose()

    return bus, stop


def create_app(settings: Settings | None = None) -> FastAPI:
    """Crea la aplicación FastAPI.

    Args:
        settings: Configuración a usar. Si es ``None`` se lee del entorno.

    Returns:
        La aplicación lista para uvicorn.
    """
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # pool_pre_ping descarta conexiones muertas (por ejemplo, si
        # PostgreSQL se reinició) antes de usarlas. Cada transacción lleva
        # quién pide, para la seguridad por filas.
        engine = create_api_engine(settings.database_url(), pool_pre_ping=True)
        redis_client = Redis.from_url(
            settings.redis_url,
            socket_timeout=settings.health_check_timeout_seconds,
            socket_connect_timeout=settings.health_check_timeout_seconds,
        )
        app.state.check_health = CheckSystemHealth(
            probes=[
                AppHealthProbe(version=APP_VERSION, environment=settings.app_env),
                PostgresHealthProbe(engine),
                RedisHealthProbe(redis_client),
            ],
            timeout_seconds=settings.health_check_timeout_seconds,
        )
        _wire_access(app, settings, engine, redis_client)
        if settings.auth_mode == "dev":
            # Con el id de la base, los avisos en vivo le salen como suyos.
            app.state.dev_auth_user = await resolve_dev_user(
                settings.dev_user, _user_finder(PostgresAccessStore(engine))
            )
        changes, stop_live_updates = _start_live_updates(app, settings, redis_client)
        credit_gate = ManageCredits(PostgresCredits(engine))
        app.state.credits = credit_gate
        _wire_audios(app, settings, engine, credit_gate, changes)
        try:
            yield
        finally:
            await stop_live_updates()
            await redis_client.aclose()
            await engine.dispose()

    app = FastAPI(
        title="Transcriptor",
        description=(
            "API del módulo transcriptor de audios de Oráculo. Errores con la forma "
            '{"error": {"code", "message", "details"}} y mensajes en español.'
        ),
        openapi_tags=OPENAPI_TAGS,
        version=APP_VERSION,
        lifespan=lifespan,
        docs_url=f"{API_PREFIX}/docs",
        openapi_url=f"{API_PREFIX}/openapi.json",
    )
    register_error_handlers(app)
    # Fuera del lifespan: el candado debe existir aunque las pruebas no lo corran.
    app.state.auth_mode = settings.auth_mode
    app.state.auth_cookie_secure = settings.auth_cookie_secure
    app.state.dev_auth_user = dev_user(settings.dev_user)
    app.state.events_timing = EventsTiming(
        heartbeat_seconds=settings.events_heartbeat_seconds,
        max_seconds=settings.events_stream_max_seconds,
    )
    app.state.app_config = AppConfigOut(
        oraculo_url=settings.oraculo_url,
        password_login=settings.auth_mode == "keys" and settings.password_login,
    )
    install_auth(app)
    app.include_router(api_router, prefix=API_PREFIX)
    return app


app = create_app()
