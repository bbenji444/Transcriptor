/**
 * Reportes de un audio o de una carpeta (F5, ADR-0006).
 *
 * - `fetchAudioReport` pide el de un audio que la persona puede ver y que ya
 *   tiene texto (`GET /audios/{id}/report`).
 * - `fetchCaseReport` pide el de una carpeta que la persona puede ver, con sus
 *   audios (`GET /cases/{id}/report`).
 *
 * Los dos vienen en PDF (para imprimir o anexar) o en HTML (un solo archivo
 * que se abre sin internet). La dirección solo lleva el id y el formato,
 * nunca el nombre del audio ni su texto; la API responde el archivo con un
 * nombre neutro (`transcriptor-audio-1-20261209.pdf`), sin guardarlo, y deja
 * cada reporte en la bitácora.
 *
 * Reescrito con la forma de `services/reports.ts` del localizador: allá se
 * pedían por POST con el periodo, el radio y los colores del mapa; aquí no
 * hay nada de eso.
 *
 * Lo usa `hooks/useDownloads.ts`. No hace: no guarda el archivo (eso es
 * `saveFile`) ni sabe qué lleva el reporte (lo decide el servidor).
 */
import { apiUrl } from '../config/api';
import { type ApiFile, requestFile } from './http';

/** En qué se entrega el reporte. */
export type ReportFormat = 'pdf' | 'html';

/** La dirección del reporte de algo (`audios/1/report?format=pdf`). */
function reportUrl(kind: 'audios' | 'cases', id: number, format: ReportFormat): string {
  const params = new URLSearchParams({ format });
  return `${apiUrl(`${kind}/${String(id)}/report`)}?${params.toString()}`;
}

/**
 * El reporte de un audio.
 *
 * @param audioId El audio.
 * @param format `pdf` o `html`.
 * @returns El archivo y su nombre.
 * @throws {ApiError} `audio_not_ready` (409) si todavía no tiene texto;
 *   `audio_not_found` (404) si ya no existe o no se puede ver.
 */
export function fetchAudioReport(audioId: number, format: ReportFormat): Promise<ApiFile> {
  return requestFile(reportUrl('audios', audioId, format));
}

/**
 * El reporte de una carpeta con sus audios.
 *
 * @param caseId La carpeta.
 * @param format `pdf` o `html`.
 * @returns El archivo y su nombre.
 * @throws {ApiError} `case_not_found` (404) si ya no existe o no se puede ver.
 */
export function fetchCaseReport(caseId: number, format: ReportFormat): Promise<ApiFile> {
  return requestFile(reportUrl('cases', caseId, format));
}
