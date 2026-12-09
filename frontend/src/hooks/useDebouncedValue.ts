/**
 * Un valor que se actualiza solo cuando deja de cambiar un momento. Lo usa el
 * buscador del historial para no pedir una página al servidor con cada tecla.
 *
 * No hace: no cancela peticiones (eso lo hace TanStack Query con su `signal`).
 */
import { useEffect, useState } from 'react';

/**
 * @param value El valor que cambia (lo que se va escribiendo).
 * @param waitMs Cuánto tiene que quedarse quieto para tomarlo.
 * @returns El último valor que se quedó quieto `waitMs`.
 */
export function useDebouncedValue<T>(value: T, waitMs: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setSettled(value);
    }, waitMs);
    return () => {
      window.clearTimeout(timer);
    };
  }, [value, waitMs]);
  return settled;
}
