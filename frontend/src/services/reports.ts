/**
 * Reportes de una carpeta o de una consulta (`/api/v1/reports`, F7, ADR-0005).
 *
 * - `fetchCaseReport` pide el reporte de una carpeta que la persona puede ver,
 *   en PDF o en HTML interactivo, con las consultas del periodo elegido
 *   (`fromDate`/`toDate`, días de la Ciudad de México; sin fechas, todo el
 *   historial de cada número), si se manda, el radio de las coincidencias
 *   (`coincidenceM`; sin él, el del servidor) y el color de cada número que
 *   se cambió en la pantalla (`colors`; los demás, el de fábrica).
 * - `fetchLookupReport` pide el de una consulta propia del historial.
 *
 * Los ids van en el **cuerpo** (POST), como el resto del módulo: la URL nunca
 * lleva datos de la consulta. La API responde el archivo con un nombre que no
 * trae el número (`reporte-caso-7-20261202-1530.pdf`).
 *
 * Lo usa `hooks/useDownloads.ts`. No hace: no guarda el archivo (eso es
 * `saveFile`) ni sabe qué lleva el reporte (lo decide el servidor).
 */
import { apiUrl } from '../config/api';
import type { TrackPeriod } from './cases';
import { type ApiFile, requestFile } from './http';

/** En qué se entrega el reporte. */
export type ReportFormat = 'pdf' | 'html';

/**
 * Qué lleva el reporte de una carpeta: el periodo de arriba del mapa (los dos
 * días en `null`, todo el historial), el radio de las coincidencias y los
 * colores de la pantalla.
 */
export interface CaseReportOptions extends TrackPeriod {
  /** Radio de las coincidencias en metros; sin él, el del servidor (500 m). */
  coincidenceM?: number;
  /**
   * El color (`#rrggbb`) de cada número que se cambió en la pantalla, por sus
   * 10 dígitos (Benji, 05/12/2026: el mismo color en la pantalla y en el
   * reporte); los demás van con el de fábrica.
   */
  colors?: Readonly<Record<string, string>>;
}

/**
 * El reporte de una carpeta.
 *
 * @param caseId La carpeta.
 * @param format `pdf` o `html` (interactivo, con mapa de seguimiento).
 * @param options El periodo (`fromDate`/`toDate`, `AAAA-MM-DD` o `null`) y,
 *   si se eligieron, el radio de las coincidencias y los colores.
 * @returns El archivo y su nombre.
 * @throws {ApiError} `case_not_found` si ya no existe o no se puede ver;
 *   `invalid_case` si el periodo, el radio o un color no son válidos.
 */
export function fetchCaseReport(
  caseId: number,
  format: ReportFormat,
  options: CaseReportOptions,
): Promise<ApiFile> {
  const { fromDate, toDate, coincidenceM, colors } = options;
  // El radio solo viaja si se eligió: sin él, el servidor usa el suyo.
  const radius = coincidenceM === undefined ? {} : { coincidenceM };
  // Los colores, solo si se cambió alguno: sin ellos, los de fábrica.
  const tinted = colors && Object.keys(colors).length > 0 ? { colors } : {};
  return requestFile(apiUrl('reports/case'), 'POST', {
    caseId,
    format,
    fromDate,
    toDate,
    ...radius,
    ...tinted,
  });
}

/**
 * El reporte de una consulta propia del historial.
 *
 * @param lookupId La consulta.
 * @param format `pdf` o `html`.
 * @returns El archivo y su nombre.
 * @throws {ApiError} `lookup_not_found` si no existe o no es de quien pide.
 */
export function fetchLookupReport(lookupId: number, format: ReportFormat): Promise<ApiFile> {
  return requestFile(apiUrl('reports/lookup'), 'POST', { lookupId, format });
}
