/**
 * Qué se ve en «Accesos»: la pestaña de arriba y, en «Búsquedas», si las
 * consultas o las carpetas del equipo.
 *
 * Vive fuera de la sección para que, al abrir la carpeta de otra persona
 * desde «Búsquedas → Carpetas» y volver, se regrese al mismo lugar y no a
 * «Personas» (Benji, 08/12/2026: las carpetas de los demás se ven desde
 * «Búsquedas», no desde «Casos»). Solo en memoria: no se guarda en el
 * navegador.
 *
 * Lo usan `components/Access/`. No hace: no pide datos a la API.
 */
import { create } from 'zustand';

/** La pestaña de «Accesos» en la URL. */
export const ACCESS_HASH = '#/accesos';

export type AccessView = 'personas' | 'creditos' | 'bitacora' | 'busquedas';
/** En «Búsquedas»: las consultas del equipo o sus carpetas. */
export type TeamView = 'consultas' | 'carpetas';

interface AccessState {
  view: AccessView;
  teamView: TeamView;
  setView: (view: AccessView) => void;
  setTeamView: (view: TeamView) => void;
}

export const useAccessStore = create<AccessState>()((set) => ({
  view: 'personas',
  teamView: 'consultas',
  setView: (view) => {
    set({ view });
  },
  setTeamView: (teamView) => {
    set({ teamView });
  },
}));
