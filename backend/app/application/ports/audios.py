"""Puertos de los audios: dónde se guardan sus datos, su archivo y cómo se mide (F3).

- ``AudioStore``: la base (audios y su transcripción), con la bitácora en la
  misma transacción. La seguridad por filas decide qué ve cada quien.
- ``AudioJobs``: lo que usa el trabajador para tomar audios de la cola y
  dejar el resultado; corre como el sistema (ve todos).
- ``AudioVault``: el archivo cifrado en disco (ADR-0004).
- ``AudioProbe``: lee el archivo para saber si es audio y cuánto dura (la
  duración la mide el servidor, ADR-0005).

No hace: no decide quién puede qué (casos de uso).
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.application.audit import AuditEntry
from app.domain.audios import Audio, AudioDetail, AudioJob, AudioStatus, NewAudio
from app.domain.transcription import Transcript


@dataclass(frozen=True, slots=True)
class AudioFilter:
    """Qué audios pide la lista.

    Attributes:
        statuses: Solo estas etapas (vacío: todas).
        case_id: Solo los de esta carpeta.
        mine: Solo los propios (un superusuario ve los de todos si no).
        text: Parte del nombre del archivo.
        before_id: Cursor: los de id menor a este.
        limit: Cuántos.
    """

    statuses: frozenset[AudioStatus] = frozenset()
    case_id: int | None = None
    mine: bool = False
    text: str = ""
    before_id: int | None = None
    limit: int = 50


@dataclass(frozen=True, slots=True)
class AudioFile:
    """Dónde está el archivo de un audio y cómo se sirve.

    Attributes:
        storage_key: Nombre al azar del archivo cifrado.
        mime_type: Tipo de audio.
        deleted: Si ya se borró por antigüedad.
    """

    storage_key: str
    mime_type: str
    deleted: bool


@dataclass(frozen=True, slots=True)
class ExpiredFile:
    """Un archivo que ya cumplió sus días de guarda."""

    audio_id: int
    storage_key: str


class AudioStore(Protocol):
    """Los audios en la base, a nombre de quien pide (RLS)."""

    async def add(self, new: NewAudio, storage_key: str, audit: AuditEntry) -> Audio:
        """Guarda un audio en cola y su registro de bitácora."""
        ...

    async def reserved_costs(self, user_id: int) -> list[int]:
        """Lo que costarán los audios de la persona que aún no terminan."""
        ...

    async def owns_case(self, user_id: int, case_id: int) -> bool:
        """Si la carpeta existe, es de la persona y sigue sin borrar."""
        ...

    async def find(self, user_id: int, wanted: AudioFilter) -> list[Audio]:
        """Los audios que ve la persona, del más nuevo al más viejo."""
        ...

    async def get(self, audio_id: int) -> AudioDetail | None:
        """Un audio con su transcripción, si la persona lo ve."""
        ...

    async def file_of(self, audio_id: int) -> AudioFile | None:
        """El archivo de un audio, si la persona lo ve."""
        ...

    async def log(self, audio_id: int, audit: AuditEntry) -> None:
        """Deja un registro en la bitácora (escuchar un audio)."""
        ...

    async def update(
        self, audio_id: int, user_id: int, name: str, case_id: int | None, audit: AuditEntry
    ) -> Audio | None:
        """Cambia el nombre o la carpeta de un audio de ``user_id`` (``None`` si no es suyo)."""
        ...

    async def retry(self, audio_id: int, user_id: int, audit: AuditEntry) -> Audio | None:
        """Vuelve a poner en cola un audio de ``user_id`` que falló (``None`` si no)."""
        ...

    async def delete(self, audio_id: int, user_id: int, audit: AuditEntry) -> str | None:
        """Borra un audio de ``user_id`` y su texto; devuelve el archivo a borrar."""
        ...


class AudioJobs(Protocol):
    """La cola de audios, para el trabajador."""

    async def claim(self, now: datetime) -> AudioJob | None:
        """Toma el siguiente audio en cola (sin chocar con otro trabajador)."""
        ...

    async def finish(
        self, audio_id: int, transcript: Transcript, status: AudioStatus = AudioStatus.DONE
    ) -> None:
        """Guarda la transcripción y pasa el audio a ``status`` (listo o a analizar)."""
        ...

    async def fail(self, audio_id: int, message: str) -> None:
        """Marca el audio como fallido, con el motivo en español."""
        ...

    async def postpone(self, audio_id: int, retry_at: datetime, message: str) -> None:
        """Lo regresa a la cola para reintentar a partir de ``retry_at``."""
        ...

    async def release_stale(self, started_before: datetime) -> list[int]:
        """Regresa a la cola los que quedaron a medias (trabajador caído)."""
        ...

    async def expired(self, now: datetime, limit: int) -> list[ExpiredFile]:
        """Archivos que ya pasaron sus días de guarda y siguen en disco."""
        ...

    async def mark_purged(self, audio_id: int, audit: AuditEntry) -> None:
        """Anota que el archivo se borró."""
        ...


class AudioVault(Protocol):
    """Los archivos de audio, cifrados en disco."""

    async def store(self, content: bytes) -> str:
        """Cifra y guarda; devuelve el nombre al azar del archivo."""
        ...

    async def load(self, storage_key: str) -> bytes:
        """Lee y descifra.

        Raises:
            AudioFileGoneError: Si el archivo no está o no se pudo descifrar.
        """
        ...

    async def delete(self, storage_key: str) -> None:
        """Borra el archivo (si ya no estaba, no pasa nada)."""
        ...


class AudioProbe(Protocol):
    """Lee un archivo de audio sin transcribirlo."""

    async def duration_seconds(self, content: bytes) -> float:
        """Lo que dura.

        Raises:
            UnsupportedAudioError: Si no es un audio que se pueda leer.
        """
        ...
