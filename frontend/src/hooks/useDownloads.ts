/**
 * Descargas de reportes (F7, ADR-0005): el de una carpeta de caso o el de una
 * consulta del historial, en PDF o en HTML interactivo.
 *
 * Adaptado de `hooks/useDownloads.ts` del monitor: `saveFile` llega igual
 * (descarga normal del navegador con el nombre que sugiere la API). Lo que
 * cambia: en vez de las descargas de una búsqueda de noticias (PDF, CSV,
 * GeoJSON, imprimir), aquí se pide el reporte de una carpeta o de una
 * consulta, y la API lo genera con POST (`services/reports.ts`).
 *
 * El PDF se descarga; el HTML interactivo se abre como página en una pestaña
 * nueva (`showPage`). Una a la vez: la que corre se marca como «Generando…».
 *
 * No hace: no decide qué lleva el reporte ni lo guarda en ningún lado del
 * navegador más allá de la descarga.
 */
import { useMutation } from '@tanstack/react-query';

import type { ApiFile } from '../services/http';
import {
  type CaseReportOptions,
  fetchCaseReport,
  fetchLookupReport,
  type ReportFormat,
} from '../services/reports';
import { REPORT_TEXTS } from '../ui/texts';

// Tiempo antes de liberar el archivo en memoria: el navegador lo sigue
// leyendo un momento después del clic que inicia la descarga.
const REVOKE_DELAY_MS = 60_000;

const FALLBACK_NAME: Record<ReportFormat, string> = {
  pdf: 'reporte.pdf',
  html: 'reporte.html',
};

/**
 * Guarda un archivo de la API en la computadora (descarga normal del navegador).
 *
 * @param file Contenido y nombre sugerido.
 * @param fallbackName Nombre si la API no sugirió uno.
 */
export function saveFile(file: ApiFile, fallbackName: string): void {
  const url = URL.createObjectURL(file.blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = file.filename ?? fallbackName;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => {
    URL.revokeObjectURL(url);
  }, REVOKE_DELAY_MS);
}

/** De qué se pide el reporte (el de una carpeta, con su periodo y su radio). */
export type ReportTarget =
  | { kind: 'case'; caseId: number; options: CaseReportOptions }
  | { kind: 'lookup'; lookupId: number };

/**
 * Muestra el HTML interactivo como página en la pestaña que se abrió al
 * hacer clic (Benji, 02/12/2026: «los html me refería a la página dinámica»).
 * Abierto como archivo descargado (`file://`), el navegador no carga las
 * calles ni el mapa; servido desde aquí, sí. Si el navegador no dejó abrir la
 * pestaña, se descarga como antes.
 *
 * @param file El reporte HTML.
 * @param tab La pestaña abierta al clic, o `null`.
 */
export function showPage(file: ApiFile, tab: Window | null): void {
  if (!tab || tab.closed) {
    saveFile(file, FALLBACK_NAME.html);
    return;
  }
  // El archivo vive mientras la pestaña lo necesite; no se libera con
  // REVOKE_DELAY_MS porque «Recargar» en esa pestaña lo volvería a leer.
  tab.location.href = URL.createObjectURL(file.blob);
}

async function run(target: ReportTarget, format: ReportFormat, tab: Window | null): Promise<void> {
  try {
    const file =
      target.kind === 'case'
        ? await fetchCaseReport(target.caseId, format, target.options)
        : await fetchLookupReport(target.lookupId, format);
    if (format === 'html') showPage(file, tab);
    else saveFile(file, FALLBACK_NAME[format]);
  } catch (error) {
    tab?.close();
    throw error;
  }
}

/**
 * Descarga el reporte de una carpeta o de una consulta.
 *
 * @returns `start(target, format)` para iniciar una descarga, qué formato
 *   corre ahora, el último error (mensaje de la API en español) y si ya
 *   terminó bien la última.
 */
export function useReportDownload() {
  const mutation = useMutation({
    mutationFn: ({
      target,
      format,
      tab,
    }: {
      target: ReportTarget;
      format: ReportFormat;
      tab: Window | null;
    }) => run(target, format, tab),
  });
  return {
    start(target: ReportTarget, format: ReportFormat) {
      if (mutation.isPending) return;
      // La pestaña se abre en el clic: después de esperar a la API, el
      // navegador la bloquearía como ventana emergente.
      const tab = format === 'html' ? window.open('', '_blank') : null;
      if (tab) tab.document.title = REPORT_TEXTS.generating;
      mutation.mutate({ target, format, tab });
    },
    running: mutation.isPending ? mutation.variables.format : null,
    error: mutation.error,
    done: mutation.isSuccess ? mutation.variables.format : null,
  };
}
