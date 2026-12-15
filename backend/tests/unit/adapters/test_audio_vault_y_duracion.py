"""Los audios cifrados en disco (ADR-0004) y la duración con PyAV (ADR-0005)."""

import array
import io
import math
import wave
from pathlib import Path

import pytest

from app.adapters.media.pyav_probe import PyAvProbe
from app.adapters.storage.audio_vault import EncryptedAudioVault, build_vault
from app.core.config import Settings
from app.domain.audios import AUDIO_FILE_UNREADABLE, AudioFileGoneError, UnsupportedAudioError
from app.domain.technical_words import TECHNICAL_WORDS
from app.domain.transcription import shown_error

pytestmark = pytest.mark.anyio

SECRET = b"llave-de-prueba-de-al-menos-32-caracteres"


def tone_wav(seconds: float, rate: int = 8000) -> bytes:
    samples = [
        round(6000 * math.sin(2 * math.pi * 440 * n / rate)) for n in range(int(seconds * rate))
    ]
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        audio.writeframes(array.array("h", samples).tobytes())
    return buffer.getvalue()


async def test_guarda_cifrado_y_lo_recupera(tmp_path: Path) -> None:
    vault = EncryptedAudioVault(tmp_path / "audios", SECRET)
    content = tone_wav(0.2)

    key = await vault.store(content)

    files = list((tmp_path / "audios").iterdir())
    assert [f.name for f in files] == [f"{key}.audio"]
    raw = files[0].read_bytes()
    assert raw.startswith(b"TRA1")
    assert content not in raw
    assert b"RIFF" not in raw
    assert files[0].stat().st_mode & 0o077 == 0
    assert await vault.load(key) == content


async def test_con_otra_llave_no_se_descifra(tmp_path: Path) -> None:
    key = await EncryptedAudioVault(tmp_path, SECRET).store(b"audio")

    with pytest.raises(AudioFileGoneError) as raised:
        await EncryptedAudioVault(tmp_path, b"otra-llave").load(key)

    # El analista lo lee (409 al escucharlo, o el motivo de la falla): no
    # nombra la configuración (regla de Benji, 11-12/12/2026). Lo técnico va
    # aparte, solo al log.
    assert raised.value.message == AUDIO_FILE_UNREADABLE
    assert "AUDIO_KEY" not in str(raised.value)
    assert shown_error(raised.value.message) == raised.value.message
    assert TECHNICAL_WORDS.search(raised.value.message) is None
    assert "AUDIO_KEY" in raised.value.detail
    assert raised.value.details == {}


async def test_un_archivo_copiado_encima_de_otro_no_se_descifra(tmp_path: Path) -> None:
    vault = EncryptedAudioVault(tmp_path, SECRET)
    first = await vault.store(b"primero")
    second = await vault.store(b"segundo")
    (tmp_path / f"{second}.audio").write_bytes((tmp_path / f"{first}.audio").read_bytes())

    with pytest.raises(AudioFileGoneError):
        await vault.load(second)


async def test_archivo_danado_o_que_no_esta(tmp_path: Path) -> None:
    vault = EncryptedAudioVault(tmp_path, SECRET)
    key = await vault.store(b"audio")
    (tmp_path / f"{key}.audio").write_bytes(b"XXXX0123")

    with pytest.raises(AudioFileGoneError, match="dañado"):
        await vault.load(key)
    await vault.delete(key)
    await vault.delete(key)
    with pytest.raises(AudioFileGoneError, match="ya no está"):
        await vault.load(key)


async def test_nunca_sale_de_su_carpeta(tmp_path: Path) -> None:
    with pytest.raises(AudioFileGoneError):
        await EncryptedAudioVault(tmp_path, SECRET).load("../../etc/passwd")


async def test_sin_audio_key_usa_la_de_desarrollo(tmp_path: Path) -> None:
    settings = Settings(postgres_password="x", auth_mode="dev", audio_dir=str(tmp_path))
    key = await build_vault(settings).store(b"audio")

    assert await build_vault(settings).load(key) == b"audio"
    other = Settings(
        postgres_password="x", auth_mode="dev", audio_dir=str(tmp_path), audio_key="k" * 40
    )
    with pytest.raises(AudioFileGoneError):
        await build_vault(other).load(key)


def test_en_produccion_exige_audio_key() -> None:
    with pytest.raises(ValueError, match="AUDIO_KEY"):
        Settings(postgres_password="x", auth_mode="dev", app_env="production", audio_key=None)


# --- duración ------------------------------------------------------------------------


async def test_mide_la_duracion_de_un_wav() -> None:
    assert await PyAvProbe().duration_seconds(tone_wav(1.5)) == pytest.approx(1.5, abs=0.01)


@pytest.mark.parametrize("content", [b"esto no es audio", b""])
async def test_lo_que_no_es_audio(content: bytes) -> None:
    with pytest.raises(UnsupportedAudioError, match="no se pudo leer"):
        await PyAvProbe().duration_seconds(content)
