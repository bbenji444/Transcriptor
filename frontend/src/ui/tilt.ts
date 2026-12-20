/**
 * Inclinación de una tarjeta hacia el ratón (F8, rediseño «Cabina»,
 * ADR-0012): la tarjeta bajo el puntero gira unos grados hacia él y una luz
 * lo sigue. Aquí solo se calcula y se dejan cuatro variables de CSS en la
 * tarjeta (`--mx`, `--my`, `--rx`, `--ry`); cómo se ve lo decide la hoja de
 * estilos (`styles/transcriptor.css`), que además lo apaga con «reducir
 * movimiento».
 *
 * Lo usa la ficha del audio abierto (`AudioView`). No hace: no anima nada
 * por su cuenta ni toca tarjetas que no estén bajo el puntero.
 */
import type { PointerEvent } from 'react';

/** Grados que gira la tarjeta con el puntero en una orilla (medido a ojo en
 *  la maqueta: más se siente mareo, menos no se nota). Eran 3.5; Benji
 *  pidió menos inclinación el 21/12/2026: «se ve medio raro»). */
export const TILT_MAX_DEGREES = 1.2;

const PERCENT = 100;
const HALF = 0.5;
const TILT_VARIABLES = ['--mx', '--my', '--rx', '--ry'] as const;

export interface Tilt {
  /** Dónde está el puntero dentro de la tarjeta, en porcentaje. */
  mx: string;
  my: string;
  /** Giro sobre cada eje, en grados. */
  rx: string;
  ry: string;
}

/**
 * Calcula la luz y el giro de una tarjeta para un puntero.
 *
 * Args:
 *   rect: La caja de la tarjeta en la pantalla.
 *   x: Posición horizontal del puntero en la pantalla.
 *   y: Posición vertical del puntero en la pantalla.
 *
 * Returns:
 *   Las cuatro variables listas para CSS. Con una caja sin tamaño, el centro
 *   y sin giro.
 */
export function tiltOf(
  rect: Pick<DOMRect, 'left' | 'top' | 'width' | 'height'>,
  x: number,
  y: number,
): Tilt {
  const clamp = (value: number) => Math.min(1, Math.max(0, value));
  const fx = rect.width > 0 ? clamp((x - rect.left) / rect.width) : HALF;
  const fy = rect.height > 0 ? clamp((y - rect.top) / rect.height) : HALF;
  const degrees = (value: number) => `${(value * 2 * TILT_MAX_DEGREES).toFixed(2)}deg`;
  return {
    mx: `${(fx * PERCENT).toFixed(1)}%`,
    my: `${(fy * PERCENT).toFixed(1)}%`,
    // Arriba del centro la tarjeta se echa hacia atrás; a la derecha, gira a la derecha.
    rx: degrees(HALF - fy),
    ry: degrees(fx - HALF),
  };
}

function clearTilt(card: HTMLElement): void {
  for (const name of TILT_VARIABLES) card.style.removeProperty(name);
}

/**
 * Manejadores para el contenedor de las tarjetas: inclinan la que está bajo
 * el puntero (sus hijas directas) y sueltan las demás.
 *
 * Returns:
 *   `onPointerMove` y `onPointerLeave` para el contenedor.
 */
export function tiltHandlers(): {
  onPointerMove: (event: PointerEvent<HTMLElement>) => void;
  onPointerLeave: (event: PointerEvent<HTMLElement>) => void;
} {
  let active: HTMLElement | null = null;
  return {
    onPointerMove(event) {
      // Con el dedo no hay «pasar por encima»: la tarjeta se quedaría chueca.
      if (event.pointerType === 'touch') return;
      const container = event.currentTarget;
      let card = event.target instanceof HTMLElement ? event.target : null;
      while (card && card.parentElement !== container) card = card.parentElement;
      if (active && active !== card) clearTilt(active);
      active = card;
      if (!card) return;
      const tilt = tiltOf(card.getBoundingClientRect(), event.clientX, event.clientY);
      card.style.setProperty('--mx', tilt.mx);
      card.style.setProperty('--my', tilt.my);
      card.style.setProperty('--rx', tilt.rx);
      card.style.setProperty('--ry', tilt.ry);
    },
    onPointerLeave() {
      if (active) clearTilt(active);
      active = null;
    },
  };
}
