/**
 * «Casos» (F3; rediseño de la F9, `docs/maqueta/rediseno-f9.html`): las
 * carpetas de audios como fichas (`CaseCard`: nombre, si está abierta, el
 * espectro de sus audios, cuántos hay de cada valoración, con quién se
 * comparte y cuándo cambió), «Todas / Mías» y «Nueva carpeta», sobre la
 * portada con el piso de ondas. En `#/casos/<id>`, la carpeta abierta
 * (`CaseFolder`).
 *
 * No hace: no muestra los audios de una carpeta en la lista (se ven al
 * abrirla).
 */
import { type CSSProperties, useMemo, useState } from 'react';

import { useCases } from '../../hooks/useCases';
import { caseHref, goTo } from '../../ui/route';
import { tiltHandlers } from '../../ui/tilt';
import { CASE_TEXTS, COMMON_TEXTS, SECTION_TEXTS } from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { HudSegmented } from '../ui/HudSegmented';
import { Icon } from '../ui/Icon';
import { SectionCover } from '../ui/SectionCover';
import { SectionHeading } from '../ui/SectionHeading';
import { CaseCard } from './CaseCard';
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
  const tilt = useMemo(() => tiltHandlers(), []);
  const open = () => {
    setCreating(true);
  };

  return (
    <div className="tr-page seccion-tactil">
      <SectionCover className="tr-head hud-reveal">
        <SectionHeading
          kicker={COMMON_TEXTS.kicker}
          title={SECTION_TEXTS.casos.title}
          description={SECTION_TEXTS.casos.description}
          actions={
            <HudButton variant="solid" className="tr-btn" onClick={open}>
              <Icon name="add" />
              {CASE_TEXTS.create}
            </HudButton>
          }
        />
      </SectionCover>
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
        <div className="f9-carpetas" {...tilt}>
          {folders.data.map((folder, index) => (
            <CaseCard key={folder.id} folder={folder} index={index} />
          ))}
          <button
            type="button"
            className="f9-nueva"
            style={{ '--i': folders.data.length } as CSSProperties}
            onClick={open}
          >
            <Icon name="add" />
            <span className="f9-etq">{CASE_TEXTS.create}</span>
          </button>
        </div>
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
