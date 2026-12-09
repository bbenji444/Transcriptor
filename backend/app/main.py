"""Punto de entrada de la API FastAPI del módulo.

Arma la aplicación: configuración, logs, conexiones (PostgreSQL y Redis), los
casos de uso que usan los routers y las rutas de ``/api/v1``. Lo arranca
uvicorn (``make up``): ``uvicorn app.main:app``.

Sigue la forma de ``app/main.py`` del monitor de noticias, pero solo con lo
que el módulo usa: el diagnóstico (``/health``) y el acceso con llave
(ingreso, sesiones, «Accesos» y su bitácora), la consulta, las búsquedas
automáticas, la ficha del equipo por IMEI (ADR-0004), las carpetas de
casos (ADR-0003) y los avisos en vivo a la pantalla (ADR-0007). Sin worker:
el reloj de las búsquedas automáticas es una tarea de asyncio dentro de la
API (ADR-0002), prendida con ``AUTOMATIC_LOOKUPS_ENABLED``.

No hace: no tiene lógica de negocio; solo conecta piezas.
"""

import asyncio
import signal
import threading
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import FrameType

import httpx2
from fastapi import FastAPI
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from app.adapters.cache.redis_changes import RedisChangeBus
from app.adapters.cache.redis_lookup_limiter import RedisLookupLimiter
from app.adapters.cache.redis_sessions import (
    RedisLoginLimiter,
    RedisLoginTicketStore,
    RedisSessionStore,
)
from app.adapters.devices import build_device_lookup
from app.adapters.health.app_probe import AppHealthProbe
from app.adapters.health.postgres_probe import PostgresHealthProbe
from app.adapters.health.redis_probe import RedisHealthProbe
from app.adapters.mail.composio_mail import ComposioMailSender
from app.adapters.persistence.access_repository import PostgresAccessStore
from app.adapters.persistence.access_scope import create_api_engine
from app.adapters.persistence.audit_trail_repository import PostgresAuditTrail
from app.adapters.persistence.automatic_lookups_repository import (
    PostgresAutomaticLookups,
    PostgresAutomaticRuns,
    ScopeSwitch,
)
from app.adapters.persistence.cases_repository import PostgresCases
from app.adapters.persistence.credits_repository import PostgresCredits
from app.adapters.persistence.device_repository import PostgresDeviceCache, PostgresTacDirectory
from app.adapters.persistence.lookup_history_repository import PostgresLookupHistory
from app.adapters.persistence.lookups_repository import PostgresLookupLog
from app.adapters.persistence.reports_repository import PostgresReports
from app.adapters.persistence.team_lookups_repository import PostgresTeamLookups
from app.adapters.reports.automatic_report import GeneratedAutomaticReport
from app.adapters.reports.basemap import Basemap
from app.adapters.reports.render import ReportRenderer
from app.adapters.security.qr import SegnoQrRenderer
from app.adapters.security.secret_box import AesGcmSecretBox
from app.adapters.sources import build_lookup_source
from app.api.auth import dev_user, install_auth, resolve_dev_user
from app.api.errors import register_error_handlers
from app.api.v1 import OPENAPI_TAGS, api_router
from app.api.v1.app_config import AppConfigOut
from app.api.v1.events import EventsTiming
from app.application.clock import MEXICO_CITY
from app.application.ports.changes import ChangePublisherPort
from app.application.use_cases.access import AccessAdmin, Authenticator, SessionPolicy
from app.application.use_cases.audit_trail import ReadAuditTrail
from app.application.use_cases.automatic_clock import ClockLoop, RunAutomaticLookups
from app.application.use_cases.automatic_lookups import ManageAutomaticLookups
from app.application.use_cases.automatic_notices import SendAutomaticNotices
from app.application.use_cases.automatic_reports import SendAutomaticReports
from app.application.use_cases.cases import ManageCases
from app.application.use_cases.changes import ChangeHub
from app.application.use_cases.check_health import CheckSystemHealth
from app.application.use_cases.credits import ManageCredits
from app.application.use_cases.login import PasswordLogin
from app.application.use_cases.lookup import RunLookup
from app.application.use_cases.lookup_history import ReadLookupHistory
from app.application.use_cases.lookup_jobs import LookupJobs
from app.application.use_cases.reports import GenerateReports
from app.application.use_cases.team_lookups import ReadTeamLookups
from app.core.config import APP_VERSION, Settings, get_settings
from app.core.logging import configure_logging
from app.domain.access import AuthUser

API_PREFIX = "/api/v1"

# Pimienta del modo dev cuando el .env no trae una: las llaves que se creen en
# la PC no sirven en el servidor (allá la pimienta es otra y secreta).
_DEV_PEPPER = b"solo-desarrollo-no-usar-en-servidor"
_SECONDS_PER_HOUR = 3600
_SECONDS_PER_MINUTE = 60


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _mexico_city_now() -> datetime:
    return datetime.now(MEXICO_CITY)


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


def _wire_lookups(  # noqa: PLR0913, PLR0917 — la app, su configuración y cada conexión.
    app: FastAPI,
    settings: Settings,
    engine: AsyncEngine,
    redis: Redis,
    http_client: httpx2.AsyncClient,
    changes: ChangePublisherPort,
) -> None:
    """La consulta: fuente (según ``SOURCE_MODE``), bitácora, freno e historiales.

    Historiales: el propio (``/lookups/history``) y el de todos, solo para
    superusuarios (``/access/lookups``). Cada consulta guardada deja su aviso
    de cambio (ADR-0007). Cada consulta respondida cobra 1 crédito y, sin
    créditos, no se consulta (ADR-0010).
    """
    credit_book = ManageCredits(PostgresCredits(engine))
    app.state.credits = credit_book
    run_lookup = RunLookup(
        source=build_lookup_source(settings, http_client),
        log=PostgresLookupLog(engine),
        limiter=RedisLookupLimiter(redis, settings.lookup_max_per_minute),
        clock=time.monotonic,
        changes=changes,
        credit_gate=credit_book,
    )
    app.state.lookup_jobs = LookupJobs(run_lookup, clock=time.monotonic)
    app.state.lookup_history = ReadLookupHistory(PostgresLookupHistory(engine))
    app.state.team_lookups = ReadTeamLookups(PostgresTeamLookups(engine))
    app.state.run_lookup = run_lookup


def _automatic_loop(
    settings: Settings,
    engine: AsyncEngine,
    run_lookup: RunLookup,
    reports: GenerateReports,
    changes: ChangePublisherPort,
) -> ClockLoop:
    """El reloj de las búsquedas automáticas y, si hay correo, su bandeja y sus reportes."""
    runs = PostgresAutomaticRuns(engine)
    scope = ScopeSwitch()
    notices = None
    automatic_reports = None
    # _mail_complete ya exige estas tres con MAIL_ENABLED.
    if settings.mail_enabled and settings.composio_api_key:
        sender = ComposioMailSender(
            user_id=settings.composio_user_id or "",
            account_id=settings.mail_account_id or "",
            provider=settings.mail_provider,
            api_key=settings.composio_api_key.get_secret_value(),
        )
        notices = SendAutomaticNotices(runs, sender, scope, _mexico_city_now)
        # El PDF del correo es el mismo de «Generar reporte» (ADR-0005).
        automatic_reports = SendAutomaticReports(
            runs, GeneratedAutomaticReport(reports), sender, scope
        )
    clock = RunAutomaticLookups(
        runs,
        run_lookup,
        scope,
        _mexico_city_now,
        settings.localizador_url,
        send_notices=settings.mail_enabled,
        reports=automatic_reports,
        changes=changes,
    )
    return ClockLoop(clock, notices, wall=time.time, sleep=asyncio.sleep)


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
    """Avisos en vivo (ADR-0007): el stream de Redis y quien lo reparte.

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
        # quién pide, para la seguridad por filas de las tablas de acceso.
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
            # Con el id de la base, los avisos en vivo de lo que corre el
            # reloj le salen como suyos (QA de «Automáticas», 04/12/2026).
            app.state.dev_auth_user = await resolve_dev_user(
                settings.dev_user, _user_finder(PostgresAccessStore(engine))
            )
        changes, stop_live_updates = _start_live_updates(app, settings, redis_client)
        # Un solo cliente para las fuentes: reutiliza conexiones entre
        # consultas. Sin redirecciones: el servicio interno no las usa y así
        # el token nunca viaja a otro servidor.
        http_client = httpx2.AsyncClient(follow_redirects=False)
        _wire_lookups(app, settings, engine, redis_client, http_client, changes)
        app.state.automatic_lookups = ManageAutomaticLookups(
            PostgresAutomaticLookups(engine), _mexico_city_now, changes
        )
        # Otro cliente para las fuentes públicas de la ficha del equipo: no
        # comparte conexiones ni configuración con el del servicio interno.
        device_client = httpx2.AsyncClient(follow_redirects=False)
        app.state.device_lookup = build_device_lookup(settings, engine, device_client, _utc_now)
        # Carpetas de casos (F7): su seguimiento es una búsqueda automática.
        app.state.cases = ManageCases(PostgresCases(engine), app.state.automatic_lookups, changes)
        # Reportes de carpetas y consultas (ADR-0005): la ficha del equipo sale
        # solo de lo ya guardado y las calles del mapa base propio, nunca de
        # internet (el HTML solo nombra la capa en vivo, que pide el navegador).
        basemap = Basemap.open(settings.report_basemap_dir)
        app.state.reports = GenerateReports(
            cases=PostgresCases(engine),
            store=PostgresReports(engine),
            device_cache=PostgresDeviceCache(engine),
            tac_directory=PostgresTacDirectory(engine),
            documents=ReportRenderer(
                basemap=basemap, live_tiles_url=settings.report_live_tiles_url or None
            ),
            clock=_utc_now,
        )
        automatic: asyncio.Task[None] | None = None
        if settings.automatic_lookups_enabled:
            loop = _automatic_loop(
                settings, engine, app.state.run_lookup, app.state.reports, changes
            )
            automatic = asyncio.create_task(loop.run(), name="busquedas-automaticas")
        try:
            yield
        finally:
            await stop_live_updates()
            # Primero se detiene el reloj y se cancelan las consultas en curso
            # (quedan en la bitácora como canceladas); luego se cierra el cliente.
            if automatic is not None:
                automatic.cancel()
                await asyncio.gather(automatic, return_exceptions=True)
            await app.state.lookup_jobs.shutdown()
            await app.state.device_lookup.shutdown()
            await http_client.aclose()
            await device_client.aclose()
            await redis_client.aclose()
            await engine.dispose()
            if basemap is not None:
                basemap.close()

    app = FastAPI(
        title="Localizador",
        description=(
            "API del módulo localizador de Oráculo. Errores con la forma "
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
