/**
 * «Compartir» una carpeta propia: una lista de las personas del
 * transcriptor con un interruptor cada una. Quien quede encendida ve la
 * carpeta y sus audios (para leerlos y escucharlos); a quien se apague deja
 * de verla. Se guarda la lista completa de una vez (`PUT cases/{id}/shares`).
 *
 * No hace: no deja cambiar ni borrar la carpeta a quien la recibe (eso solo
 * lo hace su dueña; el servidor lo revisa).
 */
import { useState } from 'react';

import { useShareCase, useSharePeople } from '../../hooks/useCases';
import { type Case, MAX_SHARES } from '../../services/cases';
import { CASE_TEXTS, COMMON_TEXTS } from '../../ui/texts';
import { Modal } from '../Deliveries/Modal';
import { HudButton } from '../ui/HudButton';
import { HudSwitch } from '../ui/HudSwitch';

interface CaseShareDialogProps {
  folder: Case;
  onClose: () => void;
}

export function CaseShareDialog({ folder, onClose }: CaseShareDialogProps) {
  const people = useSharePeople(true);
  const share = useShareCase();
  const [chosen, setChosen] = useState<readonly number[]>(() =>
    folder.sharedWith.map((person) => person.id),
  );
  const tooMany = chosen.length > MAX_SHARES;

  const toggle = (personId: number, on: boolean) => {
    setChosen((current) =>
      on ? [...current, personId] : current.filter((value) => value !== personId),
    );
  };

  const save = () => {
    if (tooMany || share.isPending) return;
    share.mutate({ id: folder.id, userIds: chosen }, { onSuccess: onClose });
  };

  return (
    <Modal title={CASE_TEXTS.shareTitle(folder.name)} onClose={onClose} onEnter={save}>
      <p className="tr-campo-nota">{CASE_TEXTS.shareHint}</p>
      {people.isPending && <p className="tr-campo-nota">{COMMON_TEXTS.loading}</p>}
      {people.error && (
        <p role="alert" className="tr-error">
          {people.error.message}
        </p>
      )}
      {people.data?.length === 0 && <p className="tr-campo-nota">{CASE_TEXTS.noPeople}</p>}
      {people.data && people.data.length > 0 && (
        <ul className="tr-personas">
          {people.data.map((person) => (
            <li key={person.id}>
              <span>{person.displayName}</span>
              <HudSwitch
                checked={chosen.includes(person.id)}
                label={CASE_TEXTS.shareLabel(person.displayName)}
                onChange={(on) => {
                  toggle(person.id, on);
                }}
              />
            </li>
          ))}
        </ul>
      )}
      {tooMany && (
        <p role="alert" className="tr-error">
          {CASE_TEXTS.tooMany(MAX_SHARES)}
        </p>
      )}
      {share.error && (
        <p role="alert" className="tr-error">
          {share.error.message}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <HudButton variant="ghost" size="sm" onClick={onClose}>
          {COMMON_TEXTS.cancel}
        </HudButton>
        <HudButton
          variant="solid"
          size="sm"
          disabled={tooMany || share.isPending || !people.data}
          onClick={save}
        >
          {share.isPending ? COMMON_TEXTS.saving : COMMON_TEXTS.save}
        </HudButton>
      </div>
    </Modal>
  );
}
