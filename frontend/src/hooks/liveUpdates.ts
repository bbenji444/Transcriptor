/**
 * La conexión de avisos en vivo (ADR-0007): una sola por pestaña, que
 * reconecta sola y dice qué datos volver a pedir.
 *
 * Benji, 04/12/2026: una búsqueda automática corrió a las 12:50 y la
 * pantalla no la mostró hasta recargar. Con esto, cada aviso del servidor
 * (`services/events.ts`) vuelve a pedir lo que muestra ese tipo de cosa:
 * - una consulta (`lookup`): el historial (si es de la persona), las
 *   carpetas (cuentas, última consulta, trayectos y coincidencias) y, si la
 *   hizo una automática, «Automáticas» (última corrida), el panel de
 *   «Localizar» (Benji, 04/12/2026) y, si trajo ubicación, el globito del
 *   historial; para un superusuario, avisa que hay búsquedas nuevas del
 *   equipo (`store/live.ts`);
 * - una búsqueda automática (`automatic`): «Automáticas» y las carpetas (su
 *   seguimiento);
 * - una carpeta (`case`): las carpetas.
 *
 * Los avisos que llegan juntos (una lista de 50 números) se juntan en una
 * sola vuelta (`INVALIDATE_WAIT_MS`) para no pedir lo mismo 50 veces.
 *
 * Si la conexión se cae (el servidor se reinició, cada conexión dura unos
 * minutos, no hay red) se vuelve a abrir con espera creciente
 * (`RECONNECT_FIRST_MS` → `RECONNECT_MAX_MS`) y con el último id recibido: el
 * servidor manda lo que se perdió en medio, o `resync` si ya no lo sabe, y
 * entonces se vuelve a pedir todo. Con la pestaña oculta un rato se cierra
 * (`HIDDEN_CLOSE_MS`): el navegador abre pocas conexiones por servidor y
 * varias pestañas ocultas las acabarían; al volver se pone al día.
 *
 * Si los avisos no llegan (un proxy que no los deja pasar), la pantalla sigue
 * como antes: las listas se vuelven a pedir cada minuto y al volver a la
 * ventana.
 *
 * No hace: no habla con TanStack Query ni con React (eso lo hace
 * `components/LiveUpdatesProvider.tsx`).
 */
import {
  eventsUrl,
  LIVE_EVENTS,
  type LiveChange,
  type OpenEvents,
  openEvents,
  parseChange,
} from '../services/events';
import { AUTOMATIC_KEY } from './useAutomaticLookups';
import { CASES_KEY } from './useCases';
import { CREDITS_KEY } from './useCredits';
import { LOOKUP_HISTORY_KEY } from './useLookupHistory';

/** Primera espera antes de reconectar. */
export const RECONNECT_FIRST_MS = 1000;
/** Espera máxima entre intentos (con el servidor caído no se insiste más seguido). */
export const RECONNECT_MAX_MS = 60_000;
/** Cuánto se juntan avisos antes de volver a pedir (una tanda llega casi a la vez). */
export const INVALIDATE_WAIT_MS = 300;
/** Tiempo con la pestaña oculta antes de cerrar la conexión (un cambio rápido de pestaña no la cierra). */
export const HIDDEN_CLOSE_MS = 30_000;

/** Todo lo que se actualiza con avisos (al reconectar sin saber qué se perdió). */
export const LIVE_KEYS: readonly string[] = [
  LOOKUP_HISTORY_KEY,
  AUTOMATIC_KEY,
  CASES_KEY,
  CREDITS_KEY,
];

/** Lo que hace la pantalla con cada aviso. */
export interface LiveHandlers {
  /** Vuelve a pedir las listas que empiezan con estas llaves. */
  invalidate: (keys: readonly string[]) => void;
  /**
   * Llegó el resultado de una automática de la persona: va al panel de
   * «Localizar» y, si trajo ubicación, sube el globito del historial.
   */
  automaticArrived: (change: LiveChange) => void;
  /** Llegó una búsqueda de alguien del equipo (solo superusuarios). */
  teamChanged: () => void;
}

/** Relojes (las pruebas usan los de mentira de vitest). */
interface Timers {
  setTimeout: (callback: () => void, ms: number) => ReturnType<typeof setTimeout>;
  clearTimeout: (id: ReturnType<typeof setTimeout>) => void;
}

const REAL_TIMERS: Timers = {
  setTimeout: (callback, ms) => setTimeout(callback, ms),
  clearTimeout: (id) => {
    clearTimeout(id);
  },
};

/**
 * Qué listas vuelve a pedir un aviso.
 *
 * @param change El aviso.
 * @returns Las primeras partes de las llaves de la caché.
 */
export function keysFor(change: LiveChange): string[] {
  switch (change.type) {
    case 'lookup': {
      // El historial y «Automáticas» son solo de la persona; las carpetas
      // de otros las ve el superusuario con sus trayectos.
      const keys = [CASES_KEY];
      if (change.mine) keys.push(LOOKUP_HISTORY_KEY);
      if (change.mine && change.automatic) keys.push(AUTOMATIC_KEY);
      // Cada consulta respondida cobra 1 crédito (ADR-0010), también las de
      // una automática; el superusuario ve el saldo de todos en «Accesos».
      keys.push(CREDITS_KEY);
      return keys;
    }
    case 'automatic':
      return change.mine ? [AUTOMATIC_KEY, CASES_KEY] : [CASES_KEY];
    case 'case':
      return [CASES_KEY];
  }
}

/** La conexión de avisos de una pestaña. */
export class LiveUpdates {
  private source: EventSource | null = null;
  private lastId: string | null = null;
  private attempts = 0;
  // Se perdieron avisos sin saber desde dónde: al conectar, pedir todo.
  private stale = false;
  private stopped = true;
  private hidden = false;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private hiddenTimer: ReturnType<typeof setTimeout> | null = null;
  private flushTimer: ReturnType<typeof setTimeout> | null = null;
  private readonly pending = new Set<string>();

  /**
   * @param handlers Lo que hace la pantalla con cada aviso.
   * @param superuser Si la persona es superusuario (recibe las búsquedas de todos).
   * @param open Cómo abrir el flujo (las pruebas pasan uno de mentira).
   * @param timers Los relojes.
   */
  private readonly handlers: LiveHandlers;
  private readonly superuser: boolean;
  private readonly open: OpenEvents;
  private readonly timers: Timers;

  constructor(
    handlers: LiveHandlers,
    superuser: boolean,
    open: OpenEvents = openEvents,
    timers: Timers = REAL_TIMERS,
  ) {
    this.handlers = handlers;
    this.superuser = superuser;
    this.open = open;
    this.timers = timers;
  }

  /** Abre la conexión. */
  start(): void {
    this.stopped = false;
    this.connect();
  }

  /** Cierra todo (al salir o cambiar de persona). */
  stop(): void {
    this.stopped = true;
    this.close();
    this.clear('reconnectTimer');
    this.clear('hiddenTimer');
    this.clear('flushTimer');
    this.pending.clear();
  }

  /**
   * La pestaña se ocultó o volvió a la vista.
   *
   * @param visible Si se ve.
   */
  setVisible(visible: boolean): void {
    if (this.stopped) return;
    if (!visible) {
      if (this.hiddenTimer !== null) return;
      this.hiddenTimer = this.timers.setTimeout(() => {
        this.hiddenTimer = null;
        this.hidden = true;
        this.close();
        this.clear('reconnectTimer');
      }, HIDDEN_CLOSE_MS);
      return;
    }
    this.clear('hiddenTimer');
    if (this.hidden) {
      this.hidden = false;
      this.attempts = 0;
      this.connect();
    }
  }

  /** Si hay una conexión abierta o abriéndose (para pruebas y diagnóstico). */
  get connected(): boolean {
    return this.source !== null;
  }

  private connect(): void {
    this.clear('reconnectTimer');
    this.close();
    let source: EventSource;
    try {
      source = this.open(eventsUrl(this.lastId));
    } catch {
      // Sin EventSource (navegador muy viejo): se queda la revisión periódica.
      return;
    }
    this.source = source;
    source.addEventListener(LIVE_EVENTS.ready, (event) => {
      this.remember(event);
      this.attempts = 0;
      if (this.stale) {
        this.stale = false;
        this.refreshAll();
      }
    });
    source.addEventListener(LIVE_EVENTS.change, (event) => {
      this.remember(event);
      const change = parseChange((event as MessageEvent<string>).data);
      if (change) this.apply(change);
    });
    source.addEventListener(LIVE_EVENTS.resync, (event) => {
      this.remember(event);
      this.refreshAll();
    });
    source.onerror = () => {
      this.dropAndRetry();
    };
  }

  private remember(event: Event): void {
    const id = (event as MessageEvent).lastEventId;
    if (id) this.lastId = id;
  }

  private apply(change: LiveChange): void {
    for (const key of keysFor(change)) this.pending.add(key);
    if (change.type === 'lookup') {
      if (change.mine && change.automatic) this.handlers.automaticArrived(change);
      if (this.superuser) this.handlers.teamChanged();
    }
    this.scheduleFlush();
  }

  private refreshAll(): void {
    for (const key of LIVE_KEYS) this.pending.add(key);
    if (this.superuser) this.handlers.teamChanged();
    this.scheduleFlush();
  }

  private scheduleFlush(): void {
    if (this.flushTimer !== null) return;
    this.flushTimer = this.timers.setTimeout(() => {
      this.flushTimer = null;
      const keys = [...this.pending];
      this.pending.clear();
      if (keys.length > 0) this.handlers.invalidate(keys);
    }, INVALIDATE_WAIT_MS);
  }

  private dropAndRetry(): void {
    // EventSource reintenta solo, pero sin espera creciente y sin poner el
    // último id en la dirección: se cierra y se reconecta a mano.
    this.close();
    if (this.stopped || this.hidden) return;
    // Sin un id no se puede pedir lo perdido: al volver, se pide todo.
    if (this.lastId === null) this.stale = true;
    const wait = Math.min(RECONNECT_FIRST_MS * 2 ** this.attempts, RECONNECT_MAX_MS);
    this.attempts += 1;
    this.reconnectTimer = this.timers.setTimeout(() => {
      this.reconnectTimer = null;
      this.connect();
    }, wait);
  }

  private close(): void {
    if (this.source === null) return;
    this.source.onerror = null;
    this.source.close();
    this.source = null;
  }

  private clear(name: 'reconnectTimer' | 'hiddenTimer' | 'flushTimer'): void {
    const timer = this[name];
    if (timer !== null) this.timers.clearTimeout(timer);
    this[name] = null;
  }
}
