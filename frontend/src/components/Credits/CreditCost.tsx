/**
 * «Al terminar se descontarán N créditos de tu saldo». Viene de
 * `CreditCost` del localizador (Benji, 07/12/2026: «al momento de confirmar
 * cada petición debe de venir cuántos créditos se les van a descontar de su
 * saldo… ten en cuenta que esto puede cambiar»), adaptado al minuto de audio
 * (ADR-0005).
 *
 * Son los minutos empezados del audio por el precio del minuto (los
 * superusuarios lo ponen en «Accesos → Créditos»), y se dice el detalle:
 * «3 minutos × 2 créditos».
 *
 * Va antes de subir un audio (F3). Dice cuántos tienes y cuántos te
 * quedarán; si no alcanzan, lo dice en ámbar. Al superusuario le dice que no
 * se le descuentan.
 *
 * No hace: no cobra ni frena (el cobro y el freno son del servidor). Mientras
 * no llegan los precios no dice nada.
 */
import { useAudioCost, useCreditPrices, useMyBalance } from '../../hooks/useCredits';
import { billableMinutes, minuteCost } from '../../ui/credits';
import { CREDIT_TEXTS } from '../../ui/texts';
import { Icon } from '../ui/Icon';

interface CreditCostProps {
  /** Lo que dura el audio, en segundos. */
  durationSeconds: number;
  className?: string;
}

export function CreditCost({ durationSeconds, className = '' }: CreditCostProps) {
  const { balance } = useMyBalance();
  const price = minuteCost(useCreditPrices().data);
  const total = useAudioCost(durationSeconds);
  if (durationSeconds <= 0 || !Number.isFinite(durationSeconds)) return null;
  if (price === undefined || total === undefined) return null;
  const minutes = billableMinutes(durationSeconds);
  const short = typeof balance === 'number' && balance < total;
  let text: string = CREDIT_TEXTS.cost(total, minutes, price);
  if (total === 0) text = CREDIT_TEXTS.costFree;
  else if (balance === null) text = CREDIT_TEXTS.costUnlimited(total, minutes, price);
  else if (typeof balance === 'number') {
    text += ` ${short ? CREDIT_TEXTS.costShort(balance) : CREDIT_TEXTS.costLeft(balance, balance - total)}`;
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
