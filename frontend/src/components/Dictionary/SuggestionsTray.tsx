/**
 * La bandeja «Claves sugeridas» del «Diccionario» (F9, ADR-0012; maqueta
 * `docs/maqueta/rediseno-f9.html`): las posibles claves que salieron en los
 * audios ya analizados y no están en el diccionario, cada una en su ficha
 * con lo que podría significar, en cuántos audios salió (con enlace al más
 * reciente) y dos botones: «Agregar» (al tema que se elija) y «Descartar».
 *
 * Es la respuesta a «la gente tiene que poner muchas palabras de manera
 * manual» (Benji, 22/12/2026): el sistema propone y la persona solo decide.
 *
 * Agregar es agregar una palabra como cualquier otra: del equipo si quien
 * agrega es superusuario y el tema es del equipo; si no, personal.
 * Descartar es solo para quien descarta.
 *
 * Lo usa `DictionaryPage`. No hace: no pide nada nuevo a ningún servicio
 * (solo lee lo ya analizado) ni vuelve a analizar los audios.
 */
import { type CSSProperties, useState } from 'react';

import { useAddKeyword, useDismissSuggestion } from '../../hooks/useDictionary';
import {
  type Dictionary,
  MEANING_MAX_CHARS,
  type Suggestion,
  TERM_MAX_CHARS,
} from '../../services/dictionary';
import { canAddShared, topicsToAdd } from '../../ui/dictionary';
import { audioHref } from '../../ui/route';
import { DICTIONARY_TEXTS } from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { HudSelect } from '../ui/HudSelect';
import { Icon } from '../ui/Icon';
import type { DictionaryNotice } from './TopicPanel';

interface SuggestionCardProps {
  suggestion: Suggestion;
  dictionary: Dictionary;
  /** Su lugar en la bandeja, para que entren una tras otra. */
  index: number;
  onNotice: (notice: DictionaryNotice) => void;
}

function SuggestionCard({ suggestion, dictionary, index, onNotice }: SuggestionCardProps) {
  const add = useAddKeyword();
  const dismiss = useDismissSuggestion();
  const topics = topicsToAdd(dictionary.topics);
  const [topicId, setTopicId] = useState<number | null>(null);
  const topic = topics.find((item) => item.id === topicId) ?? topics[0];
  const busy = add.isPending || dismiss.isPending;
  const tooLong = suggestion.term.length > TERM_MAX_CHARS;
  const failed = (error: Error) => {
    onNotice({ text: error.message, tone: 'error', offer: false });
  };
  let blocked: string | null = null;
  if (tooLong) blocked = DICTIONARY_TEXTS.suggestedTooLong;
  else if (!topic) blocked = DICTIONARY_TEXTS.suggestedNoTopic;

  return (
    <li className="f9-ficha f9-viva f9-sug" style={{ '--i': index } as CSSProperties}>
      <p className="f9-sug-clave">{suggestion.term}</p>
      {suggestion.meaning && <p className="f9-sug-significa">{suggestion.meaning}</p>}
      <a className="f9-sug-donde" href={audioHref(suggestion.audioId)}>
        <Icon name="graphic_eq" />
        <span>{DICTIONARY_TEXTS.suggestedSeen(suggestion.audios)}</span>
        <span className="sr-only">{DICTIONARY_TEXTS.suggestedListen}</span>
      </a>
      {blocked && <p className="tr-campo-nota">{blocked}</p>}
      <div className="f9-sug-acciones">
        {topic && !tooLong && (
          <>
            <HudSelect
              size="sm"
              className="f9-sug-tema"
              label={DICTIONARY_TEXTS.suggestedTopic(suggestion.term)}
              value={topic.id}
              options={topics.map((item) => ({ value: item.id, label: item.name }))}
              disabled={busy}
              onChange={setTopicId}
            />
            <HudButton
              size="sm"
              variant="solid"
              aria-label={DICTIONARY_TEXTS.suggestedAddLabel(suggestion.term)}
              disabled={busy}
              onClick={() => {
                add.mutate(
                  {
                    topicId: topic.id,
                    draft: {
                      term: suggestion.term,
                      meaning: suggestion.meaning.slice(0, MEANING_MAX_CHARS),
                      kind: 'code',
                    },
                    shared: canAddShared(dictionary, topic),
                  },
                  {
                    onSuccess: (keyword) => {
                      onNotice({
                        text: DICTIONARY_TEXTS.added(keyword.term, topic.name),
                        tone: 'ok',
                        offer: true,
                      });
                    },
                    onError: failed,
                  },
                );
              }}
            >
              <Icon name="add" />
              {DICTIONARY_TEXTS.suggestedAdd}
            </HudButton>
          </>
        )}
        <HudButton
          size="sm"
          variant="ghost"
          aria-label={DICTIONARY_TEXTS.suggestedDismissLabel(suggestion.term)}
          disabled={busy}
          onClick={() => {
            dismiss.mutate(suggestion.term, {
              onSuccess: () => {
                onNotice({
                  text: DICTIONARY_TEXTS.suggestedDismissed(suggestion.term),
                  tone: 'ok',
                  offer: false,
                });
              },
              onError: failed,
            });
          }}
        >
          <Icon name="close" />
          {DICTIONARY_TEXTS.suggestedDismiss}
        </HudButton>
      </div>
    </li>
  );
}

interface SuggestionsTrayProps {
  suggestions: readonly Suggestion[];
  dictionary: Dictionary;
  onNotice: (notice: DictionaryNotice) => void;
}

export function SuggestionsTray({ suggestions, dictionary, onNotice }: SuggestionsTrayProps) {
  return (
    <section className="f9-bandeja" aria-label={DICTIONARY_TEXTS.suggestedTitle}>
      <div className="f9-bandeja-cabeza">
        <h3 className="hud-section-title">{DICTIONARY_TEXTS.suggestedTitle}</h3>
        {suggestions.length > 0 && (
          <span className="f9-etq">{DICTIONARY_TEXTS.suggestedCount(suggestions.length)}</span>
        )}
      </div>
      <p className="tr-campo-nota">
        {suggestions.length === 0
          ? DICTIONARY_TEXTS.suggestedEmpty
          : DICTIONARY_TEXTS.suggestedHint}
      </p>
      {suggestions.length > 0 && (
        <ul className="f9-sugeridas">
          {suggestions.map((suggestion, index) => (
            <SuggestionCard
              // La clave sale una sola vez en la bandeja (el servidor las junta).
              key={suggestion.term}
              suggestion={suggestion}
              dictionary={dictionary}
              index={index}
              onNotice={onNotice}
            />
          ))}
        </ul>
      )}
    </section>
  );
}
