/**
 * El análisis de un audio, a un lado del texto (maqueta aprobada el
 * 09/12/2026, F4):
 *
 * - el **nivel de interés**: un medidor circular con su número, el nivel en
 *   palabras («ALTO») y «N temas · M hallazgos»;
 * - los **temas** que salieron, cada uno con su color y una barra de su
 *   nivel;
 * - los **hallazgos**: cada palabra del diccionario que se dijo, con lo que
 *   significa y su tiempo; al tocar uno, el audio y el texto van ahí
 *   (`onJump`);
 * - el **resumen**, con su nota («Revísalo contra el audio.» o, el breve,
 *   «las frases con más hallazgos») y cuándo se analizó; sin decir cómo ni
 *   con qué se hizo (regla de Benji, 11-12/12/2026).
 *
 * Mientras se vuelve a analizar se dice «Analizando…» encima de lo de antes;
 * si el audio está listo y todavía no tiene análisis, se dice y se ofrece
 * «Volver a analizar» (`onReanalyze`, solo a quien puede: `canReanalyze`).
 *
 * F7: lo del diccionario se marca como tal («Diccionario», bajo el nivel) y,
 * si el análisis lo hizo la IA, después de los hallazgos van sus temas para
 * la fiscalía (`AiTopicsBlock`) y sus posibles claves
 * (`CodeSuggestionsBlock`, con «Agregar al diccionario» a quien puede volver
 * a analizar); tocar uno lleva el audio a ese momento (`onJumpTo`). Lo de la
 * IA nunca cambia el nivel: es aparte. Mientras el audio se analiza (por
 * primera vez o de nuevo) se dice «Analizando…». F7, parte 2: si se rehace
 * por una corrección a mano, «Actualizando el análisis…» (`updating`); y si
 * hay renglones que cambiaron después del análisis (`staleLines`), la nota
 * del reporte: sus hallazgos y las citas de la IA no se muestran (`AudioView`
 * ya los quitó del análisis que llega aquí).
 *
 * Rediseño (16/12/2026): con `part` dibuja solo un pedazo, para repartirlo
 * en las pestañas de las notas: `level` (el nivel del diccionario, o que
 * falta el análisis), `evidence` (temas de la IA, hallazgos, temas del
 * diccionario y posibles claves) o `summary` (el resumen). Sin `part`, todo.
 *
 * Lo usa `AudioView`. No hace: no pide nada al servidor ni mueve el
 * reproductor (avisa con `onJump` y `onJumpTo`).
 */
import { type CSSProperties, useCallback, useMemo } from 'react';

import type { AudioAnalysis, AudioStatus, Finding, Segment } from '../../services/audios';
import {
  gaugeStyle,
  interestWordStyle,
  markTitle,
  spokenText,
  summaryNote,
  topicStyle,
} from '../../ui/analysis';
import { formatSeconds, isActive } from '../../ui/audios';
import { formatMexicoCity } from '../../ui/dates';
import { profilesBySpeaker, speakerTitle } from '../../ui/insight';
import { useSpeakerNames } from '../../ui/speakerNames';
import { ANALYSIS_TEXTS } from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { CountUp } from '../ui/CountUp';
import { Icon } from '../ui/Icon';
import { AiTopicsBlock } from './AiTopicsBlock';
import { CodeSuggestionsBlock } from './CodeSuggestionsBlock';

/** Radio del círculo del medidor dentro de su caja de 36 × 36 (la maqueta). */
const GAUGE_RADIUS = 15.9;
const GAUGE_CENTER = 18;
const GAUGE_STROKE = 3;
/** El medidor mide de 0 a 100 (`--gauge-offset` en transcriptor.css). */
const GAUGE_LENGTH = 100;

/**
 * El medidor circular del nivel con su número al centro. El número sube
 * hasta su valor (`CountUp`, 900 ms) al mismo paso que el anillo.
 */
function Gauge({ analysis }: { analysis: AudioAnalysis }) {
  const word = ANALYSIS_TEXTS.levels[analysis.label];
  return (
    <div
      className="tr-level-gauge"
      role="img"
      aria-label={ANALYSIS_TEXTS.gaugeLabel(analysis.level, word)}
      style={gaugeStyle(analysis.label, analysis.level)}
    >
      <svg viewBox="0 0 36 36" aria-hidden="true">
        <circle
          className="track"
          cx={GAUGE_CENTER}
          cy={GAUGE_CENTER}
          r={GAUGE_RADIUS}
          fill="none"
          strokeWidth={GAUGE_STROKE}
        />
        <circle
          className="fill"
          cx={GAUGE_CENTER}
          cy={GAUGE_CENTER}
          r={GAUGE_RADIUS}
          fill="none"
          strokeWidth={GAUGE_STROKE}
          pathLength={GAUGE_LENGTH}
        />
      </svg>
      <b aria-hidden="true">
        <CountUp value={analysis.level} />
      </b>
    </div>
  );
}

/** Un hallazgo: su cuenta de color, lo que se dijo, lo que significa y su tiempo. */
function FindingRow({
  finding,
  said,
  onJump,
}: {
  finding: Finding;
  said: string;
  onJump: (finding: Finding) => void;
}) {
  const time = formatSeconds(finding.seconds);
  const detail = finding.meaning ? `${finding.meaning} · ${finding.topicName}` : finding.topicName;
  return (
    <li>
      <button
        type="button"
        className="hud-row tr-find"
        style={topicStyle(finding.color)}
        aria-label={ANALYSIS_TEXTS.findingGo(said, time)}
        title={markTitle(finding)}
        onClick={() => {
          onJump(finding);
        }}
      >
        <span aria-hidden="true" className="color-3d" />
        <span className="tr-find-text">
          <b>{said}</b>
          <small>{detail}</small>
        </span>
        <span className="tr-find-time">{time}</span>
      </button>
    </li>
  );
}

interface AnalysisPanelProps {
  analysis: AudioAnalysis | null;
  segments: readonly Segment[];
  /** La etapa que se muestra. */
  status: AudioStatus;
  /** Se está volviendo a analizar (pedido o en curso). */
  reanalyzing: boolean;
  /**
   * Se rehace porque alguien corrigió a mano un renglón (F7, parte 2): se
   * dice «Actualizando el análisis…».
   */
  updating?: boolean;
  /**
   * Cuántos renglones cambiaron después del análisis (F7, parte 2): lo suyo
   * ya no viene en `analysis` y se dice por qué, como en el reporte.
   */
  staleLines?: number;
  /** Si quien ve puede pedir «Volver a analizar» (la dueña o un superusuario). */
  canReanalyze: boolean;
  /** Mientras se manda la petición. */
  requesting: boolean;
  onReanalyze: () => void;
  onJump: (finding: Finding) => void;
  /** Lleva el audio y el texto a ese renglón y segundo (lo de la IA; F7). */
  onJumpTo: (segment: number, seconds: number) => void;
  /** Si se ofrece «Agregar al diccionario» en las posibles claves (F7). */
  canAddSuggestions: boolean;
  /** Qué pedazo dibujar (rediseño del 16/12/2026); sin él, todo. */
  part?: AnalysisPart;
}

/** Los pedazos del análisis que van en pestañas distintas. */
export type AnalysisPart = 'all' | 'level' | 'evidence' | 'summary';

export function AnalysisPanel({
  analysis,
  segments,
  status,
  reanalyzing,
  updating = false,
  staleLines = 0,
  canReanalyze,
  requesting,
  onReanalyze,
  onJump,
  onJumpTo,
  canAddSuggestions,
  part = 'all',
}: AnalysisPanelProps) {
  const shows = (piece: Exclude<AnalysisPart, 'all'>) => part === 'all' || part === piece;
  const insight = analysis?.insight ?? null;
  const profiles = useMemo(() => profilesBySpeaker(insight), [insight]);
  const names = useSpeakerNames();
  const speakersBySegment = useCallback(
    (segment: number) => {
      const speaker = segments[segment]?.speaker;
      return speaker === undefined
        ? ''
        : speakerTitle(speaker, profiles.get(speaker), names[speaker]);
    },
    [segments, profiles, names],
  );
  const analyzingNote = (reanalyzing || status === 'analyzing') && (
    <p className="tr-analizando" role="status">
      <span aria-hidden="true" className="hud-radar tr-q-radar" />
      <span>{updating ? ANALYSIS_TEXTS.updatingNote : ANALYSIS_TEXTS.analyzingNote}</span>
    </p>
  );

  if (!analysis) {
    // Sin análisis, solo el pedazo del nivel dice por qué y ofrece pedirlo.
    if (!shows('level')) return null;
    let note: string = ANALYSIS_TEXTS.notAnalyzed;
    if (isActive(status)) note = ANALYSIS_TEXTS.waiting;
    if (status === 'failed') note = ANALYSIS_TEXTS.failed;
    const offer = status === 'done' && !reanalyzing && canReanalyze;
    return (
      <div className="tr-side-block">
        <p className="hud-kicker">{ANALYSIS_TEXTS.title}</p>
        {analyzingNote || <p className="tr-summary-note">{note}</p>}
        {offer && (
          <div className="tr-analisis-pide">
            <HudButton size="sm" className="tr-btn" disabled={requesting} onClick={onReanalyze}>
              <Icon name="refresh" />
              {ANALYSIS_TEXTS.reanalyze}
            </HudButton>
            <p className="tr-summary-note">{ANALYSIS_TEXTS.reanalyzeHint}</p>
          </div>
        )}
      </div>
    );
  }

  const note = summaryNote(analysis.summaryEngine);
  const findingCount = analysis.findings.length;
  return (
    <>
      {shows('level') && (
        <div className="tr-side-block">
          {analyzingNote}
          <div className="tr-level">
            <Gauge analysis={analysis} />
            <div>
              <p className="hud-kpi-label">{ANALYSIS_TEXTS.levelLabel}</p>
              {/* F7: el nivel sale del diccionario; la valoración de la IA va aparte. */}
              <p className="tr-level-fuente">{ANALYSIS_TEXTS.dictionaryTag}</p>
              <p
                className="hud-kpi-value tr-level-word"
                data-label={analysis.label}
                style={interestWordStyle(analysis.label)}
              >
                {ANALYSIS_TEXTS.levels[analysis.label]}
              </p>
              <p className="tr-level-counts">
                {ANALYSIS_TEXTS.counts(analysis.topics.length, findingCount)}
              </p>
            </div>
          </div>
          {staleLines > 0 && (
            <p className="tr-summary-note tr-analisis-viejo">
              {ANALYSIS_TEXTS.staleNote(staleLines)}
            </p>
          )}
        </div>
      )}
      {shows('evidence') && insight && (
        <AiTopicsBlock
          topics={insight.topics}
          speakersBySegment={speakersBySegment}
          onJump={onJumpTo}
        />
      )}
      {shows('evidence') && analysis.topics.length > 0 && (
        <div className="tr-side-block">
          <p className="hud-kicker tr-side-kicker">{ANALYSIS_TEXTS.topicsTitle}</p>
          <ul className="tr-topics">
            {analysis.topics.map((topic, index) => (
              <li
                key={`${String(topic.topicId)}-${topic.name}`}
                className="tr-topic"
                style={topicStyle(topic.color)}
                title={ANALYSIS_TEXTS.topicDetail(
                  topic.name,
                  topic.hits,
                  topic.distinct,
                  topic.score,
                )}
              >
                <span aria-hidden="true" className="color-3d" />
                <span className="tr-topic-name">{topic.name}</span>
                <span className="tr-topic-count">
                  {ANALYSIS_TEXTS.topicCount(topic.hits, topic.score)}
                </span>
                <span aria-hidden="true" className="tr-topic-bar">
                  <span
                    style={{ '--v': `${String(topic.score)}%`, '--i': index } as CSSProperties}
                  />
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {shows('evidence') && findingCount > 0 && (
        <div className="tr-side-block tr-side-block--lista">
          <p className="hud-kicker tr-side-kicker">{ANALYSIS_TEXTS.findingsTitle}</p>
          <ul className="tr-finds" aria-label={ANALYSIS_TEXTS.findingsLabel}>
            {analysis.findings.map((finding, index) => (
              <FindingRow
                // Los hallazgos no cambian de orden: su posición es su llave.
                key={index}
                finding={finding}
                said={spokenText(segments, finding)}
                onJump={onJump}
              />
            ))}
          </ul>
        </div>
      )}
      {shows('evidence') && insight && insight.codeSuggestions.length > 0 && (
        <CodeSuggestionsBlock
          suggestions={insight.codeSuggestions}
          canAdd={canAddSuggestions}
          busy={requesting || reanalyzing}
          onJump={onJumpTo}
          onReanalyze={onReanalyze}
        />
      )}
      {shows('summary') && (
        <div className="tr-side-block">
          <p className="hud-kicker tr-side-kicker">{ANALYSIS_TEXTS.summaryTitle}</p>
          <p className="tr-summary">{analysis.summary || ANALYSIS_TEXTS.summaryEmpty}</p>
          {note && <p className="tr-summary-note">{note}</p>}
          {analysis.analyzedAt && (
            <p className="tr-summary-note tr-summary-fecha">
              {ANALYSIS_TEXTS.analyzedAt(formatMexicoCity(analysis.analyzedAt))}
            </p>
          )}
        </div>
      )}
    </>
  );
}
