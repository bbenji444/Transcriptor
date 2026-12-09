/**
 * Cálculos del selector de hora de la consola (`HudTimePicker`, F7).
 *
 * Funciones puras (sin DOM) para armar las columnas de horas y minutos, leer
 * y escribir `HH:MM` y decidir hacia dónde abre el selector. Así se prueban
 * sin navegador.
 *
 * Lo usa `components/ui/HudTimePicker.tsx`. No hace: no dibuja nada ni guarda
 * el valor.
 */

/** Horas del día: de 00 a 23, como el reloj de 24 h de la Ciudad de México. */
export const HOURS_PER_DAY = 24;
/** Minutos de una hora. */
export const MINUTES_PER_HOUR = 60;
/**
 * De cuántos en cuántos minutos se ofrece la columna de minutos: de uno en
 * uno, todos los minutos del reloj (Benji, 02/12/2026: «me aparece cada 5
 * min cuando deberían aparecerme todos los minutos normales»). Era 5.
 */
export const DEFAULT_MINUTE_STEP = 1;
/**
 * La hora que se propone al abrir sin valor: el mediodía (Benji, 04/12/2026;
 * antes, las 09:00), para no empezar en la medianoche. Solo se propone en la
 * rueda: el formulario no guarda ninguna hora hasta que se elige o se acepta.
 */
export const DEFAULT_TIME = '12:00';

/**
 * Medidas del selector abierto, en píxeles (para decidir hacia dónde abre).
 * El alto se midió en el navegador (01/12/2026: 239 px con cinco renglones
 * por columna, `desplegables.css`).
 */
export const PICKER_WIDTH = 200;
export const PICKER_HEIGHT = 240;
/** Aire entre el campo y el selector, como el de `HudSelect` (`ui/select.ts`). */
const GAP = 6;
/** Distancia mínima a la orilla de la ventana, como la del calendario. */
const VIEWPORT_MARGIN = 12;

/** Una hora ya separada en sus dos partes. */
export interface TimeParts {
  hour: number;
  minute: number;
}

const TIME_PATTERN = /^([01]\d|2[0-3]):([0-5]\d)$/;

/** Dos cifras, con cero a la izquierda («7» → «07»). */
export function twoDigits(value: number): string {
  return String(value).padStart(2, '0');
}

/**
 * Lee una hora `HH:MM` de 24 h.
 *
 * @param value Lo que trae el campo; puede venir vacío.
 * @returns Sus partes, o `null` si no es una hora válida.
 * @example parseTime('07:30') // { hour: 7, minute: 30 }
 */
export function parseTime(value: string | undefined): TimeParts | null {
  const match = TIME_PATTERN.exec(value ?? '');
  if (!match) return null;
  return { hour: Number(match[1]), minute: Number(match[2]) };
}

/** Escribe una hora como `HH:MM`. */
export function formatTime({ hour, minute }: TimeParts): string {
  return `${twoDigits(hour)}:${twoDigits(minute)}`;
}

/** Las 24 horas del día, de 0 a 23. */
export function hourOptions(): number[] {
  return Array.from({ length: HOURS_PER_DAY }, (_, index) => index);
}

/**
 * Los minutos que ofrece la columna: de `step` en `step`, más el que ya
 * traiga el valor si no cae en el paso (una búsqueda guardada a las 08:07
 * sigue mostrando su minuto).
 *
 * @param step De cuántos en cuántos (1 a 30).
 * @param keep Un minuto que tiene que estar en la lista.
 */
export function minuteOptions(step: number = DEFAULT_MINUTE_STEP, keep?: number): number[] {
  const safeStep = Math.min(Math.max(Math.round(step), 1), MINUTES_PER_HOUR / 2);
  const minutes: number[] = [];
  for (let minute = 0; minute < MINUTES_PER_HOUR; minute += safeStep) minutes.push(minute);
  if (keep !== undefined && !minutes.includes(keep)) {
    minutes.push(keep);
    minutes.sort((a, b) => a - b);
  }
  return minutes;
}

/**
 * Mueve la opción activa de una columna sin salirse de ella (no da la vuelta:
 * de 23 no se pasa a 00, como en el menú desplegable).
 */
export function clampIndex(current: number, delta: number, count: number): number {
  if (count <= 0) return -1;
  return Math.min(Math.max(current + delta, 0), count - 1);
}

/** Dónde se dibuja el selector abierto. */
export interface PickerPlacement {
  left: number;
  top?: number;
  bottom?: number;
  /** Abre hacia arriba del campo (abajo no cabía). */
  above: boolean;
}

/**
 * Coloca el selector junto al campo: debajo si cabe; si no, arriba, del lado
 * con más espacio. Nunca se sale de la ventana por los lados.
 *
 * @param anchor Rectángulo del campo en la ventana.
 * @param viewport Tamaño de la ventana.
 * @param size Ancho y alto del selector abierto.
 */
export function pickerPlacement(
  anchor: Pick<DOMRect, 'top' | 'bottom' | 'left'>,
  viewport: { width: number; height: number },
  size: { width: number; height: number } = { width: PICKER_WIDTH, height: PICKER_HEIGHT },
): PickerPlacement {
  const below = viewport.height - anchor.bottom - GAP - VIEWPORT_MARGIN;
  const room = anchor.top - GAP - VIEWPORT_MARGIN;
  const above = below < size.height && room > below;
  const maxLeft = Math.max(VIEWPORT_MARGIN, viewport.width - size.width - VIEWPORT_MARGIN);
  const left = Math.min(Math.max(anchor.left, VIEWPORT_MARGIN), maxLeft);
  return above
    ? { left, above, bottom: viewport.height - anchor.top + GAP }
    : { left, above, top: anchor.bottom + GAP };
}
