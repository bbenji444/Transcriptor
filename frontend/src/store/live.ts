/**
 * Lo que la pantalla sabe de los avisos en vivo (ADR-0007) y no es dato del
 * servidor.
 *
 * - `teamNews`: búsquedas nuevas del equipo desde la última vez que se pidió
 *   «Búsquedas» en «Accesos». Esa lista **no** se vuelve a pedir sola: cada
 *   vez que se pide queda una revisión en la bitácora de auditoría (quién vio
 *   qué), así que se avisa «Hay búsquedas nuevas» y la persona decide.
 *
 * Vive solo en memoria de la pestaña.
 *
 * No hace: no pide nada a la API ni abre la conexión de avisos
 * (`hooks/liveUpdates.ts`).
 */
import { create } from 'zustand';

export interface LiveState {
  /** Búsquedas del equipo que llegaron sin que se volviera a pedir la lista. */
  teamNews: number;
  /** Llegó una búsqueda nueva de alguien del equipo. */
  teamChanged: () => void;
  /** La lista del equipo se volvió a pedir: ya no hay nada nuevo. */
  teamSeen: () => void;
}

export const useLiveStore = create<LiveState>()((set) => ({
  teamNews: 0,
  teamChanged: () => {
    set((state) => ({ teamNews: state.teamNews + 1 }));
  },
  teamSeen: () => {
    set({ teamNews: 0 });
  },
}));
