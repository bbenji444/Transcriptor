/**
 * «Mis créditos» (del localizador; Benji, 07/12/2026): cuántos me quedan,
 * cómo se gastan, pedir más y cómo van mis solicitudes.
 *
 * - Superusuario: dice «Ilimitados» y no ofrece pedir (no gasta).
 * - Persona normal: el saldo grande, los paquetes (50, 100, 250, 500) u «Otra
 *   cantidad», una nota opcional y «Pedir N créditos». La solicitud queda
 *   «Pendiente» hasta que un superusuario la aprueba en «Accesos → Créditos»
 *   (el pago es por fuera).
 * - Todos ven lo que cuesta el minuto de audio (los superusuarios lo cambian
 *   en «Accesos → Créditos»).
 * - Sin servidor todavía, lo dice arriba (modo demostración).
 *
 * La abren la cápsula de la sesión (`CreditsButton`) y el aviso de
 * «Transcribir» sin créditos. No hace: no cobra ni aprueba.
 */
import { useId, useState } from 'react';

import { useCreditPrices, useMyCredits, useRequestCredits } from '../../hooks/useCredits';
import type { Me } from '../../services/auth';
import { CREDIT_NOTE_MAX_CHARS, CREDIT_PACKS, MAX_CREDIT_REQUEST } from '../../services/credits';
import { minuteCost, STATUS_TONE } from '../../ui/credits';
import { formatMexicoCity } from '../../ui/dates';
import { CREDIT_TEXTS } from '../../ui/texts';
import { Modal } from '../Deliveries/Modal';
import { HudButton } from '../ui/HudButton';
import { HudChip } from '../ui/HudChip';
import { Icon } from '../ui/Icon';

/** Lo escrito en «Otra cantidad» como entero válido, o `null`. */
function customAmount(text: string): number | null {
  const value = Number(text.trim());
  return text.trim() !== '' && Number.isInteger(value) && value >= 1 && value <= MAX_CREDIT_REQUEST
    ? value
    : null;
}

export function MyCreditsDialog({ me, onClose }: { me: Me; onClose: () => void }) {
  const id = useId();
  const credits = useMyCredits(me);
  const ask = useRequestCredits();
  const price = minuteCost(useCreditPrices().data);
  const [pack, setPack] = useState<number | null>(null);
  const [other, setOther] = useState('');
  const [note, setNote] = useState('');
  const amount = other.trim() === '' ? pack : customAmount(other);
  const data = credits.data;
  const unlimited = data?.balance === null;

  return (
    <Modal title={CREDIT_TEXTS.title} onClose={onClose}>
      {data?.demo && (
        <p className="flex items-start gap-2 rounded border border-amber-300/30 bg-amber-300/5 px-3 py-2 text-xs text-amber-100">
          <Icon name="science" className="mt-px text-base" />
          <span>{CREDIT_TEXTS.demo}</span>
        </p>
      )}
      {credits.isPending && <p className="text-sm text-slate-400">Cargando…</p>}
      {credits.error && <p className="text-sm text-rose-300">{credits.error.message}</p>}
      {data && (
        <div className="creditos-saldo" data-estado={unlimited ? 'ilimitado' : undefined}>
          <Icon name="toll" className="creditos-saldo__icono" />
          <span className="creditos-saldo__cifra">
            {data.balance === null ? CREDIT_TEXTS.unlimited : CREDIT_TEXTS.balance(data.balance)}
          </span>
        </div>
      )}
      <p className="text-xs text-slate-400">
        {unlimited ? CREDIT_TEXTS.unlimitedHint : CREDIT_TEXTS.howItWorks}
      </p>
      {price !== undefined && (
        <p className="flex items-center gap-1.5 text-xs text-slate-300">
          <Icon name="toll" className="text-sm text-amber-300" />
          {CREDIT_TEXTS.minutePrice(price)}
        </p>
      )}

      {data && !unlimited && (
        <form
          className="space-y-3 border-t border-cyan-300/15 pt-3"
          onSubmit={(event) => {
            event.preventDefault();
            if (amount === null || ask.isPending) return;
            ask.mutate(
              { amount, note },
              {
                onSuccess: () => {
                  setPack(null);
                  setOther('');
                  setNote('');
                },
              },
            );
          }}
        >
          <div>
            <p className="text-sm font-medium text-slate-100">{CREDIT_TEXTS.askTitle}</p>
            <p className="text-xs text-slate-400">{CREDIT_TEXTS.askHint}</p>
          </div>
          <div role="group" aria-label={CREDIT_TEXTS.packsLabel} className="creditos-paquetes">
            {CREDIT_PACKS.map((value) => (
              <button
                key={value}
                type="button"
                aria-pressed={other.trim() === '' && pack === value}
                onClick={() => {
                  setPack(value);
                  setOther('');
                }}
                className="creditos-paquete"
              >
                <Icon name="toll" className="text-base" />
                {CREDIT_TEXTS.pack(value)}
              </button>
            ))}
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor={`${id}-otra`} className="mb-1 block text-xs text-slate-400">
                {CREDIT_TEXTS.other}
              </label>
              <input
                id={`${id}-otra`}
                value={other}
                inputMode="numeric"
                autoComplete="off"
                placeholder={CREDIT_TEXTS.otherPlaceholder}
                onChange={(event) => {
                  setOther(event.target.value.replace(/\D/g, ''));
                }}
                className="hud-input w-full"
              />
            </div>
            <div>
              <label htmlFor={`${id}-nota`} className="mb-1 block text-xs text-slate-400">
                {CREDIT_TEXTS.note}
              </label>
              <input
                id={`${id}-nota`}
                value={note}
                maxLength={CREDIT_NOTE_MAX_CHARS}
                placeholder={CREDIT_TEXTS.notePlaceholder}
                onChange={(event) => {
                  setNote(event.target.value);
                }}
                className="hud-input w-full"
              />
            </div>
          </div>
          {ask.error && (
            <p role="alert" className="text-xs text-rose-300">
              {ask.error.message}
            </p>
          )}
          {ask.isSuccess && (
            <p role="status" className="text-xs text-emerald-300">
              {CREDIT_TEXTS.asked}
            </p>
          )}
          <div className="flex justify-end">
            <HudButton
              type="submit"
              variant="solid"
              size="sm"
              disabled={amount === null || ask.isPending}
            >
              {ask.isPending ? CREDIT_TEXTS.asking : CREDIT_TEXTS.ask(amount)}
            </HudButton>
          </div>
        </form>
      )}

      {data && !unlimited && (
        <section className="border-t border-cyan-300/15 pt-3">
          <h3 className="mb-2 text-sm font-medium text-slate-100">{CREDIT_TEXTS.myRequests}</h3>
          {data.requests.length === 0 ? (
            <p className="text-xs text-slate-400">{CREDIT_TEXTS.noRequests}</p>
          ) : (
            <ul className="space-y-1.5">
              {data.requests.map((request) => (
                <li key={request.id} className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="text-slate-200">
                    {CREDIT_TEXTS.requestLine(request.amount, formatMexicoCity(request.createdAt))}
                  </span>
                  <HudChip tone={STATUS_TONE[request.status]}>
                    {CREDIT_TEXTS.status[request.status]}
                  </HudChip>
                  {request.note && <span className="text-slate-500">{request.note}</span>}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </Modal>
  );
}
