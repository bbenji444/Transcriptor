/**
 * «Generar reporte» (F5, ADR-0006): bajar el reporte de un audio o de una
 * carpeta, en PDF o en HTML.
 *
 * Reescrito con la forma de `components/Reports/ReportButton.tsx` del
 * localizador: un botón más su ventana (`Modal`, la de «Casos»), con las
 * tarjetas de `styles/reportes.css` (copiado idéntico). Sin periodo, mapa,
 * colores ni coincidencias: aquí no hay trayecto.
 *
 * - El botón va en el encabezado de un audio (junto a «Volver a analizar»,
 *   como en la maqueta) y en el de una carpeta. El de un audio solo se
 *   prende con el audio listo; si no, se ve apagado y dice por qué
 *   (`disabledReason`).
 * - La ventana ofrece los dos formatos, cada uno con lo que trae. Mientras
 *   se genera, el elegido dice «Generando…»; al terminar, el navegador
 *   descarga el archivo con el nombre de la API y la ventana dice «Listo».
 *
 * Lo ve cualquiera que pueda ver el audio o la carpeta (la API respeta la
 * seguridad por filas y deja cada reporte en la bitácora).
 *
 * No hace: no arma el reporte (lo hace el servidor) ni lo guarda en el
 * navegador más allá de la descarga.
 */
import { useId, useState } from 'react';

import { type ReportTarget, useReportDownload } from '../../hooks/useDownloads';
import type { ReportFormat } from '../../services/reports';
import { COMMON_TEXTS, REPORT_TEXTS } from '../../ui/texts';
import { Modal } from '../Deliveries/Modal';
import { HudButton } from '../ui/HudButton';
import { Icon, type IconName } from '../ui/Icon';

/** De qué es el reporte: un audio o una carpeta, con su nombre. */
export type ReportSubject =
  { kind: 'audio'; audioId: number; name: string } | { kind: 'case'; caseId: number; name: string };

interface FormatOption {
  format: ReportFormat;
  icon: IconName;
  label: string;
  hint: string;
}

// Los íconos de la maqueta («Reporte HTML» y «Reporte PDF», 09/12/2026).
const FORMATS: readonly FormatOption[] = [
  { format: 'pdf', icon: 'picture_as_pdf', label: REPORT_TEXTS.pdf, hint: REPORT_TEXTS.pdfHint },
  { format: 'html', icon: 'language', label: REPORT_TEXTS.html, hint: REPORT_TEXTS.htmlHint },
];

function targetOf(subject: ReportSubject): ReportTarget {
  return subject.kind === 'audio'
    ? { kind: 'audio', audioId: subject.audioId }
    : { kind: 'case', caseId: subject.caseId };
}

interface ReportDialogProps {
  subject: ReportSubject;
  onClose: () => void;
}

function ReportDialog({ subject, onClose }: ReportDialogProps) {
  const download = useReportDownload();
  const isAudio = subject.kind === 'audio';

  return (
    <Modal title={isAudio ? REPORT_TEXTS.audioTitle : REPORT_TEXTS.caseTitle} onClose={onClose}>
      <p className="tr-campo-nota">
        {isAudio ? REPORT_TEXTS.audioIntro(subject.name) : REPORT_TEXTS.caseIntro(subject.name)}
      </p>
      <div className="reporte-formatos" role="group" aria-label={REPORT_TEXTS.generate}>
        {FORMATS.map((option) => {
          const running = download.running === option.format;
          return (
            <button
              key={option.format}
              type="button"
              className="reporte-formato"
              disabled={download.running !== null}
              aria-busy={running}
              onClick={() => {
                download.start(targetOf(subject), option.format);
              }}
            >
              <Icon name={option.icon} className="reporte-formato-icono" />
              <span className="reporte-formato-texto">
                <strong>{running ? REPORT_TEXTS.generating : option.label}</strong>
                <span>{option.hint}</span>
              </span>
            </button>
          );
        })}
      </div>
      {download.done && download.running === null && !download.error && (
        <p role="status" className="text-xs text-emerald-300">
          {REPORT_TEXTS.done}
        </p>
      )}
      {download.error && (
        <p role="alert" className="tr-error">
          {download.error}
        </p>
      )}
      <p className="reporte-nota">
        {REPORT_TEXTS.audit} {REPORT_TEXTS.confidential}
      </p>
      <div className="flex justify-end">
        <HudButton size="sm" variant="ghost" onClick={onClose}>
          {COMMON_TEXTS.close}
        </HudButton>
      </div>
    </Modal>
  );
}

interface ReportButtonProps {
  subject: ReportSubject;
  /** Si no se puede generar todavía, por qué (el botón se ve apagado). */
  disabledReason?: string | null;
  /** Clases extra del botón (`tr-btn` en el encabezado de un audio). */
  className?: string;
}

export function ReportButton({ subject, disabledReason = null, className }: ReportButtonProps) {
  const [open, setOpen] = useState(false);
  const reasonId = useId();
  const disabled = disabledReason !== null;
  return (
    <>
      <HudButton
        size="sm"
        className={className}
        title={disabledReason ?? REPORT_TEXTS.generateHint}
        disabled={disabled}
        aria-describedby={disabled ? reasonId : undefined}
        onClick={() => {
          setOpen(true);
        }}
      >
        <Icon name="description" />
        {REPORT_TEXTS.generate}
      </HudButton>
      {disabled && (
        <span id={reasonId} className="sr-only">
          {disabledReason}
        </span>
      )}
      {open && !disabled && (
        <ReportDialog
          subject={subject}
          onClose={() => {
            setOpen(false);
          }}
        />
      )}
    </>
  );
}
