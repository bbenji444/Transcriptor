/**
 * El reproductor de un audio y su texto por hablante (maqueta aprobada el
 * 09/12/2026): botón, onda con la línea de dónde va y el tiempo; debajo, un
 * renglón por frase con su tiempo, su hablante (un color por hablante) y lo
 * que dijo.
 *
 * - Tocar un renglón (o su tiempo) lo reproduce desde ahí. Si se está
 *   seleccionando texto para copiarlo, no brinca.
 * - El renglón que suena se marca y la lista lo sigue sola, dentro de su
 *   propia caja (la página no se mueve).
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
 * - F7: arriba del texto, la leyenda de los hablantes (`SpeakerLegend`:
 *   color, papel, apodo y cuánto habla cada uno); debajo de la onda, una
 *   tira con los turnos de cada uno. Cada renglón lleva el color de su
 *   hablante a la izquierda y, si sigue hablando el mismo, no repite su
 *   nombre. Las palabras de las que el motor no estaba seguro van
 *   subrayadas con puntos y dicen qué tan seguro estaba.
 *
 * - F7: la primera vez que aparece el texto, sus renglones entran
 *   escalonados y las rayitas de la onda crecen (auditoría 3.4; quieto con
 *   «reducir movimiento»).
 * - F7: mientras se vuelve a transcribir (`redoPending`), se sigue viendo y
 *   escuchando la transcripción anterior.
 * - F7, parte 2: con `correction` (la dueña o un superusuario), cada
 *   renglón lleva su lápiz para corregirlo ahí mismo (`SegmentCorrection`):
 *   aparece al pasar el ratón o con el foco, y siempre en pantallas táctiles
 *   o angostas. Se corrige un renglón a la vez; mientras, un clic en él no
 *   mueve el audio, pero el reproductor sigue sirviendo para escuchar. El
 *   renglón corregido lleva «Corregido a mano», «Ver original» y «Restaurar
 *   original». Sin `correction` (solo lectura) no hay lápiz ni «Restaurar».
 *   Con `correction`, la leyenda deja además unir dos letras de una vez
 *   (`SpeakerMerge`, ADR-0008); mientras se corrige un renglón, no.
 *
 * - Rediseño (16/12/2026, al estilo de Fireflies): arriba del texto, un
 *   buscador y los filtros «Todo · Dudosas · Corregidas · Con hallazgo»
 *   (los renglones que no entran se esconden, no se quitan: la lista y sus
 *   posiciones no cambian); el reproductor va abajo, fijo, con «−10 s»,
 *   «+10 s» y la velocidad; el renglón que suena lleva una línea que avanza
 *   mientras se dice. Con `speakersOutside` la leyenda de los hablantes la
 *   dibuja quien lo usa (en las notas) y se le avisa si se está corrigiendo
 *   un renglón (`onEditingChange`), para apagar «Unir letras».
 *
 * - F8, lectura sincronizada (ADR-0010): mientras suena, el renglón por el
 *   que va la lectura queda centrado y resaltado, con quién habla siempre a
 *   la vista; los ya dichos se atenúan y los que vienen quedan a media luz.
 *   Sus palabras se van encendiendo con un avance estimado
 *   (`ui/wordTiming.ts`: solo hay tiempos por renglón). Si la persona mueve
 *   la lista (rueda, dedo, barra o teclado), se deja de seguir hasta que
 *   toque «Volver a seguir», salte a un renglón o vuelva a reproducir. No
 *   hay modo lectura mientras se corrige, se busca o se filtra, ni en pausa.
 *
 * Separan hablantes los motores en la nube (OpenAI, AssemblyAI y
 * ElevenLabs); Whisper local no: con él todo sale como «Hablante A».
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

import { useOriginalPanel } from '../../hooks/useOriginalPanel';
import {
  type Audio,
  type AudioStatus,
  audioFileUrl,
  type Doubt,
  type Finding,
  type Segment,
  type SpeakerProfile,
} from '../../services/audios';
import { findingsBySegment, highlightParts, markTitle, topicStyle } from '../../ui/analysis';
import {
  formatSeconds,
  segmentAt,
  segmentStarted,
  speakerColor,
  speakerStrips,
  transcriptText,
  waveHeights,
} from '../../ui/audios';
import { copyText } from '../../ui/copyText';
import { allowedSpeakers } from '../../ui/corrections';
import { doubtPercent, speakerTitle } from '../../ui/insight';
import { useSpeakerNames } from '../../ui/speakerNames';
import { saidLength } from '../../ui/wordTiming';
import { easeOutExpo, prefersReducedMotion } from '../../ui/motion';
import { highlightSearch, plainText } from '../../ui/searchHighlight';
import { AUDIO_TEXTS, CORRECTION_TEXTS, INSIGHT_TEXTS } from '../../ui/texts';
import { StateNotice } from '../StateNotice';
import { HudButton } from '../ui/HudButton';
import { HudSegmented } from '../ui/HudSegmented';
import { Icon } from '../ui/Icon';
import { EditButton, EditedExtras, EditedTag, SegmentEditor } from './SegmentCorrection';
import { JoinControls, JoinedTag } from './SegmentJoin';
import { SpeakerLegend } from './SpeakerLegend';
import { SpeakerMerge } from './SpeakerMerge';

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
/**
 * Cuánto puede faltar para el centro sin que la lista se mueva (px): evita
 * un desplazamiento de nada cuando el renglón ya está en su lugar.
 */
const FOLLOW_SLACK_PX = 2;
/** Lo que tarda el texto en deslizarse al renglón siguiente (el de la maqueta). */
const GLIDE_MS = 900;
/** Las teclas que mueven la lista (y sueltan el seguimiento). */
const SCROLL_KEYS: ReadonlySet<string> = new Set([
  'ArrowUp',
  'ArrowDown',
  'PageUp',
  'PageDown',
  'Home',
  'End',
]);
/** Cuánto dura el aviso «Copiado». */
const COPIED_MS = 2000;
const PERCENT = 100;
/** El centro de una rayita de la onda, medido en rayitas. */
const HALF = 0.5;
/** Cuánto brincan «−10 s» y «+10 s» (lo mismo que Fireflies y los reproductores de podcast). */
const SKIP_SECONDS = 10;
/** Las velocidades que se ofrecen, en orden; el botón pasa a la siguiente. */
const SPEEDS = [1, 1.25, 1.5, 2] as const;

/** Qué renglones se ven (rediseño del 16/12/2026). */
type LineFilter = 'all' | 'doubts' | 'edited' | 'findings';

/** Sin hallazgos en un renglón (la misma lista siempre, para que `memo` no redibuje). */
const NO_FINDINGS: readonly Finding[] = [];
/** Sin lo que dijo la IA de los hablantes (sin análisis de la IA). */
const NO_PROFILES: ReadonlyMap<string, SpeakerProfile> = new Map();

/** Dónde empieza cada pedazo de un texto partido, contando desde `from`. */
function startsOf(pieces: readonly string[], from: number): number[] {
  const starts: number[] = [];
  let position = from;
  for (const piece of pieces) {
    starts.push(position);
    position += piece.length;
  }
  return starts;
}

/**
 * Las palabras de un pedazo del renglón por el que va la lectura (F8): cada
 * una en su caja, encendida si ya se dijo. Los espacios quedan como texto,
 * para que copiar dé lo mismo que sin lectura.
 */
function Words({ text, offset, said }: { text: string; offset: number; said: number }) {
  const tokens = text.split(/(\s+)/);
  const starts = startsOf(tokens, offset);
  return (
    <>
      {tokens.map((token, index) => {
        if (token === '' || /^\s+$/.test(token)) return token;
        return (
          // Las palabras no cambian de orden: su posición es su llave.
          <span key={index} className={(starts[index] ?? 0) < said ? 'tr-pal is-dicha' : 'tr-pal'}>
            {token}
          </span>
        );
      })}
    </>
  );
}

/**
 * Un pedazo que el motor escribió con poca seguridad: subrayado con puntos.
 * El `title` no sale con el dedo ni lo lee un lector de pantalla: la duda y
 * su porcentaje van también en texto oculto, junto a la palabra.
 */
function DoubtText({
  text,
  doubt,
  offset,
  said,
}: {
  text: string;
  doubt: Doubt | undefined;
  /** Dónde empieza este pedazo dentro del renglón. */
  offset: number;
  /** Hasta dónde del renglón ya se dijo, o `null` fuera de la lectura. */
  said: number | null;
}) {
  const content = said === null ? text : <Words text={text} offset={offset} said={said} />;
  if (!doubt) return <>{content}</>;
  const percent = doubtPercent(doubt);
  return (
    <>
      <span className="tr-duda" title={INSIGHT_TEXTS.doubt(percent)}>
        {content}
      </span>
      <span className="sr-only">{INSIGHT_TEXTS.doubtSr(percent)}</span>
    </>
  );
}

/**
 * El texto de un renglón con sus hallazgos resaltados del color de su tema
 * y sus palabras dudosas subrayadas (una duda puede ir dentro de un
 * hallazgo).
 */
function SegmentText({
  text,
  findings,
  doubts,
  said,
}: {
  text: string;
  findings: readonly Finding[];
  doubts: readonly Doubt[];
  /** Hasta dónde ya se dijo (lectura sincronizada), o `null` fuera de ella. */
  said: number | null;
}) {
  if (findings.length === 0 && doubts.length === 0) {
    return said === null ? <>{text}</> : <Words text={text} offset={0} said={said} />;
  }
  const parts = highlightParts(text, findings, doubts);
  const starts = startsOf(
    parts.map((part) => part.text),
    0,
  );
  return (
    <>
      {parts.map((part, index) => {
        const offset = starts[index] ?? 0;
        return part.finding ? (
          <mark
            // Los pedazos no cambian de orden: su posición es su llave.
            key={index}
            className="tr-mark"
            style={topicStyle(part.finding.color)}
            data-clave={markTitle(part.finding)}
          >
            <DoubtText text={part.text} doubt={part.doubt} offset={offset} said={said} />
          </mark>
        ) : (
          <Fragment key={index}>
            <DoubtText text={part.text} doubt={part.doubt} offset={offset} said={said} />
          </Fragment>
        );
      })}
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

/**
 * Hasta qué renglón se escalona la entrada del texto: los de más abajo
 * entran con el mismo retraso que este (auditoría 3.4).
 */
const STAGGER_ROWS = 16;
/**
 * Cuándo se quita la entrada escalonada aunque no haya avisado el último
 * renglón (sin animaciones no avisa): el último empieza a los 16 × 30 +
 * 120 ms y dura 360 ms (`tr-seg-in` en transcriptor.css), unos 960 ms.
 */
const ENTERING_MAX_MS = 1000;

/**
 * Cuánto dura la marca de «recién guardado» (la entrada suave del texto
 * corregido, 180 ms en transcriptor.css, con margen).
 */
const SAVED_MS = 400;

/** La corrección a mano de los renglones (F7, parte 2). */
export interface CorrectionOptions {
  /** Por qué no se puede corregir ahora (el lápiz apagado lo dice), o `null`. */
  lockedReason: string | null;
  /** Se guardó una corrección o se restauró un original en ese renglón. */
  onCorrected: (position: number) => void;
  /** Se unió un renglón con el siguiente (`removed`) o se separó (`added`); F8. */
  onJoined?: (position: number, change: 'removed' | 'added') => void;
}

interface SegmentRowProps {
  audioId: number;
  segment: Segment;
  findings: readonly Finding[];
  active: boolean;
  playable: boolean;
  /** Habla el mismo que en el renglón anterior: no se repite su nombre. */
  continues: boolean;
  /** «A · Quien llama» o «Hablante A» (`speakerTitle`). */
  title: string;
  /** Su posición, para escalonar la entrada. */
  index: number;
  onListen: (seconds: number) => void;
  /** Si lleva el lápiz (quien puede corregir); sin él, solo lectura. */
  correctable: boolean;
  /** Por qué no se puede corregir ahora, o `null`. */
  lockedReason: string | null;
  /** Se está corrigiendo este renglón. */
  editing: boolean;
  /** Se acaba de guardar: el texto entra suave. */
  justSaved: boolean;
  /** Los hablantes que se aceptan al corregir (`allowedSpeakers`). */
  speakers: readonly string[];
  profiles: ReadonlyMap<string, SpeakerProfile>;
  onEdit: (index: number) => void;
  onEditDone: (index: number, saved: boolean) => void;
  onCorrected: (position: number) => void;
  /** Al restaurar el original: el foco regresa a su lápiz. */
  onRestored: (position: number) => void;
  /** El renglón que le sigue (para «Unir con el siguiente»), o `undefined` en el último. */
  next: Segment | undefined;
  onJoined: (position: number, change: 'removed' | 'added') => void;
  /** No entra en la búsqueda o el filtro: se esconde (sigue en la lista). */
  hidden: boolean;
  /** Cuánto lleva dicho del renglón que suena (0 a 1); 0 en los demás. */
  progress: number;
  /**
   * Hasta qué carácter ya se dijo, en el renglón por el que va la lectura
   * sincronizada (F8); `null` en los demás y fuera de la lectura.
   */
  said: number | null;
  /** «Cabina»: si es el renglón que va al frente del escenario. */
  focus?: boolean;
}

/** Un renglón del texto. Memo: mientras suena solo se redibujan los que cambian de marca. */
const SegmentRow = memo(function SegmentRow({
  segment,
  findings,
  active,
  playable,
  continues,
  title,
  index,
  onListen,
  audioId,
  correctable,
  lockedReason,
  editing,
  justSaved,
  speakers,
  profiles,
  onEdit,
  onEditDone,
  onCorrected,
  onRestored,
  next,
  onJoined,
  hidden,
  progress,
  said,
  focus = false,
}: SegmentRowProps) {
  const time = formatSeconds(segment.start);
  // El bloque del original lo abren la etiqueta y «Ver original».
  const original = useOriginalPanel();
  const color = speakerColor(segment.speaker);
  const classes = [
    'tr-seg',
    continues && 'tr-seg--sigue',
    correctable && 'tr-seg--corregible',
    editing && 'tr-seg--editando',
    justSaved && 'tr-seg--guardado',
    hidden && 'tr-seg--fuera',
  ]
    .filter(Boolean)
    .join(' ');
  const timeCell = playable ? (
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
  );
  const spoken = (
    <p>
      <SegmentText text={segment.text} findings={findings} doubts={segment.doubts} said={said} />
    </p>
  );
  return (
    <li
      className={classes}
      style={
        {
          '--hab': color,
          '--i': Math.min(index, STAGGER_ROWS),
          '--avance': active ? progress : 0,
        } as CSSProperties
      }
      data-playable={playable || undefined}
      data-lee={said !== null || undefined}
      data-foco={focus || undefined}
      aria-current={active ? 'true' : undefined}
      onClick={() => {
        // Mientras se corrige, un clic en el renglón no mueve el audio.
        if (!playable || editing) return;
        // Al seleccionar texto para copiarlo no se brinca el audio.
        if ((window.getSelection()?.toString() ?? '') !== '') return;
        onListen(segment.start);
      }}
    >
      {timeCell}
      {/* F8 (rediseño): quién habla va arriba de lo que dice, con las
          etiquetas «Corregido a mano» y «Unido a mano» a su lado. */}
      <span className="tr-seg-cabeza">
        {!editing && (
          <span className="tr-speaker">
            <span
              aria-hidden="true"
              className="color-3d"
              style={{ '--color-3d': color } as CSSProperties}
            />
            {title}
          </span>
        )}
        {segment.edited && <EditedTag segment={segment} panel={original} />}
        {segment.joined > 0 && <JoinedTag segment={segment} />}
      </span>
      {editing ? (
        <SegmentEditor
          audioId={audioId}
          position={index}
          segment={segment}
          time={time}
          speakers={speakers}
          profiles={profiles}
          onDone={(saved) => {
            onEditDone(index, saved);
          }}
          onCorrected={onCorrected}
        />
      ) : (
        <>
          {segment.edited || segment.joined > 0 || correctable ? (
            <div className="tr-seg-cuerpo">
              {spoken}
              {segment.edited && (
                <EditedExtras
                  segment={segment}
                  time={time}
                  profiles={profiles}
                  panel={original}
                  restore={
                    correctable ? { audioId, position: index, lockedReason, onRestored } : null
                  }
                />
              )}
              {correctable && (
                <JoinControls
                  audioId={audioId}
                  position={index}
                  segment={segment}
                  next={next}
                  time={time}
                  lockedReason={lockedReason}
                  onJoined={onJoined}
                />
              )}
            </div>
          ) : (
            spoken
          )}
          {correctable && (
            <EditButton
              time={time}
              lockedReason={lockedReason}
              onEdit={() => {
                onEdit(index);
              }}
            />
          )}
        </>
      )}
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
  /** Lo que dijo la IA de cada hablante, por su letra (`profilesBySpeaker`; F7). */
  profiles?: ReadonlyMap<string, SpeakerProfile>;
  /** Se está volviendo a transcribir: el texto de antes se queda a la vista (F7). */
  redoPending?: boolean;
  /**
   * La corrección a mano (F7, parte 2), solo a quien puede corregir (la
   * dueña o un superusuario). Sin ella el texto es de solo lectura.
   */
  correction?: CorrectionOptions;
  /** La leyenda de los hablantes va afuera, en las notas (rediseño del 16/12/2026). */
  speakersOutside?: boolean;
  /** Avisa cuando se empieza o se termina de corregir un renglón. */
  onEditingChange?: (editing: boolean) => void;
}

export const AudioPlayback = forwardRef<PlaybackHandle, AudioPlaybackProps>(function AudioPlayback(
  {
    audio,
    segments,
    status,
    retentionDays,
    findings = NO_FINDINGS,
    profiles = NO_PROFILES,
    redoPending = false,
    correction,
    speakersOutside = false,
    onEditingChange,
  },
  ref,
) {
  const names = useSpeakerNames();
  const media = useRef<HTMLAudioElement>(null);
  const list = useRef<HTMLOListElement>(null);
  const playButton = useRef<HTMLButtonElement>(null);
  // F8: la lista sigue a la lectura hasta que la persona la mueve a mano.
  const [following, setFollowing] = useState(true);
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
  const strips = useMemo(() => speakerStrips(segments, total), [segments, total]);
  // La entrada escalonada solo la primera vez que se ve el texto: después
  // (al sonar, al volver a analizar) los renglones ya están quietos.
  const [entering, setEntering] = useState(true);
  // F7, parte 2: el renglón que se está corrigiendo (uno a la vez), el que
  // se acaba de guardar y a cuál regresa el foco al terminar.
  const [editing, setEditing] = useState<number | null>(null);
  const [justSaved, setJustSaved] = useState<number | null>(null);
  const returnFocus = useRef<number | null>(null);
  // Cambia para volver a poner el foco aunque no cambie `editing` (al restaurar).
  const [focusTick, setFocusTick] = useState(0);
  const speakers = useMemo(() => allowedSpeakers(segments), [segments]);
  const lockedReason = correction?.lockedReason ?? null;
  const onCorrected = correction?.onCorrected;
  const editingRow = editing !== null && editing < segments.length ? editing : null;
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<LineFilter>('all');
  const [speed, setSpeed] = useState<number>(SPEEDS[0]);
  // F8, lectura sincronizada: por qué renglón va (se queda en el último dicho
  // durante un silencio) y si hay modo lectura. Mientras se corrige, se busca
  // o se filtra no: ahí la persona está trabajando el texto, no leyéndolo.
  const readIndex = useMemo(() => segmentStarted(segments, current), [segments, current]);
  const reading =
    playing && readIndex >= 0 && editingRow === null && query.trim() === '' && filter === 'all';
  // «Cabina»: el texto es un escenario siempre que no se esté trabajando
  // (corrigiendo, buscando o filtrando), suene o no: un renglón al frente y
  // los demás fuera de foco. En pausa, al frente va el último que se dijo
  // (el primero si aún no empieza).
  const staged = editingRow === null && query.trim() === '' && filter === 'all';
  const focusIndex = Math.max(readIndex, 0);
  // De quién es cada rayita de la onda, para pintarla de su color.
  const barSpeakers = useMemo(() => {
    if (!(total > 0)) return [];
    return heights.map((_, bar) => {
      const at = ((bar + HALF) / heights.length) * PERCENT;
      return strips.find((strip) => at >= strip.x && at < strip.x + strip.w)?.speaker ?? null;
    });
  }, [heights, strips, total]);
  const release = useCallback(() => {
    setFollowing(false);
  }, []);

  useEffect(() => {
    onEditingChange?.(editingRow !== null);
  }, [editingRow, onEditingChange]);

  const startEdit = useCallback((index: number) => {
    setEditing(index);
  }, []);
  const endEdit = useCallback((index: number, saved: boolean) => {
    setEditing(null);
    returnFocus.current = index;
    if (saved) setJustSaved(index);
  }, []);
  const corrected = useCallback(
    (position: number) => {
      onCorrected?.(position);
    },
    [onCorrected],
  );
  // «Unir letras» mueve varios renglones de una vez: cada uno cuenta como corregido.
  const changedMany = useCallback(
    (positions: readonly number[]) => {
      for (const position of positions) onCorrected?.(position);
    },
    [onCorrected],
  );
  // Al unir o separar renglones, el foco regresa al lápiz del renglón que
  // quedó (los botones cambian con el foco adentro) y lleva la marca de
  // recién guardado.
  const onJoined = correction?.onJoined;
  const joined = useCallback(
    (position: number, change: 'removed' | 'added') => {
      onJoined?.(position, change);
      returnFocus.current = position;
      setJustSaved(position);
      setFocusTick((tick) => tick + 1);
    },
    [onJoined],
  );
  // Al restaurar, «Restaurar original» desaparece con el foco adentro: el
  // foco regresa al lápiz del renglón (como al guardar o cancelar) y el
  // renglón lleva la marca de recién guardado.
  const restored = useCallback(
    (position: number) => {
      onCorrected?.(position);
      returnFocus.current = position;
      setJustSaved(position);
      setFocusTick((tick) => tick + 1);
    },
    [onCorrected],
  );

  // Al terminar de corregir o al restaurar, el foco regresa al lápiz de ese renglón.
  useEffect(() => {
    if (editing !== null || returnFocus.current === null) return;
    const row = list.current?.children[returnFocus.current];
    returnFocus.current = null;
    if (row instanceof HTMLElement) {
      row.querySelector<HTMLElement>('.tr-seg-lapiz:not(.tr-seg-unir)')?.focus();
    }
  }, [editing, focusTick]);

  // La marca de «recién guardado» se quita sola.
  useEffect(() => {
    if (justSaved === null) return;
    const timer = window.setTimeout(() => {
      setJustSaved(null);
    }, SAVED_MS);
    return () => {
      window.clearTimeout(timer);
    };
  }, [justSaved]);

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

  // La lista sigue a la lectura, con su renglón al centro de la caja.
  // Mientras se corrige un renglón no: la caja se iría al que suena y sacaría
  // de la vista el que se está escribiendo (y el navegador lo regresaría al
  // teclear, así que brincaría entre los dos). Tampoco si la persona movió
  // la lista: se espera a «Volver a seguir».
  // «Cabina»: el renglón del frente llega al centro deslizándose, como la
  // letra de una canción (un deslizamiento propio, largo y con freno, en vez
  // del brinco del navegador); en pausa también queda centrado.
  useEffect(() => {
    const box = list.current;
    if (!(playing || staged) || !following || !box || editingRow !== null) return;
    if (playing && readIndex < 0) return;
    const row = box.children[Math.max(readIndex, 0)];
    if (!(row instanceof HTMLElement)) return;
    const top = Math.max(0, row.offsetTop - (box.clientHeight - row.offsetHeight) / 2);
    const from = box.scrollTop;
    if (Math.abs(top - from) <= FOLLOW_SLACK_PX) return;
    // jsdom (las pruebas) no tiene `scrollTo` en los elementos.
    if (typeof box.scrollTo !== 'function' || prefersReducedMotion()) {
      box.scrollTop = top;
      return;
    }
    const start = performance.now();
    let frame = window.requestAnimationFrame(function glide(now: number) {
      const t = Math.min((now - start) / GLIDE_MS, 1);
      box.scrollTop = from + (top - from) * easeOutExpo(t);
      if (t < 1) frame = window.requestAnimationFrame(glide);
    });
    return () => {
      window.cancelAnimationFrame(frame);
    };
  }, [readIndex, playing, staged, following, editingRow, reading]);

  // La velocidad se aplica al reproductor (y se queda al volver a reproducir).
  useEffect(() => {
    if (media.current) media.current.playbackRate = speed;
  }, [speed]);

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
      // Saltar a un renglón es pedir que la lectura siga desde ahí.
      setFollowing(true);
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

  // Lo que se ve: la búsqueda (sin acentos) y el filtro. El renglón que se
  // corrige se queda a la vista aunque deje de coincidir.
  const counts = useMemo(
    () => ({
      doubts: segments.filter((segment) => segment.doubts.length > 0).length,
      edited: segments.filter((segment) => segment.edited).length,
      findings: bySegment.size,
    }),
    [segments, bySegment],
  );
  const shown = useMemo(() => {
    const needle = plainText(query.trim());
    return segments.map((segment, index) => {
      if (needle !== '' && !plainText(segment.text).includes(needle)) return false;
      if (filter === 'doubts') return segment.doubts.length > 0;
      if (filter === 'edited') return segment.edited;
      if (filter === 'findings') return bySegment.has(index);
      return true;
    });
  }, [segments, query, filter, bySegment]);
  const shownCount = shown.filter(Boolean).length;

  // Lo que se busca se resalta en el texto (y se quita al salir).
  useEffect(() => {
    highlightSearch(list.current, query);
  }, [query, shown]);
  useEffect(
    () => () => {
      highlightSearch(null, '');
    },
    [],
  );
  const filterOptions = useMemo(() => {
    const options: { value: LineFilter; label: string; n: number }[] = [
      { value: 'all', label: AUDIO_TEXTS.filterAll, n: segments.length },
      { value: 'doubts', label: AUDIO_TEXTS.filterDoubts, n: counts.doubts },
      { value: 'edited', label: AUDIO_TEXTS.filterEdited, n: counts.edited },
      { value: 'findings', label: AUDIO_TEXTS.filterFindings, n: counts.findings },
    ];
    // Un filtro sin renglones no sirve: no se ofrece (salvo el elegido).
    return options
      .filter((option) => option.n > 0 || option.value === filter)
      .map(({ value, label, n }) => ({
        value,
        label: value === 'all' ? label : `${label} ${String(n)}`,
      }));
  }, [segments.length, counts, filter]);
  const activeSegment = currentIndex >= 0 ? segments[currentIndex] : undefined;
  const lineProgress =
    activeSegment && activeSegment.end > activeSegment.start
      ? Math.min(
          1,
          Math.max(0, (current - activeSegment.start) / (activeSegment.end - activeSegment.start)),
        )
      : 0;

  // Qué parte del renglón de la lectura ya pasó (1 si ya terminó de decirse).
  const readSegment = readIndex >= 0 ? segments[readIndex] : undefined;
  const readProgress =
    readSegment && readSegment.end > readSegment.start
      ? (current - readSegment.start) / (readSegment.end - readSegment.start)
      : 1;

  const speedLabel = `${String(speed)}×`;

  const progress = total > 0 ? Math.min(1, current / total) : 0;
  const reached = Math.round(progress * WAVE_BARS);
  // Mientras se analiza, el texto ya está transcrito: se muestra (sin marcas
  // todavía). Al volver a transcribir, el de antes sigue sirviendo. Sin texto
  // aún, se avisa en qué va.
  const textReady =
    status === 'done' || status === 'analyzing' || (redoPending && segments.length > 0);
  const showText = textReady && segments.length > 0;
  const note = status === 'done' || showText ? null : waitingNote(status);

  useEffect(() => {
    if (!showText || !entering) return;
    const timer = window.setTimeout(() => {
      setEntering(false);
    }, ENTERING_MAX_MS);
    return () => {
      window.clearTimeout(timer);
    };
  }, [showText, entering]);

  return (
    <div className="tr-playback">
      {audio.playable && (
        <audio
          ref={media}
          preload="none"
          src={audioFileUrl(audio.id)}
          onPlay={() => {
            setPlaying(true);
            // Volver a reproducir retoma el seguimiento.
            setFollowing(true);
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
      {showText && !speakersOutside && (
        <div className="tr-transcript-bar">
          {correction ? (
            <SpeakerMerge
              audioId={audio.id}
              segments={segments}
              profiles={profiles}
              lockedReason={editingRow !== null ? CORRECTION_TEXTS.lockedOther : lockedReason}
              onChanged={changedMany}
            />
          ) : (
            <SpeakerLegend segments={segments} profiles={profiles} />
          )}
        </div>
      )}
      {showText && (
        <div className="tr-buscador">
          <label className="tr-busca">
            <Icon name="search" />
            <span className="sr-only">{AUDIO_TEXTS.searchLabel}</span>
            <input
              type="search"
              value={query}
              placeholder={AUDIO_TEXTS.searchPlaceholder}
              onChange={(event) => {
                setQuery(event.target.value);
              }}
            />
            {query !== '' && (
              <button
                type="button"
                className="tr-busca-borrar"
                aria-label={AUDIO_TEXTS.clearSearch}
                title={AUDIO_TEXTS.clearSearch}
                onClick={() => {
                  setQuery('');
                }}
              >
                <Icon name="close" />
              </button>
            )}
          </label>
          {filterOptions.length > 1 && (
            <HudSegmented
              options={filterOptions}
              value={filter}
              onChange={setFilter}
              label={AUDIO_TEXTS.filtersLabel}
            />
          )}
          <span className="tr-buscador-cuenta" aria-live="polite">
            {AUDIO_TEXTS.shownLines(shownCount, segments.length)}
          </span>
          <CopyButton segments={segments} />
        </div>
      )}
      {showText && (
        <ol
          ref={list}
          className={[
            'tr-transcript',
            entering && 'is-entering',
            reading && 'is-leyendo',
            staged && 'is-escena',
            staged && !following && 'is-suelto',
          ]
            .filter(Boolean)
            .join(' ')}
          aria-label={AUDIO_TEXTS.transcriptLabel}
          onAnimationEnd={(event) => {
            // Terminó de entrar el último renglón: ya no hace falta la clase.
            if (event.target === event.currentTarget.lastElementChild) setEntering(false);
          }}
          onWheel={release}
          onTouchMove={release}
          onKeyDown={(event) => {
            // En un campo, las flechas mueven el cursor, no la lista.
            if (event.target instanceof HTMLTextAreaElement) return;
            if (event.target instanceof HTMLInputElement) return;
            if (SCROLL_KEYS.has(event.key)) release();
          }}
          onMouseDown={(event) => {
            // Un clic en la barra de desplazamiento cae sobre la lista misma,
            // a la derecha de su contenido.
            if (
              event.target === event.currentTarget &&
              event.nativeEvent.offsetX >= event.currentTarget.clientWidth
            ) {
              release();
            }
          }}
        >
          {segments.map((segment, index) => (
            <SegmentRow
              // Los renglones no cambian de orden: su posición es su llave.
              key={index}
              audioId={audio.id}
              segment={segment}
              findings={bySegment.get(index) ?? NO_FINDINGS}
              active={index === currentIndex}
              playable={playable}
              continues={segments[index - 1]?.speaker === segment.speaker}
              title={speakerTitle(
                segment.speaker,
                profiles.get(segment.speaker),
                names[segment.speaker],
              )}
              index={index}
              onListen={listen}
              correctable={correction !== undefined}
              lockedReason={
                editingRow !== null && editingRow !== index
                  ? CORRECTION_TEXTS.lockedOther
                  : lockedReason
              }
              editing={index === editingRow}
              justSaved={index === justSaved}
              speakers={speakers}
              profiles={profiles}
              onEdit={startEdit}
              onEditDone={endEdit}
              onCorrected={corrected}
              onRestored={restored}
              next={segments[index + 1]}
              onJoined={joined}
              hidden={!shown[index] && index !== editingRow}
              progress={index === currentIndex ? lineProgress : 0}
              said={reading && index === readIndex ? saidLength(segment.text, readProgress) : null}
              focus={staged && index === focusIndex}
            />
          ))}
        </ol>
      )}
      {showText && playing && !following && readIndex >= 0 && editingRow === null && (
        <div className="tr-seguir">
          <button
            type="button"
            className="tr-seguir-btn"
            onClick={() => {
              setFollowing(true);
              // El botón desaparece con el foco adentro: pasa a «Pausar».
              playButton.current?.focus();
            }}
          >
            <Icon name="my_location" />
            {AUDIO_TEXTS.followAgain}
          </button>
        </div>
      )}
      {showText && shownCount === 0 && (
        <StateNotice
          icon="search_off"
          title={AUDIO_TEXTS.noMatches}
          className="tr-sin-coincidencias"
        />
      )}
      {status === 'done' && segments.length === 0 && (
        <StateNotice
          icon="graphic_eq"
          title={AUDIO_TEXTS.noSpeech}
          body={AUDIO_TEXTS.noSpeechHint}
          className="tr-sin-coincidencias"
        />
      )}
      {note && <p className="tr-transcript-nota">{note}</p>}
      <div className="tr-dock">
        <div className="tr-player">
          <div className="tr-player-mandos">
            <button
              type="button"
              className="hud-icon-btn tr-salto"
              aria-label={AUDIO_TEXTS.skipBack(SKIP_SECONDS)}
              title={AUDIO_TEXTS.skipBack(SKIP_SECONDS)}
              disabled={!playable}
              onClick={() => {
                seek(current - SKIP_SECONDS);
              }}
            >
              <Icon name="replay_10" />
            </button>
            <button
              type="button"
              ref={playButton}
              className={playing ? 'hud-icon-btn tr-play is-sonando' : 'hud-icon-btn tr-play'}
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
            <button
              type="button"
              className="hud-icon-btn tr-salto"
              aria-label={AUDIO_TEXTS.skipForward(SKIP_SECONDS)}
              title={AUDIO_TEXTS.skipForward(SKIP_SECONDS)}
              disabled={!playable}
              onClick={() => {
                seek(current + SKIP_SECONDS);
              }}
            >
              <Icon name="forward_10" />
            </button>
          </div>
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
            <div
              className="tr-wave-bars"
              aria-hidden="true"
              // Dónde va el audio, para que las rayitas de alrededor laten (CSS).
              style={{ '--head': reached } as CSSProperties}
            >
              {heights.map((height, index) => (
                <i
                  // Las rayitas no cambian de lugar: su posición es su llave.
                  key={index}
                  className={index < reached ? 'on' : undefined}
                  style={
                    {
                      height: `${String(Math.round(height * PERCENT))}%`,
                      '--k': index,
                      '--hab': barSpeakers[index] ? speakerColor(barSpeakers[index]) : undefined,
                    } as CSSProperties
                  }
                />
              ))}
            </div>
            <div
              className="tr-head-line"
              aria-hidden="true"
              style={{ left: `${String(progress * PERCENT)}%` }}
            />
            {strips.length > 0 && (
              <div className="tr-turnos" aria-hidden="true">
                {strips.map((strip, index) => (
                  <i
                    // Los turnos no cambian de orden: su posición es su llave.
                    key={index}
                    style={
                      {
                        '--x': `${String(strip.x)}%`,
                        '--w': `${String(strip.w)}%`,
                        '--hab': speakerColor(strip.speaker),
                      } as CSSProperties
                    }
                  />
                ))}
              </div>
            )}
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
          <button
            type="button"
            className="tr-velocidad"
            aria-label={AUDIO_TEXTS.speed(speedLabel)}
            title={AUDIO_TEXTS.speed(speedLabel)}
            disabled={!playable}
            onClick={() => {
              const next = SPEEDS.findIndex((rate) => rate === speed) + 1;
              setSpeed(SPEEDS[next % SPEEDS.length] ?? SPEEDS[0]);
            }}
          >
            {speedLabel}
          </button>
        </div>
      </div>
    </div>
  );
});
