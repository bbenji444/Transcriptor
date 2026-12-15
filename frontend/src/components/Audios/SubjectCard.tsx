/**
 * «Tema de la conversación» (F7, auditoría 3.2): una banda a todo lo ancho,
 * entre el encabezado del audio y el texto, para que se vea sin bajar (a
 * 900 px y a 375 px). Lleva:
 *
 * - el tema que dio la IA (un título corto y de qué trata), con la marca
 *   «IA»; si el título es largo, va en letra de texto y no en Orbitron;
 * - los lugares y las fechas u horas que se mencionan: tocar uno lleva el
 *   audio y el texto a ese momento (`onJump`);
 * - a un lado, la categoría con su color, la valoración propia de la IA
 *   (aparte del nivel del diccionario, con su motivo al pasar el ratón) y
 *   los hablantes de los que se sabe su papel o su apodo, o que la IA cree
 *   que son la misma voz que otra letra;
 * - abajo, quién lo hizo («Análisis por IA: … · revísalo contra el audio»)
 *   y cuántos datos se descartaron por no estar en el texto.
 *
 * La usa `AudioView`. No hace: no pide nada ni mueve el reproductor (avisa
 * con `onJump`).
 */
import { type CSSProperties, useId } from 'react';

import type { AiInsight, Mention } from '../../services/audios';
import { INTEREST_TONE } from '../../ui/analysis';
import { engineLabel, formatSeconds, speakerColor } from '../../ui/audios';
import { categoryStyle, speakerTitle } from '../../ui/insight';
import { ANALYSIS_TEXTS, INSIGHT_TEXTS } from '../../ui/texts';
import { HudChip } from '../ui/HudChip';
import { AiBadge } from './AiBadge';

/**
 * Desde cuántas letras el título deja Orbitron (que es ancha y en mayúsculas
 * se lee mal en renglones largos) por la letra de texto.
 */
const LONG_TITLE_CHARS = 48;

/** Un renglón de menciones: su rótulo y un botón por mención, con su tiempo. */
function MentionLine({
  label,
  items,
  onJump,
}: {
  label: string;
  items: readonly Mention[];
  onJump: (segment: number, seconds: number) => void;
}) {
  if (items.length === 0) return null;
  return (
    <p className="tr-menciones">
      <span className="tr-menciones-rotulo">{label}</span>{' '}
      {items.map((item, index) => {
        const time = formatSeconds(item.seconds);
        return (
          <button
            // Las menciones no cambian de orden: su posición es su llave.
            key={index}
            type="button"
            className="tr-mencion"
            aria-label={INSIGHT_TEXTS.mentionGo(item.text, time)}
            title={INSIGHT_TEXTS.mentionGo(item.text, time)}
            onClick={() => {
              onJump(item.segment, item.seconds);
            }}
          >
            {item.text} <small>{time}</small>
          </button>
        );
      })}
    </p>
  );
}

interface SubjectCardProps {
  insight: AiInsight;
  /** El motor del análisis (`analysis.summaryEngine`). */
  engine: string;
  onJump: (segment: number, seconds: number) => void;
}

export function SubjectCard({ insight, engine, onJump }: SubjectCardProps) {
  const id = useId();
  const { title, description } = insight.subject;
  const level = ANALYSIS_TEXTS.levels[insight.aiLevel];
  const levelTitle = [insight.aiLevelReason, INSIGHT_TEXTS.aiLevelHint]
    .filter((part) => part !== '')
    .join(' · ');
  // Solo los hablantes de los que la IA dijo algo útil (papel, apodo o
  // que son la misma voz que otra letra).
  const voices = insight.speakers.filter(
    (profile) => profile.role !== 'unknown' || profile.alias !== null || profile.sameAs !== null,
  );
  const sideIndex = (index: number) => ({ '--i': index }) as CSSProperties;
  return (
    <section className="tr-tema" style={categoryStyle(insight.category)} aria-labelledby={id}>
      <div className="tr-tema-main">
        <p className="hud-kicker">
          {INSIGHT_TEXTS.subjectKicker} <AiBadge />
        </p>
        {/* h4: es una sección del audio, cuyo nombre es el h3 de AudioView. */}
        <h4 id={id} className={title.length > LONG_TITLE_CHARS ? 'tr-tema-largo' : undefined}>
          {title || INSIGHT_TEXTS.subjectMissing}
        </h4>
        {description && <p>{description}</p>}
        <MentionLine label={INSIGHT_TEXTS.placesLabel} items={insight.places} onJump={onJump} />
        <MentionLine label={INSIGHT_TEXTS.timesLabel} items={insight.times} onJump={onJump} />
      </div>
      <div className="tr-tema-side">
        <span style={sideIndex(0)}>
          <HudChip tone="slate" className="tr-chip tr-tema-cat">
            <span aria-hidden="true" className="color-3d" />
            {INSIGHT_TEXTS.categories[insight.category]}
          </HudChip>
        </span>
        {/* HudChip es copia del localizador (no lleva title): el motivo va en
            quien la envuelve. */}
        <span style={sideIndex(1)} title={levelTitle}>
          <HudChip tone={INTEREST_TONE[insight.aiLevel]}>
            {INSIGHT_TEXTS.aiLevelChip(level)}
            <span className="sr-only">
              {' · '}
              {levelTitle}
            </span>
          </HudChip>
        </span>
        {voices.length > 0 && (
          <ul className="tr-tema-voces" style={sideIndex(2)} aria-label={INSIGHT_TEXTS.voicesLabel}>
            {voices.map((profile) => (
              <li
                key={profile.label}
                className="tr-voz"
                style={{ '--hab': speakerColor(profile.label) } as CSSProperties}
              >
                <span
                  aria-hidden="true"
                  className="color-3d"
                  style={{ '--color-3d': speakerColor(profile.label) } as CSSProperties}
                />
                <span>{speakerTitle(profile.label, profile)}</span>
                {profile.alias && (
                  <span
                    className={
                      profile.aliasConfidence === 'low'
                        ? 'tr-voz-alias tr-voz-alias--duda'
                        : 'tr-voz-alias'
                    }
                    title={profile.aliasConfidence === 'low' ? INSIGHT_TEXTS.aliasDoubt : undefined}
                  >
                    {INSIGHT_TEXTS.alias(profile.alias)}
                  </span>
                )}
                {/* El `title` no sale con el dedo ni lo lee un lector de pantalla. */}
                {profile.alias && profile.aliasConfidence === 'low' && (
                  <span className="sr-only">{INSIGHT_TEXTS.aliasDoubtSr}</span>
                )}
                {profile.sameAs && (
                  <span className="tr-voz-misma">{INSIGHT_TEXTS.sameAs(profile.sameAs)}</span>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
      <p className="tr-tema-pie">
        {INSIGHT_TEXTS.subjectFoot(engineLabel(engine) || engine)}
        {insight.discarded > 0 && <> · {INSIGHT_TEXTS.discarded(insight.discarded)}</>}
      </p>
    </section>
  );
}
