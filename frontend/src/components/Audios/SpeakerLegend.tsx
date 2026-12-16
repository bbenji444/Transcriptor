/**
 * La leyenda de los hablantes, arriba del texto (F7, auditoría 3.3): cada
 * hablante con su color, su título («A · Quien llama» si la IA dijo su
 * papel; si no, «Hablante A»), su apodo si lo hay (punteado si la IA no está
 * segura) y una barrita con qué parte del tiempo habla, con su porcentaje
 * («<1 %» si habla, pero menos del 1 %).
 * Si la IA cree que es la misma voz que otra letra (el motor la partió),
 * lo dice al final: «posiblemente la misma voz que A».
 * Al final, si alguna letra quedó unida a mano con otra, la nota «Letras
 * unidas a mano: C → A» (F7, parte 2; ADR-0008; la misma del reporte), y si
 * algún renglón trae palabras dudosas, qué significa el subrayado punteado.
 *
 * Con `controls` (quien puede corregir; los pone `SpeakerMerge`), cada letra
 * lleva «Unir con…» y, si su «misma voz» todavía habla, el directo «Unir
 * con A»; la nota lleva «Separar C». Apagados, dicen por qué y siguen
 * recibiendo el foco (como el lápiz). Una letra que agregó el lápiz no se
 * une: su «Deshacer» no tendría qué separar (`machineSpeakers`).
 *
 * Con `naming` (quien puede corregir), cada título lleva un lápiz para
 * ponerle el nombre de la persona (`SpeakerNameEditor`, 16/12/2026); el
 * título dice ese nombre en vez del papel («A · Juan Pérez»).
 *
 * La usan `AudioPlayback` y `SpeakerMerge`. No hace: no calcula nada que no
 * esté en `ui/audios.ts` (`speakerShares`), `ui/insight.ts`
 * (`speakerTitle`) ni `ui/corrections.ts` (las letras unidas), ni pide nada
 * al servidor.
 */
import { type CSSProperties, useId, useMemo } from 'react';

import type { Segment, SpeakerProfile } from '../../services/audios';
import { speakerColor, speakerShares } from '../../ui/audios';
import {
  machineSpeakers,
  mergeButtonId,
  mergedSpeakers,
  sameVoiceTarget,
  splitButtonId,
} from '../../ui/corrections';
import { speakerTitle } from '../../ui/insight';
import { useSpeakerNames } from '../../ui/speakerNames';
import { AUDIO_TEXTS, INSIGHT_TEXTS, MERGE_TEXTS } from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { type LegendNaming, SpeakerNameEditor } from './SpeakerNameEditor';

const PERCENT = 100;

/** Lo que necesita la leyenda para unir y separar letras (F7, parte 2). */
export interface LegendControls {
  /** El comienzo de los `id` de sus botones (para regresarles el foco). */
  idPrefix: string;
  /** Por qué no se puede unir ni separar ahora, o `null`. */
  lockedReason: string | null;
  /**
   * Abre la ventana «Unir letras».
   *
   * @param from La letra que se va.
   * @param into La que se queda, si ya se sabe (el botón directo); si no, `null`.
   * @param opener El `id` del botón que la abrió (el foco regresa ahí).
   */
  onMerge: (from: string, into: string | null, opener: string) => void;
  /** «Separar C». */
  onSplit: (letter: string) => void;
  /** La letra que se está separando, o `null`. */
  splitting: string | null;
}

interface LockableButtonProps {
  id: string;
  label: string;
  /** El nombre para el lector de pantalla (dice qué letra). */
  name: string;
  /** Lo que dice al pasar el ratón cuando se puede usar. */
  hint: string;
  lockedReason: string | null;
  onClick: () => void;
}

/**
 * Un botón chico de la leyenda. Apagado con `aria-disabled` y no con
 * `disabled`, como el lápiz: así recibe el foco y se puede leer por qué.
 */
function LockableButton({ id, label, name, hint, lockedReason, onClick }: LockableButtonProps) {
  const reasonId = useId();
  const locked = lockedReason !== null;
  return (
    <>
      <HudButton
        id={id}
        variant="ghost"
        size="sm"
        className="tr-voz-unir"
        aria-label={name}
        aria-disabled={locked || undefined}
        aria-describedby={locked ? reasonId : undefined}
        title={lockedReason ?? hint}
        onClick={() => {
          if (!locked) onClick();
        }}
      >
        {label}
      </HudButton>
      {locked && (
        <span id={reasonId} hidden>
          {lockedReason}
        </span>
      )}
    </>
  );
}

interface SpeakerLegendProps {
  segments: readonly Segment[];
  /** Lo que dijo la IA de cada hablante, por su letra (vacío sin IA). */
  profiles: ReadonlyMap<string, SpeakerProfile>;
  /** Unir y separar letras; sin esto (solo lectura), solo la nota. */
  controls?: LegendControls;
  /** Ponerles nombre a los participantes; sin esto, solo se ve. */
  naming?: LegendNaming;
}

export function SpeakerLegend({ segments, profiles, controls, naming }: SpeakerLegendProps) {
  const names = useSpeakerNames();
  const shares = useMemo(() => speakerShares(segments), [segments]);
  const merged = useMemo(() => mergedSpeakers(segments), [segments]);
  const machine = useMemo(() => machineSpeakers(segments), [segments]);
  const present = shares.map(({ speaker }) => speaker);
  const hasDoubts = segments.some((segment) => segment.doubts.length > 0);
  const mergeable = controls !== undefined && present.length > 1;
  return (
    <ul className="tr-voces" aria-label={AUDIO_TEXTS.speakersLabel}>
      {shares.map(({ speaker, share }) => {
        const profile = profiles.get(speaker);
        const title = speakerTitle(speaker, profile, names[speaker]);
        const percent = Math.round(share * PERCENT);
        const spoke = share > 0;
        const color = speakerColor(speaker);
        const doubtful = profile?.aliasConfidence === 'low';
        const target = sameVoiceTarget(speaker, profile?.sameAs ?? null, present);
        const mergeLock =
          controls?.lockedReason ?? (machine.has(speaker) ? null : MERGE_TEXTS.addedByHand);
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
            {naming ? (
              <SpeakerNameEditor
                letter={speaker}
                title={title}
                name={names[speaker] ?? ''}
                naming={naming}
              />
            ) : (
              <span>{title}</span>
            )}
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
            {mergeable && target !== null && (
              <LockableButton
                id={mergeButtonId(controls.idPrefix, speaker, true)}
                label={MERGE_TEXTS.mergeWith(target)}
                name={MERGE_TEXTS.mergeWithLabel(speaker, target)}
                hint={MERGE_TEXTS.hint}
                lockedReason={mergeLock}
                onClick={() => {
                  controls.onMerge(
                    speaker,
                    target,
                    mergeButtonId(controls.idPrefix, speaker, true),
                  );
                }}
              />
            )}
            {/* Con dos letras y el directo, «Unir con…» no tendría otra que ofrecer. */}
            {mergeable && !(target !== null && present.length === 2) && (
              <LockableButton
                id={mergeButtonId(controls.idPrefix, speaker)}
                label={MERGE_TEXTS.choose}
                name={MERGE_TEXTS.chooseLabel(speaker)}
                hint={MERGE_TEXTS.hint}
                lockedReason={mergeLock}
                onClick={() => {
                  controls.onMerge(speaker, null, mergeButtonId(controls.idPrefix, speaker));
                }}
              />
            )}
          </li>
        );
      })}
      {merged.length > 0 && (
        <li className="tr-voz-nota tr-voz-unidas">
          <span>
            {MERGE_TEXTS.mergedNote(
              merged.map(({ letter, into }) => MERGE_TEXTS.mergedItem(letter, into)).join('; '),
            )}
          </span>
          {controls &&
            merged.map(({ letter }) => (
              <LockableButton
                key={letter}
                id={splitButtonId(controls.idPrefix, letter)}
                label={
                  controls.splitting === letter ? MERGE_TEXTS.splitting : MERGE_TEXTS.split(letter)
                }
                name={MERGE_TEXTS.splitLabel(letter)}
                hint={MERGE_TEXTS.splitHint}
                lockedReason={controls.lockedReason}
                onClick={() => {
                  controls.onSplit(letter);
                }}
              />
            ))}
        </li>
      )}
      {hasDoubts && <li className="tr-voz-nota">{INSIGHT_TEXTS.doubtsLegend}</li>}
    </ul>
  );
}
