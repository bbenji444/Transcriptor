/**
 * Los avisos en vivo del servidor (`GET /api/v1/events`; ADR-0007 del localizador).
 *
 * El servidor deja una conexión abierta (Server-Sent Events) y avisa cada
 * cambio que la persona puede ver: qué tipo de cosa cambió, su id y, si es
 * un audio, en qué etapa va. **Nunca** trae el nombre del audio ni su texto;
 * la pantalla vuelve a pedir lo suyo por las rutas de siempre
 * (`hooks/liveUpdates.ts`).
 *
 * Aquí solo se arma la dirección y se leen los avisos. `EventSource` manda
 * la cookie de sesión sola (mismo servidor); detrás del gateway de Oráculo,
 * el gateway agrega la llave como en cualquier otra petición.
 *
 * No hace: no se reconecta ni decide qué volver a pedir.
 */
import { apiUrl } from '../config/api';

/** Qué tipo de cosa cambió (las llaves de la caché que se vuelven a pedir). */
export type ChangeType = 'audio' | 'case' | 'dictionary';

/**
 * En qué va un audio: en cola, transcribiendo, separando hablantes (F7),
 * analizando, listo o falló.
 */
export type AudioStage =
  '' | 'queued' | 'transcribing' | 'diarizing' | 'analyzing' | 'done' | 'failed';

/** Un aviso de cambio. */
export interface LiveChange {
  type: ChangeType;
  /** Id del audio, de la carpeta o del tema del diccionario. */
  id: number;
  /** Si es de la persona que está viendo (un superusuario recibe los de todos). */
  mine: boolean;
  /** La etapa del audio (vacía para lo demás). */
  stage: AudioStage;
}

/** Los eventos con nombre que manda el servidor. */
export const LIVE_EVENTS = {
  ready: 'ready',
  change: 'change',
  resync: 'resync',
} as const;

const CHANGE_TYPES: readonly string[] = ['audio', 'case', 'dictionary'];
const STAGES: readonly string[] = [
  '',
  'queued',
  'transcribing',
  'diarizing',
  'analyzing',
  'done',
  'failed',
];

/**
 * La dirección del flujo.
 *
 * @param after El último id recibido, para ponerse al día al reconectar
 *   (solo es un id del flujo, nunca un dato del audio).
 */
export function eventsUrl(after: string | null): string {
  const base = apiUrl('events');
  return after === null ? base : `${base}?after=${encodeURIComponent(after)}`;
}

/**
 * Lee el cuerpo de un aviso `change`.
 *
 * @returns El aviso, o `null` si no tiene la forma esperada (se ignora).
 */
export function parseChange(data: string): LiveChange | null {
  let raw: unknown;
  try {
    raw = JSON.parse(data);
  } catch {
    return null;
  }
  if (typeof raw !== 'object' || raw === null) return null;
  const value = raw as Record<string, unknown>;
  if (typeof value.type !== 'string' || !CHANGE_TYPES.includes(value.type)) return null;
  if (typeof value.id !== 'number') return null;
  const stage = typeof value.stage === 'string' && STAGES.includes(value.stage) ? value.stage : '';
  return {
    type: value.type as ChangeType,
    id: value.id,
    mine: value.mine === true,
    stage: stage as AudioStage,
  };
}

/** Abre el flujo (las pruebas pasan uno de mentira). */
export type OpenEvents = (url: string) => EventSource;

export const openEvents: OpenEvents = (url) => new EventSource(url);
