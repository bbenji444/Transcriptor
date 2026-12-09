/** Historial de la sesión: solo en memoria, de lo nuevo a lo viejo. */
import { beforeEach, describe, expect, it } from 'vitest';

import type { LookupResult } from '../services/lookups';
import {
  HISTORY_LIMIT,
  isRunning,
  runningCount,
  selectedLookup,
  selectedLookups,
  unseenArrivals,
  useSessionStore,
} from './session';

function result(lookupId: number): LookupResult {
  return {
    lookupId,
    status: 'found',
    query: `REF-${String(lookupId)}`,
    source: 'fuente_a',
    cellId: null,
    lac: null,
    mcc: null,
    mnc: null,
    imei: null,
    deviceModel: null,
    lat: 19.4,
    lng: -99.1,
    radiusM: null,
    externalUrl: null,
  };
}

describe('historial de la sesión', () => {
  beforeEach(() => {
    useSessionStore.getState().clear();
  });

  it('agrega al principio y, si no había ninguna elegida, elige la primera que llega', () => {
    useSessionStore.getState().add(result(1));
    useSessionStore.getState().add(result(2));

    const state = useSessionStore.getState();
    expect(state.history.map((item) => item.lookupId)).toEqual([2, 1]);
    expect(selectedLookup(state)?.lookupId).toBe(1);
  });

  it('numera los resultados en orden y vuelve a empezar al cambiar de persona', () => {
    const first = useSessionStore.getState().add(result(10));
    const second = useSessionStore.getState().add(result(20));
    useSessionStore.getState().clear();
    const again = useSessionStore.getState().add(result(30));

    expect([first.seq, second.seq, again.seq]).toEqual([1, 2, 1]);
  });

  it('la tarjeta se queda con la que eligió la persona aunque lleguen más', () => {
    useSessionStore.getState().add(result(1));
    useSessionStore.getState().select(1);
    useSessionStore.getState().add(result(2));

    expect(selectedLookup(useSessionStore.getState())?.lookupId).toBe(1);
  });

  it('se puede volver a elegir una anterior', () => {
    useSessionStore.getState().add(result(1));
    useSessionStore.getState().add(result(2));
    useSessionStore.getState().select(1);

    expect(selectedLookup(useSessionStore.getState())?.lookupId).toBe(1);
  });

  it('recuerda solo las últimas, sin soltar las que se ven', () => {
    useSessionStore.getState().add(result(1));
    // Elegida en el historial: se ve, aunque lleguen muchas más.
    useSessionStore.getState().select(1);
    for (let id = 2; id <= HISTORY_LIMIT + 5; id += 1) useSessionStore.getState().add(result(id));

    const { history } = useSessionStore.getState();
    expect(history).toHaveLength(HISTORY_LIMIT);
    expect(history.at(-1)?.lookupId).toBe(1);
    expect(history.at(-2)?.lookupId).toBe(7);
    expect(selectedLookup(useSessionStore.getState())?.lookupId).toBe(1);
  });

  it('el globito cuenta lo que llegó en la pestaña, no lo que se abrió del historial', () => {
    useSessionStore.getState().add(result(1));
    useSessionStore.getState().recall(result(7));
    useSessionStore.getState().recallMany([result(8), result(9)]);
    for (let id = 2; id <= HISTORY_LIMIT + 5; id += 1) useSessionStore.getState().add(result(id));

    expect(useSessionStore.getState().arrived).toBe(HISTORY_LIMIT + 5);
    useSessionStore.getState().clear();
    expect(useSessionStore.getState().arrived).toBe(0);
  });

  it('lo visto en el historial deja de contar como nuevo', () => {
    useSessionStore.getState().add(result(1));
    useSessionStore.getState().add(result(2));
    expect(unseenArrivals(useSessionStore.getState())).toBe(2);

    useSessionStore.getState().markArrivedSeen();
    expect(unseenArrivals(useSessionStore.getState())).toBe(0);

    useSessionStore.getState().add(result(3));
    expect(unseenArrivals(useSessionStore.getState())).toBe(1);
    useSessionStore.getState().clear();
    expect(unseenArrivals(useSessionStore.getState())).toBe(0);
    expect(useSessionStore.getState().seenArrived).toBe(0);
  });

  it('al cambiar de persona se vacía', () => {
    useSessionStore.getState().add(result(1));
    useSessionStore.getState().clear();

    expect(useSessionStore.getState().history).toEqual([]);
    expect(selectedLookup(useSessionStore.getState())).toBeNull();
  });
});

describe('consultas en curso', () => {
  beforeEach(() => {
    useSessionStore.getState().clear();
  });

  it('cada turno se espera por su cuenta, también el mismo número con otra compañía', () => {
    const { start } = useSessionStore.getState();
    start('job-1', 'fuente_a', '5550000001', 1000);
    start('job-2', null, '5550000001', 2000);

    const state = useSessionStore.getState();
    expect(runningCount(state)).toBe(2);
    expect(isRunning(state, 'fuente_a', '5550000001')).toBe(true);
    expect(isRunning(state, null, '5550000001')).toBe(true);
    expect(isRunning(state, 'fuente_b', '5550000001')).toBe(false);
  });

  it('al responder con datos (o cancelarse) sale de la lista', () => {
    useSessionStore.getState().start('job-1', 'fuente_a', '5550000001', 0);
    useSessionStore.getState().finish('job-1');

    expect(useSessionStore.getState().pending).toEqual([]);
  });

  it('sin datos queda el aviso hasta quitarlo, y ya no cuenta como en curso', () => {
    useSessionStore.getState().start('job-1', 'fuente_a', '5550000001', 0);
    useSessionStore
      .getState()
      .fail('job-1', { kind: 'not_found', message: 'Fuera de alcance', elapsedMs: 5000 });

    let state = useSessionStore.getState();
    expect(state.pending[0]?.outcome?.kind).toBe('not_found');
    expect(state.isPending('job-1')).toBe(false);
    expect(runningCount(state)).toBe(0);

    state.dismiss('job-1');
    state = useSessionStore.getState();
    expect(state.pending).toEqual([]);
  });

  it('«Quitar avisos» deja las que siguen en curso', () => {
    const { start, fail } = useSessionStore.getState();
    start('job-1', 'fuente_a', '5550000001', 0);
    start('job-2', 'fuente_a', '5550000002', 0);
    fail('job-1', { kind: 'error', message: 'No respondió', elapsedMs: 1 });

    useSessionStore.getState().dismissAll();

    expect(useSessionStore.getState().pending.map((item) => item.jobId)).toEqual(['job-2']);
  });

  it('al cambiar de persona se olvidan también las que estaban en curso', () => {
    useSessionStore.getState().start('job-1', 'fuente_a', '5550000001', 0);
    useSessionStore.getState().clear();

    expect(useSessionStore.getState().isPending('job-1')).toBe(false);
  });
});

describe('tandas', () => {
  beforeEach(() => {
    useSessionStore.getState().clear();
  });

  it('junta los resultados que llegan mientras hay algo en curso y se vacía al cerrarla', () => {
    const session = useSessionStore.getState();
    session.start('job-1', null, '5550000001', 0);
    session.start('job-2', null, '5550000002', 0);
    session.add(result(1));
    session.add(result(2));

    expect(useSessionStore.getState().closeBatch()).toEqual([1, 2]);
    expect(useSessionStore.getState().batch).toEqual([]);
  });

  it('una tanda nueva no arrastra los resultados de la anterior', () => {
    const session = useSessionStore.getState();
    session.start('job-1', null, '5550000001', 0);
    session.add(result(1));
    session.finish('job-1');

    useSessionStore.getState().start('job-2', null, '5550000002', 0);

    expect(useSessionStore.getState().batch).toEqual([]);
  });
});

describe('traer una consulta guardada del historial', () => {
  beforeEach(() => {
    useSessionStore.getState().clear();
  });

  it('la agrega sin entrar a la tanda ni elegirla sola; sin verse no lleva número', () => {
    useSessionStore.getState().add(result(1));
    useSessionStore.getState().closeBatch();

    const entry = useSessionStore.getState().recall(result(7));

    const state = useSessionStore.getState();
    expect(entry.seq).toBeUndefined();
    expect(state.history.map((item) => item.lookupId)).toEqual([7, 1]);
    expect(state.history.find((item) => item.lookupId === 1)?.seq).toBe(1);
    expect(state.batch).toEqual([]);
    expect(state.selectedId).toBe(1);
  });

  it('si ya estaba, devuelve la que hay sin duplicarla', () => {
    const first = useSessionStore.getState().add(result(3));

    const again = useSessionStore.getState().recall(result(3));

    expect(again).toBe(first);
    expect(useSessionStore.getState().history).toHaveLength(1);
  });

  it('«Ver todos» trae varias juntas, se numeran al verse y ninguna se suelta', () => {
    useSessionStore.getState().add(result(1));
    useSessionStore.getState().select(1);
    for (let id = 2; id <= HISTORY_LIMIT; id += 1) useSessionStore.getState().add(result(id));
    const shown = Array.from({ length: HISTORY_LIMIT }, (_, index) => result(100 + index));

    const entries = useSessionStore.getState().recallMany([result(1), ...shown]);

    const { history } = useSessionStore.getState();
    // La que se veía conserva su número; las traídas aún no se ven.
    expect(entries[0]?.seq).toBe(1);
    expect(entries.slice(1).every((item) => item.seq === undefined)).toBe(true);
    // Al verse todas, van 1, 2, 3… de la más vieja a la más nueva.
    useSessionStore.getState().showOnly(entries.map((item) => item.lookupId));
    const seqs = useSessionStore
      .getState()
      .history.filter((item) => item.seq !== undefined)
      .sort((a, b) => a.lookupId - b.lookupId)
      .map((item) => item.seq);
    expect(seqs).toEqual(entries.map((_, index) => index + 1));
    // Todas las traídas y la que se veía siguen en la sesión, más nuevas arriba.
    const ids = new Set(history.map((item) => item.lookupId));
    expect([1, ...shown.map((item) => item.lookupId)].every((id) => ids.has(id))).toBe(true);
    expect(history[0]?.lookupId).toBe(100 + HISTORY_LIMIT - 1);
    expect(history).toHaveLength(HISTORY_LIMIT + 1);
  });
});

describe('el número de cada punto: 1, 2, 3… de lo que se ve (Benji, 02/12/2026)', () => {
  beforeEach(() => {
    useSessionStore.getState().clear();
  });

  it('dos consultas de un número, después de ver otras, van 1 y 2 y no «4» y «7»', () => {
    const store = useSessionStore.getState();
    // Antes se vieron otras cinco en la pestaña.
    const earlier = store.recallMany([10, 11, 12, 13, 14].map(result));
    store.showOnly(earlier.map((item) => item.lookupId));
    // Luego se analizan dos consultas del mismo número con sus casillas.
    store.recallMany([result(20), result(30)]);
    store.clearSelection();
    store.toggle(30);
    store.toggle(20);

    const seqOf = (lookupId: number) =>
      useSessionStore.getState().history.find((item) => item.lookupId === lookupId)?.seq;
    // La más vieja es la 1, aunque se marcó al último.
    expect([seqOf(20), seqOf(30)]).toEqual([1, 2]);
    // Las que ya no se ven quedan sin número.
    expect(seqOf(10)).toBeUndefined();

    // Al quitar la 1, la que queda pasa a ser la 1.
    useSessionStore.getState().toggle(20);
    expect(seqOf(30)).toBe(1);
  });
});

describe('lo que se ve: elegidos y casillas (Benji, 29/11/2026)', () => {
  beforeEach(() => {
    useSessionStore.getState().clear();
  });

  it('en una tanda se ve todo lo que llega; una tanda nueva empieza sin nada', () => {
    const session = useSessionStore.getState();
    session.add(result(1));
    session.add(result(2));
    expect(useSessionStore.getState().selectedIds).toEqual([1, 2]);
    expect(useSessionStore.getState().selectedId).toBe(1);

    useSessionStore.getState().startBatch();

    const state = useSessionStore.getState();
    expect(state.selectedIds).toEqual([]);
    expect(state.selectedId).toBeNull();
    expect(selectedLookups(state)).toEqual([]);
    // El historial sigue completo.
    expect(state.history).toHaveLength(2);
  });

  it('elegir deja solo esa con «Más datos»; lo que llega después ya no se suma', () => {
    useSessionStore.getState().add(result(1));
    useSessionStore.getState().add(result(2));

    useSessionStore.getState().select(1);
    useSessionStore.getState().add(result(3));

    const state = useSessionStore.getState();
    expect(state.selectedIds).toEqual([1]);
    expect(state.expandedId).toBe(1);
    expect(state.following).toBe(false);
  });

  it('la casilla suma y quita; al quitar la principal pasa a la última elegida', () => {
    useSessionStore.getState().add(result(1));
    useSessionStore.getState().add(result(2));
    useSessionStore.getState().add(result(3));
    useSessionStore.getState().select(1);

    useSessionStore.getState().toggle(3);
    useSessionStore.getState().toggle(2);
    expect(useSessionStore.getState().selectedIds).toEqual([1, 3, 2]);
    expect(useSessionStore.getState().selectedId).toBe(2);
    // De la más nueva a la más vieja, como el historial.
    expect(selectedLookups(useSessionStore.getState()).map((item) => item.lookupId)).toEqual([
      3, 2, 1,
    ]);

    useSessionStore.getState().toggle(2);
    expect(useSessionStore.getState().selectedIds).toEqual([1, 3]);
    expect(useSessionStore.getState().selectedId).toBe(3);
    expect(useSessionStore.getState().expandedId).toBeNull();
  });

  it('«Ver todos» deja ver justo esos; la cámara de la tanda solo cambia la principal', () => {
    useSessionStore.getState().add(result(1));
    useSessionStore.getState().focus(1);
    useSessionStore.getState().showOnly([2, 3]);
    expect(useSessionStore.getState().selectedIds).toEqual([2, 3]);

    useSessionStore.getState().focus(4);
    expect(useSessionStore.getState().selectedIds).toEqual([2, 3, 4]);
    expect(useSessionStore.getState().selectedId).toBe(4);
  });

  it('«Deseleccionar todos» no deja ver ninguno y lo que llega ya no se suma (F7)', () => {
    useSessionStore.getState().add(result(1));
    useSessionStore.getState().add(result(2));
    useSessionStore.getState().select(2);

    useSessionStore.getState().clearSelection();
    useSessionStore.getState().add(result(3));

    const state = useSessionStore.getState();
    expect(state.selectedIds).toEqual([]);
    expect(state.selectedId).toBeNull();
    expect(state.expandedId).toBeNull();
    expect(state.following).toBe(false);
    expect(selectedLookup(state)).toBeNull();
    // El historial sigue completo.
    expect(state.history).toHaveLength(3);
  });
});

describe('la ventana de la ficha (F7)', () => {
  beforeEach(() => {
    useSessionStore.getState().clear();
  });

  it('elegir en el historial o marcar una casilla la abre; quitar esa casilla la cierra', () => {
    useSessionStore.getState().select(1);
    expect(useSessionStore.getState().openId).toBe(1);

    useSessionStore.getState().toggle(2);
    expect(useSessionStore.getState().openId).toBe(2);

    // Quitar otra no la cierra; quitar la abierta, sí.
    useSessionStore.getState().toggle(1);
    expect(useSessionStore.getState().openId).toBe(2);
    useSessionStore.getState().toggle(2);
    expect(useSessionStore.getState().openId).toBeNull();
  });

  it('«Ver todos» y una tanda nueva la cierran: varios a la vez van en la lista', () => {
    useSessionStore.getState().select(1);
    useSessionStore.getState().showOnly([1, 2, 3]);
    expect(useSessionStore.getState().openId).toBeNull();

    useSessionStore.getState().openCard(3);
    useSessionStore.getState().startBatch();
    expect(useSessionStore.getState().openId).toBeNull();
  });

  it('abrir una que no se veía la suma a lo que se ve; con null se cierra', () => {
    useSessionStore.getState().showOnly([1]);
    useSessionStore.getState().openCard(4);
    expect(useSessionStore.getState().selectedIds).toEqual([1, 4]);
    expect(useSessionStore.getState().openId).toBe(4);

    useSessionStore.getState().openCard(null);
    expect(useSessionStore.getState().openId).toBeNull();
    expect(useSessionStore.getState().selectedIds).toEqual([1, 4]);
  });

  it('«Deseleccionar todos» también la cierra: así el globo vuelve a girar solo', () => {
    useSessionStore.getState().select(1);

    useSessionStore.getState().clearSelection();

    // Con `openId` puesto, el globo cree que se está leyendo una ficha (no
    // vuelve a girar) y encuadra una zona que ya no se ve.
    expect(useSessionStore.getState().openId).toBeNull();
  });

  it('al cambiar de persona se cierra', () => {
    useSessionStore.getState().select(1);
    useSessionStore.getState().clear();
    expect(useSessionStore.getState().openId).toBeNull();
  });
});
