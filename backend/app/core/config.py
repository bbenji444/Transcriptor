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

# Avisos en vivo a la pantalla (ADR-0007 del localizador). Un «ping» cada
# 15 s mantiene viva la conexión aunque no pase nada (nginx y los proxies
# cortan una conexión callada; el de la API espera 60 s). Cada conexión
# dura a lo más 4 min y la pantalla se reconecta sola: queda por debajo
# del corte de 300 s del gateway de Oráculo y vuelve a revisar la llave
# seguido (una llave revocada deja de recibir avisos).
_DEFAULT_EVENTS_HEARTBEAT_SECONDS = 15.0
_DEFAULT_EVENTS_STREAM_MAX_SECONDS = 240.0
_MAX_EVENTS_STREAM_SECONDS = 290.0

# Motores de transcripción (ADR-0002). Una llamada de 30 min tarda unos
# 2 min en la nube y hasta unos 15 en una CPU; 900 s cubre las dos sin dejar
# una petición colgada para siempre.
_DEFAULT_TRANSCRIPTION_TIMEOUT_SECONDS = 900.0
_MAX_TRANSCRIPTION_TIMEOUT_SECONDS = 3600.0
# El motor de prueba contesta de inmediato; con unos segundos se ve avanzar
# la cola en la pantalla. Tope para no dejar un audio de prueba atorado.
_MAX_FIXTURE_DELAY_SECONDS = 60.0
# OpenAI (F7, ADR-0007). El diarize acepta hasta 1400 s por petición (400
# invalid_value medido el 14/12/2026): hasta 1380 s va en una sola y, más
# largo, en pedazos de hasta 20 min cuyas letras se unen por tiempo
# (adapters/transcription/openai.py). El tope de 60 min se queda como tope
# de costo y espera de la cola, ya no por el diarize; 60 min de MP3 a 48 kbps
# pesan 21.6 MB, abajo del tope de subida de OpenAI (25 MB).
# gpt-4o-transcribe-diarize se apaga el 26/02/2027 (ADR-0007).
_OPENAI_MAX_MINUTES = 60
# Las claves del diccionario como pistas; el de inicio trae 44.
# VERIFICAR: el tope real de keywords[] (probado con 13).
_DEFAULT_OPENAI_MAX_KEYWORDS = 50
_MAX_OPENAI_KEYWORDS = 200
# Llamadas simultáneas a OpenAI por proceso: el híbrido hace 2 por audio (más
# las ventanas del texto en un audio largo); 4 no satura el límite de la cuenta.
_DEFAULT_OPENAI_CONCURRENCY = 4
_MAX_OPENAI_CONCURRENCY = 16

# Audios (ADR-0004): 90 días de guarda, hasta 100 MB y 30 minutos (Benji:
# «llamadas cortas»; un WAV de 30 min pesa unos 300 MB, un MP3 unos 30).
_DEFAULT_AUDIO_RETENTION_DAYS = 90
_DEFAULT_AUDIO_MAX_MB = 100
_MAX_AUDIO_MB = 500
_DEFAULT_AUDIO_MAX_MINUTES = 30
_MAX_AUDIO_MINUTES = 240
# El trabajador revisa la cola cada 2 s cuando está vacía: un audio nuevo
# empieza casi de inmediato sin consultar la base sin parar.
_DEFAULT_WORKER_POLL_SECONDS = 2.0
# Revisa los archivos por borrar cada hora (el ADR pide al menos una vez al día).
_DEFAULT_WORKER_PURGE_MINUTES = 60
# La llave de los audios mide al menos lo mismo que la pimienta.
_MIN_AUDIO_KEY_CHARS = 32
# Resumen (F4, ADR-0002). Claude responde en segundos; un modelo local en CPU
# tarda hasta un par de minutos con una llamada corta. Pasado el tiempo se usa
# el resumen sin IA, así que el audio nunca se queda atorado.
_DEFAULT_SUMMARY_TIMEOUT_SECONDS = 120.0
_MAX_SUMMARY_TIMEOUT_SECONDS = 600.0

# Versión de la API que se reporta en /health y en OpenAPI. Sube con cada fase
# (CLAUDE.md §4.3: tag v0.<N>.0 al cerrar la fase N).
APP_VERSION = "0.9.1"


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

    # --- Avisos en vivo a la pantalla (ADR-0007 del localizador) ---
    events_heartbeat_seconds: float = Field(default=_DEFAULT_EVENTS_HEARTBEAT_SECONDS, gt=0)
    events_stream_max_seconds: float = Field(
        default=_DEFAULT_EVENTS_STREAM_MAX_SECONDS, gt=0, le=_MAX_EVENTS_STREAM_SECONDS
    )

    # --- Motores de transcripción (ADR-0002 y ADR-0007) ---
    # fixture: textos guardados (pruebas y desarrollo); whisper_local: en esta
    # máquina (uv sync --extra whisper); assemblyai, elevenlabs y openai: en la nube.
    transcriber: Literal["fixture", "whisper_local", "assemblyai", "elevenlabs", "openai"] = (
        "fixture"
    )
    # Motor de respaldo (ADR-0015): transcribe cuando el de TRANSCRIBER
    # contesta que su cuenta no tiene saldo. Vacío: sin respaldo.
    transcriber_fallback: Literal["", "whisper_local"] = ""
    # Manda las palabras del diccionario al motor como pistas (F7).
    transcription_hints: bool = True
    transcription_language: str = Field(default="es", min_length=2, max_length=3)
    transcription_timeout_seconds: float = Field(
        default=_DEFAULT_TRANSCRIPTION_TIMEOUT_SECONDS, gt=0, le=_MAX_TRANSCRIPTION_TIMEOUT_SECONDS
    )
    # Carpeta de las transcripciones del motor de prueba (vacío: las de las pruebas).
    fixture_transcripts_dir: str | None = None
    fixture_delay_seconds: float = Field(default=0.0, ge=0, le=_MAX_FIXTURE_DELAY_SECONDS)
    assemblyai_api_key: SecretStr | None = None
    assemblyai_base_url: str = "https://api.assemblyai.com"
    assemblyai_model: str = "universal"
    elevenlabs_api_key: SecretStr | None = None
    elevenlabs_base_url: str = "https://api.elevenlabs.io"
    elevenlabs_model: str = "scribe_v1"
    whisper_model: str = "large-v3-turbo"
    whisper_compute_type: str = "int8"
    # Dónde se baja el modelo (vacío: la caché de Hugging Face del usuario).
    whisper_download_dir: str | None = None
    # Hilos de CPU para Whisper; 0 deja que decida CTranslate2.
    whisper_threads: int = Field(default=0, ge=0)

    # --- OpenAI (F7, ADR-0007) ---
    # La llave solo vive aquí (secreta) y viaja en el encabezado Authorization.
    openai_api_key: SecretStr | None = None
    openai_base_url: str = "https://api.openai.com"
    # hybrid: el texto de gpt-transcribe con los hablantes y tiempos del diarize;
    # diarize: solo el diarize; text: solo gpt-transcribe, sin hablantes.
    openai_transcribe_mode: Literal["hybrid", "diarize", "text"] = "hybrid"
    # El modelo del texto; el de los hablantes es openai_diarize_model.
    openai_transcribe_model: str = "gpt-transcribe"
    # OpenAI lo apaga el 26/02/2027 (ADR-0007): con text, el servicio sigue sin hablantes.
    openai_diarize_model: str = "gpt-4o-transcribe-diarize"
    openai_diarize_fallback: Literal["text", "fail"] = "text"
    openai_max_keywords: int = Field(
        default=_DEFAULT_OPENAI_MAX_KEYWORDS, ge=0, le=_MAX_OPENAI_KEYWORDS
    )
    openai_max_concurrency: int = Field(
        default=_DEFAULT_OPENAI_CONCURRENCY, ge=1, le=_MAX_OPENAI_CONCURRENCY
    )

    # --- Audios y trabajador (F3, ADR-0004) ---
    # Llave de los audios cifrados; sin ella (solo en desarrollo) se usa una
    # fija que no sirve en el servidor.
    audio_key: SecretStr | None = None
    audio_dir: str = "/var/lib/transcriptor/audios"
    audio_retention_days: int = Field(default=_DEFAULT_AUDIO_RETENTION_DAYS, ge=1)
    audio_max_mb: int = Field(default=_DEFAULT_AUDIO_MAX_MB, ge=1, le=_MAX_AUDIO_MB)
    audio_max_minutes: int = Field(default=_DEFAULT_AUDIO_MAX_MINUTES, ge=1, le=_MAX_AUDIO_MINUTES)
    worker_poll_seconds: float = Field(default=_DEFAULT_WORKER_POLL_SECONDS, gt=0)
    worker_purge_minutes: int = Field(default=_DEFAULT_WORKER_PURGE_MINUTES, ge=1)

    # --- Resumen (F4 y F7, ADR-0002 y ADR-0007) ---
    # extractive: sin IA (siempre disponible); claude: por su API, el texto sale
    # de la red (aprobación de Benji, CLAUDE.md §2.6); ollama: en esta máquina;
    # openai: OpenAI analiza la llamada (tema, papeles, temas y claves sugeridas).
    summarizer: Literal["extractive", "claude", "ollama", "openai"] = "extractive"
    # gpt-6-luna con effort low: ~0.0007 USD y ~8 s por una llamada de 37 s, y
    # encontró más temas que con none (medido el 14/12/2026, ADR-0007).
    openai_analysis_model: str = "gpt-6-luna"
    openai_analysis_effort: Literal["none", "low", "medium", "high"] = "low"
    summary_timeout_seconds: float = Field(
        default=_DEFAULT_SUMMARY_TIMEOUT_SECONDS, gt=0, le=_MAX_SUMMARY_TIMEOUT_SECONDS
    )
    anthropic_api_key: SecretStr | None = None
    claude_model: str = "claude-sonnet-5-5"
    ollama_url: str = "http://127.0.0.1:11434"
    # VERIFICAR: modelo chico con buen español; se mide en la VM antes de elegirlo.
    ollama_model: str = "qwen2.5:3b"

    @model_validator(mode="after")
    def _engine_keys(self) -> Self:
        """Un motor en la nube necesita su llave: sin ella, la API no arranca."""
        needed = {
            "assemblyai": self.assemblyai_api_key,
            "elevenlabs": self.elevenlabs_api_key,
            "openai": self.openai_api_key,
        }
        if self.transcriber in needed:
            key = needed[self.transcriber]
            if key is None or not key.get_secret_value():
                name = f"{self.transcriber.upper()}_API_KEY"
                msg = f"TRANSCRIBER={self.transcriber} necesita {name} en .env."
                raise ValueError(msg)
        claude_key = self.anthropic_api_key.get_secret_value() if self.anthropic_api_key else ""
        if self.summarizer == "claude" and not claude_key:
            msg = "SUMMARIZER=claude necesita ANTHROPIC_API_KEY en .env."
            raise ValueError(msg)
        openai_key = self.openai_api_key.get_secret_value() if self.openai_api_key else ""
        if self.summarizer == "openai" and not openai_key:
            msg = "SUMMARIZER=openai necesita OPENAI_API_KEY en .env."
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _openai_limits(self) -> Self:
        """Con OpenAI, el audio dura hasta 60 minutos (el diarize lo parte si pasa de 1380 s)."""
        if self.transcriber == "openai" and self.audio_max_minutes > _OPENAI_MAX_MINUTES:
            msg = (
                f"TRANSCRIBER=openai acepta audios de hasta {_OPENAI_MAX_MINUTES} minutos: "
                "baja AUDIO_MAX_MINUTES (ADR-0007)."
            )
            raise ValueError(msg)
        return self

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

    @model_validator(mode="after")
    def _audio_key_outside_dev(self) -> Self:
        """En el servidor exige ``AUDIO_KEY``: sin ella se cifraría con la de desarrollo."""
        key = self.audio_key.get_secret_value() if self.audio_key else ""
        if self.app_env == "production" and len(key) < _MIN_AUDIO_KEY_CHARS:
            msg = (
                f"APP_ENV=production necesita AUDIO_KEY de al menos {_MIN_AUDIO_KEY_CHARS} "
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
