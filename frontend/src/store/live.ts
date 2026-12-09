/**
 * Lo que la pantalla sabe de los avisos en vivo y no es dato del servidor.
 *
 * - `stages`: la última etapa que llegó de cada audio (en cola,
 *   transcribiendo, analizando, listo o falló). La cola «En proceso» la
 *   muestra al momento, sin esperar a que la lista se vuelva a pedir.
 *
 * Vive solo en memoria de la pestaña; al cambiar de persona se vacía
 * (`hooks/useAuth.ts`).
 *
 * No hace: no pide nada a la API ni abre la conexión de avisos
 * (`hooks/liveUpdates.ts`).
 */
import { create } from 'zustand';

import type { AudioStage } from '../services/events';

export interface LiveState {
  /** La última etapa avisada de cada audio, por su id. */
  stages: Readonly<Record<number, AudioStage>>;
  /** Llegó la etapa de un audio. */
  noteStage: (audioId: number, stage: AudioStage) => void;
}

export const useLiveStore = create<LiveState>()((set) => ({
  stages: {},
  noteStage: (audioId, stage) => {
    set((state) => ({ stages: { ...state.stages, [audioId]: stage } }));
  },
}));
