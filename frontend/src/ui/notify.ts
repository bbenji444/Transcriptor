/**
 * Avisar que llegó un resultado aunque la persona esté en otra pestaña o con
 * el teléfono en la mano: una vibración corta, el contador en el título de la
 * pestaña y un aviso del navegador si la pestaña está en segundo plano
 * (Benji, 27/11/2026).
 *
 * El aviso del navegador puede verse en la pantalla bloqueada del teléfono:
 * por eso **nunca** lleva el número completo ni la ubicación, solo los
 * últimos 4 dígitos («55 •••• 5678») y si se encontró.
 *
 * El permiso se pide una sola vez, al lanzar la primera búsqueda (el
 * navegador solo deja pedirlo cuando la persona hace algo).
 *
 * No hace: no decide cuándo avisar (`useLookups`).
 */
import { normalizePhone } from './phone';

/** Vibración al llegar un resultado: dos toques cortos (milisegundos). */
const FOUND_VIBRATION = [40, 60, 40];
const APP_TITLE = 'Localizador';

/**
 * El número con los dígitos de en medio tapados.
 *
 * @example maskPhone('5512345678') // '55 •••• 5678'
 */
export function maskPhone(value: string): string {
  const digits = normalizePhone(value) ?? value;
  return `${digits.slice(0, 2)} •••• ${digits.slice(-4)}`;
}

/** El título de la pestaña: con un contador mientras hay consultas en curso. */
export function tabTitle(running: number): string {
  return running > 0 ? `(${String(running)}) ${APP_TITLE}` : APP_TITLE;
}

/** Pide permiso para avisar (solo si nunca se ha pedido). */
export function askNotifyPermission(): void {
  if (!('Notification' in window) || Notification.permission !== 'default') return;
  void Notification.requestPermission().catch(() => undefined);
}

/**
 * Avisa que terminó una consulta: vibra si se encontró y, si la pestaña está
 * en segundo plano y hay permiso, deja un aviso del navegador.
 */
export function announceResult(query: string, found: boolean): void {
  // Sin matchMedia (navegadores viejos) se toma como «sin preferencia».
  const reduced =
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (found && !reduced && 'vibrate' in navigator) navigator.vibrate(FOUND_VIBRATION);
  if (!document.hidden || !('Notification' in window)) return;
  if (Notification.permission !== 'granted') return;
  try {
    new Notification(found ? 'Ubicación encontrada' : 'Consulta terminada', {
      body: `${maskPhone(query)} · ${found ? 'ya está en el globo' : 'sin ubicación'}`,
      // Un aviso por número: si llega otro del mismo, lo reemplaza.
      tag: `localizador-${maskPhone(query)}`,
    });
  } catch {
    // En Android el constructor no existe fuera de un service worker: sin aviso.
  }
}
