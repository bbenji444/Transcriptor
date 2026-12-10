/**
 * «Casos» (F3): las carpetas de audios, con la forma de las del localizador
 * (casos.css): un panel con un renglón por carpeta (nombre, si está abierta
 * o cerrada, cuántos audios tiene, con quién se comparte o de quién es, y
 * cuándo cambió), «Todas / Mías» y «Nueva carpeta». En `#/casos/<id>`, la
 * carpeta abierta (`CaseFolder`).
 *
 * No hace: no muestra los audios de una carpeta en la lista (se ven al
 * abrirla).
 */
import { type CSSProperties, useState } from 'react';

import { useCases } from '../../hooks/useCases';
import { sharingText } from '../../ui/cases';
import { formatDate } from '../../ui/audios';
import { caseHref, goTo } from '../../ui/route';
import { CASE_TEXTS, COMMON_TEXTS, SECTION_TEXTS } from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { HudPanel } from '../ui/HudPanel';
import { HudSegmented } from '../ui/HudSegmented';
import { Icon } from '../ui/Icon';
import { SectionHeading } from '../ui/SectionHeading';
import { CaseFolder } from './CaseFolder';
import { CaseForm } from './CaseForm';

type Which = 'all' | 'mine';

const WHICH_OPTIONS: readonly { value: Which; label: string }[] = [
  { value: 'all', label: CASE_TEXTS.filterAll },
  { value: 'mine', label: CASE_TEXTS.filterMine },
];

function CaseList() {
  const [which, setWhich] = useState<Which>('all');
  const [creating, setCreating] = useState(false);
  const folders = useCases(which === 'mine');

  return (
    <div className="tr-page seccion-tactil">
      <div className="tr-head hud-reveal">
        <SectionHeading
          kicker={COMMON_TEXTS.kicker}
          title={SECTION_TEXTS.casos.title}
          description={SECTION_TEXTS.casos.description}
          actions={
            <HudButton
              variant="solid"
              className="tr-btn"
              onClick={() => {
                setCreating(true);
              }}
            >
              <Icon name="add" />
              {CASE_TEXTS.create}
            </HudButton>
          }
        />
      </div>
      <div className="caso-filtro">
        <HudSegmented
          label={CASE_TEXTS.filterLabel}
          options={WHICH_OPTIONS}
          value={which}
          onChange={setWhich}
        />
      </div>
      {folders.isPending && <p className="hud-empty mt-3">{COMMON_TEXTS.loading}</p>}
      {folders.error && (
        <p role="alert" className="hud-empty tr-error mt-3">
          {folders.error.message}
        </p>
      )}
      {folders.data?.length === 0 && (
        <p className="hud-empty mt-3">
          {which === 'mine' ? CASE_TEXTS.emptyMine : CASE_TEXTS.empty}
        </p>
      )}
      {folders.data && folders.data.length > 0 && (
        <HudPanel className="caso-lista hud-reveal" style={{ '--i': 1 } as CSSProperties}>
          <ul>
            {folders.data.map((folder) => (
              <li key={folder.id}>
                <a className="caso-fila" href={caseHref(folder.id)} data-status={folder.status}>
                  <Icon
                    name={folder.mine ? 'folder' : 'folder_shared'}
                    className="caso-fila-icono"
                  />
                  <span className="caso-fila-principal">
                    <span className="caso-fila-nombre">{folder.name}</span>
                    <span className="caso-fila-meta">
                      <span className="caso-estado" data-status={folder.status}>
                        {CASE_TEXTS.status[folder.status]}
                      </span>
                      <span>{CASE_TEXTS.audios(folder.audioCount)}</span>
                      <span className={folder.mine ? undefined : 'caso-fila-dueno'}>
                        {sharingText(folder)}
                      </span>
                      <span>{CASE_TEXTS.updated(formatDate(folder.updatedAt))}</span>
                    </span>
                  </span>
                  <Icon name="chevron_right" className="caso-fila-flecha" />
                </a>
              </li>
            ))}
          </ul>
        </HudPanel>
      )}
      {creating && (
        <CaseForm
          onClose={() => {
            setCreating(false);
          }}
          onSaved={(id) => {
            goTo(caseHref(id));
          }}
        />
      )}
    </div>
  );
}

/**
 * @param caseId La carpeta abierta (`#/casos/<id>`), o `null` para la lista.
 */
export function CasesPage({ caseId }: { caseId: number | null }) {
  return caseId === null ? <CaseList /> : <CaseFolder key={caseId} id={caseId} />;
}
