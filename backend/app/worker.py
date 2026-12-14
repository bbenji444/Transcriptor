"""El trabajador de la cola de audios (F3, F4): ``python -m app.worker``.

Un proceso aparte de la API (especificación §5): la API solo deja el audio
en la cola; aquí se transcribe con el motor de ``TRANSCRIBER`` (con las
palabras del diccionario como pistas si ``TRANSCRIPTION_HINTS``), se cobra, se
analiza con el diccionario y el resumen de ``SUMMARIZER`` (con ``openai``, la
IA lee la llamada y propone tema, papeles y temas, F7) y se avisa a la
pantalla. Así una transcripción larga (Whisper en CPU tarda
minutos) nunca frena a la API.

El ciclo:

- al arrancar, regresa a la cola lo que quedó a medias (si se cayó o lo
  detuvieron a media transcripción);
- toma un audio tras otro mientras haya; con la cola vacía atiende los
  «Volver a analizar» pendientes y luego revisa cada ``WORKER_POLL_SECONDS``;
- cada ``WORKER_PURGE_MINUTES`` borra los archivos que cumplieron sus días
  de guarda (ADR-0004);
- con SIGTERM o SIGINT (``make down``, systemd) termina el audio en curso
  y sale.

Corre sin contexto de persona: para la seguridad por filas es el sistema.
Lo arranca ``make up`` (``scripts/dev/servicios.sh``) y, en la VM, su
servicio de systemd (F6).

No hace: no atiende HTTP ni decide reglas (``TranscribeAudios``).
"""

import asyncio
import logging
import signal
import time
from datetime import UTC, datetime, timedelta

import httpx2
from redis.asyncio import Redis

from app.adapters.analysis import build_analyst, build_summarizer
from app.adapters.analysis.extractive import ExtractiveSummarizer
from app.adapters.cache.redis_changes import RedisChangeBus
from app.adapters.persistence.access_scope import create_worker_engine
from app.adapters.persistence.audios_repository import PostgresAudioJobs
from app.adapters.persistence.credits_repository import PostgresCredits
from app.adapters.persistence.dictionary_repository import PostgresDictionary
from app.adapters.storage.audio_vault import build_vault
from app.adapters.transcription import build_transcriber
from app.application.use_cases.analysis import AnalyzeTranscript
from app.application.use_cases.audio_worker import TranscribeAudios
from app.application.use_cases.credits import ManageCredits
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)

_SECONDS_PER_MINUTE = 60
# Hay un solo trabajador por máquina (make up y systemd arrancan uno) y
# atiende un audio a la vez: al arrancar, todo lo que esté «transcribiendo»
# lo dejó a medias el trabajador anterior. Con varios trabajadores esto
# tendría que ser el doble del tiempo máximo del motor.
_STALE_AT_START = timedelta(0)


def _utc_now() -> datetime:
    return datetime.now(UTC)


async def _wait(stop: asyncio.Event, seconds: float) -> None:
    """Duerme ``seconds`` o hasta que pidan salir."""
    try:
        await asyncio.wait_for(stop.wait(), timeout=seconds)
    except TimeoutError:
        return


async def run(settings: Settings, stop: asyncio.Event) -> None:
    """Atiende la cola hasta que ``stop`` se active.

    Args:
        settings: Configuración.
        stop: Se activa con SIGTERM o SIGINT.
    """
    engine = create_worker_engine(settings.database_url(), pool_pre_ping=True)
    redis = Redis.from_url(
        settings.redis_url,
        socket_timeout=settings.health_check_timeout_seconds,
        socket_connect_timeout=settings.health_check_timeout_seconds,
    )
    try:
        async with httpx2.AsyncClient() as client:
            dictionary = PostgresDictionary(engine)
            worker = TranscribeAudios(
                jobs=PostgresAudioJobs(engine),
                vault=build_vault(settings),
                transcriber=build_transcriber(settings, client),
                credit_gate=ManageCredits(PostgresCredits(engine)),
                analyzer=AnalyzeTranscript(
                    dictionary,
                    build_summarizer(settings, client),
                    ExtractiveSummarizer(),
                    analyst=build_analyst(settings, client),
                ),
                changes=RedisChangeBus(redis),
                clock=_utc_now,
                keywords=dictionary,
                use_hints=settings.transcription_hints,
            )
            ready: dict[str, object] = {
                "engine": settings.transcriber,
                "summarizer": settings.summarizer,
            }
            if settings.transcriber == "openai":
                ready["mode"] = settings.openai_transcribe_mode
            logger.info("Trabajador listo", extra=ready)
            await worker.recover(_STALE_AT_START)
            await _loop(worker, settings, stop)
    finally:
        await redis.aclose()
        await engine.dispose()
        logger.info("Trabajador detenido")


async def _loop(worker: TranscribeAudios, settings: Settings, stop: asyncio.Event) -> None:
    purge_every = settings.worker_purge_minutes * _SECONDS_PER_MINUTE
    next_purge = time.monotonic()
    while not stop.is_set():
        busy = False
        try:
            if time.monotonic() >= next_purge:
                await worker.purge()
                next_purge = time.monotonic() + purge_every
            busy = await worker.run_once()
        except Exception:
            # Una falla inesperada (la base se reinició, un error de
            # programación) no tumba al trabajador: queda en el log y sigue.
            # El audio que tenía regresa a la cola con recover() al reiniciar.
            logger.exception("Falla inesperada del trabajador")
        if not busy:
            await _wait(stop, settings.worker_poll_seconds)


def main() -> None:
    """Arranca el trabajador con la configuración del ``.env``."""
    settings = get_settings()
    configure_logging(settings.log_level)

    async def start() -> None:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)
        await run(settings, stop)

    asyncio.run(start())


if __name__ == "__main__":
    main()
