/**
 * La valoración de un audio (rediseño del 16/12/2026), arriba de la ficha:
 * un anillo de tres tramos que se encienden uno tras otro mientras la cifra
 * del centro sube contando (ADR-0012, 20/12/2026; antes eran tres barras),
 * la palabra grande («Alta»), la categoría con su color y, abajo, el motivo.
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
import { CountUp } from '../ui/CountUp';
import { HudChip } from '../ui/HudChip';

/** Cuántos tramos se encienden en cada valoración (de tres). */
const LIT_ARCS: Readonly<Record<InterestLabel, number>> = { none: 0, low: 1, medium: 2, high: 3 };
const ARCS = [0, 1, 2] as const;
/** El anillo, en un lienzo de 36: centro, radio y radio del aro punteado. */
const RING_CENTER = 18;
const RING_RADIUS = 14;
const RING_ORBIT = 17.2;
/** La vuelta entera mide 99 (`pathLength`): tres tramos de 29 con 4 de hueco. */
const RING_LENGTH = 99;
const ARC_LENGTH = 29;
const ARC_STEP = RING_LENGTH / ARCS.length;
/** Un tramo pintado y el resto de la vuelta en blanco. */
const ARC_DASHES = [ARC_LENGTH, RING_LENGTH - ARC_LENGTH].join(' ');

/**
 * El anillo de la valoración: tres tramos, encendidos los que tocan, y en el
 * centro cuántos de tres. Es adorno: la palabra de al lado ya lo dice.
 */
function LevelRing({ lit }: { lit: number }) {
  return (
    <span aria-hidden="true" className="tr-veredicto-anillo">
      <svg viewBox="0 0 36 36">
        <circle className="giro" cx={RING_CENTER} cy={RING_CENTER} r={RING_ORBIT} />
        {ARCS.map((arc) => (
          <circle
            key={arc}
            className={arc < lit ? 'on' : undefined}
            cx={RING_CENTER}
            cy={RING_CENTER}
            r={RING_RADIUS}
            pathLength={RING_LENGTH}
            strokeDasharray={ARC_DASHES}
            strokeDashoffset={-arc * ARC_STEP}
            style={{ '--i': arc } as CSSProperties}
          />
        ))}
      </svg>
      <b>
        <CountUp value={lit} />
        <small>/{ARCS.length}</small>
      </b>
    </span>
  );
}

interface VerdictCardProps {
  insight: AiInsight;
  /** Lo que va debajo, aparte: el nivel del diccionario. */
  children?: ReactNode;
}

export function VerdictCard({ insight, children }: VerdictCardProps) {
  const level = insight.aiLevel;
  const lit = LIT_ARCS[level];
  return (
    <section
      className="tr-veredicto"
      data-nivel={level}
      style={{ ...interestWordStyle(level), ...categoryStyle(insight.category) }}
      aria-label={INSIGHT_TEXTS.verdictKicker}
    >
      <p className="hud-kicker">{INSIGHT_TEXTS.verdictKicker}</p>
      <div className="tr-veredicto-fila">
        <LevelRing lit={lit} />
        <p className="tr-veredicto-palabra">{INSIGHT_TEXTS.aiLevels[level]}</p>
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
