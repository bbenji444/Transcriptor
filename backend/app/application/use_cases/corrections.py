"""Corregir a mano un renglón de la transcripción y restaurar el original (F7, parte 2).

``CorrectTranscript.edit`` (``EditSegment`` del diseño), en este orden:

1. el audio, si la persona lo ve (404 si no);
2. que pueda corregirlo: la dueña o un superusuario (403 para quien lo ve
   por una carpeta compartida, como «Volver a transcribir»);
3. que el audio esté listo y sin «Volver a transcribir» pendiente (409
   ``audio_busy``); un «Volver a analizar» pendiente no bloquea, así se
   corrigen varios renglones seguidos;
4. el renglón (404 ``segment_not_found``), el texto y el hablante (422);
5. el choque optimista: si el texto o el hablante de la base ya no son los
   que la persona tenía en pantalla (``base_text``, ``base_speaker``), 409
   ``segment_changed`` con lo que dice ahora, para que dos analistas no se
   pisen (tampoco con un cambio de hablante);
6. si no cambió nada, se responde sin escribir ni anotar;
7. si cambió, el repositorio guarda en una transacción: el original de la
   máquina (solo la primera vez), quién y cuándo, borra las dudas si cambió
   el texto, pide volver a analizar (el mecanismo de la F4: no se cobra) y
   deja el registro en la bitácora.

``CorrectTranscript.restore`` (``RestoreSegment``) regresa el renglón a lo de
la máquina con las mismas reglas de quién y cuándo; si no estaba corregido,
no hace nada.

``CorrectTranscript.merge`` («Unir letras», ADR-0008) pasa todos los renglones
de una letra a otra con las mismas reglas de quién y cuándo: revisa las dos
letras (422 ``invalid_speaker`` si alguna no tiene renglones, ``same_speaker``
si son la misma), toma los renglones de la primera y el repositorio los
cambia en una transacción como corrección a mano de cada uno, solo si siguen
siendo exactamente esos (si no, 409 ``speakers_changed`` sin escribir nada).
``CorrectTranscript.split`` («Separar») regresa a su letra los renglones que
la máquina le puso y hoy están en otra; si no hay ninguno, no hace nada.
Las letras no se vuelven a nombrar.

``CorrectTranscript.name_speaker`` (16/12/2026) le pone a una letra que habla
el nombre del participante («Juan Pérez»), o se lo quita con el nombre
vacío, con las mismas reglas de quién y cuándo. No cambia renglones ni
rehace el análisis; si el nombre ya era ese, no escribe ni anota.

``CorrectTranscript.join`` («Unir con el siguiente», F8, ADR-0009) deja un
renglón y el que le sigue en uno solo, con las mismas reglas de quién y
cuándo: 422 ``no_next_segment`` si es el último, 409 ``segments_changed``
si alguno ya no dice lo que la persona tenía en pantalla. El repositorio lo
hace en una transacción: recorre los renglones de abajo y reacomoda los
hallazgos y las citas del análisis. ``CorrectTranscript.unjoin``
(«Separar») deshace la última unión de un renglón: los dos regresan como
estaban (422 ``segment_not_joined`` si no estaba unido).

El análisis se rehace en el trabajador con el texto vigente: los hallazgos
se recalculan y sus letras vuelven a cuadrar.

Nunca va el texto en la bitácora ni en los logs: solo el nombre del audio,
el número de renglón y qué se cambió (CLAUDE.md §6.1).

No hace: no analiza ni habla HTTP.
"""

import logging
from dataclasses import dataclass

from app.application.audit import Actor, AuditEntry
from app.application.ports.audios import AudioStore, SegmentChange, SpeakerMerge, SpeakerSplit
from app.application.ports.changes import ChangePublisherPort
from app.domain.access import AuthUser
from app.domain.audios import Audio, AudioDetail, AudioForbiddenError, AudioNotFoundError
from app.domain.changes import Change, ChangeKind
from app.domain.corrections import (
    AudioBusyError,
    EmptySegmentEditError,
    SegmentChangedError,
    SegmentNotFoundError,
    SpeakersChangedError,
    check_merge,
    check_named_letter,
    check_speaker,
    check_split,
    clean_segment_text,
    clean_speaker_name,
    is_busy,
    lines_of,
    max_segment_chars,
    may_correct,
    split_lines,
)
from app.domain.errors import DomainError
from app.domain.joining import NoNextSegmentError, NotJoinedError, SegmentsChangedError
from app.domain.transcription import Segment

logger = logging.getLogger(__name__)

ACTION_SEGMENT_EDITED = "audio.segment_edited"
ACTION_SEGMENT_RESTORED = "audio.segment_restored"
ACTION_SPEAKERS_MERGED = "audio.speakers_merged"
ACTION_SPEAKERS_SPLIT = "audio.speakers_split"
ACTION_SPEAKER_NAMED = "audio.speaker_named"
ACTION_SEGMENTS_JOINED = "audio.segments_joined"
ACTION_SEGMENTS_UNJOINED = "audio.segments_unjoined"
FIELD_TEXT = "text"
FIELD_SPEAKER = "speaker"
_NOT_FOUND = "Ese audio no existe o no lo puedes ver."
_NO_SEGMENT = "Ese renglón no existe en la transcripción."
_NOT_YOURS = "Solo quien subió el audio o un superusuario corrige la transcripción."
_BUSY = "El audio se está procesando o espera volver a transcribirse; se corrige cuando esté listo."
_CHANGED = "Alguien más cambió este renglón mientras lo editabas."
_EMPTY = "Manda el texto o el hablante del renglón."
_SPEAKERS_CHANGED = (
    "Alguien más cambió los hablantes de este audio mientras tanto; revisa y vuelve a intentarlo."
)
_NO_NEXT = "Ese es el último renglón: no hay siguiente con cuál unirlo."
_NOT_JOINED = "Ese renglón no está unido."
_SEGMENTS_CHANGED = (
    "Alguien más cambió esos renglones mientras tanto; revisa y vuelve a intentarlo."
)


@dataclass(frozen=True, slots=True)
class SegmentEdit:
    """Lo que pide la persona al corregir un renglón.

    Attributes:
        text: El texto nuevo (``None``: no lo cambia).
        speaker: El hablante nuevo (``None``: no lo cambia).
        base_text: El texto que tenía en pantalla al empezar a corregir.
        base_speaker: El hablante que tenía en pantalla.
    """

    text: str | None
    speaker: str | None
    base_text: str
    base_speaker: str


@dataclass(frozen=True, slots=True)
class CorrectedSegment:
    """El renglón como quedó.

    Attributes:
        position: Su número (desde 0).
        segment: El renglón, con su corrección si la tiene.
        analysis_pending: Si el análisis está pedido para rehacerse.
    """

    position: int
    segment: Segment
    analysis_pending: bool


@dataclass(frozen=True, slots=True)
class SpeakersChanged:
    """El audio después de unir o separar letras.

    Attributes:
        lines: Cuántos renglones cambiaron de letra (0: ninguno, no se escribió).
        positions: Cuáles (desde 0).
        detail: El audio como quedó, con su transcripción y su análisis.
    """

    lines: int
    positions: tuple[int, ...]
    detail: AudioDetail


@dataclass(frozen=True, slots=True)
class SegmentsJoined:
    """El audio después de unir dos renglones o de separarlos.

    Attributes:
        position: El renglón que quedó unido, o el primero de los dos que
            regresaron (desde 0).
        detail: El audio como quedó, con su transcripción y su análisis.
    """

    position: int
    detail: AudioDetail


class CorrectTranscript:
    """La corrección a mano de la transcripción.

    Args:
        store: Los audios en la base (con la seguridad por filas de quien pide).
        changes: Dónde se dejan los avisos en vivo.
    """

    def __init__(self, store: AudioStore, changes: ChangePublisherPort) -> None:
        self._store = store
        self._changes = changes

    async def edit(
        self, user: AuthUser, audio_id: int, position: int, wanted: SegmentEdit, ip: str | None
    ) -> CorrectedSegment:
        """Corrige el texto o el hablante de un renglón.

        Args:
            user: Quién corrige.
            audio_id: El audio.
            position: El renglón (desde 0).
            wanted: El texto y el hablante nuevos, y el texto que tenía en pantalla.
            ip: IP de la petición (bitácora).

        Returns:
            El renglón como quedó (sin cambios, si no cambió nada).

        Raises:
            AudioNotFoundError: Si el audio no existe o no lo ve.
            AudioForbiddenError: Si no es suyo y no es superusuario.
            AudioBusyError: Si el audio no está listo o espera volver a transcribirse.
            SegmentNotFoundError: Si el renglón no existe.
            EmptySegmentEditError: Si no trae ni texto ni hablante.
            InvalidSegmentTextError: Si el texto no sirve.
            InvalidSpeakerError: Si el hablante no es de este audio.
            SegmentChangedError: Si alguien más cambió el renglón.
        """
        if wanted.text is None and wanted.speaker is None:
            raise EmptySegmentEditError(_EMPTY)
        detail = await self._editable(user, audio_id)
        current = _segment_at(detail, position)
        machine_text = current.edit.original_text if current.edit else current.text
        text = (
            clean_segment_text(wanted.text, max_segment_chars(machine_text))
            if wanted.text is not None
            else current.text
        )
        speaker = (
            check_speaker(wanted.speaker, detail.segments)
            if wanted.speaker is not None
            else current.speaker
        )
        if current.text != wanted.base_text or current.speaker != wanted.base_speaker:
            raise _changed(current)
        fields = [FIELD_TEXT] if text != current.text else []
        if speaker != current.speaker:
            fields.append(FIELD_SPEAKER)
        if not fields:
            return CorrectedSegment(position, current, detail.audio.analysis_requested)
        audio = detail.audio
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_SEGMENT_EDITED,
            {"name": audio.name, "position": position, "fields": fields},
        )
        # Lo que no cambia va en None: la base deja lo que tenga en ese momento.
        change = SegmentChange(
            text=text if FIELD_TEXT in fields else None,
            speaker=speaker if FIELD_SPEAKER in fields else None,
            base_text=wanted.base_text,
            base_speaker=wanted.base_speaker,
            editor_id=user.user_id,
        )
        saved = await self._store.edit_segment(audio_id, position, change, audit)
        if saved is None:
            raise await self._why_not_saved(user, audio_id, position)
        logger.info(
            "Renglón corregido a mano",
            extra={"audio_id": audio_id, "position": position, "fields": fields},
        )
        await self._publish(audio)
        return CorrectedSegment(position, saved, analysis_pending=True)

    async def restore(
        self, user: AuthUser, audio_id: int, position: int, ip: str | None
    ) -> CorrectedSegment:
        """Regresa un renglón corregido a lo que escribió la máquina.

        Args:
            user: Quién restaura.
            audio_id: El audio.
            position: El renglón (desde 0).
            ip: IP de la petición (bitácora).

        Returns:
            El renglón como quedó (igual, si no estaba corregido).

        Raises:
            AudioNotFoundError: Si el audio no existe o no lo ve.
            AudioForbiddenError: Si no es suyo y no es superusuario.
            AudioBusyError: Si el audio no está listo o espera volver a transcribirse.
            SegmentNotFoundError: Si el renglón no existe.
        """
        detail = await self._editable(user, audio_id)
        current = _segment_at(detail, position)
        if current.edit is None:
            return CorrectedSegment(position, current, detail.audio.analysis_requested)
        audio = detail.audio
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_SEGMENT_RESTORED,
            {"name": audio.name, "position": position},
        )
        saved = await self._store.restore_segment(audio_id, position, audit)
        if saved is None:
            # Otra persona lo restauró o el audio dejó de estar listo a la vez.
            fresh = await self._editable(user, audio_id)
            now = _segment_at(fresh, position)
            return CorrectedSegment(position, now, fresh.audio.analysis_requested)
        logger.info("Renglón restaurado", extra={"audio_id": audio_id, "position": position})
        await self._publish(audio)
        return CorrectedSegment(position, saved, analysis_pending=True)

    async def merge(
        self, user: AuthUser, audio_id: int, raw_from: str, raw_into: str, ip: str | None
    ) -> SpeakersChanged:
        """«Unir letras»: todos los renglones de ``raw_from`` pasan a ``raw_into``.

        Args:
            user: Quién une.
            audio_id: El audio.
            raw_from: La letra que se une («C»).
            raw_into: La letra que se queda («A»).
            ip: IP de la petición (bitácora).

        Returns:
            Cuántos renglones cambiaron, cuáles y el audio como quedó.

        Raises:
            AudioNotFoundError: Si el audio no existe o no lo ve.
            AudioForbiddenError: Si no es suyo y no es superusuario.
            AudioBusyError: Si el audio no está listo o espera volver a transcribirse.
            InvalidSpeakerError: Si alguna letra no tiene renglones, o si la que
                se une la agregó el lápiz (no la máquina).
            SameSpeakerError: Si son la misma letra.
            SpeakersChangedError: Si alguien más movió renglones de esas letras a la vez.
        """
        detail = await self._editable(user, audio_id)
        source, target = check_merge(raw_from, raw_into, detail.segments)
        positions = lines_of(detail.segments, source)
        audio = detail.audio
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_SPEAKERS_MERGED,
            {"name": audio.name, "from": source, "into": target, "lines": len(positions)},
        )
        merge = SpeakerMerge(positions, source, target, user.user_id)
        if not await self._store.merge_speakers(audio_id, merge, audit):
            raise await self._why_not_moved(user, audio_id)
        logger.info(
            "Letras unidas a mano",
            extra={"audio_id": audio_id, "from": source, "into": target, "lines": len(positions)},
        )
        return await self._moved(audio, positions)

    async def split(
        self, user: AuthUser, audio_id: int, raw_letter: str, ip: str | None
    ) -> SpeakersChanged:
        """«Separar»: regresa a su letra los renglones que la máquina le puso.

        Deshace «Unir letras» (y también lo que se movió de esa letra con el
        lápiz): solo cambia el hablante; una corrección del texto se queda.

        Args:
            user: Quién separa.
            audio_id: El audio.
            raw_letter: La letra que regresa («C»).
            ip: IP de la petición (bitácora).

        Returns:
            Cuántos renglones regresaron, cuáles y el audio como quedó (sin
            escribir nada si no había ninguno).

        Raises:
            AudioNotFoundError: Si el audio no existe o no lo ve.
            AudioForbiddenError: Si no es suyo y no es superusuario.
            AudioBusyError: Si el audio no está listo o espera volver a transcribirse.
            InvalidSpeakerError: Si la máquina no usó esa letra en este audio.
            SpeakersChangedError: Si alguien más movió esos renglones a la vez.
        """
        detail = await self._editable(user, audio_id)
        letter = check_split(raw_letter, detail.segments)
        positions = split_lines(detail.segments, letter)
        if not positions:
            return SpeakersChanged(0, (), detail)
        audio = detail.audio
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_SPEAKERS_SPLIT,
            {"name": audio.name, "letter": letter, "lines": len(positions)},
        )
        split = SpeakerSplit(positions, letter, user.user_id)
        if not await self._store.split_speaker(audio_id, split, audit):
            raise await self._why_not_moved(user, audio_id)
        logger.info(
            "Letra separada a mano",
            extra={"audio_id": audio_id, "letter": letter, "lines": len(positions)},
        )
        return await self._moved(audio, positions)

    async def name_speaker(
        self, user: AuthUser, audio_id: int, raw_letter: str, raw_name: str, ip: str | None
    ) -> Audio:
        """Le pone (o le quita) el nombre a un participante.

        Args:
            user: Quién lo nombra.
            audio_id: El audio.
            raw_letter: La letra («A»).
            raw_name: El nombre («Juan Pérez»); vacío se lo quita.
            ip: IP de la petición (bitácora).

        Returns:
            El audio como quedó (igual, si el nombre ya era ese).

        Raises:
            AudioNotFoundError: Si el audio no existe o no lo ve.
            AudioForbiddenError: Si no es suyo y no es superusuario.
            AudioBusyError: Si el audio no está listo o espera volver a transcribirse.
            InvalidSpeakerError: Si esa letra no habla en el audio.
            InvalidSpeakerNameError: Si el nombre es muy largo o trae invisibles.
        """
        detail = await self._editable(user, audio_id)
        letter = check_named_letter(raw_letter, detail.segments)
        name = clean_speaker_name(raw_name)
        audio = detail.audio
        if audio.speaker_names.get(letter, "") == name:
            return audio
        # El nombre de la persona no va en la bitácora ni en el log: solo la letra.
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_SPEAKER_NAMED,
            {"name": audio.name, "letter": letter, "cleared": not name},
        )
        if not await self._store.name_speaker(audio_id, letter, name, audit):
            # El audio dejó de estar listo a la vez: se dice por qué.
            await self._editable(user, audio_id)
            raise AudioBusyError(_BUSY)
        logger.info("Participante nombrado", extra={"audio_id": audio_id, "letter": letter})
        await self._publish(audio)
        fresh = await self._store.get(audio_id)
        if fresh is None:
            raise AudioNotFoundError(_NOT_FOUND)
        return fresh.audio

    async def join(
        self,
        user: AuthUser,
        audio_id: int,
        position: int,
        base: tuple[str, str],
        ip: str | None,
    ) -> SegmentsJoined:
        """«Unir con el siguiente»: el renglón y el que le sigue quedan en uno.

        El unido lleva el hablante del primero y guarda cómo estaban los dos.

        Args:
            user: Quién une.
            audio_id: El audio.
            position: El renglón que se queda (desde 0).
            base: El texto que la persona tenía en pantalla en ese renglón y
                en el siguiente.
            ip: IP de la petición (bitácora).

        Returns:
            El número del renglón unido y el audio como quedó.

        Raises:
            AudioNotFoundError: Si el audio no existe o no lo ve.
            AudioForbiddenError: Si no es suyo y no es superusuario.
            AudioBusyError: Si el audio no está listo o espera volver a transcribirse.
            SegmentNotFoundError: Si el renglón no existe.
            NoNextSegmentError: Si es el último renglón.
            SegmentsChangedError: Si alguien más cambió alguno de los dos.
        """
        detail = await self._editable(user, audio_id)
        head = _segment_at(detail, position)
        if position + 1 >= len(detail.segments):
            raise NoNextSegmentError(_NO_NEXT, {"position": position})
        absorbed = detail.segments[position + 1]
        if (head.text, absorbed.text) != base:
            raise SegmentsChangedError(_SEGMENTS_CHANGED)
        audio = detail.audio
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_SEGMENTS_JOINED,
            {"name": audio.name, "position": position},
        )
        if not await self._store.join_segments(audio_id, position, (head, absorbed), audit):
            raise await self._why_not_joined(user, audio_id)
        logger.info("Renglones unidos a mano", extra={"audio_id": audio_id, "position": position})
        return await self._joined(audio, position)

    async def unjoin(
        self, user: AuthUser, audio_id: int, position: int, base_text: str, ip: str | None
    ) -> SegmentsJoined:
        """«Separar»: deshace la última unión de un renglón.

        Los dos renglones regresan como estaban antes de unirlos; lo que se
        corrigió después en el renglón unido se pierde.

        Args:
            user: Quién separa.
            audio_id: El audio.
            position: El renglón unido (desde 0).
            base_text: El texto que la persona tenía en pantalla en ese renglón.
            ip: IP de la petición (bitácora).

        Returns:
            El número del primero de los dos renglones y el audio como quedó.

        Raises:
            AudioNotFoundError: Si el audio no existe o no lo ve.
            AudioForbiddenError: Si no es suyo y no es superusuario.
            AudioBusyError: Si el audio no está listo o espera volver a transcribirse.
            SegmentNotFoundError: Si el renglón no existe.
            NotJoinedError: Si el renglón no está unido.
            SegmentsChangedError: Si alguien más lo cambió.
        """
        detail = await self._editable(user, audio_id)
        joined = _segment_at(detail, position)
        if not joined.joins:
            raise NotJoinedError(_NOT_JOINED, {"position": position})
        if joined.text != base_text:
            raise SegmentsChangedError(_SEGMENTS_CHANGED)
        audio = detail.audio
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_SEGMENTS_UNJOINED,
            {"name": audio.name, "position": position},
        )
        if not await self._store.unjoin_segment(audio_id, position, joined, audit):
            raise await self._why_not_joined(user, audio_id)
        logger.info(
            "Renglones separados a mano", extra={"audio_id": audio_id, "position": position}
        )
        return await self._joined(audio, position)

    async def _joined(self, audio: Audio, position: int) -> SegmentsJoined:
        """Avisa en vivo y lee el audio como quedó."""
        await self._publish(audio)
        fresh = await self._store.get(audio.id)
        if fresh is None:
            # Lo borraron justo después de unir: ya no hay nada que mostrar.
            raise AudioNotFoundError(_NOT_FOUND)
        return SegmentsJoined(position, fresh)

    async def _why_not_joined(self, user: AuthUser, audio_id: int) -> DomainError:
        """Por qué la base no unió ni separó: el audio cambió o alguien movió renglones."""
        try:
            await self._editable(user, audio_id)
        except DomainError as error:
            return error
        return SegmentsChangedError(_SEGMENTS_CHANGED)

    async def _moved(self, audio: Audio, positions: tuple[int, ...]) -> SpeakersChanged:
        """Avisa en vivo y lee el audio como quedó."""
        await self._publish(audio)
        fresh = await self._store.get(audio.id)
        if fresh is None:
            # Lo borraron justo después de unir: ya no hay nada que mostrar.
            raise AudioNotFoundError(_NOT_FOUND)
        return SpeakersChanged(len(positions), positions, fresh)

    async def _why_not_moved(self, user: AuthUser, audio_id: int) -> DomainError:
        """Por qué la base no unió ni separó: el audio cambió o alguien movió renglones."""
        try:
            await self._editable(user, audio_id)
        except DomainError as error:
            return error
        return SpeakersChangedError(_SPEAKERS_CHANGED)

    async def _editable(self, user: AuthUser, audio_id: int) -> AudioDetail:
        """El audio si la persona lo ve, puede corregirlo y está listo."""
        detail = await self._store.get(audio_id)
        if detail is None:
            raise AudioNotFoundError(_NOT_FOUND)
        if not may_correct(detail.audio, user):
            raise AudioForbiddenError(_NOT_YOURS)
        if is_busy(detail.audio):
            raise AudioBusyError(_BUSY)
        return detail

    async def _why_not_saved(self, user: AuthUser, audio_id: int, position: int) -> DomainError:
        """Por qué la base no escribió: algo cambió entre la lectura y la escritura."""
        try:
            detail = await self._editable(user, audio_id)
            current = _segment_at(detail, position)
        except DomainError as error:
            return error
        return _changed(current)

    async def _publish(self, audio: Audio) -> None:
        # Quien tenga el audio abierto vuelve a pedirlo; el trabajador avisa al analizar.
        await self._changes.publish(
            Change(ChangeKind.AUDIO, audio.id, audio.user_id, str(audio.status))
        )


def _segment_at(detail: AudioDetail, position: int) -> Segment:
    # Los renglones se guardan con position 0, 1, 2… en orden (repositorio).
    if not 0 <= position < len(detail.segments):
        raise SegmentNotFoundError(_NO_SEGMENT, {"position": position})
    return detail.segments[position]


def _changed(current: Segment) -> SegmentChangedError:
    # Lo que dice ahora va en la respuesta (para la pantalla), nunca en el log.
    return SegmentChangedError(
        _CHANGED, {"current_text": current.text, "current_speaker": current.speaker}
    )
