// @vitest-environment jsdom
/**
 * El almacén de «Casos» (`store/cases.ts`): el periodo de cada carpeta vive
 * solo en la memoria de la pestaña, uno por carpeta, y de entrada es «Todo».
 */
import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';

import { ALL_TIME } from '../ui/casePeriod';
import { useCasePeriod, useCasesStore } from './cases';

beforeEach(() => {
  useCasesStore.getState().back();
  useCasesStore.setState({ periods: {} });
});

describe('el periodo de cada carpeta', () => {
  it('de entrada es «Todo»', () => {
    const { result } = renderHook(() => useCasePeriod(3));
    expect(result.current).toEqual(ALL_TIME);
  });

  it('cada carpeta lleva el suyo y salir de ella no lo olvida', () => {
    const { result } = renderHook(() => [useCasePeriod(3), useCasePeriod(6)] as const);
    act(() => {
      useCasesStore.getState().setPeriod(3, { kind: 'week' });
    });
    expect(result.current[0]).toEqual({ kind: 'week' });
    expect(result.current[1]).toEqual(ALL_TIME);

    act(() => {
      useCasesStore.getState().open(6);
      useCasesStore.getState().setPeriod(6, { kind: 'custom', from: '2026-12-01', to: null });
      useCasesStore.getState().back();
    });
    expect(result.current[0]).toEqual({ kind: 'week' });
    expect(result.current[1]).toEqual({ kind: 'custom', from: '2026-12-01', to: null });
  });

  it('no se guarda en el navegador', () => {
    useCasesStore.getState().setPeriod(3, { kind: 'month' });
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });
});

describe('los números prendidos al abrir la carpeta (ADR-0008)', () => {
  const ORDER = ['5550000001', '5550000004', '5550006666'];

  it('se ponen una sola vez por visita y dicen si se guardan los cambios', () => {
    const store = useCasesStore.getState();
    store.open(3);
    store.restore(3, { shown: ['5550006666', '5550000004'], watching: '5550006666' }, ORDER);
    expect(useCasesStore.getState()).toMatchObject({
      watching: '5550006666',
      shown: ['5550000004', '5550006666'],
      restoredId: 3,
      savesView: true,
    });

    // Lo que la persona cambie después no lo pisa otra lectura.
    useCasesStore.getState().setShown(['5550006666']);
    useCasesStore.getState().restore(3, { shown: ORDER, watching: null }, ORDER);
    expect(useCasesStore.getState().shown).toEqual(['5550006666']);
  });

  it('el número con que se abrió la carpeta gana como principal', () => {
    useCasesStore.getState().open(3, '5550000004');
    useCasesStore.getState().restore(3, { shown: ['5550000001'], watching: '5550000001' }, ORDER);
    expect(useCasesStore.getState()).toMatchObject({
      watching: '5550000004',
      shown: ['5550000001', '5550000004'],
    });
  });

  it('sin poder leer lo guardado arranca como siempre y no guarda; otra carpeta no cuenta', () => {
    useCasesStore.getState().open(3);
    useCasesStore.getState().restore(6, { shown: ORDER, watching: null }, ORDER);
    expect(useCasesStore.getState().restoredId).toBeNull();

    useCasesStore.getState().restore(3, null, ORDER);
    expect(useCasesStore.getState()).toMatchObject({
      watching: null,
      shown: [],
      restoredId: 3,
      savesView: false,
    });

    // Volver a la lista olvida la visita.
    useCasesStore.getState().back();
    expect(useCasesStore.getState()).toMatchObject({ restoredId: null, savesView: false });
  });
});
