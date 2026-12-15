/**
 * Transición de vista al cambiar de pantalla (F7, 3.7): solo si el
 * navegador la tiene y no se pidió reducir el movimiento; si no, el cambio
 * es inmediato.
 */
import { describe, expect, it, vi } from 'vitest';

import { swapWithTransition } from './viewTransition';

describe('swapWithTransition', () => {
  it('usa la transición del navegador cuando la tiene', () => {
    const swap = vi.fn();
    const doc = {
      startViewTransition: vi.fn(function (this: unknown, update: () => void) {
        // El navegador la llama sobre el documento y corre el cambio después.
        expect(this).toBe(doc);
        update();
      }),
    };
    expect(swapWithTransition(swap, false, doc)).toBe(true);
    expect(doc.startViewTransition).toHaveBeenCalledOnce();
    expect(swap).toHaveBeenCalledOnce();
  });

  it('cambia de inmediato si el navegador no la tiene (Firefox)', () => {
    const swap = vi.fn();
    expect(swapWithTransition(swap, false, {})).toBe(false);
    expect(swap).toHaveBeenCalledOnce();
  });

  it('cambia de inmediato si se pidió reducir el movimiento', () => {
    const swap = vi.fn();
    const doc = { startViewTransition: vi.fn() };
    expect(swapWithTransition(swap, true, doc)).toBe(false);
    expect(doc.startViewTransition).not.toHaveBeenCalled();
    expect(swap).toHaveBeenCalledOnce();
  });
});
