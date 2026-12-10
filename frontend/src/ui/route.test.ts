/**
 * La dirección de cada pantalla en el `#`: sección, id de lo abierto y la
 * sección de inicio cuando el rol no tiene la pedida.
 */
import { describe, expect, it } from 'vitest';

import type { Section } from '../services/auth';
import { audioHref, caseHref, parseRoute, sectionHref } from './route';

const ALL: readonly Section[] = ['transcribir', 'audios', 'casos', 'diccionario', 'accesos'];

describe('parseRoute', () => {
  it('lee la sección y el id de lo abierto', () => {
    expect(parseRoute('#/audios', ALL)).toEqual({ section: 'audios', id: null });
    expect(parseRoute('#/audios/12', ALL)).toEqual({ section: 'audios', id: 12 });
    expect(parseRoute('#/casos/3/', ALL)).toEqual({ section: 'casos', id: 3 });
  });

  it('sin # o con algo que no conoce, va a «Transcribir»', () => {
    expect(parseRoute('', ALL)).toEqual({ section: 'transcribir', id: null });
    expect(parseRoute('#/localizar', ALL)).toEqual({ section: 'transcribir', id: null });
    expect(parseRoute('#/audios/abc', ALL)).toEqual({ section: 'transcribir', id: null });
  });

  it('una sección que el rol no tiene lleva a «Transcribir»', () => {
    expect(parseRoute('#/accesos', ['transcribir', 'audios'])).toEqual({
      section: 'transcribir',
      id: null,
    });
  });

  it('solo «Audios» y «Casos» abren algo por su id', () => {
    expect(parseRoute('#/accesos/4', ALL)).toEqual({ section: 'accesos', id: null });
    expect(parseRoute('#/audios/0', ALL)).toEqual({ section: 'audios', id: null });
  });
});

it('arma los enlaces sin nada más que la sección y el id', () => {
  expect(audioHref(12)).toBe('#/audios/12');
  expect(caseHref(3)).toBe('#/casos/3');
  expect(sectionHref('audios')).toBe('#/audios');
});
