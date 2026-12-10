/**
 * Elegir y subir audios (F3), fuera de React para que nada se corte al
 * cambiar de sección:
 *
 * - `stageAudios`: revisa cada archivo elegido contra `audios/limits`
 *   (extensión y tamaño), lo deja en «Por subir» y mide su duración en el
 *   navegador (para el costo y el tope de minutos);
 * - `createUploadQueue`: sube los archivos **de uno en uno** (así el avance
 *   de cada uno se entiende y no se satura la red de la oficina), anota el
 *   avance y, al terminar cada uno, avisa para volver a pedir la cola.
 *
 * Lo que recuerda vive en `store/uploads.ts`. Lo usa «Transcribir»
 * (`hooks/useAudios.ts` lo conecta con TanStack Query).
 *
 * No hace: no cobra ni revisa el saldo (eso es del servidor) ni escribe el
 * nombre de un archivo en la consola.
 */
import { ApiError } from '../services/http';
import { type Audio, type AudioLimits, uploadAudio } from '../services/audios';
import { measureDuration } from '../ui/audioDuration';
import { checkAudioFile, checkDuration } from '../ui/audios';
import { nextUploadKey, type UploadsStore, useUploadsStore } from '../store/uploads';

/** Cómo se sube un archivo (las pruebas pasan uno de mentira). */
export type SendAudio = (
  file: File,
  caseId: number | null,
  onProgress: (fraction: number) => void,
  signal: AbortSignal,
) => Promise<Audio>;

/** Cómo se mide un archivo (las pruebas pasan uno de mentira). */
export type MeasureAudio = (file: File) => Promise<number | null>;

/** Por cientos: el avance se anota solo cuando cambia el número entero. */
const PERCENT = 100;

/**
 * Deja archivos en «Por subir»: los que no se pueden subir, con su motivo;
 * los demás, midiendo su duración.
 *
 * @param files Los archivos que se soltaron o eligieron.
 * @param limits Lo que acepta el servidor.
 * @param store El almacén (por defecto, el de la pestaña).
 * @param measure Cómo medir la duración.
 */
export function stageAudios(
  files: readonly File[],
  limits: AudioLimits,
  store: UploadsStore = useUploadsStore,
  measure: MeasureAudio = measureDuration,
): Promise<void> {
  const items = files.map((file) => {
    const error = checkAudioFile(file, limits);
    return { key: nextUploadKey(), file, error, durationSeconds: error ? null : undefined };
  });
  store.getState().stage(items);
  return Promise.all(
    items
      .filter((item) => item.error === null)
      .map(async (item) => {
        const seconds = await measure(item.file);
        store.getState().updateStaged(item.key, {
          durationSeconds: seconds,
          error: seconds === null ? null : checkDuration(seconds, limits),
        });
      }),
  ).then(() => undefined);
}

function reasonOf(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  return error instanceof Error ? error.message : String(error);
}

function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError';
}

/** La fila de subida de una pestaña. */
export interface UploadQueue {
  /**
   * Pone archivos en la fila y la arranca si estaba parada.
   *
   * @param files Los archivos (ya revisados).
   * @param caseId La carpeta donde van, o `null`.
   * @param onUploaded Qué hacer cuando uno termina de subir (volver a pedir la cola).
   * @returns Cuando la fila se vacía.
   */
  enqueue: (
    files: readonly File[],
    caseId: number | null,
    onUploaded: (audio: Audio) => void,
  ) => Promise<void>;
  /** Cancela una subida (o la quita de la fila si espera turno o falló). */
  cancel: (key: number) => void;
}

/**
 * Crea una fila de subida.
 *
 * @param send Cómo subir un archivo.
 * @param store Dónde anotar el avance.
 */
export function createUploadQueue(
  send: SendAudio,
  store: UploadsStore = useUploadsStore,
): UploadQueue {
  const controllers = new Map<number, AbortController>();
  let running: Promise<void> | null = null;
  let notify: (audio: Audio) => void = () => undefined;

  async function uploadOne(key: number, file: File, caseId: number | null): Promise<void> {
    const controller = new AbortController();
    controllers.set(key, controller);
    const actions = store.getState();
    actions.patchUpload(key, { state: 'uploading', progress: 0 });
    let shown = 0;
    try {
      const audio = await send(
        file,
        caseId,
        (fraction) => {
          const percent = Math.floor(fraction * PERCENT);
          if (percent === shown) return;
          shown = percent;
          store.getState().patchUpload(key, { progress: percent / PERCENT });
        },
        controller.signal,
      );
      store.getState().noteUploaded(key, audio.id);
      notify(audio);
    } catch (error) {
      if (isAbort(error)) store.getState().removeUpload(key);
      else store.getState().patchUpload(key, { state: 'failed', error: reasonOf(error) });
    } finally {
      controllers.delete(key);
    }
  }

  async function pump(): Promise<void> {
    for (;;) {
      const next = store.getState().uploads.find((item) => item.state === 'waiting');
      if (!next) return;
      await uploadOne(next.key, next.file, next.caseId);
    }
  }

  function start(): Promise<void> {
    running ??= pump().finally(() => {
      running = null;
      // Por si llegaron archivos justo cuando la fila se vaciaba.
      if (store.getState().uploads.some((item) => item.state === 'waiting')) void start();
    });
    return running;
  }

  return {
    enqueue: (files, caseId, onUploaded) => {
      notify = onUploaded;
      store.getState().addUploads(
        files.map((file) => ({
          key: nextUploadKey(),
          file,
          caseId,
          state: 'waiting',
          progress: 0,
          error: null,
        })),
      );
      return start();
    },
    cancel: (key) => {
      const controller = controllers.get(key);
      if (controller) controller.abort();
      else store.getState().removeUpload(key);
    },
  };
}

/** La fila de subida de la pestaña. */
export const uploadQueue = createUploadQueue(uploadAudio);
