/**
 * Créditos de consulta (Benji, 07/12/2026: «cada consulta se va a hacer que
 * se gaste un crédito»). Lo que decidió Benji:
 *
 * - gastan crédito las consultas que respondieron (con o sin ubicación); un
 *   error de la compañía o una cancelada no gastan;
 * - cada compañía tiene su **precio** por consulta, que ponen los
 *   superusuarios (Telcel y Altán arrancan en 1) y se pueden agregar otras
 *   («por si en el futuro yo quiero tener AT&T»): quedan «sin conectar»
 *   hasta que el servicio interno las consulte;
 * - los superusuarios tienen créditos ilimitados (`balance: null`);
 * - una persona nueva empieza en 0: un superusuario le asigna los créditos;
 * - para tener más, la persona pide un paquete (`requestCredits`) y un
 *   superusuario aprueba o rechaza la solicitud en «Accesos → Créditos»; el
 *   pago es por fuera;
 * - sin créditos no deja buscar (la pantalla avisa y ofrece pedir más); sus
 *   automáticas se saltan la corrida.
 *
 * El contrato con el servidor (`backend/app/api/v1/credits.py`):
 *
 * - `GET  /credits/me` → `{balance, unlimited, requests[]}`;
 * - `POST /credits/requests` `{amount, note}` → la solicitud (201);
 * - `GET  /credits/prices` → `{items: [{code, name, cost, connected}]}` (todos);
 * - `GET  /credits/requests` (superusuario) → `{items[]}` (todas, pendientes primero);
 * - `POST /credits/requests/{id}/approve` y `/reject` (superusuario) → la solicitud;
 * - `GET  /credits/users` (superusuario) → `{items: [{userId, balance}]}`;
 * - `PUT  /credits/users/{id}` (superusuario) `{balance}` → `{userId, balance}`;
 * - `POST /credits/users/{id}/top-up` (superusuario) `{amount}` → `{userId, balance}`;
 * - `POST /credits/prices` (superusuario) `{name, cost}` → la compañía (201);
 * - `PUT  /credits/prices/{code}` (superusuario) `{cost}` → la compañía;
 * - `DELETE /credits/prices/{code}` (superusuario, solo sin conectar) → 204.
 *
 * Mientras el servidor responda 404 (no tiene estas rutas), todo corre en
 * **modo demostración**: en la memoria de la pestaña, con datos de ejemplo, y
 * la pantalla lo dice (`demo: true`). Al recargar se pierde.
 *
 * Lo usan los hooks de `hooks/useCredits.ts`. No hace: no cobra ni revisa el
 * saldo antes de una consulta (eso lo hará el servidor).
 */
import { apiUrl } from '../config/api';
import type { Role } from './auth';
import { ApiError, badFormat, requestJson } from './http';
import { LOOKUP_SOURCES } from './lookups';

/** Cómo va una solicitud de créditos. */
export type CreditRequestStatus = 'pending' | 'approved' | 'rejected';

const STATUSES: readonly string[] = ['pending', 'approved', 'rejected'];

/** Una solicitud de créditos de una persona. */
export interface CreditRequest {
  id: number;
  userId: number;
  /** Nombre de quien la pidió (para la lista de los superusuarios). */
  displayName: string;
  amount: number;
  /** Para qué los quiere («Caso 123»); vacía si no dijo. */
  note: string;
  status: CreditRequestStatus;
  /** Cuándo la pidió (ISO 8601). */
  createdAt: string;
  /** Cuándo se aprobó o rechazó, o `null` si sigue pendiente. */
  decidedAt: string | null;
}

/** Mis créditos. */
export interface MyCredits {
  /** Los que me quedan; `null` si son ilimitados (superusuario). */
  balance: number | null;
  /** Mis solicitudes, de la más nueva a la más vieja. */
  requests: CreditRequest[];
  /** Sin servidor todavía: los datos son de ejemplo y viven en la pestaña. */
  demo: boolean;
}

/** Los créditos de una persona, como los ve un superusuario. */
export interface UserCredits {
  userId: number;
  /** `null` si son ilimitados (superusuario). */
  balance: number | null;
}

/** Lo que cuesta consultar en una compañía. */
export interface CompanyPrice {
  /** `fuente_a` (Telcel), `fuente_b` (Altán) o la clave de una nueva («att»). */
  code: string;
  name: string;
  /** Créditos por consulta respondida (0 = gratis). */
  cost: number;
  /** Si el servicio interno ya la consulta (las nuevas quedan sin conectar). */
  connected: boolean;
}

/** Lo que cuesta una consulta si su compañía no tiene precio (el de arranque). */
export const DEFAULT_LOOKUP_COST = 1;
/** Lo más que puede costar una consulta (`MAX_LOOKUP_COST` del servidor). */
export const MAX_LOOKUP_COST = 1_000;
/** Largo máximo del nombre de una compañía (`COMPANY_NAME_MAX_CHARS`). */
export const COMPANY_NAME_MAX_CHARS = 40;

/** Los paquetes que se ofrecen al pedir más (Benji los puede cambiar). */
export const CREDIT_PACKS: readonly number[] = [50, 100, 250, 500];
/** Lo más que se puede pedir de una vez escribiendo otra cantidad. */
export const MAX_CREDIT_REQUEST = 100_000;
/** Largo máximo de la nota de una solicitud. */
export const CREDIT_NOTE_MAX_CHARS = 120;

const BASE = 'credits';

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function isCount(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0;
}

/**
 * Revisa la forma de una solicitud.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseCreditRequest(body: unknown): CreditRequest {
  if (!isObject(body)) throw badFormat();
  const { id, userId, displayName, amount, note, status, createdAt, decidedAt } = body;
  if (!isCount(id) || !isCount(userId) || !isCount(amount)) throw badFormat();
  if (typeof displayName !== 'string' || typeof createdAt !== 'string') throw badFormat();
  if (typeof status !== 'string' || !STATUSES.includes(status)) throw badFormat();
  if (decidedAt !== null && decidedAt !== undefined && typeof decidedAt !== 'string') {
    throw badFormat();
  }
  return {
    id,
    userId,
    displayName,
    amount,
    note: typeof note === 'string' ? note : '',
    status: status as CreditRequestStatus,
    createdAt,
    decidedAt: decidedAt ?? null,
  };
}

/**
 * Revisa la forma del precio de una compañía.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseCompanyPrice(body: unknown): CompanyPrice {
  if (!isObject(body)) throw badFormat();
  const { code, name, cost, connected } = body;
  if (typeof code !== 'string' || typeof name !== 'string' || !isCount(cost)) throw badFormat();
  return { code, name, cost, connected: connected === true };
}

function parseBalance(value: unknown): number | null {
  if (value === null) return null;
  if (!isCount(value)) throw badFormat();
  return value;
}

/** El servidor aún no tiene la ruta: se usa el modo demostración. */
function missingRoute(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

// ---------------------------------------------------------------------------
// Modo demostración: en memoria, mientras el servidor no tenga las rutas.

interface DemoState {
  /** Créditos por persona (`id` de «Accesos»); sin entrada = 0. */
  balances: Map<number, number>;
  requests: CreditRequest[];
  nextId: number;
  prices: CompanyPrice[];
}

/** Quién soy en la demostración (lo pone `useCredits` con `/auth/me`). */
interface DemoMe {
  userId: number;
  displayName: string;
  role: Role;
}

let demo: DemoState | null = null;
let demoMe: DemoMe = { userId: 0, displayName: '', role: 'user' };

function demoState(): DemoState {
  // Unos datos de ejemplo para ver la pantalla llena: una solicitud
  // pendiente de alguien más y una ya aprobada mía.
  demo ??= {
    balances: new Map([[demoMe.userId, 25]]),
    requests: [
      {
        id: 2,
        userId: -1,
        displayName: 'Persona de ejemplo',
        amount: 100,
        note: 'Caso de ejemplo',
        status: 'pending',
        createdAt: new Date(Date.now() - 3_600_000).toISOString(),
        decidedAt: null,
      },
      {
        id: 1,
        userId: demoMe.userId,
        displayName: demoMe.displayName,
        amount: 50,
        note: '',
        status: 'approved',
        createdAt: new Date(Date.now() - 86_400_000).toISOString(),
        decidedAt: new Date(Date.now() - 82_800_000).toISOString(),
      },
    ],
    nextId: 3,
    prices: LOOKUP_SOURCES.map((option) => ({
      code: option.value,
      name: option.label,
      cost: DEFAULT_LOOKUP_COST,
      connected: true,
    })),
  };
  return demo;
}

/** Dice quién soy al modo demostración (no hace nada con servidor). */
export function setDemoIdentity(me: DemoMe): void {
  demoMe = me;
}

/** Olvida la demostración (para pruebas). */
export function resetCreditsDemo(): void {
  demo = null;
}

function demoBalance(userId: number, role: Role): number | null {
  return role === 'superuser' ? null : (demoState().balances.get(userId) ?? 0);
}

function demoDecide(id: number, status: CreditRequestStatus): CreditRequest {
  const state = demoState();
  const found = state.requests.find((request) => request.id === id);
  if (found?.status !== 'pending') {
    throw new ApiError('Esa solicitud ya no está pendiente.', 'credit_request_closed');
  }
  found.status = status;
  found.decidedAt = new Date().toISOString();
  if (status === 'approved') {
    state.balances.set(found.userId, (state.balances.get(found.userId) ?? 0) + found.amount);
  }
  return { ...found };
}

// ---------------------------------------------------------------------------
// Las llamadas.

/** Mis créditos y mis solicitudes. */
export async function getMyCredits(signal?: AbortSignal): Promise<MyCredits> {
  try {
    const body = await requestJson(apiUrl(`${BASE}/me`), { signal });
    if (!isObject(body) || !Array.isArray(body.requests)) throw badFormat();
    return {
      balance: body.unlimited === true ? null : parseBalance(body.balance),
      requests: body.requests.map(parseCreditRequest),
      demo: false,
    };
  } catch (error) {
    if (!missingRoute(error)) throw error;
    return {
      balance: demoBalance(demoMe.userId, demoMe.role),
      requests: demoState()
        .requests.filter((request) => request.userId === demoMe.userId)
        .map((request) => ({ ...request })),
      demo: true,
    };
  }
}

/**
 * Pide más créditos (un superusuario la aprueba).
 *
 * @throws {ApiError} `invalid_credit_request` si la cantidad no sirve.
 */
export async function requestCredits(amount: number, note: string): Promise<CreditRequest> {
  if (!Number.isInteger(amount) || amount < 1 || amount > MAX_CREDIT_REQUEST) {
    throw new ApiError(
      `Pide entre 1 y ${MAX_CREDIT_REQUEST.toLocaleString('es-MX')} créditos.`,
      'invalid_credit_request',
    );
  }
  const clean = note.trim().slice(0, CREDIT_NOTE_MAX_CHARS);
  try {
    return parseCreditRequest(
      await requestJson(apiUrl(`${BASE}/requests`), {
        method: 'POST',
        body: { amount, note: clean },
      }),
    );
  } catch (error) {
    if (!missingRoute(error)) throw error;
    const state = demoState();
    const created: CreditRequest = {
      id: state.nextId,
      userId: demoMe.userId,
      displayName: demoMe.displayName,
      amount,
      note: clean,
      status: 'pending',
      createdAt: new Date().toISOString(),
      decidedAt: null,
    };
    state.nextId += 1;
    state.requests.unshift(created);
    return { ...created };
  }
}

/** Todas las solicitudes (superusuario), pendientes primero. */
export async function listCreditRequests(signal?: AbortSignal): Promise<CreditRequest[]> {
  try {
    const body = await requestJson(apiUrl(`${BASE}/requests`), { signal });
    if (!isObject(body) || !Array.isArray(body.items)) throw badFormat();
    return body.items.map(parseCreditRequest);
  } catch (error) {
    if (!missingRoute(error)) throw error;
    return [...demoState().requests]
      .sort((a, b) => Number(b.status === 'pending') - Number(a.status === 'pending'))
      .map((request) => ({ ...request }));
  }
}

/** Aprueba (suma los créditos) o rechaza una solicitud pendiente (superusuario). */
export async function decideCreditRequest(id: number, approve: boolean): Promise<CreditRequest> {
  const action = approve ? 'approve' : 'reject';
  try {
    return parseCreditRequest(
      await requestJson(apiUrl(`${BASE}/requests/${encodeURIComponent(String(id))}/${action}`), {
        method: 'POST',
      }),
    );
  } catch (error) {
    if (!missingRoute(error)) throw error;
    return demoDecide(id, approve ? 'approved' : 'rejected');
  }
}

/**
 * Los créditos de cada persona (superusuario).
 *
 * @param people Las personas de «Accesos», para el modo demostración (su rol
 *   dice si son ilimitados).
 */
export async function listUserCredits(
  people: readonly { id: number; role: Role }[],
  signal?: AbortSignal,
): Promise<UserCredits[]> {
  try {
    const body = await requestJson(apiUrl(`${BASE}/users`), { signal });
    if (!isObject(body) || !Array.isArray(body.items)) throw badFormat();
    return body.items.map((item: unknown) => {
      if (!isObject(item) || !isCount(item.userId)) throw badFormat();
      return { userId: item.userId, balance: parseBalance(item.balance) };
    });
  } catch (error) {
    if (!missingRoute(error)) throw error;
    return people.map((person) => ({
      userId: person.id,
      balance: demoBalance(person.id, person.role),
    }));
  }
}

/**
 * Le suma créditos a una persona (superusuario).
 *
 * @throws {ApiError} `invalid_credit_balance` si no es de 1 a `MAX_CREDIT_REQUEST`.
 */
export async function topUpCredits(userId: number, amount: number): Promise<UserCredits> {
  if (!Number.isInteger(amount) || amount < 1 || amount > MAX_CREDIT_REQUEST) {
    throw new ApiError(
      `Recarga entre 1 y ${MAX_CREDIT_REQUEST.toLocaleString('es-MX')} créditos.`,
      'invalid_credit_balance',
    );
  }
  try {
    const body = await requestJson(
      apiUrl(`${BASE}/users/${encodeURIComponent(String(userId))}/top-up`),
      { method: 'POST', body: { amount } },
    );
    if (!isObject(body) || !isCount(body.userId)) throw badFormat();
    return { userId: body.userId, balance: parseBalance(body.balance) };
  } catch (error) {
    if (!missingRoute(error)) throw error;
    const balances = demoState().balances;
    const after = (balances.get(userId) ?? 0) + amount;
    balances.set(userId, after);
    return { userId, balance: after };
  }
}

/** Lo que cuesta cada compañía: las conectadas primero (cualquier persona). */
export async function listCreditPrices(signal?: AbortSignal): Promise<CompanyPrice[]> {
  try {
    const body = await requestJson(apiUrl(`${BASE}/prices`), { signal });
    if (!isObject(body) || !Array.isArray(body.items)) throw badFormat();
    return body.items.map(parseCompanyPrice);
  } catch (error) {
    if (!missingRoute(error)) throw error;
    return demoState().prices.map((price) => ({ ...price }));
  }
}

function checkCost(cost: number): void {
  if (!Number.isInteger(cost) || cost < 0 || cost > MAX_LOOKUP_COST) {
    throw new ApiError(
      `El precio va de 0 a ${MAX_LOOKUP_COST.toLocaleString('es-MX')} créditos por consulta.`,
      'invalid_credit_price',
    );
  }
}

/**
 * Agrega una compañía con su precio (superusuario). Queda «sin conectar».
 *
 * @throws {ApiError} `invalid_credit_price` si el nombre o el precio no sirven;
 *   `credit_price_conflict` si ya existe.
 */
export async function addCreditPrice(name: string, cost: number): Promise<CompanyPrice> {
  const clean = name.trim().replace(/\s+/g, ' ');
  if (clean === '' || clean.length > COMPANY_NAME_MAX_CHARS) {
    throw new ApiError(
      `Escribe el nombre de la compañía (hasta ${String(COMPANY_NAME_MAX_CHARS)} caracteres).`,
      'invalid_credit_price',
    );
  }
  checkCost(cost);
  try {
    return parseCompanyPrice(
      await requestJson(apiUrl(`${BASE}/prices`), {
        method: 'POST',
        body: { name: clean, cost },
      }),
    );
  } catch (error) {
    if (!missingRoute(error)) throw error;
    const prices = demoState().prices;
    if (prices.some((price) => price.name.toLowerCase() === clean.toLowerCase())) {
      throw new ApiError('Ya hay una compañía con ese nombre.', 'credit_price_conflict');
    }
    const created = { code: clean.toLowerCase(), name: clean, cost, connected: false };
    prices.push(created);
    return { ...created };
  }
}

/**
 * Cambia lo que cuesta una compañía (superusuario).
 *
 * @throws {ApiError} `invalid_credit_price` si el precio no sirve.
 */
export async function setCreditPrice(code: string, cost: number): Promise<CompanyPrice> {
  checkCost(cost);
  try {
    return parseCompanyPrice(
      await requestJson(apiUrl(`${BASE}/prices/${encodeURIComponent(code)}`), {
        method: 'PUT',
        body: { cost },
      }),
    );
  } catch (error) {
    if (!missingRoute(error)) throw error;
    const found = demoState().prices.find((price) => price.code === code);
    if (!found) throw error;
    found.cost = cost;
    return { ...found };
  }
}

/** Quita una compañía sin conectar (superusuario). */
export async function removeCreditPrice(code: string): Promise<void> {
  try {
    await requestJson(apiUrl(`${BASE}/prices/${encodeURIComponent(code)}`), {
      method: 'DELETE',
    });
  } catch (error) {
    if (!missingRoute(error)) throw error;
    const state = demoState();
    state.prices = state.prices.filter((price) => price.code !== code || price.connected);
  }
}

/**
 * Deja a una persona con esos créditos (superusuario).
 *
 * @throws {ApiError} `invalid_credit_balance` si no es un entero de 0 o más.
 */
export async function setUserCredits(userId: number, balance: number): Promise<UserCredits> {
  if (!Number.isInteger(balance) || balance < 0) {
    throw new ApiError('Escribe un número entero de 0 o más.', 'invalid_credit_balance');
  }
  try {
    const body = await requestJson(apiUrl(`${BASE}/users/${encodeURIComponent(String(userId))}`), {
      method: 'PUT',
      body: { balance },
    });
    if (!isObject(body) || !isCount(body.userId)) throw badFormat();
    return { userId: body.userId, balance: parseBalance(body.balance) };
  } catch (error) {
    if (!missingRoute(error)) throw error;
    demoState().balances.set(userId, balance);
    return { userId, balance };
  }
}
