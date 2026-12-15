"""Lo que necesita un motor en la nube: llave, dirección, modelo, idioma y espera.

Lo comparten ``assemblyai.py`` y ``elevenlabs.py``; ``build_transcriber`` lo
arma desde el ``.env``.

No hace: no llama a nadie.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class CloudOptions:
    """Configuración de un motor en la nube.

    Attributes:
        api_key: La llave del servicio (secreta; no sale en el ``repr``).
        base_url: Dirección de su API.
        model: Modelo que se pide.
        language: Idioma del audio (ISO 639-1, «es»).
        timeout_seconds: Lo máximo que se espera.
    """

    # repr=False: un log, un assert o un traceback con variables locales no
    # la imprime.
    api_key: str = field(repr=False)
    base_url: str
    model: str
    language: str
    timeout_seconds: float
