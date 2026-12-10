/**
 * La dirección de cada pantalla, en el `#` de la URL (para recargar o
 * compartir sin perderla): `#/transcribir`, `#/audios`, `#/audios/12` (un
 * audio), `#/casos` y `#/casos/3` (una carpeta).
 *
 * Solo lleva la sección y un id: nunca el nombre de un audio ni su texto.
 *
 * Lo usa `App.tsx` (qué pantalla dibujar) y las pantallas (a dónde lleva un
 * enlace). No hace: no cambia de pantalla por su cuenta (salvo `goTo`, que
 * solo cambia el `#`; App escucha el cambio).
 */
import type { Section } from '../services/auth';

/** Una pantalla: la sección y, en «Audios» y «Casos», el id que se abre. */
export interface Route {
  section: Section;
  /** El audio o la carpeta abierta; `null` = la lista. */
  id: number | null;
}

/** La sección a la que se llega sin `#` o con uno que el rol no tiene. */
export const HOME: Section = 'transcribir';

// Las secciones que abren un elemento por su id.
const WITH_ID: readonly Section[] = ['audios', 'casos'];
const ROUTE = /^#\/([a-z]+)(?:\/([0-9]+))?\/?$/;

/**
 * Lee la pantalla del `#`.
 *
 * @param hash `window.location.hash` («#/audios/12»).
 * @param allowed Las secciones que el rol tiene (`/auth/me`).
 * @returns La sección (o `HOME` si no se tiene) y el id, si lo lleva.
 */
export function parseRoute(hash: string, allowed: readonly Section[]): Route {
  const match = ROUTE.exec(hash);
  const wanted = match?.[1] ?? '';
  if (!(allowed as readonly string[]).includes(wanted)) return { section: HOME, id: null };
  const section = wanted as Section;
  const id = Number(match?.[2]);
  const valid = WITH_ID.includes(section) && Number.isSafeInteger(id) && id >= 1;
  return { section, id: valid ? id : null };
}

/** El enlace a un audio. */
export function audioHref(id: number): string {
  return `#/audios/${String(id)}`;
}

/** El enlace a una carpeta. */
export function caseHref(id: number): string {
  return `#/casos/${String(id)}`;
}

/** El enlace a una sección. */
export function sectionHref(section: Section): string {
  return `#/${section}`;
}

/** Lleva a otra pantalla (solo cambia el `#`). */
export function goTo(href: string): void {
  window.location.hash = href;
}
