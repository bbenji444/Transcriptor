/**
 * Cliente HTTP compartido por los servicios de src/services/.
 *
 * Los componentes nunca llaman a fetch directamente (CLAUDE.md §6.2). Aquí se
 * centraliza cómo se habla con la API: JSON de ida y vuelta, y traducción
 * del formato uniforme de error (`{"error": {"code", "message", "details"}}`)
 * a un `ApiError` con el mensaje en español tal cual.
 *
 * Si la API responde 401 (la sesión terminó o se revocó la llave), avisa con
 * el evento `SESSION_EXPIRED_EVENT` para que la pantalla vuelva a «Entrar».
 * Las cookies de sesión viajan solas: `fetch` las manda al mismo servidor.
 *
 * `sendFile` (F3) sube un archivo con `XMLHttpRequest` en lugar de `fetch`:
 * es la única forma de saber cuánto lleva subido (para la barra de avance de
 * «Transcribir»). Trata los errores, el 401 y la salida de Oráculo igual que
 * `requestJson`.
 */

/** Evento de `window` cuando la API dice que ya no hay sesión (ADR-0042). */
export const SESSION_EXPIRED_EVENT = 'transcriptor:sesion-terminada';

/**
 * Oráculo cerró la sesión: su gateway redirige a su pantalla de entrada, así
 * que `fetch` recibe HTML en lugar de la API (ADR-0123).
 */
function leftOraculo(response: Response): boolean {
  const type = response.headers.get('Content-Type') ?? '';
  return response.redirected && type.includes('text/html');
}

// Mientras se muestra la llave nueva de quien usa la pantalla, su llave
// anterior ya no sirve y la API responde 401: sin esto la pantalla lo sacaba
// antes de que copiara la nueva (Benji, 20/11/2026).
let sessionHeld = false;

/**
 * Detiene (o reanuda) la salida por sesión terminada.
 *
 * @param held `true` mientras la persona copia su propia llave nueva.
 */
export function holdSession(held: boolean): void {
  sessionHeld = held;
}

/** Si la salida por sesión terminada está detenida (ver `holdSession`). */
export function isSessionHeld(): boolean {
  return sessionHeld;
}

/** Acciones sobre la página; aparte para poder probarlas sin recargar. */
export const page = {
  reload: (): void => {
    window.location.reload();
  },
};

/**
 * Se olvida a la persona y se recarga la página: así Oráculo muestra su
 * pantalla de entrada y nada del monitor queda a la vista.
 */
function leaveToOraculo(): never {
  if (typeof window !== 'undefined' && !sessionHeld) {
    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
    page.reload();
  }
  throw new ApiError('Tu sesión de Oráculo terminó.', 'auth_required');
}

function notifyIfLoggedOut(status: number): void {
  // Sin window (pruebas en Node) no hay pantalla a la cual avisar.
  if (status === 401 && typeof window !== 'undefined' && !sessionHeld) {
    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
  }
}

/** Error de la API con su mensaje en español, su código estable y sus detalles. */
export class ApiError extends Error {
  override name = 'ApiError';
  readonly code: string;
  readonly details: Record<string, unknown>;
  /** El código HTTP de la respuesta, o `null` si no hubo respuesta (sin red, formato). */
  readonly status: number | null;

  constructor(
    message: string,
    code: string,
    details: Record<string, unknown> = {},
    status: number | null = null,
  ) {
    super(message);
    this.code = code;
    this.details = details;
    this.status = status;
  }
}

/** Error cuando la respuesta no tiene la forma esperada. */
export function badFormat(): ApiError {
  return new ApiError('La API respondió con un formato que no se reconoce.', 'bad_format');
}

type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

interface RequestOptions {
  method?: Method;
  body?: unknown;
  signal?: AbortSignal;
}

/**
 * Hace una petición y devuelve el cuerpo JSON (o `null` en un 204).
 *
 * @param url URL relativa de la API (ver `apiUrl`).
 * @param options Método, cuerpo (se envía como JSON) y señal para cancelar.
 * @returns El cuerpo de la respuesta, sin validar su forma.
 * @throws {ApiError} `network_error` si no hay conexión, o el error de la API.
 */
export async function requestJson(url: string, options: RequestOptions = {}): Promise<unknown> {
  const { method = 'GET', body, signal } = options;
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  let response: Response;
  try {
    response = await fetch(url, {
      method,
      signal,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError('No se pudo contactar a la API.', 'network_error');
  }
  if (leftOraculo(response)) leaveToOraculo();
  const payload: unknown = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    notifyIfLoggedOut(response.status);
    throw errorFrom(response.status, payload);
  }
  return payload;
}

/** Traduce el formato uniforme de error de la API a un `ApiError`. */
function errorFrom(status: number, payload: unknown): ApiError {
  const apiError = (
    payload as { error?: { message?: unknown; code?: unknown; details?: unknown } } | null
  )?.error;
  const details =
    typeof apiError?.details === 'object' && apiError.details !== null
      ? (apiError.details as Record<string, unknown>)
      : {};
  return new ApiError(
    typeof apiError?.message === 'string'
      ? apiError.message
      : `La API respondió con error (${String(status)}).`,
    typeof apiError?.code === 'string' ? apiError.code : 'http_error',
    details,
    status,
  );
}

/** Un archivo que entregó la API (reporte o datos). */
export interface ApiFile {
  blob: Blob;
  /** Nombre que sugiere la API en `Content-Disposition`, si lo manda. */
  filename: string | null;
}

/**
 * Pide un archivo a la API (PDF, HTML, CSV o GeoJSON).
 *
 * @param url URL relativa de la API (ver `apiUrl`).
 * @param method `GET` o `POST` (el reporte se genera con POST, §13).
 * @param body Lo que se manda como JSON (reportes de casos, ADR-0005: el id va
 *   en el cuerpo, nunca en la URL).
 * @returns El contenido y el nombre sugerido.
 * @throws {ApiError} `network_error` si no hay conexión, o el error de la API
 *   (por ejemplo `case_not_found` si la carpeta ya no existe).
 */
export async function requestFile(
  url: string,
  method: 'GET' | 'POST' = 'GET',
  body?: unknown,
): Promise<ApiFile> {
  let response: Response;
  try {
    response = await fetch(
      url,
      body === undefined
        ? { method }
        : {
            method,
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
          },
    );
  } catch {
    throw new ApiError('No se pudo contactar a la API.', 'network_error');
  }
  if (leftOraculo(response)) leaveToOraculo();
  if (!response.ok) {
    notifyIfLoggedOut(response.status);
    throw errorFrom(response.status, await response.json().catch(() => null));
  }
  const disposition = response.headers.get('Content-Disposition') ?? '';
  const filename = /filename="([^"]+)"/.exec(disposition)?.[1] ?? null;
  return { blob: await response.blob(), filename };
}

/** Lo que se necesita para subir un archivo (ver `sendFile`). */
export interface SendFileOptions {
  /** El archivo tal cual: va como cuerpo crudo, no como formulario. */
  body: Blob;
  /** Encabezados extra (el tipo del archivo, su nombre codificado…). */
  headers?: Record<string, string>;
  /** Avisa cuánto lleva subido, de 0 a 1. */
  onProgress?: (fraction: number) => void;
  /** Para cancelar la subida. */
  signal?: AbortSignal;
}

/** Si la respuesta de una subida es la página de entrada de Oráculo (ver `leftOraculo`). */
function xhrLeftOraculo(xhr: XMLHttpRequest, url: string): boolean {
  const type = xhr.getResponseHeader('Content-Type') ?? '';
  if (xhr.responseURL === '' || !type.includes('text/html')) return false;
  // XMLHttpRequest sigue la redirección solo: se nota porque la dirección
  // final ya no es la que se pidió.
  return xhr.responseURL !== new URL(url, document.baseURI).href;
}

function parseText(text: string): unknown {
  if (text === '') return null;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return null;
  }
}

/**
 * Sube un archivo con POST y avisa el avance.
 *
 * @param url URL relativa de la API (ver `apiUrl`).
 * @param options El archivo, sus encabezados, el aviso de avance y la señal.
 * @returns El cuerpo JSON de la respuesta, sin validar su forma.
 * @throws {ApiError} `network_error` si no hay conexión, o el error de la API.
 * @throws {DOMException} `AbortError` si se canceló con `signal`.
 */
export function sendFile(url: string, options: SendFileOptions): Promise<unknown> {
  const { body, headers = {}, onProgress, signal } = options;
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('Se canceló la subida.', 'AbortError'));
      return;
    }
    const xhr = new XMLHttpRequest();
    xhr.open('POST', url);
    xhr.setRequestHeader('Accept', 'application/json');
    for (const [name, value] of Object.entries(headers)) xhr.setRequestHeader(name, value);
    const onAbort = () => {
      xhr.abort();
    };
    signal?.addEventListener('abort', onAbort, { once: true });
    const done = () => {
      signal?.removeEventListener('abort', onAbort);
    };
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) onProgress?.(event.loaded / event.total);
    };
    xhr.onabort = () => {
      done();
      reject(new DOMException('Se canceló la subida.', 'AbortError'));
    };
    xhr.onerror = () => {
      done();
      reject(new ApiError('No se pudo contactar a la API.', 'network_error'));
    };
    xhr.onload = () => {
      done();
      try {
        if (xhrLeftOraculo(xhr, url)) leaveToOraculo();
      } catch (error) {
        reject(error instanceof Error ? error : new Error(String(error)));
        return;
      }
      const payload = parseText(xhr.responseText);
      if (xhr.status < 200 || xhr.status >= 300) {
        notifyIfLoggedOut(xhr.status);
        reject(errorFrom(xhr.status, payload));
        return;
      }
      resolve(payload);
    };
    xhr.send(body);
  });
}
