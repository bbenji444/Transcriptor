"""El trabajador (F3, F4, F7): transcribe, cobra, analiza, reintenta, falla sin cobrar y purga.

Desde la F7, parte 2: tras corregir a mano un renglón, el análisis rehecho
cuadra con el texto nuevo, y el aviso de voces dudosas a la IA y su
``same_as`` se calculan con los hablantes corregidos.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import timedelta
from typing import Literal

import pytest

from app.adapters.analysis.extractive import ExtractiveSummarizer
from app.adapters.analysis.insight_prompt import user_text
from app.application.audit import Actor, AuditEntry
from app.application.ports.call_analyst import CallAnalyst, CallReading
from app.application.ports.dictionary import KeywordSource
from app.application.ports.summarizer import SummaryInput
from app.application.ports.transcriber import AudioInput, StageCallback
from app.application.use_cases.analysis import AnalyzeTranscript
from app.application.use_cases.audio_worker import (
    ACTION_PURGED,
    TranscribeAudios,
    neutral_filename,
)
from app.application.use_cases.corrections import CorrectTranscript, SegmentEdit
from app.application.use_cases.credits import ManageCredits
from app.domain.access import AuthUser, Role
from app.domain.analysis import InterestLabel
from app.domain.audios import AUDIO_FILE_UNREADABLE, MAX_ATTEMPTS, AudioStatus, NewAudio
from app.domain.dictionary import Keyword
from app.domain.insight import ProposedEvidence, ProposedInsight, ProposedSpeaker
from app.domain.transcription import (
    UNAVAILABLE_GAVE_UP,
    UNAVAILABLE_RETRYING,
    UNTRANSCRIBABLE_AUDIO,
    Segment,
    TranscriberUnavailableError,
    Transcript,
    TranscriptionFailedError,
)
from tests.unit.fake_audios import UNREADABLE_DETAIL, WHEN, FakeAudios, FakeVault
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
    """Contesta ``result``; con ``diarize`` avisa «separando hablantes» como OpenAI."""

    name = "fixture"

    def __init__(self, error: Exception | None = None, *, diarize: bool = False) -> None:
        self.error = error
        self.diarize = diarize
        self.result = TRANSCRIPT
        self.seen: list[AudioInput] = []
        self.hints: list[tuple[str, ...]] = []
        self.on_stage: Callable[[], None] = lambda: None

    async def transcribe(
        self,
        audio: AudioInput,
        hints: Sequence[str] = (),
        *,
        on_diarizing: StageCallback | None = None,
    ) -> Transcript:
        self.seen.append(audio)
        self.hints.append(tuple(hints))
        if self.diarize and on_diarizing is not None:
            await on_diarizing()
            self.on_stage()
        if self.error:
            raise self.error
        return self.result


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
        diarize: bool = False,
        analyst: CallAnalyst | None = None,
    ) -> None:
        self.jobs = FakeAudios(superusers=[JEFA])
        self.vault = FakeVault()
        self.credits = FakeCredits(balances={ANA: 10})
        self.changes = FakeChanges()
        self.transcriber = FakeTranscriber(error, diarize=diarize)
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
                self.dictionary, ExtractiveSummarizer(), ExtractiveSummarizer(), analyst=analyst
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


def _details(caplog: pytest.LogCaptureFixture, message: str) -> list[object]:
    """Lo técnico que anotó el log con ese mensaje (el campo extra ``detail``)."""
    return [getattr(r, "detail", None) for r in caplog.records if r.getMessage() == message]


async def test_si_el_motor_no_puede_falla_sin_cobrar(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)
    world = World(TranscriptionFailedError(UNTRANSCRIBABLE_AUDIO, detail="El motor dijo 400."))
    audio_id = await world.queue()

    await world.worker.run_once()

    audio = world.jobs.audios[audio_id]
    # El analista lee el mensaje neutro; lo técnico va solo al log.
    assert (audio.status, audio.error) == (AudioStatus.FAILED, UNTRANSCRIBABLE_AUDIO)
    assert _details(caplog, "El audio falló") == ["El motor dijo 400."]
    assert world.credits.charges == []
    assert world.stages() == ["transcribing", "failed"]


async def test_sin_archivo_falla() -> None:
    world = World()
    audio_id = await world.queue()
    world.vault.files.clear()

    await world.worker.run_once()

    assert world.jobs.audios[audio_id].status == AudioStatus.FAILED
    assert world.transcriber.seen == []


async def test_un_archivo_que_no_se_descifra_falla_neutro(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)
    world = World()
    audio_id = await world.queue()
    world.vault.unreadable.update(world.vault.files)

    await world.worker.run_once()

    audio = world.jobs.audios[audio_id]
    assert (audio.status, audio.error) == (AudioStatus.FAILED, AUDIO_FILE_UNREADABLE)
    assert _details(caplog, "El audio falló") == [UNREADABLE_DETAIL]
    assert world.transcriber.seen == []


async def test_si_el_motor_no_responde_reintenta_y_luego_falla(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)
    world = World(TranscriberUnavailableError(detail="No se pudo conectar con AssemblyAI."))
    audio_id = await world.queue()

    await world.worker.run_once()
    audio = world.jobs.audios[audio_id]
    # En la cola dice que se reintenta, sin decir con qué servicio.
    assert (audio.status, audio.error) == (AudioStatus.QUEUED, UNAVAILABLE_RETRYING)
    assert world.jobs.retry_at[audio_id] == WHEN + timedelta(seconds=30)
    # Antes de la hora del reintento no se toma.
    assert await world.worker.run_once() is False

    for _ in range(MAX_ATTEMPTS - 1):
        world.now += timedelta(hours=1)
        await world.worker.run_once()

    audio = world.jobs.audios[audio_id]
    assert (audio.status, audio.attempts) == (AudioStatus.FAILED, MAX_ATTEMPTS)
    # Ya no se reintenta: no puede seguir diciendo «se reintenta solo».
    assert audio.error == UNAVAILABLE_GAVE_UP
    assert world.stages()[-1] == "failed"
    assert world.credits.charges == []
    # Lo técnico, solo en el log: en cada reintento y al rendirse.
    expected = ["No se pudo conectar con AssemblyAI."]
    assert _details(caplog, "El motor no respondió; se reintenta") == expected * (MAX_ATTEMPTS - 1)
    assert _details(caplog, "El audio falló") == expected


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


async def test_un_analisis_pedido_otra_vez_a_medias_se_descarta_y_se_rehace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = World()
    audio_id = await world.queue()
    await world.worker.run_once()
    world.jobs.audios[audio_id] = replace(world.jobs.audios[audio_id], analysis_requested=True)
    first_pass = world.jobs.analyses[audio_id]
    segments_of = world.jobs.segments_of
    calls = 0

    async def asked_again(wanted: int) -> tuple[Segment, ...]:
        # Justo después de que el trabajador lo toma, alguien corrige un renglón (F7).
        nonlocal calls
        calls += 1
        if calls == 1:
            world.jobs.audios[wanted] = replace(world.jobs.audios[wanted], analysis_requested=True)
        return await segments_of(wanted)

    monkeypatch.setattr(world.jobs, "segments_of", asked_again)

    assert await world.worker.run_once() is True
    assert world.jobs.analyses[audio_id] is first_pass
    assert world.jobs.audios[audio_id].analysis_requested is True
    assert await world.worker.run_once() is True
    assert world.jobs.analyses[audio_id] is not first_pass
    assert world.jobs.audios[audio_id].analysis_requested is False
    assert await world.worker.run_once() is False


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


# --- «separando hablantes» y «volver a transcribir» (F7) --------------------------


async def test_on_diarizing_anota_la_etapa_y_avisa() -> None:
    world = World(diarize=True)
    audio_id = await world.queue()
    during: list[AudioStatus] = []
    world.transcriber.on_stage = lambda: during.append(world.jobs.audios[audio_id].status)

    await world.worker.run_once()

    assert during == [AudioStatus.DIARIZING]
    assert world.stages() == ["transcribing", "diarizing", "analyzing", "done"]
    assert world.jobs.audios[audio_id].status is AudioStatus.DONE


async def test_falla_al_avisar_la_etapa_no_tumba_el_audio(
    caplog: pytest.LogCaptureFixture,
) -> None:
    world = World(diarize=True)
    world.jobs.fail_advance = True
    audio_id = await world.queue()

    await world.worker.run_once()

    assert world.jobs.audios[audio_id].status is AudioStatus.DONE
    assert world.stages() == ["transcribing", "analyzing", "done"]
    assert world.credits.balances[ANA] == 8
    assert "No se pudo anotar la etapa" in caplog.text


async def _redo(world: World, audio_id: int, *, charge: bool) -> None:
    """Deja el audio listo y pedido para volver a transcribir."""
    await world.worker.run_once()
    world.jobs.viewer = JEFA
    assert await world.jobs.request_redo(audio_id, charge, AuditEntry(Actor("jefa"), "x", {}))
    world.changes.published.clear()


async def test_volver_a_transcribir_sin_cobro_no_cobra(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="app.application.use_cases.audio_worker")
    world = World()
    audio_id = await world.queue()
    await _redo(world, audio_id, charge=False)
    new = Transcript(
        segments=(Segment("A", 0, 2, "Ya llegó el pollo."),),
        language="es",
        duration_seconds=2,
        engine="openai/gpt-transcribe+gpt-4o-transcribe-diarize",
    )
    world.transcriber.result = new

    assert await world.worker.run_once() is True

    audio = world.jobs.audios[audio_id]
    assert (audio.status, audio.engine, audio.redo_pending) == (
        AudioStatus.DONE,
        new.engine,
        False,
    )
    assert world.jobs.segments[audio_id] == new.segments
    # Se cobró la primera vez; volver a transcribir sin cobro no cobra.
    assert world.credits.charges == [ANA]
    assert world.credits.balances[ANA] == 8
    assert world.stages() == ["transcribing", "analyzing", "done"]
    # El análisis nuevo es del texto nuevo.
    assert [f.segment for f in world.jobs.analyses[audio_id].findings] == [0]
    redone = [r for r in caplog.records if r.getMessage() == "Audio transcrito"][-1]
    assert (getattr(redone, "redo", None), getattr(redone, "charged", None)) == (True, False)


async def test_volver_a_transcribir_de_la_duena_cobra_otra_vez() -> None:
    world = World()
    audio_id = await world.queue()
    await _redo(world, audio_id, charge=True)

    await world.worker.run_once()

    assert world.credits.charges == [ANA, ANA]
    assert world.credits.balances[ANA] == 6
    assert world.jobs.audios[audio_id].status is AudioStatus.DONE


async def test_volver_a_transcribir_que_falla_avisa_listo() -> None:
    world = World()
    audio_id = await world.queue()
    await _redo(world, audio_id, charge=True)
    before = world.jobs.analyses[audio_id]
    world.transcriber.error = TranscriptionFailedError(UNTRANSCRIBABLE_AUDIO, detail="400")

    await world.worker.run_once()

    audio = world.jobs.audios[audio_id]
    assert (audio.status, audio.error, audio.redo_pending) == (
        AudioStatus.DONE,
        UNTRANSCRIBABLE_AUDIO,
        False,
    )
    # Se queda con su texto y su análisis de antes, y no se cobra otra vez.
    assert world.jobs.segments[audio_id] == TRANSCRIPT.segments
    assert world.jobs.analyses[audio_id] == before
    assert world.credits.charges == [ANA]
    assert world.stages() == ["transcribing", "done"]


async def test_lo_que_quedo_separando_hablantes_regresa_a_la_cola() -> None:
    world = World()
    audio_id = await world.queue()
    await world.jobs.claim(WHEN)
    await world.jobs.advance(audio_id, AudioStatus.DIARIZING)

    assert await world.worker.recover(timedelta(minutes=30)) == [audio_id]
    assert world.jobs.audios[audio_id].status is AudioStatus.QUEUED


async def test_tras_una_correccion_el_analisis_rehecho_cuadra_con_el_texto_nuevo() -> None:
    world = World()
    audio_id = await world.queue()
    await world.worker.run_once()
    before = world.jobs.analyses[audio_id].findings
    world.jobs.viewer = ANA
    owner = AuthUser(ANA, "ana", "Ana", Role.USER)
    new_text = "Oye, ¿ya llegó el pollo o no?"

    await CorrectTranscript(world.jobs, world.changes).edit(
        owner, audio_id, 0, SegmentEdit(new_text, None, "¿Ya llegó el pollo?", "A"), None
    )
    assert world.jobs.audios[audio_id].analysis_requested is True
    assert await world.worker.run_once() is True

    findings = world.jobs.analyses[audio_id].findings
    assert [(f.segment, f.start, f.end) for f in before] == [(0, 10, 18)]
    assert [f.term for f in findings] == ["el pollo"]
    (found,) = findings
    assert new_text[found.start : found.end] == "el pollo"
    assert (found.segment, found.start) == (0, new_text.index("el pollo"))
    # Rehacer el análisis no transcribe ni cobra otra vez.
    assert len(world.transcriber.seen) == 1
    assert world.credits.balances[ANA] == 8


# Tres voces: C dice un «Sí.» de medio segundo, así que es dudosa.
THREE_VOICES = Transcript(
    segments=(
        Segment("A", 0, 10, "Bueno, ¿quién habla?"),
        Segment("B", 10, 20, "Soy yo, ya llegó el pollo."),
        Segment("A", 20, 30, "Va, mañana nos vemos."),
        Segment("B", 30, 40, "Sale pues."),
        Segment("C", 40, 40.5, "Sí."),
    ),
    language="es",
    duration_seconds=41,
    engine="fixture",
)


class SameVoiceAnalyst:
    """Siempre dice que B es la misma voz que C; guarda lo que se le mandó a la IA."""

    name = "openai/gpt-6-luna"

    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def read(self, source: SummaryInput) -> CallReading:
        self.prompts.append(user_text(source))
        speaker = ProposedSpeaker(
            "B", "callee", "Contesta.", None, "high", ProposedEvidence(2, "Soy yo"), same_as="C"
        )
        proposal = ProposedInsight(
            subject_title="Una entrega",
            subject_description="B avisa que llegó.",
            category="drug_trafficking",
            ai_level="medium",
            ai_level_reason="Hablan de una entrega.",
            speakers=(speaker,),
            topics=(),
            code_suggestions=(),
            places=(),
            times=(),
        )
        return CallReading("B avisa que llegó.", proposal)


async def test_las_voces_dudosas_y_same_as_usan_los_hablantes_corregidos() -> None:
    analyst = SameVoiceAnalyst()
    world = World(analyst=analyst)
    world.transcriber.result = THREE_VOICES
    audio_id = await world.queue()
    await world.worker.run_once()
    world.jobs.viewer = ANA
    owner = AuthUser(ANA, "ana", "Ana", Role.USER)
    correct = CorrectTranscript(world.jobs, world.changes)

    # De la máquina: C es dudosa y B puede ser la misma voz que C.
    first = world.jobs.analyses[audio_id].insight
    assert first is not None
    assert "Hablantes que separó la máquina: A, B, C. C habla muy poco" in analyst.prompts[0]
    assert [(s.label, s.same_as) for s in first.speakers] == [("B", "C")]

    # El «Sí.» era de B: C ya no habla. El aviso no la nombra, y el
    # same_as que apunta a C se quita al aterrizar y cuenta como descartado.
    await correct.edit(owner, audio_id, 4, SegmentEdit(None, "B", "Sí.", "C"), None)
    assert await world.worker.run_once() is True
    second = world.jobs.analyses[audio_id].insight
    assert second is not None
    assert "Hablantes que separó la máquina: A, B.\n" in analyst.prompts[1]
    assert "habla muy poco" not in analyst.prompts[1]
    assert [(s.label, s.same_as) for s in second.speakers] == [("B", None)]
    assert second.discarded == first.discarded + 1

    # «Sale pues.» era de una tercera persona (la letra siguiente libre, otra
    # vez C): con un solo renglón, es la dudosa, y same_as vuelve a valer.
    await correct.edit(owner, audio_id, 3, SegmentEdit(None, "C", "Sale pues.", "B"), None)
    assert await world.worker.run_once() is True
    third = world.jobs.analyses[audio_id].insight
    assert third is not None
    assert "Hablantes que separó la máquina: A, B, C. C habla muy poco" in analyst.prompts[2]
    assert [(s.label, s.same_as) for s in third.speakers] == [("B", "C")]
    # Ni se transcribió ni se cobró otra vez.
    assert len(world.transcriber.seen) == 1


# La máquina partió una voz: C solo se presenta («Soy Beto.», 1 s), así que
# es dudosa, y la IA cree que es la misma voz que B y le pone ese apodo a B.
SPLIT_VOICE = Transcript(
    segments=(
        Segment("A", 0, 10, "Bueno, ¿quién habla?"),
        Segment("B", 10, 20, "Ya llegó el pollo a la bodega."),
        Segment("A", 20, 30, "Va, mañana nos vemos."),
        Segment("C", 30, 31, "Soy Beto."),
    ),
    language="es",
    duration_seconds=31,
    engine="fixture",
)


class SplitVoiceAnalyst(SameVoiceAnalyst):
    """Siempre dice que B es la misma voz que C y que B es «Beto»."""

    async def read(self, source: SummaryInput) -> CallReading:
        reading = await super().read(source)
        speaker = ProposedSpeaker(
            "B",
            "caller",
            "Avisa que llegó.",
            "Beto",
            "high",
            ProposedEvidence(1, "Ya llegó el pollo"),
            same_as="C",
        )
        return CallReading(reading.summary, replace(reading.proposal, speakers=(speaker,)))


async def test_unir_letras_y_volver_a_analizar_usa_las_letras_unidas() -> None:
    analyst = SplitVoiceAnalyst()
    world = World(analyst=analyst)
    world.transcriber.result = SPLIT_VOICE
    audio_id = await world.queue()
    await world.worker.run_once()
    world.jobs.viewer = ANA
    owner = AuthUser(ANA, "ana", "Ana", Role.USER)
    correct = CorrectTranscript(world.jobs, world.changes)

    # De la máquina: C es dudosa y posiblemente la misma voz que B. El
    # apodo no se queda: quien se presenta como «Beto» es otra letra.
    first = world.jobs.analyses[audio_id].insight
    assert first is not None
    assert "C habla muy poco" in analyst.prompts[0]
    assert [(s.label, s.alias, s.same_as) for s in first.speakers] == [("B", None, "C")]

    # «Unir letras» C → B y el análisis se rehace con las letras unidas:
    # nadie es dudoso, same_as a C se quita y la presentación ya es de B.
    merged = await correct.merge(owner, audio_id, "C", "B", None)
    assert merged.lines == 1
    assert world.jobs.audios[audio_id].analysis_requested is True
    assert await world.worker.run_once() is True
    second = world.jobs.analyses[audio_id].insight
    assert second is not None
    assert "Hablantes que separó la máquina: A, B.\n" in analyst.prompts[1]
    assert "habla muy poco" not in analyst.prompts[1]
    assert [(s.label, s.alias, s.same_as) for s in second.speakers] == [("B", "Beto", None)]

    # «Separar C» lo regresa todo como estaba, también tras analizar otra vez.
    split = await correct.split(owner, audio_id, "C", None)
    assert split.lines == 1
    assert await world.worker.run_once() is True
    third = world.jobs.analyses[audio_id].insight
    assert third is not None
    assert "C habla muy poco" in analyst.prompts[2]
    assert [(s.label, s.alias, s.same_as) for s in third.speakers] == [("B", None, "C")]
    # Ni se transcribió ni se cobró otra vez.
    assert len(world.transcriber.seen) == 1
