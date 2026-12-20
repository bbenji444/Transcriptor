/**
 * Un audio abierto (maqueta aprobada el 09/12/2026, «Resultado»): su nombre
 * con su estado, duración, hablantes, fecha y carpeta; el reproductor con el
 * texto por hablante (`AudioPlayback`); a un lado sus datos (idioma,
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
 * botón si se canceló), no al inicio de la página. «Datos» no dice con qué
 * se transcribió ni analizó (regla de Benji, 11-12/12/2026). Mientras carga,
 * la silueta del audio (`AudioSkeleton`), no «Cargando…».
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
 * Rediseño (16/12/2026, al estilo de Fireflies, con los componentes de
 * siempre): arriba, el nombre con sus chips y solo «Volver a analizar» y
 * «Generar reporte» a la vista (lo demás en «Más acciones», y borrar como
 * ícono que pregunta); abajo, dos columnas que llenan la pantalla. A la
 * izquierda, las notas en pestañas: «Resumen» (el tema, la valoración con
 * el nivel del diccionario y los participantes), «Fiscalía» (temas con su
 * cita, hallazgos y posibles claves) y «Detalle» (lugares y fechas, el
 * resumen y los datos del archivo). A la derecha, el texto con su buscador
 * y el reproductor fijo abajo. En pantallas angostas, una columna.
 *
 * F8, rediseño «Mesa de escucha» (ADR-0011, maqueta del 20/12/2026): el
 * título es el asunto de la conversación (sin él, el nombre del archivo) y
 * debajo van sus datos en una línea; a la vista queda una sola acción,
 * «Generar reporte», y «Volver a analizar» pasa a «Más acciones». La ficha
 * de la izquierda ya no tiene pestañas: va de corrido, en el orden en que
 * se pregunta: ¿importa? (la valoración y el nivel), ¿de qué trata?,
 * ¿quién habla? y ¿dónde está lo importante? (temas, hallazgos, posibles
 * claves, lugares y fechas). Los datos del archivo quedan al final,
 * plegados.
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
import { useDemoStore } from '../../store/demo';
import { useLiveStore } from '../../store/live';
import { useUploadsStore } from '../../store/uploads';
import { isReanalyzing } from '../../ui/analysis';
import { lockReason, staleSegments, withoutStaleLines } from '../../ui/corrections';
import { SpeakerNamesContext } from '../../ui/speakerNames';
import {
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
import { audioHref, caseHref, goTo, sectionHref } from '../../ui/route';
import { tiltHandlers } from '../../ui/tilt';
import {
  ANALYSIS_TEXTS,
  AUDIO_TEXTS,
  CORRECTION_TEXTS,
  REPORT_TEXTS,
  TRANSCRIBE_TEXTS,
} from '../../ui/texts';
import { ConfirmDelete } from '../ConfirmDelete';
import { ReportButton } from '../Reports/ReportButton';
import { StateNotice } from '../StateNotice';
import { HudChip } from '../ui/HudChip';
import { Icon } from '../ui/Icon';
import { AnalysisPanel } from './AnalysisPanel';
import { type AudioAction, AudioActionsMenu } from './AudioActionsMenu';
import { AudioSkeleton } from './AudioSkeleton';
import { MoveDialog, RenameDialog } from './AudioDialogs';
import { AudioPlayback, type CorrectionOptions, type PlaybackHandle } from './AudioPlayback';
import { RetranscribeDialog } from './RetranscribeDialog';
import { SpeakerLegend } from './SpeakerLegend';
import { SpeakerMerge } from './SpeakerMerge';
import { Mentions, SubjectCard } from './SubjectCard';
import { VerdictCard } from './VerdictCard';

/** Lo que dice el renglón «Costo» según en qué va el audio. */
/** En cuántas tiras se parte el piso de cuadrícula para que la ola se vea continua. */
const FLOOR_STRIPS = 28;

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
  const redoBannerId = useId();
  // Modal (copia, no se toca) no devuelve el foco, y «Volver a transcribir»
  // desaparece en cuanto se pide: el foco va al aviso, o al título.
  const focusAfter = useFocusAfterRender();
  const detail = useAudio(id);
  // «Cabina»: la tarjeta de la ficha bajo el ratón se inclina hacia él.
  const tilt = useMemo(() => tiltHandlers(), []);
  const limits = useAudioLimits();
  const folders = useCases();
  const retry = useRetryAudio();
  const remove = useDeleteAudio();
  const analyze = useAnalyzeAudio();
  const retranscribe = useRetranscribeAudio();
  const superuser = useIsSuperuser();
  const startDemo = useDemoStore((state) => state.start);
  const selectResult = useUploadsStore((state) => state.select);
  const live = useLiveStore((state) => state.stages[id]);
  const [dialog, setDialog] = useState<'rename' | 'move' | 'retranscribe' | null>(null);
  const menuId = useId();
  // Mientras se corrige un renglón, «Unir letras» se apaga (como antes en la leyenda).
  const [editingLine, setEditingLine] = useState(false);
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
  // «Unir letras» mueve varios renglones de una vez: cada uno cuenta como corregido.
  const onManyCorrected = useCallback((positions: readonly number[]) => {
    setTouched((before) => {
      const next = new Set(before);
      for (const position of positions) next.add(position);
      return next;
    });
  }, []);
  // Al unir o separar, los renglones de abajo cambian de lugar: lo tocado se
  // recorre con ellos, y los que cambiaron cuentan como corregidos.
  const onJoined = useCallback((position: number, change: 'removed' | 'added') => {
    const shift = change === 'removed' ? -1 : 1;
    setTouched((before) => {
      const next = new Set<number>();
      for (const touched of before) next.add(touched > position ? touched + shift : touched);
      next.add(position);
      if (change === 'added') next.add(position + 1);
      return next;
    });
  }, []);
  const mayCorrect = detail.data ? detail.data.audio.mine || superuser : false;
  const lockedReason = detail.data ? lockReason(detail.data.audio, detail.data.canEdit) : null;
  const correction = useMemo<CorrectionOptions | undefined>(
    () => (mayCorrect ? { lockedReason, onCorrected, onJoined } : undefined),
    [mayCorrect, lockedReason, onCorrected, onJoined],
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
        <StateNotice
          icon={missing ? 'history' : 'warning'}
          tone="error"
          title={missing ? AUDIO_TEXTS.notFound : AUDIO_TEXTS.loadFailed}
          body={missing ? AUDIO_TEXTS.notFoundHint : detail.error.message}
        />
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
  const separatesToday = limits.data?.separatesSpeakers ?? null;
  const actionError = retry.error ?? remove.error ?? analyze.error ?? retranscribe.error;

  const insight = reanalyzing ? null : (analysis?.insight ?? null);
  const textReady =
    status === 'done' || status === 'analyzing' || (audio.redoPending && segments.length > 0);
  const hasEvidence =
    analysis !== null &&
    (analysis.findings.length > 0 ||
      analysis.topics.length > 0 ||
      (analysis.insight?.topics.length ?? 0) > 0 ||
      (analysis.insight?.codeSuggestions.length ?? 0) > 0);
  const hasMentions = insight !== null && (insight.places.length > 0 || insight.times.length > 0);
  // El asunto es el título; sin él, el nombre del archivo (que entonces no
  // se repite entre los datos). No se quita mientras se vuelve a analizar.
  const subject = detail.data.analysis?.insight?.subject.title ?? '';
  const heading = subject || audio.name;
  const analysisProps = {
    analysis,
    segments,
    status,
    reanalyzing,
    updating: reanalyzing && touched.size > 0,
    staleLines: analysis ? stale.size : 0,
    canReanalyze,
    requesting: analyze.isPending,
    onReanalyze: reanalyze,
    onJump: jump,
    onJumpTo: jumpTo,
    canAddSuggestions: canReanalyze,
  };
  const actions: AudioAction[] = [];
  if (canReanalyze) {
    actions.push({
      id: 'reanalyze',
      icon: 'refresh',
      label: reanalyzing ? ANALYSIS_TEXTS.analyzing : ANALYSIS_TEXTS.reanalyze,
      title: ANALYSIS_TEXTS.reanalyzeHint,
      disabled: reanalyzing || analyze.isPending,
      onSelect: reanalyze,
    });
  }
  if (canRetranscribe) {
    actions.push({
      id: 'retranscribe',
      icon: 'record_voice_over',
      label: AUDIO_TEXTS.retranscribe,
      title: AUDIO_TEXTS.retranscribeBody(separatesToday),
      disabled: retranscribe.isPending,
      onSelect: () => {
        setDialog('retranscribe');
      },
    });
  }
  if (audio.mine) {
    actions.push(
      {
        id: 'rename',
        icon: 'edit',
        label: AUDIO_TEXTS.rename,
        onSelect: () => {
          setDialog('rename');
        },
      },
      {
        id: 'move',
        icon: 'folder',
        label: AUDIO_TEXTS.move,
        onSelect: () => {
          setDialog('move');
        },
      },
    );
  }
  // La demostración (ADR-0013): solo superusuarios, con un audio ya listo.
  if (superuser && status === 'done') {
    actions.push({
      id: 'demo',
      icon: 'smart_display',
      label: TRANSCRIBE_TEXTS.demoAction,
      title: TRANSCRIBE_TEXTS.demoHint,
      onSelect: () => {
        startDemo(audio);
        // Se ve en «Transcribir», con el resultado cerrado hasta que termine.
        selectResult(null);
        goTo(sectionHref('transcribir'));
      },
    });
  }
  if (canRetry) {
    actions.push({
      id: 'retry',
      icon: 'refresh',
      label: TRANSCRIBE_TEXTS.retry,
      title: TRANSCRIBE_TEXTS.retryLabel(audio.name),
      disabled: retry.isPending,
      onSelect: () => {
        retry.mutate(audio.id);
      },
    });
  }

  const speakers =
    textReady && segments.length > 0 ? (
      <div className="tr-side-block tr-participantes">
        <p className="hud-kicker tr-side-kicker">{AUDIO_TEXTS.participantsTitle}</p>
        {correction ? (
          <SpeakerMerge
            audioId={audio.id}
            segments={segments}
            profiles={profiles}
            lockedReason={editingLine ? CORRECTION_TEXTS.lockedOther : lockedReason}
            onChanged={onManyCorrected}
            naming={{ audioId: audio.id, lockedReason }}
          />
        ) : (
          <SpeakerLegend segments={segments} profiles={profiles} />
        )}
      </div>
    ) : null;

  // Los datos del archivo van en la misma ficha que la valoración, justo
  // debajo (Benji, 21/12/2026).
  const dataBlock = (
    <details className="tr-side-block tr-ficha-datos" open>
      <summary className="hud-kicker">
        {AUDIO_TEXTS.dataTitle}
        <Icon name="expand_more" />
      </summary>
      <dl className="tr-datos">
        <Datum label={AUDIO_TEXTS.duration} value={formatSeconds(audio.durationSeconds)} />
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
            audio.playable ? AUDIO_TEXTS.purgeOn(formatDate(audio.purgeAt)) : AUDIO_TEXTS.purged
          }
        />
      </dl>
      {audio.mine && <p className="tr-summary-note">{AUDIO_TEXTS.deleteHint}</p>}
    </details>
  );

  return (
    <SpeakerNamesContext.Provider value={detail.data.speakerNames}>
      <article
        className="tr-result tr-result--notas tr-mesa hud-reveal"
        style={{ '--i': 3 } as CSSProperties}
        aria-labelledby={titleId}
      >
        <header className="tr-result-head tr-cab">
          <div className="tr-result-title">
            <p className="hud-kicker">
              {onClose ? TRANSCRIBE_TEXTS.resultTitle : AUDIO_TEXTS.kicker}
            </p>
            <h3 id={titleId} tabIndex={-1}>
              <b>{heading}</b>
            </h3>
            <div className="tr-meta tr-cab-meta">
              <HudChip tone={STATUS_TONE[status]} live={isActive(status)}>
                {statusLabel(status)}
              </HudChip>
              {heading !== audio.name && <span className="tr-cab-archivo">{audio.name}</span>}
              <span>{formatSeconds(audio.durationSeconds)}</span>
              {status === 'done' && speakerCount > 0 && (
                <span>{AUDIO_TEXTS.speakers(speakerCount)}</span>
              )}
              <span>{formatMexicoCity(audio.createdAt)}</span>
              {folder && (
                <a className="tr-cab-carpeta" href={caseHref(folder.id)}>
                  <Icon name="folder" />
                  {folder.name}
                </a>
              )}
            </div>
          </div>
          <div className="tr-actions tr-cab-acciones">
            <ReportButton
              subject={{ kind: 'audio', audioId: audio.id, name: audio.name }}
              disabledReason={reportBlocker(status)}
              className="tr-btn"
            />
            {onClose && (
              <a className="hud-btn hud-btn--sm hud-btn--ghost tr-btn" href={audioHref(audio.id)}>
                <span>
                  <Icon name="open_in_new" />
                  {AUDIO_TEXTS.openPage}
                </span>
              </a>
            )}
            <AudioActionsMenu actions={actions} id={menuId} />
            {audio.mine && (
              <ConfirmDelete
                what={AUDIO_TEXTS.deleteWhat(audio.name)}
                label={AUDIO_TEXTS.deleteLabel}
                verb={AUDIO_TEXTS.deleteVerb}
                busy={remove.isPending}
                icon={<Icon name="delete" />}
                onConfirm={() => {
                  remove.mutate(audio.id, { onSuccess: onDeleted });
                }}
              />
            )}
            {closeButton}
          </div>
        </header>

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
            <span>{AUDIO_TEXTS.redoBanner}</span>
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

        <div className="tr-lienzo">
          <aside className="tr-notas" aria-label={AUDIO_TEXTS.notesLabel}>
            <div className="tr-notas-panel" {...tilt}>
              {/* ¿Importa? */}
              {insight ? (
                <VerdictCard insight={insight} data={dataBlock}>
                  <AnalysisPanel {...analysisProps} part="level" />
                </VerdictCard>
              ) : (
                <>
                  <AnalysisPanel {...analysisProps} part="level" />
                  {dataBlock}
                </>
              )}
              {/* ¿De qué trata? */}
              {insight ? (
                <SubjectCard insight={insight} onJump={jumpTo} compact titled={subject === ''} />
              ) : (
                <AnalysisPanel {...analysisProps} part="summary" />
              )}
              {/* ¿Quién habla? */}
              {speakers}
              {/* ¿Dónde está lo importante? */}
              {hasEvidence ? (
                <AnalysisPanel {...analysisProps} part="evidence" />
              ) : (
                analysis && (
                  <div className="tr-side-block">
                    <p className="hud-kicker tr-side-kicker">{ANALYSIS_TEXTS.findingsTitle}</p>
                    <p className="tr-summary-note">{AUDIO_TEXTS.evidenceEmpty}</p>
                  </div>
                )
              )}
              {insight && hasMentions && (
                <div className="tr-side-block">
                  <p className="hud-kicker tr-side-kicker">{AUDIO_TEXTS.mentionsTitle}</p>
                  <Mentions insight={insight} onJump={jumpTo} />
                </div>
              )}
              {insight && <AnalysisPanel {...analysisProps} part="summary" />}
            </div>
          </aside>
          <section className="tr-texto" aria-label={AUDIO_TEXTS.transcriptLabel}>
            {/* El piso de cuadrícula en 3D: tiras que suben y bajan una tras otra,
                como una ola que lo recorre (Benji, 21/12/2026). Solo adorno. */}
            <div aria-hidden="true" className="tr-piso">
              {Array.from({ length: FLOOR_STRIPS }, (_, strip) => (
                <i key={strip} />
              ))}
            </div>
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
              speakersOutside
              onEditingChange={setEditingLine}
            />
          </section>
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
            separatesSpeakers={separatesToday}
            cost={audio.cost}
            free={superuser && !audio.mine}
            editedSegments={detail.data.editedSegments}
            joinedSegments={detail.data.joinedSegments}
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
              focusAfter([menuId, titleId]);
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
    </SpeakerNamesContext.Provider>
  );
}
