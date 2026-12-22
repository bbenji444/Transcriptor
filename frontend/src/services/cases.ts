/**
 * Las carpetas de casos (F3): juntan los audios de una misma investigación y
 * se comparten con quien elija su dueña.
 *
 * Escrito de nuevo con la forma del `services/cases.ts` del localizador (lo
 * suyo eran números con trayecto; aquí son audios). El contrato con el
 * servidor (`backend/app/api/v1/cases.py`), en camelCase:
 *
 * - `GET    cases[?mine=true]` → `{items}` (propias, compartidas conmigo y,
 *   si soy superusuario, todas; `mine` deja solo las propias). F9: cada
 *   carpeta trae cuántos audios hay de cada valoración (`valuation`), lo que
 *   duran juntos (`durationSeconds`) y el tema que más sale (`topTopic`);
 * - `POST   cases` `{name, notes}` → la carpeta (201), abierta y sin compartir;
 * - `GET    cases/people` → `{items: [{id, displayName}]}`: con quién se
 *   puede compartir (sin una misma);
 * - `GET    cases/{id}` → la carpeta;
 * - `PATCH  cases/{id}` `{name, notes, status}` (completo; solo la dueña);
 * - `PUT    cases/{id}/shares` `{userIds}` (la lista completa; vacía = con
 *   nadie);
 * - `DELETE cases/{id}` → 204 (sus audios no se borran: quedan sueltos).
 *
 * Los audios de una carpeta se piden con `listAudios` (`caseId`).
 *
 * Lo usa `hooks/useCases.ts`. No hace: no decide quién puede cambiar qué (lo
 * decide el servidor; la pantalla solo esconde lo que no es tuyo).
 */
import { apiUrl } from '../config/api';
import { badFormat, requestJson } from './http';

/** Abierta (se le siguen agregando audios) o cerrada. */
export type CaseStatus = 'open' | 'closed';

/** Alguien del equipo. */
export interface Person {
  id: number;
  displayName: string;
}

/** Cuántos audios de la carpeta hay de cada valoración (F9). */
export interface CaseValuation {
  high: number;
  medium: number;
  low: number;
  /** Valorados «sin interés». */
  none: number;
  /** Sin valorar todavía (en la cola, con error o sin análisis). */
  pending: number;
}

/** El tema del diccionario que sale en más audios de la carpeta (F9). */
export interface CaseTopic {
  name: string;
  color: string;
}

/** Una carpeta sin audios ni análisis. */
export const EMPTY_VALUATION: CaseValuation = { high: 0, medium: 0, low: 0, none: 0, pending: 0 };

/** Una carpeta. */
export interface Case {
  id: number;
  userId: number;
  /** Nombre de su dueña. */
  ownerName: string;
  /** Si es de quien está viendo (solo ella la cambia, la comparte o la borra). */
  mine: boolean;
  name: string;
  notes: string;
  status: CaseStatus;
  audioCount: number;
  /** Cuántos hay de cada valoración. */
  valuation: CaseValuation;
  /** Lo que duran todos sus audios, en segundos. */
  durationSeconds: number;
  /** El tema que más sale, o `null` si ninguno. */
  topTopic: CaseTopic | null;
  /** Con quién se comparte. */
  sharedWith: Person[];
  createdAt: string;
  updatedAt: string;
}

/** Lo que se escribe de una carpeta. */
export interface CaseDraft {
  name: string;
  notes: string;
}

/** Largo máximo del nombre (`MAX_NAME_CHARS` de `domain/cases.py`). */
export const CASE_NAME_MAX_CHARS = 120;
/** Largo máximo de las notas (`MAX_NOTES_CHARS` de `domain/cases.py`). */
export const CASE_NOTES_MAX_CHARS = 4000;
/** Con cuántas personas se comparte a lo más (`MAX_SHARES` de `domain/cases.py`). */
export const MAX_SHARES = 50;

const BASE = 'cases';

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function isId(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1;
}

/**
 * Revisa la forma de una persona.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parsePerson(body: unknown): Person {
  if (!isObject(body) || !isId(body.id) || typeof body.displayName !== 'string') {
    throw badFormat();
  }
  return { id: body.id, displayName: body.displayName };
}

function isCount(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0;
}

/** Las cuentas por valoración; lo que falte o venga mal cuenta como cero. */
function parseValuation(body: unknown): CaseValuation {
  if (!isObject(body)) return EMPTY_VALUATION;
  const count = (value: unknown) => (isCount(value) ? value : 0);
  return {
    high: count(body.high),
    medium: count(body.medium),
    low: count(body.low),
    none: count(body.none),
    pending: count(body.pending),
  };
}

function parseTopic(body: unknown): CaseTopic | null {
  if (!isObject(body) || typeof body.name !== 'string' || body.name === '') return null;
  return { name: body.name, color: typeof body.color === 'string' ? body.color : '' };
}

/**
 * Revisa la forma de una carpeta.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseCase(body: unknown): Case {
  if (!isObject(body)) throw badFormat();
  const { id, userId, name, status, audioCount, sharedWith, createdAt, updatedAt } = body;
  if (!isId(id) || !isId(userId) || typeof name !== 'string') throw badFormat();
  if (status !== 'open' && status !== 'closed') throw badFormat();
  if (typeof audioCount !== 'number' || !Number.isInteger(audioCount) || audioCount < 0) {
    throw badFormat();
  }
  if (!Array.isArray(sharedWith)) throw badFormat();
  if (typeof createdAt !== 'string' || typeof updatedAt !== 'string') throw badFormat();
  return {
    id,
    userId,
    ownerName: typeof body.ownerName === 'string' ? body.ownerName : '',
    mine: body.mine === true,
    name,
    notes: typeof body.notes === 'string' ? body.notes : '',
    status,
    audioCount,
    valuation: parseValuation(body.valuation),
    durationSeconds:
      typeof body.durationSeconds === 'number' && body.durationSeconds > 0
        ? body.durationSeconds
        : 0,
    topTopic: parseTopic(body.topTopic),
    sharedWith: sharedWith.map(parsePerson),
    createdAt,
    updatedAt,
  };
}

function casePath(id: number, rest = ''): string {
  return apiUrl(`${BASE}/${encodeURIComponent(String(id))}${rest}`);
}

function parseItems<T>(body: unknown, parse: (item: unknown) => T): T[] {
  if (!isObject(body) || !Array.isArray(body.items)) throw badFormat();
  return body.items.map(parse);
}

/**
 * Las carpetas que veo, de la más reciente a la más vieja (como las da el servidor).
 *
 * @param mine Solo las propias.
 */
export async function listCases(mine: boolean, signal?: AbortSignal): Promise<Case[]> {
  const url = mine ? `${apiUrl(BASE)}?mine=true` : apiUrl(BASE);
  return parseItems(await requestJson(url, { signal }), parseCase);
}

/**
 * Una carpeta.
 *
 * @throws {ApiError} `case_not_found` si no existe o no se puede ver.
 */
export async function getCase(id: number, signal?: AbortSignal): Promise<Case> {
  return parseCase(await requestJson(casePath(id), { signal }));
}

/** Con quién se puede compartir (las demás personas activas). */
export async function listSharePeople(signal?: AbortSignal): Promise<Person[]> {
  return parseItems(await requestJson(apiUrl(`${BASE}/people`), { signal }), parsePerson);
}

/**
 * Crea una carpeta, abierta y sin compartir.
 *
 * @throws {ApiError} `invalid_case` con el motivo (nombre vacío o largo).
 */
export async function createCase(draft: CaseDraft): Promise<Case> {
  return parseCase(
    await requestJson(apiUrl(BASE), {
      method: 'POST',
      body: { name: draft.name.trim(), notes: draft.notes.trim() },
    }),
  );
}

/**
 * Cambia el nombre, las notas y el estado (todo junto; solo la dueña).
 *
 * @throws {ApiError} `case_forbidden` si no es tuya.
 */
export async function updateCase(
  id: number,
  draft: CaseDraft & { status: CaseStatus },
): Promise<Case> {
  return parseCase(
    await requestJson(casePath(id), {
      method: 'PATCH',
      body: { name: draft.name.trim(), notes: draft.notes.trim(), status: draft.status },
    }),
  );
}

/**
 * Deja la carpeta compartida con exactamente esas personas.
 *
 * @param userIds La lista completa (vacía = con nadie).
 */
export async function shareCase(id: number, userIds: readonly number[]): Promise<Case> {
  return parseCase(
    await requestJson(casePath(id, '/shares'), {
      method: 'PUT',
      body: { userIds: [...new Set(userIds)] },
    }),
  );
}

/** Borra la carpeta; sus audios quedan sueltos. */
export async function deleteCase(id: number): Promise<void> {
  await requestJson(casePath(id), { method: 'DELETE' });
}
