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
import { type CSSProperties, useEffect, useState } from 'react';

import { useAudioLimits, useQueue, useRetryAudio } from '../../hooks/useAudios';
import { useNow } from '../../hooks/useNow';
import { uploadQueue } from '../../hooks/uploadQueue';
import type { Audio, AudioStatus } from '../../services/audios';
import { useLiveStore } from '../../store/live';
import { type UploadItem, useUploadsStore } from '../../store/uploads';
import {
  QUEUE_STEP_COUNT,
  ago,
  formatSeconds,
  isActive,
  queueHintFor,
  queueSteps,
  shownStatus,
} from '../../ui/audios';
import { formatElapsed } from '../../ui/elapsed';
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
  if (status === 'queued') return <span aria-hidden="true" className="hud-dot tr-q-dot" />;
  return <span aria-hidden="true" className="hud-radar tr-q-radar" />;
}

/** El ícono de cada paso, en el orden de `TRANSCRIBE_TEXTS.stepNames`. */
const STEP_ICONS: readonly IconName[] = [
  'upload_file',
  'graphic_eq',
  'record_voice_over',
  'radar',
  'check',
];
/** Los cuatro tramos del riel entre los cinco nodos. */
const STEP_GAPS = QUEUE_STEP_COUNT - 1;

/**
 * Los cinco pasos como una tubería (rediseño del 16/12/2026, Benji pidió
 * «mucho más notorio»): un nodo con su ícono por paso sobre un riel que se
 * llena; el tramo que se está haciendo lleva energía que corre y el nodo
 * que va, un anillo que gira y late. Arriba a la derecha, «02/05».
 * `--hecho` es lo lleno del riel (0 a 1) y `--va`, hasta dónde llega el
 * tramo que se hace.
 */
function Steps({ status }: { status: AudioStatus }) {
  const { done, current } = queueSteps(status);
  const filled = Math.max(done - 1, 0) / STEP_GAPS;
  const reach = current >= 0 ? current / STEP_GAPS : filled;
  const shown = current >= 0 ? current + 1 : done;
  const style = { '--hecho': filled, '--va': reach } as CSSProperties;
  return (
    <div className="tr-pipe" data-status={status} style={style}>
      <span aria-hidden="true" className="tr-pipe-cuenta">
        {TRANSCRIBE_TEXTS.stepCount(shown, QUEUE_STEP_COUNT)}
      </span>
      <span aria-hidden="true" className="tr-pipe-riel">
        <i className="tr-pipe-lleno" />
        {current >= 0 && <i className="tr-pipe-carga" />}
      </span>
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
              <Icon
                name={step < done && step !== current ? 'check' : (STEP_ICONS[step] ?? 'check')}
              />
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
        {!failed && <Steps status={status} />}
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
      {status === 'done' && <Icon name="chevron_right" className="hud-row-arrow" />}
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
  const rows = queue.items.map((audio) => ({
    audio,
    status: shownStatus(audio.status, stages[audio.id]),
  }));
  const activeCount =
    uploads.filter((item) => item.state !== 'failed').length +
    rows.filter((row) => isActive(row.status)).length;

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

  const empty = uploads.length === 0 && rows.length === 0;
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
