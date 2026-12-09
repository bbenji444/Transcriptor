/**
 * La sesión de consultas: lo que está en curso y lo que ya respondió.
 *
 * - `pending`: los turnos que se están esperando (pueden ser muchos a la vez:
 *   una consulta tarda hasta unos 4 minutos) y los que terminaron sin datos
 *   («Fuera de alcance» o un error), hasta que la persona quita el aviso.
 * - `history`: las que trajeron datos en la pestaña o se abrieron del
 *   historial, de la más nueva a la más vieja. Las que se ven llevan su
 *   número de orden (`seq`: 1, 2, 3…, de la más vieja a la más nueva), el
 *   de su punto en el globo; cambia al cambiar lo que se ve. Hasta
 *   `HISTORY_LIMIT`, sin soltar las que se ven.
 * - `batch`: los resultados de la tanda en curso. Una tanda empieza cuando no
 *   había nada en curso y termina cuando ya no queda nada: entonces el globo
 *   vuela al resultado o encuadra todos (`useLookups`).
 * - `selectedIds`: los que se ven, con su ficha en el panel y su zona en el
 *   globo (Benji, 29/11/2026: «solamente… de la búsqueda que esté
 *   seleccionada», y varios a la vez con las casillas del historial). Una
 *   tanda nueva empieza sin ninguno y se van sumando los que llegan, hasta que
 *   la persona elige en el historial (`following`).
 * - `openId`: el que tiene abierta la ventana de su ficha (F7). Elegir uno en
 *   el historial o marcar su casilla la abre; «Seleccionar todos» y una
 *   tanda nueva la cierran (varios a la vez van en la lista, no en ventanas).
 *
 * Vive **solo en memoria** de la pestaña (CLAUDE.md §8): no se guarda en
 * `localStorage` ni en cookies, y se vacía al cambiar de persona (ver
 * `useAuth`) o al recargar.
 *
 * No hace: no pide datos a la API ni mueve el globo.
 */
import { create } from 'zustand';

import type { LookupResult, LookupSource } from '../services/lookups';

/** Cuántas consultas se recuerdan; las más viejas se van (salvo las que se ven). */
export const HISTORY_LIMIT = 50;

/** Cómo terminó una consulta que no trajo datos. */
export interface PendingOutcome {
  kind: 'not_found' | 'error';
  message: string;
  elapsedMs: number;
}

/** Un turno en curso, o uno que terminó sin datos. */
export interface PendingLookup {
  jobId: string;
  /** La compañía pedida; `null` = automático. */
  source: LookupSource | null;
  query: string;
  /** Cuándo empezó (`Date.now()`), para el cronómetro. */
  startedAt: number;
  /** `null` mientras se espera. */
  outcome: PendingOutcome | null;
}

export interface SessionState {
  pending: PendingLookup[];
  /** De la más nueva a la más vieja. */
  history: LookupResult[];
  /** Los que se ven (fichas y zonas en el globo), en el orden en que se eligieron. */
  selectedIds: number[];
  /** El principal de los que se ven: al que va la cámara. `null` = ninguno. */
  selectedId: number | null;
  /** La ficha que abre «Más datos» sola: la que se eligió en el historial. */
  expandedId: number | null;
  /**
   * El de la ventana de la ficha (`LookupPopup`, F7): una sola a la vez,
   * siempre de los que se ven. `null` = cerrada; los demás quedan en la
   * lista de «a la vista» (Benji, 01/12/2026: «que no se vea todo
   * amontonado»).
   */
  openId: number | null;
  /**
   * Si lo que llega en la tanda se suma solo a lo que se ve. Deja de hacerlo
   * cuando la persona elige en el historial, hasta la tanda siguiente.
   */
  following: boolean;
  /** El resultado bajo el ratón en la tabla (se resalta en el globo). */
  hoveredId: number | null;
  /** `lookupId` de los resultados de la tanda en curso. */
  batch: number[];
  /**
   * Cuántos resultados con datos llegaron en la pestaña, más los de las
   * búsquedas automáticas propias que avisó el servidor (ADR-0007). No
   * cuenta los que se abren del historial.
   */
  arrived: number;
  /**
   * Cuántos de `arrived` ya se vieron con el historial abierto. El globito
   * del historial muestra la diferencia (`unseenArrivals`): lo nuevo sin
   * ver (Benji, 03/12/2026: el «1» se quedaba con el historial abierto).
   */
  seenArrived: number;
  /**
   * Cambia cada vez que se vacía la sesión: lo que se pidió antes (otra
   * persona) ya no se anota al llegar.
   */
  epoch: number;
  /** Anota un turno que empieza (si no había nada en curso, abre una tanda). */
  start: (jobId: string, source: LookupSource | null, query: string, startedAt: number) => void;
  /** Quita un turno (respondió con datos o se canceló). */
  finish: (jobId: string) => void;
  /** Deja el aviso de un turno que terminó sin datos. */
  fail: (jobId: string, outcome: PendingOutcome) => void;
  /** Quita un aviso. */
  dismiss: (jobId: string) => void;
  /** Quita todos los avisos. */
  dismissAll: () => void;
  /** Si el turno sigue en curso (no se vació la sesión mientras tanto). */
  isPending: (jobId: string) => boolean;
  /** Da por visto todo lo que ha llegado (el globito del historial se borra). */
  markArrivedSeen: () => void;
  /**
   * Llegó el resultado de una búsqueda automática propia (aviso en vivo,
   * ADR-0007): sube el globito del historial. No pasa por la tanda ni por el
   * globo: la cámara no se mueve sola por algo que la persona no pidió.
   */
  noteAutomaticArrival: () => void;
  /**
   * El resultado de una automática propia sale en el panel de «Localizar» y
   * en el globo junto a lo que ya se ve (Benji, 04/12/2026: «me gustaría que
   * apareciera aquí reflejada en la parte de localizar»). No abre su ficha
   * ni cambia el principal si ya hay uno: la cámara no se mueve sola.
   */
  showAutomatic: (result: LookupResult) => void;
  /** Agrega un resultado (con su `seq`) a la tanda y al historial. */
  add: (result: LookupResult) => LookupResult;
  /**
   * Trae a la sesión una consulta guardada en el servidor (el historial)
   * para verla en la ficha y en el globo, sin volver a consultar. No entra a
   * la tanda (no mueve la cámara por su cuenta). Si ya estaba, devuelve la
   * que hay, con su número de orden.
   */
  recall: (result: LookupResult) => LookupResult;
  /**
   * Como `recall`, varias a la vez («Seleccionar todos»): las nuevas
   * reciben su número de orden en el orden dado y ninguna de ellas se suelta
   * por el tope, aunque pasen de `HISTORY_LIMIT`.
   */
  recallMany: (results: readonly LookupResult[]) => LookupResult[];
  /** Cierra la tanda: devuelve sus resultados y la vacía. */
  closeBatch: () => number[];
  /**
   * Una tanda nueva: no se ve ninguno de antes y lo que llegue se va sumando
   * (Benji, 29/11/2026: al buscar «se queda la ficha técnica de la búsqueda
   * anterior»).
   */
  startBatch: () => void;
  /** La persona eligió uno en el historial: se ve solo ese, con «Más datos». */
  select: (lookupId: number) => void;
  /** La casilla del historial: lo suma a lo que se ve, o lo quita. */
  toggle: (lookupId: number) => void;
  /** Que se vean estos («Seleccionar todos»). */
  showOnly: (lookupIds: readonly number[]) => void;
  /**
   * «Deseleccionar todos» del historial (F7): no se ve ninguno, se cierra la
   * ventana de la ficha y lo que llegue en la tanda ya no se suma solo, hasta
   * la siguiente.
   */
  clearSelection: () => void;
  /** La cámara va a uno de los que llegaron: pasa a ser el principal (y se ve). */
  focus: (lookupId: number) => void;
  /**
   * Abre la ventana de la ficha de uno (si no se veía, se suma a lo que se
   * ve) o la cierra con `null`.
   */
  openCard: (lookupId: number | null) => void;
  hover: (lookupId: number | null) => void;
  /**
   * Cambia el radio de la zona de un resultado (la barrita de la tarjeta), en
   * metros; `null` vuelve al de la compañía o al de referencia.
   */
  setRadius: (lookupId: number, radiusM: number | null) => void;
  /** Olvida todo (al cambiar de persona). */
  clear: () => void;
}

/**
 * Numera las que se ven: 1, 2, 3… de la más vieja a la más nueva (por
 * `lookupId`, que el servidor da en orden de llegada). Las que no se ven
 * quedan sin número. Antes el número era el orden en que entraron a la
 * pestaña y, al analizar un número con dos consultas, salían «4» y «7»
 * (Benji, 02/12/2026): el número tiene que decir el orden de lo que se ve.
 */
function numbered(
  history: readonly LookupResult[],
  selectedIds: readonly number[],
): LookupResult[] {
  const visible = history
    .filter((item) => selectedIds.includes(item.lookupId))
    .map((item) => item.lookupId)
    .sort((a, b) => a - b);
  const rank = new Map(visible.map((lookupId, index) => [lookupId, index + 1]));
  return history.map((item) => {
    const seq = rank.get(item.lookupId);
    if (item.seq === seq) return item;
    if (seq !== undefined) return { ...item, seq };
    // Sin `seq` (y no `seq: undefined`): así la pide `LookupResult`.
    const rest: LookupResult = { ...item };
    delete rest.seq;
    return rest;
  });
}

/**
 * Las más nuevas hasta `HISTORY_LIMIT`, sin soltar las de `keep` (las que se
 * ven): si se fueran, su ficha y su zona desaparecerían con la casilla aún
 * marcada. Se van primero las más viejas.
 */
function keepRecent(history: readonly LookupResult[], keep: readonly number[]): LookupResult[] {
  const extra = history.length - HISTORY_LIMIT;
  if (extra <= 0) return [...history];
  const dropped = new Set<number>();
  for (let index = history.length - 1; index >= 0 && dropped.size < extra; index -= 1) {
    const item = history[index];
    if (item && !keep.includes(item.lookupId)) dropped.add(item.lookupId);
  }
  return history.filter((item) => !dropped.has(item.lookupId));
}

type Update = Partial<SessionState> | ((state: SessionState) => Partial<SessionState>);

export const useSessionStore = create<SessionState>()((rawSet, get) => {
  // Cada cambio de lo que se ve, o de las que hay, vuelve a numerar.
  const set = (update: Update) => {
    rawSet((state) => {
      const partial = typeof update === 'function' ? update(state) : update;
      if (partial.history === undefined && partial.selectedIds === undefined) return partial;
      return {
        ...partial,
        history: numbered(
          partial.history ?? state.history,
          partial.selectedIds ?? state.selectedIds,
        ),
      };
    });
  };
  /** La que guarda la sesión (ya numerada), o la misma si no está. */
  const stored = (result: LookupResult) =>
    get().history.find((item) => item.lookupId === result.lookupId) ?? result;
  return {
    pending: [],
    history: [],
    selectedIds: [],
    selectedId: null,
    expandedId: null,
    openId: null,
    following: true,
    hoveredId: null,
    batch: [],
    arrived: 0,
    seenArrived: 0,
    epoch: 0,
    start: (jobId, source, query, startedAt) => {
      set((state) => ({
        pending: [...state.pending, { jobId, source, query, startedAt, outcome: null }],
        batch: state.pending.some((item) => item.outcome === null) ? state.batch : [],
      }));
    },
    finish: (jobId) => {
      set((state) => ({ pending: state.pending.filter((item) => item.jobId !== jobId) }));
    },
    fail: (jobId, outcome) => {
      set((state) => ({
        pending: state.pending.map((item) => (item.jobId === jobId ? { ...item, outcome } : item)),
      }));
    },
    dismiss: (jobId) => {
      set((state) => ({ pending: state.pending.filter((item) => item.jobId !== jobId) }));
    },
    dismissAll: () => {
      set((state) => ({ pending: state.pending.filter((item) => item.outcome === null) }));
    },
    noteAutomaticArrival: () => {
      set((state) => ({ arrived: state.arrived + 1 }));
    },
    showAutomatic: (result) => {
      get().recall(result);
      set((state) => {
        if (state.selectedIds.includes(result.lookupId)) return {};
        return {
          selectedIds: [...state.selectedIds, result.lookupId],
          selectedId: state.selectedId ?? result.lookupId,
        };
      });
    },
    markArrivedSeen: () => {
      // Sin cambio no se avisa a nadie: se llama cada vez que el historial se ve.
      if (get().seenArrived === get().arrived) return;
      set((state) => ({ seenArrived: state.arrived }));
    },
    isPending: (jobId) =>
      get().pending.some((item) => item.jobId === jobId && item.outcome === null),
    add: (result) => {
      const entry = result;
      set((state) => {
        // Mientras se sigue la tanda, lo que llega se ve; el principal es lo
        // primero que llegó.
        const selectedIds = state.following
          ? [...state.selectedIds, entry.lookupId]
          : state.selectedIds;
        return {
          history: keepRecent([entry, ...state.history], selectedIds),
          batch: [...state.batch, entry.lookupId],
          arrived: state.arrived + 1,
          ...(state.following && {
            selectedIds,
            selectedId: state.selectedId ?? entry.lookupId,
          }),
        };
      });
      return stored(entry);
    },
    recall: (result) => get().recallMany([result])[0] ?? result,
    recallMany: (results) => {
      const known = new Set(get().history.map((item) => item.lookupId));
      const fresh: LookupResult[] = [];
      for (const result of results) {
        if (known.has(result.lookupId)) continue;
        known.add(result.lookupId);
        fresh.push(result);
      }
      if (fresh.length > 0) {
        const keep = results.map((item) => item.lookupId);
        set((state) => ({
          // La última de la lista queda arriba, como si hubiera llegado al final.
          history: keepRecent(
            [...fresh.reverse(), ...state.history],
            [...state.selectedIds, ...keep],
          ),
        }));
      }
      return results.map(stored);
    },
    closeBatch: () => {
      const { batch } = get();
      set({ batch: [] });
      return batch;
    },
    startBatch: () => {
      set({ selectedIds: [], selectedId: null, expandedId: null, openId: null, following: true });
    },
    select: (lookupId) => {
      set({
        selectedIds: [lookupId],
        selectedId: lookupId,
        expandedId: lookupId,
        openId: lookupId,
        following: false,
      });
    },
    toggle: (lookupId) => {
      set((state) => {
        if (!state.selectedIds.includes(lookupId)) {
          return {
            selectedIds: [...state.selectedIds, lookupId],
            selectedId: lookupId,
            expandedId: lookupId,
            openId: lookupId,
            following: false,
          };
        }
        const rest = state.selectedIds.filter((id) => id !== lookupId);
        return {
          selectedIds: rest,
          // Si se quita el principal, pasa a serlo el último que se eligió.
          selectedId: state.selectedId === lookupId ? (rest.at(-1) ?? null) : state.selectedId,
          expandedId: state.expandedId === lookupId ? null : state.expandedId,
          openId: state.openId === lookupId ? null : state.openId,
          following: false,
        };
      });
    },
    showOnly: (lookupIds) => {
      set({
        selectedIds: [...lookupIds],
        selectedId: lookupIds[0] ?? null,
        expandedId: null,
        // Varios a la vez van en la lista; la ventana se abre al elegir uno.
        openId: null,
        following: false,
      });
    },
    clearSelection: () => {
      // También sin ventana: con `openId` puesto el globo creía que se estaba
      // leyendo una ficha (no volvía a girar solo) y encuadraba una zona que
      // ya no se ve.
      set({
        selectedIds: [],
        selectedId: null,
        expandedId: null,
        openId: null,
        following: false,
      });
    },
    focus: (lookupId) => {
      set((state) => ({
        selectedId: lookupId,
        selectedIds: state.selectedIds.includes(lookupId)
          ? state.selectedIds
          : [...state.selectedIds, lookupId],
      }));
    },
    openCard: (lookupId) => {
      set((state) => {
        if (lookupId === null) return { openId: null };
        return {
          openId: lookupId,
          selectedIds: state.selectedIds.includes(lookupId)
            ? state.selectedIds
            : [...state.selectedIds, lookupId],
        };
      });
    },
    hover: (lookupId) => {
      set({ hoveredId: lookupId });
    },
    setRadius: (lookupId, radiusM) => {
      set((state) => ({
        history: state.history.map((item) => {
          if (item.lookupId !== lookupId) return item;
          // Sin `chosenRadiusM`, `coverageOf` vuelve al radio de la compañía.
          return radiusM === null
            ? { ...item, chosenRadiusM: undefined }
            : { ...item, chosenRadiusM: radiusM };
        }),
      }));
    },
    clear: () => {
      set((state) => ({
        pending: [],
        history: [],
        selectedIds: [],
        selectedId: null,
        expandedId: null,
        openId: null,
        following: true,
        hoveredId: null,
        batch: [],
        arrived: 0,
        seenArrived: 0,
        epoch: state.epoch + 1,
      }));
    },
  };
});

/** Cuántos resultados llegaron en la pestaña y aún no se ven en el historial. */
export function unseenArrivals(state: SessionState): number {
  return state.arrived - state.seenArrived;
}

/** La principal de las que se ven (a la que va la cámara), o `null`. */
export function selectedLookup(state: SessionState): LookupResult | null {
  return state.history.find((item) => item.lookupId === state.selectedId) ?? null;
}

/** Las que se ven (sus fichas y sus zonas), de la más nueva a la más vieja. */
export function selectedLookups(state: SessionState): LookupResult[] {
  return state.history.filter((item) => state.selectedIds.includes(item.lookupId));
}

/** Cuántos turnos siguen en curso. */
export function runningCount(state: SessionState): number {
  return state.pending.filter((item) => item.outcome === null).length;
}

/** Si ese número ya se está consultando con esa compañía (o en automático). */
export function isRunning(
  state: SessionState,
  source: LookupSource | null,
  query: string,
): boolean {
  return state.pending.some(
    (item) => item.outcome === null && item.source === source && item.query === query,
  );
}
