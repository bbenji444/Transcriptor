/**
 * «Accesos → Créditos» (solo superusuarios). Benji, 07/12/2026: «editar
 * cuánto cuesta cada consulta… añadir nuevas compañías… aceptar y denegar
 * créditos y recargarle créditos a los demás. Hazme todo un panel bien
 * estructurado». De arriba abajo:
 *
 * 1. **Resumen:** solicitudes pendientes, créditos en saldos y personas sin
 *    créditos.
 * 2. **Precio por consulta:** el de cada compañía con su caja y «Guardar»;
 *    «Conectada» (Telcel, Altán) o «Sin conectar» (las que se agreguen, que
 *    se pueden quitar), y «Agregar compañía» con nombre y precio.
 * 3. **Solicitudes pendientes:** quién pidió cuántos y para qué, con
 *    «Aprobar» (le suma los créditos) y «Rechazar».
 * 4. **Saldo de cada persona:** «Recargar» suma; «Ajustar» deja el número
 *    exacto. Los superusuarios dicen «Ilimitados» y no se editan.
 * 5. **Solicitudes ya resueltas**, plegadas.
 *
 * Lo usa `Access/AccessPage`. No hace: no cobra (el pago es por fuera).
 */
import { type CSSProperties, type ReactNode, useId, useState } from 'react';

import {
  useAddCreditPrice,
  useCreditPrices,
  useCreditRequests,
  useDecideCreditRequest,
  useMyCredits,
  useRemoveCreditPrice,
  useSetCreditPrice,
  useSetUserCredits,
  useTopUpCredits,
  useUserCredits,
} from '../../hooks/useCredits';
import type { AccessUser } from '../../services/access';
import type { Me } from '../../services/auth';
import {
  COMPANY_NAME_MAX_CHARS,
  type CompanyPrice,
  type CreditRequest,
  MAX_CREDIT_REQUEST,
  MAX_LOOKUP_COST,
} from '../../services/credits';
import { creditLevel, STATUS_TONE } from '../../ui/credits';
import { formatMexicoCity } from '../../ui/dates';
import { CREDIT_TEXTS } from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { HudChip } from '../ui/HudChip';
import { HudPanel } from '../ui/HudPanel';
import { Icon, type IconName } from '../ui/Icon';
import { CompanyMark } from './CompanyMark';

// Las entradas escalonadas se cortan aquí (como en «Personas»).
const MAX_STAGGER = 12;

/** Solo dígitos (lo que se escribe en una caja de créditos). */
function digits(text: string): string {
  return text.replace(/\D/g, '');
}

/** Lo escrito como entero de `min` a `max`, o `null`. */
function whole(text: string, min: number, max: number): number | null {
  if (text === '') return null;
  const value = Number(text);
  return Number.isInteger(value) && value >= min && value <= max ? value : null;
}

function Section({
  icon,
  title,
  hint,
  badge,
  children,
}: {
  icon: IconName;
  title: string;
  hint?: string;
  badge?: ReactNode;
  children: ReactNode;
}) {
  return (
    <HudPanel className="px-5 py-4">
      <h3 className="flex items-center gap-2 text-sm font-medium text-slate-100">
        <Icon name={icon} className="text-base text-cyan-300" />
        {title}
        {badge}
      </h3>
      {hint && <p className="mt-0.5 text-xs text-slate-400">{hint}</p>}
      {children}
    </HudPanel>
  );
}

function ErrorLine({ error }: { error: Error | null }) {
  if (!error) return null;
  return (
    <p role="alert" className="basis-full text-xs text-rose-300">
      {error.message}
    </p>
  );
}

// ---------------------------------------------------------------------------
// 1. Resumen

function Summary({
  pending,
  balances,
}: {
  pending: number | undefined;
  balances: readonly (number | null)[] | undefined;
}) {
  const counted = balances?.filter((balance): balance is number => balance !== null);
  const tiles: { label: string; value: number | undefined; tone?: string }[] = [
    {
      label: CREDIT_TEXTS.summaryPending,
      value: pending,
      tone: pending ? 'text-amber-200' : undefined,
    },
    { label: CREDIT_TEXTS.summaryGiven, value: counted?.reduce((sum, value) => sum + value, 0) },
    {
      label: CREDIT_TEXTS.summaryEmpty,
      value: counted?.filter((value) => value === 0).length,
    },
  ];
  return (
    <dl className="grid grid-cols-1 gap-3 sm:grid-cols-3">
      {tiles.map((tile) => (
        <HudPanel key={tile.label} className="px-4 py-3">
          <dt className="text-[11px] tracking-wide text-slate-400 uppercase">{tile.label}</dt>
          <dd className={`mt-1 font-mono text-2xl ${tile.tone ?? 'text-slate-100'}`}>
            {tile.value === undefined ? '…' : tile.value.toLocaleString('es-MX')}
          </dd>
        </HudPanel>
      ))}
    </dl>
  );
}

// ---------------------------------------------------------------------------
// 2. Precio por consulta

function PriceRow({ price }: { price: CompanyPrice }) {
  const save = useSetCreditPrice();
  const remove = useRemoveCreditPrice();
  const [draft, setDraft] = useState<string | null>(null);
  const shown = draft ?? String(price.cost);
  const value = whole(shown, 0, MAX_LOOKUP_COST);
  const changed = draft !== null && value !== price.cost;

  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 py-2">
      <div className="flex min-w-0 flex-1 basis-48 items-center gap-2">
        <CompanyMark code={price.code} name={price.name} />
        <HudChip tone={price.connected ? 'green' : 'slate'}>
          {price.connected ? CREDIT_TEXTS.connected : CREDIT_TEXTS.notConnected}
        </HudChip>
      </div>
      <form
        className="flex items-center gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (value === null || !changed) return;
          save.mutate(
            { code: price.code, cost: value },
            {
              onSuccess: () => {
                setDraft(null);
              },
            },
          );
        }}
      >
        <input
          aria-label={CREDIT_TEXTS.priceLabel(price.name)}
          value={shown}
          inputMode="numeric"
          autoComplete="off"
          onChange={(event) => {
            setDraft(digits(event.target.value));
          }}
          className="hud-input w-20 text-right font-mono"
        />
        <span className="text-xs text-slate-400">{CREDIT_TEXTS.perLookup}</span>
        <HudButton type="submit" size="sm" disabled={value === null || !changed || save.isPending}>
          {save.isSuccess && !changed ? CREDIT_TEXTS.saved : CREDIT_TEXTS.save}
        </HudButton>
        {/* Mismo ancho en todas las filas: las cajas quedan alineadas aunque
            las conectadas no tengan «Quitar». */}
        <span className="flex w-20 justify-end">
          {!price.connected && (
            <HudButton
              size="sm"
              variant="ghost"
              aria-label={CREDIT_TEXTS.removeLabel(price.name)}
              disabled={remove.isPending}
              onClick={() => {
                remove.mutate(price.code);
              }}
            >
              {CREDIT_TEXTS.remove}
            </HudButton>
          )}
        </span>
      </form>
      <ErrorLine error={save.error ?? remove.error} />
    </li>
  );
}

function AddCompany() {
  const id = useId();
  const add = useAddCreditPrice();
  const [name, setName] = useState('');
  const [cost, setCost] = useState('1');
  const value = whole(cost, 0, MAX_LOOKUP_COST);
  const ready = name.trim() !== '' && value !== null;

  return (
    <form
      className="mt-3 flex flex-wrap items-end gap-3 border-t border-cyan-300/10 pt-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (!ready || add.isPending) return;
        add.mutate(
          { name, cost: value },
          {
            onSuccess: () => {
              setName('');
              setCost('1');
            },
          },
        );
      }}
    >
      <p className="basis-full text-xs font-medium text-slate-200">{CREDIT_TEXTS.addTitle}</p>
      <div className="min-w-0 flex-1 basis-40">
        <label htmlFor={`${id}-nombre`} className="mb-1 block text-xs text-slate-400">
          {CREDIT_TEXTS.addName}
        </label>
        <input
          id={`${id}-nombre`}
          value={name}
          maxLength={COMPANY_NAME_MAX_CHARS}
          autoComplete="off"
          placeholder={CREDIT_TEXTS.addNamePlaceholder}
          onChange={(event) => {
            setName(event.target.value);
          }}
          className="hud-input w-full"
        />
      </div>
      <div>
        <label htmlFor={`${id}-costo`} className="mb-1 block text-xs text-slate-400">
          {CREDIT_TEXTS.addCost}
        </label>
        <input
          id={`${id}-costo`}
          value={cost}
          inputMode="numeric"
          autoComplete="off"
          onChange={(event) => {
            setCost(digits(event.target.value));
          }}
          className="hud-input w-24 text-right font-mono"
        />
      </div>
      <HudButton type="submit" size="sm" variant="solid" disabled={!ready || add.isPending}>
        {CREDIT_TEXTS.add}
      </HudButton>
      <p className="basis-full text-[11px] text-slate-500">{CREDIT_TEXTS.notConnectedHint}</p>
      <ErrorLine error={add.error} />
    </form>
  );
}

// ---------------------------------------------------------------------------
// 3. Solicitudes

function RequestRow({ request }: { request: CreditRequest }) {
  const decide = useDecideCreditRequest();
  const pending = request.status === 'pending';
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 py-2">
      <div className="min-w-0 flex-1 basis-56">
        <p className="text-sm text-slate-100">
          <span className="font-medium">{request.displayName}</span>{' '}
          <span className="text-slate-400">·</span>{' '}
          <span className="font-mono">{CREDIT_TEXTS.balance(request.amount)}</span>
        </p>
        <p className="text-[11px] text-slate-500">
          {formatMexicoCity(request.createdAt)}
          {request.note && ` · ${request.note}`}
        </p>
      </div>
      {pending ? (
        <div className="flex gap-2">
          <HudButton
            size="sm"
            variant="ghost"
            aria-label={CREDIT_TEXTS.rejectLabel(request.displayName, request.amount)}
            disabled={decide.isPending}
            onClick={() => {
              decide.mutate({ id: request.id, approve: false });
            }}
          >
            {CREDIT_TEXTS.reject}
          </HudButton>
          <HudButton
            size="sm"
            variant="solid"
            aria-label={CREDIT_TEXTS.approveLabel(request.displayName, request.amount)}
            disabled={decide.isPending}
            onClick={() => {
              decide.mutate({ id: request.id, approve: true });
            }}
          >
            {CREDIT_TEXTS.approve}
          </HudButton>
        </div>
      ) : (
        <HudChip tone={STATUS_TONE[request.status]}>{CREDIT_TEXTS.status[request.status]}</HudChip>
      )}
      <ErrorLine error={decide.error} />
    </li>
  );
}

// ---------------------------------------------------------------------------
// 4. Saldo de cada persona

function PersonRow({
  person,
  balance,
  index,
}: {
  person: AccessUser;
  balance: number | null | undefined;
  index: number;
}) {
  const topUp = useTopUpCredits();
  const save = useSetUserCredits();
  // «Recargar» suma; «Ajustar» deja el número exacto.
  const [adjusting, setAdjusting] = useState(false);
  const [amount, setAmount] = useState('');
  const [draft, setDraft] = useState<string | null>(null);
  const [added, setAdded] = useState<number | null>(null);
  const shown = draft ?? (typeof balance === 'number' ? String(balance) : '');
  const exact = whole(shown, 0, Number.MAX_SAFE_INTEGER);
  const changed = draft !== null && exact !== balance;
  const extra = whole(amount, 1, MAX_CREDIT_REQUEST);

  return (
    <li
      className="hud-reveal flex flex-wrap items-center gap-x-4 gap-y-2 py-2"
      style={{ '--i': Math.min(index, MAX_STAGGER) } as CSSProperties}
    >
      <div className="min-w-0 flex-1 basis-48">
        <p className="text-sm text-slate-100">{person.display_name}</p>
        <p className="font-mono text-[11px] text-slate-500">{person.username}</p>
      </div>
      {balance === null ? (
        <HudChip tone="cyan">
          <Icon name="toll" className="text-sm" /> {CREDIT_TEXTS.unlimited}
        </HudChip>
      ) : (
        <>
          <span
            className="user-capsule__credits pointer-events-none flex items-center gap-1 px-0 font-mono text-sm"
            data-nivel={balance === undefined ? undefined : creditLevel(balance)}
          >
            <Icon name="toll" className="text-lg" />
            {balance === undefined ? '…' : CREDIT_TEXTS.balance(balance)}
          </span>
          {adjusting ? (
            <form
              className="flex items-center gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                if (exact === null || !changed) return;
                save.mutate(
                  { userId: person.id, balance: exact },
                  {
                    onSuccess: () => {
                      setDraft(null);
                    },
                  },
                );
              }}
            >
              <input
                aria-label={CREDIT_TEXTS.setLabel(person.display_name)}
                value={shown}
                inputMode="numeric"
                autoComplete="off"
                disabled={balance === undefined}
                onChange={(event) => {
                  setDraft(digits(event.target.value));
                }}
                className="hud-input w-28 text-right font-mono"
              />
              <HudButton
                type="submit"
                size="sm"
                disabled={exact === null || !changed || save.isPending}
              >
                {save.isSuccess && !changed ? CREDIT_TEXTS.saved : CREDIT_TEXTS.save}
              </HudButton>
              <HudButton
                size="sm"
                variant="ghost"
                onClick={() => {
                  setAdjusting(false);
                  setDraft(null);
                }}
              >
                {CREDIT_TEXTS.backToTopUp}
              </HudButton>
            </form>
          ) : (
            <form
              className="flex items-center gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                if (extra === null || topUp.isPending) return;
                topUp.mutate(
                  { userId: person.id, amount: extra },
                  {
                    onSuccess: () => {
                      setAdded(extra);
                      setAmount('');
                    },
                  },
                );
              }}
            >
              <span className="font-mono text-sm text-slate-400" aria-hidden="true">
                +
              </span>
              <input
                aria-label={CREDIT_TEXTS.topUpLabel(person.display_name)}
                value={amount}
                inputMode="numeric"
                autoComplete="off"
                placeholder="0"
                disabled={balance === undefined}
                onChange={(event) => {
                  setAmount(digits(event.target.value));
                  setAdded(null);
                }}
                className="hud-input w-24 text-right font-mono"
              />
              <HudButton
                type="submit"
                size="sm"
                variant="solid"
                disabled={extra === null || topUp.isPending}
              >
                {CREDIT_TEXTS.topUp}
              </HudButton>
              <HudButton
                size="sm"
                variant="ghost"
                title={CREDIT_TEXTS.adjustHint}
                onClick={() => {
                  setAdjusting(true);
                  setAdded(null);
                }}
              >
                {CREDIT_TEXTS.adjust}
              </HudButton>
            </form>
          )}
        </>
      )}
      {added !== null && (
        <p role="status" className="basis-full text-xs text-emerald-300">
          {CREDIT_TEXTS.toppedUp(added)}
        </p>
      )}
      <ErrorLine error={topUp.error ?? save.error} />
    </li>
  );
}

// ---------------------------------------------------------------------------

export function CreditsAdmin({ me, people }: { me: Me; people: readonly AccessUser[] }) {
  // Sin servidor todavía se dice arriba (modo demostración).
  const demo = useMyCredits(me).data?.demo === true;
  const prices = useCreditPrices();
  const requests = useCreditRequests();
  const balances = useUserCredits(people);
  const all = requests.data ?? [];
  const pending = all.filter((request) => request.status === 'pending');
  const done = all.filter((request) => request.status !== 'pending');
  const byUser = new Map((balances.data ?? []).map((item) => [item.userId, item.balance]));
  // Sin entrada = 0 (persona nueva); `null` (ilimitados) se respeta.
  const balanceOf = (id: number) =>
    balances.data ? (byUser.has(id) ? byUser.get(id) : 0) : undefined;

  return (
    <div className="mt-6 space-y-4">
      {demo && (
        <p className="flex items-start gap-2 rounded border border-amber-300/30 bg-amber-300/5 px-3 py-2 text-xs text-amber-100">
          <Icon name="science" className="mt-px text-base" />
          <span>{CREDIT_TEXTS.demo}</span>
        </p>
      )}

      <Summary
        pending={requests.data ? pending.length : undefined}
        balances={
          balances.data
            ? people.map((person) => (byUser.has(person.id) ? (byUser.get(person.id) ?? null) : 0))
            : undefined
        }
      />

      <Section icon="tune" title={CREDIT_TEXTS.pricesTitle} hint={CREDIT_TEXTS.pricesHint}>
        {prices.isPending && <p className="mt-2 text-sm text-slate-400">Cargando…</p>}
        {prices.error && <p className="mt-2 text-sm text-rose-300">{prices.error.message}</p>}
        <ul className="mt-1 divide-y divide-cyan-300/10">
          {(prices.data ?? []).map((price) => (
            <PriceRow key={price.code} price={price} />
          ))}
        </ul>
        <AddCompany />
      </Section>

      <Section
        icon="send"
        title={CREDIT_TEXTS.pendingTitle}
        badge={pending.length > 0 && <HudChip tone="amber">{pending.length}</HudChip>}
      >
        {requests.isPending && <p className="mt-2 text-sm text-slate-400">Cargando…</p>}
        {requests.error && <p className="mt-2 text-sm text-rose-300">{requests.error.message}</p>}
        {requests.data && pending.length === 0 && (
          <p className="mt-2 text-xs text-slate-400">{CREDIT_TEXTS.noPending}</p>
        )}
        <ul className="mt-1 divide-y divide-cyan-300/10">
          {pending.map((request) => (
            <RequestRow key={request.id} request={request} />
          ))}
        </ul>
      </Section>

      <Section
        icon="manage_accounts"
        title={CREDIT_TEXTS.peopleTitle}
        hint={CREDIT_TEXTS.peopleHint}
      >
        {balances.error && <p className="mt-2 text-sm text-rose-300">{balances.error.message}</p>}
        <ul className="mt-1 divide-y divide-cyan-300/10">
          {people.map((person, index) => (
            <PersonRow
              key={person.id}
              person={person}
              index={index}
              balance={balanceOf(person.id)}
            />
          ))}
        </ul>
      </Section>

      {done.length > 0 && (
        <HudPanel className="px-5 py-4">
          <details>
            <summary className="flex cursor-pointer items-center gap-2 text-sm font-medium text-slate-100">
              <Icon name="history" className="text-base text-cyan-300" />
              {CREDIT_TEXTS.historyTitle} ({done.length})
            </summary>
            <ul className="mt-1 divide-y divide-cyan-300/10">
              {done.map((request) => (
                <RequestRow key={request.id} request={request} />
              ))}
            </ul>
          </details>
        </HudPanel>
      )}
    </div>
  );
}
