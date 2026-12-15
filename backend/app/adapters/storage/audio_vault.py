"""Los archivos de audio, cifrados en disco con AES-256-GCM (ADR-0004).

Cada audio se guarda en ``AUDIO_DIR`` con un nombre al azar (nunca el
nombre original) y este formato::

    TRA1 | nonce (12 bytes) | audio cifrado + etiqueta (16 bytes)

La llave se deriva con HKDF de ``AUDIO_KEY``, como hace ``secret_box`` con
la pimienta (copiado del localizador), pero con otro propósito (``info``):
la misma pimienta nunca descifra audios. El nombre del archivo va como
dato asociado: un archivo copiado encima de otro no se descifra.

El cifrado y el disco corren en un hilo aparte para no detener a la API
mientras se guarda un audio grande.

No hace: no decide quién escucha (casos de uso y seguridad por filas) ni
cuándo se borra (el trabajador).
"""

import asyncio
import re
import secrets
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import Settings
from app.domain.audios import AUDIO_FILE_UNREADABLE, AudioFileGoneError

# AES-256: 32 bytes de llave; GCM usa un nonce de 12 bytes (NIST SP 800-38D).
_KEY_BYTES = 32
_NONCE_BYTES = 12
# Propósito de la llave derivada: si cambia el formato, cambia la versión.
_INFO = b"transcriptor-audios-v1"
# Marca del formato al principio de cada archivo.
_MAGIC = b"TRA1"
# 16 bytes al azar en hexadecimal: imposible de adivinar o repetir.
_NAME_BYTES = 16
_NAME = re.compile(r"^[0-9a-f]{32}$")
_SUFFIX = ".audio"
# Sin AUDIO_KEY (solo en la PC; en producción la configuración la exige)
# los audios se cifran con esta, que no sirve en el servidor.
_DEV_AUDIO_KEY = b"solo-desarrollo-audios-no-usar-en-servidor"
# Por qué no se abrió un archivo que sí está: solo para el log.
_UNREADABLE_DETAIL = "No se pudo descifrar: cambió AUDIO_KEY o se alteró el archivo."


def build_vault(settings: Settings) -> "EncryptedAudioVault":
    """La bóveda de ``AUDIO_DIR`` con la llave ``AUDIO_KEY`` (o la de desarrollo).

    Args:
        settings: Configuración.

    Returns:
        La bóveda lista; la usan la API y el trabajador.
    """
    secret = (
        settings.audio_key.get_secret_value().encode() if settings.audio_key else _DEV_AUDIO_KEY
    )
    return EncryptedAudioVault(Path(settings.audio_dir), secret)


class EncryptedAudioVault:
    """``AudioVault`` en una carpeta del disco.

    Args:
        directory: ``AUDIO_DIR`` (se crea si no existe, solo para el dueño).
        secret: ``AUDIO_KEY``.
    """

    def __init__(self, directory: Path, secret: bytes) -> None:
        key = HKDF(algorithm=hashes.SHA256(), length=_KEY_BYTES, salt=None, info=_INFO).derive(
            secret
        )
        self._aead = AESGCM(key)
        self._directory = directory

    async def store(self, content: bytes) -> str:
        """Cifra y guarda el audio.

        Args:
            content: Los bytes del archivo original.

        Returns:
            El nombre al azar con que quedó (va en ``audios.storage_key``).
        """
        storage_key = secrets.token_hex(_NAME_BYTES)
        await asyncio.to_thread(self._write, storage_key, content)
        return storage_key

    async def load(self, storage_key: str) -> bytes:
        """Lee y descifra un audio.

        Args:
            storage_key: Su nombre al azar.

        Returns:
            Los bytes del archivo original.

        Raises:
            AudioFileGoneError: Si no está o no se pudo descifrar.
        """
        return await asyncio.to_thread(self._read, storage_key)

    async def delete(self, storage_key: str) -> None:
        """Borra un audio (si ya no estaba, no pasa nada).

        Args:
            storage_key: Su nombre al azar.
        """
        await asyncio.to_thread(self._path(storage_key).unlink, missing_ok=True)

    def _path(self, storage_key: str) -> Path:
        # Solo nombres de este formato: nada de «../» llega a una ruta.
        if not _NAME.match(storage_key):
            msg = "El archivo del audio no es válido."
            raise AudioFileGoneError(msg)
        return self._directory / f"{storage_key}{_SUFFIX}"

    def _write(self, storage_key: str, content: bytes) -> None:
        self._directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        nonce = secrets.token_bytes(_NONCE_BYTES)
        sealed = self._aead.encrypt(nonce, content, storage_key.encode())
        path = self._path(storage_key)
        temporary = path.with_suffix(".tmp")
        temporary.write_bytes(_MAGIC + nonce + sealed)
        # Se escribe aparte y se renombra: nunca queda un archivo a medias
        # con el nombre bueno.
        temporary.chmod(0o600)
        temporary.replace(path)

    def _read(self, storage_key: str) -> bytes:
        path = self._path(storage_key)
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            msg = "El archivo del audio ya no está (se borró por antigüedad o nunca se guardó)."
            raise AudioFileGoneError(msg) from None
        header = len(_MAGIC) + _NONCE_BYTES
        if raw[: len(_MAGIC)] != _MAGIC or len(raw) <= header:
            msg = "El archivo del audio está dañado."
            raise AudioFileGoneError(msg)
        try:
            return self._aead.decrypt(raw[len(_MAGIC) : header], raw[header:], storage_key.encode())
        except InvalidTag:
            # Llave distinta (AUDIO_KEY cambió) o archivo alterado. El analista
            # lo lee (409 al escucharlo, o el motivo de la falla): no nombra la
            # configuración; eso va en ``detail``, solo para el log.
            raise AudioFileGoneError(AUDIO_FILE_UNREADABLE, detail=_UNREADABLE_DETAIL) from None
