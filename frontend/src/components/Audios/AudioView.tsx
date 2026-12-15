/**
 * Un audio abierto (maqueta aprobada el 09/12/2026, «Resultado»): su nombre
 * con su estado, duración, hablantes, fecha y carpeta; el reproductor con el
 * texto por hablante (`AudioPlayback`); a un lado sus datos (motor, idioma,
 * quién lo subió, costo y cuándo se borra el archivo); y lo que se le puede
 * hacer: renombrar, mover, reintentar y borrar.
 *
 * Solo quien lo subió lo cambia o lo borra (`mine`); los demás (una carpeta
 * compartida) lo leen y lo escuchan, y se dice de quién es.
 *
 * Se usa en dos lugares: debajo de «En proceso» en «Transcribir» (con
 * «Cerrar» y «Abrir en Audios») y como página en `#/audios/<id>`.
 *
 * F4: a un lado, el análisis (`AnalysisPanel`: nivel de interés, temas,
 * hallazgos y resumen) antes de los datos; en el texto, las palabras
 * halladas resaltadas; arriba, el chip del interés y «Volver a analizar»
 * (la dueña o un superusuario, con el audio listo). Tocar un hallazgo lleva
 * el reproductor y el texto a ese momento.
 *
 * F5: «Generar reporte» junto a «Volver a analizar» (`ReportButton`, PDF o
 * HTML); se prende con el audio listo y, si no, dice por qué.
 *
 * F7: si el análisis lo hizo la IA, una banda «Tema de la conversación»
 * (`SubjectCard`) entre el encabezado y el texto; tocar un lugar o una hora
 * lleva el audio y el texto a ese momento. En el texto, cada hablante con su
 * papel según la IA. A un lado, los temas que vio la IA y sus posibles claves
 * (con «Agregar al diccionario» a quien puede volver a analizar).
 *
 * F7: «Volver a transcribir» después de «Volver a analizar» (la dueña o un
 * superusuario, con el audio listo y su archivo): pregunta antes
 * (`RetranscribeDialog`, con el costo o «no se cobra»). Mientras tanto se
 * avisa y se sigue viendo la transcripción anterior; si falla, se dice y
 * se conserva. Al cerrar la ventana el foco va a ese aviso (o regresa al
 * botón si se canceló), no al inicio de la página. En «Datos», los motores
 * con su nombre y el del análisis. Mientras carga, la silueta del audio (`AudioSkeleton`), no «Cargando…».
 *
 * F7, parte 2: la dueña o un superusuario corrigen a mano un renglón del
 * texto (`AudioPlayback` con `correction`); el lápiz se apaga con su razón
 * si el audio no está listo o espera volver a transcribirse. Después de
 * corregir, el análisis dice «Actualizando el análisis…» hasta que se rehace.
 * Mientras tanto, y si el rehecho falla, lo del análisis de los renglones
 * que cambiaron (sus hallazgos, y de la IA los temas con su cita, las
 * posibles claves, los lugares y las horas) no se muestra en ningún lado,
 * con la nota del reporte: sus posiciones y sus citas son del texto de antes
 * (ADR-0008 §6; `withoutStaleLines`, la misma regla que el reporte).
 * «Volver a transcribir» avisa cuántas correcciones a mano se perderían.
 *
 * No hace: no sube audios ni decide a dónde se va al borrar (`onDeleted`).
 */
import { type CSSProperties, useCallback, useId, useMemo, useRef, useState } from 'react';

import {
  useAnalyzeAudio,
  useAudio,
  useAudioLimits,
  useDeleteAudio,
  useIsSuperuser,
  useRetranscribeAudio,
  useRetryAudio,
} from '../../hooks/useAudios';
import { useCases } from '../../hooks/useCases';
import { useFocusAfterRender } from '../../hooks/useFocusAfterRender';
import type { Audio, AudioStatus, Finding } from '../../services/audios';
import { ApiError } from '../../services/http';
import { useLiveStore } from '../../store/live';
import { INTEREST_TONE, isReanalyzing } from '../../ui/analysis';
import { lockReason, staleSegments, withoutStaleLines } from '../../ui/corrections';
import {
  engineLabel,
  engineProvider,
  formatDate,
  formatSeconds,
  formatSize,
  isActive,
  languageName,
  shownStatus,
  STATUS_TONE,
  statusLabel,
} from '../../ui/audios';
import { formatMexicoCity } from '../../ui/dates';
import { profilesBySpeaker } from '../../ui/insight';
import { audioHref, caseHref } from '../../ui/route';
import { ANALYSIS_TEXTS, AUDIO_TEXTS, REPORT_TEXTS, TRANSCRIBE_TEXTS } from '../../ui/texts';
import { ConfirmDelete } from '../ConfirmDelete';
import { ReportButton } from '../Reports/ReportButton';
import { HudButton } from '../ui/HudButton';
import { HudChip } from '../ui/HudChip';
import { Icon } from '../ui/Icon';
import { AnalysisPanel } from './AnalysisPanel';
import { AudioSkeleton } from './AudioSkeleton';
import { MoveDialog, RenameDialog } from './AudioDialogs';
import { AudioPlayback, type CorrectionOptions, type PlaybackHandle } from './AudioPlayback';
import { RetranscribeDialog } from './RetranscribeDialog';
import { SubjectCard } from './SubjectCard';

/** Lo que dice el renglón «Costo» según en qué va el audio. */
function costText(audio: Audio, status: AudioStatus): string {
  if (status === 'failed') return AUDIO_TEXTS.costFailed;
  if (status === 'done') return AUDIO_TEXTS.costDone(audio.cost);
  return AUDIO_TEXTS.costPending(audio.cost);
}

/** Por qué todavía no se puede generar su reporte, o `null` si ya se puede. */
function reportBlocker(status: AudioStatus): string | null {
  if (status === 'done') return null;
  return status === 'failed' ? REPORT_TEXTS.failedAudio : REPORT_TEXTS.waitingAudio;
}

/**
 * Ningún renglón (ni tocado en esta pantalla ni viejo): el mismo conjunto
 * siempre, para no redibujar.
 */
const NONE_TOUCHED: ReadonlySet<number> = new Set();

/** Un renglón de «Datos» (se omite si no hay valor). */
function Datum({ label, value }: { label: string; value: string }) {
  if (value === '') return null;
  return (
    <div>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

interface AudioViewProps {
  id: number;
  /** En «Transcribir»: cierra el resultado (y se ofrece «Abrir en Audios»). */
  onClose?: () => void;
  /** Después de borrarlo. */
  onDeleted: () => void;
}

export function AudioView({ id, onClose, onDeleted }: AudioViewProps) {
  const titleId = useId();
  const retranscribeId = useId();
  const redoBannerId = useId();
  // Modal (copia, no se toca) no devuelve el foco, y «Volver a transcribir»
  // desaparece en cuanto se pide: el foco va al aviso, o al título.
  const focusAfter = useFocusAfterRender();
  const detail = useAudio(id);
  const limits = useAudioLimits();
  const folders = useCases();
  const retry = useRetryAudio();
  const remove = useDeleteAudio();
  const analyze = useAnalyzeAudio();
  const retranscribe = useRetranscribeAudio();
  const superuser = useIsSuperuser();
  const live = useLiveStore((state) => state.stages[id]);
  const [dialog, setDialog] = useState<'rename' | 'move' | 'retranscribe' | null>(null);
  const playback = useRef<PlaybackHandle>(null);
  const jump = useCallback((finding: Finding) => {
    playback.current?.jumpTo(finding.segment, finding.seconds);
  }, []);
  const jumpTo = useCallback((segment: number, seconds: number) => {
    playback.current?.jumpTo(segment, seconds);
  }, []);

  // F7, parte 2: los renglones corregidos aquí mientras el análisis se
  // rehace (sus hallazgos son del texto de antes) y si hay que decir
  // «Actualizando el análisis…». Se olvidan cuando el análisis termina.
  const [touched, setTouched] = useState<ReadonlySet<number>>(NONE_TOUCHED);
  const reanalyzingNow = detail.data ? isReanalyzing(detail.data.audio, live) : false;
  // Se ajusta al dibujar (no en un efecto): así no se ve un instante con
  // los hallazgos de antes apagados después de que el análisis terminó.
  const [wasReanalyzing, setWasReanalyzing] = useState(reanalyzingNow);
  if (wasReanalyzing !== reanalyzingNow) {
    setWasReanalyzing(reanalyzingNow);
    if (!reanalyzingNow) setTouched(NONE_TOUCHED);
  }
  const onCorrected = useCallback((position: number) => {
    setTouched((before) => new Set(before).add(position));
  }, []);
  const mayCorrect = detail.data ? detail.data.audio.mine || superuser : false;
  const lockedReason = detail.data ? lockReason(detail.data.audio, detail.data.canEdit) : null;
  const correction = useMemo<CorrectionOptions | undefined>(
    () => (mayCorrect ? { lockedReason, onCorrected } : undefined),
    [mayCorrect, lockedReason, onCorrected],
  );
  // Los renglones viejos y el análisis sin lo suyo: lo mismo para el texto,
  // la banda del tema y el panel, como en el reporte.
  const stale = useMemo(
    () =>
      detail.data
        ? staleSegments(
            detail.data.segments,
            detail.data.analysis?.analyzedAt ?? null,
            touched,
            reanalyzingNow,
          )
        : NONE_TOUCHED,
    [detail.data, touched, reanalyzingNow],
  );
  const shownAnalysis = useMemo(
    () => withoutStaleLines(detail.data?.analysis ?? null, stale, detail.data?.segments ?? []),
    [detail.data, stale],
  );

  const closeButton = onClose && (
    <button
      type="button"
      className="hud-icon-btn"
      aria-label={AUDIO_TEXTS.closeResult}
      title={AUDIO_TEXTS.closeResult}
      onClick={onClose}
    >
      <Icon name="close" />
    </button>
  );

  if (!detail.data && !detail.error) {
    return (
      <section className="hud-panel tr-result tr-result--carga">
        <AudioSkeleton kind="view" />
        {closeButton}
      </section>
    );
  }

  if (!detail.data) {
    const missing =
      detail.error instanceof ApiError &&
      (detail.error.status === 404 || detail.error.status === 403);
    return (
      <section className="hud-panel tr-result tr-result--aviso">
        <p role="alert" className="tr-error">
          {missing ? AUDIO_TEXTS.notFound : detail.error.message}
        </p>
        {closeButton}
      </section>
    );
  }

  const { audio, segments } = detail.data;
  const analysis = shownAnalysis;
  const status = shownStatus(audio.status, live);
  const folder = folders.data?.find((item) => item.id === audio.caseId);
  const speakerCount = new Set(segments.map((segment) => segment.speaker)).size;
  const canRetry = audio.mine && status === 'failed' && audio.playable;
  const reanalyzing = isReanalyzing(audio, live);
  const profiles = profilesBySpeaker(analysis?.insight ?? null);
  const canReanalyze = status === 'done' && (audio.mine || superuser);
  const reanalyze = () => {
    analyze.mutate(audio.id);
  };
  const canRetranscribe =
    status === 'done' && audio.playable && !audio.redoPending && (audio.mine || superuser);
  // En la pregunta y el aviso, solo el proveedor; el modelo va en «Datos».
  const engineToday = engineProvider(limits.data?.engine ?? '') || AUDIO_TEXTS.engineToday;
  const separatesToday = limits.data?.separatesSpeakers ?? null;
  const actionError = retry.error ?? remove.error ?? analyze.error ?? retranscribe.error;

  return (
    <article
      className="hud-panel tr-result hud-reveal"
      style={{ '--i': 3 } as CSSProperties}
      aria-labelledby={titleId}
    >
      <span aria-hidden="true" className="hud-scan" />
      <div className="tr-result-head">
        <div className="tr-result-title">
          <p className="hud-kicker">
            {onClose ? TRANSCRIBE_TEXTS.resultTitle : AUDIO_TEXTS.kicker}
          </p>
          <h3 id={titleId} tabIndex={-1}>
            <b>{audio.name}</b>
          </h3>
          <div className="tr-meta">
            <HudChip tone={STATUS_TONE[status]} live={isActive(status)}>
              {statusLabel(status)}
            </HudChip>
            <HudChip tone="slate" className="tr-chip">
              <Icon name="schedule" />
              {formatSeconds(audio.durationSeconds)}
            </HudChip>
            {status === 'done' && speakerCount > 0 && (
              <HudChip tone="slate" className="tr-chip">
                <Icon name="record_voice_over" />
                {AUDIO_TEXTS.speakers(speakerCount)}
              </HudChip>
            )}
            {analysis && !reanalyzing && (
              <HudChip tone={INTEREST_TONE[analysis.label]} dot>
                {ANALYSIS_TEXTS.headChip(analysis.label)}
              </HudChip>
            )}
            <HudChip tone="slate">{formatMexicoCity(audio.createdAt)}</HudChip>
            {folder && (
              <a
                className="hud-chip hud-chip--slate tr-chip tr-chip-enlace"
                href={caseHref(folder.id)}
              >
                <Icon name="folder" />
                {folder.name}
              </a>
            )}
          </div>
        </div>
        <div className="tr-actions caso-acciones">
          {canReanalyze && (
            <HudButton
              size="sm"
              variant="ghost"
              className="tr-btn"
              aria-label={reanalyzing ? undefined : ANALYSIS_TEXTS.reanalyzeLabel(audio.name)}
              title={ANALYSIS_TEXTS.reanalyzeHint}
              disabled={reanalyzing || analyze.isPending}
              onClick={reanalyze}
            >
              <Icon name="refresh" />
              {reanalyzing ? ANALYSIS_TEXTS.analyzing : ANALYSIS_TEXTS.reanalyze}
            </HudButton>
          )}
          {canRetranscribe && (
            <HudButton
              id={retranscribeId}
              size="sm"
              variant="ghost"
              className="tr-btn"
              aria-label={AUDIO_TEXTS.retranscribeLabel(audio.name)}
              title={AUDIO_TEXTS.retranscribeBody(engineToday, separatesToday)}
              disabled={retranscribe.isPending}
              onClick={() => {
                setDialog('retranscribe');
              }}
            >
              <Icon name="record_voice_over" />
              {AUDIO_TEXTS.retranscribe}
            </HudButton>
          )}
          <ReportButton
            subject={{ kind: 'audio', audioId: audio.id, name: audio.name }}
            disabledReason={reportBlocker(status)}
            className="tr-btn"
          />
          {audio.mine && (
            <>
              <HudButton
                size="sm"
                variant="ghost"
                className="tr-btn"
                onClick={() => {
                  setDialog('rename');
                }}
              >
                <Icon name="edit" />
                {AUDIO_TEXTS.rename}
              </HudButton>
              <HudButton
                size="sm"
                className="tr-btn"
                onClick={() => {
                  setDialog('move');
                }}
              >
                <Icon name="folder" />
                {AUDIO_TEXTS.move}
              </HudButton>
              {canRetry && (
                <HudButton
                  size="sm"
                  className="tr-btn"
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
              <ConfirmDelete
                what={AUDIO_TEXTS.deleteWhat(audio.name)}
                label={AUDIO_TEXTS.deleteLabel}
                verb={AUDIO_TEXTS.deleteVerb}
                busy={remove.isPending}
                onConfirm={() => {
                  remove.mutate(audio.id, { onSuccess: onDeleted });
                }}
              />
            </>
          )}
          {onClose && (
            <a className="hud-btn hud-btn--sm hud-btn--ghost tr-btn" href={audioHref(audio.id)}>
              <span>
                <Icon name="open_in_new" />
                {AUDIO_TEXTS.openPage}
              </span>
            </a>
          )}
          {closeButton}
        </div>
      </div>

      {!audio.mine && (
        <p className="tr-banner">
          <Icon name="visibility" />
          <span>{AUDIO_TEXTS.readOnly(audio.ownerName)}</span>
        </p>
      )}
      {status === 'failed' && (
        <div className="tr-banner tr-banner--falla" role="status">
          <Icon name="warning" />
          <div>
            <b>{AUDIO_TEXTS.failedTitle}</b>
            {audio.error && <span> · {audio.error}</span>}
            <span className="tr-banner-nota">{AUDIO_TEXTS.failedNoCharge}</span>
          </div>
        </div>
      )}
      {audio.redoPending && (
        <p id={redoBannerId} tabIndex={-1} className="tr-banner tr-banner--rehacer" role="status">
          <span aria-hidden="true" className="hud-radar tr-q-radar" />
          <span>{AUDIO_TEXTS.redoBanner(engineToday)}</span>
        </p>
      )}
      {status === 'done' && audio.error && (
        <div className="tr-banner tr-banner--falla" role="status">
          <Icon name="warning" />
          <span>{AUDIO_TEXTS.redoFailed(audio.error)}</span>
        </div>
      )}
      {actionError && (
        <p role="alert" className="tr-banner tr-banner--falla">
          <Icon name="warning" />
          <span>{actionError.message}</span>
        </p>
      )}

      {analysis?.insight && !reanalyzing && (
        <SubjectCard insight={analysis.insight} engine={analysis.summaryEngine} onJump={jumpTo} />
      )}

      <div className="tr-body">
        <AudioPlayback
          ref={playback}
          audio={audio}
          segments={segments}
          status={status}
          retentionDays={limits.data?.retentionDays}
          findings={analysis?.findings}
          profiles={profiles}
          redoPending={audio.redoPending}
          correction={correction}
        />
        <aside className="tr-side" aria-label={AUDIO_TEXTS.sideLabel}>
          <AnalysisPanel
            analysis={analysis}
            segments={segments}
            status={status}
            reanalyzing={reanalyzing}
            updating={reanalyzing && touched.size > 0}
            staleLines={analysis ? stale.size : 0}
            canReanalyze={canReanalyze}
            requesting={analyze.isPending}
            onReanalyze={reanalyze}
            onJump={jump}
            onJumpTo={jumpTo}
            canAddSuggestions={canReanalyze}
          />
          <div className="tr-side-block">
            <p className="hud-kicker">{AUDIO_TEXTS.dataTitle}</p>
            <dl className="tr-datos">
              <Datum label={AUDIO_TEXTS.duration} value={formatSeconds(audio.durationSeconds)} />
              <Datum label={AUDIO_TEXTS.engine} value={engineLabel(audio.engine) || audio.engine} />
              <Datum
                label={AUDIO_TEXTS.analysisEngine}
                value={analysis ? engineLabel(analysis.summaryEngine) : ''}
              />
              <Datum
                label={AUDIO_TEXTS.language}
                value={audio.language ? languageName(audio.language) : ''}
              />
              <Datum
                label={AUDIO_TEXTS.folder}
                value={folder?.name ?? (audio.caseId === null ? AUDIO_TEXTS.noFolder : '')}
              />
              <Datum label={AUDIO_TEXTS.owner} value={audio.ownerName} />
              <Datum label={AUDIO_TEXTS.uploaded} value={formatMexicoCity(audio.createdAt)} />
              <Datum
                label={AUDIO_TEXTS.finished}
                value={audio.finishedAt ? formatMexicoCity(audio.finishedAt) : ''}
              />
              <Datum label={AUDIO_TEXTS.size} value={formatSize(audio.sizeBytes)} />
              <Datum label={AUDIO_TEXTS.cost} value={costText(audio, status)} />
              <Datum
                label={AUDIO_TEXTS.purge}
                value={
                  audio.playable
                    ? AUDIO_TEXTS.purgeOn(formatDate(audio.purgeAt))
                    : AUDIO_TEXTS.purged
                }
              />
            </dl>
            {audio.mine && <p className="tr-summary-note">{AUDIO_TEXTS.deleteHint}</p>}
          </div>
        </aside>
      </div>

      {dialog === 'rename' && (
        <RenameDialog
          audio={audio}
          onClose={() => {
            setDialog(null);
          }}
        />
      )}
      {dialog === 'retranscribe' && (
        <RetranscribeDialog
          engine={limits.data?.engine ?? ''}
          separatesSpeakers={separatesToday}
          cost={audio.cost}
          free={superuser && !audio.mine}
          editedSegments={detail.data.editedSegments}
          pending={retranscribe.isPending}
          onConfirm={() => {
            retranscribe.mutate(audio.id, {
              onSettled: () => {
                setDialog(null);
                focusAfter([redoBannerId, titleId]);
              },
            });
          }}
          onClose={() => {
            setDialog(null);
            focusAfter([retranscribeId, titleId]);
          }}
        />
      )}
      {dialog === 'move' && (
        <MoveDialog
          audio={audio}
          onClose={() => {
            setDialog(null);
          }}
        />
      )}
    </article>
  );
}
