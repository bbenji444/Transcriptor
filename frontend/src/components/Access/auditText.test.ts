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

  it('las carpetas usan su nombre', () => {
    expect(
      describeAudit(event('case.created', { after: { name: 'Robo Polanco' } }), PEOPLE),
    ).toMatchObject({
      text: 'Benjamín creó la carpeta «Robo Polanco»',
      group: 'cases',
    });
    expect(describeAudit(event('case.viewed'), PEOPLE).text).toBe('Benjamín abrió una carpeta');
  });

  it('los temas del diccionario: crear, renombrar, cambiar el color y borrar', () => {
    expect(
      describeAudit(event('dictionary.topic_created', { name: 'Robo', shared: true }), PEOPLE),
    ).toMatchObject({
      text: 'Benjamín creó el tema «Robo»',
      extra: 'del equipo',
      group: 'dictionary',
    });
    expect(
      describeAudit(event('dictionary.topic_created', { name: 'Mío', shared: false }), PEOPLE)
        .extra,
    ).toBe('personal');
    const renamed = event('dictionary.topic_updated', {
      before: { name: 'Armas', color: 'red' },
      after: { name: 'Armas de fuego', color: 'amber' },
    });
    expect(describeAudit(renamed, PEOPLE)).toMatchObject({
      text: 'Benjamín renombró el tema «Armas» a «Armas de fuego»',
      extra: 'y le cambió el color',
    });
    const recolored = event('dictionary.topic_updated', {
      before: { name: 'Armas', color: 'red' },
      after: { name: 'Armas', color: 'amber' },
    });
    expect(describeAudit(recolored, PEOPLE).text).toBe('Benjamín cambió el color del tema «Armas»');
    expect(
      describeAudit(event('dictionary.topic_deleted', { name: 'Armas', keywords: 5 }), PEOPLE),
    ).toMatchObject({ text: 'Benjamín borró el tema «Armas»', extra: 'con 5 palabras' });
    expect(
      describeAudit(event('dictionary.topic_deleted', { name: 'Vacío', keywords: 1 }), PEOPLE)
        .extra,
    ).toBe('con 1 palabra');
  });

  it('las palabras del diccionario: agregar, editar, borrar y pasar al equipo', () => {
    const added = event('dictionary.keyword_added', {
      topic: 'Narcotráfico',
      term: 'el pollo',
      meaning: 'Cocaína',
      shared: false,
    });
    expect(describeAudit(added, PEOPLE)).toMatchObject({
      text: 'Benjamín agregó «el pollo» a «Narcotráfico»',
      extra: '= Cocaína · personal',
      group: 'dictionary',
    });
    const changed = event('dictionary.keyword_updated', {
      topic: 'Narcotráfico',
      before: { term: 'el polo', meaning: 'Cocaína' },
      after: { term: 'el pollo', meaning: 'Cocaína' },
    });
    expect(describeAudit(changed, PEOPLE)).toMatchObject({
      text: 'Benjamín cambió «el polo» por «el pollo» en «Narcotráfico»',
      extra: null,
    });
    const meaning = event('dictionary.keyword_updated', {
      topic: 'Narcotráfico',
      before: { term: 'el pollo', meaning: '' },
      after: { term: 'el pollo', meaning: 'Cocaína' },
    });
    expect(describeAudit(meaning, PEOPLE)).toMatchObject({
      text: 'Benjamín editó «el pollo» en «Narcotráfico»',
      extra: 'ahora = Cocaína',
    });
    expect(
      describeAudit(event('dictionary.keyword_deleted', { term: 'el pollo' }), PEOPLE).text,
    ).toBe('Benjamín borró «el pollo» del diccionario');
    expect(
      describeAudit(event('dictionary.suggestion_dismissed', { term: 'la tía' }), PEOPLE).text,
    ).toBe('Benjamín descartó la clave sugerida «la tía»');
    const shared = event('dictionary.keyword_shared', {
      topic: 'Narcotráfico',
      term: 'el pollo',
      owner_id: 2,
    });
    expect(describeAudit(shared, PEOPLE)).toMatchObject({
      text: 'Benjamín pasó «el pollo» al equipo',
      extra: 'en «Narcotráfico» · era de Pepe López',
    });
  });

  it('volver a analizar: un audio, los suyos o todos', () => {
    expect(
      describeAudit(event('audio.reanalysis_requested', { name: 'nota.ogg' }), PEOPLE),
    ).toMatchObject({
      text: 'Benjamín pidió volver a analizar el audio «nota.ogg»',
      group: 'audios',
    });
    expect(describeAudit(event('audio.reanalysis_requested', { scope: 'mine' }), PEOPLE).text).toBe(
      'Benjamín pidió volver a analizar sus audios',
    );
    expect(describeAudit(event('audio.reanalysis_requested', { scope: 'all' }), PEOPLE).text).toBe(
      'Benjamín pidió volver a analizar todos los audios',
    );
  });

  it('volver a transcribir (F7): con cobro, o sin cobro si fue un superusuario', () => {
    expect(
      describeAudit(
        event('audio.retranscribe_requested', { name: 'nota.ogg', charged: true }),
        PEOPLE,
      ),
    ).toMatchObject({
      text: 'Benjamín pidió volver a transcribir «nota.ogg»',
      group: 'audios',
    });
    expect(
      describeAudit(
        event('audio.retranscribe_requested', { name: 'nota.ogg', charged: false }),
        PEOPLE,
      ).text,
    ).toBe('Benjamín pidió volver a transcribir «nota.ogg» (sin cobro)');
    expect(describeAudit(event('audio.retranscribe_requested'), PEOPLE).text).toBe(
      'Benjamín pidió volver a transcribir un audio',
    );
  });

  it('la corrección a mano (F7, parte 2) dice el renglón, qué cambió y el audio', () => {
    expect(
      describeAudit(
        event('audio.segment_edited', { name: 'nota.ogg', position: 11, fields: ['text'] }),
        PEOPLE,
      ),
    ).toMatchObject({
      text: 'Benjamín corrigió el renglón 12 (texto) del audio «nota.ogg»',
      group: 'audios',
    });
    expect(
      describeAudit(
        event('audio.segment_edited', {
          name: 'nota.ogg',
          position: 11,
          fields: ['text', 'speaker'],
        }),
        PEOPLE,
      ).text,
    ).toBe('Benjamín corrigió el renglón 12 (texto y hablante) del audio «nota.ogg»');
    expect(
      describeAudit(
        event('audio.segment_edited', { name: 'nota.ogg', position: 0, fields: ['speaker'] }),
        PEOPLE,
      ).text,
    ).toBe('Benjamín corrigió el renglón 1 (hablante) del audio «nota.ogg»');
    expect(describeAudit(event('audio.segment_edited'), PEOPLE).text).toBe(
      'Benjamín corrigió un renglón del audio sin nombre',
    );
  });

  it('restaurar el original (F7, parte 2) dice el renglón y el audio', () => {
    expect(
      describeAudit(event('audio.segment_restored', { name: 'nota.ogg', position: 11 }), PEOPLE),
    ).toMatchObject({
      text: 'Benjamín restauró el original del renglón 12 del audio «nota.ogg»',
      group: 'audios',
    });
    expect(
      describeAudit(event('audio.segment_restored', { name: 'nota.ogg', position: -1 }), PEOPLE)
        .text,
    ).toBe('Benjamín restauró el original de un renglón del audio «nota.ogg»');
  });

  it('nombrar a un participante dice la letra, nunca el nombre', () => {
    expect(
      describeAudit(
        event('audio.speaker_named', { name: 'nota.ogg', letter: 'A', cleared: false }),
        PEOPLE,
      ),
    ).toMatchObject({
      text: 'Benjamín le puso nombre a la letra A en el audio «nota.ogg»',
      group: 'audios',
    });
    expect(
      describeAudit(
        event('audio.speaker_named', { name: 'nota.ogg', letter: 'B', cleared: true }),
        PEOPLE,
      ).text,
    ).toBe('Benjamín le quitó el nombre a la letra B en el audio «nota.ogg»');
  });

  it('unir y separar letras (F7, parte 2) dicen las letras y cuántos renglones, sin texto', () => {
    expect(
      describeAudit(
        event('audio.speakers_merged', { name: 'nota.ogg', from: 'C', into: 'A', lines: 2 }),
        PEOPLE,
      ),
    ).toMatchObject({
      text: 'Benjamín unió la letra C con A en el audio «nota.ogg»',
      extra: '2 renglones',
      group: 'audios',
    });
    expect(
      describeAudit(
        event('audio.speakers_split', { name: 'nota.ogg', letter: 'C', lines: 1 }),
        PEOPLE,
      ),
    ).toMatchObject({
      text: 'Benjamín separó otra vez la letra C en el audio «nota.ogg»',
      extra: '1 renglón',
      group: 'audios',
    });
    // Un registro incompleto o raro no inventa letras.
    expect(describeAudit(event('audio.speakers_merged', { from: 'x y' }), PEOPLE)).toMatchObject({
      text: 'Benjamín unió dos letras de hablante en el audio sin nombre',
      extra: null,
    });
    expect(describeAudit(event('audio.speakers_split'), PEOPLE).text).toBe(
      'Benjamín separó otra vez una letra de hablante en el audio sin nombre',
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

  it('subir un audio dice su nombre, duración, costo y si fue a una carpeta', () => {
    expect(
      describeAudit(
        event('audio.uploaded', {
          name: 'llamada_01.opus',
          duration_seconds: 222.4,
          cost: 4,
          case_id: 3,
        }),
        PEOPLE,
      ),
    ).toMatchObject({
      text: 'Benjamín subió el audio «llamada_01.opus»',
      extra: '3:42 · 4 créditos al terminar · en una carpeta',
      group: 'audios',
      alert: false,
    });
    expect(
      describeAudit(
        event('audio.uploaded', { name: 'nota.ogg', duration_seconds: 7, cost: 1, case_id: null }),
        PEOPLE,
      ).extra,
    ).toBe('0:07 · 1 crédito al terminar');
  });

  it('escuchar, reintentar y borrar un audio', () => {
    expect(describeAudit(event('audio.played', {}, { entity_id: '12' }), PEOPLE)).toMatchObject({
      text: 'Benjamín escuchó un audio',
      extra: 'audio 12',
    });
    expect(describeAudit(event('audio.retried', { name: 'nota.ogg' }), PEOPLE).text).toBe(
      'Benjamín volvió a intentar el audio «nota.ogg»',
    );
    expect(
      describeAudit(event('audio.deleted', { name: 'nota.ogg', duration_seconds: 65 }), PEOPLE),
    ).toMatchObject({ text: 'Benjamín borró el audio «nota.ogg»', extra: '1:05' });
  });

  it('renombrar y mover un audio dicen qué cambió', () => {
    const rename = event('audio.updated', {
      before: { name: 'a.opus', case_id: null },
      after: { name: 'b.opus', case_id: null },
    });
    expect(describeAudit(rename, PEOPLE).text).toBe(
      'Benjamín renombró el audio «a.opus» a «b.opus»',
    );
    const move = event('audio.updated', {
      before: { name: 'a.opus', case_id: null },
      after: { name: 'a.opus', case_id: 3 },
    });
    expect(describeAudit(move, PEOPLE).text).toBe('Benjamín movió el audio «a.opus» a una carpeta');
    const out = event('audio.updated', {
      before: { name: 'a.opus', case_id: 3 },
      after: { name: 'a.opus', case_id: null },
    });
    expect(describeAudit(out, PEOPLE).text).toBe(
      'Benjamín movió el audio «a.opus» fuera de su carpeta',
    );
    const both = event('audio.updated', {
      before: { name: 'a.opus', case_id: null },
      after: { name: 'b.opus', case_id: 3 },
    });
    expect(describeAudit(both, PEOPLE)).toMatchObject({
      text: 'Benjamín renombró y movió el audio «a.opus»',
      extra: 'ahora «b.opus», a una carpeta',
    });
  });

  it('el borrado por antigüedad lo hace el sistema y el texto se queda', () => {
    const purged = event(
      'audio.purged',
      {},
      { actor: 'sistema', actor_name: null, entity_id: '9' },
    );
    expect(describeAudit(purged, PEOPLE)).toMatchObject({
      text: 'El sistema borró por antigüedad el archivo de un audio',
      extra: 'audio 9 · el texto se queda',
      group: 'audios',
    });
  });

  it('editar una carpeta dice si cambió de nombre, se cerró o se reabrió', () => {
    const rename = event('case.updated', {
      before: { name: 'Robo', status: 'open' },
      after: { name: 'Robo Polanco', status: 'open' },
    });
    expect(describeAudit(rename, PEOPLE).text).toBe(
      'Benjamín renombró la carpeta «Robo» a «Robo Polanco»',
    );
    const closed = event('case.updated', {
      before: { name: 'Robo', status: 'open' },
      after: { name: 'Robo', status: 'closed' },
    });
    expect(describeAudit(closed, PEOPLE).text).toBe('Benjamín cerró la carpeta «Robo»');
    const reopened = event('case.updated', {
      before: { name: 'Robo', status: 'closed' },
      after: { name: 'Robo', status: 'open' },
    });
    expect(describeAudit(reopened, PEOPLE).text).toBe('Benjamín reabrió la carpeta «Robo»');
    const notes = event('case.updated', {
      before: { name: 'Robo', status: 'open' },
      after: { name: 'Robo', status: 'open' },
    });
    expect(describeAudit(notes, PEOPLE).text).toBe('Benjamín editó la carpeta «Robo»');
  });

  it('compartir una carpeta dice con quién y a quién se le quitó', () => {
    const added = event('case.shared', { name: 'Robo', before: [], after: [2] });
    expect(describeAudit(added, PEOPLE).text).toBe(
      'Benjamín compartió la carpeta «Robo» con Pepe López',
    );
    const removed = event('case.shared', { name: 'Robo', before: [2], after: [] });
    expect(describeAudit(removed, PEOPLE).text).toBe(
      'Benjamín dejó de compartir la carpeta «Robo» con Pepe López',
    );
    const swapped = event('case.shared', { name: 'Robo', before: [2], after: [1, 7] });
    expect(describeAudit(swapped, PEOPLE)).toMatchObject({
      text: 'Benjamín cambió con quién se comparte la carpeta «Robo»',
      extra: 'ahora con Benjamín y una persona · ya no con Pepe López',
      group: 'cases',
    });
  });

  it('bajar el reporte de un audio dice el formato y el nombre, en «Reportes»', () => {
    const line = describeAudit(
      event(
        'report.audio_generated',
        { format: 'pdf', name: 'nota.ogg' },
        { entity_type: 'audios' },
      ),
      PEOPLE,
    );

    expect(line).toMatchObject({
      text: 'Benjamín bajó el reporte PDF del audio «nota.ogg»',
      extra: null,
      group: 'reports',
      alert: false,
    });
  });

  it('bajar el reporte de una carpeta dice cuántos audios trae', () => {
    const folder = (audios: unknown) =>
      describeAudit(
        event(
          'report.case_generated',
          { format: 'html', name: 'Robo', audios },
          { entity_type: 'cases' },
        ),
        PEOPLE,
      );

    expect(folder(3)).toMatchObject({
      text: 'Benjamín bajó el reporte HTML de la carpeta «Robo» (3 audios)',
      group: 'reports',
    });
    expect(folder(1).text).toBe('Benjamín bajó el reporte HTML de la carpeta «Robo» (1 audio)');
    expect(folder(0).text).toBe('Benjamín bajó el reporte HTML de la carpeta «Robo» (sin audios)');
    // Un registro sin la cifra no se rompe.
    expect(folder(undefined).text).toBe('Benjamín bajó el reporte HTML de la carpeta «Robo»');
  });

  it('borrar una carpeta usa su nombre', () => {
    expect(describeAudit(event('case.deleted', { name: 'Robo' }), PEOPLE).text).toBe(
      'Benjamín borró la carpeta «Robo»',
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
