/**
 * Si el HUD del trayecto va plegado (una sola línea) o desplegado (Benji,
 * 04/12/2026: que el panel de abajo se pueda esconder para ver el mapa).
 *
 * La elección es una sola para todos los HUD (el del mapa y el de la «Vista
 * en globo») y dura lo que dura la pestaña: se guarda en `sessionStorage`.
 * Si el navegador no deja guardar (modo privado, almacenamiento bloqueado),
 * funciona igual, solo en memoria.
 *
 * Lo usa `components/Cases/TrajectoryHud.tsx` con `useSyncExternalStore`
 * (`subscribeHudCollapsed` y `isHudCollapsed`). No hace: no pinta nada.
 */

/** La llave en `sessionStorage`. */
export const HUD_COLLAPSED_KEY = 'trayecto-hud-plegado';
const STORED_TRUE = '1';

function read(): boolean {
  try {
    return window.sessionStorage.getItem(HUD_COLLAPSED_KEY) === STORED_TRUE;
  } catch {
    return false;
  }
}

let collapsed = read();
const listeners = new Set<() => void>();

/** Si el HUD va plegado ahora. */
export function isHudCollapsed(): boolean {
  return collapsed;
}

/**
 * Pliega o despliega todos los HUD y lo recuerda en la pestaña.
 *
 * @param value `true` para plegarlo (una línea).
 */
export function setHudCollapsed(value: boolean): void {
  if (value === collapsed) return;
  collapsed = value;
  try {
    if (value) window.sessionStorage.setItem(HUD_COLLAPSED_KEY, STORED_TRUE);
    else window.sessionStorage.removeItem(HUD_COLLAPSED_KEY);
  } catch {
    // Sin almacenamiento la elección vive en memoria: basta para esta vista.
  }
  for (const listener of listeners) listener();
}

/**
 * Avisa cuando cambia (para `useSyncExternalStore`).
 *
 * @returns Una función que deja de avisar.
 */
export function subscribeHudCollapsed(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Vuelve a leer lo guardado (para las pruebas). */
export function resetHudCollapsedForTests(): void {
  collapsed = read();
}
