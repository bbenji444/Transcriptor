"""Motor OpenAI: transcripción en la nube, con los hablantes separados (F7, ADR-0007).

Usa ``POST /v1/audio/transcriptions`` (multipart) en tres modos
(``OPENAI_TRANSCRIBE_MODE``):

- ``hybrid`` (por omisión): en paralelo, gpt-transcribe escribe el texto
  (con las claves del diccionario como ``keywords[]``) y
  gpt-4o-transcribe-diarize separa a los hablantes con sus tiempos; el texto
  se reparte en las frases del diarize palabra por palabra
  (``domain/alignment.py``). En la llamada telefónica medida baja el WER de
  7.9 % a 2.3 %. Cuando el texto llega y solo falta el diarize, avisa con
  ``on_diarizing`` (etapa «Separando hablantes»).
- ``diarize``: solo el diarize, con las frases juntas en turnos.
- ``text``: solo gpt-transcribe, sin hablantes (un segmento por ventana).

Además:

- **Recodifica** a MP3 mono de 16 kHz (``adapters/media/recode.py``) lo que
  OpenAI no recibe tal cual o pesa más de 24 MiB.
- **Parte el texto** de un audio largo en ventanas de hasta 10 min cortadas en
  silencios.
- **El diarize va siempre en stream** (SSE): sin stream, una petición que
  tarda más de unos 2 min nunca regresa (medido el 14/12/2026). Hasta
  1380 s va en una sola petición, así sus letras no cambian. Más largo (el
  modelo rechaza más de 1400 s), se parte en pedazos parejos de hasta
  20 min cortados en silencios, cada uno con 30 s de traslape hacia atrás;
  van en paralelo y sus letras se unen por el tiempo que comparten en el
  traslape (``domain/speaker_stitching.py``).
- **Pistas**: si OpenAI rechaza ``keywords[]``, reintenta una vez sin ellas.
- **Dudas**: pide ``include[]=logprobs`` y marca las palabras con menos de
  50 % de seguridad. Arma cada ficha con sus ``bytes`` (una letra de varios
  bytes puede venir partida en dos fichas) y empareja las fichas con el
  texto de su ventana: una ventana sin logprobs o una palabra que no cuadra
  ya no deja sin dudas a toda la llamada. El log dice cuántas palabras
  quedaron sin seguridad.
- **Oraciones partidas**: después de repartir el texto, una oración que el
  diarize partió entre dos renglones se reúne (``reunite_sentences``).
- **Voces dudosas**: si todo lo de una letra que habla muy poco son
  pedazos de hasta 1 s y 2 palabras, cada uno entre dos frases de otra
  letra, esos pedazos toman la letra de sus vecinos
  (``domain/speakers.py``); el log solo dice cuántos.
- Si el diarize ya no existe o rechaza el audio, con
  ``OPENAI_DIARIZE_FALLBACK=text`` sigue sin hablantes.

No hace: no guarda nada ni registra texto, nombres de archivo ni cuerpos de
respuesta (solo conteos, modelos y códigos).
"""

import asyncio
import codecs
import logging
import math
from collections.abc import Coroutine, Sequence
from contextlib import aclosing
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from app.adapters.media.recode import (
    SILENCE_SEARCH_SECONDS,
    AudioTooLongError,
    DecodedAudio,
    EncodedAudio,
    decode,
    encode_mp3,
    prepare,
    silence_cuts,
    slice_pcm,
)
from app.adapters.openai.client import FormFile, OpenAIClient, OpenAIError, OpenAIFailure
from app.application.ports.transcriber import AudioInput, StageCallback
from app.domain.alignment import (
    TextWord,
    join_words,
    merge_hybrid,
    merge_turns,
    reunite_sentences,
    text_words,
)
from app.domain.errors import DomainError
from app.domain.speaker_stitching import DiarizedPiece, stitch_pieces
from app.domain.speakers import smooth_doubtful
from app.domain.transcription import (
    AUDIO_LONGER_THAN_SAID,
    AUDIO_TOO_HEAVY,
    SPEAKERS_FAILED,
    UNREADABLE_AUDIO,
    UNTRANSCRIBABLE_AUDIO,
    Segment,
    TranscriberNoCreditError,
    TranscriberUnavailableError,
    Transcript,
    TranscriptionFailedError,
    relabel_speakers,
)

logger = logging.getLogger(__name__)

TRANSCRIPTIONS_PATH = "/v1/audio/transcriptions"
# OpenAI documenta 25 MB y no lo hace cumplir (aceptó y cobró un WAV de
# 26 MiB): el tope lo pone el backend, con margen.
MAX_UPLOAD_BYTES = 24 * 1024 * 1024  # VERIFICAR: OpenAI documenta 25 MB y no lo hace cumplir
TEXT_WINDOW_SECONDS = 600.0  # VERIFICAR: hasta dónde gpt-transcribe no corta (G.1.4)
# Cada petición del texto espera 1.5 veces la duración del audio más un
# minuto, con tope de una hora (salió del diarize sin stream; al texto le
# sobra: tardó ~2 s por 37 s, medido el 14/12/2026).
_LATENCY_FACTOR = 1.5
_LATENCY_MARGIN_SECONDS = 60.0
_MAX_REQUEST_SECONDS = 3600.0
# Tope total de cada petición del diarize con stream: 0.6 veces lo que dura
# su audio más 2 min. Medido el 14/12/2026: el guion de 21 min tardó 495 s
# (0.39 veces), con el primer evento a los 19 s.
_STREAM_LATENCY_FACTOR = 0.6
_STREAM_MARGIN_SECONDS = 120.0
# Lo más que acepta el diarize por petición: «audio duration 1510.0 seconds
# is longer than 1400 seconds which is the maximum for this model» (400
# invalid_value medido el 14/12/2026).
DIARIZE_MAX_SECONDS = 1400.0
# Hasta aquí va una sola petición (así no cambian las letras); los 20 s de
# margen cubren el relleno del MP3 y la diferencia con la duración medida.
_DIARIZE_SINGLE_MAX_SECONDS = 1380.0
# Más largo, el audio se parte en ceil(duración / 1200) pedazos parejos y cada
# uno se extiende 30 s hacia atrás: lo más que manda es 1200 + 30 (margen del
# corte) + 30 = 1260 s, abajo del tope. Medido el 14/12/2026: con 20 s de
# zona común las letras ya se emparejaron bien.
DIARIZE_PIECE_SECONDS = 1200.0
DIARIZE_OVERLAP_SECONDS = 30.0
# silence_cuts busca el silencio en los últimos SILENCE_SEARCH_SECONDS de
# cada ventana: con ese margen sobre el largo parejo salen justo n pedazos.
_DIARIZE_CUT_SLACK_SECONDS = SILENCE_SEARCH_SECONDS
# Los eventos del stream del diarize (respuestas grabadas del 14/12/2026): las
# frases llegan en «transcript.text.segment» y el final en «transcript.text.done»;
# los «transcript.text.delta» (pedazos de texto sin hablante) se ignoran.
_SEGMENT_EVENT = "transcript.text.segment"
_DONE_EVENT = "transcript.text.done"
# El código del 400 con que el diarize rechaza un audio demasiado largo.
_INVALID_VALUE = "invalid_value"
# Ese 400 (sin param) solo es «demasiado largo» si lo mandado roza el tope:
# desde aquí el margen de _DIARIZE_SINGLE_MAX_SECONDS ya no alcanza. Más corto,
# el mismo código es de otra cosa (respuestas grabadas del 14/12/2026: el
# diarize contesta invalid_value por chunking_strategy o prompt, y
# gpt-transcribe sin param por language y languages juntos) y cuenta como
# cualquier rechazo del diarize.
_DIARIZE_NEAR_MAX_SECONDS = _DIARIZE_SINGLE_MAX_SECONDS
_MAX_KEYWORD_CHARS = 80  # MAX_TERM_CHARS del diccionario
TEXT_PROMPT = "Llamada telefónica o nota de voz en español de México, con jerga y apodos."
# Qué acepta cada modelo de texto (medido 14/12/2026): gpt-transcribe usa
# languages[] y keywords[]; los gpt-4o-* usan language y no aceptan keywords.
_KEYWORD_MODELS_PREFIX = "gpt-transcribe"
# Lo que dice que el diarize ya no sirve para este audio o esta cuenta.
_DIARIZE_GONE = frozenset({OpenAIFailure.NOT_FOUND, OpenAIFailure.BAD_REQUEST})
_ONLY_SPEAKER = "A"
# La duración real puede pasar unas décimas la del metadato que se revisó al
# subir; con 10 % de margen no se rechaza un audio que sí cabía, y uno que
# miente sobre su duración no llega a OpenAI (que cobra lo que dure).
_DURATION_MARGIN = 1.1

# Lo técnico de cada falla, solo para el log: el analista lee un mensaje que
# no dice con qué se transcribe (``domain/transcription.py``; regla de Benji,
# 11-12/12/2026).
_DETAILS: dict[OpenAIFailure, str] = {
    OpenAIFailure.NETWORK: "No se pudo conectar con OpenAI.",
    OpenAIFailure.AUTH: "OpenAI rechazó la llave (OPENAI_API_KEY).",
    OpenAIFailure.NO_CREDIT: "La cuenta de OpenAI no tiene saldo.",
    OpenAIFailure.RATE_LIMIT: "OpenAI está saturado.",
    OpenAIFailure.SERVER: "OpenAI tuvo una falla.",
    OpenAIFailure.NOT_FOUND: (
        "OpenAI ya no tiene el modelo configurado (OPENAI_TRANSCRIBE_MODEL u OPENAI_DIARIZE_MODEL)."
    ),
    OpenAIFailure.BAD_RESPONSE: "OpenAI respondió algo que no se entiende.",
    OpenAIFailure.TIMEOUT: "OpenAI dejó de contestar a media transcripción.",
    OpenAIFailure.TOO_LARGE: "El audio pesa demasiado para OpenAI aun comprimido.",
    OpenAIFailure.BAD_REQUEST: "OpenAI no pudo transcribir este audio.",
}
# Las fallas que son del audio (no se reintentan), con lo que lee el analista;
# las demás son del servicio y el trabajador las reintenta.
_AUDIO_FAILURES: dict[OpenAIFailure, str] = {
    OpenAIFailure.TOO_LARGE: AUDIO_TOO_HEAVY,
    OpenAIFailure.BAD_REQUEST: UNTRANSCRIBABLE_AUDIO,
}
_UNREADABLE = "No se pudo decodificar el audio."
# No debería pasar (nada de más de DIARIZE_MAX_SECONDS sale), pero si pasa no
# se disfraza de «sin hablantes».
_DIARIZE_TOO_LONG = (
    "OpenAI rechazó un pedazo del audio por largo al separar hablantes (acepta hasta 1400 s)."
)
_TOO_LONG = "El audio pasa de AUDIO_MAX_MINUTES al decodificarlo, aunque su metadato decía menos."


class TranscribeMode(StrEnum):
    """Cómo transcribe (``OPENAI_TRANSCRIBE_MODE``)."""

    HYBRID = "hybrid"
    DIARIZE = "diarize"
    TEXT = "text"


@dataclass(frozen=True, slots=True)
class OpenAITranscribeOptions:
    """Configuración del motor.

    Attributes:
        mode: Híbrido, solo diarize o solo texto.
        text_model: El modelo del texto (``OPENAI_TRANSCRIBE_MODEL``).
        diarize_model: El que separa hablantes (``OPENAI_DIARIZE_MODEL``).
        language: Idioma del audio (ISO 639-1, «es»).
        timeout_seconds: Lo mínimo que se espera cada petición del texto
            (el diarize va en stream, con su propio tope).
        max_keywords: Cuántas pistas se mandan como mucho (0 = ninguna).
        diarize_fallback: Qué hacer si el diarize ya no sirve: seguir sin
            hablantes (``text``) o fallar (``fail``).
        max_audio_seconds: Lo más que puede durar el audio
            (``AUDIO_MAX_MINUTES``); se mide al leerlo, no con el metadato.
    """

    mode: TranscribeMode
    text_model: str
    diarize_model: str
    language: str
    timeout_seconds: float
    max_keywords: int
    diarize_fallback: Literal["text", "fail"]
    max_audio_seconds: float


@dataclass(frozen=True, slots=True)
class _Window:
    """El texto de una ventana del audio (o del audio completo), palabra por palabra.

    Attributes:
        start: Dónde empieza la ventana, en segundos.
        end: Dónde termina.
        words: Sus palabras, cada una con la seguridad que dieron las fichas
            de esta misma ventana (``text_words``).
        rated: Si la ventana trajo logprobs.
    """

    start: float
    end: float
    words: tuple[TextWord, ...]
    rated: bool


@dataclass(frozen=True, slots=True)
class _TextResult:
    windows: tuple[_Window, ...]
    language: str

    @property
    def words(self) -> list[TextWord]:
        """Las palabras de todas las ventanas, en orden."""
        return [word for window in self.windows for word in window.words]


@dataclass(frozen=True, slots=True)
class _Diarized:
    phrases: tuple[Segment, ...]
    # El stream no dice cuánto dura el audio (medido el 14/12/2026): queda
    # None y se usa lo que se midió al leerlo.
    duration: float | None


def mode_name(mode: TranscribeMode, text_model: str, diarize_model: str) -> str:
    """El nombre del motor según el modo («openai/gpt-transcribe+gpt-4o-transcribe-diarize»).

    Args:
        mode: El modo.
        text_model: El modelo del texto.
        diarize_model: El que separa hablantes.

    Returns:
        ``openai/<modelos>``, como se guarda en ``audios.engine``.
    """
    if mode is TranscribeMode.HYBRID:
        return f"openai/{text_model}+{diarize_model}"
    if mode is TranscribeMode.DIARIZE:
        return f"openai/{diarize_model}"
    return f"openai/{text_model}"


def _translate(error: OpenAIError) -> DomainError:
    detail = _DETAILS[error.failure]
    shown = _AUDIO_FAILURES.get(error.failure)
    if shown is not None:
        return TranscriptionFailedError(shown, detail=detail)
    if error.failure is OpenAIFailure.NO_CREDIT:
        return TranscriberNoCreditError(detail=detail)
    return TranscriberUnavailableError(detail=detail)


def _tokens(data: dict[str, Any]) -> tuple[tuple[str, float], ...] | None:
    """Las fichas del texto con su ``logprob``, o ``None`` si no vinieron o no se entienden.

    El texto de cada ficha sale de sus ``bytes`` cuando los trae: OpenAI
    documenta ese campo porque una letra de varios bytes («ó», «¿») puede
    venir partida en dos fichas, y entonces la ficha sola no es texto. Los
    bytes que no completan una letra esperan a la ficha siguiente y la letra
    toma la menor seguridad de las dos, también cuando la primera ficha
    trae algo más antes («espacio + primer byte»: el espacio sale solo y su
    seguridad pasa igual a la letra). Sin ``bytes`` se usa ``token``.
    """
    items = data.get("logprobs")
    if not isinstance(items, list):
        return None
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    tokens: list[tuple[str, float]] = []
    pending: float | None = None
    try:
        for item in items:
            logprob = float(item["logprob"])
            raw = item.get("bytes")
            if isinstance(raw, list):
                piece = decoder.decode(bytes(raw))
            else:
                piece = decoder.decode(b"", final=True) + str(item["token"])
            lowest = logprob if pending is None else min(pending, logprob)
            if piece:
                tokens.append((piece, lowest))
            # Si el decodificador se quedó con bytes de una letra a medias, la
            # seguridad de esta ficha también es la de esa letra: pasa a la
            # siguiente aunque esta ya haya dado texto (un espacio solo no
            # le da su seguridad a ninguna palabra).
            pending = lowest if decoder.getstate()[0] else None
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    return tuple(tokens)


def _language(data: dict[str, Any]) -> str | None:
    languages = data.get("languages")
    if isinstance(languages, list) and languages and isinstance(languages[0], dict):
        code = languages[0].get("code")
        return str(code) if code else None
    return None


async def _all[T](coroutines: Sequence[Coroutine[Any, Any, T]]) -> list[T]:
    """Corre las peticiones en paralelo; si una falla, cancela las demás."""
    tasks = [asyncio.create_task(coroutine) for coroutine in coroutines]
    try:
        return list(await asyncio.gather(*tasks))
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


class OpenAITranscriber:
    """``Transcriber`` con OpenAI.

    Args:
        api: El cliente de OpenAI (llave, reintentos y tope de simultáneas).
        options: Modo, modelos, idioma, espera, pistas y qué hacer sin diarize.
    """

    def __init__(self, api: OpenAIClient, options: OpenAITranscribeOptions) -> None:
        self._api = api
        self._options = options

    @property
    def name(self) -> str:
        """``openai/<modelo>`` (los dos modelos, unidos con «+», en el híbrido)."""
        options = self._options
        return mode_name(options.mode, options.text_model, options.diarize_model)

    async def transcribe(
        self,
        audio: AudioInput,
        hints: Sequence[str] = (),
        *,
        on_diarizing: StageCallback | None = None,
    ) -> Transcript:
        """Manda el audio a OpenAI y arma los segmentos por hablante.

        Args:
            audio: El archivo, con su nombre neutro.
            hints: Claves del diccionario, como ``keywords[]`` (solo el modelo
                del texto las acepta).
            on_diarizing: Se llama cuando el texto ya llegó y solo falta el
                diarize (modo híbrido).

        Returns:
            La transcripción; vacía si el audio no tiene voz.

        Raises:
            TranscriptionFailedError: Si el audio no se pudo leer, dura o pesa
                de más, u OpenAI no pudo con él.
            TranscriberUnavailableError: Si OpenAI no respondió, rechazó la
                llave, no tiene saldo o ya no tiene el modelo.
        """
        try:
            decoded = await asyncio.to_thread(
                decode,
                audio.content,
                max_seconds=self._options.max_audio_seconds * _DURATION_MARGIN,
            )
        except AudioTooLongError:
            raise TranscriptionFailedError(AUDIO_LONGER_THAN_SAID, detail=_TOO_LONG) from None
        except ValueError:
            raise TranscriptionFailedError(UNREADABLE_AUDIO, detail=_UNREADABLE) from None
        try:
            encoded = await asyncio.to_thread(
                prepare, audio.content, audio.mime_type, decoded, max_bytes=MAX_UPLOAD_BYTES
            )
        except ValueError:
            detail = _DETAILS[OpenAIFailure.TOO_LARGE]
            raise TranscriptionFailedError(AUDIO_TOO_HEAVY, detail=detail) from None
        filename = Path(audio.filename).with_suffix("." + encoded.extension).name
        timeout = min(
            _MAX_REQUEST_SECONDS,
            max(
                self._options.timeout_seconds,
                decoded.duration_seconds * _LATENCY_FACTOR + _LATENCY_MARGIN_SECONDS,
            ),
        )
        file = FormFile(filename, encoded.content, encoded.mime_type)
        try:
            if self._options.mode is TranscribeMode.TEXT:
                text = await self._text(file, decoded, hints, timeout)
                return self._text_only(text, decoded, self.name)
            if self._options.mode is TranscribeMode.DIARIZE:
                diarized = await self._diarize(file, decoded)
                return self._diarize_only(diarized, decoded, self.name)
            return await self._hybrid(file, decoded, hints, timeout, on_diarizing)
        except OpenAIError as error:
            raise _translate(error) from None

    async def _hybrid(
        self,
        file: FormFile,
        decoded: DecodedAudio,
        hints: Sequence[str],
        timeout: float,
        on_diarizing: StageCallback | None,
    ) -> Transcript:
        text_task = asyncio.create_task(self._text(file, decoded, hints, timeout))
        diar_task = asyncio.create_task(self._diarize(file, decoded))
        tasks: set[asyncio.Task[Any]] = {text_task, diar_task}
        try:
            pending = set(tasks)
            while pending:
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    error = task.exception()
                    if error is None:
                        continue
                    if not isinstance(error, OpenAIError) or error.retryable:
                        raise error
                    if task is diar_task and not self._falls_back_to_text(error):
                        # El texto se descartaría: esperarlo (y pagar las
                        # ventanas que aún no salen) no sirve.
                        raise error
                if text_task in done and text_task.exception() is None and pending:
                    await _announce(on_diarizing)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        text_error = text_task.exception()
        diar_error = diar_task.exception()
        if isinstance(diar_error, OpenAIError):
            if text_error is None and self._falls_back_to_text(diar_error):
                logger.warning(
                    "El diarize no está disponible; queda sin hablantes",
                    extra={
                        "failure": str(diar_error.failure),
                        "code": diar_error.code,
                        "param": diar_error.param,
                    },
                )
                text_name = mode_name(TranscribeMode.TEXT, self._options.text_model, "")
                return self._text_only(text_task.result(), decoded, text_name)
            raise diar_error
        if isinstance(text_error, OpenAIError):
            logger.warning(
                "El texto no está disponible; queda solo el diarize",
                extra={"failure": str(text_error.failure), "code": text_error.code},
            )
            diar_name = mode_name(TranscribeMode.DIARIZE, "", self._options.diarize_model)
            return self._diarize_only(diar_task.result(), decoded, diar_name)
        text: _TextResult = text_task.result()
        diarized: _Diarized = diar_task.result()
        if not diarized.phrases:
            # El diarize no separó nada (una nota de voz corta): el texto con
            # los tiempos de sus ventanas, como en el modo «text», y no un
            # renglón de 0 a 0 s sin tiempo de habla ni lugar en la tira.
            return self._text_only(text, decoded, self.name)
        result = merge_hybrid(diarized.phrases, text.words)
        # Primero los turnos, para reunir las oraciones partidas entre
        # renglones como se verán; al mover palabras pueden quedar juntos dos
        # renglones de la misma voz, y se unen otra vez.
        turns = merge_turns(reunite_sentences(merge_turns(result.segments)))
        # merge_hybrid quita las frases que no recibieron palabras (una
        # muletilla que el texto no escribió) y reunir puede vaciar un
        # renglón: si era el único de una letra, quedaría un hueco («B, C»
        # sin «A»). Se nombran otra vez.
        labels = relabel_speakers([segment.speaker for segment in turns])
        segments = tuple(
            replace(segment, speaker=label) for segment, label in zip(turns, labels, strict=True)
        )
        logger.info(
            "Híbrido armado",
            extra={
                "matched_ratio": round(result.matched_ratio, 3),
                "orphan_words": result.orphan_words,
                "segments": len(segments),
            },
        )
        return Transcript(
            segments=segments,
            language=text.language,
            duration_seconds=diarized.duration or decoded.duration_seconds,
            engine=self.name,
        )

    def _falls_back_to_text(self, error: OpenAIError) -> bool:
        """Si con esta falla del diarize el híbrido sigue con el texto, sin hablantes."""
        return self._options.diarize_fallback == "text" and error.failure in _DIARIZE_GONE

    def _text_only(self, text: _TextResult, decoded: DecodedAudio, engine: str) -> Transcript:
        segments: list[Segment] = []
        for window in text.windows:
            joined, doubts = join_words(window.words)
            if joined:
                segments.append(Segment(_ONLY_SPEAKER, window.start, window.end, joined, doubts))
        return Transcript(tuple(segments), text.language, decoded.duration_seconds, engine)

    def _diarize_only(self, diarized: _Diarized, decoded: DecodedAudio, engine: str) -> Transcript:
        return Transcript(
            segments=merge_turns(diarized.phrases),
            language=self._options.language,
            duration_seconds=diarized.duration or decoded.duration_seconds,
            engine=engine,
        )

    async def _text(
        self, file: FormFile, decoded: DecodedAudio, hints: Sequence[str], timeout: float
    ) -> _TextResult:
        # Un audio corto va en el mismo archivo que el diarize; uno largo se
        # recodifica por ventana. Buscar silencios recorre las muestras en
        # Python: va en un hilo para no detener el ciclo (ni al diarize).
        windows = await asyncio.to_thread(silence_cuts, decoded.pcm, TEXT_WINDOW_SECONDS)
        if len(windows) == 1:
            files = [file]
        else:
            stem = Path(file.filename).stem
            files = []
            for number, (start, end) in enumerate(windows, start=1):
                piece = await asyncio.to_thread(_encode_window, decoded.pcm, start, end)
                files.append(
                    FormFile(f"{stem}-p{number}.{piece.extension}", piece.content, piece.mime_type)
                )
        replies = await _all([self._text_one(piece, hints, timeout) for piece in files])
        language = next((lang for _, _, lang in replies if lang), self._options.language)
        result = _TextResult(
            tuple(
                _Window(start, end, tuple(text_words(text, tokens or ())), tokens is not None)
                for (start, end), (text, tokens, _) in zip(windows, replies, strict=True)
            ),
            language,
        )
        _log_unrated(result)
        return result

    def _text_fields(self, keywords: Sequence[str], *, prompt: bool) -> list[tuple[str, str]]:
        options = self._options
        fields = [("model", options.text_model), ("response_format", "json")]
        if options.text_model.startswith(_KEYWORD_MODELS_PREFIX):
            fields.append(("languages[]", options.language))
        else:
            fields.append(("language", options.language))
        if prompt:
            fields.append(("prompt", TEXT_PROMPT))
        fields.append(("include[]", "logprobs"))
        fields.extend(("keywords[]", keyword) for keyword in keywords)
        return fields

    async def _text_one(
        self, file: FormFile, hints: Sequence[str], timeout: float
    ) -> tuple[str, tuple[tuple[str, float], ...] | None, str | None]:
        keywords: list[str] = []
        if self._options.text_model.startswith(_KEYWORD_MODELS_PREFIX):
            cleaned = (hint.strip()[:_MAX_KEYWORD_CHARS] for hint in hints)
            keywords = [hint for hint in cleaned if hint][: self._options.max_keywords]
        try:
            data = await self._api.post_form(
                TRANSCRIPTIONS_PATH, self._text_fields(keywords, prompt=True), file, timeout=timeout
            )
        except OpenAIError as error:
            if not (
                keywords
                and error.failure is OpenAIFailure.BAD_REQUEST
                and error.param.startswith("keywords")
            ):
                raise
            logger.warning("OpenAI rechazó las pistas", extra={"count": len(keywords)})
            data = await self._api.post_form(
                TRANSCRIPTIONS_PATH, self._text_fields((), prompt=False), file, timeout=timeout
            )
        text = data.get("text")
        return (text.strip() if isinstance(text, str) else ""), _tokens(data), _language(data)

    async def _diarize(self, file: FormFile, decoded: DecodedAudio) -> _Diarized:
        if decoded.duration_seconds <= _DIARIZE_SINGLE_MAX_SECONDS:
            raw = await self._diarize_stream(file, decoded.duration_seconds)
        else:
            raw = await self._diarize_pieces(file, decoded)
        # Sobre las frases finales (ya unidas si fue en pedazos) y antes de
        # unir turnos: un pedazo corto de una voz dudosa entre dos de otra
        # toma su letra (ADR-0007, cambios del 14/12/2026).
        smoothing = smooth_doubtful([segment for segment in raw if segment.text])
        if smoothing.pieces:
            # Solo el conteo: el diarize crudo no se guarda.
            logger.info("Pedazos de voces dudosas suavizados", extra={"pieces": smoothing.pieces})
        spoken = smoothing.phrases
        labels = relabel_speakers([segment.speaker for segment in spoken])
        phrases = tuple(
            replace(segment, speaker=label) for label, segment in zip(labels, spoken, strict=True)
        )
        return _Diarized(phrases, None)

    async def _diarize_pieces(self, file: FormFile, decoded: DecodedAudio) -> list[Segment]:
        """El diarize de un audio largo: pedazos en paralelo con traslape, unidos por tiempo."""
        cuts = await asyncio.to_thread(_diarize_cuts, decoded.pcm, decoded.duration_seconds)
        # Cada pedazo arranca DIARIZE_OVERLAP_SECONDS antes de su corte.
        spans = [(max(0.0, start - DIARIZE_OVERLAP_SECONDS), start, end) for start, end in cuts]
        stem = Path(file.filename).stem
        files: list[FormFile] = []
        for number, (begin, _, end) in enumerate(spans, start=1):
            piece = await asyncio.to_thread(_encode_window, decoded.pcm, begin, end)
            files.append(
                FormFile(f"{stem}-d{number}.{piece.extension}", piece.content, piece.mime_type)
            )
        logger.info("Diarize en pedazos", extra={"pieces": len(spans)})
        # Sin known_speaker_references: con ellas las letras salieron
        # revueltas (medido el 14/12/2026).
        replies = await _all(
            [
                self._diarize_stream(piece, end - begin)
                for piece, (begin, _, end) in zip(files, spans, strict=True)
            ]
        )
        return list(
            stitch_pieces(
                [
                    DiarizedPiece(begin, start - begin, tuple(reply))
                    for (begin, start, _), reply in zip(spans, replies, strict=True)
                ]
            )
        )

    async def _diarize_stream(self, file: FormFile, seconds: float) -> list[Segment]:
        """Una petición del diarize en stream: sus frases, con las letras y tiempos que puso."""
        if seconds > DIARIZE_MAX_SECONDS:
            logger.warning(
                "Un pedazo del diarize pasa del tope", extra={"seconds": round(seconds, 1)}
            )
            raise TranscriptionFailedError(SPEAKERS_FAILED, detail=_DIARIZE_TOO_LONG)
        fields = [
            ("model", self._options.diarize_model),
            ("response_format", "diarized_json"),
            # Arriba de 30 s es obligatorio (medido). Sin prompt: este modelo lo rechaza.
            ("chunking_strategy", "auto"),
            ("language", self._options.language),
            ("stream", "true"),
        ]
        deadline = seconds * _STREAM_LATENCY_FACTOR + _STREAM_MARGIN_SECONDS
        phrases: list[Segment] = []
        done = False
        try:
            events = self._api.stream_form(TRANSCRIPTIONS_PATH, fields, file, deadline=deadline)
            async with aclosing(events) as stream:
                async for event in stream:
                    kind = event.get("type")
                    if kind == _SEGMENT_EVENT:
                        phrases.append(_phrase(event))
                    elif kind == _DONE_EVENT:
                        done = True
        except OpenAIError as error:
            if _too_long(error, seconds):
                logger.warning(
                    "OpenAI rechazó la duración de un pedazo del diarize",
                    extra={"seconds": round(seconds, 1), "code": error.code},
                )
                raise TranscriptionFailedError(SPEAKERS_FAILED, detail=_DIARIZE_TOO_LONG) from None
            raise
        if not done:
            # El flujo se cerró antes de terminar: faltaría el final de la llamada.
            raise OpenAIError(OpenAIFailure.BAD_RESPONSE)
        return phrases


def _too_long(error: OpenAIError, seconds: float) -> bool:
    """Si el diarize rechazó lo mandado por largo (el 400 grabado de 1510 s).

    Ese 400 trae ``invalid_value`` y ningún ``param``, pero el mismo código
    sale por otras cosas (un parámetro rechazado), y el mensaje no se lee
    (``adapters/openai/client.py``): solo cuenta como duración si además lo
    mandado roza el tope (``_DIARIZE_NEAR_MAX_SECONDS``).
    """
    return (
        error.failure is OpenAIFailure.BAD_REQUEST
        and error.code == _INVALID_VALUE
        and not error.param
        and seconds >= _DIARIZE_NEAR_MAX_SECONDS
    )


def _log_unrated(text: _TextResult) -> None:
    """Avisa cuántas palabras quedaron sin seguridad (no se pueden marcar como dudosas).

    Solo conteos: cuántas palabras hay, cuántas no tienen seguridad y
    cuántas ventanas no trajeron logprobs. Sirve para saber, con llamadas
    reales, por qué una llamada sale sin ninguna duda (VERIFICAR, 14/12/2026).
    """
    words = text.words
    unrated = sum(1 for word in words if word.probability is None)
    if not unrated:
        return
    logger.warning(
        "Palabras sin seguridad",
        extra={
            "words": len(words),
            "unrated": unrated,
            "windows_without_logprobs": sum(
                1 for window in text.windows if window.words and not window.rated
            ),
        },
    )


def _encode_window(pcm: bytes, start: float, end: float) -> EncodedAudio:
    """El MP3 de una ventana (corta y codifica en el mismo hilo)."""
    return encode_mp3(slice_pcm(pcm, start, end))


def _diarize_cuts(pcm: bytes, duration: float) -> list[tuple[float, float]]:
    """Los cortes del diarize: ceil(duración / DIARIZE_PIECE_SECONDS) pedazos parejos, en silencios.

    Args:
        pcm: Muestras como las da ``decode``.
        duration: Lo que dura.

    Returns:
        Pares (inicio, fin) en segundos, seguidos y sin huecos.
    """
    count = math.ceil(duration / DIARIZE_PIECE_SECONDS)
    return silence_cuts(pcm, duration / count + _DIARIZE_CUT_SLACK_SECONDS)


def _phrase(event: dict[str, Any]) -> Segment:
    """La frase de un evento ``transcript.text.segment`` (sin espacios de más)."""
    try:
        return Segment(
            str(event["speaker"]),
            float(event["start"]),
            float(event["end"]),
            str(event["text"]).strip(),
        )
    except (KeyError, TypeError, ValueError):
        raise OpenAIError(OpenAIFailure.BAD_RESPONSE) from None


async def _announce(on_diarizing: StageCallback | None) -> None:
    """Avisa la etapa «Separando hablantes»; un error al avisar no detiene nada."""
    if on_diarizing is None:
        return
    try:
        await on_diarizing()
    except Exception:
        # El aviso es opcional: la transcripción sigue aunque no se anote la etapa.
        logger.warning("No se pudo avisar que faltan los hablantes")
