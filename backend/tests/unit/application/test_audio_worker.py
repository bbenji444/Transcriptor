"""El trabajador (F3, F4): transcribe, cobra, analiza, reintenta, falla sin cobrar y purga."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta
from typing import Literal

import pytest

from app.adapters.analysis.extractive import ExtractiveSummarizer
from app.application.audit import Actor, AuditEntry
from app.application.ports.dictionary import KeywordSource
from app.application.ports.transcriber import AudioInput, StageCallback
from app.application.use_cases.analysis import AnalyzeTranscript
from app.application.use_cases.audio_worker import (
    ACTION_PURGED,
    TranscribeAudios,
    neutral_filename,
)
from app.application.use_cases.credits import ManageCredits
from app.domain.analysis import InterestLabel
from app.domain.audios import MAX_ATTEMPTS, AudioStatus, NewAudio
from app.domain.dictionary import Keyword
from app.domain.transcription import (
    Segment,
    TranscriberUnavailableError,
    Transcript,
    TranscriptionFailedError,
)
from tests.unit.fake_audios import WHEN, FakeAudios, FakeVault
from tests.unit.fake_changes import FakeChanges
from tests.unit.fake_credits import FakeCredits
from tests.unit.fake_dictionary import FakeDictionary

pytestmark = pytest.mark.anyio

ANA = 2
JEFA = 1
TRANSCRIPT = Transcript(
    segments=(Segment("A", 0, 1.5, "¿Ya llegó el pollo?"), Segment("B", 1.6, 3, "Ya.")),
    language="es",
    duration_seconds=3,
    engine="fixture",
)


class FakeTranscriber:
    name = "fixture"

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.seen: list[AudioInput] = []
        self.hints: list[tuple[str, ...]] = []

    async def transcribe(
        self,
        audio: AudioInput,
        hints: Sequence[str] = (),
        *,
        on_diarizing: StageCallback | None = None,
    ) -> Transcript:
        del on_diarizing
        self.seen.append(audio)
        self.hints.append(tuple(hints))
        if self.error:
            raise self.error
        return TRANSCRIPT


class BrokenKeywords(FakeDictionary):
    async def keywords_for(self, owner_id: int) -> list[Keyword]:
        msg = "la base no respondió"
        raise RuntimeError(msg)


class World:
    def __init__(
        self,
        error: Exception | None = None,
        *,
        keywords: KeywordSource | Literal["same"] | None = "same",
        use_hints: bool = True,
    ) -> None:
        self.jobs = FakeAudios(superusers=[JEFA])
        self.vault = FakeVault()
        self.credits = FakeCredits(balances={ANA: 10})
        self.changes = FakeChanges()
        self.transcriber = FakeTranscriber(error)
        self.dictionary = FakeDictionary({ANA: "Ana"}, superusers=[JEFA])
        self.narco = self.dictionary.seed_topic("Narcotráfico", "violet")
        self.dictionary.seed_keyword(self.narco, "el pollo", "Cocaína")
        self.now = WHEN
        self.worker = TranscribeAudios(
            jobs=self.jobs,
            vault=self.vault,
            transcriber=self.transcriber,
            credit_gate=ManageCredits(self.credits),
            analyzer=AnalyzeTranscript(
                self.dictionary, ExtractiveSummarizer(), ExtractiveSummarizer()
            ),
            changes=self.changes,
            clock=lambda: self.now,
            keywords=self.dictionary if keywords == "same" else keywords,
            use_hints=use_hints,
        )

    async def queue(self, user_id: int = ANA, cost: int = 2, name: str = "secreto.mp3") -> int:
        key = await self.vault.store(b"audio")
        audio = await self.jobs.add(
            NewAudio(
                user_id=user_id,
                case_id=None,
                name=name,
                mime_type="audio/mpeg",
                size_bytes=5,
                duration_seconds=61,
                sha256="0" * 64,
                cost=cost,
                purge_at=WHEN + timedelta(days=90),
            ),
            key,
            AuditEntry(Actor("ana"), "audio.uploaded", {}),
        )
        return audio.id

    def stages(self) -> list[str]:
        return [change.stage for change in self.changes.published]


async def test_con_la_cola_vacia_no_hace_nada() -> None:
    assert await World().worker.run_once() is False


async def test_transcribe_cobra_y_avisa() -> None:
    world = World()
    audio_id = await world.queue()

    assert await world.worker.run_once() is True

    audio = world.jobs.audios[audio_id]
    assert (audio.status, audio.engine, audio.speakers, audio.attempts) == (
        AudioStatus.DONE,
        "fixture",
        2,
        1,
    )
    assert world.jobs.segments[audio_id] == TRANSCRIPT.segments
    assert world.credits.balances[ANA] == 8
    assert world.stages() == ["transcribing", "analyzing", "done"]
    # Se analizó con el diccionario: «el pollo» salió en el primer renglón.
    analysis = world.jobs.analyses[audio_id]
    assert [(f.term, f.segment, f.topic_name) for f in analysis.findings] == [
        ("el pollo", 0, "Narcotráfico")
    ]
    assert (audio.interest_level, audio.interest_label) == (39, InterestLabel.LOW)
    assert analysis.summary_engine == "extractivo"
    # El motor nunca ve el nombre real del archivo.
    assert world.transcriber.seen[0].filename == f"audio-{audio_id}.mp3"
    assert world.transcriber.seen[0].content == b"audio"


async def test_al_superusuario_no_se_le_cobra() -> None:
    world = World()
    await world.queue(user_id=JEFA)

    await world.worker.run_once()

    assert world.credits.charges == []


async def test_si_el_motor_no_puede_falla_sin_cobrar() -> None:
    world = World(TranscriptionFailedError("El motor no pudo con este audio."))
    audio_id = await world.queue()

    await world.worker.run_once()

    audio = world.jobs.audios[audio_id]
    assert (audio.status, audio.error) == (AudioStatus.FAILED, "El motor no pudo con este audio.")
    assert world.credits.charges == []
    assert world.stages() == ["transcribing", "failed"]


async def test_sin_archivo_falla() -> None:
    world = World()
    audio_id = await world.queue()
    world.vault.files.clear()

    await world.worker.run_once()

    assert world.jobs.audios[audio_id].status == AudioStatus.FAILED
    assert world.transcriber.seen == []


async def test_si_el_motor_no_responde_reintenta_y_luego_falla() -> None:
    world = World(TranscriberUnavailableError("No se pudo conectar con AssemblyAI."))
    audio_id = await world.queue()

    await world.worker.run_once()
    audio = world.jobs.audios[audio_id]
    assert (audio.status, audio.error) == (
        AudioStatus.QUEUED,
        "No se pudo conectar con AssemblyAI.",
    )
    assert world.jobs.retry_at[audio_id] == WHEN + timedelta(seconds=30)
    # Antes de la hora del reintento no se toma.
    assert await world.worker.run_once() is False

    for _ in range(MAX_ATTEMPTS - 1):
        world.now += timedelta(hours=1)
        await world.worker.run_once()

    audio = world.jobs.audios[audio_id]
    assert (audio.status, audio.attempts) == (AudioStatus.FAILED, MAX_ATTEMPTS)
    assert world.stages()[-1] == "failed"
    assert world.credits.charges == []


async def test_recupera_lo_que_quedo_a_medias() -> None:
    world = World()
    audio_id = await world.queue()
    await world.jobs.claim(WHEN)

    assert await world.worker.recover(timedelta(minutes=30)) == [audio_id]
    assert world.jobs.audios[audio_id].status == AudioStatus.QUEUED
    assert await world.worker.recover(timedelta(minutes=30)) == []


async def test_lo_que_quedo_analizando_no_se_vuelve_a_transcribir_ni_cobrar() -> None:
    world = World()
    audio_id = await world.queue()
    await world.jobs.claim(WHEN)
    await world.jobs.finish(audio_id, TRANSCRIPT, AudioStatus.ANALYZING)

    assert await world.worker.recover(timedelta(minutes=30)) == [audio_id]
    audio = world.jobs.audios[audio_id]
    assert (audio.status, audio.analysis_requested) == (AudioStatus.DONE, True)

    assert await world.worker.run_once() is True
    assert world.transcriber.seen == []
    assert world.credits.charges == []
    assert world.jobs.analyses[audio_id].level == 39


async def test_volver_a_analizar_usa_el_texto_guardado() -> None:
    world = World()
    audio_id = await world.queue()
    await world.worker.run_once()
    # Alguien agrega una clave y pide volver a analizar.
    world.dictionary.seed_keyword(world.narco, "ya", "Clave de prueba")
    world.jobs.audios[audio_id] = replace(world.jobs.audios[audio_id], analysis_requested=True)

    assert await world.worker.run_once() is True
    assert await world.worker.run_once() is False

    analysis = world.jobs.analyses[audio_id]
    assert [f.term for f in analysis.findings] == ["ya", "el pollo", "ya"]
    assert len(world.transcriber.seen) == 1
    assert world.credits.balances[ANA] == 8
    assert world.stages()[-2:] == ["analyzing", "done"]
    assert world.jobs.audios[audio_id].analysis_requested is False


async def test_si_el_analisis_falla_el_audio_queda_listo_sin_analisis() -> None:
    world = World()
    world.jobs.fail_save_analysis = True
    audio_id = await world.queue()

    assert await world.worker.run_once() is True

    audio = world.jobs.audios[audio_id]
    assert (audio.status, audio.interest_level) == (AudioStatus.DONE, None)
    assert world.credits.balances[ANA] == 8
    assert world.stages() == ["transcribing", "analyzing", "done"]


async def test_borra_los_archivos_viejos_y_deja_el_texto() -> None:
    world = World()
    audio_id = await world.queue()
    await world.worker.run_once()

    assert await world.worker.purge() == 0
    world.now += timedelta(days=91)
    assert await world.worker.purge() == 1

    audio = world.jobs.audios[audio_id]
    assert audio.file_deleted_at is not None
    assert world.vault.files == {}
    assert world.jobs.segments[audio_id] == TRANSCRIPT.segments
    assert world.jobs.audits[-1][1].action == ACTION_PURGED
    assert world.jobs.audits[-1][1].actor.user_id == "sistema"
    assert await world.worker.purge() == 0


def test_nombre_neutro_por_tipo() -> None:
    assert neutral_filename(7, "audio/ogg") == "audio-7.ogg"
    assert neutral_filename(7, "audio/desconocido") == "audio-7.bin"


# --- pistas para el motor (F7) ----------------------------------------------------


async def test_manda_las_pistas_del_dueno() -> None:
    world = World()
    world.dictionary.seed_keyword(world.narco, "el compa", owner_id=ANA)
    world.dictionary.seed_keyword(world.narco, "lo de Jefa", owner_id=JEFA)
    await world.queue()

    await world.worker.run_once()

    # Primero las personales de Ana; las de otra persona nunca salen.
    assert world.transcriber.hints == [("el compa", "el pollo")]


async def test_sin_fuente_o_apagado_no_manda_pistas() -> None:
    for world in (World(keywords=None), World(use_hints=False)):
        await world.queue()

        await world.worker.run_once()

        assert world.transcriber.hints == [()]
        assert world.stages()[-1] == "done"


async def test_si_fallan_las_pistas_transcribe_igual(caplog: pytest.LogCaptureFixture) -> None:
    world = World(keywords=BrokenKeywords({ANA: "Ana"}, superusers=[]))
    audio_id = await world.queue()

    await world.worker.run_once()

    assert world.transcriber.hints == [()]
    assert world.jobs.audios[audio_id].status is AudioStatus.DONE
    assert "No se pudieron leer las pistas" in caplog.text
