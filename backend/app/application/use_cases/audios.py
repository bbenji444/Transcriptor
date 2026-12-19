"""Casos de uso de los audios: subir, ver, escuchar, mover, reintentar y borrar (F3).

Subir un audio (``ManageAudios.upload``), en este orden:

1. el nombre y el tipo (por extensión), el tamaño y la duración, que mide
   el servidor (ADR-0005), contra los topes (ADR-0004);
2. la carpeta, si se eligió una: tiene que ser de la persona;
3. los créditos: lo que cuesta este audio más lo que costarán los que ya
   esperan en su cola (409 ``insufficient_credits`` si no alcanzan);
4. el archivo cifrado al disco y el audio en la cola de la base, con su
   registro en la bitácora. Si la base falla, el archivo se borra;
5. el aviso en vivo, para que «En proceso» lo muestre.

Cobrar es del trabajador, al terminar (``TranscribeAudios``).

Ver lo decide la seguridad por filas; cambiar, reintentar y borrar solo la
dueña del audio (aunque un superusuario o una persona con la carpeta
compartida lo vean: ``AudioForbiddenError``). «Volver a analizar» (F4) lo
pide la dueña o un superusuario. «Volver a transcribir» (F7), también: a la
dueña se le cobra como un audio nuevo; a un superusuario, sobre un audio
ajeno, no (ADR-0005: los superusuarios no gastan créditos).

Nunca se escribe el nombre del archivo ni su texto en los logs: solo ids y
números (CLAUDE.md §6.1). En la bitácora sí va el nombre (§8).

No hace: no transcribe ni cobra (``TranscribeAudios``) ni habla HTTP.
"""

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime

from app.application.audit import Actor, AuditEntry
from app.application.ports.audios import AudioFilter, AudioProbe, AudioStore, AudioVault
from app.application.ports.changes import ChangePublisherPort
from app.application.ports.credits import CreditGatePort
from app.domain.access import AuthUser
from app.domain.audios import (
    Audio,
    AudioDetail,
    AudioFileGoneError,
    AudioForbiddenError,
    AudioLimits,
    AudioNotAnalyzableError,
    AudioNotFoundError,
    AudioNotRetranscribableError,
    AudioNotRetryableError,
    AudioStatus,
    NewAudio,
    audio_type,
    clean_name,
    purge_after,
)
from app.domain.changes import Change, ChangeKind
from app.domain.errors import CaseNotFoundError

logger = logging.getLogger(__name__)

ACTION_UPLOADED = "audio.uploaded"
ACTION_PLAYED = "audio.played"
ACTION_UPDATED = "audio.updated"
ACTION_RETRIED = "audio.retried"
ACTION_DELETED = "audio.deleted"
ACTION_REANALYSIS = "audio.reanalysis_requested"
ACTION_RETRANSCRIBE = "audio.retranscribe_requested"
# Una página de la lista: lo que cabe en pantalla con holgura.
MAX_PAGE = 100
_SECONDS_DECIMALS = 1
_NOT_FOUND = "Ese audio no existe o no lo puedes ver."
_NOT_YOURS = "Solo quien subió el audio puede cambiarlo, volver a intentarlo o borrarlo."
_CASE_NOT_FOUND = "Esa carpeta no existe o no es tuya."
_NOT_YOURS_ANALYSIS = "Solo quien subió el audio o un superusuario lo vuelve a analizar."
_NOT_YOURS_REDO = "Solo quien lo subió o un superusuario puede volver a transcribirlo."
_NOT_REDOABLE = "Solo se vuelve a transcribir un audio ya transcrito."


@dataclass(frozen=True, slots=True)
class AudioSettings:
    """Topes, días de guarda y motor (``AUDIO_*`` y ``TRANSCRIBER`` del ``.env``).

    Attributes:
        limits: Tamaño y duración máximos.
        retention_days: Días que se guarda el archivo.
        engine: El motor de hoy, como lo anotará en cada audio
            («openai/gpt-transcribe+gpt-4o-transcribe-diarize», F7).
        separates_speakers: Si ese motor separa hablantes (Whisper y el de
            prueba no): la pantalla no lo promete al volver a transcribir.
    """

    limits: AudioLimits
    retention_days: int
    engine: str
    separates_speakers: bool = False


@dataclass(frozen=True, slots=True)
class Playback:
    """Lo que se manda al reproductor.

    Attributes:
        content: Los bytes del archivo original.
        mime_type: Su tipo.
    """

    content: bytes
    mime_type: str


class ManageAudios:
    """Los audios de cada persona.

    Args:
        store: Los audios en la base.
        vault: Los archivos cifrados.
        probe: Quién mide la duración.
        credits: La puerta de créditos (``ManageCredits``).
        changes: Dónde se dejan los avisos en vivo.
        settings: Topes y días de guarda.
        clock: La hora actual (UTC).
    """

    def __init__(  # noqa: PLR0913 - cada dependencia es un puerto distinto
        self,
        *,
        store: AudioStore,
        vault: AudioVault,
        probe: AudioProbe,
        credit_gate: CreditGatePort,
        changes: ChangePublisherPort,
        settings: AudioSettings,
        clock: Callable[[], datetime],
    ) -> None:
        self._store = store
        self._vault = vault
        self._probe = probe
        self._credits = credit_gate
        self._changes = changes
        self._settings = settings
        self._clock = clock

    @property
    def settings(self) -> AudioSettings:
        """Los topes, para decírselos a la pantalla."""
        return self._settings

    async def upload(
        self,
        user: AuthUser,
        filename: str,
        content: bytes,
        case_id: int | None,
        ip: str | None,
    ) -> Audio:
        """Revisa un audio, lo guarda cifrado y lo pone en la cola.

        Args:
            user: Quién lo sube.
            filename: El nombre del archivo.
            content: Sus bytes.
            case_id: La carpeta donde va, si se eligió una.
            ip: IP de la petición (bitácora).

        Returns:
            El audio, en cola.

        Raises:
            UnsupportedAudioError: Si no es un audio aceptado o no se puede leer.
            AudioTooLargeError: Si pesa de más.
            AudioTooLongError: Si dura de más.
            CaseNotFoundError: Si la carpeta no es suya.
            InsufficientCreditsError: Si no le alcanzan los créditos.
        """
        name = clean_name(filename)
        mime_type = audio_type(name)
        limits = self._settings.limits
        limits.check_size(len(content))
        seconds = await self._probe.duration_seconds(content)
        limits.check_duration(seconds)
        if case_id is not None and not await self._store.owns_case(user.user_id, case_id):
            raise CaseNotFoundError(_CASE_NOT_FOUND)
        cost = await self._credits.quote(seconds)
        await self._credits.check(user, cost, await self._store.reserved_costs(user.user_id))
        storage_key = await self._vault.store(content)
        new = NewAudio(
            user_id=user.user_id,
            case_id=case_id,
            name=name,
            mime_type=mime_type,
            size_bytes=len(content),
            duration_seconds=seconds,
            sha256=hashlib.sha256(content).hexdigest(),
            cost=cost,
            purge_at=purge_after(self._clock(), self._settings.retention_days),
        )
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_UPLOADED,
            {
                "name": name,
                "duration_seconds": round(seconds, _SECONDS_DECIMALS),
                "cost": cost,
                "case_id": case_id,
            },
        )
        try:
            audio = await self._store.add(new, storage_key, audit)
        except BaseException:
            # Sin fila en la base, nadie podría llegar al archivo: se borra.
            await self._vault.delete(storage_key)
            raise
        logger.info(
            "Audio en cola",
            extra={
                "audio_id": audio.id,
                "user_id": user.user_id,
                "seconds": round(seconds, _SECONDS_DECIMALS),
                "bytes": len(content),
            },
        )
        await self._publish(audio)
        return audio

    async def find(self, user: AuthUser, wanted: AudioFilter) -> list[Audio]:
        """Los audios que ve la persona.

        Args:
            user: Quién pide.
            wanted: Filtros y cursor.

        Returns:
            Del más nuevo al más viejo.
        """
        limit = max(1, min(wanted.limit, MAX_PAGE))
        return await self._store.find(user.user_id, replace(wanted, limit=limit))

    async def get(self, user: AuthUser, audio_id: int) -> AudioDetail:
        """Un audio con su transcripción.

        Args:
            user: Quién pide (la base decide si lo ve).
            audio_id: El audio.

        Returns:
            El audio y sus segmentos.

        Raises:
            AudioNotFoundError: Si no existe o no lo ve.
        """
        del user  # Lo decide la seguridad por filas, con el contexto de la petición.
        detail = await self._store.get(audio_id)
        if detail is None:
            raise AudioNotFoundError(_NOT_FOUND)
        return detail

    async def play(
        self, user: AuthUser, audio_id: int, ip: str | None, *, log: bool = True
    ) -> Playback:
        """El archivo original, para escucharlo (queda en la bitácora).

        Args:
            user: Quién escucha.
            audio_id: El audio.
            ip: IP de la petición.
            log: Si se anota en la bitácora (el reproductor pide el archivo
                por pedazos; solo el primero se anota).

        Returns:
            Los bytes y su tipo, en un formato que toca el navegador (el
            original, o MP3 si su códec no se toca).

        Raises:
            AudioNotFoundError: Si no existe o no lo ve.
            AudioFileGoneError: Si el archivo ya se borró.
        """
        found = await self._store.file_of(audio_id)
        if found is None:
            raise AudioNotFoundError(_NOT_FOUND)
        if found.deleted:
            msg = "El audio se borró por antigüedad (se guardan 90 días); el texto se conserva."
            raise AudioFileGoneError(msg)
        try:
            content = await self._vault.load(found.storage_key)
        except AudioFileGoneError as error:
            # El analista lee el mensaje neutro (409); lo técnico, solo el log.
            if error.detail:
                logger.warning(
                    "No se pudo abrir el archivo del audio",
                    extra={"audio_id": audio_id, "code": error.code, "detail": error.detail},
                )
            raise
        if log:
            await self._store.log(audio_id, AuditEntry(Actor(user.username, ip), ACTION_PLAYED, {}))
        # Un WAV de telefonía (GSM), AMR o 3GP no se toca en el navegador: se convierte.
        playable, mime_type = await self._probe.playable(content, found.mime_type)
        return Playback(playable, mime_type)

    async def update(
        self,
        user: AuthUser,
        audio_id: int,
        changes: dict[str, object],
        ip: str | None,
    ) -> Audio:
        """Cambia el nombre o la carpeta de un audio propio.

        Args:
            user: Quién pide.
            audio_id: El audio.
            changes: ``name`` (texto) y ``case_id`` (número o ``None`` para
                sacarlo de su carpeta); lo que no venga se queda igual.
            ip: IP de la petición.

        Returns:
            El audio cambiado.

        Raises:
            AudioNotFoundError: Si no existe o no lo ve.
            AudioForbiddenError: Si no es suyo.
            CaseNotFoundError: Si la carpeta no es suya.
            UnsupportedAudioError: Si el nombre nuevo pierde la extensión de audio.
        """
        current = await self._own(user, audio_id)
        name = current.name
        if "name" in changes:
            name = clean_name(str(changes["name"]))
            audio_type(name)
        case_id = current.case_id
        if "case_id" in changes:
            raw = changes["case_id"]
            case_id = int(str(raw)) if raw is not None else None
            if case_id is not None and not await self._store.owns_case(user.user_id, case_id):
                raise CaseNotFoundError(_CASE_NOT_FOUND)
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_UPDATED,
            {
                "before": {"name": current.name, "case_id": current.case_id},
                "after": {"name": name, "case_id": case_id},
            },
        )
        audio = await self._store.update(audio_id, user.user_id, name, case_id, audit)
        if audio is None:
            raise AudioNotFoundError(_NOT_FOUND)
        await self._publish(audio)
        return audio

    async def retry(self, user: AuthUser, audio_id: int, ip: str | None) -> Audio:
        """Vuelve a poner en cola un audio propio que falló.

        Raises:
            AudioNotFoundError: Si no existe o no lo ve.
            AudioForbiddenError: Si no es suyo.
            AudioNotRetryableError: Si no falló.
            AudioFileGoneError: Si su archivo ya se borró.
            InsufficientCreditsError: Si ya no le alcanzan los créditos.
        """
        current = await self._own(user, audio_id)
        if current.status != AudioStatus.FAILED:
            msg = "Solo se vuelve a intentar un audio que falló."
            raise AudioNotRetryableError(msg)
        if not current.playable:
            msg = "El audio ya se borró por antigüedad: no se puede volver a transcribir."
            raise AudioFileGoneError(msg)
        await self._credits.check(
            user, current.cost, await self._store.reserved_costs(user.user_id)
        )
        audit = AuditEntry(Actor(user.username, ip), ACTION_RETRIED, {"name": current.name})
        audio = await self._store.retry(audio_id, user.user_id, audit)
        if audio is None:
            raise AudioNotRetryableError("Solo se vuelve a intentar un audio que falló.")
        await self._publish(audio)
        return audio

    async def delete(self, user: AuthUser, audio_id: int, ip: str | None) -> None:
        """Borra un audio propio: su archivo, su texto y su fila.

        Raises:
            AudioNotFoundError: Si no existe o no lo ve.
            AudioForbiddenError: Si no es suyo.
        """
        current = await self._own(user, audio_id)
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_DELETED,
            {"name": current.name, "duration_seconds": current.duration_seconds},
        )
        storage_key = await self._store.delete(audio_id, user.user_id, audit)
        if storage_key is None:
            raise AudioNotFoundError(_NOT_FOUND)
        await self._vault.delete(storage_key)
        await self._changes.publish(Change(ChangeKind.AUDIO, audio_id, user.user_id, "deleted"))

    async def request_analysis(self, user: AuthUser, audio_id: int, ip: str | None) -> Audio:
        """Pide volver a analizar un audio ya transcrito, con el diccionario de hoy (F4).

        No se vuelve a transcribir ni se cobra: el trabajador repasa el texto
        guardado cuando no tiene audios por transcribir.

        Args:
            user: Quién pide (la dueña o un superusuario).
            audio_id: El audio.
            ip: IP de la petición.

        Returns:
            El audio, con la petición anotada.

        Raises:
            AudioNotFoundError: Si no existe o no lo ve.
            AudioForbiddenError: Si no es suyo y no es superusuario.
            AudioNotAnalyzableError: Si todavía no está transcrito o falló.
        """
        detail = await self._store.get(audio_id)
        if detail is None:
            raise AudioNotFoundError(_NOT_FOUND)
        current = detail.audio
        if current.user_id != user.user_id and not user.is_superuser:
            raise AudioForbiddenError(_NOT_YOURS_ANALYSIS)
        if current.status != AudioStatus.DONE:
            msg = "Solo se vuelve a analizar un audio ya transcrito."
            raise AudioNotAnalyzableError(msg)
        audit = AuditEntry(Actor(user.username, ip), ACTION_REANALYSIS, {"name": current.name})
        if not await self._store.request_analysis(audio_id, audit):
            raise AudioNotAnalyzableError("Solo se vuelve a analizar un audio ya transcrito.")
        await self._publish(current)
        refreshed = await self._store.get(audio_id)
        return refreshed.audio if refreshed else current

    async def retranscribe(self, user: AuthUser, audio_id: int, ip: str | None) -> Audio:
        """Vuelve a transcribir un audio ya transcrito con el motor de hoy (F7).

        Lo pide la dueña (se le cobra como uno nuevo) o un superusuario (sobre un
        audio ajeno no se cobra). Si falla, se queda la transcripción de antes.

        Args:
            user: Quién pide.
            audio_id: El audio.
            ip: IP de la petición (bitácora).

        Returns:
            El audio, de nuevo en cola.

        Raises:
            AudioNotFoundError: Si no existe o no lo ve.
            AudioForbiddenError: Si no es suyo y no es superusuario.
            AudioNotRetranscribableError: Si no está «listo».
            AudioFileGoneError: Si su archivo ya se borró.
            InsufficientCreditsError: Si a la dueña ya no le alcanzan los créditos.
        """
        detail = await self._store.get(audio_id)
        if detail is None:
            raise AudioNotFoundError(_NOT_FOUND)
        current = detail.audio
        own = current.user_id == user.user_id
        if not own and not user.is_superuser:
            raise AudioForbiddenError(_NOT_YOURS_REDO)
        if current.status != AudioStatus.DONE:
            raise AudioNotRetranscribableError(_NOT_REDOABLE)
        if not current.playable:
            msg = "El audio ya se borró por antigüedad: no se puede volver a transcribir."
            raise AudioFileGoneError(msg)
        charge = own
        if charge:
            await self._credits.check(
                user, current.cost, await self._store.reserved_costs(user.user_id)
            )
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_RETRANSCRIBE,
            {"name": current.name, "engine_before": current.engine, "charged": charge},
        )
        audio = await self._store.request_redo(audio_id, charge, audit)
        if audio is None:
            # Alguien más lo pidió al mismo tiempo (ya no está «listo»).
            raise AudioNotRetranscribableError(_NOT_REDOABLE)
        await self._publish(audio)
        logger.info(
            "Audio pedido para volver a transcribir",
            extra={"audio_id": audio_id, "charged": charge},
        )
        return audio

    async def request_analysis_all(self, user: AuthUser, ip: str | None) -> int:
        """Pide volver a analizar todos los audios transcritos (F4).

        A una persona, los suyos; a un superusuario, los de todos (por
        ejemplo, después de cambiar las claves del equipo).

        Args:
            user: Quién pide.
            ip: IP de la petición.

        Returns:
            Cuántos audios quedaron pedidos.
        """
        owner_id = None if user.is_superuser else user.user_id
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_REANALYSIS,
            {"scope": "all" if owner_id is None else "mine"},
        )
        count = await self._store.request_analysis_all(owner_id, audit)
        logger.info("Audios pedidos para volver a analizar", extra={"count": count})
        return count

    async def _own(self, user: AuthUser, audio_id: int) -> Audio:
        detail = await self._store.get(audio_id)
        if detail is None:
            raise AudioNotFoundError(_NOT_FOUND)
        if detail.audio.user_id != user.user_id:
            raise AudioForbiddenError(_NOT_YOURS)
        return detail.audio

    async def _publish(self, audio: Audio) -> None:
        await self._changes.publish(
            Change(ChangeKind.AUDIO, audio.id, audio.user_id, str(audio.status))
        )
