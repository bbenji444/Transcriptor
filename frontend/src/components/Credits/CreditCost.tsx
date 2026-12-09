/**
 * «Esto descontará N créditos de tu saldo» (Benji, 07/12/2026: «al momento
 * de confirmar cada petición debe de venir cuántos créditos se les van a
 * descontar de su saldo… ten en cuenta que esto puede cambiar»).
 *
 * Son las consultas por el precio de su compañía (los superusuarios lo ponen
 * en «Accesos → Créditos»), y se dice el detalle: «3 consultas × 2 créditos,
 * Telcel».
 *
 * Va antes de confirmar: en `Locate/ConfirmLookups` (buscar, volver a buscar
 * desde el historial y reintentar) y en las automáticas (`PlanSummary` y
 * `ConfirmAutomatic`). Dice cuántos tienes y cuántos te quedarán; si no
 * alcanzan, lo dice en ámbar. Al superusuario le dice que no se le descuentan.
 *
 * No hace: no cobra ni frena (Localizar ya frena sin créditos; el cobro es
 * del servidor). Mientras no llegan los precios no dice nada.
 */
import { useLookupCost, useMyBalance } from '../../hooks/useCredits';
import type { LookupSource } from '../../services/lookups';
import { CREDIT_TEXTS } from '../../ui/texts';
import { Icon } from '../ui/Icon';

interface CreditCostProps {
  /** Cuántas consultas se van a hacer. */
  count: number;
  /** La compañía: cada consulta cuesta su precio. */
  source: LookupSource | null;
  /** `automatic`: si no alcanzan, se saltan corridas (no se frena). */
  kind?: 'now' | 'automatic';
  className?: string;
}

export function CreditCost({ count, source, kind = 'now', className = '' }: CreditCostProps) {
  const { balance } = useMyBalance();
  const { cost: price, name } = useLookupCost(source);
  // Sin fin (las de antes, sin fecha de fin) no hay un total que decir.
  if (count <= 0 || !Number.isFinite(count) || price === undefined) return null;
  const total = count * price;
  const short = typeof balance === 'number' && balance < total;
  let text: string = CREDIT_TEXTS.cost(total, count, price, name);
  if (total === 0) text = CREDIT_TEXTS.costFree(name);
  else if (balance === null) text = CREDIT_TEXTS.costUnlimited(total, count, price, name);
  else if (typeof balance === 'number') {
    text += ' ';
    if (!short) text += CREDIT_TEXTS.costLeft(balance, balance - total);
    else
      text +=
        kind === 'automatic'
          ? CREDIT_TEXTS.costShortAuto(balance)
          : CREDIT_TEXTS.costShort(balance);
  }
  return (
    <p
      data-testid="costo-creditos"
      className={`flex items-start gap-1.5 text-xs ${short ? 'text-amber-200' : 'text-slate-300'} ${className}`}
    >
      <Icon name="toll" className="mt-px text-sm text-amber-300" />
      <span>{text}</span>
    </p>
  );
}
