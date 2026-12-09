"""Configuración de la aplicación, leída solo de variables de entorno.

Lee las variables del entorno y, si existe, del archivo ``.env`` en la raíz
del repositorio (ver ``.env.example`` para la lista documentada). Lo usan
``app.main`` y las migraciones de Alembic.

Viene de ``core/config.py`` del localizador (docs/piezas-del-localizador.md):
se conservan los nombres y reglas de la base, Redis, el diagnóstico, el
acceso con llave y los avisos en vivo, para que las piezas copiadas reciban
lo mismo que allá. Se quitó lo del globo (fuentes de las compañías,
automáticas, ficha del equipo y mapa de los reportes).

No hace: no tiene valores secretos por defecto. Si falta una variable
obligatoria, la aplicación no arranca y pydantic dice cuál falta.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

# backend/app/core/config.py → la raíz del repositorio está 3 niveles arriba.
_REPO_ROOT = Path(__file__).resolve().parents[3]

# Tiempo máximo por componente en /health. 2 s es suficiente para servicios
# locales y evita que el endpoint se cuelgue si uno no responde (monitor).
_DEFAULT_HEALTH_TIMEOUT_SECONDS = 2.0

# Puerto del PostgreSQL propio del módulo: 5432 es el del monitor y 5433 el
# del localizador (especificación, sección 13, F0).
_DEFAULT_POSTGRES_PORT = 5434

# Usuario con el que se entra en AUTH_MODE=dev (sin llave): el superusuario
# que crea la migración 0001, igual que en el monitor.
_DEFAULT_DEV_USER = "benji"

# Valores del acceso con llave, los mismos del monitor (su ADR-0042):
# - una sesión dura hasta 30 días y no se cierra por inactividad;
# - 10 llaves malas en 15 min frenan a ese equipo;
# - cada 5 min la sesión vuelve a revisar en la base que la llave siga activa;
# - la pimienta mide al menos 32 caracteres (≥ 190 bits con base64).
_DEFAULT_SESSION_HOURS = 30 * 24.0
_MAX_SESSION_HOURS = 30 * 24.0
_DEFAULT_SESSION_IDLE_MINUTES = 30 * 24 * 60
_DEFAULT_LOGIN_MAX_FAILURES = 10
_DEFAULT_LOGIN_WINDOW_MINUTES = 15
_DEFAULT_SESSION_RECHECK_SECONDS = 300
_MIN_PEPPER_CHARS = 32

# Avisos en vivo a la pantalla (ADR-0007). Un «ping» cada 15 s mantiene viva
# la conexión aunque no pase nada (nginx y los proxies cortan una conexión
# callada; el de la API espera 60 s). Cada conexión dura a lo más 4 min y
# la pantalla se reconecta sola: queda por debajo del corte de 300 s del
# gateway de Oráculo y vuelve a revisar la llave seguido (una llave revocada
# deja de recibir avisos).
_DEFAULT_EVENTS_HEARTBEAT_SECONDS = 15.0
_DEFAULT_EVENTS_STREAM_MAX_SECONDS = 240.0
_MAX_EVENTS_STREAM_SECONDS = 290.0

# Versión de la API que se reporta en /health y en OpenAPI. Sube con cada fase
# (CLAUDE.md §4.3: tag v0.<N>.0 al cerrar la fase N).
APP_VERSION = "0.0.0"


class Settings(BaseSettings):
    """Variables de entorno del backend.

    Cada atributo corresponde a una variable en mayúsculas (``postgres_host``
    → ``POSTGRES_HOST``). La descripción de cada una está en ``.env.example``.
    """

    model_config = SettingsConfigDict(
        env_file=_REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    postgres_host: str
    postgres_port: int = _DEFAULT_POSTGRES_PORT
    postgres_user: str
    postgres_password: SecretStr
    postgres_db: str
    postgres_test_db: str

    redis_url: str
    redis_test_url: str

    health_check_timeout_seconds: float = Field(default=_DEFAULT_HEALTH_TIMEOUT_SECONDS, gt=0)

    # --- Acceso con llave (del monitor, sus ADR-0042 y 0121) ---
    # keys: solo se entra con la llave orc_live_… que manda Oráculo.
    # dev: sin llave, todo a nombre de DEV_USER como superusuario (PC y pruebas).
    auth_mode: Literal["dev", "keys"] = "keys"
    # Secreto del servidor: huella de las llaves. Sin él, en modo keys la API
    # no arranca. Si cambia, dejan de servir todas las llaves.
    auth_key_pepper: SecretStr | None = None
    auth_session_hours: float = Field(default=_DEFAULT_SESSION_HOURS, gt=0, le=_MAX_SESSION_HOURS)
    auth_session_idle_minutes: int = Field(default=_DEFAULT_SESSION_IDLE_MINUTES, ge=5)
    auth_session_recheck_seconds: int = Field(default=_DEFAULT_SESSION_RECHECK_SECONDS, ge=0)
    auth_login_max_failures: int = Field(default=_DEFAULT_LOGIN_MAX_FAILURES, ge=1)
    auth_login_window_minutes: int = Field(default=_DEFAULT_LOGIN_WINDOW_MINUTES, ge=1)
    # Solo true cuando el módulo se sirva por HTTPS: con true el navegador no
    # manda la cookie por http://.
    auth_cookie_secure: bool = False
    # Entrar con usuario y contraseña (monitor, ADR-0121). Apagado: el módulo
    # solo se abre por el gateway de Oráculo, que manda la llave de cada persona.
    password_login: bool = False
    # Usuario con el que se entra en AUTH_MODE=dev (y que firma en la bitácora).
    dev_user: str = Field(default=_DEFAULT_DEV_USER, min_length=1)
    # A dónde regresa «Salir» y el logo de Oráculo. Solo en .env (es una IP interna).
    oraculo_url: str | None = None

    # --- Avisos en vivo a la pantalla (ADR-0007) ---
    events_heartbeat_seconds: float = Field(default=_DEFAULT_EVENTS_HEARTBEAT_SECONDS, gt=0)
    events_stream_max_seconds: float = Field(
        default=_DEFAULT_EVENTS_STREAM_MAX_SECONDS, gt=0, le=_MAX_EVENTS_STREAM_SECONDS
    )

    @model_validator(mode="after")
    def _pepper_for_keys(self) -> Self:
        """En modo ``keys`` exige la pimienta: sin ella nadie podría entrar."""
        pepper = self.auth_key_pepper.get_secret_value() if self.auth_key_pepper else ""
        if self.auth_mode == "keys" and len(pepper) < _MIN_PEPPER_CHARS:
            msg = (
                f"AUTH_MODE=keys necesita AUTH_KEY_PEPPER de al menos {_MIN_PEPPER_CHARS} "
                "caracteres (ver .env.example)."
            )
            raise ValueError(msg)
        return self

    def database_url(self, *, test: bool = False) -> URL:
        """Construye la URL de conexión de SQLAlchemy con el driver psycopg 3.

        Se arma con ``URL.create`` en lugar de concatenar texto para que una
        contraseña con caracteres especiales (``@``, ``/``) no rompa la URL.

        Args:
            test: Si es ``True``, apunta a la base de pruebas
                (``POSTGRES_TEST_DB``) en lugar de la de desarrollo.

        Returns:
            La URL lista para ``create_engine`` o ``create_async_engine``.
        """
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_test_db if test else self.postgres_db,
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Devuelve la configuración, leída una sola vez por proceso.

    Returns:
        La instancia compartida de ``Settings``.

    Raises:
        pydantic.ValidationError: Si falta una variable obligatoria o tiene
            un valor inválido.
    """
    # pydantic-settings llena los campos obligatorios desde el entorno.
    return Settings()
