/**
 * Reglas de presentación de las carpetas de audios (F3) que comparten la
 * lista de «Casos» y una carpeta abierta: con quién se comparte o de quién
 * es.
 *
 * Escrito de nuevo para el transcriptor: el `ui/cases.ts` del localizador
 * era de las carpetas de números con trayecto y no queda nada de él.
 *
 * No hace: no pide nada al servidor ni dibuja.
 */
import type { Case } from '../services/cases';
import { CASE_TEXTS } from './texts';

/**
 * Con quién se comparte la carpeta (si es mía) o de quién es (si me la
 * comparten).
 *
 * @example sharingText(miaSinCompartir) // 'No se comparte con nadie.'
 * @example sharingText(deAna) // 'De Ana López'
 */
export function sharingText(folder: Pick<Case, 'mine' | 'ownerName' | 'sharedWith'>): string {
  if (!folder.mine) return CASE_TEXTS.ownerOf(folder.ownerName);
  return folder.sharedWith.length > 0
    ? CASE_TEXTS.sharedWith(folder.sharedWith.map((person) => person.displayName))
    : CASE_TEXTS.notShared;
}
