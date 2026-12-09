/** Cálculos del selector de hora: leer, escribir, columnas y hacia dónde abre. */
import { describe, expect, it } from 'vitest';

import {
  clampIndex,
  formatTime,
  hourOptions,
  minuteOptions,
  parseTime,
  PICKER_HEIGHT,
  PICKER_WIDTH,
  pickerPlacement,
} from './timePicker';

describe('parseTime y formatTime', () => {
  it('lee horas de 24 h y rechaza lo demás', () => {
    expect(parseTime('07:30')).toEqual({ hour: 7, minute: 30 });
    expect(parseTime('23:59')).toEqual({ hour: 23, minute: 59 });
    expect(parseTime('24:00')).toBeNull();
    expect(parseTime('7:30')).toBeNull();
    expect(parseTime('')).toBeNull();
    expect(parseTime(undefined)).toBeNull();
  });

  it('escribe con dos cifras', () => {
    expect(formatTime({ hour: 7, minute: 5 })).toBe('07:05');
  });
});

describe('columnas', () => {
  it('las horas van de 0 a 23', () => {
    const hours = hourOptions();
    expect(hours).toHaveLength(24);
    expect(hours[0]).toBe(0);
    expect(hours.at(-1)).toBe(23);
  });

  it('los minutos van de 5 en 5 y conservan uno fuera del paso', () => {
    // Todos los minutos, de uno en uno (Benji, 02/12/2026).
    expect(minuteOptions()).toEqual(Array.from({ length: 60 }, (_, minute) => minute));
    expect(minuteOptions(15, 7)).toEqual([0, 7, 15, 30, 45]);
    expect(minuteOptions(15, 30)).toEqual([0, 15, 30, 45]);
  });

  it('un paso fuera de rango se acota', () => {
    expect(minuteOptions(0)).toHaveLength(60);
    expect(minuteOptions(90)).toEqual([0, 30]);
  });

  it('el teclado no se sale de la columna', () => {
    expect(clampIndex(0, -1, 24)).toBe(0);
    expect(clampIndex(22, 4, 24)).toBe(23);
    expect(clampIndex(5, 1, 24)).toBe(6);
    expect(clampIndex(0, 1, 0)).toBe(-1);
  });
});

describe('pickerPlacement', () => {
  const viewport = { width: 1000, height: 800 };

  it('abre hacia abajo si cabe', () => {
    const place = pickerPlacement({ top: 100, bottom: 130, left: 50 }, viewport);
    expect(place).toEqual({ left: 50, above: false, top: 136 });
  });

  it('abre hacia arriba si abajo no cabe', () => {
    const place = pickerPlacement({ top: 700, bottom: 730, left: 50 }, viewport);
    expect(place.above).toBe(true);
    expect(place.bottom).toBe(800 - 700 + 6);
    expect(700 - PICKER_HEIGHT).toBeGreaterThan(0);
  });

  it('no se sale por la derecha ni por la izquierda', () => {
    expect(pickerPlacement({ top: 100, bottom: 130, left: 990 }, viewport).left).toBe(
      1000 - PICKER_WIDTH - 12,
    );
    expect(pickerPlacement({ top: 100, bottom: 130, left: -20 }, viewport).left).toBe(12);
  });
});
