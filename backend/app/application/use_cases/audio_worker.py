"""El trabajador: toma audios de la cola, los transcribe, cobra, analiza y avisa (F3, F4).

``TranscribeAudios.run_once`` hace un audio:

1. toma el siguiente de la cola (``AudioJobs.claim``, sin chocar con otro
   trabajador) y avisa «transcribiendo»;
2. lee el archivo cifrado y se lo pasa al motor (``Transcriber``), con un
   nombre neutro: el nombre real del archivo no sale de la máquina. Le da
   como pistas las palabras del diccionario del dueño y del equipo (F7,
   ``transcription_hints``; ``TRANSCRIPTION_HINTS=false`` las apaga): si no
   se pueden leer, transcribe sin ellas. Si el motor separa a los hablantes
   en un paso aparte (OpenAI híbrido), avisa cuando ya tiene el texto y el
   audio pasa a «separando hablantes» (F7); si anotarlo falla, sigue igual;
3. guarda la transcripción, cobra los créditos (ADR-0005: solo si salió
   bien) y avisa «analizando»;
4. busca las claves del diccionario, calcula el nivel de interés y hace el
   resumen (``AnalyzeTranscript``, F4), lo guarda y avisa «listo».

Si la cola está vacía, atiende un «Volver a analizar» pendiente: repasa el
texto guardado con el diccionario de hoy, sin transcribir ni cobrar. Si
mientras lo hacía alguien lo volvió a pedir (por ejemplo, corrigió un
renglón, F7), ese análisis ya es viejo: no se guarda y la siguiente vuelta
lo rehace con el texto de ahora.

Si el análisis falla (la base no respondió), el audio queda listo sin
análisis y se puede volver a pedir: lo transcrito y cobrado no se pierde.

Si el motor no respondió (caído, sin red, llave rechazada) se reintenta con
espera creciente hasta ``MAX_ATTEMPTS``; si el motor no pudo con el audio,
o el archivo no está, falla sin cobrar y la pantalla dice por qué.

«Volver a transcribir» (F7) pasa por la misma cola: se cobra como uno nuevo,
salvo que un superusuario lo haya pedido sobre un audio ajeno
(``AudioJob.chargeable``). Si falla, el audio regresa a listo con su texto
de antes y no se cobra.

``recover`` regresa a la cola lo que quedó a medias si el trabajador se
cayó, y ``purge`` borra los archivos que cumplieron sus días de guarda
(ADR-0004; el texto se queda).

No hace: no corre el ciclo ni duerme (``app/worker.py``).
"""

import logging
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta

from app.application.audit import Actor, AuditEntry
from app.application.ports.audios import AudioJobs, AudioVault
from app.application.ports.changes import ChangePublisherPort
from app.application.ports.credits import CreditGatePort
from app.application.ports.dictionary import KeywordSource
from app.application.ports.transcriber import AudioInput, Transcriber
from app.application.use_cases.analysis import AnalyzeTranscript
from app.domain.audios import (
    AUDIO_TYPES,
    MAX_ATTEMPTS,
    AudioFileGoneError,
    AudioJob,
    AudioStatus,
    retry_delay,
)
from app.domain.changes import Change, ChangeKind
from app.domain.dictionary import transcription_hints
from app.domain.transcription import (
    UNAVAILABLE_GAVE_UP,
    Segment,
    TranscriberUnavailableError,
    TranscriptionFailedError,
)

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
        analyzer: El análisis (claves, nivel y resumen).
        changes: Dónde se dejan los avisos en vivo.
        clock: La hora actual (UTC).
        keywords: Las palabras del diccionario, para dárselas al motor como
            pistas (``None``: sin pistas).
        use_hints: Si se mandan las pistas (``TRANSCRIPTION_HINTS``).
    """

    def __init__(  # noqa: PLR0913 - cada dependencia es un puerto distinto
        self,
        *,
        jobs: AudioJobs,
        vault: AudioVault,
        transcriber: Transcriber,
        credit_gate: CreditGatePort,
        analyzer: AnalyzeTranscript,
        changes: ChangePublisherPort,
        clock: Callable[[], datetime],
        keywords: KeywordSource | None = None,
        use_hints: bool = True,
    ) -> None:
        self._jobs = jobs
        self._vault = vault
        self._transcriber = transcriber
        self._credits = credit_gate
        self._analyzer = analyzer
        self._changes = changes
        self._clock = clock
        self._keywords = keywords
        self._use_hints = use_hints

    async def run_once(self) -> bool:
        """Hace el siguiente audio de la cola.

        Returns:
            ``True`` si había algo que hacer (bien o mal); ``False`` si no.
        """
        job = await self._jobs.claim(self._clock())
        if job is None:
            return await self._reanalyze_one()
        await self._notify(job, AudioStatus.TRANSCRIBING)
        logger.info(
            "Transcribiendo",
            extra={"audio_id": job.id, "attempt": job.attempts, "engine": self._transcriber.name},
        )
        try:
            content = await self._vault.load(job.storage_key)
            hints = await self._hints(job.user_id)
            transcript = await self._transcriber.transcribe(
                AudioInput(content, neutral_filename(job.id, job.mime_type), job.mime_type),
                hints,
                on_diarizing=lambda: self._diarizing(job),
            )
        except TranscriberUnavailableError as error:
            await self._unavailable(job, error)
            return True
        except TranscriptionFailedError as error:
            await self._fail(job, error.message, error.code, error.detail)
            return True
        except AudioFileGoneError as error:
            await self._fail(job, error.message, error.code, error.detail)
            return True
        await self._jobs.finish(job.id, transcript, AudioStatus.ANALYZING)
        if job.chargeable:
            await self._credits.charge(job.user_id, job.is_superuser, job.cost)
        logger.info(
            "Audio transcrito",
            extra={
                "audio_id": job.id,
                "segments": len(transcript.segments),
                "speakers": len(transcript.speakers),
                "cost": job.cost,
                "redo": job.redo,
                "charged": job.chargeable,
            },
        )
        await self._notify(job, AudioStatus.ANALYZING)
        await self._analyze(job.id, job.user_id, transcript.segments, transcript.language)
        await self._notify(job, AudioStatus.DONE)
        return True

    async def _hints(self, owner_id: int) -> tuple[str, ...]:
        """Las pistas para el motor; vacías si están apagadas o no se pudieron leer."""
        if not self._use_hints or self._keywords is None:
            return ()
        try:
            return transcription_hints(await self._keywords.keywords_for(owner_id), owner_id)
        except Exception:
            # Sin pistas el motor transcribe igual, solo un poco peor los nombres.
            logger.warning("No se pudieron leer las pistas", extra={"audio_owner": owner_id})
            return ()

    async def _diarizing(self, job: AudioJob) -> None:
        """Anota y avisa «separando hablantes»; si falla, el audio sigue igual."""
        try:
            await self._jobs.advance(job.id, AudioStatus.DIARIZING)
            await self._notify(job, AudioStatus.DIARIZING)
        except Exception:
            # Es solo la etapa que ve la pantalla: la transcripción no se detiene.
            logger.warning("No se pudo anotar la etapa", extra={"audio_id": job.id})

    async def _reanalyze_one(self) -> bool:
        pending = await self._jobs.claim_analysis()
        if pending is None:
            return False
        segments = await self._jobs.segments_of(pending.id)
        await self._changes.publish(
            Change(ChangeKind.AUDIO, pending.id, pending.user_id, str(AudioStatus.ANALYZING))
        )
        await self._analyze(pending.id, pending.user_id, segments, pending.language)
        await self._changes.publish(
            Change(ChangeKind.AUDIO, pending.id, pending.user_id, str(AudioStatus.DONE))
        )
        return True

    async def _analyze(
        self, audio_id: int, owner_id: int, segments: Sequence[Segment], language: str
    ) -> None:
        try:
            analysis = await self._analyzer.analyze(audio_id, owner_id, segments, language)
            saved = await self._jobs.save_analysis(audio_id, analysis)
        except Exception:
            # Lo transcrito y cobrado se queda; el análisis se puede volver a pedir.
            logger.exception("El análisis falló", extra={"audio_id": audio_id})
            await self._jobs.skip_analysis(audio_id)
            return
        if not saved:
            # Lo volvieron a pedir a medias (una corrección, F7): la siguiente
            # vuelta lo rehace con el texto de ahora.
            logger.info("Análisis viejo descartado", extra={"audio_id": audio_id})
            return
        logger.info(
            "Audio analizado",
            extra={
                "audio_id": audio_id,
                "level": analysis.level,
                "findings": len(analysis.findings),
                "summary_engine": analysis.summary_engine,
            },
        )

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

    async def _unavailable(self, job: AudioJob, error: TranscriberUnavailableError) -> None:
        # El analista lee un aviso que no dice con qué se transcribe; lo
        # técnico (``detail``) va solo al log (regla de Benji, 11-12/12/2026).
        if job.attempts < MAX_ATTEMPTS:
            retry_at = self._clock() + retry_delay(job.attempts)
            await self._jobs.postpone(job.id, retry_at, error.message)
            logger.warning(
                "El motor no respondió; se reintenta",
                extra={
                    "audio_id": job.id,
                    "attempt": job.attempts,
                    "retry_at": retry_at,
                    "detail": error.detail,
                },
            )
            await self._notify(job, AudioStatus.QUEUED)
            return
        # Ya no se reintenta: «se reintenta solo» dejaría de ser cierto.
        await self._fail(job, UNAVAILABLE_GAVE_UP, error.code, error.detail)

    async def _fail(self, job: AudioJob, message: str, code: str, detail: str = "") -> None:
        # Volver a transcribir que falla regresa a listo con el texto de antes.
        status = await self._jobs.fail(job.id, message)
        logger.warning(
            "El audio falló",
            extra={
                "audio_id": job.id,
                "code": code,
                "detail": detail,
                "redo": job.redo,
                "status": str(status),
            },
        )
        await self._notify(job, status)

    async def _notify(self, job: AudioJob, status: AudioStatus) -> None:
        await self._changes.publish(Change(ChangeKind.AUDIO, job.id, job.user_id, str(status)))
