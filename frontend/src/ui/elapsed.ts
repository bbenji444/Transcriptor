/**
 * El tiempo de una consulta como cronómetro: minutos y segundos.
 *
 * Lo usan la lista de consultas en curso y la tarjeta del resultado.
 *
 * No hace: no cuenta el tiempo (eso es de quien lo muestra).
 */

const MS_PER_SECOND = 1000;
const SECONDS_PER_MINUTE = 60;
const MINUTES_PER_HOUR = 60;

function twoDigits(value: number): string {
  return String(value).padStart(2, '0');
}

/**
 * Milisegundos como cronómetro.
 *
 * @example formatElapsed(7_400) // '0:07'
 * @example formatElapsed(222_000) // '3:42'
 * @example formatElapsed(3_723_000) // '1:02:03'
 */
export function formatElapsed(ms: number): string {
  const total = Math.max(0, Math.floor(ms / MS_PER_SECOND));
  const seconds = total % SECONDS_PER_MINUTE;
  const minutes = Math.floor(total / SECONDS_PER_MINUTE) % MINUTES_PER_HOUR;
  const hours = Math.floor(total / (SECONDS_PER_MINUTE * MINUTES_PER_HOUR));
  return hours > 0
    ? `${String(hours)}:${twoDigits(minutes)}:${twoDigits(seconds)}`
    : `${String(minutes)}:${twoDigits(seconds)}`;
}
