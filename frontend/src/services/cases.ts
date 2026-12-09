/**
 * Carpetas de casos (`/api/v1/cases`, F7, ADR-0003): agrupar números de un
 * caso, ver el trayecto de cada uno y seguirlo cada cierto tiempo.
 *
 * - `listCases` trae las carpetas que la persona puede ver (las suyas; el
 *   superusuario, todas, las ajenas solo para leer: `own=false`).
 * - `getCase`, `createCase`, `updateCase` (cerrar o reabrir es `status`) y
 *   `deleteCase` manejan una carpeta.
 * - `addCaseNumber` y `removeCaseNumber` agregan o quitan un número (solo
 *   el número y su etiqueta: la carpeta muestra todas sus geolocalizaciones,
 *   Benji, 04/12/2026); un número puede estar en varios casos.
 * - `searchHistoryNumbers` lee el historial propio para el desplegable de
 *   «Agregar número».
 * - `fetchTrack` trae los puntos del trayecto de un número en un periodo
 *   (`fromDate` y `toDate`, días de la Ciudad de México): las 500 más
 *   recientes, con `truncated` si había más.
 * - `renameCaseNumber` cambia la etiqueta de un número («Editar»).
 * - `getCaseView` y `saveCaseView` leen y guardan los números que la persona
 *   deja prendidos en el mapa de la carpeta (Benji, 05/12/2026, ADR-0008).
 * - `followNumber` crea la búsqueda automática que lo sigue, con lo mismo que
 *   una de «Automáticas» (`AutomaticInput`).
 * - `caseFieldErrors` reparte los 422 (`invalid_case`, `invalid_schedule`)
 *   por campo, para mostrar cada mensaje junto a lo que hay que corregir.
 *
 * El número va siempre en el **cuerpo**, nunca en la URL (especificación,
 * sección 8): por eso el trayecto y quitar un número son POST. En la URL solo
 * va el id de la carpeta.
 *
 * Lo usan los hooks de `hooks/useCases.ts`. No hace: no revisa las reglas
 * (el servidor decide) ni calcula el trayecto animado (`ui/trajectory.ts`).
 */
import { apiUrl } from '../config/api';
import {
  automaticBody,
  type AutomaticInput,
  type AutomaticLookup,
  parseAutomatic,
} from './automaticLookups';
import { ApiError, badFormat, requestJson } from './http';
import type { HistoryStatus, LookupSource } from './lookups';
import { LOOKUP_SOURCES } from './lookups';

export type CaseStatus = 'open' | 'closed';

/** Lo que se manda al crear o cambiar una carpeta. */
export interface CaseInput {
  name: string;
  notes: string;
  status: CaseStatus;
}

/** Una carpeta en la lista. */
export interface CaseSummary extends CaseInput {
  id: number;
  /** Es de quien la ve: solo así se puede cambiar. */
  own: boolean;
  /** Quién la creó; solo lo ve el superusuario (en las suyas también). */
  owner: string | null;
  ownerName: string | null;
  createdAt: string;
  updatedAt: string;
  closedAt: string | null;
  /** Sus números (10 dígitos), del más reciente al más viejo. */
  numbers: string[];
}

/** El seguimiento de un número: la búsqueda automática que lo consulta. */
export interface CaseFollow {
  automaticLookupId: number;
  times: string[];
  endsOn: string;
  isActive: boolean;
}

/** Un número dentro de la carpeta. */
export interface CaseNumber {
  query: string;
  label: string;
  /** Cuándo entró a la carpeta. */
  addedAt: string;
  /** Cuántas geolocalizaciones tiene (consultas con coordenadas), de todo su historial. */
  geos: number;
  /** Su primera geolocalización (`null` si no tiene). */
  firstAt: string | null;
  /** Su geolocalización más reciente (`null` si no tiene). */
  lastAt: string | null;
  follow: CaseFollow | null;
}

/** Una carpeta abierta, con sus números en detalle. */
export interface CaseDetail extends CaseSummary {
  entries: CaseNumber[];
}

/** Un punto del trayecto: una consulta del número. */
export interface TrackPoint {
  lookupId: number;
  /** Cuándo terminó la consulta (ISO 8601). */
  at: string;
  source: LookupSource;
  status: HistoryStatus;
  /** `null` si la compañía no dio coordenadas: sale en la línea de tiempo, sin salto. */
  lat: number | null;
  lng: number | null;
  radiusM: number | null;
  cellId: string | null;
  /** IMEI del equipo, si la compañía lo envió (Altán no lo manda). */
  imei?: string | null;
  /** Modelo que dijo la compañía, si lo envió. */
  deviceModel?: string | null;
  automatic: boolean;
}

/**
 * Cuántas consultas trae a lo más el trayecto de un número en un periodo (las
 * más recientes): el mismo `MAX_TRACK_POINTS` de `backend/app/domain/cases.py`.
 * Solo es para decirlo en pantalla; quien corta es el servidor (`truncated`).
 */
export const MAX_TRACK_POINTS = 500;

/** De qué día a qué día (`AAAA-MM-DD`, Ciudad de México; `null` = sin límite). */
export interface TrackPeriod {
  fromDate: string | null;
  toDate: string | null;
}

/** El trayecto de un número en un periodo, con su resumen. */
export interface Track extends TrackPeriod {
  query: string;
  /** En el periodo había más de `MAX_TRACK_POINTS`: van solo las más recientes. */
  truncated: boolean;
  points: TrackPoint[];
  /** Cuántos puntos tienen coordenadas. */
  located: number;
  distanceM: number;
  startedAt: string | null;
  endedAt: string | null;
  averageKmh: number | null;
}

/** Lo que regresa seguir un número: la carpeta al día y la búsqueda creada. */
export interface FollowResult {
  case: CaseDetail;
  automatic: AutomaticLookup;
}

const TRACK_STATUSES: readonly string[] = [
  'found',
  'found_without_coordinates',
  'not_found',
  'source_error',
  'cancelled',
];

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function isDate(value: unknown): value is string {
  return typeof value === 'string' && !Number.isNaN(Date.parse(value));
}

function isOptionalDate(value: unknown): value is string | null {
  return value === null || isDate(value);
}

// Un día del periodo, como lo manda y lo recibe la API.
const DAY_PATTERN = /^\d{4}-\d{2}-\d{2}$/;

function isOptionalDay(value: unknown): value is string | null {
  return value === null || (typeof value === 'string' && DAY_PATTERN.test(value));
}

function isOptionalText(value: unknown): value is string | null {
  return value === null || typeof value === 'string';
}

function isOptionalNumber(value: unknown): value is number | null {
  return value === null || (typeof value === 'number' && Number.isFinite(value));
}

function isSource(value: unknown): value is LookupSource {
  return LOOKUP_SOURCES.some((option) => option.value === value);
}

function isStatus(value: unknown): value is CaseStatus {
  return value === 'open' || value === 'closed';
}

/**
 * Revisa la forma de una carpeta de la lista.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseCaseSummary(body: unknown): CaseSummary {
  if (!isObject(body)) throw badFormat();
  const { id, name, notes, status, own, owner, ownerName, createdAt, updatedAt, closedAt } = body;
  const { numbers } = body;
  if (typeof id !== 'number' || typeof name !== 'string' || typeof notes !== 'string') {
    throw badFormat();
  }
  if (!isStatus(status) || typeof own !== 'boolean') throw badFormat();
  if (!isOptionalText(owner) || !isOptionalText(ownerName)) throw badFormat();
  if (!isDate(createdAt) || !isDate(updatedAt) || !isOptionalDate(closedAt)) throw badFormat();
  if (!Array.isArray(numbers) || !numbers.every((item) => typeof item === 'string')) {
    throw badFormat();
  }
  return {
    id,
    name,
    notes,
    status,
    own,
    owner,
    ownerName,
    createdAt,
    updatedAt,
    closedAt,
    numbers,
  };
}

function parseFollow(body: unknown): CaseFollow | null {
  if (body === null || body === undefined) return null;
  if (!isObject(body)) throw badFormat();
  const { automaticLookupId, times, endsOn, isActive } = body;
  if (typeof automaticLookupId !== 'number' || typeof endsOn !== 'string') throw badFormat();
  if (!Array.isArray(times) || !times.every((item) => typeof item === 'string')) throw badFormat();
  if (typeof isActive !== 'boolean') throw badFormat();
  return { automaticLookupId, times, endsOn, isActive };
}

function parseNumber(body: unknown): CaseNumber {
  if (!isObject(body)) throw badFormat();
  const { query, label, addedAt, geos, firstAt, lastAt, follow } = body;
  if (typeof query !== 'string' || typeof label !== 'string') throw badFormat();
  if (!isDate(addedAt) || typeof geos !== 'number') throw badFormat();
  if (!isOptionalDate(firstAt) || !isOptionalDate(lastAt)) throw badFormat();
  return { query, label, addedAt, geos, firstAt, lastAt, follow: parseFollow(follow) };
}

/**
 * Revisa la forma de una carpeta abierta.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseCase(body: unknown): CaseDetail {
  const summary = parseCaseSummary(body);
  const entries = isObject(body) ? body.entries : null;
  if (!Array.isArray(entries)) throw badFormat();
  return { ...summary, entries: entries.map(parseNumber) };
}

function parsePoint(body: unknown): TrackPoint {
  if (!isObject(body)) throw badFormat();
  const { lookupId, at, source, status, lat, lng, radiusM, cellId, automatic } = body;
  const imei = body.imei ?? null;
  const deviceModel = body.deviceModel ?? null;
  if (!isOptionalText(imei) || !isOptionalText(deviceModel)) throw badFormat();
  if (typeof lookupId !== 'number' || !isDate(at) || !isSource(source)) throw badFormat();
  if (typeof status !== 'string' || !TRACK_STATUSES.includes(status)) throw badFormat();
  if (!isOptionalNumber(lat) || !isOptionalNumber(lng) || !isOptionalNumber(radiusM)) {
    throw badFormat();
  }
  if (!isOptionalText(cellId) || typeof automatic !== 'boolean') throw badFormat();
  // Media coordenada no sirve para pintar: se toma como sin coordenadas.
  const located = lat !== null && lng !== null;
  return {
    lookupId,
    at,
    source,
    status: status as HistoryStatus,
    lat: located ? lat : null,
    lng: located ? lng : null,
    radiusM,
    cellId,
    imei,
    deviceModel,
    automatic,
  };
}

/**
 * Revisa la forma de un trayecto.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseTrack(body: unknown): Track {
  if (!isObject(body)) throw badFormat();
  const { query, fromDate, toDate, truncated, points, located, distanceM } = body;
  const { startedAt, endedAt, averageKmh } = body;
  if (typeof query !== 'string' || typeof truncated !== 'boolean') throw badFormat();
  if (!isOptionalDay(fromDate) || !isOptionalDay(toDate)) throw badFormat();
  if (!Array.isArray(points) || typeof located !== 'number' || typeof distanceM !== 'number') {
    throw badFormat();
  }
  if (!isOptionalDate(startedAt) || !isOptionalDate(endedAt) || !isOptionalNumber(averageKmh)) {
    throw badFormat();
  }
  return {
    query,
    fromDate,
    toDate,
    truncated,
    points: points.map(parsePoint),
    located,
    distanceM,
    startedAt,
    endedAt,
    averageKmh,
  };
}

const BASE = 'cases';

function caseUrl(id: number, rest = ''): string {
  return `${apiUrl(BASE)}/${encodeURIComponent(String(id))}${rest}`;
}

/** Las carpetas que la persona puede ver: primero las suyas. */
export async function listCases(signal?: AbortSignal): Promise<CaseSummary[]> {
  const body = await requestJson(apiUrl(BASE), { signal });
  if (!isObject(body) || !Array.isArray(body.items)) throw badFormat();
  return body.items.map(parseCaseSummary);
}

/** Una carpeta con sus números. */
export async function getCase(id: number, signal?: AbortSignal): Promise<CaseDetail> {
  return parseCase(await requestJson(caseUrl(id), { signal }));
}

/** Crea una carpeta propia (siempre empieza abierta). */
export async function createCase(input: CaseInput): Promise<CaseDetail> {
  return parseCase(await requestJson(apiUrl(BASE), { method: 'POST', body: bodyOf(input) }));
}

/** Cambia una carpeta propia: nombre, notas, cerrarla o reabrirla. */
export async function updateCase(id: number, input: CaseInput): Promise<CaseDetail> {
  return parseCase(await requestJson(caseUrl(id), { method: 'PUT', body: bodyOf(input) }));
}

/** Borra una carpeta propia (las consultas y las búsquedas automáticas se quedan). */
export async function deleteCase(id: number): Promise<void> {
  await requestJson(caseUrl(id), { method: 'DELETE' });
}

function bodyOf(input: CaseInput): CaseInput {
  return { name: input.name.trim(), notes: input.notes.trim(), status: input.status };
}

/**
 * Lo que se manda al agregar un número a una carpeta: el número y su
 * etiqueta. Benji, 04/12/2026: ya no se ligan consultas; la carpeta muestra
 * todas las geolocalizaciones del número, filtradas por el periodo.
 */
export interface NumberInput {
  query: string;
  label?: string;
}

/**
 * Agrega un número a una carpeta propia y abierta («Agregar número» o
 * «Agregar a caso»). Si ya estaba, el servidor solo cambia su etiqueta (si
 * se manda una).
 */
export async function addCaseNumber(id: number, input: NumberInput): Promise<CaseDetail> {
  const body = { query: input.query, label: (input.label ?? '').trim() };
  return parseCase(await requestJson(caseUrl(id, '/numbers'), { method: 'POST', body }));
}

/**
 * Cambia la etiqueta de un número de una carpeta propia y abierta (vacía la
 * quita). El número va en el cuerpo, como al quitarlo.
 */
export async function renameCaseNumber(
  id: number,
  query: string,
  label: string,
): Promise<CaseDetail> {
  return parseCase(
    await requestJson(caseUrl(id, '/numbers'), {
      method: 'PATCH',
      body: { query, label: label.trim() },
    }),
  );
}

/** Un número del historial propio que empieza con lo escrito. */
export interface HistoryNumber {
  query: string;
  /** Cuántas consultas suyas hay (sin las canceladas). */
  lookups: number;
  /** Cuántas traen coordenadas. */
  located: number;
  lastAt: string;
  /** Ya está en la carpeta. */
  inCase: boolean;
}

function parseHistoryNumber(body: unknown): HistoryNumber {
  if (!isObject(body)) throw badFormat();
  const { query, lookups, located, lastAt, inCase } = body;
  if (typeof query !== 'string' || typeof lookups !== 'number' || typeof located !== 'number') {
    throw badFormat();
  }
  if (!isDate(lastAt) || typeof inCase !== 'boolean') throw badFormat();
  return { query, lookups, located, lastAt, inCase };
}

/** El filtro «con ubicación» de las listas del historial, solo si se pide uno. */
function locatedFilter(located: boolean | null): { located?: boolean } {
  return located === null ? {} : { located };
}

/**
 * Los números del historial propio que empiezan con `prefix` (el desplegable
 * de «Agregar número»). Lo escrito va en el cuerpo, nunca en la URL.
 *
 * @param located `true`: solo los que tienen alguna consulta con ubicación;
 *   `false`: alguna sin ella; `null`: todos.
 * @throws {ApiError} `invalid_case` (422) si hay menos de 2 dígitos o más de 10.
 */
export async function searchHistoryNumbers(
  id: number,
  prefix: string,
  signal?: AbortSignal,
  located: boolean | null = null,
): Promise<HistoryNumber[]> {
  const body = await requestJson(caseUrl(id, '/history/numbers'), {
    method: 'POST',
    body: { prefix, ...locatedFilter(located) },
    signal,
  });
  if (!isObject(body) || !Array.isArray(body.items)) throw badFormat();
  return body.items.map(parseHistoryNumber);
}

/** Quita un número de la carpeta (su búsqueda automática sigue en «Automáticas»). */
export async function removeCaseNumber(id: number, query: string): Promise<CaseDetail> {
  const body = { query };
  return parseCase(await requestJson(caseUrl(id, '/numbers/remove'), { method: 'POST', body }));
}

/**
 * El trayecto de un número del caso en un periodo (Benji, 04/12/2026: el
 * filtro «Hoy · 7 días · 30 días · Todo» o «Del … al …» de arriba del
 * mapa): todas sus consultas de la dueña de la carpeta en esos días de la
 * Ciudad de México, las 500 más recientes (`truncated` si había más).
 *
 * @param period `fromDate` y `toDate` (`AAAA-MM-DD`, los dos inclusive;
 *   `null` = sin límite de ese lado).
 * @throws {ApiError} `invalid_case` (422) si `fromDate` va después de `toDate`.
 */
export async function fetchTrack(
  id: number,
  query: string,
  period: TrackPeriod,
  signal?: AbortSignal,
): Promise<Track> {
  const body = { query, fromDate: period.fromDate, toDate: period.toDate };
  return parseTrack(await requestJson(caseUrl(id, '/track'), { method: 'POST', body, signal }));
}

/**
 * Sigue un número con una búsqueda automática (F6), armada con el mismo
 * formulario de «Automáticas».
 *
 * @throws {ApiError} `invalid_case` o `invalid_schedule` (422) si no cumple
 *   las reglas; sus problemas por campo salen con `caseFieldErrors`.
 */
export async function followNumber(id: number, input: AutomaticInput): Promise<FollowResult> {
  const body = await requestJson(caseUrl(id, '/follow'), {
    method: 'POST',
    body: automaticBody(input),
  });
  if (!isObject(body)) throw badFormat();
  return { case: parseCase(body.case), automatic: parseAutomatic(body.automatic) };
}

/**
 * Los números que la persona dejó prendidos en el mapa de una carpeta y su
 * principal (Benji, 05/12/2026). Es de cada persona: el superusuario guarda
 * la suya en las carpetas ajenas sin cambiar la de la dueña (ADR-0008).
 */
export interface CaseView {
  /** Los prendidos que siguen en la carpeta; vacía = nunca se guardó. */
  shown: string[];
  /** El principal (el que sigue la cámara); `null` si no se guardó. */
  watching: string | null;
}

/**
 * Revisa la forma de una vista guardada.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseCaseView(body: unknown): CaseView {
  if (!isObject(body)) throw badFormat();
  const { shown, watching } = body;
  if (!Array.isArray(shown) || !shown.every((item) => typeof item === 'string')) {
    throw badFormat();
  }
  if (!isOptionalText(watching)) throw badFormat();
  return { shown, watching };
}

/** La vista guardada de la carpeta (los números van en la respuesta, no en la URL). */
export async function getCaseView(id: number, signal?: AbortSignal): Promise<CaseView> {
  return parseCaseView(await requestJson(caseUrl(id, '/view'), { signal }));
}

/**
 * Reemplaza la vista guardada de la carpeta; responde cómo quedó (sin los
 * números que ya no están). No cambia la carpeta ni va a la bitácora.
 */
export async function saveCaseView(id: number, view: CaseView): Promise<CaseView> {
  const body = { shown: view.shown, watching: view.watching };
  return parseCaseView(await requestJson(caseUrl(id, '/view'), { method: 'PUT', body }));
}

/** Los mensajes del servidor por campo (`name`, `query`, `everyMinutes`…). */
export type CaseFieldErrors = Partial<Record<string, string[]>>;

const FIELD_ERROR_CODES: readonly string[] = ['invalid_case', 'invalid_schedule'];

/**
 * Reparte un 422 de reglas por campo (`details.problemas`).
 *
 * @example caseFieldErrors(error) // { name: ['Escribe el nombre del caso.'] }
 * @returns Vacío si el error no es de reglas (red, permisos…).
 */
export function caseFieldErrors(error: unknown): CaseFieldErrors {
  if (!(error instanceof ApiError) || !FIELD_ERROR_CODES.includes(error.code)) return {};
  const problems = error.details.problemas;
  const result: CaseFieldErrors = {};
  if (!Array.isArray(problems)) return result;
  for (const problem of problems as { campo?: unknown; mensaje?: unknown }[]) {
    if (typeof problem.campo !== 'string' || typeof problem.mensaje !== 'string') continue;
    (result[problem.campo] ??= []).push(problem.mensaje);
  }
  return result;
}
