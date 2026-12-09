/**
 * La tecla Enter en formularios y ventanas (Benji, 04/12/2026: «debes
 * priorizar mucho el botón Enter… si le doy Enter ya debería quedarse
 * listo… que Enter ya da por hecho que es aprobar»).
 *
 * Reglas comunes:
 * - Solo cuenta Enter sola: con Shift, Ctrl, Alt o Cmd, o a media
 *   composición de un acento (IME), la tecla sigue su camino.
 * - En un campo donde se escribe (texto, número, correo…), Enter acepta lo
 *   escrito y avanza (`AutomaticForm`) o manda el formulario (los demás,
 *   como siempre hace el navegador).
 * - En un botón, un enlace, una caja de varios renglones o una lista, Enter
 *   es de ese control: no se toma para otra cosa.
 *
 * Lo usan `AutomaticForm` y `Deliveries/Modal`. No hace: no decide qué se
 * acepta (lo dice quien la usa).
 */

/** Lo que importa de una tecla para saber si es Enter sola. */
interface KeyLike {
  key: string;
  shiftKey: boolean;
  ctrlKey: boolean;
  altKey: boolean;
  metaKey: boolean;
  isComposing?: boolean;
}

/** Los tipos de `<input>` donde se escribe (el vacío es «text»). */
const TYPING_INPUTS: ReadonlySet<string> = new Set([
  '',
  'text',
  'search',
  'tel',
  'email',
  'number',
  'url',
]);

/** Controles que ya hacen algo con Enter: la tecla es suya. */
const OWN_ENTER =
  'button, a[href], textarea, select, summary, [role="button"], [role="listbox"], [role="option"], [role="menuitem"], [role="tab"], [role="switch"], [role="checkbox"]';

/**
 * Si la tecla es Enter sola (sin Shift ni otras, fuera de una composición).
 *
 * @example
 *   isPlainEnter({ key: 'Enter', shiftKey: false, ctrlKey: false, altKey: false, metaKey: false }) // true
 */
export function isPlainEnter(event: KeyLike): boolean {
  return (
    event.key === 'Enter' &&
    !event.shiftKey &&
    !event.ctrlKey &&
    !event.altKey &&
    !event.metaKey &&
    event.isComposing !== true
  );
}

/** Si el elemento es un campo de una línea donde se escribe. */
export function isTypingField(target: EventTarget | null): target is HTMLInputElement {
  if (!(target instanceof HTMLInputElement)) return false;
  return TYPING_INPUTS.has((target.getAttribute('type') ?? '').toLowerCase());
}

/** Si Enter sobre este elemento ya es de un control (un botón, una lista…). */
export function ownsEnter(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false;
  if (target instanceof HTMLInputElement) return !isTypingField(target);
  return target.closest(OWN_ENTER) !== null;
}
