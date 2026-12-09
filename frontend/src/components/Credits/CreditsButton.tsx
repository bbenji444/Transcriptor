/**
 * El saldo de créditos en la cápsula de la sesión (Benji, 07/12/2026): las
 * monedas y cuántos quedan («∞» al superusuario). Con pocos se pinta ámbar y
 * sin ninguno, rojo. Al tocarlo abre «Mis créditos».
 *
 * Lo usa `Auth/UserCapsule`. No hace: no cobra ni pide créditos por su cuenta.
 */
import { useState } from 'react';

import { useMyCredits } from '../../hooks/useCredits';
import type { Me } from '../../services/auth';
import { creditLevel } from '../../ui/credits';
import { CREDIT_TEXTS } from '../../ui/texts';
import { Icon } from '../ui/Icon';
import { MyCreditsDialog } from './MyCreditsDialog';

export function CreditsButton({ me }: { me: Me }) {
  const credits = useMyCredits(me);
  const [open, setOpen] = useState(false);
  const balance = credits.data?.balance;
  const label = balance === undefined ? CREDIT_TEXTS.title : CREDIT_TEXTS.capsule(balance);

  return (
    <>
      <button
        type="button"
        className="user-capsule__credits"
        data-nivel={balance === undefined ? undefined : creditLevel(balance)}
        aria-label={label}
        title={label}
        onClick={() => {
          setOpen(true);
        }}
      >
        <Icon name="toll" className="text-lg" />
        <span className="user-capsule__credits-num">
          {balance === undefined
            ? '…'
            : balance === null
              ? CREDIT_TEXTS.unlimitedShort
              : balance.toLocaleString('es-MX')}
        </span>
      </button>
      {open && (
        <MyCreditsDialog
          me={me}
          onClose={() => {
            setOpen(false);
          }}
        />
      )}
    </>
  );
}
