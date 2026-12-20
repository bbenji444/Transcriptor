/**
 * El nombre de un participante en la leyenda (16/12/2026, pedido de Benji):
 * el título de la letra («A · Quien llama») con un lápiz junto; al tocarlo,
 * un campo para escribir el nombre de la persona («Juan Pérez»). Enter
 * guarda, Esc cancela y vacío le quita el nombre; la letra se queda.
 *
 * El lápiz se apaga (sin perder el foco, como el de los renglones) con el
 * motivo cuando no se puede cambiar ahora. Al guardar, el lector de pantalla
 * oye «A ahora se llama Juan Pérez.» y el foco regresa al lápiz.
 *
 * Lo usa `SpeakerLegend`, con `naming`. No hace: no dibuja el resto de la
 * letra (color, barra, «Unir con…»).
 */
import { type FormEvent, type KeyboardEvent, useEffect, useId, useRef, useState } from 'react';

import { useNameSpeaker } from '../../hooks/useAudios';
import { MAX_SPEAKER_NAME_CHARS } from '../../ui/corrections';
import { NAME_TEXTS } from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { Icon } from '../ui/Icon';

/** Lo que necesita la leyenda para nombrar a los participantes. */
export interface LegendNaming {
  audioId: number;
  /** Por qué no se puede cambiar el nombre ahora, o `null`. */
  lockedReason: string | null;
}

interface SpeakerNameEditorProps {
  letter: string;
  /** El título como se ve («A · Juan Pérez», «A · Quien llama» o «Hablante A»). */
  title: string;
  /** El nombre que tiene hoy, o vacío. */
  name: string;
  naming: LegendNaming;
}

export function SpeakerNameEditor({ letter, title, name, naming }: SpeakerNameEditorProps) {
  const save = useNameSpeaker(naming.audioId);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(name);
  const [said, setSaid] = useState('');
  const pencil = useRef<HTMLButtonElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const backToPencil = useRef(false);
  const reasonId = useId();
  const helpId = useId();
  const locked = naming.lockedReason !== null;

  useEffect(() => {
    if (editing) field.current?.select();
    else if (backToPencil.current) {
      backToPencil.current = false;
      pencil.current?.focus();
    }
  }, [editing]);

  const close = () => {
    backToPencil.current = true;
    save.reset();
    setEditing(false);
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const wanted = draft.trim();
    if (wanted === name) {
      close();
      return;
    }
    save.mutate(
      { letter, name: wanted },
      {
        onSuccess: (names) => {
          setSaid(NAME_TEXTS.saved(letter, names[letter] ?? ''));
          close();
        },
      },
    );
  };

  const onKeyDown = (event: KeyboardEvent<HTMLFormElement>) => {
    if (event.key !== 'Escape') return;
    event.preventDefault();
    event.stopPropagation();
    close();
  };

  if (editing) {
    return (
      <form className="tr-voz-nombre" onSubmit={submit} onKeyDown={onKeyDown}>
        <input
          ref={field}
          className="hud-input tr-voz-nombre-campo"
          aria-label={NAME_TEXTS.field(letter)}
          aria-describedby={helpId}
          aria-invalid={save.isError || undefined}
          placeholder={NAME_TEXTS.placeholder}
          maxLength={MAX_SPEAKER_NAME_CHARS}
          value={draft}
          disabled={save.isPending}
          onChange={(event) => {
            setDraft(event.target.value);
          }}
        />
        <span id={helpId} className="sr-only">
          {NAME_TEXTS.help}
        </span>
        <HudButton type="submit" size="sm" disabled={save.isPending}>
          {save.isPending ? NAME_TEXTS.saving : NAME_TEXTS.save}
        </HudButton>
        <HudButton type="button" size="sm" variant="ghost" onClick={close}>
          {NAME_TEXTS.cancel}
        </HudButton>
        {save.error && (
          <p role="alert" className="tr-seg-error tr-voz-nombre-error">
            <Icon name="warning" />
            <span>{save.error.message}</span>
          </p>
        )}
      </form>
    );
  }

  return (
    <>
      <span>{title}</span>
      <button
        ref={pencil}
        type="button"
        className="tr-seg-lapiz tr-voz-lapiz"
        aria-label={NAME_TEXTS.edit(letter)}
        // Apagado con aria-disabled y no con disabled: recibe el foco y dice por qué.
        aria-disabled={locked || undefined}
        aria-describedby={locked ? reasonId : undefined}
        title={naming.lockedReason ?? NAME_TEXTS.hint}
        onClick={() => {
          if (locked) return;
          setDraft(name);
          setEditing(true);
        }}
      >
        <Icon name="edit" />
      </button>
      {locked && (
        <span id={reasonId} hidden>
          {naming.lockedReason}
        </span>
      )}
      <span role="status" className="sr-only">
        {said}
      </span>
    </>
  );
}
