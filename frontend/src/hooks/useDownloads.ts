/**
 * Descarga de los reportes (F5, ADR-0006): el de un audio o el de una
 * carpeta, en PDF o en HTML.
 *
 * Reescrito con la forma de `hooks/useDownloads.ts` del localizador:
 * `saveFile` llega igual (descarga normal del navegador con el nombre que
 * sugiere la API en `Content-Disposition`). Lo que cambia: allá el HTML
 * interactivo se abría en otra pestaña porque necesitaba el mapa en línea;
 * aquí el HTML es un solo archivo que se abre sin internet, así que los dos
 * formatos se descargan igual.
 *
 * Una descarga a la vez: la que corre se marca como «Generando…»; al
 * terminar, «Listo»; si falla, la frase del error (`reportError`).
 *
 * No hace: no decide qué lleva el reporte ni lo guarda en ningún lado del
 * navegador más allá de la descarga.
 */
import { useMutation } from '@tanstack/react-query';

import { ApiError, type ApiFile } from '../services/http';
import { fetchAudioReport, fetchCaseReport, type ReportFormat } from '../services/reports';
import { REPORT_TEXTS } from '../ui/texts';

// Tiempo antes de liberar el archivo en memoria: el navegador lo sigue
// leyendo un momento después del clic que inicia la descarga (igual que en
// el localizador).
const REVOKE_DELAY_MS = 60_000;

// Si la API no sugiere nombre; neutro como el suyo, sin el del audio.
const FALLBACK_NAME: Record<ReportFormat, string> = {
  pdf: 'transcriptor-reporte.pdf',
  html: 'transcriptor-reporte.html',
};

// Códigos HTTP con frase propia (los demás dicen el mensaje de la API).
const HTTP_NOT_FOUND = 404;
const HTTP_FORBIDDEN = 403;
const HTTP_CONFLICT = 409;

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

/** De qué se pide el reporte. */
export type ReportTarget = { kind: 'audio'; audioId: number } | { kind: 'case'; caseId: number };

/**
 * La frase de un error al generar un reporte.
 *
 * @param error Lo que lanzó la petición.
 * @returns «El audio todavía no tiene texto» (409 `audio_not_ready`), «Ya no
 *   existe o no lo puedes ver» (404), o el mensaje de siempre de la app (el
 *   de la API en español, o «No se pudo contactar a la API»).
 */
export function reportError(error: Error): string {
  if (error instanceof ApiError) {
    if (error.status === HTTP_CONFLICT && error.code === 'audio_not_ready') {
      return REPORT_TEXTS.notReady;
    }
    if (error.status === HTTP_NOT_FOUND || error.status === HTTP_FORBIDDEN) {
      return REPORT_TEXTS.notFound;
    }
  }
  return error.message;
}

async function run(target: ReportTarget, format: ReportFormat): Promise<void> {
  const file =
    target.kind === 'audio'
      ? await fetchAudioReport(target.audioId, format)
      : await fetchCaseReport(target.caseId, format);
  saveFile(file, FALLBACK_NAME[format]);
}

/**
 * Descarga el reporte de un audio o de una carpeta.
 *
 * @returns `start(target, format)` para iniciar una descarga, qué formato
 *   corre ahora, la frase del último error y qué formato terminó bien.
 */
export function useReportDownload() {
  const mutation = useMutation({
    mutationFn: ({ target, format }: { target: ReportTarget; format: ReportFormat }) =>
      run(target, format),
  });
  return {
    start(target: ReportTarget, format: ReportFormat) {
      if (mutation.isPending) return;
      mutation.mutate({ target, format });
    },
    running: mutation.isPending ? mutation.variables.format : null,
    error: mutation.error ? reportError(mutation.error) : null,
    done: mutation.isSuccess ? mutation.variables.format : null,
  };
}
