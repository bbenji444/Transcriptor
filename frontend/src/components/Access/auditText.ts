/**
 * Cada registro de la bitácora en una frase en español (pantalla «Accesos»).
 *
 * La bitácora guarda acciones técnicas (`access_key.revealed`) y sus datos;
 * aquí se vuelven frases para un analista: «Benji vio la llave de API de
 * Pepe». Los nombres salen de la lista de personas de «Accesos».
 *
 * Viene del localizador, con los grupos del transcriptor (los mismos que
 * `app/domain/audit_trail.py`): entradas y llaves (con los créditos), audios,
 * reportes, casos y diccionario. Cada fase agrega las frases de lo suyo.
 *
 * No hace: no pide datos al servidor ni decide qué se ve (solo superusuarios).
 */
import type { AuditEvent, AuditGroup } from '../../services/access';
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
  topic: 'dictionary',
  keyword: 'dictionary',
};

// Quienes no son personas: comandos, la carga inicial, el modo desarrollo.
const NOT_PEOPLE: Record<string, string> = {
  consola: 'La consola del servidor',
  semilla: 'La carga inicial',
  anonimo: 'Alguien sin cuenta',
  desarrollo: 'Modo desarrollo',
  trabajador: 'El trabajador',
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

// [con nombre, sin nombre]: «el caso «X»» o «un caso».
const NOUNS: Record<string, [string, string]> = {
  case: ['el caso', 'un caso'],
  topic: ['el tema', 'un tema'],
  keyword: ['la palabra', 'una palabra'],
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

/** «de 2 a 5», si el registro trae antes y después. */
function change(details: Record<string, unknown>): string | null {
  const { before, after } = details;
  return typeof before === 'number' && typeof after === 'number'
    ? `de ${before.toLocaleString('es-MX')} a ${after.toLocaleString('es-MX')}`
    : null;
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
  const line = (sentence: string, extra: string | null = null, alert = false): AuditLine => ({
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
