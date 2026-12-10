/**
 * Las ventanas del «Diccionario» (F4):
 *
 * - `TopicDialog`: crear un tema (nombre, color y, a un superusuario, «Tema
 *   del equipo») o editarlo (nombre y color, y borrarlo con sus palabras);
 * - `KeywordDialog`: editar una palabra (palabra, significado y tipo).
 *
 * Cuentan los caracteres contra los límites del servidor y ponen su
 * mensaje junto al campo que señala (`fieldOf`); lo demás (sin permiso, ya
 * no existe) va abajo. Con Enter se guarda, como las demás ventanas
 * (`Modal`).
 *
 * No hace: no agrega palabras (eso es el formulario del tema,
 * `KeywordForm`) ni vuelve a analizar (lo ofrece la página con el aviso).
 */
import { useId, useState } from 'react';

import {
  useCreateTopic,
  useDeleteTopic,
  useUpdateKeyword,
  useUpdateTopic,
} from '../../hooks/useDictionary';
import {
  DEFAULT_TOPIC_COLOR,
  fieldOf,
  type Keyword,
  type KeywordKind,
  MEANING_MAX_CHARS,
  TERM_MAX_CHARS,
  type Topic,
  TOPIC_NAME_MAX_CHARS,
} from '../../services/dictionary';
import { beadStyle } from '../../ui/analysis';
import { colorName, KIND_OPTIONS } from '../../ui/dictionary';
import { COMMON_TEXTS, DICTIONARY_TEXTS } from '../../ui/texts';
import { ConfirmDelete } from '../ConfirmDelete';
import { Modal } from '../Deliveries/Modal';
import { HudButton } from '../ui/HudButton';
import { HudSegmented } from '../ui/HudSegmented';
import { HudSelect } from '../ui/HudSelect';
import { HudSwitch } from '../ui/HudSwitch';
import { Icon } from '../ui/Icon';

/** La nota debajo de un campo: su error a la izquierda y la cuenta a la derecha. */
export function FieldNote({
  id,
  error,
  count,
  max,
}: {
  id: string;
  error: string | null;
  count: number;
  max: number;
}) {
  return (
    <p id={id} className="tr-campo-nota tr-campo-nota--fila">
      <span className={error ? 'tr-error' : undefined}>{error ?? ''}</span>
      <span>{DICTIONARY_TEXTS.chars(count, max)}</span>
    </p>
  );
}

interface TopicDialogProps {
  /** El tema que se edita; sin él, se crea uno. */
  topic?: Topic;
  /** Los colores que acepta el servidor. */
  colors: readonly string[];
  /** Si se ofrece «Tema del equipo» al crear (superusuario). */
  canEditShared: boolean;
  onClose: () => void;
  /** Ya se guardó (con el tema). */
  onSaved: (topic: Topic) => void;
  /** Ya se borró (con su nombre); solo al editar. */
  onDeleted?: (name: string) => void;
}

export function TopicDialog({
  topic,
  colors,
  canEditShared,
  onClose,
  onSaved,
  onDeleted,
}: TopicDialogProps) {
  const id = useId();
  const create = useCreateTopic();
  const update = useUpdateTopic();
  const remove = useDeleteTopic();
  const [name, setName] = useState(topic?.name ?? '');
  const [color, setColor] = useState(topic?.color ?? DEFAULT_TOPIC_COLOR);
  const [shared, setShared] = useState(false);
  const [touched, setTouched] = useState(false);
  const busy = create.isPending || update.isPending || remove.isPending;
  const error = create.error ?? update.error ?? remove.error;
  const field = fieldOf(error);
  const empty = name.trim() === '';
  const nameError =
    touched && empty ? DICTIONARY_TEXTS.nameRequired : field === 'name' ? error?.message : null;
  const colorOptions = colors.map((value) => ({ value, label: colorName(value) }));

  const save = () => {
    setTouched(true);
    if (empty || busy) return;
    const draft = { name: name.trim(), color };
    const done = (saved: Topic) => {
      onSaved(saved);
      onClose();
    };
    if (topic) {
      update.mutate({ id: topic.id, draft }, { onSuccess: done });
    } else {
      create.mutate({ draft, shared: canEditShared && shared }, { onSuccess: done });
    }
  };

  return (
    <Modal
      title={topic ? DICTIONARY_TEXTS.editTopicTitle : DICTIONARY_TEXTS.createTopicTitle}
      onClose={onClose}
      onEnter={save}
    >
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          save();
        }}
      >
        <div>
          <label htmlFor={`${id}-nombre`} className="hud-label">
            {DICTIONARY_TEXTS.topicName}
          </label>
          <input
            id={`${id}-nombre`}
            className="hud-input"
            value={name}
            maxLength={TOPIC_NAME_MAX_CHARS}
            placeholder={DICTIONARY_TEXTS.topicNamePlaceholder}
            autoComplete="off"
            // La ventana se abre para escribir el nombre.
            autoFocus
            aria-invalid={nameError ? true : undefined}
            aria-describedby={`${id}-nombre-nota`}
            onChange={(event) => {
              setName(event.target.value);
            }}
          />
          <FieldNote
            id={`${id}-nombre-nota`}
            error={nameError ?? null}
            count={name.length}
            max={TOPIC_NAME_MAX_CHARS}
          />
        </div>
        <div>
          <p className="hud-label">{DICTIONARY_TEXTS.colorLabel}</p>
          <div className="tr-colores">
            <HudSegmented
              label={DICTIONARY_TEXTS.colorLabel}
              options={colorOptions}
              value={color}
              onChange={setColor}
              renderOption={(option) => (
                <>
                  <span aria-hidden="true" className="color-3d" style={beadStyle(option.value)} />
                  <span className="sr-only">{option.label}</span>
                </>
              )}
            />
          </div>
          {field === 'color' && <p className="tr-campo-nota tr-error">{error?.message}</p>}
        </div>
        {!topic && canEditShared && (
          <div>
            <div className="tr-interruptor">
              <HudSwitch
                checked={shared}
                onChange={setShared}
                label={DICTIONARY_TEXTS.topicForTeam}
              />
              <span aria-hidden="true">{DICTIONARY_TEXTS.topicForTeam}</span>
            </div>
            <p className="tr-campo-nota">{DICTIONARY_TEXTS.topicForTeamHint}</p>
          </div>
        )}
        {error && field !== 'name' && field !== 'color' && (
          <p role="alert" className="tr-error">
            {error.message}
          </p>
        )}
        <div className="flex flex-wrap items-center justify-end gap-2">
          {topic && (
            <span className="tr-dialogo-borrar">
              <ConfirmDelete
                what={DICTIONARY_TEXTS.deleteTopicWhat(topic.name, topic.keywords.length)}
                label={DICTIONARY_TEXTS.deleteTopicLabel}
                verb={DICTIONARY_TEXTS.deleteVerb}
                busy={busy}
                onConfirm={() => {
                  remove.mutate(topic.id, {
                    onSuccess: () => {
                      onDeleted?.(topic.name);
                      onClose();
                    },
                  });
                }}
              />
            </span>
          )}
          <HudButton variant="ghost" size="sm" onClick={onClose}>
            {COMMON_TEXTS.cancel}
          </HudButton>
          <HudButton type="submit" variant="solid" size="sm" disabled={busy}>
            {busy ? COMMON_TEXTS.saving : topic ? COMMON_TEXTS.save : DICTIONARY_TEXTS.createTopic}
          </HudButton>
        </div>
        {topic && <p className="tr-campo-nota">{DICTIONARY_TEXTS.deleteTopicHint}</p>}
      </form>
    </Modal>
  );
}

interface KeywordDialogProps {
  keyword: Keyword;
  onClose: () => void;
  /** Ya se guardó (con la palabra como quedó). */
  onSaved: (keyword: Keyword) => void;
}

export function KeywordDialog({ keyword, onClose, onSaved }: KeywordDialogProps) {
  const id = useId();
  const update = useUpdateKeyword();
  const [term, setTerm] = useState(keyword.term);
  const [meaning, setMeaning] = useState(keyword.meaning);
  const [kind, setKind] = useState<KeywordKind>(keyword.kind);
  const [touched, setTouched] = useState(false);
  const field = fieldOf(update.error);
  const message = update.error?.message ?? null;
  const empty = term.trim() === '';
  const termError =
    touched && empty ? DICTIONARY_TEXTS.termRequired : field === 'term' ? message : null;

  const save = () => {
    setTouched(true);
    if (empty || update.isPending) return;
    update.mutate(
      { id: keyword.id, draft: { term: term.trim(), meaning: meaning.trim(), kind } },
      {
        onSuccess: (saved) => {
          onSaved(saved);
          onClose();
        },
      },
    );
  };

  return (
    <Modal title={DICTIONARY_TEXTS.editKeywordTitle} onClose={onClose} onEnter={save}>
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          save();
        }}
      >
        <div>
          <label htmlFor={`${id}-palabra`} className="hud-label">
            {DICTIONARY_TEXTS.termLabel}
          </label>
          <input
            id={`${id}-palabra`}
            className="hud-input"
            value={term}
            maxLength={TERM_MAX_CHARS}
            autoComplete="off"
            // La ventana se abre para corregir la palabra.
            autoFocus
            aria-invalid={termError ? true : undefined}
            aria-describedby={`${id}-palabra-nota`}
            onChange={(event) => {
              setTerm(event.target.value);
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
            size="sm"
            value={kind}
            options={KIND_OPTIONS}
            invalid={field === 'kind'}
            onChange={setKind}
          />
          {field === 'kind' && <p className="tr-campo-nota tr-error">{message}</p>}
        </div>
        {message && field !== 'term' && field !== 'meaning' && field !== 'kind' && (
          <p role="alert" className="tr-error">
            {message}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <HudButton variant="ghost" size="sm" onClick={onClose}>
            {COMMON_TEXTS.cancel}
          </HudButton>
          <HudButton type="submit" variant="solid" size="sm" disabled={update.isPending}>
            {update.isPending ? COMMON_TEXTS.saving : COMMON_TEXTS.save}
          </HudButton>
        </div>
      </form>
    </Modal>
  );
}

/** El botón de un renglón que solo lleva ícono (editar, pasar al equipo). */
export function RowAction({
  icon,
  label,
  title,
  disabled = false,
  onClick,
}: {
  icon: 'edit' | 'share';
  label: string;
  title: string;
  disabled?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      className="hud-icon-btn"
      aria-label={label}
      title={title}
      disabled={disabled}
      onClick={onClick}
    >
      <Icon name={icon} />
    </button>
  );
}
