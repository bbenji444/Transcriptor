/**
 * Cada registro de la bitácora en una frase en español (pantalla «Accesos»).
 *
 * La bitácora guarda acciones técnicas (`access_key.revealed`) y sus datos;
 * aquí se vuelven frases para un analista: «Benji vio la llave de API de
 * Pepe». Los nombres salen de la lista de personas de «Accesos».
 *
 * Viene del localizador, con los grupos del transcriptor (los mismos que
 * `app/domain/audit_trail.py`): entradas y llaves (con los créditos), audios,
 * reportes, casos y diccionario. Cada fase agrega las frases de lo suyo (F3:
 * subir, escuchar, renombrar, mover, reintentar y borrar audios, el borrado
 * por antigüedad, y las carpetas; F4: el diccionario y «Volver a analizar»;
 * F5: los reportes de un audio y de una carpeta; F7: «Volver a transcribir»,
 * con o sin cobro, la corrección a mano de un renglón y su restauración, y
 * unir dos letras de hablante y separarlas otra vez).
 *
 * No hace: no pide datos al servidor ni decide qué se ve (solo superusuarios).
 */
import type { AuditEvent, AuditGroup } from '../../services/access';
import { formatSeconds } from '../../ui/audios';
import { joinNames } from '../../ui/texts';
import type { ChipTone } from '../ui/HudChip';

/** Una persona, para poner su nombre en lugar de su usuario. */
export interface AuditPerson {
  id: number;
  username: string;
  display_name: string;
}

export interface AuditLine {
  /** La frase: «Benji vio la llave de API de Pepe». */
  text: string;
  /** Un dato corto extra (llave enmascarada, motivo, notas), o null. */
  extra: string | null;
  /** Grupo del registro, para su etiqueta. */
  group: Exclude<AuditGroup, 'all'> | 'other';
  /** Para resaltarlo: entradas fallidas y llaves vistas. */
  alert: boolean;
}

/** Los grupos del filtro, con su nombre en pantalla. */
export const AUDIT_GROUPS: readonly { value: AuditGroup; label: string }[] = [
  { value: 'all', label: 'Todo' },
  { value: 'access', label: 'Entradas, llaves y créditos' },
  { value: 'audios', label: 'Audios' },
  { value: 'reports', label: 'Reportes' },
  { value: 'cases', label: 'Casos' },
  { value: 'dictionary', label: 'Diccionario' },
];

export const GROUP_LABEL: Record<AuditLine['group'], string> = {
  access: 'Acceso',
  audios: 'Audio',
  reports: 'Reporte',
  cases: 'Caso',
  dictionary: 'Diccionario',
  other: 'Otro',
};

export const GROUP_TONE: Record<AuditLine['group'], ChipTone> = {
  access: 'slate',
  audios: 'cyan',
  reports: 'green',
  cases: 'amber',
  dictionary: 'violet',
  other: 'slate',
};

// Lo de antes del punto en la acción, por grupo (igual que el servidor,
// app/domain/audit_trail.py).
const GROUP_OF_PREFIX: Record<string, Exclude<AuditGroup, 'all'>> = {
  auth: 'access',
  user: 'access',
  access_key: 'access',
  credit: 'access',
  audio: 'audios',
  transcript: 'audios',
  analysis: 'audios',
  report: 'reports',
  case: 'cases',
  // F4: todo el diccionario va con un solo prefijo (dictionary.topic_created,
  // dictionary.keyword_added…).
  dictionary: 'dictionary',
};

// Quienes no son personas: comandos, la carga inicial, el modo desarrollo.
const NOT_PEOPLE: Record<string, string> = {
  consola: 'La consola del servidor',
  semilla: 'La carga inicial',
  anonimo: 'Alguien sin cuenta',
  desarrollo: 'Modo desarrollo',
  trabajador: 'El trabajador',
  // Lo que hace el servidor solo, como borrar los archivos viejos (audio.purged).
  sistema: 'El sistema',
};

const VERBS: Record<string, string> = {
  created: 'creó',
  updated: 'editó',
  deleted: 'borró',
  closed: 'cerró',
  reopened: 'reabrió',
  viewed: 'abrió',
  shared: 'compartió',
};

// [con nombre, sin nombre]: «la carpeta «X»» o «una carpeta» (en la
// pantalla, los casos son carpetas de audios).
const NOUNS: Record<string, [string, string]> = {
  case: ['la carpeta', 'una carpeta'],
};

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null;
}

function record(value: unknown): Record<string, unknown> {
  return typeof value === 'object' && value !== null ? (value as Record<string, unknown>) : {};
}

function quoted(value: string | null): string {
  return value ? `«${value}»` : '';
}

/** «1 crédito» o «N créditos», si es un número. */
function credits(value: unknown): string | null {
  if (typeof value !== 'number') return null;
  return value === 1 ? '1 crédito' : `${value.toLocaleString('es-MX')} créditos`;
}

/** «3:42», si es un número de segundos. */
function duration(value: unknown): string | null {
  return typeof value === 'number' && value >= 0 ? formatSeconds(value) : null;
}

/** Los ids de una lista (`case.shared` guarda las personas antes y después). */
function ids(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : [];
}

/** Junta los datos cortos que haya («3:42 · 4 créditos»), o null. */
function joined(parts: readonly (string | null)[]): string | null {
  const present = parts.filter((part): part is string => part !== null);
  return present.length > 0 ? present.join(' · ') : null;
}

/** «de 2 a 5», si el registro trae antes y después. */
function change(details: Record<string, unknown>): string | null {
  const { before, after } = details;
  return typeof before === 'number' && typeof after === 'number'
    ? `de ${before.toLocaleString('es-MX')} a ${after.toLocaleString('es-MX')}`
    : null;
}

/**
 * «el renglón 13» (o, con `of`, «del renglón 13»), contado desde 1 como lo
 * cuenta una persona (la bitácora guarda la posición desde 0, como los
 * hallazgos); si no viene, «un renglón» («de un renglón»).
 */
function row(position: unknown, of = false): string {
  if (typeof position === 'number' && Number.isInteger(position) && position >= 0) {
    return `${of ? 'del' : 'el'} renglón ${String(position + 1)}`;
  }
  return of ? 'de un renglón' : 'un renglón';
}

/** Una letra de hablante («C», «A2»), o null si el registro trae otra cosa. */
function speakerLetter(value: unknown): string | null {
  return typeof value === 'string' && /^[A-Z][0-9]{0,2}$/.test(value) ? value : null;
}

/** «1 renglón» o «N renglones», si es una cuenta. */
function lineCount(value: unknown): string | null {
  if (typeof value !== 'number' || !Number.isInteger(value) || value < 0) return null;
  return value === 1 ? '1 renglón' : `${value.toLocaleString('es-MX')} renglones`;
}

/** Lo que se corrigió de un renglón: «texto», «hablante» o «texto y hablante». */
function editedFields(value: unknown): string | null {
  const fields = Array.isArray(value) ? value : [];
  const names = [
    fields.includes('text') ? 'texto' : null,
    fields.includes('speaker') ? 'hablante' : null,
  ].filter((name): name is string => name !== null);
  return names.length > 0 ? names.join(' y ') : null;
}

type Line = (sentence: string, extra?: string | null, alert?: boolean) => AuditLine;

/**
 * `audio.updated`: renombrar, mover o las dos cosas (guarda el nombre y la
 * carpeta de antes y de después).
 */
function audioUpdated(
  who: string,
  before: Record<string, unknown>,
  after: Record<string, unknown>,
  line: Line,
): AuditLine {
  const oldName = text(before.name);
  const newName = text(after.name);
  const renamed = oldName !== null && newName !== null && oldName !== newName;
  const moved = before.case_id !== after.case_id;
  const audio = `el audio ${quoted(oldName ?? newName) || 'sin nombre'}`;
  const where = typeof after.case_id === 'number' ? 'a una carpeta' : 'fuera de su carpeta';
  if (renamed && moved) {
    return line(`${who} renombró y movió ${audio}`, `ahora ${quoted(newName)}, ${where}`);
  }
  if (renamed) return line(`${who} renombró ${audio} a ${quoted(newName)}`);
  if (moved) return line(`${who} movió ${audio} ${where}`);
  return line(`${who} editó ${audio}`);
}

/**
 * `case.updated`: renombrar, cerrar o reabrir una carpeta (guarda el nombre
 * y el estado de antes y de después; si solo cambiaron las notas, no hay
 * diferencia y se dice «editó»).
 */
function caseUpdated(
  who: string,
  before: Record<string, unknown>,
  after: Record<string, unknown>,
  line: Line,
): AuditLine {
  const oldName = text(before.name);
  const newName = text(after.name);
  const renamed = oldName !== null && newName !== null && oldName !== newName;
  const status = after.status !== before.status ? text(after.status) : null;
  const folder = `la carpeta ${quoted(newName ?? oldName) || 'sin nombre'}`;
  const statusVerb = status === 'closed' ? 'cerró' : 'reabrió';
  if (renamed && status) {
    return line(`${who} renombró y ${statusVerb} ${folder}`, `antes ${quoted(oldName)}`);
  }
  if (renamed) {
    return line(`${who} renombró la carpeta ${quoted(oldName)} a ${quoted(newName)}`);
  }
  if (status) return line(`${who} ${statusVerb} ${folder}`);
  return line(`${who} editó ${folder}`);
}

/** «con 1 palabra» o «con N palabras», si es un número. */
function words(value: unknown): string | null {
  if (typeof value !== 'number') return null;
  return value === 1 ? 'con 1 palabra' : `con ${value.toLocaleString('es-MX')} palabras`;
}

/** «el reporte PDF» o «el reporte HTML» (o solo «el reporte»). */
function reportOf(format: unknown): string {
  const name = text(format);
  return name ? `el reporte ${name.toUpperCase()}` : 'el reporte';
}

/** «1 audio», «3 audios» o «sin audios», si es un número. */
function audioCount(value: unknown): string | null {
  if (typeof value !== 'number') return null;
  if (value === 0) return 'sin audios';
  return value === 1 ? '1 audio' : `${value.toLocaleString('es-MX')} audios`;
}

/**
 * `dictionary.topic_updated`: renombrar un tema, cambiarle el color o las
 * dos cosas (guarda el nombre y el color de antes y de después).
 */
function topicUpdated(
  who: string,
  before: Record<string, unknown>,
  after: Record<string, unknown>,
  line: Line,
): AuditLine {
  const oldName = text(before.name);
  const newName = text(after.name);
  const renamed = oldName !== null && newName !== null && oldName !== newName;
  const recolored = before.color !== after.color;
  if (renamed) {
    return line(
      `${who} renombró el tema ${quoted(oldName)} a ${quoted(newName)}`,
      recolored ? 'y le cambió el color' : null,
    );
  }
  const name = quoted(newName ?? oldName) || 'sin nombre';
  if (recolored) return line(`${who} cambió el color del tema ${name}`);
  return line(`${who} editó el tema ${name}`);
}

/**
 * `dictionary.keyword_updated`: cambiar una palabra o lo que significa
 * (guarda los dos de antes y de después, y el tema).
 */
function keywordUpdated(
  who: string,
  topic: string | null,
  before: Record<string, unknown>,
  after: Record<string, unknown>,
  line: Line,
): AuditLine {
  const oldTerm = text(before.term);
  const newTerm = text(after.term);
  const where = topic ? ` en ${quoted(topic)}` : '';
  const meaning = text(after.meaning);
  const newMeaning = before.meaning !== after.meaning && meaning ? `ahora = ${meaning}` : null;
  if (oldTerm !== null && newTerm !== null && oldTerm !== newTerm) {
    return line(`${who} cambió ${quoted(oldTerm)} por ${quoted(newTerm)}${where}`, newMeaning);
  }
  return line(`${who} editó ${quoted(newTerm ?? oldTerm) || 'una palabra'}${where}`, newMeaning);
}

/** Arma la frase de un registro. */
export function describeAudit(event: AuditEvent, people: readonly AuditPerson[]): AuditLine {
  const byName = new Map(people.map((p) => [p.username, p.display_name]));
  const byId = new Map(people.map((p) => [String(p.id), p.display_name]));
  const who = event.actor_name ?? NOT_PEOPLE[event.actor] ?? event.actor;
  const person = (username: unknown) => {
    const name = text(username);
    return name ? (byName.get(name) ?? name) : null;
  };
  const target = person(event.details.username) ?? byId.get(event.entity_id) ?? 'una persona';
  const [prefix = '', verb = ''] = event.action.split('.');
  const group = GROUP_OF_PREFIX[prefix] ?? 'other';
  const d = event.details;
  const line: Line = (sentence, extra = null, alert = false) => ({
    text: sentence,
    extra,
    group,
    alert,
  });

  switch (event.action) {
    case 'auth.login': {
      const method = text(d.metodo);
      return line(`${who} entró`, method ? `con ${method.replace('+', ' y ')}` : null);
    }
    case 'auth.login_failed':
      return line(
        event.actor === 'anonimo' ? 'Entrada fallida' : `Entrada fallida de ${who}`,
        text(d.motivo) ?? text(d.llave),
        true,
      );
    case 'auth.totp_setting':
      return line(
        d.pedir_codigo === true
          ? `${who} prendió el código al entrar`
          : `${who} apagó el código al entrar`,
      );
    case 'user.created':
      return line(`${who} dio de alta a ${target}`);
    case 'user.updated':
      return line(`${who} editó a ${target}`);
    case 'user.deleted':
      return line(`${who} borró a ${text(record(d.before).display_name) ?? target}`);
    case 'user.password_reset':
      return line(`${who} restableció la contraseña de ${target}`);
    case 'user.password_changed':
      return line(`${who} cambió su contraseña`);
    case 'user.totp_enrolled':
      return line(`${who} conectó Microsoft Authenticator`);
    case 'user.totp_reset':
      return line(`${who} reinició el autenticador de ${target}`);
    case 'access_key.created': {
      const owner = person(d.para) ?? 'una persona';
      return line(
        text(d.etiqueta) === 'Llave de API'
          ? `${who} generó la llave de API de ${owner}`
          : `${who} creó una llave de sistema para ${owner}`,
        text(d.llave),
      );
    }
    case 'access_key.revealed':
      return line(
        `${who} vio la llave de API de ${person(d.de) ?? 'una persona'}`,
        text(d.llave),
        true,
      );
    case 'access_key.revoked':
      return line(`${who} revocó una llave`);
    // Créditos (ADR-0005). Antes salían como «Benjamín: credit.price_changed».
    case 'credit.requested':
      return line(`${who} pidió ${credits(d.amount) ?? 'créditos'}`, text(d.note));
    case 'credit.approved':
      return line(`${who} aprobó una solicitud de créditos`);
    case 'credit.rejected':
      return line(`${who} rechazó una solicitud de créditos`);
    case 'credit.topped_up':
      return line(`${who} recargó ${credits(d.amount) ?? 'créditos'} a ${target}`, change(d));
    case 'credit.balance_set':
      return line(`${who} ajustó el saldo de ${target}`, change(d));
    case 'credit.price_changed':
      return line(
        `${who} cambió el precio ${text(d.name) ? `de ${quoted(text(d.name))}` : 'del minuto de audio'}`,
        change(d),
      );
    // Audios (F3). El nombre del audio solo vive aquí y en la base, nunca en
    // los logs (CLAUDE.md §6.1).
    case 'audio.uploaded': {
      const cost = credits(d.cost);
      return line(
        `${who} subió el audio ${quoted(text(d.name)) || 'sin nombre'}`,
        joined([
          duration(d.duration_seconds),
          cost === null ? null : `${cost} al terminar`,
          typeof d.case_id === 'number' ? 'en una carpeta' : null,
        ]),
      );
    }
    case 'audio.played':
      // Se registra al empezar a escucharlo; el registro no lleva el nombre.
      return line(`${who} escuchó un audio`, event.entity_id ? `audio ${event.entity_id}` : null);
    case 'audio.updated':
      return audioUpdated(who, record(d.before), record(d.after), line);
    case 'audio.retried':
      return line(`${who} volvió a intentar el audio ${quoted(text(d.name)) || 'sin nombre'}`);
    case 'audio.deleted':
      return line(
        `${who} borró el audio ${quoted(text(d.name)) || 'sin nombre'}`,
        duration(d.duration_seconds),
      );
    case 'audio.purged':
      return line(
        `${who} borró por antigüedad el archivo de un audio`,
        joined([event.entity_id ? `audio ${event.entity_id}` : null, 'el texto se queda']),
      );
    // F4: uno (guarda su nombre) o todos los de quien pide («scope»).
    case 'audio.reanalysis_requested': {
      const name = text(d.name);
      if (name) return line(`${who} pidió volver a analizar el audio ${quoted(name)}`);
      return line(
        d.scope === 'all'
          ? `${who} pidió volver a analizar todos los audios`
          : `${who} pidió volver a analizar sus audios`,
      );
    }
    // F7: un superusuario en un audio ajeno no cobra («charged: false»).
    case 'audio.retranscribe_requested': {
      const name = quoted(text(d.name)) || 'un audio';
      const free = d.charged === false ? ' (sin cobro)' : '';
      return line(`${who} pidió volver a transcribir ${name}${free}`);
    }
    // F7, parte 2: la corrección a mano guarda el renglón y qué se cambió,
    // nunca el texto (CLAUDE.md §6.1).
    case 'audio.segment_edited': {
      const fields = editedFields(d.fields);
      const audio = quoted(text(d.name)) || 'sin nombre';
      return line(
        `${who} corrigió ${row(d.position)}${fields ? ` (${fields})` : ''} del audio ${audio}`,
      );
    }
    case 'audio.segment_restored': {
      const audio = quoted(text(d.name)) || 'sin nombre';
      return line(`${who} restauró el original ${row(d.position, true)} del audio ${audio}`);
    }
    // F7, parte 2: unir dos letras de hablante y separarlas otra vez
    // (ADR-0008); las letras y cuántos renglones, nunca el texto.
    case 'audio.speakers_merged': {
      const audio = quoted(text(d.name)) || 'sin nombre';
      const from = speakerLetter(d.from);
      const into = speakerLetter(d.into);
      const what = from && into ? `la letra ${from} con ${into}` : 'dos letras de hablante';
      return line(`${who} unió ${what} en el audio ${audio}`, lineCount(d.lines));
    }
    case 'audio.speakers_split': {
      const audio = quoted(text(d.name)) || 'sin nombre';
      const letter = speakerLetter(d.letter);
      const what = letter ? `la letra ${letter}` : 'una letra de hablante';
      return line(`${who} separó otra vez ${what} en el audio ${audio}`, lineCount(d.lines));
    }
    // El nombre de un participante (16/12/2026): la letra, nunca el nombre.
    case 'audio.speaker_named': {
      const audio = quoted(text(d.name)) || 'sin nombre';
      const letter = speakerLetter(d.letter);
      const what = letter ? `a la letra ${letter}` : 'a un participante';
      const verb = d.cleared === true ? 'le quitó el nombre' : 'le puso nombre';
      return line(`${who} ${verb} ${what} en el audio ${audio}`);
    }
    // Diccionario (F4).
    case 'dictionary.topic_created':
      return line(
        `${who} creó el tema ${quoted(text(d.name)) || 'sin nombre'}`,
        d.shared === true ? 'del equipo' : 'personal',
      );
    case 'dictionary.topic_updated':
      return topicUpdated(who, record(d.before), record(d.after), line);
    case 'dictionary.topic_deleted':
      return line(
        `${who} borró el tema ${quoted(text(d.name)) || 'sin nombre'}`,
        words(d.keywords),
      );
    case 'dictionary.keyword_added': {
      const meaning = text(d.meaning);
      return line(
        `${who} agregó ${quoted(text(d.term)) || 'una palabra'} a ${quoted(text(d.topic)) || 'un tema'}`,
        joined([meaning ? `= ${meaning}` : null, d.shared === true ? 'del equipo' : 'personal']),
      );
    }
    case 'dictionary.keyword_updated':
      return keywordUpdated(who, text(d.topic), record(d.before), record(d.after), line);
    case 'dictionary.keyword_deleted':
      return line(`${who} borró ${quoted(text(d.term)) || 'una palabra'} del diccionario`);
    // F9: una clave sugerida que la persona no quiso (solo para ella).
    case 'dictionary.suggestion_dismissed':
      return line(`${who} descartó la clave sugerida ${quoted(text(d.term)) || 'sin nombre'}`);
    case 'dictionary.keyword_shared': {
      const topic = text(d.topic);
      const ownerName =
        typeof d.owner_id === 'number' ? (byId.get(String(d.owner_id)) ?? null) : null;
      return line(
        `${who} pasó ${quoted(text(d.term)) || 'una palabra'} al equipo`,
        joined([topic ? `en ${quoted(topic)}` : null, ownerName ? `era de ${ownerName}` : null]),
      );
    }
    // Reportes (F5): guardan el formato, el nombre y, el de una carpeta,
    // cuántos audios trae.
    case 'report.audio_generated':
      return line(
        `${who} bajó ${reportOf(d.format)} del audio ${quoted(text(d.name)) || 'sin nombre'}`,
      );
    case 'report.case_generated': {
      const count = audioCount(d.audios);
      return line(
        `${who} bajó ${reportOf(d.format)} de la carpeta ${quoted(text(d.name)) || 'sin nombre'}${count ? ` (${count})` : ''}`,
      );
    }
    // Carpetas (F3).
    case 'case.updated':
      return caseUpdated(who, record(d.before), record(d.after), line);
    case 'case.shared': {
      const before = ids(d.before);
      const after = ids(d.after);
      const names = (list: readonly string[]) =>
        joinNames(list.map((id) => byId.get(id) ?? 'una persona'));
      const added = after.filter((id) => !before.includes(id));
      const removed = before.filter((id) => !after.includes(id));
      const folder = `la carpeta ${quoted(text(d.name)) || 'sin nombre'}`;
      if (added.length > 0 && removed.length === 0) {
        return line(`${who} compartió ${folder} con ${names(added)}`);
      }
      if (removed.length > 0 && added.length === 0) {
        return line(`${who} dejó de compartir ${folder} con ${names(removed)}`);
      }
      return line(
        `${who} cambió con quién se comparte ${folder}`,
        joined([
          added.length > 0 ? `ahora con ${names(added)}` : null,
          removed.length > 0 ? `ya no con ${names(removed)}` : null,
        ]),
      );
    }
    default:
      break;
  }

  const action = VERBS[verb];
  const noun = NOUNS[prefix];
  if (!action || !noun) return line(`${who}: ${event.action}`);
  const after = record(d.after);
  const before = record(d.before);
  const name =
    text(d.label) ??
    text(after.name) ??
    text(before.name) ??
    text(d.name) ??
    text(after.nombre) ??
    text(before.nombre) ??
    text(d.nombre);
  const subject = name ? `${noun[0]} ${quoted(name)}`.trim() : noun[1];
  return line(`${who} ${action} ${subject}`);
}
