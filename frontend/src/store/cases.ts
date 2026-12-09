/**
 * Qué carpeta de caso está abierta, qué número sigue el trayecto, cuáles se
 * ven en su mapa, de qué color se pinta cada número y de qué periodo se ven
 * sus consultas (F7).
 *
 * Vive fuera de la sección para que «Agregar a caso» (historial y ficha)
 * pueda llevar directo a la carpeta: deja aquí su id y cambia la pestaña a
 * `#/casos`. Solo en memoria: no se guarda en el navegador (especificación,
 * sección 8). Tampoco los colores elegidos: su clave lleva el número
 * (`laneColorKey`), y un número nunca queda en `localStorage`; se olvidan al
 * recargar la pestaña.
 *
 * Los números a la vista (`shown`) viven aquí y no en el reproductor porque
 * los cambian dos lugares: el ojo de cada número en «Números del caso» y los
 * chips de la «Vista en globo» (Benji, 04/12/2026: los chips de arriba del
 * mapa se quitaron para darle ese alto). Al abrir una carpeta arrancan con
 * lo que la persona dejó prendido (Benji, 05/12/2026, ADR-0008): lo guarda
 * el servidor, por persona y carpeta, nunca el navegador. `restore` lo pone
 * una sola vez por visita (`restoredId`) y `useSavedLanes` guarda cada
 * cambio; sin nada guardado, como antes, solo el principal.
 *
 * El periodo de cada carpeta (Benji, 04/12/2026: «Hoy · 7 días · 30 días ·
 * Todo» o «Del … al …», `ui/casePeriod.ts`) también vive aquí, solo en
 * memoria: lo leen el mapa, la lista de números y «Generar reporte». De
 * entrada, «Todo»; se recuerda mientras dure la pestaña, aunque se vuelva a
 * la lista.
 *
 * Lo usan `components/Cases/`. No hace: no pide datos a la API.
 */
import { create } from 'zustand';

import type { CaseView } from '../services/cases';
import { ALL_TIME, type CasePeriod } from '../ui/casePeriod';
import { restoreLanes } from '../ui/savedLanes';

/** La pestaña de «Casos» en la URL. */
export const CASES_HASH = '#/casos';

interface CasesState {
  /** La carpeta abierta (`null` = la lista de carpetas). */
  openId: number | null;
  /** El número cuyo trayecto se ve (`null` = ninguno). */
  watching: string | null;
  /**
   * Los números que se ven en el mapa del trayecto (vacía = solo el que se
   * sigue). Seguir a uno lo suma (`watch`).
   */
  shown: readonly string[];
  /**
   * La carpeta cuya vista guardada ya se puso en esta visita (`restore`);
   * `null` = aún no. Abrir otra carpeta o volver a la lista lo borra.
   */
  restoredId: number | null;
  /**
   * Si en esta visita se guardan los cambios: solo cuando se pudo leer lo
   * guardado (si no, se pisaría con lo de fábrica).
   */
  savesView: boolean;
  /** El color elegido de cada número, por carpeta (`laneColorKey`). */
  laneColors: Readonly<Record<string, string>>;
  /** El periodo elegido de cada carpeta (por su id); sin él, «Todo». */
  periods: Readonly<Record<number, CasePeriod>>;
  /**
   * A dónde se regresa al cerrar la carpeta (`null` = la lista de «Casos»).
   * Las de otras personas se abren desde «Accesos → Búsquedas → Carpetas» y
   * vuelven ahí.
   */
  returnTo: string | null;
  open: (id: number, watching?: string | null, returnTo?: string | null) => void;
  back: () => void;
  watch: (query: string | null) => void;
  setShown: (queries: readonly string[]) => void;
  /**
   * Pone una sola vez por visita lo que la persona dejó prendido
   * (`restoreLanes`): el que se pidió seguir al abrir, si hay, gana como
   * principal.
   *
   * @param id La carpeta (si ya no es la abierta, no hace nada).
   * @param saved Lo guardado, o `null` si no se pudo leer (arranca como
   *   siempre y no guarda en esta visita).
   * @param order Los números de la carpeta, en su orden.
   */
  restore: (id: number, saved: CaseView | null, order: readonly string[]) => void;
  setLaneColor: (key: string, color: string) => void;
  setPeriod: (caseId: number, period: CasePeriod) => void;
}

export const useCasesStore = create<CasesState>()((set) => ({
  openId: null,
  watching: null,
  shown: [],
  laneColors: {},
  periods: {},
  restoredId: null,
  savesView: false,
  returnTo: null,
  open: (id, watching = null, returnTo = null) => {
    set({
      openId: id,
      returnTo,
      watching,
      shown: watching === null ? [] : [watching],
      restoredId: null,
      savesView: false,
    });
  },
  back: () => {
    set({
      openId: null,
      watching: null,
      shown: [],
      restoredId: null,
      savesView: false,
      returnTo: null,
    });
  },
  // Otro principal se suma a los que se ven; los demás se quedan.
  watch: (query) => {
    set((state) => ({
      watching: query,
      shown: query === null || state.shown.includes(query) ? state.shown : [...state.shown, query],
    }));
  },
  setShown: (queries) => {
    set({ shown: queries });
  },
  restore: (id, saved, order) => {
    set((state) => {
      if (state.openId !== id || state.restoredId === id) return {};
      const start = restoreLanes(order, saved, state.watching);
      return { ...start, restoredId: id, savesView: saved !== null };
    });
  },
  setLaneColor: (key, color) => {
    set((state) => ({ laneColors: { ...state.laneColors, [key]: color } }));
  },
  setPeriod: (caseId, period) => {
    set((state) => ({ periods: { ...state.periods, [caseId]: period } }));
  },
}));

/** El periodo de una carpeta (de entrada, «Todo»). */
export function useCasePeriod(caseId: number): CasePeriod {
  return useCasesStore((state) => state.periods[caseId] ?? ALL_TIME);
}

/** Abre una carpeta desde otra sección (historial, ficha) y cambia a «Casos». */
export function goToCase(id: number, watching: string | null = null): void {
  useCasesStore.getState().open(id, watching);
  window.location.hash = CASES_HASH;
}
