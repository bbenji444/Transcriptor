/**
 * Los audios (F3): subir, listar, ver, escuchar, renombrar, mover,
 * reintentar y borrar; y su análisis (F4): nivel de interés, temas,
 * hallazgos, resumen y «Volver a analizar».
 *
 * El contrato con el servidor (`backend/app/api/v1/audios.py`), en camelCase:
 *
 * - `GET    audios/limits` → `{maxMb, maxMinutes, retentionDays, extensions, engine,
 *   separatesSpeakers}`;
 * - `POST   audios[?caseId=N]`: el cuerpo es el archivo crudo (no un
 *   formulario), con su tipo en `Content-Type` y su nombre en `X-Audio-Name`
 *   (codificado como URL) → el audio (201). Errores: 422 `unsupported_audio`,
 *   `audio_too_large` y `audio_too_long`; 409 `insufficient_credits`; 404
 *   `case_not_found`;
 * - `GET    audios?status=&caseId=&mine=true&q=&interest=&valuation=&before=&limit=` →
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
 * - `POST   audios/{id}/retranscribe` → el audio (202): volver a
 *   transcribirlo con el motor de hoy (F7; la dueña o un superusuario, y
 *   solo si está listo y tiene su archivo; si no, 403 o 409);
 * - `DELETE audios/{id}` → 204;
 * - `PATCH  audios/{id}/segments/{position}` `{text?, speaker?, baseText, baseSpeaker}` →
 *   el renglón corregido a mano (F7, parte 2; `position` desde 0). Errores:
 *   403 `audio_forbidden`, 404 `audio_not_found` o `segment_not_found`, 409
 *   `audio_busy` o `segment_changed` (con `details.current_text` y
 *   `details.current_speaker`: lo que dice ahora), 422 si el texto o el
 *   hablante no sirven;
 * - `POST   audios/{id}/segments/{position}/restore` → el renglón con lo que
 *   escribió la máquina (mismas respuestas);
 * - `POST   audios/{id}/speakers/merge` `{from, into}` → `{lines, positions,
 *   detail}`: todos los renglones de una letra pasan a otra, como
 *   correcciones a mano (F7, parte 2; ADR-0008); `detail` es el audio como
 *   quedó, igual que `GET audios/{id}`. Errores: 403, 404, 409 `audio_busy` o
 *   `speakers_changed` (alguien más movió renglones a la vez; no cambió
 *   nada), 422 `invalid_speaker` o `same_speaker`;
 * - `POST   audios/{id}/speakers/split` `{letter}` → lo mismo: los renglones
 *   que la máquina dio a esa letra y hoy hablan con otra regresan a ella
 *   (solo el hablante; `lines` 0 si no había nada que regresar).
 * - `PUT    audios/{id}/speakers/{letter}/name` `{name}` → `{speakerNames}`:
 *   el nombre de un participante (16/12/2026); vacío se lo quita. Errores:
 *   403, 404, 409 `audio_busy`, 422 `invalid_speaker` o `invalid_speaker_name`.
 *   El detalle trae `speakerNames` (en `AudioDetail`).
 *
 * F7, parte 2: cada renglón del detalle dice si se corrigió a mano (`edited`,
 * `editedBy`, `editedAt`, `originalText`, `originalSpeaker`) y el audio del
 * detalle trae `editedSegments` y `canEdit` (van en `AudioDetail`: la lista
 * no los trae).
 *
 * F7: el detalle trae `audio.subject`, `audio.category`, `audio.aiLevel`, `audio.redoPending`,
 * las palabras dudosas de cada renglón (`segments[].doubts`) y lo que dijo
 * la IA (`analysis.insight`); los límites traen el motor de hoy (`engine`).
 * Lo de la IA se lee con tolerancia (`parseInsight`): un dato raro se salta.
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
import { ApiError, badFormat, requestJson, sendFile } from './http';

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
  /**
   * Lo que dijo la IA (F7, `SUMMARIZER=openai`), ya aterrizado en el
   * servidor; `null` si el análisis no usó IA o la respuesta no se pudo leer.
   */
  insight: AiInsight | null;
}

/** La categoría de delito que propone la IA (`CrimeCategory` del servidor). */
export type CrimeCategory =
  | 'drug_trafficking'
  | 'extortion_kidnapping'
  | 'homicide_weapons'
  | 'laundering_fraud'
  | 'fuel_theft'
  | 'human_trafficking'
  | 'corruption'
  | 'other_crime'
  | 'none';

/** Las categorías, en el orden del servidor (`domain/insight.py`). */
export const CRIME_CATEGORIES: readonly CrimeCategory[] = [
  'drug_trafficking',
  'extortion_kidnapping',
  'homicide_weapons',
  'laundering_fraud',
  'fuel_theft',
  'human_trafficking',
  'corruption',
  'other_crime',
  'none',
];

/** Qué papel tiene un hablante en la llamada (`SpeakerRole` del servidor). */
export type SpeakerRole = 'caller' | 'callee' | 'participant' | 'unknown';

const SPEAKER_ROLES: readonly string[] = ['caller', 'callee', 'participant', 'unknown'];

/** Qué tan segura está la IA (`Confidence` del servidor). */
export type Confidence = 'high' | 'medium' | 'low';

const CONFIDENCES: readonly string[] = ['high', 'medium', 'low'];

/**
 * Una palabra que el motor escribió con poca seguridad (F7). Las posiciones
 * van en letras de Python dentro del texto de su segmento, como los
 * hallazgos.
 */
export interface Doubt {
  start: number;
  /** Dónde termina (sin incluirla). */
  end: number;
  /** Qué tan seguro estaba el motor, de 0 a 1. */
  probability: number;
}

/** La cita que respalda un dato de la IA (está tal cual en el texto). */
export interface Evidence {
  /** El renglón de `segments` (su posición, desde 0). */
  segment: number;
  /** El segundo del audio donde empieza ese renglón. */
  seconds: number;
  quote: string;
}

/** Lo que la IA dice de un hablante. */
export interface SpeakerProfile {
  /** La letra del hablante («A»). */
  label: string;
  role: SpeakerRole;
  description: string;
  /** El apodo con que lo llaman, o `null`. */
  alias: string | null;
  aliasConfidence: Confidence;
  evidence: Evidence | null;
  /**
   * Otra letra que, según la IA, posiblemente es la misma voz (el motor la
   * partió); `null` si no, o si el análisis es de antes del 14/12/2026.
   */
  sameAs: string | null;
}

/** Un tema de interés (o una posible clave) que encontró la IA. */
export interface AiTopic {
  category: CrimeCategory;
  term: string;
  meaning: string;
  confidence: Confidence;
  evidence: Evidence;
}

/** Un lugar o una hora que se menciona en la llamada. */
export interface Mention {
  text: string;
  segment: number;
  seconds: number;
}

/** El análisis de la IA (F7): una sola respuesta de OpenAI, aterrizada en el servidor. */
export interface AiInsight {
  /** El tema de la conversación: un título corto y de qué trata. */
  subject: { title: string; description: string };
  category: CrimeCategory;
  /** La valoración propia de la IA, aparte del nivel del diccionario. */
  aiLevel: InterestLabel;
  aiLevelReason: string;
  speakers: SpeakerProfile[];
  topics: AiTopic[];
  /** Posibles claves que no están en el diccionario (no se agregan solas). */
  codeSuggestions: AiTopic[];
  places: Mention[];
  times: Mention[];
  /** Cuántos datos de la IA se descartaron por no estar en el texto. */
  discarded: number;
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
  /** El título del tema que dio la IA (F7), o vacío. */
  subject: string;
  /** La categoría que dio la IA (F7), o `null`. */
  category: CrimeCategory | null;
  /** La valoración que dio la IA (F7), o `null` sin análisis de la IA. */
  aiLevel: InterestLabel | null;
  /** Alguien pidió «Volver a transcribir» y todavía no termina (F7). */
  redoPending: boolean;
}

/** Lo que dijo un hablante, con su tiempo en segundos. */
export interface Segment {
  /** Letra del hablante: «A», «B»… */
  speaker: string;
  start: number;
  end: number;
  text: string;
  /** Las palabras dudosas de este renglón (F7); vacío si el motor no las da. */
  doubts: Doubt[];
  /**
   * Si una persona lo corrigió a mano (F7, parte 2). `text` y `speaker` son
   * siempre lo vigente; lo que escribió la máquina va en `originalText` y
   * `originalSpeaker` (los dos `null` si no se corrigió).
   */
  edited: boolean;
  /** El nombre de quien lo corrigió la última vez, o `null`. */
  editedBy: string | null;
  /** Cuándo (ISO 8601), o `null`. */
  editedAt: string | null;
  originalText: string | null;
  originalSpeaker: string | null;
  /**
   * La última vez que una persona cambió su texto o su hablante (ISO 8601),
   * también al restaurar; `null` si nunca. Si es posterior al análisis, sus
   * hallazgos son del texto de antes y no se resaltan.
   */
  changedAt: string | null;
  /**
   * Cuántas uniones a mano lleva (F8, ADR-0009): 0 si es un renglón de la
   * máquina; con 1 o más se puede «Separar» (deshace la última).
   */
  joined: number;
}

/** Lo de la corrección a mano de un renglón que nunca se corrigió, cambió ni unió. */
export const NOT_EDITED = {
  edited: false,
  editedBy: null,
  editedAt: null,
  originalText: null,
  originalSpeaker: null,
  changedAt: null,
  joined: 0,
} as const satisfies Pick<
  Segment,
  'edited' | 'editedBy' | 'editedAt' | 'originalText' | 'originalSpeaker' | 'changedAt' | 'joined'
>;

/** Un audio con su transcripción y su análisis. */
export interface AudioDetail {
  audio: Audio;
  segments: Segment[];
  /** `null` mientras no se analiza (en la cola, falló, o es de antes de la F4). */
  analysis: AudioAnalysis | null;
  /** Cuántos renglones se corrigieron a mano (se pierden al volver a transcribir). */
  editedSegments: number;
  /** Cuántos renglones llevan una unión a mano (F8; también se pierden al volver a transcribir). */
  joinedSegments: number;
  /**
   * Si quien lo ve puede corregirlo ahora: es su dueña o un superusuario y
   * el audio está listo (sin «Volver a transcribir» pendiente).
   */
  canEdit: boolean;
  /** El nombre que la persona le puso a cada letra («A» → «Juan Pérez»); solo las que tienen. */
  speakerNames: Record<string, string>;
}

/** Lo que se corrige de un renglón; lo que no venga se queda igual. */
export interface SegmentEditInput {
  text?: string;
  /** La letra del hablante: uno del audio o la siguiente libre. */
  speaker?: string;
  /**
   * El texto y el hablante que la persona tenía en pantalla al empezar: si
   * cualquiera de los dos ya es otro, el servidor responde `segment_changed`
   * (choque optimista; así un cambio de hablante tampoco pisa otro).
   */
  baseText: string;
  baseSpeaker: string;
}

/** Un renglón después de corregirlo o restaurarlo. */
export interface CorrectedSegment {
  /** Su número, desde 0. */
  position: number;
  segment: Segment;
  /** Si el análisis quedó pedido para rehacerse con el texto nuevo. */
  analysisPending: boolean;
}

/** Lo que responde unir o separar letras (F7, parte 2; ADR-0008). */
export interface SpeakersChanged {
  /** Cuántos renglones cambiaron de letra (0 si no había nada que separar). */
  lines: number;
  /** Cuáles (desde 0). */
  positions: number[];
  /** El audio como quedó, igual que `getAudio`. */
  detail: AudioDetail;
}

/** Lo que responde unir un renglón con el siguiente o separarlo (F8, ADR-0009). */
export interface SegmentsJoined {
  /** El renglón unido, o el primero de los dos que regresaron (desde 0). */
  position: number;
  /** El audio como quedó, igual que `getAudio`. */
  detail: AudioDetail;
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
  /**
   * El motor que transcribe hoy (F7): `openai/gpt-transcribe+…`,
   * `whisper/large-v3-turbo`…, o vacío si el servidor no lo dice.
   */
  engine: string;
  /**
   * Si ese motor separa hablantes (Whisper y el de prueba no), o `null` si
   * el servidor no lo dice: «Volver a transcribir» no lo promete en falso.
   */
  separatesSpeakers: boolean | null;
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
  /** F9: solo los de esas valoraciones; sin él (o vacío), de cualquiera. */
  valuation?: readonly InterestLabel[];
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

function isCategory(value: unknown): value is CrimeCategory {
  return typeof value === 'string' && (CRIME_CATEGORIES as readonly string[]).includes(value);
}

function isRole(value: unknown): value is SpeakerRole {
  return typeof value === 'string' && SPEAKER_ROLES.includes(value);
}

function isConfidence(value: unknown): value is Confidence {
  return typeof value === 'string' && CONFIDENCES.includes(value);
}

/**
 * Una lista que viene de la IA: lo que no tenga la forma esperada se salta
 * en lugar de romper todo el audio (`parse` devuelve `null`); si no es una
 * lista, queda vacía.
 */
function tolerantList<T>(value: unknown, parse: (item: unknown) => T | null): T[] {
  if (!Array.isArray(value)) return [];
  const items: T[] = [];
  for (const item of value) {
    const parsed = parse(item);
    if (parsed !== null) items.push(parsed);
  }
  return items;
}

/** Una cita de la IA, o `null` si no tiene la forma esperada. */
function parseEvidence(body: unknown): Evidence | null {
  if (!isObject(body)) return null;
  const { segment, seconds, quote } = body;
  if (!isCount(segment) || !isSeconds(seconds) || typeof quote !== 'string') return null;
  return { segment, seconds, quote };
}

/** Un lugar o una hora mencionados, o `null` si no tiene la forma esperada. */
function parseMention(body: unknown): Mention | null {
  if (!isObject(body)) return null;
  const { text, segment, seconds } = body;
  if (typeof text !== 'string' || text === '' || !isCount(segment) || !isSeconds(seconds)) {
    return null;
  }
  return { text, segment, seconds };
}

/**
 * Un tema de la IA, o `null` si no tiene la forma esperada (una categoría o
 * una confianza que no se conoce, o sin cita: sin cita no se puede revisar).
 */
function parseAiTopic(body: unknown): AiTopic | null {
  if (!isObject(body)) return null;
  const { category, term, confidence } = body;
  if (!isCategory(category) || typeof term !== 'string' || term === '') return null;
  if (!isConfidence(confidence)) return null;
  const evidence = parseEvidence(body.evidence);
  if (evidence === null) return null;
  return { category, term, meaning: textOr(body.meaning), confidence, evidence };
}

/** Lo que la IA dice de un hablante, o `null` si no tiene la forma esperada. */
function parseSpeakerProfile(body: unknown): SpeakerProfile | null {
  if (!isObject(body)) return null;
  const { label, role, aliasConfidence } = body;
  if (typeof label !== 'string' || label === '') return null;
  if (!isRole(role) || !isConfidence(aliasConfidence)) return null;
  const alias = typeof body.alias === 'string' && body.alias !== '' ? body.alias : null;
  const sameAs = typeof body.sameAs === 'string' && body.sameAs !== '' ? body.sameAs : null;
  return {
    label,
    role,
    description: textOr(body.description),
    alias,
    aliasConfidence,
    // Una cita rota no tumba al hablante: solo se queda sin cita.
    evidence: parseEvidence(body.evidence),
    sameAs,
  };
}

/**
 * Revisa la forma del análisis de la IA (F7). Es tolerante a propósito: los
 * datos los escribió una IA, y un elemento raro no debe dejar al audio sin
 * abrir.
 *
 * - Si no es un objeto, o le falta `subject` o `category`: `null`.
 * - Un elemento de una lista con mala forma (o con un valor que no se
 *   conoce) se salta.
 * - Una categoría de arriba que no se conoce queda como `other_crime`; una
 *   valoración que no se conoce, como `none`.
 *
 * @returns El análisis de la IA, o `null` si no lo hay o no se puede leer.
 */
export function parseInsight(body: unknown): AiInsight | null {
  if (!isObject(body) || !isObject(body.subject)) return null;
  const { category, aiLevel, discarded } = body;
  if (category === undefined || category === null) return null;
  return {
    subject: { title: textOr(body.subject.title), description: textOr(body.subject.description) },
    category: isCategory(category) ? category : 'other_crime',
    aiLevel: isInterestLabel(aiLevel) ? aiLevel : 'none',
    aiLevelReason: textOr(body.aiLevelReason),
    speakers: tolerantList(body.speakers, parseSpeakerProfile),
    topics: tolerantList(body.topics, parseAiTopic),
    codeSuggestions: tolerantList(body.codeSuggestions, parseAiTopic),
    places: tolerantList(body.places, parseMention),
    times: tolerantList(body.times, parseMention),
    discarded: isCount(discarded) ? discarded : 0,
  };
}

/**
 * Revisa la forma de una palabra dudosa (F7). Tolerante: una que no cuadra
 * se ignora (solo es una ayuda para revisar).
 *
 * @returns La duda, o `null` si no tiene la forma esperada.
 */
export function parseDoubt(body: unknown): Doubt | null {
  if (!isObject(body)) return null;
  const { start, end, probability } = body;
  if (!isCount(start) || !isCount(end) || end <= start) return null;
  if (typeof probability !== 'number' || !(probability >= 0 && probability <= 1)) return null;
  return { start, end, probability };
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
    insight: parseInsight(body.insight),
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
    subject: textOr(body.subject),
    category: isCategory(body.category) ? body.category : null,
    aiLevel: isInterestLabel(body.aiLevel) ? body.aiLevel : null,
    redoPending: body.redoPending === true,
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
  // Un servidor de antes de la F7 no manda `doubts`: queda vacío.
  const doubts = tolerantList(body.doubts, parseDoubt);
  // Ni la corrección a mano (F7, parte 2): queda como no corregido.
  const changedAt = typeof body.changedAt === 'string' ? body.changedAt : null;
  // Ni las uniones (F8): queda como un renglón sin unir.
  const joined = isCount(body.joined) ? body.joined : 0;
  if (body.edited !== true) {
    return { speaker, start, end, text, doubts, ...NOT_EDITED, changedAt, joined };
  }
  const { editedAt } = body;
  return {
    speaker,
    start,
    end,
    text,
    doubts,
    changedAt,
    joined,
    edited: true,
    editedBy: textOr(body.editedBy) || null,
    editedAt: typeof editedAt === 'string' ? editedAt : null,
    originalText: typeof body.originalText === 'string' ? body.originalText : null,
    originalSpeaker: typeof body.originalSpeaker === 'string' ? body.originalSpeaker : null,
  };
}

/**
 * Revisa la forma de un renglón corregido o restaurado (F7, parte 2).
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseCorrectedSegment(body: unknown): CorrectedSegment {
  if (!isObject(body) || !isCount(body.position)) throw badFormat();
  return {
    position: body.position,
    segment: parseSegment(body),
    analysisPending: body.analysisPending === true,
  };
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
    engine: textOr(body.engine),
    separatesSpeakers: typeof body.separatesSpeakers === 'boolean' ? body.separatesSpeakers : null,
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
  for (const label of filters.valuation ?? []) params.append('valuation', label);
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
 * Revisa la forma de un audio con su transcripción y su análisis (`GET
 * audios/{id}` y el `detail` de unir o separar letras).
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseAudioDetail(body: unknown): AudioDetail {
  if (!isObject(body) || !Array.isArray(body.segments)) throw badFormat();
  // Lo de la corrección a mano viene en el audio del detalle (F7, parte 2);
  // un servidor de antes no lo manda: sin correcciones y sin lápiz.
  const raw = isObject(body.audio) ? body.audio : {};
  return {
    audio: parseAudio(body.audio),
    segments: body.segments.map(parseSegment),
    analysis: parseAnalysis(body.analysis),
    editedSegments: isCount(raw.editedSegments) ? raw.editedSegments : 0,
    joinedSegments: isCount(raw.joinedSegments) ? raw.joinedSegments : 0,
    canEdit: raw.canEdit === true,
    speakerNames: parseSpeakerNames(raw.speakerNames),
  };
}

/** Los nombres de los participantes; lo que no sea texto se ignora (un servidor de antes no los manda). */
function parseSpeakerNames(raw: unknown): Record<string, string> {
  if (!isObject(raw)) return {};
  const names: Record<string, string> = {};
  for (const [letter, name] of Object.entries(raw)) {
    if (typeof name === 'string' && name !== '') names[letter] = name;
  }
  return names;
}

/**
 * Le pone (o le quita, con `name` vacío) el nombre a un participante.
 *
 * @param letter La letra («A»).
 * @param name El nombre («Juan Pérez»); vacío se lo quita.
 * @returns Los nombres de todas las letras, como quedaron.
 * @throws {ApiError} 403, 404, 409 `audio_busy`, 422 `invalid_speaker` o `invalid_speaker_name`.
 */
export async function nameSpeaker(
  id: number,
  letter: string,
  name: string,
): Promise<Record<string, string>> {
  const body = await requestJson(
    apiUrl(audioPath(id, `/speakers/${encodeURIComponent(letter)}/name`)),
    { method: 'PUT', body: { name } },
  );
  if (!isObject(body)) throw badFormat();
  return parseSpeakerNames(body.speakerNames);
}

/**
 * Un audio con su transcripción y su análisis.
 *
 * @throws {ApiError} `audio_not_found` si no existe o no se puede ver.
 */
export async function getAudio(id: number, signal?: AbortSignal): Promise<AudioDetail> {
  return parseAudioDetail(await requestJson(apiUrl(audioPath(id)), { signal }));
}

/**
 * Revisa la forma de lo que responde unir o separar letras.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseSpeakersChanged(body: unknown): SpeakersChanged {
  if (!isObject(body) || !isCount(body.lines) || !Array.isArray(body.positions)) {
    throw badFormat();
  }
  const positions: unknown[] = body.positions;
  if (!positions.every(isCount)) throw badFormat();
  return { lines: body.lines, positions, detail: parseAudioDetail(body.detail) };
}

/**
 * Une dos letras de hablante (F7, parte 2; ADR-0008): todos los renglones de
 * `from` pasan a `into` como correcciones a mano (cada uno conserva su
 * original) y el análisis se rehace. Las letras no se vuelven a nombrar.
 *
 * @param id El audio.
 * @param from La letra que se va («C»).
 * @param into La que se queda («A»).
 * @returns Cuántos y cuáles renglones cambiaron, y el audio como quedó.
 * @throws {ApiError} 409 `speakers_changed` si alguien más movió renglones a
 *   la vez (no cambió nada) o `audio_busy`; 403 si no es tuyo; 404 si no
 *   existe; 422 `invalid_speaker` o `same_speaker`.
 */
export async function mergeSpeakers(
  id: number,
  from: string,
  into: string,
): Promise<SpeakersChanged> {
  const body = await requestJson(apiUrl(audioPath(id, '/speakers/merge')), {
    method: 'POST',
    body: { from, into },
  });
  return parseSpeakersChanged(body);
}

/**
 * Separa otra vez una letra unida: los renglones que la máquina le dio y hoy
 * hablan con otra regresan a ella. Solo cambia el hablante: una corrección
 * del texto se queda.
 *
 * @param letter La letra de la máquina («C»).
 * @returns Lo mismo que `mergeSpeakers` (`lines` 0 si no había nada que regresar).
 * @throws {ApiError} Las mismas que `mergeSpeakers`, salvo `same_speaker`.
 */
export async function splitSpeaker(id: number, letter: string): Promise<SpeakersChanged> {
  const body = await requestJson(apiUrl(audioPath(id, '/speakers/split')), {
    method: 'POST',
    body: { letter },
  });
  return parseSpeakersChanged(body);
}

function segmentPath(id: number, position: number, rest = ''): string {
  return audioPath(id, `/segments/${encodeURIComponent(String(position))}${rest}`);
}

/**
 * Corrige a mano el texto o el hablante de un renglón (F7, parte 2). Lo que
 * escribió la máquina se conserva en el servidor y el análisis se rehace.
 *
 * @param id El audio.
 * @param position El renglón (desde 0).
 * @param input Lo que cambia y el texto y el hablante que había en pantalla
 *   (`baseText`, `baseSpeaker`).
 * @returns El renglón como quedó.
 * @throws {ApiError} 409 `segment_changed` si alguien más lo cambió (en
 *   `details.current_text` lo que dice ahora) o `audio_busy` si el audio no
 *   está listo; 403 si no es tuyo; 404 si no existe; 422 si el texto o el
 *   hablante no sirven.
 */
export async function editSegment(
  id: number,
  position: number,
  input: SegmentEditInput,
): Promise<CorrectedSegment> {
  const body = await requestJson(apiUrl(segmentPath(id, position)), {
    method: 'PATCH',
    body: input,
  });
  return parseCorrectedSegment(body);
}

/**
 * Regresa un renglón corregido a lo que escribió la máquina (F7, parte 2).
 *
 * @returns El renglón como quedó (igual, si no estaba corregido).
 * @throws {ApiError} Las mismas que `editSegment`, salvo `segment_changed`.
 */
export async function restoreSegment(id: number, position: number): Promise<CorrectedSegment> {
  const body = await requestJson(apiUrl(segmentPath(id, position, '/restore')), {
    method: 'POST',
  });
  return parseCorrectedSegment(body);
}

/**
 * Revisa la forma de lo que responde unir o separar renglones.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseSegmentsJoined(body: unknown): SegmentsJoined {
  if (!isObject(body) || !isCount(body.position)) throw badFormat();
  return { position: body.position, detail: parseAudioDetail(body.detail) };
}

/**
 * Une un renglón con el que le sigue (F8, ADR-0009): queda uno solo, con el
 * hablante del primero y el texto de los dos; lo de antes se conserva en el
 * servidor y el análisis se rehace.
 *
 * @param id El audio.
 * @param position El primero de los dos (desde 0).
 * @param baseText Lo que decía en pantalla ese renglón.
 * @param nextBaseText Lo que decía el siguiente.
 * @returns El renglón unido y el audio como quedó.
 * @throws {ApiError} 409 `segments_changed` si alguno ya dice otra cosa (no
 *   cambió nada) o `audio_busy`; 403 si no es tuyo; 404 si no existe; 422
 *   `no_next_segment` si es el último.
 */
export async function joinSegment(
  id: number,
  position: number,
  baseText: string,
  nextBaseText: string,
): Promise<SegmentsJoined> {
  const body = await requestJson(apiUrl(segmentPath(id, position, '/join')), {
    method: 'POST',
    body: { baseText, nextBaseText },
  });
  return parseSegmentsJoined(body);
}

/**
 * Separa un renglón unido (F8): deshace su última unión y los dos renglones
 * regresan como estaban antes de unirlos.
 *
 * @param baseText Lo que dice en pantalla el renglón unido.
 * @throws {ApiError} Las mismas que `joinSegment`; 422 `segment_not_joined`
 *   si no estaba unido.
 */
export async function unjoinSegment(
  id: number,
  position: number,
  baseText: string,
): Promise<SegmentsJoined> {
  const body = await requestJson(apiUrl(segmentPath(id, position, '/unjoin')), {
    method: 'POST',
    body: { baseText },
  });
  return parseSegmentsJoined(body);
}

/**
 * Lo que dice ahora un renglón que alguien más cambió mientras se corregía
 * (`segment_changed`), o `null` si el error es otro.
 */
export function changedSegment(error: unknown): { text: string; speaker: string | null } | null {
  if (!(error instanceof ApiError) || error.code !== 'segment_changed') return null;
  const { current_text: text, current_speaker: speaker } = error.details;
  if (typeof text !== 'string') return null;
  return { text, speaker: typeof speaker === 'string' ? speaker : null };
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
 * Pide volver a transcribir un audio listo con el motor de hoy (F7), y luego
 * volver a analizarlo. A la dueña se le cobra como un audio nuevo; a un
 * superusuario, en un audio ajeno, no. Si falla, se queda la transcripción
 * de antes y no se cobra.
 *
 * @returns El audio, otra vez en la cola y con `redoPending` encendido (202).
 * @throws {ApiError} 403 `audio_forbidden` si no es tuyo (y no eres
 *   superusuario); 404 `audio_not_found`; 409 `audio_not_retranscribable`
 *   si no está listo, `audio_file_gone` si ya se borró su archivo, o
 *   `insufficient_credits`.
 */
export async function retranscribeAudio(id: number): Promise<Audio> {
  return parseAudio(await requestJson(apiUrl(audioPath(id, '/retranscribe')), { method: 'POST' }));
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
