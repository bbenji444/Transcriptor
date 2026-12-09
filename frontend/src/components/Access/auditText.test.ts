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

  it('casos y diccionario usan su nombre', () => {
    expect(
      describeAudit(event('case.created', { after: { name: 'Robo Polanco' } }), PEOPLE),
    ).toMatchObject({
      text: 'Benjamín creó el caso «Robo Polanco»',
      group: 'cases',
    });
    expect(describeAudit(event('case.viewed'), PEOPLE).text).toBe('Benjamín abrió un caso');
    expect(
      describeAudit(event('keyword.created', { after: { name: 'el pollo' } }), PEOPLE),
    ).toMatchObject({ text: 'Benjamín creó la palabra «el pollo»', group: 'dictionary' });
    expect(describeAudit(event('topic.deleted', { before: { name: 'Armas' } }), PEOPLE).text).toBe(
      'Benjamín borró el tema «Armas»',
    );
  });

  it('los créditos dicen a quién, cuántos y de cuánto a cuánto', () => {
    expect(
      describeAudit(event('credit.topped_up', { amount: 50, before: 10, after: 60 }), PEOPLE),
    ).toMatchObject({
      text: 'Benjamín recargó 50 créditos a Pepe López',
      extra: 'de 10 a 60',
      group: 'access',
    });
    expect(describeAudit(event('credit.balance_set', { before: 60, after: 0 }), PEOPLE).extra).toBe(
      'de 60 a 0',
    );
    expect(
      describeAudit(
        event('credit.price_changed', { name: 'Minuto de audio', before: 1, after: 2 }),
        PEOPLE,
      ),
    ).toMatchObject({ text: 'Benjamín cambió el precio de «Minuto de audio»', extra: 'de 1 a 2' });
    expect(
      describeAudit(event('credit.requested', { amount: 1, note: 'Caso X' }), PEOPLE),
    ).toMatchObject({ text: 'Benjamín pidió 1 crédito', extra: 'Caso X' });
    expect(describeAudit(event('credit.approved', { request_id: 4 }), PEOPLE).text).toBe(
      'Benjamín aprobó una solicitud de créditos',
    );
    expect(describeAudit(event('credit.rejected', { request_id: 4 }), PEOPLE).text).toBe(
      'Benjamín rechazó una solicitud de créditos',
    );
  });

  it('una acción que no conoce se muestra tal cual, sin romperse', () => {
    const line = describeAudit(event('algo.nuevo'), PEOPLE);

    expect(line).toMatchObject({ text: 'Benjamín: algo.nuevo', group: 'other', alert: false });
  });

  it('el filtro trae «Todo» primero', () => {
    expect(AUDIT_GROUPS[0]).toEqual({ value: 'all', label: 'Todo' });
  });
});

it('los grupos del filtro son los del servidor', () => {
  expect(AUDIT_GROUPS.map((group) => group.value)).toEqual([
    'all',
    'access',
    'audios',
    'reports',
    'cases',
    'dictionary',
  ]);
});
