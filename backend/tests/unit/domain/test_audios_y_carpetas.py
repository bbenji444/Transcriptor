"""Reglas de los audios y de las carpetas (F3): nombres, tipos, topes, guarda y compartir."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from app.domain.audios import (
    ACTIVE_STATUSES,
    MAX_NAME_CHARS,
    Audio,
    AudioLimits,
    AudioStatus,
    AudioTooLargeError,
    AudioTooLongError,
    UnsupportedAudioError,
    audio_type,
    clean_name,
    purge_after,
    retry_delay,
)
from app.domain.cases import MAX_NAME_CHARS as MAX_CASE_NAME
from app.domain.cases import MAX_NOTES_CHARS, MAX_SHARES, CaseDraft, CaseStatus, share_list
from app.domain.errors import CaseValidationError

NOW = datetime(2026, 12, 9, 18, 0, tzinfo=UTC)
LIMITS = AudioLimits.of(max_mb=2, max_minutes=1)


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("llamada 1.mp3", "llamada 1.mp3"),
        ("C:\\grabaciones\\llamada.wav", "llamada.wav"),
        ("/home/ana/notas/voz\t\n.ogg", "voz .ogg"),
        ("   ", "audio"),
        ("a" * 300 + ".mp3", "a" * MAX_NAME_CHARS),
    ],
)
def test_limpia_el_nombre(raw: str, clean: str) -> None:
    assert clean_name(raw) == clean


@pytest.mark.parametrize(
    ("name", "mime"),
    [
        ("llamada.MP3", "audio/mpeg"),
        ("nota.opus", "audio/ogg"),
        ("whatsapp.ogg", "audio/ogg"),
        ("grabadora.m4a", "audio/mp4"),
        ("intervención.amr", "audio/amr"),
        ("pc.wav", "audio/wav"),
    ],
)
def test_el_tipo_sale_de_la_extension(name: str, mime: str) -> None:
    assert audio_type(name) == mime


@pytest.mark.parametrize("name", ["video.mp4", "documento.pdf", "sin-extension", "audio."])
def test_rechaza_lo_que_no_es_audio(name: str) -> None:
    with pytest.raises(UnsupportedAudioError, match="Se aceptan"):
        audio_type(name)


def test_topes_de_tamano() -> None:
    LIMITS.check_size(2 * 1024 * 1024)
    with pytest.raises(AudioTooLargeError, match="2 MB") as error:
        LIMITS.check_size(2 * 1024 * 1024 + 1)
    assert error.value.details == {"max_mb": 2}
    with pytest.raises(UnsupportedAudioError, match="vacío"):
        LIMITS.check_size(0)


def test_topes_de_duracion() -> None:
    LIMITS.check_duration(60)
    with pytest.raises(AudioTooLongError, match="1 minutos") as error:
        LIMITS.check_duration(60.5)
    assert error.value.details == {"max_minutes": 1}
    with pytest.raises(UnsupportedAudioError, match="sonido"):
        LIMITS.check_duration(0)


def test_el_archivo_se_borra_a_los_dias_de_guarda() -> None:
    assert purge_after(NOW, 90) == NOW + timedelta(days=90)


def test_la_espera_para_reintentar_se_duplica() -> None:
    assert [retry_delay(n).total_seconds() for n in (0, 1, 2, 3)] == [30, 30, 60, 120]


def test_un_audio_borrado_ya_no_se_escucha() -> None:
    audio = Audio(
        id=1, user_id=1, owner_name="", case_id=None, name="a.wav", mime_type="audio/wav",
        size_bytes=1, duration_seconds=1, status=AudioStatus.DONE, cost=1, engine="",
        language="es", speakers=1, error="", attempts=1, created_at=NOW, finished_at=NOW,
        purge_at=NOW, file_deleted_at=None,
    )  # fmt: skip

    assert audio.playable
    assert not replace(audio, file_deleted_at=NOW).playable


# --- carpetas -------------------------------------------------------------------------


def test_la_carpeta_se_limpia() -> None:
    draft = CaseDraft.validated("  Robo   a casa ", " notas ", CaseStatus.CLOSED)
    assert (draft.name, draft.notes, draft.status) == ("Robo a casa", "notas", CaseStatus.CLOSED)


@pytest.mark.parametrize(
    ("name", "notes", "field"),
    [
        ("   ", "", "name"),
        ("x" * (MAX_CASE_NAME + 1), "", "name"),
        ("Caso", "n" * (MAX_NOTES_CHARS + 1), "notes"),
    ],
)
def test_la_carpeta_invalida_dice_el_campo(name: str, notes: str, field: str) -> None:
    with pytest.raises(CaseValidationError) as error:
        CaseDraft.validated(name, notes, CaseStatus.OPEN)
    assert error.value.details["problemas"][0]["campo"] == field  # type: ignore[index]  # details es un dict libre


def test_compartir_sin_la_duena_y_sin_repetir() -> None:
    assert share_list(1, [3, 1, 2, 3]) == (3, 2)


def test_compartir_con_demasiadas_personas() -> None:
    with pytest.raises(CaseValidationError, match=str(MAX_SHARES)):
        share_list(1, range(2, MAX_SHARES + 3))


def test_separando_hablantes_esta_activo() -> None:
    # F7: un audio «separando hablantes» todavía aparta sus créditos y sale en «En proceso».
    assert AudioStatus.DIARIZING in ACTIVE_STATUSES
    assert AudioStatus("diarizing") is AudioStatus.DIARIZING
    assert ACTIVE_STATUSES.isdisjoint({AudioStatus.DONE, AudioStatus.FAILED})
