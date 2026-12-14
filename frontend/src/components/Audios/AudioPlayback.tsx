/**
 * El reproductor de un audio y su texto por hablante (maqueta aprobada el
 * 09/12/2026): botón, onda con la línea de dónde va y el tiempo; debajo, un
 * renglón por frase con su tiempo, su hablante (un color por hablante) y lo
 * que dijo.
 *
 * - Tocar un renglón (o su tiempo) lo reproduce desde ahí. Si se está
 *   seleccionando texto para copiarlo, no brinca.
 * - El renglón que suena se marca y la lista lo sigue sola, dentro de su
 *   propia caja (la página no se mueve). Si la persona mueve la lista con la
 *   rueda o el dedo, se deja de seguir un rato (`FOLLOW_PAUSE_MS`).
 * - La onda es también la barra para moverse: con clic, o con las flechas
 *   del teclado (±5 s), Inicio y Fin.
 * - El archivo se pide solo al dar «Reproducir» (`preload="none"`): abrir un
 *   audio no cuenta como escucharlo en la bitácora (`audio.played`).
 * - Si el archivo ya se borró por antigüedad (`playable` falso), el texto
 *   sigue aquí y se dice por qué no se puede escuchar.
 * - F4: las palabras del diccionario que se dijeron van resaltadas con el
 *   color de su tema y, al pasar el ratón, dicen qué significan («el pollo
 *   = Cocaína · Narcotráfico»); en la onda, una cuenta de color marca el
 *   segundo de cada hallazgo. Tocar un hallazgo del análisis
 *   (`PlaybackHandle.jumpTo`) lleva el audio a ese segundo y el texto a su
 *   renglón, que destella.
 *
 * Whisper no separa hablantes: todo sale como «Hablante A». No se promete
 * separarlos.
 *
 * No hace: no pide el texto ni el análisis (los recibe) ni cambia el audio.
 */
import {
  type CSSProperties,
  forwardRef,
  Fragment,
  type KeyboardEvent,
  memo,
  type MouseEvent,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
} from 'react';

import {
  type Audio,
  type AudioStatus,
  audioFileUrl,
  type Finding,
  type Segment,
} from '../../services/audios';
import { findingsBySegment, highlightParts, markTitle, topicStyle } from '../../ui/analysis';
import {
  formatSeconds,
  segmentAt,
  speakerColor,
  transcriptText,
  waveHeights,
} from '../../ui/audios';
import { copyText } from '../../ui/copyText';
import { prefersReducedMotion } from '../../ui/motion';
import { AUDIO_TEXTS } from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { Icon } from '../ui/Icon';

/** Rayitas de la onda (las de la maqueta caben en 900 px sin amontonarse). */
const WAVE_BARS = 96;
/** Cuánto se mueve con las flechas del teclado sobre la onda. */
const SEEK_STEP_SECONDS = 5;
/** Cuánto se mueve con Re Pág y Av Pág. */
const SEEK_PAGE_SECONDS = 30;
/**
 * Cada cuánto se redibuja el tiempo mientras suena (unas 10 veces por
 * segundo: la línea avanza suave sin redibujar en cada cuadro).
 */
const TIME_STEP_SECONDS = 0.1;
/** Cuánto se deja de seguir el renglón que suena después de mover la lista a mano. */
const FOLLOW_PAUSE_MS = 4000;
/** El renglón que suena queda a un tercio de la caja (se ve lo que viene). */
const FOLLOW_OFFSET = 1 / 3;
/** Cuánto dura el aviso «Copiado». */
const COPIED_MS = 2000;
const PERCENT = 100;

/** Sin hallazgos en un renglón (la misma lista siempre, para que `memo` no redibuje). */
const NO_FINDINGS: readonly Finding[] = [];

/** El texto de un renglón con sus hallazgos resaltados del color de su tema. */
function SegmentText({ text, findings }: { text: string; findings: readonly Finding[] }) {
  if (findings.length === 0) return <>{text}</>;
  return (
    <>
      {highlightParts(text, findings).map((part, index) =>
        part.finding ? (
          <mark
            // Los pedazos no cambian de orden: su posición es su llave.
            key={index}
            className="tr-mark"
            style={topicStyle(part.finding.color)}
            data-clave={markTitle(part.finding)}
          >
            {part.text}
          </mark>
        ) : (
          <Fragment key={index}>{part.text}</Fragment>
        ),
      )}
    </>
  );
}

/** Lo que se le puede pedir al reproductor desde afuera (el panel del análisis). */
export interface PlaybackHandle {
  /**
   * Lleva el audio a ese segundo (sin reproducir) y el texto a su renglón,
   * que destella.
   */
  jumpTo: (segment: number, seconds: number) => void;
}

/** Hace destellar un renglón (vuelve a empezar si ya destellaba). */
function flash(row: HTMLElement): void {
  row.classList.remove('flash');
  // Medirlo obliga al navegador a aplicar el cambio: sin esto, la animación
  // no vuelve a empezar al tocar dos veces el mismo hallazgo.
  row.getBoundingClientRect();
  row.classList.add('flash');
  row.addEventListener(
    'animationend',
    () => {
      row.classList.remove('flash');
    },
    { once: true },
  );
}

interface SegmentRowProps {
  segment: Segment;
  findings: readonly Finding[];
  active: boolean;
  playable: boolean;
  onListen: (seconds: number) => void;
}

/** Un renglón del texto. Memo: mientras suena solo se redibujan los que cambian de marca. */
const SegmentRow = memo(function SegmentRow({
  segment,
  findings,
  active,
  playable,
  onListen,
}: SegmentRowProps) {
  const time = formatSeconds(segment.start);
  return (
    <li
      className="tr-seg"
      data-playable={playable || undefined}
      aria-current={active ? 'true' : undefined}
      onClick={() => {
        if (!playable) return;
        // Al seleccionar texto para copiarlo no se brinca el audio.
        if ((window.getSelection()?.toString() ?? '') !== '') return;
        onListen(segment.start);
      }}
    >
      {playable ? (
        <button
          type="button"
          className="tr-seg-time"
          aria-label={AUDIO_TEXTS.listenFrom(time)}
          title={AUDIO_TEXTS.listenFrom(time)}
          onClick={(event) => {
            event.stopPropagation();
            onListen(segment.start);
          }}
        >
          {time}
        </button>
      ) : (
        <span className="tr-seg-time">{time}</span>
      )}
      <span className="tr-speaker">
        <span
          aria-hidden="true"
          className="color-3d"
          style={{ '--color-3d': speakerColor(segment.speaker) } as CSSProperties}
        />
        {AUDIO_TEXTS.speaker(segment.speaker)}
      </span>
      <p>
        <SegmentText text={segment.text} findings={findings} />
      </p>
    </li>
  );
});

function CopyButton({ segments }: { segments: readonly Segment[] }) {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle');
  useEffect(() => {
    if (state === 'idle') return;
    const timer = window.setTimeout(() => {
      setState('idle');
    }, COPIED_MS);
    return () => {
      window.clearTimeout(timer);
    };
  }, [state]);
  let label: string = AUDIO_TEXTS.copy;
  if (state === 'copied') label = AUDIO_TEXTS.copied;
  if (state === 'failed') label = AUDIO_TEXTS.copyFailed;
  return (
    <HudButton
      size="sm"
      variant="ghost"
      className="tr-btn"
      aria-live="polite"
      onClick={() => {
        void copyText(transcriptText(segments)).then((copied) => {
          setState(copied ? 'copied' : 'failed');
        });
      }}
    >
      <Icon name={state === 'copied' ? 'check' : 'content_copy'} />
      {label}
    </HudButton>
  );
}

/** Lo que va donde iría el texto mientras no lo hay. */
function waitingNote(status: AudioStatus): string | null {
  if (status === 'queued') return AUDIO_TEXTS.queuedNote;
  if (status === 'transcribing') return AUDIO_TEXTS.transcribingNote;
  // F7: el texto ya llegó, pero se guarda junto con los hablantes.
  if (status === 'diarizing') return AUDIO_TEXTS.diarizingNote;
  // Ya transcrito: el texto llega con la siguiente vuelta de la lista.
  if (status === 'analyzing') return AUDIO_TEXTS.analyzingNote;
  return null;
}

interface AudioPlaybackProps {
  audio: Audio;
  segments: readonly Segment[];
  /** La etapa que se muestra (la del servidor o la del aviso en vivo). */
  status: AudioStatus;
  /** Días que se guarda el archivo (`audios/limits`), para explicar por qué ya no está. */
  retentionDays: number | undefined;
  /** Las palabras del diccionario que se dijeron (vacío si no hay análisis). */
  findings?: readonly Finding[];
}

export const AudioPlayback = forwardRef<PlaybackHandle, AudioPlaybackProps>(function AudioPlayback(
  { audio, segments, status, retentionDays, findings = NO_FINDINGS },
  ref,
) {
  const media = useRef<HTMLAudioElement>(null);
  const list = useRef<HTMLOListElement>(null);
  const movedByHand = useRef(0);
  const [playing, setPlaying] = useState(false);
  const [current, setCurrent] = useState(0);
  const [fileError, setFileError] = useState(false);
  const total = audio.durationSeconds;
  const playable = audio.playable && !fileError;
  const currentIndex = useMemo(() => segmentAt(segments, current), [segments, current]);
  const bySegment = useMemo(() => findingsBySegment(findings), [findings]);
  const heights = useMemo(
    () => waveHeights(segments, total, WAVE_BARS, audio.id),
    [segments, total, audio.id],
  );
  const speakers = useMemo(
    () => [...new Set(segments.map((segment) => segment.speaker))],
    [segments],
  );

  // Mientras suena, el tiempo se lee del reproductor unas 10 veces por segundo.
  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    const tick = () => {
      const element = media.current;
      if (element) {
        const seconds = element.currentTime;
        setCurrent((previous) =>
          Math.abs(seconds - previous) >= TIME_STEP_SECONDS ? seconds : previous,
        );
      }
      frame = window.requestAnimationFrame(tick);
    };
    frame = window.requestAnimationFrame(tick);
    return () => {
      window.cancelAnimationFrame(frame);
    };
  }, [playing]);

  // La lista sigue al renglón que suena, dentro de su caja.
  useEffect(() => {
    const box = list.current;
    if (!playing || currentIndex < 0 || !box) return;
    if (Date.now() - movedByHand.current < FOLLOW_PAUSE_MS) return;
    const row = box.children[currentIndex];
    if (!(row instanceof HTMLElement)) return;
    const visible =
      row.offsetTop >= box.scrollTop &&
      row.offsetTop + row.offsetHeight <= box.scrollTop + box.clientHeight;
    if (visible && row.offsetTop - box.scrollTop <= box.clientHeight * (1 - FOLLOW_OFFSET)) return;
    const top = Math.max(0, row.offsetTop - box.clientHeight * FOLLOW_OFFSET);
    // jsdom (las pruebas) no tiene `scrollTo` en los elementos.
    if (typeof box.scrollTo === 'function') {
      box.scrollTo({ top, behavior: prefersReducedMotion() ? 'auto' : 'smooth' });
    } else {
      box.scrollTop = top;
    }
  }, [currentIndex, playing]);

  const start = useCallback(() => {
    const element = media.current;
    if (!element) return;
    element.play().catch((error: unknown) => {
      // Pausar antes de que empiece no es una falla.
      if (error instanceof DOMException && error.name === 'AbortError') return;
      setFileError(true);
      setPlaying(false);
    });
  }, []);

  const seek = useCallback(
    (seconds: number) => {
      const clamped = Math.min(Math.max(0, seconds), total);
      setCurrent(clamped);
      // Sin el archivo cargado todavía, el navegador guarda la posición y
      // empieza desde ahí al reproducir.
      if (media.current) media.current.currentTime = clamped;
    },
    [total],
  );

  const listen = useCallback(
    (seconds: number) => {
      seek(seconds);
      start();
    },
    [seek, start],
  );

  useImperativeHandle(
    ref,
    () => ({
      jumpTo: (segment, seconds) => {
        seek(seconds);
        const row = list.current?.children[segment];
        if (!(row instanceof HTMLElement)) return;
        // `nearest` mueve lo justo: la caja del texto y, en el celular (el
        // análisis va debajo), también la página hasta el renglón. jsdom
        // (las pruebas) no tiene `scrollIntoView`.
        if (typeof row.scrollIntoView === 'function') {
          row.scrollIntoView({
            block: 'nearest',
            behavior: prefersReducedMotion() ? 'auto' : 'smooth',
          });
        }
        flash(row);
      },
    }),
    [seek],
  );

  const onWaveClick = (event: MouseEvent<HTMLDivElement>) => {
    if (!playable || total <= 0) return;
    const box = event.currentTarget.getBoundingClientRect();
    if (box.width <= 0) return;
    seek(((event.clientX - box.left) / box.width) * total);
  };

  const onWaveKey = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!playable) return;
    const moves: Partial<Record<string, number>> = {
      ArrowRight: current + SEEK_STEP_SECONDS,
      ArrowUp: current + SEEK_STEP_SECONDS,
      ArrowLeft: current - SEEK_STEP_SECONDS,
      ArrowDown: current - SEEK_STEP_SECONDS,
      PageUp: current + SEEK_PAGE_SECONDS,
      PageDown: current - SEEK_PAGE_SECONDS,
      Home: 0,
      End: total,
    };
    const target = moves[event.key];
    if (target === undefined) return;
    event.preventDefault();
    seek(target);
  };

  const progress = total > 0 ? Math.min(1, current / total) : 0;
  const reached = Math.round(progress * WAVE_BARS);
  // Mientras se analiza, el texto ya está transcrito: se muestra (sin marcas
  // todavía). Sin texto aún, se avisa en qué va.
  const textReady = status === 'done' || status === 'analyzing';
  const showText = textReady && segments.length > 0;
  const note = status === 'done' || showText ? null : waitingNote(status);

  return (
    <div className="tr-playback">
      {audio.playable && (
        <audio
          ref={media}
          preload="none"
          src={audioFileUrl(audio.id)}
          onPlay={() => {
            setPlaying(true);
          }}
          onPause={() => {
            setPlaying(false);
          }}
          onEnded={() => {
            setPlaying(false);
            setCurrent(total);
          }}
          onSeeked={(event) => {
            setCurrent(event.currentTarget.currentTime);
          }}
          onError={() => {
            setFileError(true);
            setPlaying(false);
          }}
        />
      )}
      <div className="tr-player">
        <button
          type="button"
          className="hud-icon-btn tr-play"
          aria-label={playing ? AUDIO_TEXTS.pause : AUDIO_TEXTS.play}
          title={playing ? AUDIO_TEXTS.pause : AUDIO_TEXTS.play}
          disabled={!playable}
          onClick={() => {
            if (playing) media.current?.pause();
            else start();
          }}
        >
          <Icon name={playing ? 'pause' : 'play_arrow'} />
        </button>
        <div
          className="tr-wave"
          role="slider"
          tabIndex={playable ? 0 : -1}
          aria-label={AUDIO_TEXTS.seekLabel}
          aria-valuemin={0}
          aria-valuemax={Math.round(total)}
          aria-valuenow={Math.round(current)}
          aria-valuetext={AUDIO_TEXTS.seekValue(formatSeconds(current), formatSeconds(total))}
          aria-disabled={!playable || undefined}
          onClick={onWaveClick}
          onKeyDown={onWaveKey}
        >
          <div className="tr-wave-bars" aria-hidden="true">
            {heights.map((height, index) => (
              <i
                // Las rayitas no cambian de lugar: su posición es su llave.
                key={index}
                className={index < reached ? 'on' : undefined}
                style={{ height: `${String(Math.round(height * PERCENT))}%` }}
              />
            ))}
          </div>
          <div
            className="tr-head-line"
            aria-hidden="true"
            style={{ left: `${String(progress * PERCENT)}%` }}
          />
          {total > 0 &&
            findings.map((finding, index) => (
              <span
                // Los hallazgos no cambian de orden: su posición es su llave.
                key={index}
                aria-hidden="true"
                className="color-3d tr-pin"
                style={{
                  ...topicStyle(finding.color),
                  left: `${String(Math.min(1, finding.seconds / total) * PERCENT)}%`,
                }}
              />
            ))}
        </div>
        <div className="tr-time">
          {formatSeconds(current)} <small>/ {formatSeconds(total)}</small>
        </div>
      </div>
      {!audio.playable && retentionDays !== undefined && (
        <p className="tr-banner" role="note">
          <Icon name="history" />
          <span>{AUDIO_TEXTS.gone(retentionDays)}</span>
        </p>
      )}
      {audio.playable && fileError && (
        <p className="tr-banner tr-banner--falla" role="alert">
          <Icon name="warning" />
          <span>{AUDIO_TEXTS.fileError}</span>
        </p>
      )}
      {showText && (
        <div className="tr-transcript-bar">
          <ul className="tr-speakers" aria-label={AUDIO_TEXTS.speakersLabel}>
            {speakers.map((speaker) => (
              <li key={speaker} className="tr-speaker">
                <span
                  aria-hidden="true"
                  className="color-3d"
                  style={{ '--color-3d': speakerColor(speaker) } as CSSProperties}
                />
                {AUDIO_TEXTS.speaker(speaker)}
              </li>
            ))}
          </ul>
          <CopyButton segments={segments} />
        </div>
      )}
      {showText && (
        <ol
          ref={list}
          className="tr-transcript"
          aria-label={AUDIO_TEXTS.transcriptLabel}
          onWheel={() => {
            movedByHand.current = Date.now();
          }}
          onTouchMove={() => {
            movedByHand.current = Date.now();
          }}
        >
          {segments.map((segment, index) => (
            <SegmentRow
              // Los renglones no cambian de orden: su posición es su llave.
              key={index}
              segment={segment}
              findings={bySegment.get(index) ?? NO_FINDINGS}
              active={index === currentIndex}
              playable={playable}
              onListen={listen}
            />
          ))}
        </ol>
      )}
      {status === 'done' && segments.length === 0 && (
        <p className="tr-transcript-nota">{AUDIO_TEXTS.noSpeech}</p>
      )}
      {note && <p className="tr-transcript-nota">{note}</p>}
    </div>
  );
});
