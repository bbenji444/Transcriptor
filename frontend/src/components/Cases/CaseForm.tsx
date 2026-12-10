/**
 * La ventana para crear o editar una carpeta: nombre, notas y, al editar,
 * si está abierta o cerrada. Cuenta los caracteres contra los límites del
 * servidor y muestra su mensaje tal cual si dice que no.
 *
 * Con Enter se guarda (como las demás ventanas, `Modal`); en las notas,
 * Enter es un renglón nuevo.
 *
 * Al crear, avisa con el id de la carpeta nueva (`onSaved`) para abrirla.
 *
 * No hace: no comparte ni borra (`CaseShareDialog`, `ConfirmDelete`).
 */
import { useId, useState } from 'react';

import { useCreateCase, useUpdateCase } from '../../hooks/useCases';
import {
  type Case,
  CASE_NAME_MAX_CHARS,
  CASE_NOTES_MAX_CHARS,
  type CaseStatus,
} from '../../services/cases';
import { CASE_TEXTS, COMMON_TEXTS } from '../../ui/texts';
import { Modal } from '../Deliveries/Modal';
import { HudButton } from '../ui/HudButton';
import { HudSegmented } from '../ui/HudSegmented';

const STATUS_OPTIONS: readonly { value: CaseStatus; label: string }[] = [
  { value: 'open', label: CASE_TEXTS.status.open },
  { value: 'closed', label: CASE_TEXTS.status.closed },
];

interface CaseFormProps {
  /** La carpeta que se edita; sin ella, se crea una. */
  folder?: Case;
  onClose: () => void;
  /** Ya se guardó (con el id de la carpeta). */
  onSaved?: (id: number) => void;
}

export function CaseForm({ folder, onClose, onSaved }: CaseFormProps) {
  const id = useId();
  const create = useCreateCase();
  const update = useUpdateCase();
  const [name, setName] = useState(folder?.name ?? '');
  const [notes, setNotes] = useState(folder?.notes ?? '');
  const [status, setStatus] = useState<CaseStatus>(folder?.status ?? 'open');
  const [touched, setTouched] = useState(false);
  const busy = create.isPending || update.isPending;
  const error = create.error ?? update.error;
  const empty = name.trim() === '';

  const save = () => {
    setTouched(true);
    if (empty || busy) return;
    const done = (saved: Case) => {
      onSaved?.(saved.id);
      onClose();
    };
    if (folder) {
      update.mutate({ id: folder.id, draft: { name, notes, status } }, { onSuccess: done });
    } else {
      create.mutate({ name, notes }, { onSuccess: done });
    }
  };

  return (
    <Modal
      title={folder ? CASE_TEXTS.editTitle : CASE_TEXTS.createTitle}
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
            {CASE_TEXTS.name}
          </label>
          <input
            id={`${id}-nombre`}
            className="hud-input"
            value={name}
            maxLength={CASE_NAME_MAX_CHARS}
            placeholder={CASE_TEXTS.namePlaceholder}
            autoComplete="off"
            // La ventana se abre para escribir el nombre.
            autoFocus
            aria-invalid={(touched && empty) || undefined}
            aria-describedby={`${id}-nombre-nota`}
            onChange={(event) => {
              setName(event.target.value);
            }}
          />
          <p id={`${id}-nombre-nota`} className="tr-campo-nota tr-campo-nota--fila">
            <span className={touched && empty ? 'tr-error' : undefined}>
              {touched && empty ? CASE_TEXTS.nameRequired : ''}
            </span>
            <span>{CASE_TEXTS.chars(name.length, CASE_NAME_MAX_CHARS)}</span>
          </p>
        </div>
        <div>
          <label htmlFor={`${id}-notas`} className="hud-label">
            {CASE_TEXTS.notes}
          </label>
          <textarea
            id={`${id}-notas`}
            className="hud-input tr-notas"
            value={notes}
            rows={4}
            maxLength={CASE_NOTES_MAX_CHARS}
            placeholder={CASE_TEXTS.notesPlaceholder}
            aria-describedby={`${id}-notas-nota`}
            onChange={(event) => {
              setNotes(event.target.value);
            }}
          />
          <p id={`${id}-notas-nota`} className="tr-campo-nota tr-campo-nota--fila">
            <span />
            <span>{CASE_TEXTS.chars(notes.length, CASE_NOTES_MAX_CHARS)}</span>
          </p>
        </div>
        {folder && (
          <div>
            <p className="hud-label">{CASE_TEXTS.statusLabel}</p>
            <HudSegmented
              label={CASE_TEXTS.statusLabel}
              options={STATUS_OPTIONS}
              value={status}
              onChange={setStatus}
            />
          </div>
        )}
        {error && (
          <p role="alert" className="tr-error">
            {error.message}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <HudButton variant="ghost" size="sm" onClick={onClose}>
            {COMMON_TEXTS.cancel}
          </HudButton>
          <HudButton type="submit" variant="solid" size="sm" disabled={busy}>
            {busy ? COMMON_TEXTS.saving : folder ? COMMON_TEXTS.save : CASE_TEXTS.createButton}
          </HudButton>
        </div>
      </form>
    </Modal>
  );
}
