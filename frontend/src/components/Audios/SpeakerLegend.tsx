/**
 * La leyenda de los hablantes, arriba del texto (F7, auditoría 3.3): cada
 * hablante con su color, su título («A · Quien llama» si la IA dijo su
 * papel; si no, «Hablante A»), su apodo si lo hay (punteado si la IA no está
 * segura) y una barrita con qué parte del tiempo habla, con su porcentaje
 * («<1 %» si habla, pero menos del 1 %).
 * Si la IA cree que es la misma voz que otra letra (el motor la partió),
 * lo dice al final: «posiblemente la misma voz que A».
 * Al final, si algún renglón trae palabras dudosas, qué significa el
 * subrayado punteado.
 *
 * La usa `AudioPlayback`. No hace: no calcula nada que no esté en
 * `ui/audios.ts` (`speakerShares`) ni en `ui/insight.ts` (`speakerTitle`).
 */
import { type CSSProperties, useMemo } from 'react';

import type { Segment, SpeakerProfile } from '../../services/audios';
import { speakerColor, speakerShares } from '../../ui/audios';
import { speakerTitle } from '../../ui/insight';
import { AUDIO_TEXTS, INSIGHT_TEXTS } from '../../ui/texts';

const PERCENT = 100;

interface SpeakerLegendProps {
  segments: readonly Segment[];
  /** Lo que dijo la IA de cada hablante, por su letra (vacío sin IA). */
  profiles: ReadonlyMap<string, SpeakerProfile>;
}

export function SpeakerLegend({ segments, profiles }: SpeakerLegendProps) {
  const shares = useMemo(() => speakerShares(segments), [segments]);
  const hasDoubts = segments.some((segment) => segment.doubts.length > 0);
  return (
    <ul className="tr-voces" aria-label={AUDIO_TEXTS.speakersLabel}>
      {shares.map(({ speaker, share }) => {
        const profile = profiles.get(speaker);
        const title = speakerTitle(speaker, profile);
        const percent = Math.round(share * PERCENT);
        const spoke = share > 0;
        const color = speakerColor(speaker);
        const doubtful = profile?.aliasConfidence === 'low';
        return (
          <li
            key={speaker}
            className="tr-voz"
            style={{ '--hab': color } as CSSProperties}
            title={INSIGHT_TEXTS.shareTitle(title, percent, spoke)}
          >
            <span
              aria-hidden="true"
              className="color-3d"
              style={{ '--color-3d': color } as CSSProperties}
            />
            <span>{title}</span>
            {profile?.alias && (
              <span
                className={doubtful ? 'tr-voz-alias tr-voz-alias--duda' : 'tr-voz-alias'}
                title={doubtful ? INSIGHT_TEXTS.aliasDoubt : undefined}
              >
                {INSIGHT_TEXTS.alias(profile.alias)}
              </span>
            )}
            {profile?.alias && doubtful && (
              <span className="sr-only">{INSIGHT_TEXTS.aliasDoubtSr}</span>
            )}
            <span aria-hidden="true" className="tr-voz-barra">
              <i style={{ '--s': share } as CSSProperties} />
            </span>
            <span className="tr-voz-pct">{INSIGHT_TEXTS.sharePercent(percent, spoke)}</span>
            {profile?.sameAs && (
              <span className="tr-voz-misma">{INSIGHT_TEXTS.sameAs(profile.sameAs)}</span>
            )}
          </li>
        );
      })}
      {hasDoubts && <li className="tr-voz-nota">{INSIGHT_TEXTS.doubtsLegend}</li>}
    </ul>
  );
}
