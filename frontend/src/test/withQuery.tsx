/**
 * Para pruebas: envuelve lo que se dibuja con un TanStack Query propio y sin
 * reintentos (`render(..., { wrapper: WithQuery })`). Lo necesitan las piezas
 * que leen el saldo de créditos (`Credits/CreditCost`).
 *
 * No hace: no simula al servidor (cada prueba pone su `fetch`).
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { type ReactNode, useState } from 'react';

export function WithQuery({ children }: { children: ReactNode }) {
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: false } } }),
  );
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
