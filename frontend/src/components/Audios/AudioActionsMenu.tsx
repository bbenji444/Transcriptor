/**
 * «Más acciones» de un audio (rediseño del 16/12/2026): un botón con tres
 * puntos que abre una lista corta (renombrar, mover, volver a transcribir,
 * reintentar…). Así el encabezado solo deja a la vista lo que más se usa
 * («Generar reporte» y «Volver a analizar») y no seis botones iguales.
 *
 * La lista se abre con un pequeño despliegue (quieto con «reducir
 * movimiento»), se cierra con Esc, con un clic afuera o al elegir, y el foco
 * va a la primera opción al abrir y regresa al botón al cerrar con Esc.
 *
 * Lo usa `AudioView`. No hace: no sabe qué hace cada opción (`onSelect`).
 */
import { type CSSProperties, type KeyboardEvent, useEffect, useId, useRef, useState } from 'react';

import { AUDIO_TEXTS } from '../../ui/texts';
import { Icon, type IconName } from '../ui/Icon';

export interface AudioAction {
  id: string;
  icon: IconName;
  label: string;
  /** Lo que dice al pasar el ratón (por qué está apagada, o qué hace). */
  title?: string;
  disabled?: boolean;
  onSelect: () => void;
}

interface AudioActionsMenuProps {
  actions: readonly AudioAction[];
  /** El `id` del botón, para regresarle el foco desde una ventana. */
  id?: string;
}

export function AudioActionsMenu({ actions, id }: AudioActionsMenuProps) {
  const ownId = useId();
  const buttonId = id ?? `${ownId}-boton`;
  const menuId = `${ownId}-menu`;
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  // Un clic afuera la cierra.
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => {
      if (event.target instanceof Node && !box.current?.contains(event.target)) setOpen(false);
    };
    document.addEventListener('pointerdown', outside);
    return () => {
      document.removeEventListener('pointerdown', outside);
    };
  }, [open]);

  // Al abrir, el foco va a la primera opción que se puede usar.
  useEffect(() => {
    if (!open) return;
    box.current?.querySelector<HTMLElement>('[role="menuitem"]:not([aria-disabled])')?.focus();
  }, [open]);

  if (actions.length === 0) return null;

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape' && open) {
      event.preventDefault();
      setOpen(false);
      button.current?.focus();
      return;
    }
    if (!open || (event.key !== 'ArrowDown' && event.key !== 'ArrowUp')) return;
    event.preventDefault();
    const items = Array.from(box.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? []);
    const at = items.findIndex((item) => item === document.activeElement);
    const step = event.key === 'ArrowDown' ? 1 : -1;
    items[(at + step + items.length) % items.length]?.focus();
  };

  return (
    <div ref={box} className="tr-mas" onKeyDown={onKeyDown}>
      <button
        ref={button}
        id={buttonId}
        type="button"
        className="hud-icon-btn tr-mas-boton"
        aria-label={AUDIO_TEXTS.moreActions}
        title={AUDIO_TEXTS.moreActions}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        onClick={() => {
          setOpen((was) => !was);
        }}
      >
        <Icon name="more_horiz" />
      </button>
      {open && (
        <div id={menuId} role="menu" aria-labelledby={buttonId} className="tr-mas-lista">
          {actions.map((action, index) => (
            <button
              key={action.id}
              type="button"
              role="menuitem"
              className="tr-mas-opcion"
              style={{ '--i': index } as CSSProperties}
              title={action.title}
              aria-disabled={action.disabled ? true : undefined}
              onClick={() => {
                if (action.disabled) return;
                setOpen(false);
                action.onSelect();
              }}
            >
              <Icon name={action.icon} />
              <span>{action.label}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
