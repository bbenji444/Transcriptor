/**
 * Fechas de la pantalla, siempre en hora de la Ciudad de México (CLAUDE.md
 * §6.3), aunque el navegador esté en otra zona.
 *
 * `formatMexicoCity` es la misma del monitor de noticias, que la tenía en
 * `components/Explore/format.ts` junto con los textos de Explorar (que este
 * módulo no copió). La usan «Accesos», sus llaves y su bitácora.
 */
const MEXICO_CITY = 'America/Mexico_City';
const DATE_TIME = new Intl.DateTimeFormat('es-MX', {
  timeZone: MEXICO_CITY,
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});

/**
 * Fecha y hora en la Ciudad de México.
 *
 * @example formatMexicoCity('2026-10-17T15:00:48Z') // '17/10/2026, 09:00'
 */
export function formatMexicoCity(iso: string): string {
  return DATE_TIME.format(new Date(iso));
}
