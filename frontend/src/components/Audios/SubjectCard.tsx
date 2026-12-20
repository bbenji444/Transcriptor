/**
 * «Tema de la conversación» (F7, auditoría 3.2): una banda a todo lo ancho,
 * entre el encabezado del audio y el texto, para que se vea sin bajar (a
 * 900 px y a 375 px). Lleva:
 *
 * - el tema (un título corto y de qué trata); si el título es largo, va en
 *   letra de texto y no en Orbitron;
 * - los lugares y las fechas u horas que se mencionan: tocar uno lleva el
 *   audio y el texto a ese momento (`onJump`);
 * - a un lado, la categoría con su color, la valoración «Valoración: Alta»
 *   (aparte del nivel del diccionario, con su motivo al pasar el ratón) y
 *   los hablantes de los que se sabe su papel o su apodo, o que posiblemente
 *   son la misma voz que otra letra;
 * - abajo, «Revísalo contra el audio.».
 *
 * No dice cómo ni con qué se hizo, ni cuántos datos se descartaron por no
 * estar en el texto (regla de Benji, 11-12/12/2026: eso es del método y va
 * al log).
 *
 * Rediseño (16/12/2026): con `compact` es solo el tema y de qué trata (en
 * la pestaña «Resumen»); la valoración va en `VerdictCard`, los hablantes
 * en su lista y los lugares y horas en «Detalle» (`Mentions`).
 *
 * F8 (rediseño «Mesa de escucha»): el tema es el título del audio, así que
 * `AudioView` pide la tarjeta sin él (`titled={false}`): solo de qué trata.
 *
 * La usa `AudioView`. No hace: no pide nada ni mueve el reproductor (avisa
 * con `onJump`).
 */
import { type CSSProperties, useId } from 'react';

import type { AiInsight, Mention } from '../../services/audios';
import { INTEREST_TONE } from '../../ui/analysis';
import { formatSeconds, speakerColor } from '../../ui/audios';
import { categoryStyle, speakerTitle } from '../../ui/insight';
import { useSpeakerNames } from '../../ui/speakerNames';
import { INSIGHT_TEXTS } from '../../ui/texts';
import { HudChip } from '../ui/HudChip';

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

/** Los lugares y las fechas u horas que se mencionan, cada uno lleva a su momento. */
export function Mentions({
  insight,
  onJump,
}: {
  insight: AiInsight;
  onJump: (segment: number, seconds: number) => void;
}) {
  if (insight.places.length === 0 && insight.times.length === 0) return null;
  return (
    <div className="tr-menciones-bloque">
      <MentionLine label={INSIGHT_TEXTS.placesLabel} items={insight.places} onJump={onJump} />
      <MentionLine label={INSIGHT_TEXTS.timesLabel} items={insight.times} onJump={onJump} />
    </div>
  );
}

interface SubjectCardProps {
  insight: AiInsight;
  onJump: (segment: number, seconds: number) => void;
  /** Solo el tema y de qué trata (rediseño del 16/12/2026). */
  compact?: boolean;
  /**
   * Con `compact`: si lleva el título del tema. `AudioView` lo apaga porque
   * el tema ya es el título del audio (F8); queda solo de qué trata.
   */
  titled?: boolean;
}

export function SubjectCard({ insight, onJump, compact = false, titled = true }: SubjectCardProps) {
  const names = useSpeakerNames();
  const id = useId();
  const { title, description } = insight.subject;
  const level = INSIGHT_TEXTS.aiLevels[insight.aiLevel];
  const levelTitle = [insight.aiLevelReason, INSIGHT_TEXTS.aiLevelHint]
    .filter((part) => part !== '')
    .join(' · ');
  // Solo los hablantes de los que se sabe algo útil (papel, apodo o que son
  // la misma voz que otra letra).
  const voices = insight.speakers.filter(
    (profile) => profile.role !== 'unknown' || profile.alias !== null || profile.sameAs !== null,
  );
  const sideIndex = (index: number) => ({ '--i': index }) as CSSProperties;
  if (compact && !titled) {
    // Sin título ni descripción no queda nada que decir.
    if (!description) return null;
    return (
      <section
        className="tr-tema tr-tema--compacto"
        style={categoryStyle(insight.category)}
        aria-labelledby={id}
      >
        <div className="tr-tema-main">
          <p id={id} className="hud-kicker">
            {INSIGHT_TEXTS.subjectKicker}
          </p>
          <p>{description}</p>
        </div>
      </section>
    );
  }
  if (compact) {
    return (
      <section
        className="tr-tema tr-tema--compacto"
        style={categoryStyle(insight.category)}
        aria-labelledby={id}
      >
        <div className="tr-tema-main">
          <p className="hud-kicker">{INSIGHT_TEXTS.subjectKicker}</p>
          <h4 id={id}>{title || INSIGHT_TEXTS.subjectMissing}</h4>
          {description && <p>{description}</p>}
        </div>
      </section>
    );
  }
  return (
    <section className="tr-tema" style={categoryStyle(insight.category)} aria-labelledby={id}>
      <div className="tr-tema-main">
        <p className="hud-kicker">{INSIGHT_TEXTS.subjectKicker}</p>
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
                <span>{speakerTitle(profile.label, profile, names[profile.label])}</span>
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
      <p className="tr-tema-pie">{INSIGHT_TEXTS.subjectFoot}</p>
    </section>
  );
}
