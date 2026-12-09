/**
 * Mantiene la pantalla al día sola: abre **una** conexión de avisos en vivo
 * por pestaña (`hooks/liveUpdates.ts`, ADR-0007) y, con cada aviso, vuelve a
 * pedir lo que cambió (historial, «Automáticas», «Casos») con TanStack Query.
 *
 * Además, cuando llega el resultado de una búsqueda automática propia, lo
 * pone en el panel de «Localizar» y en el globo (Benji, 04/12/2026; lo trae
 * de la primera página del historial, donde ya viene con sus datos) y, si
 * trajo ubicación, sube el globito del historial; y, a un superusuario, le avisa en «Accesos» que
 * hay búsquedas nuevas del equipo (`store/live.ts`).
 *
 * Va dentro de `Localizador` (App.tsx), que se monta de nuevo al cambiar de
 * persona: la conexión de la anterior se cierra al desmontarse.
 *
 * No hace: no dibuja nada ni pide datos por su cuenta.
 */
import { useQueryClient } from '@tanstack/react-query';
import { type ReactNode, useEffect } from 'react';

import { LiveUpdates } from '../hooks/liveUpdates';
import { type LiveChange, type OpenEvents, openEvents } from '../services/events';
import { fetchHistory, type LookupResult, NO_HISTORY_FILTERS } from '../services/lookups';
import { useLiveStore } from '../store/live';
import { useSessionStore } from '../store/session';

interface LiveUpdatesProviderProps {
  /** Si la persona es superusuario (recibe las búsquedas de todos). */
  superuser: boolean;
  /** Cómo abrir el flujo (las pruebas pasan uno de mentira). */
  open?: OpenEvents;
  /** Cómo traer los datos de una consulta por su id (las pruebas pasan uno de mentira). */
  findLookup?: (lookupId: number) => Promise<LookupResult | null>;
  children: ReactNode;
}

/**
 * Busca una consulta recién terminada en la primera página del historial
 * (lo más nuevo va arriba).
 *
 * @param lookupId El id del aviso.
 * @returns Sus datos, o `null` si no está o la compañía no trajo nada.
 */
async function findRecentLookup(lookupId: number): Promise<LookupResult | null> {
  const page = await fetchHistory({ digits: null, before: null, ...NO_HISTORY_FILTERS });
  return page.items.find((item) => item.lookupId === lookupId)?.result ?? null;
}

/** La conexión de avisos de la pestaña, mientras haya sesión. */
export function LiveUpdatesProvider({
  superuser,
  open = openEvents,
  findLookup = findRecentLookup,
  children,
}: LiveUpdatesProviderProps) {
  const client = useQueryClient();
  useEffect(() => {
    const live = new LiveUpdates(
      {
        invalidate: (keys) => {
          for (const key of keys) void client.invalidateQueries({ queryKey: [key] });
        },
        automaticArrived: (change: LiveChange) => {
          if (change.located) useSessionStore.getState().noteAutomaticArrival();
          const epoch = useSessionStore.getState().epoch;
          findLookup(change.id)
            .then((result) => {
              // Si en medio cambió la persona, ya no es suyo.
              if (result && useSessionStore.getState().epoch === epoch) {
                useSessionStore.getState().showAutomatic(result);
              }
            })
            .catch(() => {
              // Sin red: sigue en el historial, que se vuelve a pedir solo.
            });
        },
        teamChanged: () => {
          useLiveStore.getState().teamChanged();
        },
      },
      superuser,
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
  }, [client, superuser, open, findLookup]);
  return children;
}
