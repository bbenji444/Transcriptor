/**
 * La valoración de un audio (rediseño del 16/12/2026), arriba de la pestaña
 * «Resumen»: la palabra grande («Alta») con tres barras que se encienden
 * una tras otra, la categoría con su color y, abajo, el motivo.
 *
 * Es lo que antes eran dos chips sueltos en la banda del tema: Benji
 * preguntó qué era la valoración, así que la tarjeta lo dice en una línea
 * (`verdictHint`). El nivel del diccionario va debajo, aparte (`children`).
 *
 * La usa `AudioView`. No hace: no pide nada al servidor.
 */
import type { CSSProperties, ReactNode } from 'react';

import type { AiInsight, InterestLabel } from '../../services/audios';
import { INTEREST_TONE, interestWordStyle } from '../../ui/analysis';
import { categoryStyle } from '../../ui/insight';
import { INSIGHT_TEXTS } from '../../ui/texts';
import { HudChip } from '../ui/HudChip';

/** Cuántas barras se encienden en cada valoración (de tres). */
const LIT_BARS: Readonly<Record<InterestLabel, number>> = { none: 0, low: 1, medium: 2, high: 3 };
const BARS = [0, 1, 2] as const;

interface VerdictCardProps {
  insight: AiInsight;
  /** Lo que va debajo, aparte: el nivel del diccionario. */
  children?: ReactNode;
}

export function VerdictCard({ insight, children }: VerdictCardProps) {
  const level = insight.aiLevel;
  const lit = LIT_BARS[level];
  return (
    <section
      className="tr-veredicto"
      data-nivel={level}
      style={{ ...interestWordStyle(level), ...categoryStyle(insight.category) }}
      aria-label={INSIGHT_TEXTS.verdictKicker}
    >
      <p className="hud-kicker">{INSIGHT_TEXTS.verdictKicker}</p>
      <div className="tr-veredicto-fila">
        <p className="tr-veredicto-palabra">{INSIGHT_TEXTS.aiLevels[level]}</p>
        <span aria-hidden="true" className="tr-veredicto-barras">
          {BARS.map((bar) => (
            <i
              key={bar}
              className={bar < lit ? 'on' : undefined}
              style={{ '--i': bar } as CSSProperties}
            />
          ))}
        </span>
        <HudChip tone={INTEREST_TONE[level]} className="tr-chip tr-tema-cat">
          <span aria-hidden="true" className="color-3d" />
          {INSIGHT_TEXTS.categories[insight.category]}
        </HudChip>
      </div>
      <p className="tr-veredicto-motivo">{insight.aiLevelReason || INSIGHT_TEXTS.verdictHint}</p>
      {children && <div className="tr-veredicto-diccionario">{children}</div>}
    </section>
  );
}
