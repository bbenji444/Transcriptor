/**
 * La hora de ahora, que se actualiza sola cada tanto: para los cronómetros
 * de la cola «En proceso» y el «hace 2 min» de lo que ya terminó.
 *
 * Con `intervalMs = null` se queda quieta (nada en la cola: no hace falta
 * volver a dibujar cada segundo).
 *
 * No hace: no mide nada del servidor (la hora es la del equipo).
 */
import { useEffect, useState } from 'react';

/**
 * @param intervalMs Cada cuánto se actualiza, o `null` para no actualizarse.
 * @returns Milisegundos desde 1970 (`Date.now()`).
 */
export function useNow(intervalMs: number | null): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (intervalMs === null) return;
    const timer = window.setInterval(() => {
      setNow(Date.now());
    }, intervalMs);
    return () => {
      window.clearInterval(timer);
    };
  }, [intervalMs]);
  return now;
}
