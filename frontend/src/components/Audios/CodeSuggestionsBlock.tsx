/**
 * «Posibles claves» (F7): palabras que la IA cree que están en clave y que
 * no están en el diccionario. No se agregan solas: cada una lleva lo que
 * significaría, la cita y su tiempo (lleva el audio ahí) y, a quien puede
 * («Volver a analizar»: la dueña o un superusuario), «Agregar al
 * diccionario», que abre `AddSuggestionDialog`.
 *
 * Al agregarla, el renglón lo dice («Agregada a “Narcotráfico”…») con una
 * palomita y ofrece «Volver a analizar», para que se marque en este audio;
 * mientras se pide o corre el análisis (`busy`), ese botón se apaga y dice
 * «Analizando…», como el principal.
 * Lo agregado se recuerda mientras el bloque está abierto (un conjunto de
 * términos).
 *
 * Lo usa `AnalysisPanel`. No hace: no vuelve a analizar por su cuenta
 * (avisa con `onReanalyze`).
 */
import { type CSSProperties, useState } from 'react';

import type { AiTopic } from '../../services/audios';
import { formatSeconds } from '../../ui/audios';
import { ANALYSIS_TEXTS, INSIGHT_TEXTS } from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { Icon } from '../ui/Icon';
import { AddSuggestionDialog } from './AddSuggestionDialog';
import { AiBadge } from './AiBadge';

interface CodeSuggestionsBlockProps {
  suggestions: readonly AiTopic[];
  /** Solo quien puede volver a analizar: la dueña o un superusuario. */
  canAdd: boolean;
  /** Se está pidiendo o corriendo «Volver a analizar»: no se pide otra vez. */
  busy: boolean;
  onJump: (segment: number, seconds: number) => void;
  onReanalyze: () => void;
}

export function CodeSuggestionsBlock({
  suggestions,
  canAdd,
  busy,
  onJump,
  onReanalyze,
}: CodeSuggestionsBlockProps) {
  // Término → nombre del tema donde se agregó.
  const [added, setAdded] = useState<ReadonlyMap<string, string>>(new Map());
  const [adding, setAdding] = useState<AiTopic | null>(null);
  return (
    <div className="tr-side-block">
      <p className="hud-kicker tr-side-kicker">
        {INSIGHT_TEXTS.suggestionsTitle} <AiBadge />
      </p>
      <p className="tr-summary-note">{INSIGHT_TEXTS.suggestionsHint}</p>
      <ul className="tr-sugerencias">
        {suggestions.map((suggestion, index) => {
          const time = formatSeconds(suggestion.evidence.seconds);
          const topicName = added.get(suggestion.term);
          return (
            <li
              // Las sugerencias no cambian de orden: su posición es su llave.
              key={index}
              className="tr-sugerencia"
              style={{ '--i': index } as CSSProperties}
            >
              <div className="tr-sugerencia-texto">
                <b>{suggestion.term}</b>
                {suggestion.meaning && <small>{suggestion.meaning}</small>}
                {suggestion.evidence.quote && (
                  <q className="tr-cita">{suggestion.evidence.quote}</q>
                )}
              </div>
              <div className="tr-sugerencia-acciones">
                <button
                  type="button"
                  className="tr-mencion"
                  aria-label={INSIGHT_TEXTS.topicGo(suggestion.term, time)}
                  title={INSIGHT_TEXTS.topicGo(suggestion.term, time)}
                  onClick={() => {
                    onJump(suggestion.evidence.segment, suggestion.evidence.seconds);
                  }}
                >
                  {time}
                </button>
                {canAdd && topicName === undefined && (
                  <HudButton
                    size="sm"
                    variant="ghost"
                    className="tr-btn"
                    aria-label={INSIGHT_TEXTS.addLabel(suggestion.term)}
                    title={INSIGHT_TEXTS.addLabel(suggestion.term)}
                    onClick={() => {
                      setAdding(suggestion);
                    }}
                  >
                    {/* `playlist_add` no está en la lista cerrada de Icon (components/ui, copia
                        que no se toca): `add` dice lo mismo. */}
                    <Icon name="add" />
                    {INSIGHT_TEXTS.addToDictionary}
                  </HudButton>
                )}
              </div>
              {topicName !== undefined && (
                <div className="tr-sugerencia-hecha">
                  <p role="status">
                    <Icon name="check_circle" className="tr-pop" />
                    <span>{INSIGHT_TEXTS.added(topicName)}</span>
                  </p>
                  <HudButton size="sm" className="tr-btn" disabled={busy} onClick={onReanalyze}>
                    <Icon name="refresh" />
                    {busy ? ANALYSIS_TEXTS.analyzing : ANALYSIS_TEXTS.reanalyze}
                  </HudButton>
                </div>
              )}
            </li>
          );
        })}
      </ul>
      {adding && (
        <AddSuggestionDialog
          suggestion={adding}
          onAdded={(topicName) => {
            setAdded((previous) => new Map(previous).set(adding.term, topicName));
          }}
          onClose={() => {
            setAdding(null);
          }}
        />
      )}
    </div>
  );
}
