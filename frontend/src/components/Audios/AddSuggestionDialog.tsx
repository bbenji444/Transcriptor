/**
 * «Agregar clave al diccionario» desde una posible clave de la IA (F7). La
 * IA no agrega nada sola: la persona elige el tema (se propone el que se
 * llama como la categoría, `defaultTopicFor`), puede corregir la palabra y
 * lo que significa, y, si es superusuario y el tema es del equipo, elegir
 * «Para todo el equipo». Siempre se agrega como clave.
 *
 * Como en `KeywordForm`, el mensaje del servidor va junto a su campo
 * (`fieldOf`: «ya existe» en la palabra, un significado largo en el
 * significado); lo demás, debajo.
 *
 * La abre `CodeSuggestionsBlock`. No hace: no vuelve a analizar el audio
 * (avisa con `onAdded` y el bloque lo ofrece).
 */
import { useId, useState } from 'react';

import { useAddKeyword, useDictionary } from '../../hooks/useDictionary';
import type { AiTopic } from '../../services/audios';
import { fieldOf, MEANING_MAX_CHARS, TERM_MAX_CHARS } from '../../services/dictionary';
import { canAddShared, canAddTo } from '../../ui/dictionary';
import { defaultTopicFor } from '../../ui/insight';
import { COMMON_TEXTS, DICTIONARY_TEXTS, INSIGHT_TEXTS } from '../../ui/texts';
import { Modal } from '../Deliveries/Modal';
import { FieldNote } from '../Dictionary/DictionaryDialogs';
import { HudButton } from '../ui/HudButton';
import { HudSelect } from '../ui/HudSelect';
import { HudSwitch } from '../ui/HudSwitch';

/** Sin tema elegido todavía (los ids de los temas empiezan en 1). */
const NO_TOPIC = 0;

interface AddSuggestionDialogProps {
  suggestion: AiTopic;
  /** Ya se agregó, al tema con ese nombre. */
  onAdded: (topicName: string) => void;
  onClose: () => void;
}

export function AddSuggestionDialog({ suggestion, onAdded, onClose }: AddSuggestionDialogProps) {
  const id = useId();
  const dictionary = useDictionary();
  const add = useAddKeyword();
  const topics = (dictionary.data?.topics ?? []).filter(canAddTo);
  const [chosen, setChosen] = useState(NO_TOPIC);
  const [term, setTerm] = useState(suggestion.term);
  const [meaning, setMeaning] = useState(suggestion.meaning);
  const [shared, setShared] = useState(false);
  // Mientras no se elige uno, el que conviene a su categoría.
  const topic =
    topics.find((item) => item.id === chosen) ?? defaultTopicFor(suggestion.category, topics);
  const canShare =
    dictionary.data !== undefined && topic !== undefined
      ? canAddShared(dictionary.data, topic)
      : false;
  const field = fieldOf(add.error);
  const message = add.error?.message ?? null;
  const empty = term.trim() === '';
  const termError = empty ? DICTIONARY_TEXTS.termRequired : field === 'term' ? message : null;
  const clearError = () => {
    if (add.error) add.reset();
  };

  const submit = () => {
    if (empty || !topic || add.isPending) return;
    add.mutate(
      {
        topicId: topic.id,
        draft: { term: term.trim(), meaning: meaning.trim(), kind: 'code' },
        shared: canShare && shared,
      },
      {
        onSuccess: () => {
          onAdded(topic.name);
          onClose();
        },
      },
    );
  };

  return (
    <Modal title={INSIGHT_TEXTS.addTitle} onClose={onClose} onEnter={submit}>
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <div>
          <label htmlFor={`${id}-tema`} className="hud-label">
            {INSIGHT_TEXTS.addTopic}
          </label>
          {dictionary.error ? (
            <p role="alert" className="tr-error">
              {dictionary.error.message}
            </p>
          ) : (
            <HudSelect
              id={`${id}-tema`}
              value={topic?.id ?? NO_TOPIC}
              options={topics.map((item) => ({ value: item.id, label: item.name }))}
              disabled={dictionary.isPending}
              onChange={(value) => {
                setChosen(value);
                clearError();
              }}
            />
          )}
        </div>
        <div>
          <label htmlFor={`${id}-palabra`} className="hud-label">
            {INSIGHT_TEXTS.addTerm}
          </label>
          <input
            id={`${id}-palabra`}
            className="hud-input"
            value={term}
            maxLength={TERM_MAX_CHARS}
            autoComplete="off"
            aria-invalid={termError ? true : undefined}
            aria-describedby={`${id}-palabra-nota`}
            onChange={(event) => {
              setTerm(event.target.value);
              clearError();
            }}
          />
          <FieldNote
            id={`${id}-palabra-nota`}
            error={termError}
            count={term.length}
            max={TERM_MAX_CHARS}
          />
        </div>
        <div>
          <label htmlFor={`${id}-significa`} className="hud-label">
            {INSIGHT_TEXTS.addMeaning}
          </label>
          <input
            id={`${id}-significa`}
            className="hud-input"
            value={meaning}
            maxLength={MEANING_MAX_CHARS}
            autoComplete="off"
            aria-invalid={field === 'meaning' || undefined}
            aria-describedby={`${id}-significa-nota`}
            onChange={(event) => {
              setMeaning(event.target.value);
              clearError();
            }}
          />
          <FieldNote
            id={`${id}-significa-nota`}
            error={field === 'meaning' ? message : null}
            count={meaning.length}
            max={MEANING_MAX_CHARS}
          />
        </div>
        {canShare && (
          <div className="tr-interruptor">
            <HudSwitch
              checked={shared}
              onChange={(value) => {
                setShared(value);
                clearError();
              }}
              label={INSIGHT_TEXTS.addShared}
            />
            <span aria-hidden="true">{INSIGHT_TEXTS.addShared}</span>
          </div>
        )}
        <p className="tr-campo-nota">
          {canShare && shared ? DICTIONARY_TEXTS.teamHint : DICTIONARY_TEXTS.personalHint}
        </p>
        {message && field !== 'term' && field !== 'meaning' && (
          <p role="alert" className="tr-error">
            {message}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <HudButton variant="ghost" size="sm" onClick={onClose}>
            {INSIGHT_TEXTS.cancel}
          </HudButton>
          <HudButton
            type="submit"
            variant="solid"
            size="sm"
            disabled={empty || !topic || add.isPending}
          >
            {add.isPending ? COMMON_TEXTS.saving : INSIGHT_TEXTS.addSubmit}
          </HudButton>
        </div>
      </form>
    </Modal>
  );
}
