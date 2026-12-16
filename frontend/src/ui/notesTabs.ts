/**
 * Los `id` de las pestañas de las notas de un audio y de sus paneles
 * (rediseño del 16/12/2026), para enlazarlos con `aria-controls` y
 * `aria-labelledby`.
 *
 * Lo usan `NotesTabs` y `AudioView`. No hace: no dibuja nada.
 */

/** El `id` de una pestaña (`<prefijo>-tab-<id>`) y el de su panel (`<prefijo>-panel-<id>`). */
export function notesTabIds(prefix: string, id: string): { tab: string; panel: string } {
  return { tab: `${prefix}-tab-${id}`, panel: `${prefix}-panel-${id}` };
}
