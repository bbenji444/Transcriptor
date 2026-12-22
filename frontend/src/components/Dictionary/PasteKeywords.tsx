/**
 * «Pegar una lista» en un tema del «Diccionario» (F9, ADR-0012): un cuadro
 * donde se pegan varias palabras o claves de golpe, una por renglón, con su
 * significado después de un «=» si se quiere. Antes de agregar dice cuántas
 * entran y cuántas se saltan (repetidas o muy largas).
 *
 * Lo usa `TopicPanel`. No hace: no decide quién puede agregar (el panel lo
 * muestra solo a quien puede) ni vuelve a analizar los audios.
 */
import { useId, useState } from 'react';

import { useAddKeywords } from '../../hooks/useDictionary';
import type { Topic } from '../../services/dictionary';
import { parsePasted, PASTE_MAX_LINES } from '../../ui/dictionary';
import { DICTIONARY_TEXTS } from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { Icon } from '../ui/Icon';
import type { DictionaryNotice } from './TopicPanel';

interface PasteKeywordsProps {
  topic: Topic;
  /** Entran como del equipo (superusuario en un tema del equipo). */
  shared: boolean;
  onClose: () => void;
  onNotice: (notice: DictionaryNotice) => void;
}

export function PasteKeywords({ topic, shared, onClose, onNotice }: PasteKeywordsProps) {
  const id = useId();
  const add = useAddKeywords();
  const [text, setText] = useState('');
  const list = parsePasted(text, topic.keywords);
  const count = list.drafts.length;

  const submit = () => {
    if (count === 0 || add.isPending) return;
    add.mutate(
      { topicId: topic.id, drafts: list.drafts, shared },
      {
        onSuccess: (result) => {
          const done = result.added.length;
          if (result.failed) {
            onNotice({
              text: DICTIONARY_TEXTS.pasteStopped(result.failed.term, result.failed.message),
              tone: 'error',
              offer: done > 0,
            });
            return;
          }
          onNotice(
            done === 0
              ? { text: DICTIONARY_TEXTS.pasteNone, tone: 'ok', offer: false }
              : { text: DICTIONARY_TEXTS.pasteDone(done, topic.name), tone: 'ok', offer: true },
          );
          onClose();
        },
        onError: (error) => {
          onNotice({ text: error.message, tone: 'error', offer: false });
        },
      },
    );
  };

  return (
    <form
      className="f9-pegar"
      aria-label={DICTIONARY_TEXTS.pasteTitle}
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <label htmlFor={`${id}-lista`} className="hud-label">
        {DICTIONARY_TEXTS.pasteLabel}
      </label>
      <textarea
        id={`${id}-lista`}
        className="hud-input f9-pegar-cuadro"
        rows={6}
        value={text}
        placeholder={DICTIONARY_TEXTS.pastePlaceholder}
        spellCheck={false}
        aria-describedby={`${id}-nota`}
        // Se abrió para pegar: el cursor ya está ahí.
        autoFocus
        onChange={(event) => {
          setText(event.target.value);
        }}
      />
      <p id={`${id}-nota`} className="tr-campo-nota">
        {DICTIONARY_TEXTS.pasteHint}
      </p>
      <div className="f9-pegar-pie">
        <p className="f9-pegar-cuenta" role="status">
          <b>{DICTIONARY_TEXTS.pasteReady(count)}</b>
          {list.repeated.length > 0 && (
            <span>{DICTIONARY_TEXTS.pasteRepeated(list.repeated.length)}</span>
          )}
          {list.tooLong.length > 0 && (
            <span>{DICTIONARY_TEXTS.pasteTooLong(list.tooLong.length)}</span>
          )}
          {list.extra > 0 && <span>{DICTIONARY_TEXTS.pasteExtra(PASTE_MAX_LINES)}</span>}
        </p>
        <HudButton size="sm" variant="ghost" disabled={add.isPending} onClick={onClose}>
          {DICTIONARY_TEXTS.pasteCancel}
        </HudButton>
        <HudButton type="submit" size="sm" variant="solid" disabled={count === 0 || add.isPending}>
          <Icon name="add" />
          {add.isPending ? DICTIONARY_TEXTS.adding : DICTIONARY_TEXTS.pasteAdd(count)}
        </HudButton>
      </div>
    </form>
  );
}
