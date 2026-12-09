/**
 * Las llaves de la caché de TanStack Query que actualizan los avisos en vivo
 * (`hooks/liveUpdates.ts`).
 *
 * Viven aparte para que los avisos no dependan de cada pantalla: cada hook
 * de datos (los audios y las carpetas en la F3, el diccionario en la F4)
 * arma sus llaves empezando con estas.
 */

/** Los audios: la cola «En proceso», el historial y cada audio abierto. */
export const AUDIOS_KEY = 'audios';
/** Las carpetas de casos. */
export const CASES_KEY = 'cases';
/** El diccionario: temas y claves. */
export const DICTIONARY_KEY = 'dictionary';
