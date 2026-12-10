/**
 * Lo que «Transcribir» recuerda aunque se cambie de sección (F3):
 *
 * - `staged`: los archivos elegidos que todavía no se suben, con su
 *   duración medida en el navegador (para el costo) o el motivo por el que
 *   no se pueden subir;
 * - `caseId`: la carpeta elegida para subirlos;
 * - `uploads`: los que se están subiendo (o esperan turno, o no se
 *   pudieron subir), con su avance;
 * - `uploadedIds`: los audios que subió esta pestaña, para abrir su
 *   resultado en cuanto terminen (`shownIds`: los que ya se abrieron);
 * - `selectedId`: el resultado abierto en «Transcribir».
 *
 * Vive solo en la memoria de la pestaña: al recargar, lo que se estaba
 * subiendo se pierde (lo ya subido sigue en el servidor y en «Audios»).
 *
 * No hace: no sube nada ni mide duraciones (`hooks/uploadQueue.ts`).
 */
import { create } from 'zustand';

/** Un archivo elegido, todavía sin subir. */
export interface StagedAudio {
  key: number;
  file: File;
  /** Por qué no se puede subir, o `null` si se puede. */
  error: string | null;
  /** Segundos medidos; `undefined` mientras se mide; `null` si no se pudo. */
  durationSeconds: number | null | undefined;
}

/** En qué va una subida. */
export type UploadState = 'waiting' | 'uploading' | 'failed';

/** Un archivo que se sube (o espera turno, o no se pudo subir). */
export interface UploadItem {
  key: number;
  file: File;
  caseId: number | null;
  state: UploadState;
  /** De 0 a 1. */
  progress: number;
  /** Por qué no se subió (el mensaje del servidor), si falló. */
  error: string | null;
}

export interface UploadsState {
  staged: StagedAudio[];
  caseId: number | null;
  uploads: UploadItem[];
  uploadedIds: number[];
  shownIds: number[];
  selectedId: number | null;
  /** Agrega archivos elegidos. */
  stage: (items: readonly StagedAudio[]) => void;
  /** Anota la duración o el motivo de uno elegido. */
  updateStaged: (
    key: number,
    patch: Partial<Pick<StagedAudio, 'error' | 'durationSeconds'>>,
  ) => void;
  /** Quita uno elegido. */
  unstage: (key: number) => void;
  /** Quita todos los elegidos. */
  clearStaged: () => void;
  setCaseId: (caseId: number | null) => void;
  /** Pone archivos en la fila de subida. */
  addUploads: (items: readonly UploadItem[]) => void;
  /** Cambia el estado, el avance o el motivo de una subida. */
  patchUpload: (
    key: number,
    patch: Partial<Pick<UploadItem, 'state' | 'progress' | 'error'>>,
  ) => void;
  removeUpload: (key: number) => void;
  /** Una subida terminó: sale de la fila y su audio se recuerda. */
  noteUploaded: (key: number, audioId: number) => void;
  /** Abre (o cierra, con `null`) un resultado en «Transcribir». */
  select: (audioId: number | null) => void;
  /** Anota que un resultado ya se abrió solo al terminar. */
  markShown: (audioId: number) => void;
}

/** Crea un almacén vacío (las pruebas usan uno propio). */
export function createUploadsStore() {
  return create<UploadsState>()((set) => ({
    staged: [],
    caseId: null,
    uploads: [],
    uploadedIds: [],
    shownIds: [],
    selectedId: null,
    stage: (items) => {
      set((state) => ({ staged: [...state.staged, ...items] }));
    },
    updateStaged: (key, patch) => {
      set((state) => ({
        staged: state.staged.map((item) => (item.key === key ? { ...item, ...patch } : item)),
      }));
    },
    unstage: (key) => {
      set((state) => ({ staged: state.staged.filter((item) => item.key !== key) }));
    },
    clearStaged: () => {
      set({ staged: [] });
    },
    setCaseId: (caseId) => {
      set({ caseId });
    },
    addUploads: (items) => {
      set((state) => ({ uploads: [...state.uploads, ...items] }));
    },
    patchUpload: (key, patch) => {
      set((state) => ({
        uploads: state.uploads.map((item) => (item.key === key ? { ...item, ...patch } : item)),
      }));
    },
    removeUpload: (key) => {
      set((state) => ({ uploads: state.uploads.filter((item) => item.key !== key) }));
    },
    noteUploaded: (key, audioId) => {
      set((state) => ({
        uploads: state.uploads.filter((item) => item.key !== key),
        uploadedIds: [...state.uploadedIds, audioId],
      }));
    },
    select: (audioId) => {
      set({ selectedId: audioId });
    },
    markShown: (audioId) => {
      set((state) =>
        state.shownIds.includes(audioId) ? state : { shownIds: [...state.shownIds, audioId] },
      );
    },
  }));
}

export type UploadsStore = ReturnType<typeof createUploadsStore>;

export const useUploadsStore = createUploadsStore();

let lastKey = 0;

/** Una llave nueva para un archivo elegido (no se usa `crypto.randomUUID`: fuera de HTTPS no existe). */
export function nextUploadKey(): number {
  lastKey += 1;
  return lastKey;
}
