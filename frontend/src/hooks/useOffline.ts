/**
 * `useOffline`: si la persona se quedó sin conexión, porque el navegador lo
 * dice (`offline`) o porque el servidor dejó de responder a sus consultas en
 * curso (`store/connection.ts`).
 *
 * No hace: no avisa por su cuenta; lo muestra «Consultas en curso».
 */
import { useEffect, useState } from 'react';

import { useConnectionStore } from '../store/connection';

/** El navegador dice que hay red (en las pruebas, sin `navigator`, sí). */
function browserOnline(): boolean {
  return typeof navigator === 'undefined' || navigator.onLine;
}

export function useOffline(): boolean {
  const [online, setOnline] = useState(browserOnline);
  const unreachable = useConnectionStore((s) => s.apiUnreachable);
  useEffect(() => {
    const update = () => {
      setOnline(browserOnline());
    };
    window.addEventListener('online', update);
    window.addEventListener('offline', update);
    return () => {
      window.removeEventListener('online', update);
      window.removeEventListener('offline', update);
    };
  }, []);
  return !online || unreachable;
}
