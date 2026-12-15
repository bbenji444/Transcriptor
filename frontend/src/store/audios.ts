/**
 * Los filtros de «Audios» (F3): el estado, la carpeta, «Solo míos» y lo
 * escrito en el buscador; F4: el nivel de interés («Todos / Interés alto /
 * Sin hallazgos»). Viven aquí y no en la pantalla para que abrir un
 * audio y regresar a la lista no los borre.
 *
 * Solo en la memoria de la pestaña; no van en la dirección (URL): lo
 * buscado es parte de un nombre de audio, y eso no se deja en la barra ni en
 * el historial del navegador.
 *
 * F7: `clear` los quita todos de una vez («Quitar filtros» cuando no queda
 * ningún audio con ellos).
 *
 * No hace: no pide la lista (`hooks/useAudios.ts`).
 */
import { create } from 'zustand';

import type { InterestLabel, StatusFilter } from '../services/audios';

/** El estado elegido; `all` = todos. */
export type StatusChoice = StatusFilter | 'all';

/** El nivel de interés elegido; `all` = todos. */
export type InterestChoice = Extract<InterestLabel, 'high' | 'none'> | 'all';

export interface AudioFiltersState {
  status: StatusChoice;
  /** La carpeta elegida; `null` = todas. */
  caseId: number | null;
  mine: boolean;
  /** Lo escrito en el buscador, tal cual (se espera a que deje de cambiar para buscar). */
  q: string;
  interest: InterestChoice;
  setStatus: (status: StatusChoice) => void;
  setCaseId: (caseId: number | null) => void;
  setMine: (mine: boolean) => void;
  setQ: (q: string) => void;
  setInterest: (interest: InterestChoice) => void;
  /** Vuelve a como se abre la pantalla: todos los audios, sin buscar nada. */
  clear: () => void;
}

/** Los filtros con que se abre la pantalla. */
const NO_FILTERS = {
  status: 'all',
  caseId: null,
  mine: false,
  q: '',
  interest: 'all',
} as const satisfies Partial<AudioFiltersState>;

export const useAudioFiltersStore = create<AudioFiltersState>()((set) => ({
  ...NO_FILTERS,
  clear: () => {
    set(NO_FILTERS);
  },
  setStatus: (status) => {
    set({ status });
  },
  setCaseId: (caseId) => {
    set({ caseId });
  },
  setMine: (mine) => {
    set({ mine });
  },
  setQ: (q) => {
    set({ q });
  },
  setInterest: (interest) => {
    set({ interest });
  },
}));
