// @vitest-environment jsdom
/**
 * La silueta de lo que carga (F7, 3.6): cada forma con sus piezas y, para
 * el lector de pantalla, solo que está cargando.
 */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { AudioSkeleton } from './AudioSkeleton';

afterEach(() => {
  cleanup();
});

describe('AudioSkeleton', () => {
  it('un audio: título, onda y seis renglones', () => {
    const { container } = render(<AudioSkeleton kind="view" />);
    expect(container.firstElementChild?.getAttribute('aria-busy')).toBe('true');
    expect(screen.getByText('Cargando audio…').className).toBe('sr-only');
    expect(container.querySelectorAll('.tr-skel--onda')).toHaveLength(1);
    expect(container.querySelectorAll('.tr-skel--linea')).toHaveLength(6);
  });

  it('la lista: cinco renglones', () => {
    const { container } = render(<AudioSkeleton kind="table" />);
    expect(container.querySelectorAll('.tr-skel-fila')).toHaveLength(5);
    expect(
      container.querySelector('.tr-skel-fila')?.parentElement?.getAttribute('aria-hidden'),
    ).toBe('true');
  });

  it('la cola: dos renglones', () => {
    const { container } = render(<AudioSkeleton kind="queue" />);
    expect(container.querySelectorAll('.tr-skel-renglon')).toHaveLength(2);
  });
});
