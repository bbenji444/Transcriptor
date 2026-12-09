/**
 * Frases del transcriptor, juntas para revisarlas de una vez (CLAUDE.md
 * §6.2). Las del localizador que siguen sirviendo (créditos, el selector de
 * hora) vienen de su `ui/texts.ts`; cada fase agrega aquí las de su pantalla.
 */

/** Frases del selector de hora (`HudTimePicker`, del localizador). */
export const TEXTS = {
  timePickerDialog: (label: string) => `Elegir hora: ${label}`,
  timePickerHours: 'Horas',
  timePickerMinutes: 'Minutos',
  timePickerDone: 'Listo',
  timePickerEmpty: '--:--',
} as const;

/** Una sección del menú: su título, de qué trata y, mientras no llega, qué falta. */
interface SectionText {
  title: string;
  description: string;
  pending: string;
}

/**
 * Las secciones del menú (docs/ESPECIFICACION.md §4). `pending` lo usa
 * `SectionPlaceholder` mientras la fase de esa pantalla no llega.
 */
export const SECTION_TEXTS: Readonly<
  Record<'transcribir' | 'audios' | 'casos' | 'diccionario', SectionText>
> = {
  transcribir: {
    title: 'Transcribir',
    description: 'Sube un audio: se transcribe, se buscan los temas de interés y se resume.',
    pending: 'La carga y transcripción de audios llega en la fase 3.',
  },
  audios: {
    title: 'Audios',
    description: 'Los audios que se han transcrito, con su estado, sus temas y su reporte.',
    pending: 'El historial de audios llega en la fase 3.',
  },
  casos: {
    title: 'Casos',
    description: 'Carpetas de audios de una misma investigación, compartidas con quien se elija.',
    pending: 'Las carpetas de audios llegan en la fase 3.',
  },
  diccionario: {
    title: 'Diccionario',
    description:
      'Los temas y las palabras clave que se buscan, también las claves que usan los criminales.',
    pending: 'El diccionario de temas y claves llega en la fase 4.',
  },
};

/** «1 crédito» o «N créditos». */
function credits(count: number): string {
  return count === 1 ? '1 crédito' : `${count.toLocaleString('es-MX')} créditos`;
}

/** «1 minuto» o «N minutos». */
function minutes(count: number): string {
  return count === 1 ? '1 minuto' : `${count.toLocaleString('es-MX')} minutos`;
}

/** «3 minutos × 2 créditos». */
function costDetail(minutesCount: number, price: number): string {
  return `${minutes(minutesCount)} × ${credits(price)}`;
}

/**
 * Créditos de transcripción (ADR-0005; del localizador, adaptados al minuto
 * de audio): el saldo en la cápsula de la sesión, «Mis créditos», el aviso
 * al subir un audio y «Accesos → Créditos».
 */
export const CREDIT_TEXTS = {
  title: 'Mis créditos',
  unlimited: 'Ilimitados',
  unlimitedShort: '∞',
  capsule: (balance: number | null) =>
    balance === null
      ? 'Créditos: ilimitados'
      : `Créditos: ${balance.toLocaleString('es-MX')}. Ver o pedir más`,
  balance: credits,
  howItWorks:
    'Cada audio que se transcribe gasta el precio del minuto por cada minuto empezado (35 s cuentan como 1). Si la transcripción falla, no se cobra.',
  minutePrice: (cost: number) => `Precio por minuto de audio: ${credits(cost)}.`,
  unlimitedHint: 'Eres superusuario: tus audios no gastan créditos.',
  demo: 'Demostración: el servidor todavía no guarda créditos. Lo que cambies aquí se borra al recargar.',
  askTitle: 'Pedir más créditos',
  askHint: 'Un superusuario revisa tu solicitud y te los suma. El pago se arregla por fuera.',
  pack: (amount: number) => amount.toLocaleString('es-MX'),
  packsLabel: 'Cuántos créditos',
  other: 'Otra cantidad',
  otherPlaceholder: 'Ej. 300',
  note: 'Para qué (opcional)',
  notePlaceholder: 'Por ejemplo: Caso 123',
  ask: (amount: number | null) =>
    amount === null ? 'Elige cuántos' : `Pedir ${amount.toLocaleString('es-MX')} créditos`,
  asking: 'Enviando…',
  asked: 'Listo: tu solicitud quedó pendiente.',
  myRequests: 'Mis solicitudes',
  noRequests: 'Todavía no has pedido créditos.',
  status: {
    pending: 'Pendiente',
    approved: 'Aprobada',
    rejected: 'Rechazada',
  },
  requestLine: (amount: number, when: string) =>
    `${amount.toLocaleString('es-MX')} créditos · ${when}`,
  // Subir sin créditos: se frena y se avisa (como Localizar).
  empty: 'Te quedaste sin créditos: no puedes subir audios.',
  notEnough: (balance: number, total: number) =>
    `Solo te ${balance === 1 ? 'queda 1 crédito' : `quedan ${balance.toLocaleString('es-MX')} créditos`} y este audio cuesta ${credits(total)}.`,
  low: (balance: number) =>
    balance === 1
      ? 'Te queda 1 crédito.'
      : `Te quedan ${balance.toLocaleString('es-MX')} créditos.`,
  askMore: 'Pedir más créditos',
  // Antes de subir un audio: minutos × el precio del minuto (en el
  // localizador, Benji pidió decir «cuántos créditos se les van a descontar»).
  cost: (total: number, minutesCount: number, price: number) =>
    `Al terminar se descontarán ${credits(total)} de tu saldo (${costDetail(minutesCount, price)}).`,
  costFree: 'El minuto de audio no cobra: esto no descontará créditos.',
  costLeft: (balance: number, left: number) =>
    `Tienes ${balance.toLocaleString('es-MX')}; te quedarán ${left.toLocaleString('es-MX')}.`,
  costShort: (balance: number) => `Solo tienes ${balance.toLocaleString('es-MX')}: no te alcanzan.`,
  costUnlimited: (total: number, minutesCount: number, price: number) =>
    `Son ${credits(total)} (${costDetail(minutesCount, price)}), pero eres superusuario: no se te descuentan.`,
  // «Accesos → Créditos» (solo superusuarios; Benji: «todo un panel bien
  // estructurado»): resumen, precios, solicitudes, saldos e historial.
  tab: 'Créditos',
  summaryPending: 'Solicitudes pendientes',
  summaryGiven: 'Créditos en saldos',
  summaryEmpty: 'Personas sin créditos',
  pricesTitle: 'Precio por minuto de audio',
  pricesHint:
    'Lo que se descuenta por cada minuto empezado de un audio transcrito. El cambio vale desde el siguiente audio que termine.',
  priceLabel: (name: string) => `Créditos por ${name.toLowerCase()}`,
  perMinute: 'por minuto',
  pendingTitle: 'Solicitudes pendientes',
  noPending: 'No hay solicitudes pendientes.',
  approve: 'Aprobar',
  reject: 'Rechazar',
  approveLabel: (name: string, amount: number) => `Aprobar ${credits(amount)} a ${name}`,
  rejectLabel: (name: string, amount: number) => `Rechazar ${credits(amount)} a ${name}`,
  peopleTitle: 'Saldo de cada persona',
  peopleHint:
    '«Recargar» suma créditos a su saldo; «Ajustar» lo deja con el número exacto. Los superusuarios no gastan créditos.',
  topUpLabel: (name: string) => `Créditos para recargar a ${name}`,
  topUp: 'Recargar',
  toppedUp: (amount: number) => `Se sumaron ${credits(amount)}.`,
  adjust: 'Ajustar',
  adjustHint: 'Ajustar saldo exacto',
  backToTopUp: 'Volver a recargar',
  setLabel: (name: string) => `Créditos de ${name}`,
  save: 'Guardar',
  saved: 'Guardado',
  historyTitle: 'Solicitudes ya resueltas',
} as const;
