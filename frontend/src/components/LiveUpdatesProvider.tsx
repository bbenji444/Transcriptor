/**
 * Mantiene la pantalla al día sola: abre **una** conexión de avisos en vivo
 * por pestaña (`hooks/liveUpdates.ts`) y, con cada aviso, vuelve a pedir lo
 * que cambió (audios, carpetas, diccionario, créditos) con TanStack Query.
 *
 * Además anota la etapa de cada audio que avanza (`store/live.ts`), para que
 * la cola «En proceso» se mueva en cuanto el trabajador cambia de paso.
 *
 * Va dentro de `Transcriptor` (App.tsx), que se monta de nuevo al cambiar de
 * persona: la conexión de la anterior se cierra al desmontarse.
 *
 * Viene de `LiveUpdatesProvider.tsx` del localizador, sin lo de las
 * búsquedas automáticas ni el globo.
 *
 * No hace: no dibuja nada ni pide datos por su cuenta.
 */
import { useQueryClient } from '@tanstack/react-query';
import { type ReactNode, useEffect } from 'react';

import { LiveUpdates } from '../hooks/liveUpdates';
import { type OpenEvents, openEvents } from '../services/events';
import { useLiveStore } from '../store/live';

interface LiveUpdatesProviderProps {
  /** Cómo abrir el flujo (las pruebas pasan uno de mentira). */
  open?: OpenEvents;
  children: ReactNode;
}

/** La conexión de avisos de la pestaña, mientras haya sesión. */
export function LiveUpdatesProvider({ open = openEvents, children }: LiveUpdatesProviderProps) {
  const client = useQueryClient();
  useEffect(() => {
    const live = new LiveUpdates(
      {
        invalidate: (keys) => {
          for (const key of keys) void client.invalidateQueries({ queryKey: [key] });
        },
        audioStage: (change) => {
          useLiveStore.getState().noteStage(change.id, change.stage);
        },
      },
      open,
    );
    live.start();
    const onVisibility = () => {
      live.setVisible(document.visibilityState === 'visible');
    };
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      document.removeEventListener('visibilitychange', onVisibility);
      live.stop();
    };
  }, [client, open]);
  return children;
}
