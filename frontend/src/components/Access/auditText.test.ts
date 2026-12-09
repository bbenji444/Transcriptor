import { describe, expect, it } from 'vitest';

import type { AuditEvent } from '../../services/access';
import { AUDIT_GROUPS, describeAudit } from './auditText';

const PEOPLE = [
  { id: 1, username: 'benji', display_name: 'Benjamín' },
  { id: 2, username: 'pepe', display_name: 'Pepe López' },
];

function event(
  action: string,
  details: Record<string, unknown> = {},
  more: Partial<AuditEvent> = {},
): AuditEvent {
  return {
    id: 1,
    created_at: '2026-11-11T18:00:00Z',
    actor: 'benji',
    actor_name: 'Benjamín',
    action,
    entity_type: action.split('.')[0] ?? '',
    entity_id: '2',
    details,
    ip: '198.51.100.7',
    ...more,
  };
}

describe('frases de la bitácora', () => {
  it('dice quién vio la llave de quién, con la llave enmascarada y resaltada', () => {
    const line = describeAudit(
      event('access_key.revealed', { de: 'pepe', llave: 'orc_live_a1b2c3d4…' }),
      PEOPLE,
    );

    expect(line.text).toBe('Benjamín vio la llave de API de Pepe López');
    expect(line.extra).toBe('orc_live_a1b2c3d4…');
    expect(line.group).toBe('access');
    expect(line.alert).toBe(true);
  });

  it('distingue la llave de API de una llave de sistema', () => {
    expect(
      describeAudit(event('access_key.created', { para: 'pepe', etiqueta: 'Llave de API' }), PEOPLE)
        .text,
    ).toBe('Benjamín generó la llave de API de Pepe López');
    expect(
      describeAudit(event('access_key.created', { para: 'pepe', etiqueta: 'Laptop' }), PEOPLE).text,
    ).toBe('Benjamín creó una llave de sistema para Pepe López');
  });

  it('las entradas fallidas se resaltan y dicen el motivo', () => {
    const line = describeAudit(
      event('auth.login_failed', { motivo: 'contraseña' }, { actor: 'anonimo', actor_name: null }),
      PEOPLE,
    );

    expect(line).toMatchObject({ text: 'Entrada fallida', extra: 'contraseña', alert: true });
  });

  it('nombra a quien no es persona y a la persona editada por su id', () => {
    expect(
      describeAudit(
        event('user.password_reset', { username: 'pepe' }, { actor: 'consola', actor_name: null }),
        PEOPLE,
      ).text,
    ).toBe('La consola del servidor restableció la contraseña de Pepe López');
    expect(
      describeAudit(event('user.updated', { changes: { is_active: false } }), PEOPLE).text,
    ).toBe('Benjamín editó a Pepe López');
  });

  it('casos, conceptos y vínculos usan su nombre', () => {
    expect(describeAudit(event('case.created', { after: { name: 'Fosa SLP' } }), PEOPLE).text).toBe(
      'Benjamín creó el caso «Fosa SLP»',
    );
    expect(describeAudit(event('case.viewed'), PEOPLE).text).toBe('Benjamín abrió un caso');
    expect(
      describeAudit(event('concept.deleted', { before: { name: 'Secuestro' } }), PEOPLE).text,
    ).toBe('Benjamín borró el concepto «Secuestro»');
    expect(
      describeAudit(
        event('relationship.confirmed', {
          entity_a: { label: 'FGR' },
          entity_b: { label: 'Sinaloa' },
        }),
        PEOPLE,
      ).text,
    ).toBe('Benjamín confirmó un vínculo entre «FGR» y «Sinaloa»');
  });

  it('la propuesta de frases dice qué se pidió y cuántas dio', () => {
    const asked = { descripcion: 'robo de autos en Jalisco', frases: ['roban autos', 'x'] };
    const ok = describeAudit(event('concept.terms_suggested', asked), PEOPLE);
    const failed = describeAudit(
      event('concept.terms_suggested', { ...asked, frases: undefined, error: 'sin frases útiles' }),
      PEOPLE,
    );

    expect(ok.text).toBe(
      'Benjamín pidió a la IA las frases de un concepto («robo de autos en Jalisco»)',
    );
    expect([ok.extra, ok.group, ok.alert]).toEqual(['2 frases', 'concepts', false]);
    expect([failed.extra, failed.alert]).toEqual(['sin frases útiles', true]);
  });

  it('una acción que no conoce se muestra tal cual, sin romperse', () => {
    const line = describeAudit(event('algo.nuevo'), PEOPLE);

    expect(line).toMatchObject({ text: 'Benjamín: algo.nuevo', group: 'other', alert: false });
  });

  it('el filtro trae «Todo» primero', () => {
    expect(AUDIT_GROUPS[0]).toEqual({ value: 'all', label: 'Todo' });
  });
});

// Lo que registra el localizador (F6 y F7): antes salía «Benjamín:
// automatic_lookup.deleted» con la etiqueta «Otro», y los casos sin su nombre
// («creó un caso»), porque el localizador lo guarda en `nombre` (QA, 03/12/2026).
describe('frases de la bitácora del localizador', () => {
  const describe_ = (action: string, details: Record<string, unknown> = {}) =>
    describeAudit(event(action, details), PEOPLE);

  it('las carpetas de casos dicen su nombre', () => {
    const named = { nombre: 'Robo Polanco', estado: 'open' };
    expect(describe_('case.created', named).text).toBe('Benjamín creó el caso «Robo Polanco»');
    expect(
      describe_('case.updated', { before: named, after: { ...named, nombre: 'Robo' } }).text,
    ).toBe('Benjamín editó el caso «Robo»');
    expect(describe_('case.closed', { before: named, after: named }).text).toBe(
      'Benjamín cerró el caso «Robo Polanco»',
    );
    expect(describe_('case.deleted').text).toBe('Benjamín borró un caso');
  });

  it('los números de un caso, con el número tapado aparte', () => {
    const added = describe_('case.number_added', { numero: '55 •••• 0004', consulta: 7 });
    expect(added).toMatchObject({
      text: 'Benjamín agregó un número a un caso',
      extra: '55 •••• 0004',
      group: 'cases',
    });
    expect(describe_('case.number_removed', { numero: '55 •••• 0004' }).text).toBe(
      'Benjamín quitó un número de un caso',
    );
    const renamed = describe_('case.number_renamed', {
      numero: '55 •••• 0004',
      etiqueta: 'Demo — Galaxy S23',
    });
    expect(renamed).toMatchObject({
      text: 'Benjamín cambió la etiqueta de un número de un caso a «Demo — Galaxy S23»',
      extra: '55 •••• 0004',
      group: 'cases',
    });
    expect(describe_('case.number_renamed', { numero: '55 •••• 0004', etiqueta: '' }).text).toBe(
      'Benjamín quitó la etiqueta de un número de un caso',
    );
    expect(describe_('case.follow_started', { numero: '55 •••• 0004' }).text).toBe(
      'Benjamín empezó a seguir un número de un caso con una búsqueda automática',
    );
  });

  it('las búsquedas automáticas, en el grupo de búsquedas', () => {
    const draft = { numero: '55 •••• 6666', fuente: 'fuente_a', activa: true };
    const created = describe_('automatic_lookup.created', draft);
    expect(created).toMatchObject({
      text: 'Benjamín creó una búsqueda automática',
      extra: '55 •••• 6666',
      group: 'searches',
    });
    const change = { before: draft, after: { ...draft, activa: false } };
    expect(describe_('automatic_lookup.updated', change).text).toBe(
      'Benjamín editó una búsqueda automática',
    );
    expect(describe_('automatic_lookup.paused', change).text).toBe(
      'Benjamín pausó una búsqueda automática',
    );
    expect(describe_('automatic_lookup.resumed', change).text).toBe(
      'Benjamín reanudó una búsqueda automática',
    );
    expect(describe_('automatic_lookup.paused', change).extra).toBe('55 •••• 6666');
    expect(describe_('automatic_lookup.deleted').text).toBe(
      'Benjamín borró una búsqueda automática',
    );
  });

  it('las búsquedas del equipo y los reportes', () => {
    expect(describe_('team_lookups.viewed', { compania: 'fuente_a' })).toMatchObject({
      text: 'Benjamín revisó las búsquedas del equipo',
      group: 'searches',
    });
    expect(describe_('team_lookups.exported').text).toBe(
      'Benjamín exportó las búsquedas del equipo',
    );
    expect(
      describe_('report.case_generated', { formato: 'pdf', nombre: 'Robo Polanco', numeros: 2 }),
    ).toMatchObject({
      text: 'Benjamín generó el reporte PDF del caso «Robo Polanco»',
      group: 'reports',
    });
    expect(
      describe_('report.lookup_generated', { formato: 'html', numero: '55 •••• 0004' }),
    ).toMatchObject({
      text: 'Benjamín generó el reporte HTML de una consulta',
      extra: '55 •••• 0004',
    });
  });
});
