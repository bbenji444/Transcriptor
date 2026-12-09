"""El trabajador: toma audios de la cola, los transcribe, cobra y avisa (F3).

``TranscribeAudios.run_once`` hace un audio:

1. toma el siguiente de la cola (``AudioJobs.claim``, sin chocar con otro
   trabajador) y avisa «transcribiendo»;
2. lee el archivo cifrado y se lo pasa al motor (``Transcriber``), con un
   nombre neutro: el nombre real del archivo no sale de la máquina;
3. guarda la transcripción, cobra los créditos (ADR-0005: solo si salió
   bien) y avisa «listo».

Si el motor no respondió (caído, sin red, llave rechazada) se reintenta con
espera creciente hasta ``MAX_ATTEMPTS``; si el motor no pudo con el audio,
o el archivo no está, falla sin cobrar y la pantalla dice por qué.

``recover`` regresa a la cola lo que quedó a medias si el trabajador se
cayó, y ``purge`` borra los archivos que cumplieron sus días de guarda
(ADR-0004; el texto se queda).

No hace: no corre el ciclo ni duerme (``app/worker.py``).
"""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from app.application.audit import Actor, AuditEntry
from app.application.ports.audios import AudioJobs, AudioVault
from app.application.ports.changes import ChangePublisherPort
from app.application.ports.credits import CreditGatePort
from app.application.ports.transcriber import AudioInput, Transcriber
from app.domain.audios import (
    AUDIO_TYPES,
    MAX_ATTEMPTS,
    AudioFileGoneError,
    AudioJob,
    AudioStatus,
    retry_delay,
)
from app.domain.changes import Change, ChangeKind
from app.domain.transcription import TranscriberUnavailableError, TranscriptionFailedError

logger = logging.getLogger(__name__)

ACTION_PURGED = "audio.purged"
# Quién firma en la bitácora lo que hace el trabajador.
SYSTEM_ACTOR = Actor("sistema")
# Cuántos archivos se borran por vuelta: el resto, en la siguiente.
PURGE_BATCH = 100


def neutral_filename(audio_id: int, mime_type: str) -> str:
    """El nombre con que el audio llega al motor: «audio-<id>.<extensión>».

    Args:
        audio_id: El audio.
        mime_type: Su tipo.

    Returns:
        El nombre, sin nada del original.
    """
    extension = next((ext for ext, kind in AUDIO_TYPES.items() if kind == mime_type), "bin")
    return f"audio-{audio_id}.{extension}"


class TranscribeAudios:
    """La cola de audios.

    Args:
        jobs: La cola en la base.
        vault: Los archivos cifrados.
        transcriber: El motor (``TRANSCRIBER``).
        credits: La puerta de créditos (cobra al terminar).
        changes: Dónde se dejan los avisos en vivo.
        clock: La hora actual (UTC).
    """

    def __init__(  # noqa: PLR0913 - cada dependencia es un puerto distinto
        self,
        *,
        jobs: AudioJobs,
        vault: AudioVault,
        transcriber: Transcriber,
        credit_gate: CreditGatePort,
        changes: ChangePublisherPort,
        clock: Callable[[], datetime],
    ) -> None:
        self._jobs = jobs
        self._vault = vault
        self._transcriber = transcriber
        self._credits = credit_gate
        self._changes = changes
        self._clock = clock

    async def run_once(self) -> bool:
        """Hace el siguiente audio de la cola.

        Returns:
            ``True`` si había uno (bien o mal); ``False`` si la cola está vacía.
        """
        job = await self._jobs.claim(self._clock())
        if job is None:
            return False
        await self._notify(job, AudioStatus.TRANSCRIBING)
        logger.info(
            "Transcribiendo",
            extra={"audio_id": job.id, "attempt": job.attempts, "engine": self._transcriber.name},
        )
        try:
            content = await self._vault.load(job.storage_key)
            transcript = await self._transcriber.transcribe(
                AudioInput(content, neutral_filename(job.id, job.mime_type), job.mime_type)
            )
        except TranscriberUnavailableError as error:
            await self._unavailable(job, error.message)
            return True
        except (TranscriptionFailedError, AudioFileGoneError) as error:
            await self._fail(job, error.message, error.code)
            return True
        await self._jobs.finish(job.id, transcript)
        await self._credits.charge(job.user_id, job.is_superuser, job.cost)
        logger.info(
            "Audio transcrito",
            extra={
                "audio_id": job.id,
                "segments": len(transcript.segments),
                "speakers": len(transcript.speakers),
                "cost": job.cost,
            },
        )
        await self._notify(job, AudioStatus.DONE)
        return True

    async def recover(self, stale_after: timedelta) -> list[int]:
        """Regresa a la cola los audios que quedaron a medias.

        Args:
            stale_after: Cuánto puede tardar un audio antes de darlo por
                abandonado (más que el tiempo máximo del motor).

        Returns:
            Los audios que regresaron a la cola.
        """
        released = await self._jobs.release_stale(self._clock() - stale_after)
        if released:
            logger.warning("Audios a medias regresaron a la cola", extra={"audios": released})
        return released

    async def purge(self) -> int:
        """Borra los archivos que cumplieron sus días de guarda.

        Returns:
            Cuántos se borraron.
        """
        expired = await self._jobs.expired(self._clock(), PURGE_BATCH)
        for item in expired:
            await self._vault.delete(item.storage_key)
            await self._jobs.mark_purged(item.audio_id, AuditEntry(SYSTEM_ACTOR, ACTION_PURGED, {}))
        if expired:
            logger.info("Archivos de audio borrados por antigüedad", extra={"count": len(expired)})
        return len(expired)

    async def _unavailable(self, job: AudioJob, message: str) -> None:
        if job.attempts < MAX_ATTEMPTS:
            retry_at = self._clock() + retry_delay(job.attempts)
            await self._jobs.postpone(job.id, retry_at, message)
            logger.warning(
                "El motor no respondió; se reintenta",
                extra={"audio_id": job.id, "attempt": job.attempts, "retry_at": retry_at},
            )
            await self._notify(job, AudioStatus.QUEUED)
            return
        await self._fail(job, message, TranscriberUnavailableError.code)

    async def _fail(self, job: AudioJob, message: str, code: str) -> None:
        await self._jobs.fail(job.id, message)
        logger.warning("El audio falló", extra={"audio_id": job.id, "code": code})
        await self._notify(job, AudioStatus.FAILED)

    async def _notify(self, job: AudioJob, status: AudioStatus) -> None:
        await self._changes.publish(Change(ChangeKind.AUDIO, job.id, job.user_id, str(status)))
