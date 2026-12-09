/**
 * «Generar reporte» (F7, ADR-0005): bajar el reporte de una carpeta de caso o
 * de una consulta del historial, en PDF o en HTML interactivo.
 *
 * Es un botón reutilizable más su ventana, como «Agregar a caso»:
 * - `variant="button"`: un `HudButton` con texto (encabezado de la carpeta,
 *   ficha de un resultado); `variant="icon"`: el botoncito redondo de un
 *   renglón del historial.
 * - La ventana ofrece los dos formatos, cada uno con lo que trae. El de una
 *   carpeta trae las consultas del periodo elegido arriba del mapa (Benji,
 *   04/12/2026), y la ventana dice cuál; con «Todo», todo el historial de
 *   cada número. Si quien lo pone sabe el radio de las coincidencias
 *   (`coincidenceM`), viaja también; sin él, el servidor usa el suyo. Lo
 *   mismo los colores que se les cambiaron a los números en la pantalla
 *   (`colors`): el reporte los pinta igual.
 * - Mientras se genera, el botón elegido dice «Generando…»; al terminar, el
 *   navegador descarga el archivo y la ventana dice «Listo».
 *
 * Lo ve cualquiera que pueda ver la carpeta o la consulta (la API respeta la
 * seguridad por filas y deja cada reporte en la bitácora).
 *
 * No hace: no arma el reporte (lo hace el servidor) ni lo guarda en el
 * navegador más allá de la descarga.
 */
import { useState } from 'react';

import { type ReportTarget, useReportDownload } from '../../hooks/useDownloads';
import type { TrackPeriod } from '../../services/cases';
import type { ReportFormat } from '../../services/reports';
import { periodText } from '../../ui/casePeriod';
import { REPORT_TEXTS, TEXTS } from '../../ui/texts';
import { CaseIcon, type CaseIconName } from '../Cases/CaseIcon';
import { Modal } from '../Deliveries/Modal';
import { HudButton } from '../ui/HudButton';

/**
 * De qué es el reporte: una carpeta (con su nombre y el periodo de arriba del
 * mapa) o una consulta.
 */
export type ReportSubject =
  | { kind: 'case'; caseId: number; name: string; period: TrackPeriod }
  | { kind: 'lookup'; lookupId: number };

interface FormatOption {
  format: ReportFormat;
  icon: CaseIconName;
  label: string;
  hint: string;
}

const FORMATS: readonly FormatOption[] = [
  { format: 'pdf', icon: 'picture_as_pdf', label: REPORT_TEXTS.pdf, hint: REPORT_TEXTS.pdfHint },
  { format: 'html', icon: 'map', label: REPORT_TEXTS.html, hint: REPORT_TEXTS.htmlHint },
];

/** Lo que se eligió en la pantalla y el reporte de una carpeta repite. */
interface ScreenChoices {
  coincidenceM: number | undefined;
  colors: Readonly<Record<string, string>> | undefined;
}

function targetOf(subject: ReportSubject, { coincidenceM, colors }: ScreenChoices): ReportTarget {
  if (subject.kind === 'lookup') return { kind: 'lookup', lookupId: subject.lookupId };
  const { fromDate, toDate } = subject.period;
  const radius = coincidenceM === undefined ? {} : { coincidenceM };
  const tinted = colors === undefined ? {} : { colors };
  return {
    kind: 'case',
    caseId: subject.caseId,
    options: { fromDate, toDate, ...radius, ...tinted },
  };
}

interface ReportDialogProps {
  subject: ReportSubject;
  choices: ScreenChoices;
  onClose: () => void;
}

function ReportDialog({ subject, choices, onClose }: ReportDialogProps) {
  const download = useReportDownload();
  const isCase = subject.kind === 'case';

  return (
    <Modal title={isCase ? REPORT_TEXTS.caseTitle : REPORT_TEXTS.lookupTitle} onClose={onClose}>
      <p className="text-sm text-slate-300">
        {isCase
          ? REPORT_TEXTS.caseIntro(subject.name, periodText(subject.period))
          : REPORT_TEXTS.lookupIntro}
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
                download.start(targetOf(subject, choices), option.format);
              }}
            >
              <CaseIcon name={option.icon} className="reporte-formato-icono" />
              <span className="reporte-formato-texto">
                <strong>{running ? REPORT_TEXTS.generating : option.label}</strong>
                <span>{option.hint}</span>
              </span>
            </button>
          );
        })}
      </div>
      {download.done && download.running === null && !download.error && (
        <p role="status" className="text-sm text-emerald-200">
          {REPORT_TEXTS.done}
        </p>
      )}
      {download.error && (
        <p role="alert" className="text-xs text-rose-300">
          {download.error.message}
        </p>
      )}
      <p className="reporte-nota">
        {REPORT_TEXTS.audit} {REPORT_TEXTS.confidential}
      </p>
      <div className="flex justify-end">
        <HudButton size="sm" variant="ghost" onClick={onClose}>
          {TEXTS.cancel}
        </HudButton>
      </div>
    </Modal>
  );
}

interface ReportButtonProps {
  subject: ReportSubject;
  /**
   * Radio de las coincidencias (metros) para el reporte de una carpeta; sin
   * él, el del servidor. Lo pone quien conoce el radio elegido en pantalla.
   */
  coincidenceM?: number;
  /**
   * El color de cada número que se cambió en la pantalla, por sus 10 dígitos,
   * para el reporte de una carpeta; sin él, los de fábrica.
   */
  colors?: Readonly<Record<string, string>>;
  /** `icon`: botoncito redondo de renglón; `button`: botón con texto. */
  variant?: 'icon' | 'button';
  /** Clases del botón redondo (tamaño y visibilidad del renglón que lo lleva). */
  className?: string;
}

export function ReportButton({
  subject,
  coincidenceM,
  colors,
  variant = 'button',
  className = '',
}: ReportButtonProps) {
  const [open, setOpen] = useState(false);
  const show = () => {
    setOpen(true);
  };
  return (
    <>
      {variant === 'icon' ? (
        <button
          type="button"
          aria-label={REPORT_TEXTS.generate}
          title={REPORT_TEXTS.generateHint}
          onClick={show}
          className={`hud-btn hud-btn--sm grid shrink-0 place-items-center rounded-full p-0 ${className}`}
        >
          <CaseIcon name="description" />
        </button>
      ) : (
        <HudButton size="sm" title={REPORT_TEXTS.generateHint} onClick={show}>
          <CaseIcon name="description" />
          {REPORT_TEXTS.generate}
        </HudButton>
      )}
      {open && (
        <ReportDialog
          subject={subject}
          choices={{ coincidenceM, colors }}
          onClose={() => {
            setOpen(false);
          }}
        />
      )}
    </>
  );
}
