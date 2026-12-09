/**
 * Créditos con TanStack Query: los míos (todas las personas), pedir más, lo
 * que cuesta cada compañía, y lo de los superusuarios (las solicitudes, los
 * créditos de cada persona, aprobar, rechazar, recargar, ajustar y poner
 * precios).
 *
 * Todo vive bajo la llave `['credits']`: cualquier cambio la vuelve a pedir,
 * así el saldo del encabezado y el de «Accesos» se actualizan juntos. Una
 * consulta nueva también la refresca (`useRefreshCredits`, desde Localizar),
 * porque el servidor descuenta el crédito al responder.
 *
 * No hace: no cobra (eso es del servidor).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import type { Me } from '../services/auth';
import {
  addCreditPrice,
  decideCreditRequest,
  getMyCredits,
  listCreditPrices,
  listCreditRequests,
  listUserCredits,
  removeCreditPrice,
  requestCredits,
  setCreditPrice,
  setDemoIdentity,
  setUserCredits,
  topUpCredits,
} from '../services/credits';
import type { AccessUser } from '../services/access';
import { type LookupSource, sourceName } from '../services/lookups';
import { lookupCost } from '../ui/credits';
import { ME_KEY } from './useAuth';

/** La llave de todo lo de créditos (los avisos en vivo también la usan). */
export const CREDITS_KEY = 'credits';
const KEY = [CREDITS_KEY] as const;

/**
 * Mis créditos. `me` le dice al modo demostración quién soy; sin `me` (aún
 * no se sabe quién entró) no pide nada.
 */
export function useMyCredits(me: Me | undefined) {
  // En la demostración «yo» soy la persona 0 (`/auth/me` no trae el id).
  if (me) setDemoIdentity({ userId: 0, displayName: me.display_name, role: me.role });
  return useQuery({
    queryKey: [...KEY, 'me', me?.username ?? ''],
    queryFn: ({ signal }) => getMyCredits(signal),
    enabled: me !== undefined,
  });
}

/**
 * Mi saldo para Localizar: `null` si son ilimitados y `undefined` mientras no
 * se sabe (ni quién entró). Lee a la persona de la caché de `/auth/me` sin
 * volver a pedirla.
 */
export function useMyBalance(): { balance: number | null | undefined; me: Me | undefined } {
  const me = useQuery<Me>({ queryKey: ME_KEY, enabled: false }).data;
  return { balance: useMyCredits(me).data?.balance, me };
}

/** Vuelve a pedir todo lo de créditos (tras consultar o cambiar algo). */
export function useRefreshCredits() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: KEY });
}

export function useRequestCredits() {
  const refresh = useRefreshCredits();
  return useMutation({
    mutationFn: ({ amount, note }: { amount: number; note: string }) =>
      requestCredits(amount, note),
    onSuccess: refresh,
  });
}

/** Las solicitudes de todas las personas (superusuario). */
export function useCreditRequests() {
  return useQuery({
    queryKey: [...KEY, 'requests'],
    queryFn: ({ signal }) => listCreditRequests(signal),
  });
}

/** Los créditos de cada persona de «Accesos» (superusuario). */
export function useUserCredits(people: readonly AccessUser[]) {
  return useQuery({
    queryKey: [...KEY, 'users', people.map((person) => person.id).join(',')],
    queryFn: ({ signal }) => listUserCredits(people, signal),
    enabled: people.length > 0,
  });
}

export function useDecideCreditRequest() {
  const refresh = useRefreshCredits();
  return useMutation({
    mutationFn: ({ id, approve }: { id: number; approve: boolean }) =>
      decideCreditRequest(id, approve),
    onSuccess: refresh,
  });
}

export function useSetUserCredits() {
  const refresh = useRefreshCredits();
  return useMutation({
    mutationFn: ({ userId, balance }: { userId: number; balance: number }) =>
      setUserCredits(userId, balance),
    onSuccess: refresh,
  });
}

export function useTopUpCredits() {
  const refresh = useRefreshCredits();
  return useMutation({
    mutationFn: ({ userId, amount }: { userId: number; amount: number }) =>
      topUpCredits(userId, amount),
    onSuccess: refresh,
  });
}

/** Lo que cuesta cada compañía (las conectadas primero). */
export function useCreditPrices() {
  return useQuery({
    queryKey: [...KEY, 'prices'],
    queryFn: ({ signal }) => listCreditPrices(signal),
  });
}

/**
 * Lo que cuesta una consulta a esa compañía y cómo se llama. `cost` es
 * `undefined` mientras no llegan los precios.
 */
export function useLookupCost(source: LookupSource | null): {
  cost: number | undefined;
  name: string;
} {
  const prices = useCreditPrices().data;
  const name = prices?.find((price) => price.code === source)?.name ?? sourceName(source);
  return { cost: lookupCost(prices, source), name };
}

export function useAddCreditPrice() {
  const refresh = useRefreshCredits();
  return useMutation({
    mutationFn: ({ name, cost }: { name: string; cost: number }) => addCreditPrice(name, cost),
    onSuccess: refresh,
  });
}

export function useSetCreditPrice() {
  const refresh = useRefreshCredits();
  return useMutation({
    mutationFn: ({ code, cost }: { code: string; cost: number }) => setCreditPrice(code, cost),
    onSuccess: refresh,
  });
}

export function useRemoveCreditPrice() {
  const refresh = useRefreshCredits();
  return useMutation({
    mutationFn: (code: string) => removeCreditPrice(code),
    onSuccess: refresh,
  });
}
