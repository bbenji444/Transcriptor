// @vitest-environment jsdom
/** Selector de hora de la consola: mouse, teclado, Escape y `aria-*`. */
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { HudTimePicker } from './HudTimePicker';

function Harness({ initial = '', onChange }: { initial?: string; onChange?: (v: string) => void }) {
  const [value, setValue] = useState(initial);
  return (
    <>
      <HudTimePicker
        label="Hora nueva"
        value={value}
        onChange={(next) => {
          setValue(next);
          onChange?.(next);
        }}
      />
      <button type="button">afuera</button>
    </>
  );
}

const trigger = () => screen.getByRole('button', { name: /^Hora nueva/ });
const dialog = () => screen.getByRole('dialog', { name: 'Elegir hora: Hora nueva' });
const column = (name: 'Horas' | 'Minutos') => within(dialog()).getByRole('listbox', { name });
const selected = (name: 'Horas' | 'Minutos') =>
  within(column(name)).getByRole('option', { selected: true }).textContent;

afterEach(cleanup);

describe('HudTimePicker', () => {
  // Benji, 04/12/2026: giraba la rueda a las 11:30, tocaba «Listo» y se
  // quedaba en la hora propuesta. jsdom no dibuja: se le da a cada renglón su lugar.
  /** Pone la columna como si estuviera girada hasta `index` (renglones de 30 px). */
  function scrollTo(name: 'Horas' | 'Minutos', index: number) {
    const ROW = 30;
    const list = column(name);
    const box = { top: 0, height: ROW * 5, bottom: ROW * 5, left: 0, right: 0, width: 0 };
    list.getBoundingClientRect = () => ({ ...box, x: 0, y: 0, toJSON: () => box });
    Array.from(list.children).forEach((child, i) => {
      // La del centro (75 px) es la de `index`.
      const top = (i - index) * ROW + 2 * ROW;
      const row = { top, height: ROW, bottom: top + ROW, left: 0, right: 0, width: 0 };
      (child as HTMLElement).getBoundingClientRect = () => ({
        ...row,
        x: 0,
        y: top,
        toJSON: () => row,
      });
    });
    fireEvent.scroll(list);
  }

  it('girar la rueda y tocar «Listo» elige lo que quedó al centro', () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);

    fireEvent.click(trigger());
    scrollTo('Horas', 11);
    scrollTo('Minutos', 30);
    // Sin esperar a que la rueda se asiente.
    fireEvent.click(within(dialog()).getByRole('button', { name: 'Listo' }));
    expect(onChange).toHaveBeenCalledWith('11:30');
  });

  /**
   * Dibuja la columna con `index` al centro y con un `scrollTo` que todavía
   * no llega: así queda una columna que se desliza sola, a medio camino.
   */
  function midGlide(name: 'Horas' | 'Minutos', index: number) {
    const ROW = 30;
    const VISIBLE = 5;
    const list = column(name);
    const box = {
      top: 0,
      height: ROW * VISIBLE,
      bottom: ROW * VISIBLE,
      left: 0,
      right: 0,
      width: 0,
    };
    list.getBoundingClientRect = () => ({ ...box, x: 0, y: 0, toJSON: () => box });
    Object.defineProperty(list, 'clientHeight', { value: ROW * VISIBLE, configurable: true });
    Object.defineProperty(list, 'scrollHeight', {
      value: ROW * list.children.length,
      configurable: true,
    });
    list.scrollTop = (index - 2) * ROW;
    list.scrollTo = () => undefined;
    Array.from(list.children).forEach((child, i) => {
      const top = (i - index) * ROW + 2 * ROW;
      const row = { top, height: ROW, bottom: top + ROW, left: 0, right: 0, width: 0 };
      (child as HTMLElement).getBoundingClientRect = () => ({
        ...row,
        x: 0,
        y: top,
        toJSON: () => row,
      });
      Object.defineProperty(child, 'offsetTop', { value: i * ROW, configurable: true });
      Object.defineProperty(child, 'offsetHeight', { value: ROW, configurable: true });
    });
  }

  // 04/12/2026 (QA): «2», «1», derecha, «3», «0» y Enter de inmediato
  // guardaba la hora propuesta: Enter leía la hora que aún pasaba bajo la banda mientras
  // la columna se deslizaba hacia la elegida.
  it('Enter mientras la columna se desliza sola elige la hora tecleada', () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);

    fireEvent.click(trigger());
    midGlide('Horas', 12);
    midGlide('Minutos', 0);
    fireEvent.keyDown(column('Horas'), { key: '2' });
    fireEvent.keyDown(column('Horas'), { key: '1' });
    fireEvent.keyDown(column('Horas'), { key: 'ArrowRight' });
    fireEvent.keyDown(column('Minutos'), { key: '3' });
    fireEvent.keyDown(column('Minutos'), { key: '0' });
    // Un paso del deslizamiento: no es la rueda, no cambia lo elegido.
    fireEvent.scroll(column('Minutos'));
    fireEvent.keyDown(column('Minutos'), { key: 'Enter' });

    expect(onChange).toHaveBeenCalledWith('21:30');
  });

  it('la rueda toma la columna aunque se esté deslizando sola', () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);

    fireEvent.click(trigger());
    midGlide('Horas', 12);
    fireEvent.keyDown(column('Horas'), { key: 'ArrowDown' });
    fireEvent.wheel(column('Horas'));
    scrollTo('Horas', 15);
    fireEvent.click(within(dialog()).getByRole('button', { name: 'Listo' }));

    expect(onChange).toHaveBeenCalledWith('15:00');
  });

  it('al quedarse quieta la rueda, la del centro queda elegida', () => {
    vi.useFakeTimers();
    try {
      render(<Harness />);
      fireEvent.click(trigger());
      // Las dos columnas seguidas: girar los minutos no cancela las horas.
      scrollTo('Horas', 14);
      scrollTo('Minutos', 45);
      act(() => {
        vi.advanceTimersByTime(200);
      });
      expect(selected('Horas')).toBe('14');
      expect(selected('Minutos')).toBe('45');
    } finally {
      vi.useRealTimers();
    }
  });

  it('«placeholder» y «doneLabel» cambian el hueco y el botón', () => {
    render(
      <HudTimePicker
        label="Hora nueva"
        value=""
        placeholder="+ Hora"
        doneLabel="Agregar"
        onChange={() => undefined}
      />,
    );
    expect(trigger().textContent).toContain('+ Hora');
    fireEvent.click(trigger());
    expect(within(dialog()).getByRole('button', { name: 'Agregar' })).toBeTruthy();
  });
  it('cerrado: dice su nombre, la hora y que abre un diálogo', () => {
    render(<Harness initial="07:30" />);

    const field = trigger();
    expect(field.getAttribute('aria-label')).toBe('Hora nueva: 07:30');
    expect(field.getAttribute('aria-haspopup')).toBe('dialog');
    expect(field.getAttribute('aria-expanded')).toBe('false');
    expect(field.textContent).toContain('07:30');
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('sin hora muestra el hueco y abre en el mediodía', () => {
    render(<Harness />);

    expect(trigger().textContent).toContain('--:--');
    fireEvent.click(trigger());
    expect(trigger().getAttribute('aria-expanded')).toBe('true');
    expect(selected('Horas')).toBe('12');
    expect(selected('Minutos')).toBe('00');
  });

  it('con el mouse: la hora pasa a los minutos y el minuto elige y cierra', () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);

    fireEvent.click(trigger());
    fireEvent.click(within(column('Horas')).getByRole('option', { name: '14' }));
    expect(onChange).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(column('Minutos'));
    fireEvent.click(within(column('Minutos')).getByRole('option', { name: '45' }));

    expect(onChange).toHaveBeenCalledWith('14:45');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(trigger().textContent).toContain('14:45');
    expect(document.activeElement).toBe(trigger());
  });

  it('con el teclado: flechas, cambio de columna, cifras y Enter', () => {
    const onChange = vi.fn();
    render(<Harness initial="08:00" onChange={onChange} />);

    fireEvent.keyDown(trigger(), { key: 'ArrowDown' });
    const hours = column('Horas');
    expect(document.activeElement).toBe(hours);
    fireEvent.keyDown(hours, { key: 'ArrowDown' });
    fireEvent.keyDown(hours, { key: 'ArrowDown' });
    expect(selected('Horas')).toBe('10');
    expect(hours.getAttribute('aria-activedescendant')).toBe(
      within(hours).getByRole('option', { name: '10' }).id,
    );
    fireEvent.keyDown(hours, { key: 'End' });
    expect(selected('Horas')).toBe('23');
    fireEvent.keyDown(hours, { key: '7' });
    expect(selected('Horas')).toBe('07');

    fireEvent.keyDown(hours, { key: 'ArrowRight' });
    const minutes = column('Minutos');
    expect(document.activeElement).toBe(minutes);
    fireEvent.keyDown(minutes, { key: 'ArrowUp' });
    expect(selected('Minutos')).toBe('00');
    // Re Pág baja cuatro renglones; los minutos van de uno en uno (02/12/2026).
    fireEvent.keyDown(minutes, { key: 'PageDown' });
    expect(selected('Minutos')).toBe('04');
    fireEvent.keyDown(minutes, { key: 'ArrowDown' });
    expect(selected('Minutos')).toBe('05');
    fireEvent.keyDown(minutes, { key: 'Enter' });

    expect(onChange).toHaveBeenCalledWith('07:05');
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('Escape cierra sin cambiar la hora', () => {
    const onChange = vi.fn();
    render(<Harness initial="08:00" onChange={onChange} />);

    fireEvent.click(trigger());
    fireEvent.keyDown(column('Horas'), { key: 'ArrowDown' });
    fireEvent.keyDown(column('Horas'), { key: 'Escape' });

    expect(onChange).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(trigger().textContent).toContain('08:00');
    expect(document.activeElement).toBe(trigger());
  });

  it('un clic afuera cierra sin cambiar', () => {
    const onChange = vi.fn();
    render(<Harness initial="08:00" onChange={onChange} />);

    fireEvent.click(trigger());
    fireEvent.pointerDown(screen.getByRole('button', { name: 'afuera' }));

    expect(screen.queryByRole('dialog')).toBeNull();
    expect(onChange).not.toHaveBeenCalled();
  });

  // Benji, 04/12/2026: sin hora, la rueda empieza en las 12:00 (antes 09:00);
  // nada se elige hasta aceptar.
  it('sin hora propone las 12:00 y Enter la acepta', () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);

    fireEvent.click(trigger());
    expect(selected('Horas')).toBe('12');
    expect(selected('Minutos')).toBe('00');
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.keyDown(column('Horas'), { key: 'Enter' });

    expect(onChange).toHaveBeenCalledWith('12:00');
  });

  it('«Listo» elige la hora armada', () => {
    const onChange = vi.fn();
    render(<Harness initial="08:00" onChange={onChange} />);

    fireEvent.click(trigger());
    fireEvent.keyDown(column('Horas'), { key: 'ArrowUp' });
    fireEvent.click(within(dialog()).getByRole('button', { name: 'Listo' }));

    expect(onChange).toHaveBeenCalledWith('07:00');
  });

  it('un minuto fuera del paso de 5 sigue en la lista', () => {
    render(<Harness initial="08:07" />);

    fireEvent.click(trigger());
    expect(selected('Minutos')).toBe('07');
  });

  it('apagado no abre', () => {
    render(<HudTimePicker label="Hora nueva" value="" onChange={vi.fn()} disabled />);

    fireEvent.click(trigger());
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});
