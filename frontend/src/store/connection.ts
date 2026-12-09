/**
 * Si la pantalla puede hablar con el servidor (Benji, 07/12/2026: que un
 * problema del internet de la persona no se confunda con una consulta sin
 * resultado ni con una falla de la compañía).
 *
 * `apiUnreachable` lo prende el seguimiento de las consultas en curso
 * (`useLookupPolling`) cuando el navegador no logra llegar al servidor, y lo
 * apaga en cuanto vuelve a responder. Lo que dice el navegador
 * (`navigator.onLine`) lo agrega `useOffline`.
 *
 * No hace: no reintenta nada (el seguimiento sigue preguntando solo).
 */
import { create } from 'zustand';

interface ConnectionState {
  /** El último intento de hablar con el servidor no llegó. */
  apiUnreachable: boolean;
  setApiUnreachable: (value: boolean) => void;
}

export const useConnectionStore = create<ConnectionState>()((set) => ({
  apiUnreachable: false,
  setApiUnreachable: (value) => {
    set({ apiUnreachable: value });
  },
}));
