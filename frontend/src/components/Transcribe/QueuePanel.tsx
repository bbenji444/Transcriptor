/**
 * «En proceso» (maqueta aprobada el 09/12/2026): lo que se está subiendo y
 * lo que sigue en la cola, con su etapa en vivo y el tiempo que lleva; lo
 * que terminó o falló hace poco se queda un rato («Listo · hace 2 min»,
 * «Falló · motivo» con «Reintentar»).
 *
 * Rediseño del 16/12/2026: los pasos son una tubería animada (`Steps`) y
 * el renglón que se procesa lleva un barrido de luz.
 *
 * F7: las etapas van con nombre, en cinco pasos («Subir · Transcribir ·
 * Hablantes · Analizar · Listo»); el que va se marca (`aria-current`) y,
 * en el celular, es el único con su nombre a la vista. La barra de subida
 * crece suave (`--p`, de 0 a 1) y la palomita de «Listo» aparece con un
 * saltito solo cuando el audio termina mientras se ve. La ayuda de abajo
 * dice cuánto tarda el motor de hoy (`queueHintFor`).
 *
 * Tocar un audio abre su resultado debajo. Cuando termina uno que subió esta
 * pestaña, su resultado se abre solo (una vez).
 *
 * La etapa llega por los avisos en vivo (`store/live.ts`) antes que la lista
 * nueva (`shownStatus`); el cronómetro cuenta desde que se subió, porque la
 * espera en la cola también cuenta para quien espera.
 *
 * No hace: no sube ni transcribe (`hooks/uploadQueue.ts` y el servidor).
 */
import { type CSSProperties, useCallback, useEffect, useRef, useState } from 'react';

import { useAudioLimits, useQueue, useRetryAudio } from '../../hooks/useAudios';
import { useNow } from '../../hooks/useNow';
import { uploadQueue } from '../../hooks/uploadQueue';
import type { Audio, AudioStatus } from '../../services/audios';
import { useDemoStore } from '../../store/demo';
import { useLiveStore } from '../../store/live';
import { type UploadItem, useUploadsStore } from '../../store/uploads';
import {
  ago,
  formatSeconds,
  isActive,
  miniWave,
  queueHintFor,
  queuePercent,
  queueSteps,
  shownStatus,
  stagePercentAt,
} from '../../ui/audios';
import { demoMomentAt } from '../../ui/demo';
import { formatElapsed } from '../../ui/elapsed';
import { prefersReducedMotion } from '../../ui/motion';
import { sectionHref } from '../../ui/route';
import { TRANSCRIBE_TEXTS } from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { HudChip } from '../ui/HudChip';
import { AudioSkeleton } from '../Audios/AudioSkeleton';
import { HudPanel } from '../ui/HudPanel';
import { Icon, type IconName } from '../ui/Icon';

/** Cada cuánto avanza el cronómetro de lo que está en la cola. */
const ELAPSED_TICK_MS = 1000;
const PERCENT = 100;
const MS_PER_SECOND = 1000;

function UploadRow({ item }: { item: UploadItem }) {
  const percent = Math.round(item.progress * PERCENT);
  const name = item.file.name;
  const failed = item.state === 'failed';
  let line: string = TRANSCRIBE_TEXTS.waiting;
  if (item.state === 'uploading') line = TRANSCRIBE_TEXTS.uploading(percent);
  if (failed) line = TRANSCRIBE_TEXTS.uploadFailed(item.error ?? '');
  return (
    <li className="hud-row tr-q-row tr-q-row--fija">
      <Icon
        name={failed ? 'warning' : 'upload_file'}
        className={`tr-q-icono ${failed ? 'tr-q-icono--falla' : ''}`}
      />
      <div className="tr-q-name">
        <b title={name}>{name}</b>
        <small className={failed ? 'tr-error' : undefined}>{line}</small>
        {!failed && (
          <div className="tr-bar">
            <span style={{ '--p': item.progress } as CSSProperties} />
          </div>
        )}
      </div>
      <button
        type="button"
        className="hud-icon-btn tr-q-accion"
        aria-label={
          failed ? TRANSCRIBE_TEXTS.dismissUpload(name) : TRANSCRIBE_TEXTS.cancelUpload(name)
        }
        title={failed ? TRANSCRIBE_TEXTS.dismissUpload(name) : TRANSCRIBE_TEXTS.cancelUpload(name)}
        onClick={() => {
          uploadQueue.cancel(item.key);
        }}
      >
        <Icon name="close" />
      </button>
    </li>
  );
}

function statusLine(audio: Audio, status: AudioStatus, now: number): string {
  const elapsed = formatElapsed(now - Date.parse(audio.createdAt));
  switch (status) {
    case 'queued':
      return TRANSCRIBE_TEXTS.queued(elapsed);
    case 'transcribing':
      return TRANSCRIBE_TEXTS.transcribing(elapsed, formatSeconds(audio.durationSeconds));
    case 'diarizing':
      return TRANSCRIBE_TEXTS.diarizing(elapsed);
    case 'analyzing':
      return TRANSCRIBE_TEXTS.analyzing(elapsed);
    case 'done':
      return TRANSCRIBE_TEXTS.done(ago(audio.finishedAt ?? audio.createdAt, now));
    case 'failed':
      return audio.error ? TRANSCRIBE_TEXTS.failed(audio.error) : TRANSCRIBE_TEXTS.failedNoReason;
  }
}

/**
 * Si el renglón acaba de pasar a «Listo» mientras se ve: así la palomita
 * salta una sola vez y no cada vez que se abre «Transcribir».
 */
function useJustDone(status: AudioStatus): boolean {
  // El estado anterior se guarda en el estado (no en una ref) para poder
  // compararlo durante el dibujo, como recomienda React.
  const [previous, setPrevious] = useState(status);
  const [justDone, setJustDone] = useState(false);
  if (status !== previous) {
    setPrevious(status);
    setJustDone(status === 'done');
  }
  return justDone;
}

function Indicator({ status }: { status: AudioStatus }) {
  const justDone = useJustDone(status);
  if (status === 'done') {
    return (
      <Icon
        name="check_circle"
        className={`tr-q-icono tr-q-icono--listo${justDone ? ' tr-q-icono--recien' : ''}`}
      />
    );
  }
  if (status === 'failed') return <Icon name="warning" className="tr-q-icono tr-q-icono--falla" />;
  // Mientras se procesa, el radar grande (`Reactor`) ocupa su lugar. Sigue
  // montado para saber si el audio termina mientras se ve (`useJustDone`).
  return null;
}

/** Radio del arco de avance dentro del dibujo de 200 × 200. */
const ARC_RADIUS = 62;
const ARC_LENGTH = 2 * Math.PI * ARC_RADIUS;
/** Rayitas de la onda que late al centro del radar. */
const REACTOR_WAVE_BARS = 13;

/**
 * El radar de lo que se está procesando (F8, «Cabina», ADR-0012): anillos
 * que giran, un barrido, el arco con el avance **estimado** (`queuePercent`)
 * y, al centro, el porcentaje, la etapa y una onda que late. Es adorno: lo
 * que dice ya lo dicen el renglón y la lista de pasos, así que va oculto al
 * lector de pantalla.
 */
function Reactor({ percent, label }: { percent: number; label: string }) {
  return (
    <div className="tr-reac-nucleo" aria-hidden="true">
      <svg viewBox="0 0 200 200" fill="none">
        <circle className="tr-reac-borde" cx="100" cy="100" r="96" />
        <circle className="tr-reac-puntos" cx="100" cy="100" r="96" />
        <circle className="tr-reac-tramos" cx="100" cy="100" r="84" />
        <circle className="tr-reac-rayas" cx="100" cy="100" r="72" />
        <path className="tr-reac-barrido" d="M100 100 L100 4 A96 96 0 0 1 150 18 Z" />
        <circle className="tr-reac-pista" cx="100" cy="100" r={ARC_RADIUS} />
        <circle
          className="tr-reac-arco"
          cx="100"
          cy="100"
          r={ARC_RADIUS}
          strokeDasharray={ARC_LENGTH}
          strokeDashoffset={ARC_LENGTH * (1 - percent / PERCENT)}
        />
      </svg>
      <div className="tr-reac-centro">
        <b>
          {percent}
          <small>%</small>
        </b>
        <span>{label}</span>
        <div className="tr-reac-onda">
          {Array.from({ length: REACTOR_WAVE_BARS }, (_, bar) => (
            <i key={bar} style={{ '--n': bar } as CSSProperties} />
          ))}
        </div>
      </div>
    </div>
  );
}

/** Rayitas de la mini onda de una fila lista (las de la lista de audios). */
const MINI_WAVE_BARS = 26;

/** Tiras del piso de cuadrícula (las mismas que en la zona de subida). */
const FLOOR_STRIPS = 28;

/** Con cuántas cifras se numera un paso («01»). */
const STEP_DIGITS = 2;

/** El ícono de cada paso, en el orden de `TRANSCRIBE_TEXTS.stepNames`. */
const STEP_ICONS: readonly IconName[] = [
  'upload_file',
  'graphic_eq',
  'record_voice_over',
  'radar',
  'check',
];

/**
 * Los cinco pasos (F8, «Cabina», ADR-0012). Mientras el audio se procesa
 * van en vertical junto al radar (`Reactor`): los hechos con su palomita, el
 * que va encendido y diciendo qué hace (su `title`, que la hoja de estilos
 * escribe debajo) y los que faltan apagados. Ya listo, quedan en una línea
 * chica de cinco palomitas.
 */
function Steps({ status, percent }: { status: AudioStatus; percent: number }) {
  const { done, current } = queueSteps(status);
  const live = isActive(status);
  return (
    <div className={live ? 'tr-pipe tr-reac' : 'tr-pipe tr-pipe--hecho'} data-status={status}>
      {live && (
        // El piso de cuadrícula con su ola, el mismo de la zona de subida.
        <div aria-hidden="true" className="tr-piso">
          {Array.from({ length: FLOOR_STRIPS }, (_, strip) => (
            <i key={strip} />
          ))}
        </div>
      )}
      {live && <Reactor percent={percent} label={TRANSCRIBE_TEXTS.stageNames[status]} />}
      <ol className="tr-steps" aria-label={TRANSCRIBE_TEXTS.steps}>
        {TRANSCRIBE_TEXTS.stepNames.map((name, step) => (
          <li
            key={name}
            className="tr-step"
            data-state={step === current ? 'now' : step < done ? 'ok' : undefined}
            aria-current={step === current ? 'step' : undefined}
            title={TRANSCRIBE_TEXTS.stepTitles[step]}
            style={{ '--n': step } as CSSProperties}
          >
            <span aria-hidden="true" className="tr-step-nodo">
              {live ? (
                // En proceso, los pasos van numerados (01 a 05), como la maqueta.
                <b>{String(step + 1).padStart(STEP_DIGITS, '0')}</b>
              ) : (
                <Icon
                  name={step < done && step !== current ? 'check' : (STEP_ICONS[step] ?? 'check')}
                />
              )}
            </span>
            <span className="tr-step-nombre">{name}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

function AudioRow({
  audio,
  status,
  now,
  selected,
  onSelect,
}: {
  audio: Audio;
  status: AudioStatus;
  now: number;
  selected: boolean;
  onSelect: (id: number) => void;
}) {
  const retry = useRetryAudio();
  const failed = status === 'failed';
  return (
    <li
      className={`hud-row tr-q-row${isActive(status) ? ' tr-q-row--vivo' : ''}${status === 'done' ? ' tr-q-row--listo' : ''}`}
      aria-current={selected ? 'true' : undefined}
    >
      <Indicator status={status} />
      <div className="tr-q-name">
        <button
          type="button"
          className="tr-q-open"
          aria-label={TRANSCRIBE_TEXTS.open(audio.name)}
          onClick={() => {
            onSelect(audio.id);
          }}
        >
          <b title={audio.name}>{audio.name}</b>
        </button>
        <small className={failed ? 'tr-error' : undefined}>{statusLine(audio, status, now)}</small>
        {retry.error && <small className="tr-error">{retry.error.message}</small>}
        {!failed && (
          <Steps
            status={status}
            percent={queuePercent(
              status,
              (now - Date.parse(audio.createdAt)) / MS_PER_SECOND,
              audio.durationSeconds,
            )}
          />
        )}
      </div>
      {failed && audio.mine && audio.playable && (
        <HudButton
          size="sm"
          className="tr-q-accion tr-btn"
          aria-label={TRANSCRIBE_TEXTS.retryLabel(audio.name)}
          disabled={retry.isPending}
          onClick={() => {
            retry.mutate(audio.id);
          }}
        >
          <Icon name="refresh" />
          {TRANSCRIBE_TEXTS.retry}
        </HudButton>
      )}
      {status === 'done' && (
        // La mini onda de la lista de audios: adorno, sale del id.
        <span aria-hidden="true" className="tr-fila-onda tr-q-onda">
          {miniWave(audio.id, MINI_WAVE_BARS).map((height, bar) => (
            <i
              key={bar}
              style={{ '--h': Math.round(height * PERCENT), '--k': bar } as CSSProperties}
            />
          ))}
        </span>
      )}
      {status === 'done' && <Icon name="chevron_right" className="hud-row-arrow" />}
    </li>
  );
}

/** Cada cuánto avanza la fila de la demostración: más seguido que la cola de
 *  verdad (un segundo), para que el porcentaje suba parejo. */
const DEMO_TICK_MS = 100;

/**
 * La fila de la demostración (ADR-0013): un audio ya listo vuelve a recorrer
 * los pasos, de la subida a «listo», con el reloj de `ui/demo.ts`. Usa las
 * mismas piezas que una fila de verdad y no pide nada al servidor. Al
 * terminar avisa con `onFinished`; el botón la detiene.
 */
function DemoRow({
  audio,
  startedAt,
  onStop,
  onFinished,
}: {
  audio: Audio;
  startedAt: number;
  onStop: () => void;
  onFinished: (id: number) => void;
}) {
  const now = useNow(DEMO_TICK_MS);
  const row = useRef<HTMLLIElement>(null);
  const moment = demoMomentAt(now - startedAt);
  const { stage, finished } = moment;

  // Quien la lanzó desde un audio abierto la ve empezar: la fila sube a la
  // vista, y otra vez cuando crece para mostrar el radar.
  const uploading = stage === 'uploading';
  useEffect(() => {
    row.current?.scrollIntoView({
      block: 'center',
      behavior: prefersReducedMotion() ? 'auto' : 'smooth',
    });
  }, [uploading]);
  useEffect(() => {
    if (finished) onFinished(audio.id);
  }, [finished, audio.id, onFinished]);

  const stop = (
    <button
      type="button"
      className="hud-icon-btn tr-q-accion"
      aria-label={TRANSCRIBE_TEXTS.demoStop}
      title={TRANSCRIBE_TEXTS.demoStop}
      onClick={onStop}
    >
      <Icon name="close" />
    </button>
  );
  const badge = (
    <HudChip tone="slate" className="tr-chip tr-demo-chip">
      {TRANSCRIBE_TEXTS.demoBadge}
    </HudChip>
  );

  if (uploading) {
    return (
      <li ref={row} className="hud-row tr-q-row tr-q-row--fija tr-q-row--demo">
        <Icon name="upload_file" className="tr-q-icono" />
        <div className="tr-q-name">
          <b title={audio.name}>{audio.name}</b>
          <small>{TRANSCRIBE_TEXTS.uploading(Math.round(moment.fraction * PERCENT))}</small>
          <div className="tr-bar">
            <span style={{ '--p': moment.fraction } as CSSProperties} />
          </div>
          {badge}
        </div>
        {stop}
      </li>
    );
  }
  // El cronómetro de la fila cuenta desde que «se subió»; «listo» dice hace
  // cuánto terminó.
  const startedIso = new Date(startedAt).toISOString();
  const shown: Audio = {
    ...audio,
    createdAt: startedIso,
    finishedAt: stage === 'done' ? new Date(startedAt + moment.stageStartMs).toISOString() : null,
  };
  return (
    <li
      ref={row}
      className={`hud-row tr-q-row tr-q-row--demo${stage === 'done' ? ' tr-q-row--listo' : ' tr-q-row--vivo'}`}
    >
      <Indicator status={stage} />
      <div className="tr-q-name">
        <b title={audio.name}>{audio.name}</b>
        <small>{statusLine(shown, stage, now)}</small>
        <Steps
          status={stage}
          percent={stage === 'done' ? PERCENT : stagePercentAt(stage, moment.fraction)}
        />
        {badge}
      </div>
      {stop}
    </li>
  );
}

interface QueuePanelProps {
  selectedId: number | null;
  /** Abre un resultado (al tocarlo). */
  onSelect: (id: number) => void;
  /** Abre un resultado que terminó solo (sin mover la página). */
  onFinished: (id: number) => void;
}

export function QueuePanel({ selectedId, onSelect, onFinished }: QueuePanelProps) {
  const now = useNow(ELAPSED_TICK_MS);
  const queue = useQueue(now);
  const limits = useAudioLimits();
  const uploads = useUploadsStore((state) => state.uploads);
  const uploadedIds = useUploadsStore((state) => state.uploadedIds);
  const shownIds = useUploadsStore((state) => state.shownIds);
  const markShown = useUploadsStore((state) => state.markShown);
  const stages = useLiveStore((state) => state.stages);
  const demoAudio = useDemoStore((state) => state.audio);
  const demoStartedAt = useDemoStore((state) => state.startedAt);
  const stopDemo = useDemoStore((state) => state.stop);
  // Mientras dura la demostración, la fila de verdad de ese audio se quita:
  // su lugar lo toma la que vuelve a recorrer los pasos.
  const rows = queue.items
    .filter((audio) => audio.id !== demoAudio?.id)
    .map((audio) => ({
      audio,
      status: shownStatus(audio.status, stages[audio.id]),
    }));
  const activeCount =
    uploads.filter((item) => item.state !== 'failed').length +
    rows.filter((row) => isActive(row.status)).length +
    (demoAudio ? 1 : 0);
  // Al terminar la demostración se abre el resultado, bajando hasta él.
  const finishDemo = useCallback(
    (id: number) => {
      stopDemo();
      onSelect(id);
    },
    [stopDemo, onSelect],
  );

  // Lo que subió esta pestaña y ya terminó: se abre solo, una vez.
  const finished = rows
    .filter(
      (row) =>
        row.status === 'done' &&
        uploadedIds.includes(row.audio.id) &&
        !shownIds.includes(row.audio.id),
    )
    .map((row) => row.audio.id);
  const finishedKey = finished.join(',');
  useEffect(() => {
    if (finishedKey === '') return;
    const ids = finishedKey.split(',').map(Number);
    for (const id of ids) markShown(id);
    // El más nuevo (la lista va del más nuevo al más viejo).
    const newest = ids[0];
    if (newest !== undefined) onFinished(newest);
  }, [finishedKey, markShown, onFinished]);

  const empty = uploads.length === 0 && rows.length === 0 && demoAudio === null;
  return (
    <HudPanel className="tr-queue hud-reveal" style={{ '--i': 2 } as CSSProperties} scan>
      <div className="hud-section-head">
        <span className="hud-section-title">{TRANSCRIBE_TEXTS.queueTitle}</span>
        {activeCount > 0 && <HudChip live>{TRANSCRIBE_TEXTS.queueActive(activeCount)}</HudChip>}
      </div>
      {queue.error && (
        <p role="alert" className="tr-error tr-queue-nota">
          {queue.error.message}
        </p>
      )}
      {queue.isPending && !queue.error && <AudioSkeleton kind="queue" />}
      {!queue.isPending && empty && <p className="tr-queue-nota">{TRANSCRIBE_TEXTS.queueEmpty}</p>}
      {!empty && (
        <ul>
          {demoAudio && (
            <DemoRow
              key={`demo-${String(demoAudio.id)}-${String(demoStartedAt)}`}
              audio={demoAudio}
              startedAt={demoStartedAt}
              onStop={stopDemo}
              onFinished={finishDemo}
            />
          )}
          {uploads.map((item) => (
            <UploadRow key={`subida-${String(item.key)}`} item={item} />
          ))}
          {rows.map(({ audio, status }) => (
            <AudioRow
              key={audio.id}
              audio={audio}
              status={status}
              now={now}
              selected={audio.id === selectedId}
              onSelect={onSelect}
            />
          ))}
        </ul>
      )}
      <div className="tr-queue-pie">
        <p>{queueHintFor(limits.data?.engine ?? '')}</p>
        <a className="tr-enlace" href={sectionHref('audios')}>
          {TRANSCRIBE_TEXTS.seeAll}
        </a>
      </div>
    </HudPanel>
  );
}
