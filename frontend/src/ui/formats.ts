/**
 * Qué formatos de audio se nombran en la zona para soltar (F8, rediseño):
 * los más comunes en llamadas y notas de voz; los demás solo se cuentan
 * («y otros 6 formatos»), para que quepan en una línea.
 *
 * Lo usa `DropZone`. No hace: no decide qué acepta el servidor (lo recibe)
 * ni arma la frase (`TRANSCRIBE_TEXTS.formatsLine`).
 */

/** Los que se nombran si el servidor los acepta, en este orden. */
const NAMED_FORMATS = ['mp3', 'wav', 'opus', 'm4a', 'amr'] as const;

/**
 * Parte los formatos en los que se nombran y cuántos más hay.
 *
 * Args:
 *   extensions: las extensiones que acepta el servidor, sin punto.
 *
 * Returns:
 *   Los que se nombran (`shown`) y cuántos quedan sin nombrar (`others`).
 */
export function namedFormats(extensions: readonly string[]): { shown: string[]; others: number } {
  const common = NAMED_FORMATS.filter((ext) => extensions.includes(ext));
  // Si el servidor no acepta ninguno de los comunes, se nombran los suyos.
  const shown = common.length > 0 ? common : extensions.slice(0, NAMED_FORMATS.length);
  return { shown, others: extensions.length - shown.length };
}
