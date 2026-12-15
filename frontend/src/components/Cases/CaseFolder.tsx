/**
 * Una carpeta abierta (`#/casos/<id>`), con la forma de las carpetas del
 * localizador (casos.css): las migas para regresar arriba; debajo, en su
 * propio renglón como en «Audios» (F7, D16), el rótulo y el nombre grande;
 * luego su estado, cuántos audios tiene y de quién es; las acciones (editar, compartir,
 * borrar y «Subir audios aquí»); las notas en un renglón que se abre al
 * tocarlo; y la tabla de sus audios.
 *
 * Solo su dueña la cambia, la comparte o la borra; a quien se la comparten
 * la ve en solo lectura. Al borrarla, sus audios no se borran: quedan
 * sueltos. F5: «Generar reporte» (PDF o HTML) lo tienen las dos.
 *
 * No hace: no sube audios (lleva a «Transcribir» con la carpeta elegida).
 */
import { useState } from 'react';

import { useCase, useDeleteCase } from '../../hooks/useCases';
import type { AudioFilters } from '../../services/audios';
import { ApiError } from '../../services/http';
import { useUploadsStore } from '../../store/uploads';
import { sharingText } from '../../ui/cases';
import { formatMexicoCity } from '../../ui/dates';
import { goTo, sectionHref } from '../../ui/route';
import { CASE_TEXTS, COMMON_TEXTS } from '../../ui/texts';
import { AudioTable } from '../Audios/AudioTable';
import { ConfirmDelete } from '../ConfirmDelete';
import { ReportButton } from '../Reports/ReportButton';
import { HudButton } from '../ui/HudButton';
import { HudPanel } from '../ui/HudPanel';
import { Icon } from '../ui/Icon';
import { CaseForm } from './CaseForm';
import { CaseShareDialog } from './CaseShareDialog';

function Breadcrumb({ name }: { name?: string }) {
  return (
    <nav className="caso-migas" aria-label={CASE_TEXTS.breadcrumb}>
      <a className="hud-btn caso-volver" href={sectionHref('casos')}>
        <span>
          <Icon name="chevron_left" />
          {CASE_TEXTS.back}
        </span>
      </a>
      {name && (
        <>
          <Icon name="chevron_right" className="caso-migas-separador" />
          <span className="caso-migas-actual" aria-current="page">
            <Icon name="folder" />
            <span className="truncate">{name}</span>
          </span>
        </>
      )}
    </nav>
  );
}

export function CaseFolder({ id }: { id: number }) {
  const folder = useCase(id);
  const remove = useDeleteCase();
  const setUploadCase = useUploadsStore((state) => state.setCaseId);
  const [dialog, setDialog] = useState<'edit' | 'share' | null>(null);
  const [notesOpen, setNotesOpen] = useState(false);

  if (!folder.data) {
    const missing =
      folder.error instanceof ApiError &&
      (folder.error.status === 404 || folder.error.status === 403);
    return (
      <div className="tr-page seccion-tactil">
        <Breadcrumb />
        <p
          role={folder.error ? 'alert' : 'status'}
          className={`hud-empty mt-4 ${folder.error ? 'tr-error' : ''}`}
        >
          {folder.error
            ? missing
              ? CASE_TEXTS.notFound
              : folder.error.message
            : COMMON_TEXTS.loading}
        </p>
      </div>
    );
  }

  const data = folder.data;
  const filters: AudioFilters = { status: null, caseId: data.id, mine: false, q: '' };
  // Lo baja cualquiera que vea la carpeta: la dueña y a quien se la comparten.
  const report = <ReportButton subject={{ kind: 'case', caseId: data.id, name: data.name }} />;

  return (
    <div className="tr-page seccion-tactil">
      <div className="caso-arriba tr-carpeta-arriba">
        <Breadcrumb name={data.name} />
        <div className="caso-encabezado">
          <div className="caso-encabezado-texto">
            <p className="hud-kicker">{CASE_TEXTS.kicker}</p>
            <h2 className="hud-title tr-carpeta-titulo">{data.name}</h2>
            <div className="caso-encabezado-meta">
              <span className="caso-estado" data-status={data.status}>
                {CASE_TEXTS.status[data.status]}
              </span>
              <span>{CASE_TEXTS.audios(data.audioCount)}</span>
              <span>{CASE_TEXTS.updated(formatMexicoCity(data.updatedAt))}</span>
            </div>
          </div>
          {data.mine ? (
            <div className="caso-acciones">
              {data.status === 'open' && (
                <HudButton
                  size="sm"
                  variant="solid"
                  onClick={() => {
                    setUploadCase(data.id);
                    goTo(sectionHref('transcribir'));
                  }}
                >
                  <Icon name="upload_file" />
                  {CASE_TEXTS.uploadHere}
                </HudButton>
              )}
              {report}
              <HudButton
                size="sm"
                onClick={() => {
                  setDialog('edit');
                }}
              >
                <Icon name="edit" />
                {CASE_TEXTS.edit}
              </HudButton>
              <HudButton
                size="sm"
                onClick={() => {
                  setDialog('share');
                }}
              >
                <Icon name="share" />
                {CASE_TEXTS.share}
              </HudButton>
              <ConfirmDelete
                what={CASE_TEXTS.deleteWhat(data.name)}
                label={CASE_TEXTS.deleteLabel}
                verb={CASE_TEXTS.deleteVerb}
                busy={remove.isPending}
                onConfirm={() => {
                  remove.mutate(data.id, {
                    onSuccess: () => {
                      goTo(sectionHref('casos'));
                    },
                  });
                }}
              />
            </div>
          ) : (
            <>
              <p className="caso-solo-lectura tr-solo-lectura">
                <Icon name="visibility" />
                {CASE_TEXTS.readOnly(data.ownerName)}
              </p>
              <div className="caso-acciones">{report}</div>
            </>
          )}
          {data.notes && (
            <button
              type="button"
              className="caso-notas"
              aria-label={CASE_TEXTS.notesLabel}
              aria-expanded={notesOpen}
              onClick={() => {
                setNotesOpen((open) => !open);
              }}
            >
              {data.notes}
            </button>
          )}
        </div>
      </div>
      <p className="tr-compartida">
        <Icon name={data.mine && data.sharedWith.length === 0 ? 'person' : 'folder_shared'} />
        {sharingText(data)}
      </p>
      {data.mine && <p className="tr-campo-nota">{CASE_TEXTS.deleteHint}</p>}
      {remove.error && (
        <p role="alert" className="tr-error">
          {remove.error.message}
        </p>
      )}
      <HudPanel className="tr-lista hud-reveal">
        <div className="hud-section-head">
          <span className="hud-section-title">{CASE_TEXTS.audiosTitle}</span>
        </div>
        <AudioTable filters={filters} showFolder={false} emptyText={CASE_TEXTS.noAudios} />
      </HudPanel>

      {dialog === 'edit' && (
        <CaseForm
          folder={data}
          onClose={() => {
            setDialog(null);
          }}
        />
      )}
      {dialog === 'share' && (
        <CaseShareDialog
          folder={data}
          onClose={() => {
            setDialog(null);
          }}
        />
      )}
    </div>
  );
}
