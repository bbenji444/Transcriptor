/**
 * Mide cuánto dura un audio en el navegador, antes de subirlo, para decir
 * cuánto va a costar (F3).
 *
 * Usa un `<audio>` que solo lee los datos del archivo (`preload =
 * metadata`), sin decodificarlo entero: un audio de 30 minutos decodificado
 * pesaría cientos de MB. El archivo no sale del equipo: se lee con una
 * dirección local (`URL.createObjectURL`) que se suelta al terminar.
 *
 * Algunos formatos (AMR, 3GP en Chrome, OGG sin duración en la cabecera) no
 * se pueden medir así: entonces se responde `null` y la pantalla dice que el
 * costo se calcula al subir (el servidor siempre mide de nuevo).
 *
 * Lo usa `hooks/uploadQueue.ts`. No hace: no revisa límites ni decide qué
 * se muestra.
 */

/**
 * Cuánto se espera a que el navegador lea la duración antes de rendirse
 * (un archivo que no entiende a veces nunca avisa nada).
 */
export const MEASURE_TIMEOUT_MS = 10_000;

/** Lo que se usa del `<audio>` (las pruebas pasan uno de mentira). */
export interface MeasurableMedia {
  preload: string;
  src: string;
  readonly duration: number;
  onloadedmetadata: ((event: Event) => unknown) | null;
  onerror: ((event: Event | string) => unknown) | null;
  removeAttribute: (name: string) => void;
}

/** Lo que se usa de `URL` (las pruebas pasan uno de mentira). */
export interface ObjectUrls {
  createObjectURL: (blob: Blob) => string;
  revokeObjectURL: (url: string) => void;
}

/**
 * Cuánto dura un archivo de audio.
 *
 * @param file El archivo elegido.
 * @param createMedia Cómo crear el reproductor (por defecto, un `<audio>`).
 * @param urls Cómo crear y soltar la dirección local.
 * @param timeoutMs Cuánto esperar.
 * @returns Los segundos, o `null` si el navegador no lo pudo medir.
 */
export function measureDuration(
  file: Blob,
  createMedia: () => MeasurableMedia = () => document.createElement('audio'),
  urls: ObjectUrls = URL,
  timeoutMs: number = MEASURE_TIMEOUT_MS,
): Promise<number | null> {
  return new Promise((resolve) => {
    const media = createMedia();
    const url = urls.createObjectURL(file);
    let timer: ReturnType<typeof setTimeout> | null = null;
    const finish = (seconds: number | null) => {
      if (timer !== null) clearTimeout(timer);
      timer = null;
      media.onloadedmetadata = null;
      media.onerror = null;
      // Suelta el archivo: sin esto el navegador lo guarda en memoria.
      media.removeAttribute('src');
      urls.revokeObjectURL(url);
      resolve(seconds);
    };
    media.preload = 'metadata';
    media.onloadedmetadata = () => {
      const seconds = media.duration;
      finish(Number.isFinite(seconds) && seconds > 0 ? seconds : null);
    };
    media.onerror = () => {
      finish(null);
    };
    timer = setTimeout(() => {
      finish(null);
    }, timeoutMs);
    media.src = url;
  });
}
