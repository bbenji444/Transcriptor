"""Puertos de los audios: dónde se guardan sus datos, su archivo y cómo se mide (F3).

- ``AudioStore``: la base (audios y su transcripción), con la bitácora en la
  misma transacción. La seguridad por filas decide qué ve cada quien. Desde
  la F7 también corrige y restaura renglones (``SegmentChange``) y une y
  separa letras de hablante (``SpeakerMerge``, ``SpeakerSplit``); desde la F8
  une un renglón con el siguiente y lo separa (ADR-0009).
- ``AudioJobs``: lo que usa el trabajador para tomar audios de la cola y
  dejar el resultado (la transcripción y, desde la F4, su análisis); corre
  como el sistema (ve todos).
- ``AudioVault``: el archivo cifrado en disco (ADR-0004).
- ``AudioProbe``: lee el archivo para saber si es audio y cuánto dura (la
  duración la mide el servidor, ADR-0005).

No hace: no decide quién puede qué (casos de uso).
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.application.audit import AuditEntry
from app.domain.analysis import AudioAnalysis, InterestLabel
from app.domain.audios import AnalysisJob, Audio, AudioDetail, AudioJob, AudioStatus, NewAudio
from app.domain.transcription import Segment, Transcript


@dataclass(frozen=True, slots=True)
class AudioFilter:
    """Qué audios pide la lista.

    Attributes:
        statuses: Solo estas etapas (vacío: todas).
        case_id: Solo los de esta carpeta.
        mine: Solo los propios (un superusuario ve los de todos si no).
        text: Parte del nombre del archivo.
        interest: Solo los de estos niveles de interés (vacío: todos).
        valuation: Solo los de estas valoraciones (F9; vacío: todas).
        before_id: Cursor: los de id menor a este.
        limit: Cuántos.
    """

    statuses: frozenset[AudioStatus] = frozenset()
    case_id: int | None = None
    mine: bool = False
    text: str = ""
    interest: frozenset[InterestLabel] = frozenset()
    valuation: frozenset[InterestLabel] = frozenset()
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


@dataclass(frozen=True, slots=True)
class SegmentChange:
    """Una corrección a mano de un renglón, ya revisada (F7, parte 2).

    Attributes:
        text: El texto nuevo, o ``None`` si no cambia. Cuando cambia se
            borran las palabras dudosas (eran del texto de la máquina).
        speaker: El hablante nuevo, o ``None`` si no cambia.
        base_text: El texto que la persona tenía en pantalla al corregir.
        base_speaker: El hablante que tenía en pantalla. Si el texto o el
            hablante de la base ya son otros, no se escribe (choque
            optimista): así un cambio de hablante tampoco pisa otro.
        editor_id: Quién corrige.
    """

    text: str | None
    speaker: str | None
    base_text: str
    base_speaker: str
    editor_id: int


@dataclass(frozen=True, slots=True)
class SpeakerMerge:
    """«Unir letras», ya revisado (F7, parte 2; ADR-0008).

    Attributes:
        positions: Los renglones que tenía ``source`` al revisarlo: son
            todos los suyos. Si en la base ya no son exactamente esos (otra
            persona movió uno en medio), no se escribe nada.
        source: La letra que se une (se queda sin renglones).
        target: La letra que se queda; tiene que seguir teniendo renglones.
        editor_id: Quién une.
    """

    positions: tuple[int, ...]
    source: str
    target: str
    editor_id: int


@dataclass(frozen=True, slots=True)
class SpeakerSplit:
    """«Separar» una letra unida, ya revisado (F7, parte 2; ADR-0008).

    Attributes:
        positions: Los renglones que la máquina le puso a ``letter`` y hoy
            están en otra letra; si en la base ya no son esos, no se escribe.
        letter: La letra que regresa.
        editor_id: Quién separa.
    """

    positions: tuple[int, ...]
    letter: str
    editor_id: int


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

    async def request_analysis(self, audio_id: int, audit: AuditEntry) -> bool:
        """Pide volver a analizar un audio ya transcrito (``False`` si no se pudo)."""
        ...

    async def request_analysis_all(self, owner_id: int | None, audit: AuditEntry) -> int:
        """Pide volver a analizar los audios transcritos de ``owner_id`` (``None``: todos).

        Returns:
            Cuántos quedaron pedidos.
        """
        ...

    async def request_redo(self, audio_id: int, charge: bool, audit: AuditEntry) -> Audio | None:
        """Pide volver a transcribir un audio listo y con su archivo (F7).

        Lo regresa a la cola con su texto de antes, que se queda hasta que el
        nuevo esté listo.

        Args:
            audio_id: El audio.
            charge: Si se cobra al terminar (``False``: un superusuario en uno ajeno).
            audit: El registro de la bitácora.

        Returns:
            El audio en cola, o ``None`` si no estaba listo, ya no tiene archivo
            o la persona no puede cambiarlo.
        """
        ...

    async def edit_segment(
        self, audio_id: int, position: int, change: SegmentChange, audit: AuditEntry
    ) -> Segment | None:
        """Corrige un renglón y pide volver a analizar el audio, en una transacción (F7).

        La primera corrección copia el texto y el hablante de la máquina a su
        original; las siguientes no lo tocan. Recuenta los hablantes del audio.

        Args:
            audio_id: El audio.
            position: El renglón (desde 0, el mismo número de los hallazgos).
            change: Lo que queda y el texto que se tenía en pantalla.
            audit: El registro de la bitácora (sin el texto).

        Returns:
            El renglón corregido, o ``None`` si no se escribió nada: el audio
            ya no está listo, la persona no puede cambiarlo, el renglón no
            existe o su texto ya no es ``change.base_text``.
        """
        ...

    async def restore_segment(
        self, audio_id: int, position: int, audit: AuditEntry
    ) -> Segment | None:
        """Regresa un renglón corregido a lo de la máquina y pide volver a analizar (F7).

        Args:
            audio_id: El audio.
            position: El renglón.
            audit: El registro de la bitácora.

        Returns:
            El renglón restaurado, o ``None`` si no se escribió nada (el audio
            ya no está listo, no se puede cambiar o el renglón no estaba
            corregido).
        """
        ...

    async def merge_speakers(self, audio_id: int, merge: SpeakerMerge, audit: AuditEntry) -> bool:
        """Pasa todos los renglones de una letra a otra, todo o nada (F7, parte 2).

        Cada renglón queda como una corrección a mano de su hablante
        (``reassign`` del dominio): el original de la máquina se guarda la
        primera vez, el texto y sus dudas no cambian, y uno que queda igual
        que lo de la máquina deja de contar como corregido. Pide volver a
        analizar, recuenta los hablantes y anota en la bitácora en la misma
        transacción.

        Args:
            audio_id: El audio.
            merge: Los renglones, las dos letras y quién.
            audit: El registro de la bitácora (sin el texto).

        Returns:
            ``False`` si no se escribió nada: el audio ya no está listo, la
            persona no puede cambiarlo, ``target`` ya no tiene renglones o los
            de ``source`` ya no son ``merge.positions``.
        """
        ...

    async def split_speaker(self, audio_id: int, split: SpeakerSplit, audit: AuditEntry) -> bool:
        """Regresa a su letra los renglones que la máquina le puso, todo o nada (F7, parte 2).

        Solo cambia el hablante: una corrección del texto se queda (y el
        renglón sigue corregido); uno que queda igual que lo de la máquina
        deja de contar como corregido. Pide volver a analizar, recuenta los
        hablantes y anota en la bitácora en la misma transacción.

        Args:
            audio_id: El audio.
            split: Los renglones, la letra y quién.
            audit: El registro de la bitácora.

        Returns:
            ``False`` si no se escribió nada (como ``merge_speakers``).
        """
        ...

    async def join_segments(
        self, audio_id: int, position: int, expected: tuple[Segment, Segment], audit: AuditEntry
    ) -> bool:
        """Une un renglón con el siguiente, todo o nada (F8, ADR-0009).

        En una transacción: el renglón ``position`` queda con el texto de los
        dos (``join_segments`` del dominio) y guarda cómo estaban; el
        siguiente se quita; los de abajo suben un lugar; los hallazgos y las
        citas del análisis se reacomodan; pide volver a analizar, recuenta
        los hablantes y anota en la bitácora.

        Args:
            audio_id: El audio.
            position: El renglón que se queda (desde 0).
            expected: Los dos renglones como los leyó el caso de uso; si en la
                base ya no dicen eso (texto, hablante o uniones), no se une.
            audit: El registro de la bitácora.

        Returns:
            ``False`` si no se escribió nada: el audio ya no está listo, la
            persona no puede cambiarlo o los renglones cambiaron.
        """
        ...

    async def unjoin_segment(
        self, audio_id: int, position: int, expected: Segment, audit: AuditEntry
    ) -> bool:
        """Deshace la última unión de un renglón, todo o nada (F8, ADR-0009).

        En una transacción: los dos renglones regresan como estaban antes de
        unirlos (``unjoin_segment`` del dominio), los de abajo bajan un lugar
        y lo demás se reacomoda como en ``join_segments``.

        Args:
            audio_id: El audio.
            position: El renglón unido (desde 0).
            expected: El renglón como lo leyó el caso de uso.
            audit: El registro de la bitácora.

        Returns:
            ``False`` si no se escribió nada (como ``join_segments``).
        """
        ...

    async def name_speaker(self, audio_id: int, letter: str, name: str, audit: AuditEntry) -> bool:
        """Le pone (o le quita, con ``name`` vacío) el nombre a una letra (16/12/2026).

        No cambia renglones ni pide volver a analizar: el nombre solo se
        muestra junto a la letra. Anota en la bitácora en la misma transacción.

        Args:
            audio_id: El audio.
            letter: La letra («A»).
            name: El nombre ya limpio; vacío lo quita.
            audit: El registro de la bitácora (sin el nombre).

        Returns:
            ``False`` si no se escribió: el audio ya no está listo, espera
            volver a transcribirse o la persona no puede cambiarlo.
        """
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

    async def advance(self, audio_id: int, status: AudioStatus) -> None:
        """Anota la etapa siguiente mientras el motor trabaja (F7).

        Por ahora solo pasa de transcribiendo a «separando hablantes»; desde
        otra etapa no cambia nada.
        """
        ...

    async def fail(self, audio_id: int, message: str) -> AudioStatus:
        """Marca el audio como fallido, con el motivo en español.

        Returns:
            En qué quedó: ``FAILED``, o ``DONE`` si era volver a transcribir
            (se queda con su texto de antes, F7).
        """
        ...

    async def save_analysis(self, audio_id: int, analysis: AudioAnalysis) -> bool:
        """Guarda el análisis (reemplaza el de antes) y deja el audio listo.

        Un «volver a analizar» que se pidió otra vez mientras el trabajador
        analizaba (por ejemplo, alguien corrigió un renglón, F7) hace viejo
        este análisis: no se guarda y el pendiente lo rehace con el texto
        de ahora.

        Returns:
            ``True`` si se guardó; ``False`` si se descartó por viejo.
        """
        ...

    async def skip_analysis(self, audio_id: int) -> None:
        """Deja el audio listo sin análisis (el análisis falló; se puede volver a pedir)."""
        ...

    async def claim_analysis(self) -> AnalysisJob | None:
        """Toma el siguiente audio que alguien pidió volver a analizar."""
        ...

    async def segments_of(self, audio_id: int) -> tuple[Segment, ...]:
        """La transcripción guardada de un audio."""
        ...

    async def postpone(self, audio_id: int, retry_at: datetime, message: str) -> None:
        """Lo regresa a la cola para reintentar a partir de ``retry_at``."""
        ...

    async def release_stale(self, started_before: datetime) -> list[int]:
        """Recupera los que quedaron a medias (trabajador caído).

        Los que se transcribían o separaban hablantes regresan a la cola (un
        «volver a transcribir» sigue pendiente); los que ya estaban
        transcritos y cobrados solo se vuelven a analizar.
        """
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

    async def playable(self, content: bytes, mime_type: str) -> tuple[bytes, str]:
        """El audio en un formato que toca el navegador (16/12/2026).

        Un WAV de telefonía (GSM), AMR o 3GP no se toca en el navegador:
        se convierte; lo demás va tal cual. Si no se puede convertir, va
        tal cual.

        Returns:
            Los bytes y su tipo.
        """
        ...
