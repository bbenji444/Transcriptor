/**
 * Qué se ve en «Accesos»: la pestaña de arriba.
 *
 * Vive fuera de la sección para que, al ir a otra sección y volver, se
 * regrese al mismo lugar y no a «Personas». Solo en memoria: no se guarda en
 * el navegador. Viene del localizador, sin «Búsquedas» (aquí no hay
 * consultas del equipo).
 *
 * Lo usan `components/Access/`. No hace: no pide datos a la API.
 */
import { create } from 'zustand';

/** La pestaña de «Accesos» en la URL. */
export const ACCESS_HASH = '#/accesos';

export type AccessView = 'personas' | 'creditos' | 'bitacora';

interface AccessState {
  view: AccessView;
  setView: (view: AccessView) => void;
}

export const useAccessStore = create<AccessState>()((set) => ({
  view: 'personas',
  setView: (view) => {
    set({ view });
  },
}));
