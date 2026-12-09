/**
 * Botón «Eliminar» que pide confirmación en el mismo lugar (27/10/2026).
 *
 * El primer clic no borra nada: cambia el botón por «¿Eliminar? · Sí, eliminar
 * · Cancelar». Así un clic por error no se lleva un caso o una búsqueda. Lo
 * eliminado además se puede deshacer (`UndoToast`).
 *
 * Con `icon`, el botón inicial es solo ese ícono (los renglones compactos de
 * los números de una carpeta, 02/12/2026); la confirmación es la misma.
 *
 * Teclado: al preguntar, el foco va a «Sí, eliminar» y Enter confirma (Benji,
 * 04/12/2026: «que Enter ya da por hecho que es aprobar»; antes, 03/12/2026,
 * iba a «Cancelar»): el primer clic ya pregunta, así que no borra por error.
 * Esc cancela, y al cancelar el foco regresa al botón inicial. El
 * Esc queda atendido (`preventDefault`): la ventana de afuera no se cierra.
 *
 * Lo usan el Historial y el detalle de un caso. No hace: no llama a la API
 * (recibe `onConfirm`).
 */
import { type ReactNode, useState } from 'react';

import { HudButton } from './ui/HudButton';

interface ConfirmDeleteProps {
  /** Qué se elimina, para el lector de pantalla («la búsqueda», «el caso»). */
  what: string;
  onConfirm: () => void;
  /** Mientras se elimina, los botones se apagan. */
  busy?: boolean;
  /** Texto del botón inicial. */
  label?: string;
  /** Verbo de la confirmación, en minúsculas («¿Revocar? · Sí, revocar»). */
  verb?: string;
  /**
   * El botón inicial es solo este ícono (renglones compactos, como los
   * números de una carpeta); su texto va en el `title` y el `aria-label`.
   */
  icon?: ReactNode;
}

export function ConfirmDelete({
  what,
  onConfirm,
  busy = false,
  label = 'Eliminar',
  verb = 'eliminar',
  icon,
}: ConfirmDeleteProps) {
  const [asking, setAsking] = useState(false);
  // Tras cancelar, el botón inicial vuelve con el foco (no al cargar la página).
  const [cancelled, setCancelled] = useState(false);
  const cancel = () => {
    setAsking(false);
    setCancelled(true);
  };
  if (!asking && icon) {
    return (
      <button
        type="button"
        className="hud-icon-btn confirmar-icono"
        aria-label={`${label} ${what}`}
        title={label}
        autoFocus={cancelled}
        onClick={() => {
          setAsking(true);
        }}
      >
        {icon}
      </button>
    );
  }
  if (!asking) {
    return (
      <HudButton
        variant="danger"
        size="sm"
        aria-label={`${label} ${what}`}
        autoFocus={cancelled}
        onClick={() => {
          setAsking(true);
        }}
      >
        {label}
      </HudButton>
    );
  }
  return (
    <span
      role="group"
      aria-label={`Confirmar: ${verb} ${what}`}
      className="hud-reveal flex items-center gap-2"
      onKeyDown={(event) => {
        if (event.key !== 'Escape' || event.defaultPrevented) return;
        event.preventDefault();
        // Como «Cancelar»: mientras se elimina no hace nada.
        if (!busy) cancel();
      }}
    >
      <span className="font-display text-[10px] tracking-[0.18em] text-rose-200 uppercase">
        ¿{verb.charAt(0).toUpperCase() + verb.slice(1)}?
      </span>
      <HudButton variant="danger" size="sm" disabled={busy} autoFocus onClick={onConfirm}>
        Sí, {verb}
      </HudButton>
      <HudButton variant="ghost" size="sm" disabled={busy} onClick={cancel}>
        Cancelar
      </HudButton>
    </span>
  );
}
