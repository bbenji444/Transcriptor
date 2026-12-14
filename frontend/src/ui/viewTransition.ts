/**
 * Cambio de pantalla con transición de vista (F7, 3.7).
 *
 * Si el navegador sabe hacer transiciones de vista (`startViewTransition`,
 * hoy solo Chromium) y la persona no pidió reducir el movimiento, la
 * pantalla vieja se desvanece y la nueva sube un poco (la animación está en
 * `transcriptor.css`, sobre `main[data-seccion]`). Si no, el cambio es
 * inmediato, como antes (riesgo H15 de la especificación).
 *
 * No hace: no decide a qué pantalla ir ni dibuja nada; solo envuelve el
 * cambio que le pasan.
 */

/** Lo único que se usa del documento: así se prueba sin navegador. */
interface TransitionDocument {
  startViewTransition?: unknown;
}

/**
 * Hace el cambio de pantalla, con transición si se puede.
 *
 * @param swap Cambia la pantalla. Tiene que dejar el DOM listo al volver
 *   (en React, dentro de `flushSync`), porque el navegador toma la foto de
 *   la pantalla nueva justo después.
 * @param reducedMotion Si la persona pidió reducir el movimiento.
 * @param doc El documento (en pruebas, uno simulado).
 * @returns `true` si hubo transición; `false` si el cambio fue inmediato.
 */
export function swapWithTransition(
  swap: () => void,
  reducedMotion: boolean,
  doc: TransitionDocument = document,
): boolean {
  const start = doc.startViewTransition;
  if (typeof start !== 'function' || reducedMotion) {
    swap();
    return false;
  }
  // Se llama como método del documento: suelta, el navegador la rechaza.
  (start as (update: () => void) => unknown).call(doc, swap);
  return true;
}
