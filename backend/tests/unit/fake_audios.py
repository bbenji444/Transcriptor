"""Audios, archivos y carpetas en memoria para las pruebas de los casos de uso (F3, F4, F7).

``FakeAudios`` hace de ``AudioStore`` y de ``AudioJobs`` a la vez y aplica
a mano lo que en la base hace la seguridad por filas: cada quien ve lo suyo,
lo de carpetas compartidas con él y el superusuario, todo (``viewer``).
"""

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime

from app.application.audit import AuditEntry
from app.application.ports.audios import (
    AudioFile,
    AudioFilter,
    ExpiredFile,
    SegmentChange,
    SpeakerMerge,
    SpeakerSplit,
)
from app.domain.analysis import AudioAnalysis
from app.domain.audios import (
    ACTIVE_STATUSES,
    AUDIO_FILE_UNREADABLE,
    AnalysisJob,
    Audio,
    AudioDetail,
    AudioFileGoneError,
    AudioJob,
    AudioStatus,
    NewAudio,
    UnsupportedAudioError,
)
from app.domain.cases import Case, CaseDraft, CaseStatus, Person
from app.domain.corrections import lines_of, reassign, split_lines
from app.domain.joining import (
    JOINER,
    findings_after_join,
    findings_after_unjoin,
    insight_after_join,
    insight_after_unjoin,
    join_segments,
    unjoin_segment,
)
from app.domain.transcription import ManualEdit, Segment, Transcript

WHEN = datetime(2026, 12, 9, 18, 0, tzinfo=UTC)
# Lo técnico de un archivo que no se descifra: solo para el log.
UNREADABLE_DETAIL = "No se pudo descifrar (¿cambió AUDIO_KEY?)."


class FakeAudios:
    """``AudioStore`` y ``AudioJobs`` en memoria.

    Args:
        superusers: Ids de los superusuarios (ven todo).
        shared: Carpeta → personas con quienes se comparte.
        cases: Carpeta → dueña.
    """

    def __init__(
        self,
        superusers: Sequence[int] = (),
        shared: dict[int, set[int]] | None = None,
        cases: dict[int, int] | None = None,
    ) -> None:
        self.audios: dict[int, Audio] = {}
        self.keys: dict[int, str] = {}
        self.segments: dict[int, tuple[Segment, ...]] = {}
        self.audits: list[tuple[int, AuditEntry]] = []
        self.superusers = set(superusers)
        self.shared = shared or {}
        self.cases = cases or {}
        self.viewer = 0
        self.fail_add = False
        self.retry_at: dict[int, datetime] = {}
        self.analyses: dict[int, AudioAnalysis] = {}
        self.fail_save_analysis = False
        # Volver a transcribir pendiente (F7): audio → si se cobra.
        self.redo: dict[int, bool] = {}
        self.fail_advance = False
        # Lo que pasa justo antes de escribir una corrección (F7): otra persona
        # que cambia el renglón o el audio entre la lectura y la escritura.
        self.before_write: Callable[[], None] | None = None

    # --- AudioStore ------------------------------------------------------------------

    def _sees(self, audio: Audio) -> bool:
        return (
            self.viewer in self.superusers
            or audio.user_id == self.viewer
            or (audio.case_id is not None and self.viewer in self.shared.get(audio.case_id, set()))
        )

    async def add(self, new: NewAudio, storage_key: str, audit: AuditEntry) -> Audio:
        if self.fail_add:
            msg = "la base no respondió"
            raise RuntimeError(msg)
        audio_id = len(self.audios) + 1
        audio = Audio(
            id=audio_id,
            user_id=new.user_id,
            owner_name=f"Persona {new.user_id}",
            case_id=new.case_id,
            name=new.name,
            mime_type=new.mime_type,
            size_bytes=new.size_bytes,
            duration_seconds=new.duration_seconds,
            status=AudioStatus.QUEUED,
            cost=new.cost,
            engine="",
            language="",
            speakers=0,
            error="",
            attempts=0,
            created_at=WHEN,
            finished_at=None,
            purge_at=new.purge_at,
            file_deleted_at=None,
        )
        self.audios[audio_id] = audio
        self.keys[audio_id] = storage_key
        self.audits.append((audio_id, audit))
        return audio

    async def reserved_costs(self, user_id: int) -> list[int]:
        return [
            a.cost
            for a in self.audios.values()
            if a.user_id == user_id and a.status in ACTIVE_STATUSES and self.redo.get(a.id, True)
        ]

    async def owns_case(self, user_id: int, case_id: int) -> bool:
        return self.cases.get(case_id) == user_id

    async def find(self, user_id: int, wanted: AudioFilter) -> list[Audio]:
        found = [
            a
            for a in sorted(self.audios.values(), key=lambda a: -a.id)
            if self._sees(a)
            and (not wanted.statuses or a.status in wanted.statuses)
            and (wanted.case_id is None or a.case_id == wanted.case_id)
            and (not wanted.mine or a.user_id == user_id)
            and wanted.text.casefold() in a.name.casefold()
            and (not wanted.interest or a.interest_label in wanted.interest)
            and (wanted.before_id is None or a.id < wanted.before_id)
        ]
        return found[: wanted.limit]

    async def get(self, audio_id: int) -> AudioDetail | None:
        audio = self.audios.get(audio_id)
        if audio is None or not self._sees(audio):
            return None
        return AudioDetail(audio, self.segments.get(audio_id, ()), self.analyses.get(audio_id))

    async def file_of(self, audio_id: int) -> AudioFile | None:
        detail = await self.get(audio_id)
        if detail is None:
            return None
        audio = detail.audio
        return AudioFile(self.keys[audio_id], audio.mime_type, audio.file_deleted_at is not None)

    async def log(self, audio_id: int, audit: AuditEntry) -> None:
        self.audits.append((audio_id, audit))

    async def update(
        self, audio_id: int, user_id: int, name: str, case_id: int | None, audit: AuditEntry
    ) -> Audio | None:
        audio = self.audios.get(audio_id)
        if audio is None or audio.user_id != user_id:
            return None
        self.audios[audio_id] = replace(audio, name=name, case_id=case_id)
        self.audits.append((audio_id, audit))
        return self.audios[audio_id]

    async def retry(self, audio_id: int, user_id: int, audit: AuditEntry) -> Audio | None:
        audio = self.audios.get(audio_id)
        if audio is None or audio.user_id != user_id or audio.status != AudioStatus.FAILED:
            return None
        self.audios[audio_id] = replace(audio, status=AudioStatus.QUEUED, error="", attempts=0)
        self.audits.append((audio_id, audit))
        return self.audios[audio_id]

    async def delete(self, audio_id: int, user_id: int, audit: AuditEntry) -> str | None:
        audio = self.audios.get(audio_id)
        if audio is None or audio.user_id != user_id:
            return None
        del self.audios[audio_id]
        self.audits.append((audio_id, audit))
        return self.keys.pop(audio_id)

    async def request_analysis(self, audio_id: int, audit: AuditEntry) -> bool:
        audio = self.audios.get(audio_id)
        writable = audio is not None and (
            audio.user_id == self.viewer or self.viewer in self.superusers
        )
        if audio is None or not writable or audio.status != AudioStatus.DONE:
            return False
        self.audios[audio_id] = replace(audio, analysis_requested=True)
        self.audits.append((audio_id, audit))
        return True

    async def request_analysis_all(self, owner_id: int | None, audit: AuditEntry) -> int:
        chosen = [
            a.id
            for a in self.audios.values()
            if a.status == AudioStatus.DONE and owner_id in {None, a.user_id}
        ]
        for audio_id in chosen:
            self.audios[audio_id] = replace(self.audios[audio_id], analysis_requested=True)
        self.audits.append((0, audit))
        return len(chosen)

    async def request_redo(self, audio_id: int, charge: bool, audit: AuditEntry) -> Audio | None:
        audio = self.audios.get(audio_id)
        writable = audio is not None and (
            audio.user_id == self.viewer or self.viewer in self.superusers
        )
        if (
            audio is None
            or not writable
            or audio.status != AudioStatus.DONE
            or audio.file_deleted_at is not None
        ):
            return None
        self.redo[audio_id] = charge
        self.retry_at.pop(audio_id, None)
        self.audios[audio_id] = replace(
            audio,
            status=AudioStatus.QUEUED,
            error="",
            attempts=0,
            analysis_requested=False,
            redo_pending=True,
        )
        self.audits.append((audio_id, audit))
        return self.audios[audio_id]

    def _writable(self, audio_id: int) -> tuple[Segment, ...] | None:
        """Los renglones si la base dejaría cambiarlos (dueña o superusuario, audio listo)."""
        if self.before_write is not None:
            self.before_write()
        audio = self.audios.get(audio_id)
        if (
            audio is None
            or not (audio.user_id == self.viewer or self.viewer in self.superusers)
            or audio.status != AudioStatus.DONE
            or audio.redo_pending
        ):
            return None
        return self.segments.get(audio_id, ())

    def _writable_segment(self, audio_id: int, position: int) -> Segment | None:
        """El renglón si la base dejaría cambiarlo."""
        segments = self._writable(audio_id)
        if segments is None:
            return None
        return segments[position] if 0 <= position < len(segments) else None

    def _put_segments(self, audio_id: int, changed: dict[int, Segment]) -> None:
        segments = [
            changed.get(index, segment) for index, segment in enumerate(self.segments[audio_id])
        ]
        self.segments[audio_id] = tuple(segments)
        self.audios[audio_id] = replace(
            self.audios[audio_id],
            analysis_requested=True,
            speakers=len({s.speaker for s in segments}),
        )

    def _put_segment(self, audio_id: int, position: int, segment: Segment) -> None:
        self._put_segments(audio_id, {position: segment})

    def _reassign_all(
        self, audio_id: int, positions: Sequence[int], speaker: str, editor_id: int
    ) -> None:
        segments = self.segments[audio_id]
        name = f"Persona {editor_id}"
        self._put_segments(
            audio_id, {p: reassign(segments[p], speaker, editor_id, name, WHEN) for p in positions}
        )

    async def merge_speakers(self, audio_id: int, merge: SpeakerMerge, audit: AuditEntry) -> bool:
        segments = self._writable(audio_id)
        if segments is None or not any(s.speaker == merge.target for s in segments):
            return False
        if lines_of(segments, merge.source) != merge.positions:
            return False
        self._reassign_all(audio_id, merge.positions, merge.target, merge.editor_id)
        self.audits.append((audio_id, audit))
        return True

    async def split_speaker(self, audio_id: int, split: SpeakerSplit, audit: AuditEntry) -> bool:
        segments = self._writable(audio_id)
        if segments is None or split_lines(segments, split.letter) != split.positions:
            return False
        self._reassign_all(audio_id, split.positions, split.letter, split.editor_id)
        self.audits.append((audio_id, audit))
        return True

    def _replace_segments(self, audio_id: int, segments: Sequence[Segment]) -> None:
        self.segments[audio_id] = tuple(segments)
        self.audios[audio_id] = replace(
            self.audios[audio_id],
            analysis_requested=True,
            speakers=len({s.speaker for s in segments}),
        )

    async def join_segments(
        self, audio_id: int, position: int, expected: tuple[Segment, Segment], audit: AuditEntry
    ) -> bool:
        segments = self._writable(audio_id)
        if segments is None or tuple(segments[position : position + 2]) != expected:
            return False
        head, absorbed = expected
        joined = join_segments(head, absorbed, WHEN)
        self._replace_segments(audio_id, [*segments[:position], joined, *segments[position + 2 :]])
        analysis = self.analyses.get(audio_id)
        if analysis is not None:
            offset = len(head.text) + len(JOINER)
            self.analyses[audio_id] = replace(
                analysis,
                findings=findings_after_join(analysis.findings, position, offset),
                insight=insight_after_join(analysis.insight, position)
                if analysis.insight
                else None,
            )
        self.audits.append((audio_id, audit))
        return True

    async def unjoin_segment(
        self, audio_id: int, position: int, expected: Segment, audit: AuditEntry
    ) -> bool:
        segments = self._writable(audio_id)
        if segments is None or position >= len(segments) or segments[position] != expected:
            return False
        head, absorbed = unjoin_segment(expected, WHEN)
        self._replace_segments(
            audio_id, [*segments[:position], head, absorbed, *segments[position + 1 :]]
        )
        analysis = self.analyses.get(audio_id)
        if analysis is not None:
            self.analyses[audio_id] = replace(
                analysis,
                findings=findings_after_unjoin(analysis.findings, position),
                insight=insight_after_unjoin(analysis.insight, position)
                if analysis.insight
                else None,
            )
        self.audits.append((audio_id, audit))
        return True

    async def name_speaker(self, audio_id: int, letter: str, name: str, audit: AuditEntry) -> bool:
        if self._writable(audio_id) is None:
            return False
        audio = self.audios[audio_id]
        names = {k: v for k, v in audio.speaker_names.items() if k != letter}
        if name:
            names[letter] = name
        self.audios[audio_id] = replace(audio, speaker_names=names)
        self.audits.append((audio_id, audit))
        return True

    async def edit_segment(
        self, audio_id: int, position: int, change: SegmentChange, audit: AuditEntry
    ) -> Segment | None:
        old = self._writable_segment(audio_id, position)
        if old is None or (old.text, old.speaker) != (change.base_text, change.base_speaker):
            return None
        first = old.edit or ManualEdit(0, "", WHEN, old.text, old.speaker)
        edited = replace(
            old,
            text=old.text if change.text is None else change.text,
            speaker=old.speaker if change.speaker is None else change.speaker,
            doubts=old.doubts if change.text is None else (),
            changed_at=WHEN,
            edit=ManualEdit(
                change.editor_id,
                f"Persona {change.editor_id}",
                WHEN,
                first.original_text,
                first.original_speaker,
            ),
        )
        self._put_segment(audio_id, position, edited)
        self.audits.append((audio_id, audit))
        return edited

    async def restore_segment(
        self, audio_id: int, position: int, audit: AuditEntry
    ) -> Segment | None:
        old = self._writable_segment(audio_id, position)
        if old is None or old.edit is None:
            return None
        same_text = old.edit.original_text == old.text
        restored = replace(
            old,
            text=old.edit.original_text,
            speaker=old.edit.original_speaker,
            doubts=old.doubts if same_text else (),
            edit=None,
            changed_at=WHEN,
        )
        self._put_segment(audio_id, position, restored)
        self.audits.append((audio_id, audit))
        return restored

    # --- AudioJobs -------------------------------------------------------------------

    async def claim(self, now: datetime) -> AudioJob | None:
        for audio in sorted(self.audios.values(), key=lambda a: a.id):
            waiting = self.retry_at.get(audio.id)
            if audio.status == AudioStatus.QUEUED and (waiting is None or waiting <= now):
                claimed = replace(
                    audio, status=AudioStatus.TRANSCRIBING, attempts=audio.attempts + 1
                )
                self.audios[audio.id] = claimed
                return AudioJob(
                    id=audio.id,
                    user_id=audio.user_id,
                    is_superuser=audio.user_id in self.superusers,
                    mime_type=audio.mime_type,
                    storage_key=self.keys[audio.id],
                    cost=audio.cost,
                    attempts=claimed.attempts,
                    redo=audio.id in self.redo,
                    chargeable=self.redo.get(audio.id, True),
                )
        return None

    async def advance(self, audio_id: int, status: AudioStatus) -> None:
        if self.fail_advance:
            msg = "la base no respondió"
            raise RuntimeError(msg)
        audio = self.audios[audio_id]
        if audio.status == AudioStatus.TRANSCRIBING:
            self.audios[audio_id] = replace(audio, status=status)

    async def finish(
        self, audio_id: int, transcript: Transcript, status: AudioStatus = AudioStatus.DONE
    ) -> None:
        self.segments[audio_id] = transcript.segments
        # El análisis viejo apuntaba a los renglones de antes.
        self.analyses.pop(audio_id, None)
        self.redo.pop(audio_id, None)
        self.audios[audio_id] = replace(
            self.audios[audio_id],
            status=status,
            engine=transcript.engine,
            language=transcript.language,
            speakers=len(transcript.speakers),
            error="",
            finished_at=WHEN,
            redo_pending=False,
            interest_level=None,
            interest_label=None,
            topics=(),
            finding_count=0,
            subject="",
            category=None,
            ai_level=None,
        )

    async def fail(self, audio_id: int, message: str) -> AudioStatus:
        audio = self.audios[audio_id]
        if self.redo.pop(audio_id, None) is not None:
            # Volver a transcribir que falla: listo, con el texto de antes.
            self.audios[audio_id] = replace(
                audio, status=AudioStatus.DONE, error=message, redo_pending=False
            )
            return AudioStatus.DONE
        self.audios[audio_id] = replace(
            audio, status=AudioStatus.FAILED, error=message, finished_at=WHEN
        )
        return AudioStatus.FAILED

    async def postpone(self, audio_id: int, retry_at: datetime, message: str) -> None:
        self.audios[audio_id] = replace(
            self.audios[audio_id], status=AudioStatus.QUEUED, error=message
        )
        self.retry_at[audio_id] = retry_at

    async def save_analysis(self, audio_id: int, analysis: AudioAnalysis) -> bool:
        if self.fail_save_analysis:
            msg = "la base no respondió"
            raise RuntimeError(msg)
        audio = self.audios[audio_id]
        if audio.status == AudioStatus.DONE and audio.analysis_requested:
            # Lo volvieron a pedir a medias: este análisis ya es viejo.
            return False
        self.analyses[audio_id] = analysis
        self.audios[audio_id] = replace(
            audio,
            status=AudioStatus.DONE if audio.status == AudioStatus.ANALYZING else audio.status,
            interest_level=analysis.level,
            interest_label=analysis.label,
            topics=analysis.topics,
            finding_count=len(analysis.findings),
            subject=analysis.insight.subject.title if analysis.insight else "",
            category=str(analysis.insight.category) if analysis.insight else None,
            ai_level=str(analysis.insight.ai_level) if analysis.insight else None,
        )
        return True

    async def skip_analysis(self, audio_id: int) -> None:
        audio = self.audios[audio_id]
        if audio.status == AudioStatus.ANALYZING:
            self.audios[audio_id] = replace(audio, status=AudioStatus.DONE)

    async def claim_analysis(self) -> AnalysisJob | None:
        for audio in sorted(self.audios.values(), key=lambda a: a.id):
            if audio.analysis_requested and audio.status == AudioStatus.DONE:
                self.audios[audio.id] = replace(audio, analysis_requested=False)
                return AnalysisJob(audio.id, audio.user_id, audio.language)
        return None

    async def segments_of(self, audio_id: int) -> tuple[Segment, ...]:
        return self.segments.get(audio_id, ())

    async def release_stale(self, started_before: datetime) -> list[int]:
        del started_before
        stale = [
            a.id
            for a in self.audios.values()
            if a.status in {AudioStatus.TRANSCRIBING, AudioStatus.DIARIZING, AudioStatus.ANALYZING}
        ]
        for audio_id in stale:
            audio = self.audios[audio_id]
            if audio.status == AudioStatus.ANALYZING:
                # Ya transcrito y cobrado: solo se vuelve a analizar.
                self.audios[audio_id] = replace(
                    audio, status=AudioStatus.DONE, analysis_requested=True
                )
            else:
                self.audios[audio_id] = replace(audio, status=AudioStatus.QUEUED)
        return stale

    async def expired(self, now: datetime, limit: int) -> list[ExpiredFile]:
        return [
            ExpiredFile(a.id, self.keys[a.id])
            for a in self.audios.values()
            if a.file_deleted_at is None and a.purge_at <= now
        ][:limit]

    async def mark_purged(self, audio_id: int, audit: AuditEntry) -> None:
        self.audios[audio_id] = replace(self.audios[audio_id], file_deleted_at=WHEN)
        self.audits.append((audio_id, audit))


class FakeVault:
    """``AudioVault`` en memoria."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.deleted: list[str] = []
        # Los que ya no se descifran (cambió AUDIO_KEY o se alteraron).
        self.unreadable: set[str] = set()

    async def store(self, content: bytes) -> str:
        key = f"{len(self.files) + len(self.deleted) + 1:032x}"
        self.files[key] = content
        return key

    async def load(self, storage_key: str) -> bytes:
        if storage_key not in self.files:
            msg = "El archivo del audio ya no está."
            raise AudioFileGoneError(msg)
        if storage_key in self.unreadable:
            raise AudioFileGoneError(AUDIO_FILE_UNREADABLE, detail=UNREADABLE_DETAIL)
        return self.files[storage_key]

    async def delete(self, storage_key: str) -> None:
        self.files.pop(storage_key, None)
        self.deleted.append(storage_key)


class FakeProbe:
    """``AudioProbe`` que contesta la duración fija (o falla con «roto»)."""

    def __init__(self, seconds: float = 61.0) -> None:
        self.seconds = seconds

    async def duration_seconds(self, content: bytes) -> float:
        if content == b"roto":
            msg = "Ese archivo no se pudo leer como audio."
            raise UnsupportedAudioError(msg)
        return self.seconds

    async def playable(self, content: bytes, mime_type: str) -> tuple[bytes, str]:
        # «gsm» hace de un WAV que el navegador no toca.
        if content == b"gsm":
            return b"mp3", "audio/mpeg"
        return content, mime_type


class FakeCases:
    """``CaseStore`` en memoria, con la misma regla de quién ve qué."""

    def __init__(self, people: Sequence[Person] = (), superusers: Sequence[int] = ()) -> None:
        self.cases: dict[int, Case] = {}
        self.deleted: set[int] = set()
        self.audits: list[tuple[int, AuditEntry]] = []
        self.people_list = list(people)
        self.superusers = set(superusers)
        self.viewer = 0

    def _sees(self, case: Case) -> bool:
        return (
            self.viewer in self.superusers
            or case.user_id == self.viewer
            or any(p.id == self.viewer for p in case.shared_with)
        )

    async def find(self, user_id: int, mine: bool) -> list[Case]:
        return [
            c
            for c in sorted(self.cases.values(), key=lambda c: -c.id)
            if c.id not in self.deleted and self._sees(c) and (not mine or c.user_id == user_id)
        ]

    async def get(self, case_id: int) -> Case | None:
        case = self.cases.get(case_id)
        if case is None or case_id in self.deleted or not self._sees(case):
            return None
        return case

    async def add(self, user_id: int, draft: CaseDraft, audit: AuditEntry) -> Case:
        case_id = len(self.cases) + 1
        self.cases[case_id] = Case(
            id=case_id,
            user_id=user_id,
            owner_name=f"Persona {user_id}",
            name=draft.name,
            notes=draft.notes,
            status=draft.status,
            audio_count=0,
            shared_with=(),
            created_at=WHEN,
            updated_at=WHEN,
        )
        self.audits.append((case_id, audit))
        return self.cases[case_id]

    async def update(
        self, case_id: int, user_id: int, draft: CaseDraft, audit: AuditEntry
    ) -> Case | None:
        case = self.cases.get(case_id)
        if case is None or case.user_id != user_id or case_id in self.deleted:
            return None
        self.cases[case_id] = replace(
            case, name=draft.name, notes=draft.notes, status=CaseStatus(draft.status)
        )
        self.audits.append((case_id, audit))
        return self.cases[case_id]

    async def delete(self, case_id: int, user_id: int, audit: AuditEntry) -> bool:
        case = self.cases.get(case_id)
        if case is None or case.user_id != user_id or case_id in self.deleted:
            return False
        self.deleted.add(case_id)
        self.audits.append((case_id, audit))
        return True

    async def set_shares(
        self, case_id: int, user_id: int, share_with: Sequence[int], audit: AuditEntry
    ) -> Case | None:
        case = self.cases.get(case_id)
        if case is None or case.user_id != user_id:
            return None
        names = {p.id: p for p in self.people_list}
        self.cases[case_id] = replace(case, shared_with=tuple(names[uid] for uid in share_with))
        self.audits.append((case_id, audit))
        return self.cases[case_id]

    async def people(self) -> list[Person]:
        return list(self.people_list)

    async def active_ids(self, user_ids: Sequence[int]) -> set[int]:
        return {p.id for p in self.people_list} & set(user_ids)
