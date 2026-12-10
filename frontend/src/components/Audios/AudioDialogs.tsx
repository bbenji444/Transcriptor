/**
 * Las ventanas para cambiar un audio propio: «Renombrar» (la extensión se
 * queda, porque el servidor la necesita para saber el formato) y «Mover»
 * (a una carpeta propia o a «Sin carpeta»).
 *
 * Las abre `AudioView`. Se cierran solas al guardar; si el servidor dice que
 * no, su mensaje se muestra tal cual.
 *
 * No hace: no decide quién puede cambiar el audio (solo se ofrecen a quien
 * lo subió, y el servidor lo vuelve a revisar).
 */
import { useId, useState } from 'react';

import { useUpdateAudio } from '../../hooks/useAudios';
import { useCases } from '../../hooks/useCases';
import { type Audio, AUDIO_NAME_MAX_CHARS } from '../../services/audios';
import { splitName } from '../../ui/audios';
import { AUDIO_TEXTS, COMMON_TEXTS } from '../../ui/texts';
import { Modal } from '../Deliveries/Modal';
import { HudButton } from '../ui/HudButton';
import { HudSelect } from '../ui/HudSelect';

/** «Sin carpeta» en el selector (los ids de las carpetas empiezan en 1). */
const NO_FOLDER = 0;

interface DialogProps {
  audio: Audio;
  onClose: () => void;
}

export function RenameDialog({ audio, onClose }: DialogProps) {
  const id = useId();
  const update = useUpdateAudio();
  const { stem: initial, extension } = splitName(audio.name);
  const [stem, setStem] = useState(initial);
  const suffix = extension === '' ? '' : `.${extension}`;
  const name = `${stem.trim()}${suffix}`;
  const empty = stem.trim() === '';
  const maxStem = AUDIO_NAME_MAX_CHARS - suffix.length;

  const save = () => {
    if (empty || update.isPending) return;
    if (name === audio.name) {
      onClose();
      return;
    }
    update.mutate({ id: audio.id, patch: { name } }, { onSuccess: onClose });
  };

  return (
    <Modal title={AUDIO_TEXTS.renameTitle} onClose={onClose} onEnter={save}>
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          save();
        }}
      >
        <div>
          <label htmlFor={`${id}-nombre`} className="hud-label">
            {AUDIO_TEXTS.nameLabel}
          </label>
          <div className="hud-field">
            <input
              id={`${id}-nombre`}
              value={stem}
              maxLength={maxStem}
              autoComplete="off"
              // La ventana se abre para escribir el nombre nuevo.
              autoFocus
              aria-describedby={`${id}-ayuda`}
              aria-invalid={empty || undefined}
              onChange={(event) => {
                setStem(event.target.value);
              }}
            />
            {suffix && <span className="tr-extension">{suffix}</span>}
          </div>
          <p id={`${id}-ayuda`} className="tr-campo-nota">
            {empty ? AUDIO_TEXTS.nameRequired : extension && AUDIO_TEXTS.extensionHint(extension)}
          </p>
        </div>
        {update.error && (
          <p role="alert" className="tr-error">
            {update.error.message}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <HudButton variant="ghost" size="sm" onClick={onClose}>
            {COMMON_TEXTS.cancel}
          </HudButton>
          <HudButton type="submit" variant="solid" size="sm" disabled={empty || update.isPending}>
            {update.isPending ? COMMON_TEXTS.saving : COMMON_TEXTS.save}
          </HudButton>
        </div>
      </form>
    </Modal>
  );
}

export function MoveDialog({ audio, onClose }: DialogProps) {
  const id = useId();
  const update = useUpdateAudio();
  const folders = useCases(true);
  const [folder, setFolder] = useState(audio.caseId ?? NO_FOLDER);
  const options = [
    { value: NO_FOLDER, label: AUDIO_TEXTS.noFolder },
    ...(folders.data ?? [])
      .filter((item) => item.status === 'open' || item.id === audio.caseId)
      .map((item) => ({ value: item.id, label: item.name })),
  ];

  const save = () => {
    if (update.isPending) return;
    const caseId = folder === NO_FOLDER ? null : folder;
    if (caseId === audio.caseId) {
      onClose();
      return;
    }
    update.mutate({ id: audio.id, patch: { caseId } }, { onSuccess: onClose });
  };

  return (
    <Modal title={AUDIO_TEXTS.moveTitle} onClose={onClose} onEnter={save}>
      <div className="space-y-3">
        <div>
          <label htmlFor={`${id}-carpeta`} className="hud-label">
            {AUDIO_TEXTS.folder}
          </label>
          <HudSelect
            id={`${id}-carpeta`}
            value={folder}
            options={options}
            onChange={setFolder}
            disabled={folders.isPending}
          />
          <p className="tr-campo-nota">{AUDIO_TEXTS.moveHint}</p>
        </div>
        {folders.error && (
          <p role="alert" className="tr-error">
            {folders.error.message}
          </p>
        )}
        {update.error && (
          <p role="alert" className="tr-error">
            {update.error.message}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <HudButton variant="ghost" size="sm" onClick={onClose}>
            {COMMON_TEXTS.cancel}
          </HudButton>
          <HudButton variant="solid" size="sm" disabled={update.isPending} onClick={save}>
            {update.isPending ? COMMON_TEXTS.saving : COMMON_TEXTS.save}
          </HudButton>
        </div>
      </div>
    </Modal>
  );
}
