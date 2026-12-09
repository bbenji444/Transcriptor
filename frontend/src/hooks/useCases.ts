/**
 * Carpetas de casos con TanStack Query (F7, ADR-0003): la lista, una carpeta
 * abierta, los trayectos de sus números en el periodo elegido, el historial
 * propio para «Agregar número» y lo que las cambia.
 *
 * Lo que cambia una carpeta vuelve a pedir la lista, esa carpeta y sus
 * trayectos (todas las llaves empiezan con `CASES_KEY`; los avisos en vivo
 * también las refrescan). Seguir un número, o pausar o eliminar su seguimiento, también refresca
 * «Automáticas», porque es una
 * búsqueda automática allá. La caché se vacía al cambiar de persona
 * (`useAuth`).
 *
 * La vista guardada de cada carpeta (los números prendidos, ADR-0008) va con
 * su propia llave (`CASE_VIEW_KEY`): se lee al abrir la carpeta y se guarda
 * con `useSaveCaseView`.
 *
 * Lo usan la sección «Casos» (`components/Cases/`) y el botón «Agregar a
 * caso» del historial y de la ficha. No hace: no guarda nada en el navegador.
 */
import {
  keepPreviousData,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';

import {
  type AutomaticInput,
  type AutomaticLookup,
  deleteAutomatic,
  inputOf,
  updateAutomatic,
} from '../services/automaticLookups';
import {
  addCaseNumber,
  type CaseInput,
  type CaseView,
  createCase,
  deleteCase,
  fetchTrack,
  followNumber,
  getCase,
  getCaseView,
  listCases,
  type NumberInput,
  removeCaseNumber,
  renameCaseNumber,
  saveCaseView,
  searchHistoryNumbers,
  type TrackPeriod,
  updateCase,
} from '../services/cases';
import { AUTOMATIC_KEY } from './useAutomaticLookups';

/** Primera parte de las llaves de esta sección en la caché. */
export const CASES_KEY = 'cases';

// Con un seguimiento prendido llegan puntos nuevos solos (el reloj del
// servidor consulta a su hora): cada consulta manda un aviso en vivo que
// vuelve a pedir las carpetas y sus trayectos (ADR-0007, `liveUpdates.ts`). Por
// si los avisos no llegan, también se piden cada minuto mientras están a la
// vista (el reloj revisa cada minuto, ADR-0002).
const REFRESH_MS = 60_000;

export function useCases() {
  return useQuery({
    queryKey: [CASES_KEY],
    queryFn: ({ signal }) => listCases(signal),
  });
}

/** Una carpeta con sus números; `null` para no pedir ninguna. */
export function useCase(id: number | null) {
  return useQuery({
    queryKey: [CASES_KEY, 'detail', id],
    queryFn: ({ signal }) => getCase(id ?? 0, signal),
    enabled: id !== null,
    refetchInterval: REFRESH_MS,
  });
}

/**
 * Los trayectos de varios números del caso en un periodo (el reproductor y
 * la lista de números, que cuenta sus geolocalizaciones). La llave lleva el
 * número y el periodo: si ya se había pedido (desde el reproductor o desde
 * la lista), sale de la caché. Mientras llega el de otro periodo, se queda
 * el anterior a la vista (sin parpadeo). `data` queda en el orden de
 * `queries` y no cambia de identidad mientras no cambie nada (para no
 * rearmar la reproducción).
 *
 * @param period `fromDate` y `toDate` del periodo (`ui/casePeriod.ts`).
 */
export function useTracks(id: number, queries: readonly string[], period: TrackPeriod) {
  const { fromDate, toDate } = period;
  return useQueries({
    queries: queries.map((query) => ({
      queryKey: [CASES_KEY, 'track', id, query, fromDate, toDate],
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        fetchTrack(id, query, { fromDate, toDate }, signal),
      placeholderData: keepPreviousData,
      refetchInterval: REFRESH_MS,
    })),
    combine: (results) => ({
      data: results.map((result) => result.data),
      isPending: results.some((result) => result.isPending),
      error: results.find((result) => result.error)?.error ?? null,
    }),
  });
}

/**
 * Los números del historial propio que empiezan con `prefix` (el desplegable
 * de «Agregar número»); `null` para no buscar. Mientras llegan los de un
 * prefijo más largo, se quedan los anteriores (la lista no parpadea).
 */
export function useHistoryNumbers(
  caseId: number,
  prefix: string | null,
  located: boolean | null = null,
) {
  return useQuery({
    queryKey: [CASES_KEY, 'history-numbers', caseId, prefix, located],
    queryFn: ({ signal }) => searchHistoryNumbers(caseId, prefix ?? '', signal, located),
    enabled: prefix !== null,
    placeholderData: keepPreviousData,
  });
}

function useRefresh() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: [CASES_KEY] });
}

/** Crea (`id` nulo) o cambia una carpeta (cerrarla o reabrirla es `status`). */
export function useSaveCase() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: ({ id, input }: { id: number | null; input: CaseInput }) =>
      id === null ? createCase(input) : updateCase(id, input),
    onSuccess: refresh,
  });
}

export function useDeleteCase() {
  const refresh = useRefresh();
  return useMutation({ mutationFn: (id: number) => deleteCase(id), onSuccess: refresh });
}

/** Agrega un número (con su etiqueta) a una carpeta. */
export function useAddCaseNumber() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: ({ id, input }: { id: number; input: NumberInput }) => addCaseNumber(id, input),
    onSuccess: refresh,
  });
}

export function useRemoveCaseNumber() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: ({ id, query }: { id: number; query: string }) => removeCaseNumber(id, query),
    onSuccess: refresh,
  });
}

/** Cambia la etiqueta de un número («Editar»): se ve al día en todo el caso. */
export function useRenameCaseNumber() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: ({ id, query, label }: { id: number; query: string; label: string }) =>
      renameCaseNumber(id, query, label),
    onSuccess: refresh,
  });
}

/**
 * Sigue un número: crea su búsqueda automática con el formulario de
 * «Automáticas» y la anota en la carpeta.
 */
export function useFollowNumber() {
  const refreshBoth = useRefreshWithAutomatic();
  return useMutation({
    mutationFn: ({ id, input }: { id: number; input: AutomaticInput }) => followNumber(id, input),
    onSuccess: refreshBoth,
  });
}

/**
 * Pausa, reanuda o elimina el seguimiento de un número desde la carpeta: es
 * su búsqueda automática, así que se usan las de «Automáticas» y se refrescan
 * las dos secciones (una eliminada ya no se ve en la carpeta).
 */
export function useFollowControls() {
  const refreshBoth = useRefreshWithAutomatic();
  const toggle = useMutation({
    mutationFn: ({ item, isActive }: { item: AutomaticLookup; isActive: boolean }) =>
      updateAutomatic(item.id, { ...inputOf(item), isActive }),
    onSuccess: refreshBoth,
  });
  const remove = useMutation({
    mutationFn: (automaticId: number) => deleteAutomatic(automaticId),
    onSuccess: refreshBoth,
  });
  return { toggle, remove };
}

function useRefreshWithAutomatic() {
  const client = useQueryClient();
  return () =>
    Promise.all([
      client.invalidateQueries({ queryKey: [CASES_KEY] }),
      client.invalidateQueries({ queryKey: [AUTOMATIC_KEY] }),
    ]);
}

/**
 * Primera parte de la llave de la vista guardada de cada carpeta. Va aparte
 * de `CASES_KEY` a propósito: los avisos en vivo y los cambios de la carpeta
 * no la vuelven a pedir (solo se lee al abrirla, ADR-0008).
 */
export const CASE_VIEW_KEY = 'case-view';

/**
 * Los números que la persona dejó prendidos en una carpeta (se pide al
 * abrirla). Un error no se reintenta: la carpeta abre como siempre.
 */
export function useCaseView(id: number) {
  return useQuery({
    queryKey: [CASE_VIEW_KEY, id],
    queryFn: ({ signal }) => getCaseView(id, signal),
    retry: false,
    refetchOnWindowFocus: false,
  });
}

/**
 * Guarda la vista de una carpeta. Lo guardado queda en la caché, para que al
 * volver a abrirla se arranque con lo último. Un error no se muestra: lo
 * elegido se queda en la memoria de la pestaña.
 */
export function useSaveCaseView() {
  const client = useQueryClient();
  return useMutation({
    mutationKey: [CASE_VIEW_KEY],
    mutationFn: ({ id, view }: { id: number; view: CaseView }) => saveCaseView(id, view),
    onSuccess: (saved, { id }) => {
      client.setQueryData([CASE_VIEW_KEY, id], saved);
    },
  });
}
