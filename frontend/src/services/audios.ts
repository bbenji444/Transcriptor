/**
 * Los audios (F3): subir, listar, ver, escuchar, renombrar, mover,
 * reintentar y borrar; y su análisis (F4): nivel de interés, temas,
 * hallazgos, resumen y «Volver a analizar».
 *
 * El contrato con el servidor (`backend/app/api/v1/audios.py`), en camelCase:
 *
 * - `GET    audios/limits` → `{maxMb, maxMinutes, retentionDays, extensions}`;
 * - `POST   audios[?caseId=N]`: el cuerpo es el archivo crudo (no un
 *   formulario), con su tipo en `Content-Type` y su nombre en `X-Audio-Name`
 *   (codificado como URL) → el audio (201). Errores: 422 `unsupported_audio`,
 *   `audio_too_large` y `audio_too_long`; 409 `insufficient_credits`; 404
 *   `case_not_found`;
 * - `GET    audios?status=&caseId=&mine=true&q=&interest=&before=&limit=` →
 *   `{items, nextBefore}` (del más nuevo al más viejo; «Cargar más» pide
 *   `before=nextBefore`; `interest` se repite: `interest=high&interest=none`);
 * - `GET    audios/{id}` → `{audio, segments, analysis}` (`analysis` es
 *   `null` mientras no se analiza);
 * - `GET    audios/{id}/file` → el archivo original (acepta `Range`), para
 *   el reproductor (`audioFileUrl`);
 * - `PATCH  audios/{id}` `{name?, caseId?}` (solo quien lo subió);
 * - `POST   audios/{id}/retry` (solo uno propio que falló);
 * - `POST   audios/{id}/analyze` → el audio (202): volver a analizarlo con el
 *   diccionario de hoy (la dueña o un superusuario, y solo si ya está
 *   listo; si no, 403 o 409 `audio_not_analyzable`);
 * - `POST   audios/analyze` → `{count}` (202): lo mismo con todos los míos
 *   (a un superusuario, los de todos);
 * - `DELETE audios/{id}` → 204.
 *
 * El nombre del archivo nunca va en la dirección (queda en los registros de
 * nginx y del gateway): va en el encabezado. Tampoco se escribe en la
 * consola.
 *
 * Lo usan `hooks/useAudios.ts` y `hooks/uploadQueue.ts`. No hace: no revisa
 * el archivo contra los límites antes de subirlo (`ui/audios.ts`) ni decide
 * qué se muestra.
 */
import { apiUrl } from '../config/api';
import { badFormat, requestJson, sendFile } from './http';

/**
 * En qué va un audio: en cola, transcribiendo, separando hablantes (F7: el
 * texto ya llegó y falta saber quién dijo qué), analizando, listo o falló.
 */
export type AudioStatus = 'queued' | 'transcribing' | 'diarizing' | 'analyzing' | 'done' | 'failed';

const STATUSES: readonly string[] = [
  'queued',
  'transcribing',
  'diarizing',
  'analyzing',
  'done',
  'failed',
];

/**
 * Las etapas en que el audio sigue en la cola (`ACTIVE_STATUSES` del
 * servidor), en el orden en que avanzan.
 */
export const ACTIVE_STATUSES: readonly AudioStatus[] = [
  'queued',
  'transcribing',
  'diarizing',
  'analyzing',
];

/** El nivel de interés en palabras (`InterestLabel` del servidor). */
export type InterestLabel = 'none' | 'low' | 'medium' | 'high';

const INTEREST_LABELS: readonly string[] = ['none', 'low', 'medium', 'high'];

/** El nivel más alto de interés (`_MAX_LEVEL` de `domain/analysis.py`). */
export const MAX_INTEREST_LEVEL = 100;

/**
 * Un tema que salió en el audio. El nombre y el color se copian al
 * analizar: si el tema se borra después, el audio lo sigue mostrando.
 */
export interface TopicResult {
  /** El tema del diccionario, o `null` si ya se borró. */
  topicId: number | null;
  name: string;
  /** Uno de los colores del diccionario (`violet`, `amber`…). */
  color: string;
  /** Cuántas veces se dijo alguna de sus palabras. */
  hits: number;
  /** Cuántas palabras distintas de ese tema salieron. */
  distinct: number;
  /** Su nivel de interés, de 0 a 100. */
  score: number;
}

/** Una palabra del diccionario dicha en el audio. */
export interface Finding {
  /** El renglón de `segments` donde se dijo (su posición). */
  segment: number;
  /** Dónde empieza y termina dentro del texto de ese renglón (en letras). */
  start: number;
  end: number;
  /** El segundo del audio donde empieza ese renglón. */
  seconds: number;
  /** La palabra del diccionario («el pollo»), como está escrita allá. */
  term: string;
  /** Qué significa («Cocaína»), o vacío. */
  meaning: string;
  topicId: number | null;
  topicName: string;
  color: string;
}

/** El análisis de un audio. */
export interface AudioAnalysis {
  /** Nivel de interés de 0 a 100. */
  level: number;
  label: InterestLabel;
  summary: string;
  /** `extractivo` (sin IA) o `claude/<modelo>`, `ollama/<modelo>` (con IA). */
  summaryEngine: string;
  topics: TopicResult[];
  findings: Finding[];
  /** Cuándo se analizó (ISO 8601). */
  analyzedAt: string | null;
}

/** Un audio, como lo da la API. */
export interface Audio {
  id: number;
  userId: number;
  /** Nombre de quien lo subió. */
  ownerName: string;
  /** Si lo subió quien está viendo (solo esa persona lo cambia o lo borra). */
  mine: boolean;
  /** La carpeta donde está, o `null` si está suelto. */
  caseId: number | null;
  name: string;
  mimeType: string;
  sizeBytes: number;
  durationSeconds: number;
  status: AudioStatus;
  /** Créditos que cuesta (se cobran al terminar; si falla, no). */
  cost: number;
  /** El motor que lo transcribió (`whisper/large-v3-turbo`), o vacío. */
  engine: string;
  /** El idioma que detectó el motor (`es`), o vacío. */
  language: string;
  /** Cuántos hablantes distinguió el motor. */
  speakers: number;
  /** Por qué falló (en español, para mostrarse tal cual), o vacío. */
  error: string;
  attempts: number;
  /** Cuándo se subió (ISO 8601). */
  createdAt: string;
  /** Cuándo terminó o falló, o `null` si sigue en la cola. */
  finishedAt: string | null;
  /** Cuándo se borra el archivo (el texto se queda, ADR-0004). */
  purgeAt: string;
  /** Si el archivo todavía existe (no se ha borrado por antigüedad). */
  playable: boolean;
  /** Nivel de interés de 0 a 100, o `null` si todavía no se analiza. */
  interestLevel: number | null;
  /** El nivel en palabras, o `null` si todavía no se analiza. */
  interestLabel: InterestLabel | null;
  /** Los temas que salieron, del más alto al más bajo. */
  topics: TopicResult[];
  findingCount: number;
  /** Alguien pidió «Volver a analizar» y el trabajador todavía no lo toma. */
  analysisRequested: boolean;
}

/** Lo que dijo un hablante, con su tiempo en segundos. */
export interface Segment {
  /** Letra del hablante: «A», «B»… */
  speaker: string;
  start: number;
  end: number;
  text: string;
}

/** Un audio con su transcripción y su análisis. */
export interface AudioDetail {
  audio: Audio;
  segments: Segment[];
  /** `null` mientras no se analiza (en la cola, falló, o es de antes de la F4). */
  analysis: AudioAnalysis | null;
}

/** Lo que responde «Volver a analizar» todos. */
export interface AnalyzeAllResult {
  /** Cuántos audios quedaron pedidos. */
  count: number;
}

/** Una página de la lista. */
export interface AudioPage {
  items: Audio[];
  /** Para pedir la siguiente (`before`); `null` si ya no hay más. */
  nextBefore: number | null;
}

/** Lo que se acepta al subir. */
export interface AudioLimits {
  maxMb: number;
  maxMinutes: number;
  /** Días que se guarda el archivo (el texto se queda). */
  retentionDays: number;
  /** Extensiones aceptadas, sin punto y en minúsculas. */
  extensions: string[];
}

/** Lo que se puede pedir en la lista: «en proceso» junta las tres etapas de la cola. */
export type StatusFilter = 'active' | 'done' | 'failed';

/** Los filtros de la lista. */
export interface AudioFilters {
  /** `null` = todos. */
  status: StatusFilter | null;
  /** Solo los de esa carpeta; `null` = de cualquiera. */
  caseId: number | null;
  /** Solo los que subí yo. */
  mine: boolean;
  /** Parte del nombre; vacío = sin buscar. */
  q: string;
  /** Solo los de esos niveles de interés; sin él (o vacío), de cualquiera. */
  interest?: readonly InterestLabel[];
}

/** Lo que se cambia de un audio; lo que no venga se queda igual. */
export interface AudioPatch {
  name?: string;
  /** `null` lo saca de su carpeta. */
  caseId?: number | null;
}

/** Audios por página si no se dice otra cosa (el `limit` por defecto del servidor). */
export const PAGE_SIZE = 50;
/** Lo más que da el servidor en una página (`MAX_PAGE`). */
export const MAX_PAGE = 100;
/** Lo más largo que guarda el servidor para el nombre de un audio (`MAX_NAME_CHARS`). */
export const AUDIO_NAME_MAX_CHARS = 200;
/** Tipo que se manda si el navegador no sabe el del archivo. */
const DEFAULT_MIME = 'application/octet-stream';

const BASE = 'audios';

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function isId(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1;
}

function isCount(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0;
}

function isSeconds(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0;
}

function textOr(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback;
}

function isLevel(value: unknown): value is number {
  return isCount(value) && value <= MAX_INTEREST_LEVEL;
}

function isInterestLabel(value: unknown): value is InterestLabel {
  return typeof value === 'string' && INTEREST_LABELS.includes(value);
}

/** Un id de tema, o `null` (el tema se borró). */
function topicIdOf(value: unknown): number | null {
  if (value === null || value === undefined) return null;
  if (!isId(value)) throw badFormat();
  return value;
}

/** Una lista de la API; si no viene (un servidor de antes de la F4), vacía. */
function listOf<T>(value: unknown, parse: (item: unknown) => T): T[] {
  if (value === undefined || value === null) return [];
  if (!Array.isArray(value)) throw badFormat();
  return value.map(parse);
}

/**
 * Revisa la forma de un tema que salió en un audio.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseTopicResult(body: unknown): TopicResult {
  if (!isObject(body)) throw badFormat();
  const { name, color, hits, distinct, score } = body;
  if (typeof name !== 'string' || typeof color !== 'string') throw badFormat();
  if (!isCount(hits) || !isCount(distinct) || !isLevel(score)) throw badFormat();
  return { topicId: topicIdOf(body.topicId), name, color, hits, distinct, score };
}

/**
 * Revisa la forma de un hallazgo.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseFinding(body: unknown): Finding {
  if (!isObject(body)) throw badFormat();
  const { segment, start, end, seconds, term, topicName, color } = body;
  if (!isCount(segment) || !isCount(start) || !isCount(end)) throw badFormat();
  if (!isSeconds(seconds) || typeof term !== 'string') throw badFormat();
  if (typeof topicName !== 'string' || typeof color !== 'string') throw badFormat();
  return {
    segment,
    start,
    end,
    seconds,
    term,
    meaning: textOr(body.meaning),
    topicId: topicIdOf(body.topicId),
    topicName,
    color,
  };
}

/**
 * Revisa la forma del análisis de un audio.
 *
 * @returns El análisis, o `null` si todavía no lo hay.
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseAnalysis(body: unknown): AudioAnalysis | null {
  if (body === null || body === undefined) return null;
  if (!isObject(body)) throw badFormat();
  const { level, label, analyzedAt } = body;
  if (!isLevel(level) || !isInterestLabel(label)) throw badFormat();
  if (analyzedAt !== null && analyzedAt !== undefined && typeof analyzedAt !== 'string') {
    throw badFormat();
  }
  return {
    level,
    label,
    summary: textOr(body.summary),
    summaryEngine: textOr(body.summaryEngine),
    topics: listOf(body.topics, parseTopicResult),
    findings: listOf(body.findings, parseFinding),
    analyzedAt: analyzedAt ?? null,
  };
}

/**
 * Revisa la forma de un audio.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseAudio(body: unknown): Audio {
  if (!isObject(body)) throw badFormat();
  const { id, userId, caseId, name, status, durationSeconds, createdAt, purgeAt, finishedAt } =
    body;
  if (!isId(id) || !isId(userId) || typeof name !== 'string') throw badFormat();
  if (caseId !== null && caseId !== undefined && !isId(caseId)) throw badFormat();
  if (typeof status !== 'string' || !STATUSES.includes(status)) throw badFormat();
  if (!isSeconds(durationSeconds)) throw badFormat();
  if (typeof createdAt !== 'string' || typeof purgeAt !== 'string') throw badFormat();
  if (finishedAt !== null && finishedAt !== undefined && typeof finishedAt !== 'string') {
    throw badFormat();
  }
  return {
    id,
    userId,
    ownerName: textOr(body.ownerName),
    mine: body.mine === true,
    caseId: caseId ?? null,
    name,
    mimeType: textOr(body.mimeType),
    sizeBytes: isCount(body.sizeBytes) ? body.sizeBytes : 0,
    durationSeconds,
    status: status as AudioStatus,
    cost: isCount(body.cost) ? body.cost : 0,
    engine: textOr(body.engine),
    language: textOr(body.language),
    speakers: isCount(body.speakers) ? body.speakers : 0,
    error: textOr(body.error),
    attempts: isCount(body.attempts) ? body.attempts : 0,
    createdAt,
    finishedAt: finishedAt ?? null,
    purgeAt,
    playable: body.playable === true,
    interestLevel: isLevel(body.interestLevel) ? body.interestLevel : null,
    interestLabel: isInterestLabel(body.interestLabel) ? body.interestLabel : null,
    topics: listOf(body.topics, parseTopicResult),
    findingCount: isCount(body.findingCount) ? body.findingCount : 0,
    analysisRequested: body.analysisRequested === true,
  };
}

/**
 * Revisa la forma de un segmento de la transcripción.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseSegment(body: unknown): Segment {
  if (!isObject(body)) throw badFormat();
  const { speaker, start, end, text } = body;
  if (typeof speaker !== 'string' || typeof text !== 'string') throw badFormat();
  if (!isSeconds(start) || !isSeconds(end)) throw badFormat();
  return { speaker, start, end, text };
}

/**
 * Revisa la forma de los límites de subida.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseLimits(body: unknown): AudioLimits {
  if (!isObject(body) || !Array.isArray(body.extensions)) throw badFormat();
  const { maxMb, maxMinutes, retentionDays } = body;
  if (!isId(maxMb) || !isId(maxMinutes) || !isId(retentionDays)) throw badFormat();
  return {
    maxMb,
    maxMinutes,
    retentionDays,
    extensions: body.extensions
      .filter((ext): ext is string => typeof ext === 'string')
      .map((ext) => ext.toLowerCase()),
  };
}

function audioPath(id: number, rest = ''): string {
  return `${BASE}/${encodeURIComponent(String(id))}${rest}`;
}

/** Lo que se acepta al subir y los días que se guarda el archivo. */
export async function getAudioLimits(signal?: AbortSignal): Promise<AudioLimits> {
  return parseLimits(await requestJson(apiUrl(`${BASE}/limits`), { signal }));
}

/**
 * La dirección de la lista con sus filtros (sin nada del archivo: solo la
 * búsqueda que escribió la persona, como pide la API).
 */
export function listUrl(filters: AudioFilters, before: number | null, limit = PAGE_SIZE): string {
  const params = new URLSearchParams();
  if (filters.status) params.set('status', filters.status);
  if (filters.caseId !== null) params.set('caseId', String(filters.caseId));
  if (filters.mine) params.set('mine', 'true');
  const q = filters.q.trim();
  if (q !== '') params.set('q', q);
  for (const label of filters.interest ?? []) params.append('interest', label);
  if (before !== null) params.set('before', String(before));
  params.set('limit', String(Math.min(Math.max(1, limit), MAX_PAGE)));
  return `${apiUrl(BASE)}?${params.toString()}`;
}

/**
 * Una página de audios, del más nuevo al más viejo.
 *
 * @param filters Estado, carpeta, solo míos y búsqueda.
 * @param before El cursor (`nextBefore` de la página anterior), o `null` para la primera.
 * @param limit Cuántos por página (1 a `MAX_PAGE`).
 */
export async function listAudios(
  filters: AudioFilters,
  before: number | null,
  signal?: AbortSignal,
  limit = PAGE_SIZE,
): Promise<AudioPage> {
  const body = await requestJson(listUrl(filters, before, limit), { signal });
  if (!isObject(body) || !Array.isArray(body.items)) throw badFormat();
  const next = body.nextBefore;
  if (next !== null && next !== undefined && !isId(next)) throw badFormat();
  return { items: body.items.map(parseAudio), nextBefore: next ?? null };
}

/**
 * Un audio con su transcripción y su análisis.
 *
 * @throws {ApiError} `audio_not_found` si no existe o no se puede ver.
 */
export async function getAudio(id: number, signal?: AbortSignal): Promise<AudioDetail> {
  const body = await requestJson(apiUrl(audioPath(id)), { signal });
  if (!isObject(body) || !Array.isArray(body.segments)) throw badFormat();
  return {
    audio: parseAudio(body.audio),
    segments: body.segments.map(parseSegment),
    analysis: parseAnalysis(body.analysis),
  };
}

/**
 * La dirección del archivo para el `<audio>` (relativa a la página, como el
 * resto de la API).
 */
export function audioFileUrl(id: number): string {
  return apiUrl(audioPath(id, '/file'));
}

/**
 * Sube un audio y lo pone en la cola.
 *
 * @param file El archivo tal cual.
 * @param caseId La carpeta donde va, o `null`.
 * @param onProgress Cuánto lleva subido, de 0 a 1.
 * @param signal Para cancelar la subida.
 * @returns El audio, en cola.
 * @throws {ApiError} Con el mensaje del servidor (formato, tamaño, duración,
 *   créditos, carpeta).
 */
export async function uploadAudio(
  file: File,
  caseId: number | null,
  onProgress?: (fraction: number) => void,
  signal?: AbortSignal,
): Promise<Audio> {
  const url = caseId === null ? apiUrl(BASE) : `${apiUrl(BASE)}?caseId=${String(caseId)}`;
  const body = await sendFile(url, {
    body: file,
    headers: {
      'Content-Type': file.type === '' ? DEFAULT_MIME : file.type,
      'X-Audio-Name': encodeURIComponent(file.name),
    },
    onProgress,
    signal,
  });
  return parseAudio(body);
}

/**
 * Cambia el nombre o la carpeta de un audio propio.
 *
 * @throws {ApiError} `audio_forbidden` si no es tuyo, `case_not_found` si la
 *   carpeta no es tuya, `unsupported_audio` si el nombre pierde la extensión.
 */
export async function updateAudio(id: number, patch: AudioPatch): Promise<Audio> {
  return parseAudio(await requestJson(apiUrl(audioPath(id)), { method: 'PATCH', body: patch }));
}

/**
 * Vuelve a poner en la cola un audio propio que falló.
 *
 * @throws {ApiError} 409 si no falló o si ya no alcanzan los créditos.
 */
export async function retryAudio(id: number): Promise<Audio> {
  return parseAudio(await requestJson(apiUrl(audioPath(id, '/retry')), { method: 'POST' }));
}

/**
 * Pide volver a analizar un audio con el diccionario de hoy (no se vuelve a
 * transcribir ni se cobra). El trabajador lo toma cuando no tiene audios por
 * transcribir.
 *
 * @returns El audio, con `analysisRequested` encendido.
 * @throws {ApiError} 403 `audio_forbidden` si no es tuyo (y no eres
 *   superusuario); 409 `audio_not_analyzable` si todavía no está listo.
 */
export async function analyzeAudio(id: number): Promise<Audio> {
  return parseAudio(await requestJson(apiUrl(audioPath(id, '/analyze')), { method: 'POST' }));
}

/**
 * Pide volver a analizar todos los audios listos: los míos (a un
 * superusuario, los de todos). Sirve después de cambiar el diccionario, para
 * que las claves nuevas se marquen en los audios de antes.
 *
 * @returns Cuántos quedaron pedidos.
 */
export async function analyzeAllAudios(): Promise<AnalyzeAllResult> {
  const body = await requestJson(apiUrl(`${BASE}/analyze`), { method: 'POST' });
  if (!isObject(body) || !isCount(body.count)) throw badFormat();
  return { count: body.count };
}

/** Borra un audio propio: su archivo, su texto y su fila (queda en la bitácora). */
export async function deleteAudio(id: number): Promise<void> {
  await requestJson(apiUrl(audioPath(id)), { method: 'DELETE' });
}
