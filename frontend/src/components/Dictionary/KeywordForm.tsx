/**
 * «Agregar una palabra» a un tema (maqueta aprobada el 09/12/2026): palabra,
 * frase o clave, qué significa y su tipo en un renglón; abajo, a un
 * superusuario en un tema del equipo, «Para todo el equipo» (apagado: es
 * personal, como lo de cualquier analista).
 *
 * El mensaje del servidor va junto a su campo (`fieldOf`: «ya existe» en la
 * palabra, un significado largo en el significado); lo demás, debajo. Al
 * agregar se limpian la palabra y el significado (el tipo y el interruptor
 * se quedan, para agregar varias seguidas) y el foco vuelve a la palabra.
 *
 * Lo usa `TopicPanel`. No hace: no vuelve a analizar (avisa con `onAdded` y
 * la página lo ofrece).
 */
import { useId, useRef, useState } from 'react';

import { useAddKeyword } from '../../hooks/useDictionary';
import {
  fieldOf,
  type Keyword,
  type KeywordKind,
  MEANING_MAX_CHARS,
  TERM_MAX_CHARS,
  type Topic,
} from '../../services/dictionary';
import { KIND_OPTIONS } from '../../ui/dictionary';
import { DICTIONARY_TEXTS } from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { HudSelect } from '../ui/HudSelect';
import { HudSwitch } from '../ui/HudSwitch';
import { Icon } from '../ui/Icon';
import { FieldNote } from './DictionaryDialogs';

interface KeywordFormProps {
  topic: Topic;
  /** Si se ofrece «Para todo el equipo» (superusuario, tema del equipo). */
  canShare: boolean;
  /** Ya se agregó. */
  onAdded: (keyword: Keyword) => void;
}

export function KeywordForm({ topic, canShare, onAdded }: KeywordFormProps) {
  const id = useId();
  const add = useAddKeyword();
  const termRef = useRef<HTMLInputElement>(null);
  const [term, setTerm] = useState('');
  const [meaning, setMeaning] = useState('');
  const [kind, setKind] = useState<KeywordKind>('code');
  const [shared, setShared] = useState(false);
  const [touched, setTouched] = useState(false);
  const field = fieldOf(add.error);
  const message = add.error?.message ?? null;
  const empty = term.trim() === '';
  const termError =
    touched && empty ? DICTIONARY_TEXTS.termRequired : field === 'term' ? message : null;
  // Al volver a escribir, el mensaje del servidor ya no aplica.
  const clearError = () => {
    if (add.error) add.reset();
  };

  const submit = () => {
    setTouched(true);
    if (empty || add.isPending) return;
    add.mutate(
      {
        topicId: topic.id,
        draft: { term: term.trim(), meaning: meaning.trim(), kind },
        shared: canShare && shared,
      },
      {
        onSuccess: (keyword) => {
          setTerm('');
          setMeaning('');
          setTouched(false);
          termRef.current?.focus();
          onAdded(keyword);
        },
      },
    );
  };

  return (
    <form
      className="tr-add"
      aria-label={DICTIONARY_TEXTS.addTitle}
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <div>
        <label htmlFor={`${id}-palabra`} className="hud-label">
          {DICTIONARY_TEXTS.termLabel}
        </label>
        <input
          ref={termRef}
          id={`${id}-palabra`}
          className="hud-input"
          value={term}
          maxLength={TERM_MAX_CHARS}
          placeholder={DICTIONARY_TEXTS.termPlaceholder}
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
          {DICTIONARY_TEXTS.meaningLabel}
        </label>
        <input
          id={`${id}-significa`}
          className="hud-input"
          value={meaning}
          maxLength={MEANING_MAX_CHARS}
          placeholder={DICTIONARY_TEXTS.meaningPlaceholder}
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
      <div>
        <label htmlFor={`${id}-tipo`} className="hud-label">
          {DICTIONARY_TEXTS.kindLabel}
        </label>
        <HudSelect
          id={`${id}-tipo`}
          value={kind}
          options={KIND_OPTIONS}
          invalid={field === 'kind'}
          onChange={(value) => {
            setKind(value);
            clearError();
          }}
        />
        {field === 'kind' && <p className="tr-campo-nota tr-error">{message}</p>}
      </div>
      <div className="tr-add-boton">
        {/* Un rótulo vacío deja el botón a la altura de los campos. */}
        <span aria-hidden="true" className="hud-label">
          &nbsp;
        </span>
        <HudButton type="submit" variant="solid" className="tr-btn" disabled={add.isPending}>
          <Icon name="add" />
          {add.isPending ? DICTIONARY_TEXTS.adding : DICTIONARY_TEXTS.add}
        </HudButton>
      </div>
      <div className="tr-add-pie">
        {canShare && (
          <div className="tr-interruptor">
            <HudSwitch
              checked={shared}
              onChange={(value) => {
                setShared(value);
                clearError();
              }}
              label={DICTIONARY_TEXTS.forTeam}
            />
            <span aria-hidden="true">{DICTIONARY_TEXTS.forTeam}</span>
          </div>
        )}
        <p className="tr-campo-nota">
          {canShare && shared ? DICTIONARY_TEXTS.teamHint : DICTIONARY_TEXTS.personalHint}
        </p>
        {message && field !== 'term' && field !== 'meaning' && field !== 'kind' && (
          <p role="alert" className="tr-error">
            {message}
          </p>
        )}
      </div>
    </form>
  );
}
