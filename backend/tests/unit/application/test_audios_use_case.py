"""Casos de uso de los audios (F3, F7): subir, ver, escuchar, mover, reintentar y borrar."""

import logging
from datetime import timedelta

import pytest

from app.application.audit import AuditEntry
from app.application.ports.audios import AudioFilter
from app.application.use_cases.audios import (
    ACTION_DELETED,
    ACTION_PLAYED,
    ACTION_RETRANSCRIBE,
    ACTION_RETRIED,
    ACTION_UPDATED,
    ACTION_UPLOADED,
    AudioSettings,
    ManageAudios,
)
from app.application.use_cases.credits import ManageCredits
from app.domain.access import AuthUser, Role
from app.domain.audios import (
    AUDIO_FILE_UNREADABLE,
    AudioFileGoneError,
    AudioForbiddenError,
    AudioLimits,
    AudioNotFoundError,
    AudioNotRetranscribableError,
    AudioNotRetryableError,
    AudioStatus,
    AudioTooLargeError,
    AudioTooLongError,
    UnsupportedAudioError,
)
from app.domain.changes import ChangeKind
from app.domain.credits import InsufficientCreditsError
from app.domain.errors import CaseNotFoundError
from app.domain.transcription import Segment, Transcript
from tests.unit.fake_audios import UNREADABLE_DETAIL, WHEN, FakeAudios, FakeProbe, FakeVault
from tests.unit.fake_changes import FakeChanges
from tests.unit.fake_credits import FakeCredits

pytestmark = pytest.mark.anyio

ANA = AuthUser(2, "ana", "Ana", Role.USER)
PEPE = AuthUser(3, "pepe", "Pepe", Role.USER)
JEFA = AuthUser(1, "jefa", "Jefa", Role.SUPERUSER)
IP = "198.51.100.7"
TRANSCRIPT = Transcript(
    segments=(Segment("A", 0, 1.5, "¿Ya llegó?"),),
    language="es",
    duration_seconds=1.5,
    engine="fixture",
)
SETTINGS = AudioSettings(
    AudioLimits.of(max_mb=1, max_minutes=5), retention_days=90, engine="fixture"
)


class World:
    def __init__(self, balance: int = 10, seconds: float = 61.0) -> None:
        self.store = FakeAudios(superusers=[JEFA.user_id], shared={7: {PEPE.user_id}}, cases={7: 2})
        self.vault = FakeVault()
        self.credits = FakeCredits([ANA, PEPE, JEFA], {ANA.user_id: balance, PEPE.user_id: 5})
        self.changes = FakeChanges()
        self.manage = ManageAudios(
            store=self.store,
            vault=self.vault,
            probe=FakeProbe(seconds),
            credit_gate=ManageCredits(self.credits),
            changes=self.changes,
            settings=SETTINGS,
            clock=lambda: WHEN,
        )

    def as_(self, user: AuthUser) -> ManageAudios:
        self.store.viewer = user.user_id
        return self.manage


async def test_subir_guarda_cifrado_cotiza_y_avisa() -> None:
    world = World()

    audio = await world.as_(ANA).upload(ANA, "C:\\llamadas\\llamada 1.MP3", b"audio", 7, IP)

    assert (audio.name, audio.mime_type, audio.status) == (
        "llamada 1.MP3",
        "audio/mpeg",
        AudioStatus.QUEUED,
    )
    # 61 s son 2 minutos empezados, a 1 crédito el minuto.
    assert (audio.cost, audio.duration_seconds, audio.case_id) == (2, 61.0, 7)
    assert audio.purge_at == WHEN + timedelta(days=90)
    assert list(world.vault.files.values()) == [b"audio"]
    audit = world.store.audits[0][1]
    assert (audit.action, audit.actor.user_id, audit.actor.ip) == (ACTION_UPLOADED, "ana", IP)
    assert audit.payload == {
        "name": "llamada 1.MP3",
        "duration_seconds": 61.0,
        "cost": 2,
        "case_id": 7,
    }
    change = world.changes.published[0]
    assert (change.kind, change.entity_id, change.owner_id, change.stage) == (
        ChangeKind.AUDIO,
        audio.id,
        ANA.user_id,
        "queued",
    )
    # Aún no se cobra: se cobra al terminar.
    assert world.credits.charges == []


@pytest.mark.parametrize(
    ("name", "content", "error"),
    [
        ("video.mp4", b"x", UnsupportedAudioError),
        ("a.wav", b"", UnsupportedAudioError),
        ("a.wav", b"x" * (1024 * 1024 + 1), AudioTooLargeError),
        ("a.wav", b"roto", UnsupportedAudioError),
    ],
)
async def test_subir_rechaza_lo_que_no_sirve(
    name: str, content: bytes, error: type[Exception]
) -> None:
    world = World()

    with pytest.raises(error):
        await world.as_(ANA).upload(ANA, name, content, None, IP)

    assert world.vault.files == {}
    assert world.store.audios == {}


async def test_subir_un_audio_demasiado_largo() -> None:
    world = World(seconds=5 * 60 + 1)

    with pytest.raises(AudioTooLongError):
        await world.as_(ANA).upload(ANA, "a.wav", b"x", None, IP)


async def test_subir_a_una_carpeta_ajena() -> None:
    world = World()

    with pytest.raises(CaseNotFoundError):
        await world.as_(PEPE).upload(PEPE, "a.wav", b"x", 7, IP)


async def test_los_creditos_cuentan_lo_que_ya_espera_en_la_cola() -> None:
    world = World(balance=3)
    manage = world.as_(ANA)
    await manage.upload(ANA, "uno.wav", b"1", None, IP)

    with pytest.raises(InsufficientCreditsError):
        await manage.upload(ANA, "dos.wav", b"2", None, IP)

    assert len(world.vault.files) == 1


async def test_el_superusuario_no_necesita_creditos() -> None:
    world = World()

    audio = await world.as_(JEFA).upload(JEFA, "a.wav", b"x", None, IP)

    assert audio.cost == 2


async def test_si_la_base_falla_se_borra_el_archivo() -> None:
    world = World()
    world.store.fail_add = True

    with pytest.raises(RuntimeError):
        await world.as_(ANA).upload(ANA, "a.wav", b"x", None, IP)

    assert world.vault.files == {}
    assert len(world.vault.deleted) == 1


async def test_ver_y_escuchar_respeta_quien_ve_que() -> None:
    world = World()
    audio = await world.as_(ANA).upload(ANA, "a.wav", b"x", 7, IP)
    suelto = await world.as_(ANA).upload(ANA, "b.wav", b"y", None, IP)

    # Pepe tiene la carpeta 7 compartida: ve ese audio, no el suelto.
    assert (await world.as_(PEPE).get(PEPE, audio.id)).audio.id == audio.id
    played = await world.as_(PEPE).play(PEPE, audio.id, IP)
    assert (played.content, played.mime_type) == (b"x", "audio/wav")
    with pytest.raises(AudioNotFoundError):
        await world.as_(PEPE).get(PEPE, suelto.id)
    with pytest.raises(AudioNotFoundError):
        await world.as_(PEPE).play(PEPE, suelto.id, IP)
    actions = [(audio_id, entry.action) for audio_id, entry in world.store.audits]
    assert (audio.id, ACTION_PLAYED) in actions


async def test_un_audio_que_el_navegador_no_toca_se_escucha_convertido() -> None:
    # «gsm» hace de un WAV de telefonía (FakeProbe lo convierte a MP3).
    world = World()
    audio = await world.as_(ANA).upload(ANA, "llamada.wav", b"gsm", None, IP)

    played = await world.manage.play(ANA, audio.id, IP)

    assert (played.content, played.mime_type) == (b"mp3", "audio/mpeg")


async def test_escuchar_por_pedazos_anota_solo_una_vez() -> None:
    world = World()
    audio = await world.as_(ANA).upload(ANA, "a.wav", b"x", None, IP)

    await world.manage.play(ANA, audio.id, IP, log=False)

    assert [e.action for _, e in world.store.audits] == [ACTION_UPLOADED]


async def test_un_audio_borrado_por_antiguedad_no_se_escucha() -> None:
    world = World()
    audio = await world.as_(ANA).upload(ANA, "a.wav", b"x", None, IP)
    await world.store.mark_purged(audio.id, world.store.audits[0][1])

    with pytest.raises(AudioFileGoneError, match="90 días"):
        await world.manage.play(ANA, audio.id, IP)


async def test_un_archivo_que_no_se_descifra_no_dice_la_llave(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)
    world = World()
    audio = await world.as_(ANA).upload(ANA, "a.wav", b"x", None, IP)
    world.vault.unreadable.update(world.vault.files)

    with pytest.raises(AudioFileGoneError) as raised:
        await world.manage.play(ANA, audio.id, IP)

    # El analista lee el mensaje neutro; lo técnico va solo al log.
    assert raised.value.message == AUDIO_FILE_UNREADABLE
    logged = [
        (getattr(r, "audio_id", None), getattr(r, "detail", None))
        for r in caplog.records
        if r.getMessage() == "No se pudo abrir el archivo del audio"
    ]
    assert logged == [(audio.id, UNREADABLE_DETAIL)]


async def test_la_lista_filtra_y_pagina() -> None:
    world = World(balance=100)
    manage = world.as_(ANA)
    for name in ("uno.wav", "dos.wav", "tres.wav"):
        await manage.upload(ANA, name, b"x", None, IP)

    page = await manage.find(ANA, AudioFilter(limit=2))
    rest = await manage.find(ANA, AudioFilter(limit=2, before_id=page[-1].id))
    found = await manage.find(ANA, AudioFilter(text="DOS"))
    done = await manage.find(ANA, AudioFilter(statuses=frozenset({AudioStatus.DONE})))
    capped = await manage.find(ANA, AudioFilter(limit=10_000))

    assert [a.name for a in page] == ["tres.wav", "dos.wav"]
    assert [a.name for a in rest] == ["uno.wav"]
    assert [a.name for a in found] == ["dos.wav"]
    assert done == []
    assert len(capped) == 3


async def test_mover_y_renombrar_solo_la_duena() -> None:
    world = World()
    audio = await world.as_(ANA).upload(ANA, "a.wav", b"x", None, IP)

    moved = await world.manage.update(ANA, audio.id, {"case_id": 7, "name": " b.wav "}, IP)
    out = await world.manage.update(ANA, audio.id, {"case_id": None}, IP)

    assert (moved.case_id, moved.name) == (7, "b.wav")
    assert (out.case_id, out.name) == (None, "b.wav")
    assert world.store.audits[1][1].action == ACTION_UPDATED
    assert world.store.audits[1][1].payload == {
        "before": {"name": "a.wav", "case_id": None},
        "after": {"name": "b.wav", "case_id": 7},
    }
    with pytest.raises(UnsupportedAudioError):
        await world.manage.update(ANA, audio.id, {"name": "b.pdf"}, IP)
    with pytest.raises(CaseNotFoundError):
        await world.manage.update(ANA, audio.id, {"case_id": 99}, IP)
    # La jefa lo ve, pero no es suyo.
    with pytest.raises(AudioForbiddenError):
        await world.as_(JEFA).update(JEFA, audio.id, {"name": "c.wav"}, IP)
    with pytest.raises(AudioNotFoundError):
        await world.as_(PEPE).update(PEPE, audio.id, {"name": "c.wav"}, IP)


async def test_reintentar_solo_uno_que_fallo() -> None:
    world = World()
    audio = await world.as_(ANA).upload(ANA, "a.wav", b"x", None, IP)

    with pytest.raises(AudioNotRetryableError):
        await world.manage.retry(ANA, audio.id, IP)
    await world.store.fail(audio.id, "El motor no pudo.")
    again = await world.manage.retry(ANA, audio.id, IP)

    assert (again.status, again.error, again.attempts) == (AudioStatus.QUEUED, "", 0)
    assert world.store.audits[-1][1].action == ACTION_RETRIED
    assert world.changes.published[-1].stage == "queued"


async def test_reintentar_sin_archivo_o_sin_creditos() -> None:
    world = World(balance=2)
    audio = await world.as_(ANA).upload(ANA, "a.wav", b"x", None, IP)
    await world.store.fail(audio.id, "falló")
    # Al fallar suelta sus 2 créditos, y el otro los aparta.
    other = await world.as_(ANA).upload(ANA, "b.wav", b"y", None, IP)

    with pytest.raises(InsufficientCreditsError):
        await world.manage.retry(ANA, audio.id, IP)
    await world.store.mark_purged(audio.id, world.store.audits[0][1])
    with pytest.raises(AudioFileGoneError):
        await world.manage.retry(ANA, audio.id, IP)
    assert other.status == AudioStatus.QUEUED


async def test_borrar_quita_el_archivo_y_avisa() -> None:
    world = World()
    audio = await world.as_(ANA).upload(ANA, "a.wav", b"x", None, IP)

    with pytest.raises(AudioForbiddenError):
        await world.as_(JEFA).delete(JEFA, audio.id, IP)
    await world.as_(ANA).delete(ANA, audio.id, IP)

    assert world.vault.files == {}
    assert world.store.audios == {}
    assert world.store.audits[-1][1].action == ACTION_DELETED
    assert world.changes.published[-1].stage == "deleted"
    with pytest.raises(AudioNotFoundError):
        await world.manage.delete(ANA, audio.id, IP)


async def test_los_topes_se_le_dicen_a_la_pantalla() -> None:
    assert World().manage.settings == SETTINGS


# --- volver a transcribir (F7) ------------------------------------------------------


async def _done(world: World, user: AuthUser = ANA, case_id: int | None = 7) -> int:
    """Un audio de ``user`` ya transcrito, como lo deja el trabajador."""
    audio = await world.as_(user).upload(user, "a.wav", b"x", case_id, IP)
    await world.store.claim(WHEN)
    await world.store.finish(audio.id, TRANSCRIPT)
    return audio.id


async def test_duena_vuelve_a_transcribir_y_se_le_cobra() -> None:
    world = World()
    audio_id = await _done(world)

    audio = await world.as_(ANA).retranscribe(ANA, audio_id, IP)

    assert (audio.status, audio.redo_pending) == (AudioStatus.QUEUED, True)
    assert world.store.redo == {audio_id: True}
    # Aparta sus créditos como uno nuevo.
    assert await world.store.reserved_costs(ANA.user_id) == [2]
    assert world.changes.published[-1].stage == "queued"


async def test_superusuario_en_audio_ajeno_no_cobra() -> None:
    world = World()
    audio_id = await _done(world, PEPE, None)
    world.credits.balances[PEPE.user_id] = 0

    audio = await world.as_(JEFA).retranscribe(JEFA, audio_id, IP)

    assert (audio.status, audio.redo_pending) == (AudioStatus.QUEUED, True)
    assert world.store.redo == {audio_id: False}
    # A Pepe, sin créditos, no se le aparta nada.
    assert await world.store.reserved_costs(PEPE.user_id) == []


async def test_otra_persona_no_puede_volver_a_transcribir() -> None:
    world = World()
    audio_id = await _done(world)

    # Pepe lo ve por la carpeta compartida, pero no es suyo.
    with pytest.raises(AudioForbiddenError):
        await world.as_(PEPE).retranscribe(PEPE, audio_id, IP)
    world.store.shared = {}
    with pytest.raises(AudioNotFoundError):
        await world.as_(PEPE).retranscribe(PEPE, audio_id, IP)
    assert world.store.redo == {}


async def test_no_listo_da_409() -> None:
    world = World()
    queued = await world.as_(ANA).upload(ANA, "a.wav", b"x", None, IP)

    with pytest.raises(AudioNotRetranscribableError) as caught:
        await world.manage.retranscribe(ANA, queued.id, IP)

    assert caught.value.code == "audio_not_retranscribable"


async def test_dos_veces_seguidas_la_segunda_da_409(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    audio_id = await _done(world)
    await world.as_(ANA).retranscribe(ANA, audio_id, IP)
    with pytest.raises(AudioNotRetranscribableError):
        await world.manage.retranscribe(ANA, audio_id, IP)

    # Otra petición ganó entre la lectura y el cambio: la base no lo regresa.
    other = await _done(world)

    async def lost_race(audio_id: int, charge: bool, audit: AuditEntry) -> None:
        del audio_id, charge, audit

    monkeypatch.setattr(world.store, "request_redo", lost_race)
    with pytest.raises(AudioNotRetranscribableError):
        await world.manage.retranscribe(ANA, other, IP)


async def test_sin_archivo_da_409() -> None:
    world = World()
    audio_id = await _done(world)
    await world.store.mark_purged(audio_id, world.store.audits[0][1])

    with pytest.raises(AudioFileGoneError):
        await world.as_(ANA).retranscribe(ANA, audio_id, IP)


async def test_sin_creditos_da_409() -> None:
    world = World(balance=2)
    audio_id = await _done(world)
    # Otro audio en la cola aparta los 2 créditos que le quedan.
    await world.as_(ANA).upload(ANA, "b.wav", b"y", None, IP)

    with pytest.raises(InsufficientCreditsError):
        await world.manage.retranscribe(ANA, audio_id, IP)
    assert world.store.redo == {}


async def test_queda_en_bitacora_con_motor_anterior_y_cobro() -> None:
    world = World()
    own = await _done(world)
    others = await _done(world, PEPE, None)

    await world.as_(ANA).retranscribe(ANA, own, IP)
    await world.as_(JEFA).retranscribe(JEFA, others, IP)

    entries = [(i, e) for i, e in world.store.audits if e.action == ACTION_RETRANSCRIBE]
    assert [(i, e.actor.user_id, e.actor.ip, e.payload) for i, e in entries] == [
        (own, "ana", IP, {"name": "a.wav", "engine_before": "fixture", "charged": True}),
        (others, "jefa", IP, {"name": "a.wav", "engine_before": "fixture", "charged": False}),
    ]
