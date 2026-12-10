"""Casos de uso de los audios (F3): subir, ver, escuchar, mover, reintentar y borrar."""

from datetime import timedelta

import pytest

from app.application.ports.audios import AudioFilter
from app.application.use_cases.audios import (
    ACTION_DELETED,
    ACTION_PLAYED,
    ACTION_RETRIED,
    ACTION_UPDATED,
    ACTION_UPLOADED,
    AudioSettings,
    ManageAudios,
)
from app.application.use_cases.credits import ManageCredits
from app.domain.access import AuthUser, Role
from app.domain.audios import (
    AudioFileGoneError,
    AudioForbiddenError,
    AudioLimits,
    AudioNotFoundError,
    AudioNotRetryableError,
    AudioStatus,
    AudioTooLargeError,
    AudioTooLongError,
    UnsupportedAudioError,
)
from app.domain.changes import ChangeKind
from app.domain.credits import InsufficientCreditsError
from app.domain.errors import CaseNotFoundError
from tests.unit.fake_audios import WHEN, FakeAudios, FakeProbe, FakeVault
from tests.unit.fake_changes import FakeChanges
from tests.unit.fake_credits import FakeCredits

pytestmark = pytest.mark.anyio

ANA = AuthUser(2, "ana", "Ana", Role.USER)
PEPE = AuthUser(3, "pepe", "Pepe", Role.USER)
JEFA = AuthUser(1, "jefa", "Jefa", Role.SUPERUSER)
IP = "198.51.100.7"
SETTINGS = AudioSettings(AudioLimits.of(max_mb=1, max_minutes=5), retention_days=90)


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
