/**
 * Frases del transcriptor, juntas para revisarlas de una vez (CLAUDE.md
 * §6.2). Las del localizador que siguen sirviendo (créditos, el selector de
 * hora) vienen de su `ui/texts.ts`; cada fase agrega aquí las de su pantalla
 * (F3: Transcribir, Audios y Casos; F4: el análisis y el Diccionario; F5: los
 * reportes; F7: la etapa «Separando hablantes», el tema y los temas para la
 * fiscalía, «Volver a transcribir» y la corrección a mano de un renglón).
 *
 * Regla de Benji (11-12/12/2026): ninguna frase dice cómo ni con qué se hizo
 * algo (sin «IA», proveedores, modelos, «motor» ni costos en dinero); lo
 * técnico va solo a los logs y a la bitácora de superusuarios
 * (`components/Access/auditText.ts`). `texts.guard.test.tsx` lo revisa.
 */

/** Frases del selector de hora (`HudTimePicker`, del localizador). */
export const TEXTS = {
  timePickerDialog: (label: string) => `Elegir hora: ${label}`,
  timePickerHours: 'Horas',
  timePickerMinutes: 'Minutos',
  timePickerDone: 'Listo',
  timePickerEmpty: '--:--',
} as const;

/** Una sección del menú: su título y de qué trata. */
interface SectionText {
  title: string;
  description: string;
}

/** Las secciones del menú (docs/ESPECIFICACION.md §4). */
export const SECTION_TEXTS: Readonly<
  Record<'transcribir' | 'audios' | 'casos' | 'diccionario', SectionText>
> = {
  transcribir: {
    title: 'Transcribir',
    description:
      'Sube una llamada o nota de voz: se transcribe por hablante y se marca lo que toca temas de interés.',
  },
  audios: {
    title: 'Audios',
    description: 'Los audios que se han transcrito, con su estado, su carpeta y su texto.',
  },
  casos: {
    title: 'Casos',
    description: 'Carpetas de audios de una misma investigación, compartidas con quien elijas.',
  },
  diccionario: {
    title: 'Diccionario',
    description:
      'Los temas y las palabras que se buscan en cada audio. Agrega las claves que usan («el pollo» = cocaína): se marcan en los audios nuevos y, con «Volver a analizar», en los de antes.',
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
/** «Accesos» (F9): lo que dice la portada. Lo demás viene escrito del localizador. */
export const ACCESS_TEXTS = {
  peopleNoun: (count: number) => (count === 1 ? 'persona' : 'personas'),
  activeNoun: (count: number) => (count === 1 ? 'activa' : 'activas'),
} as const;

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

/** «Ana», «Ana y Pepe», «Ana, Pepe y Luis». */
export function joinNames(names: readonly string[]): string {
  return new Intl.ListFormat('es', { style: 'long', type: 'conjunction' }).format(names);
}

/** «1 audio» o «N audios». */
function audios(count: number): string {
  return count === 1 ? '1 audio' : `${count.toLocaleString('es-MX')} audios`;
}

/** Frases que comparten las pantallas de la F3. */
export const COMMON_TEXTS = {
  kicker: 'Oráculo / Transcriptor',
  loading: 'Cargando…',
  save: 'Guardar',
  saving: 'Guardando…',
  cancel: 'Cancelar',
  close: 'Cerrar',
  loadMore: 'Cargar más',
} as const;

/**
 * «Transcribir» (F3; maqueta aprobada el 09/12/2026): la zona para soltar,
 * los audios por subir con su costo, la cola «En proceso» y el resultado.
 */
export const TRANSCRIBE_TEXTS = {
  dropTitle: 'Suelta aquí tus audios',
  dropHint: (maxMinutes: number, maxMb: number) =>
    `o elígelos de tu equipo · hasta ${minutes(maxMinutes)} y ${maxMb.toLocaleString('es-MX')} MB cada uno`,
  dropLoading: 'Cargando los formatos que se aceptan…',
  // F8 (rediseño): los formatos en una línea, no en once etiquetas.
  formatsLine: (shown: readonly string[], others: number) => {
    const names = shown.map((ext) => ext.toUpperCase());
    if (others === 0) return new Intl.ListFormat('es', { type: 'conjunction' }).format(names);
    const rest = others === 1 ? 'otro formato' : `otros ${others.toLocaleString('es-MX')} formatos`;
    return `${names.join(', ')} y ${rest}`;
  },
  formatsAll: (extensions: readonly string[]) =>
    `Formatos que se aceptan: ${extensions.map((ext) => ext.toUpperCase()).join(', ')}`,
  choose: 'Elegir audios',
  stagedTitle: 'Por subir',
  clearStaged: 'Quitar todos',
  remove: (name: string) => `Quitar «${name}»`,
  measuring: 'Midiendo…',
  unmeasured: 'Duración: al subir',
  noExtension: 'El archivo no tiene extensión de audio.',
  unsupported: (extension: string, accepted: readonly string[]) =>
    `No se acepta «.${extension}». Se aceptan: ${accepted.map((ext) => ext.toUpperCase()).join(', ')}.`,
  tooLarge: (maxMb: number) =>
    `Pesa más de ${maxMb.toLocaleString('es-MX')} MB. Recórtalo o conviértelo a MP3 u OPUS.`,
  tooLong: (maxMinutes: number) => `Dura más de ${minutes(maxMinutes)}. Córtalo en partes.`,
  emptyFile: 'El archivo está vacío.',
  folder: 'Carpeta (opcional)',
  noFolder: 'Sin carpeta',
  upload: (count: number) =>
    count === 1 ? 'Subir y transcribir' : `Subir y transcribir ${audios(count)}`,
  noneValid: 'Ninguno de estos archivos se puede subir.',
  chargeNote:
    'Se cobra al terminar de transcribir, no al subir. Si la transcripción falla, no se cobra.',
  costUnknown: 'No se pudo medir la duración aquí: el costo se calcula al subir.',
  costPartial: (count: number) =>
    `${count === 1 ? 'Uno no se pudo medir' : `${String(count)} no se pudieron medir`} aquí: su costo se calcula al subir.`,
  batchCost: (total: number, count: number) =>
    `Al terminar se descontarán ${credits(total)} de tu saldo por ${audios(count)} (cada uno cobra sus minutos empezados).`,
  batchUnlimited: (total: number) =>
    `Son ${credits(total)} en total, pero eres superusuario: no se te descuentan.`,
  fileCost: (total: number) => credits(total),
  queueTitle: 'En proceso',
  queueActive: (count: number) => (count === 1 ? '1 activo' : `${String(count)} activos`),
  queueEmpty: 'Aquí aparecen tus audios mientras se suben, se transcriben y se analizan.',
  queueHint: 'La transcripción tarda casi lo mismo que dura el audio. No hace falta recargar.',
  // F7: cuando el servicio de hoy tarda menos (`queueHintFor` en ui/audios.ts).
  queueHintFast: 'Tarda un poco menos de lo que dura el audio. No hace falta recargar.',
  steps: 'Subir · Transcribir · Separar hablantes · Analizar · Listo',
  // F7: los cinco pasos con nombre (`QUEUE_STEP_COUNT`), en el mismo orden.
  stepNames: ['Subir', 'Transcribir', 'Hablantes', 'Analizar', 'Listo'],
  stepTitles: [
    'Subido al servidor',
    'Transcribiendo el audio',
    'Separando a quién habla',
    'Analizando la conversación',
    'Listo',
  ],
  // F8 («Cabina»): la etapa, en una palabra, al centro del radar.
  stageNames: {
    queued: 'En cola',
    transcribing: 'Transcribiendo',
    diarizing: 'Separando voces',
    analyzing: 'Analizando',
    done: 'Listo',
    failed: 'Falló',
  },
  waiting: 'Esperando turno para subir',
  // La demostración (ADR-0013): un audio listo vuelve a recorrer los pasos.
  demoBadge: 'Demostración',
  demoStop: 'Detener la demostración',
  demoAction: 'Repetir el proceso',
  demoHint:
    'Demostración: vuelve a mostrar los pasos de este audio, desde la subida. No lo procesa de nuevo ni cobra créditos.',
  uploading: (percent: number) => `Subiendo · ${String(percent)} %`,
  uploadFailed: (reason: string) => `No se subió · ${reason}`,
  cancelUpload: (name: string) => `Cancelar la subida de «${name}»`,
  dismissUpload: (name: string) => `Quitar «${name}» de la lista`,
  queued: (elapsed: string) => `En cola · ${elapsed}`,
  transcribing: (elapsed: string, duration: string) =>
    `Transcribiendo · ${elapsed} · audio de ${duration}`,
  diarizing: (elapsed: string) => `Separando hablantes · ${elapsed}`,
  analyzing: (elapsed: string) => `Analizando · ${elapsed}`,
  done: (ago: string) => `Listo · ${ago}`,
  failed: (reason: string) => `Falló · ${reason}`,
  failedNoReason: 'Falló',
  open: (name: string) => `Ver «${name}»`,
  retry: 'Reintentar',
  retryLabel: (name: string) => `Reintentar «${name}»`,
  seeAll: 'Ver todos en «Audios»',
  resultTitle: 'Resultado',
  resultEmpty:
    'Cuando un audio termine, su texto aparece aquí. También puedes tocar uno de «En proceso».',
} as const;

/** «hace un momento», «hace 5 min», «hace 3 h». */
export const AGO_TEXTS = {
  now: 'hace un momento',
  minutes: (count: number) => `hace ${String(count)} min`,
  hours: (count: number) => `hace ${String(count)} h`,
} as const;

/**
 * Un audio: su encabezado, el reproductor, el texto por hablante, sus datos
 * y lo que se le puede hacer (renombrar, mover, reintentar, borrar).
 */
export const AUDIO_TEXTS = {
  status: {
    queued: 'En cola',
    transcribing: 'Transcribiendo',
    diarizing: 'Separando hablantes',
    analyzing: 'Analizando',
    done: 'Listo',
    failed: 'Falló',
  },
  kicker: 'Audio',
  speakers: (count: number) => (count === 1 ? '1 hablante' : `${String(count)} hablantes`),
  speaker: (letter: string) => `Hablante ${letter}`,
  play: 'Reproducir',
  pause: 'Pausar',
  seekLabel: 'Posición del audio',
  seekValue: (now: string, total: string) => `${now} de ${total}`,
  listenFrom: (time: string) => `Escuchar desde ${time}`,
  gone: (days: number) =>
    `Audio borrado por antigüedad (se guarda ${days.toLocaleString('es-MX')} días); el texto se queda.`,
  fileError: 'No se pudo cargar el audio para escucharlo. El texto sigue aquí.',
  noSpeech: 'No se encontró habla en este audio.',
  // F8 (rediseño): qué pasó y qué se puede hacer.
  noSpeechHint: 'Se procesó, pero no hay voz que pasar a texto. Puedes escucharlo abajo.',
  queuedNote:
    'Está en la cola. El texto aparece aquí en cuanto se transcriba; no hace falta recargar.',
  transcribingNote: 'Se está transcribiendo. El texto aparece aquí en cuanto termine.',
  diarizingNote: 'Ya está el texto; se está separando a quién habla. Aparece aquí en un momento.',
  analyzingNote: 'Ya se transcribió y se está analizando. El texto aparece aquí en un momento.',
  failedTitle: 'La transcripción falló',
  failedNoCharge: 'No se cobró nada por este intento.',
  copy: 'Copiar texto',
  copied: 'Copiado',
  copyFailed: 'No se pudo copiar',
  transcriptLabel: 'Transcripción por hablante',
  dataTitle: 'Datos',
  sideLabel: 'Análisis y datos del audio',
  duration: 'Duración',
  language: 'Idioma',
  speakersLabel: 'Hablantes',
  folder: 'Carpeta',
  noFolder: 'Sin carpeta',
  owner: 'Subió',
  uploaded: 'Subido',
  finished: 'Terminó',
  size: 'Tamaño',
  cost: 'Costo',
  costDone: (cost: number) => (cost === 0 ? 'Sin costo' : credits(cost)),
  costPending: (cost: number) => `${credits(cost)} al terminar`,
  costFailed: 'No se cobró',
  purge: 'El archivo se borra',
  purgeOn: (date: string) => `El ${date} (el texto se queda)`,
  purged: 'Ya se borró (el texto se queda)',
  languages: { es: 'Español', en: 'Inglés' } as Readonly<Record<string, string>>,
  rename: 'Renombrar',
  renameTitle: 'Renombrar el audio',
  nameLabel: 'Nombre',
  extensionHint: (extension: string) => `La extensión .${extension} se queda.`,
  nameRequired: 'Escribe un nombre.',
  move: 'Mover',
  moveTitle: 'Mover a una carpeta',
  moveHint: 'Solo a tus carpetas. «Sin carpeta» lo deja suelto.',
  deleteWhat: (name: string) => `el audio «${name}»`,
  deleteLabel: 'Borrar',
  deleteVerb: 'borrar',
  deleteHint: 'Borrar quita el archivo y el texto. No se puede deshacer.',
  closeResult: 'Cerrar el resultado',
  openPage: 'Abrir en «Audios»',
  back: 'Audios',
  notFound: 'Ese audio ya no existe o no tienes acceso.',
  // F8 (rediseño): qué hacer cuando el audio no se pudo abrir.
  notFoundHint: 'Puede que lo hayan borrado o que ya no te compartan su carpeta.',
  loadFailed: 'No se pudo abrir el audio',
  readOnly: (owner: string) => `Lo subió ${owner}: solo esa persona lo cambia o lo borra.`,
  // F7: «Volver a transcribir» (la dueña paga como un audio nuevo; un
  // superusuario en un audio ajeno, no) y la carga del audio abierto.
  retranscribe: 'Volver a transcribir',
  retranscribeLabel: (name: string) => `Volver a transcribir «${name}»`,
  retranscribeTitle: '¿Volver a transcribir?',
  // `speakers`: si hoy se separan hablantes (`null`: no se sabe). No dice con
  // qué se transcribe (regla de Benji, 11-12/12/2026).
  retranscribeBody: (speakers: boolean | null) =>
    speakers === true
      ? 'Se transcribe otra vez, separando hablantes, y se vuelve a analizar.'
      : speakers === false
        ? 'Se transcribe otra vez, sin separar hablantes, y se vuelve a analizar.'
        : 'Se transcribe otra vez y se vuelve a analizar.',
  retranscribeCost: (cost: number) =>
    `Cuesta ${credits(cost)}, como un audio nuevo. Se cobra al terminar; si falla, no se cobra y se queda la transcripción de ahora.`,
  retranscribeFree: 'Lo pides como superusuario: no se le cobra a nadie.',
  retranscribeConfirm: 'Volver a transcribir',
  retranscribeCancel: 'Cancelar',
  // F7, parte 2: los renglones nuevos reemplazan a los corregidos a mano.
  retranscribeLosesJoins: (count: number) =>
    count === 1
      ? 'Se perderá la unión a mano de este audio (1 renglón).'
      : `Se perderán los ${count.toLocaleString('es-MX')} renglones unidos a mano de este audio.`,
  retranscribeLosesEdits: (count: number) =>
    count === 1
      ? 'Se perderá la corrección a mano de este audio (1 renglón).'
      : `Se perderán las ${count.toLocaleString('es-MX')} correcciones a mano de este audio.`,
  redoBanner: 'Volviendo a transcribir. Mientras, ves la transcripción anterior.',
  // El motivo ya trae su punto final («… se reintenta solo.»): no se dobla.
  redoFailed: (reason: string) =>
    `No se pudo volver a transcribir${reason ? `: ${reason.trim().replace(/\.$/, '')}` : ''}. Se conserva la transcripción anterior y no se cobró.`,
  loadingAudio: 'Cargando audio…',
  // Rediseño (16/12/2026, al estilo de Fireflies): notas en pestañas a un
  // lado, texto con buscador y filtros, y el reproductor abajo.
  notesLabel: 'Notas del audio',
  participantsTitle: 'Participantes',
  mentionsTitle: 'Lugares y fechas',
  evidenceEmpty: 'Todavía no hay nada para la fiscalía en este audio.',
  moreActions: 'Más acciones',
  searchLabel: 'Buscar en la transcripción',
  searchPlaceholder: 'Buscar en el texto',
  clearSearch: 'Borrar la búsqueda',
  filtersLabel: 'Mostrar en el texto',
  filterAll: 'Todo',
  filterDoubts: 'Dudosas',
  filterEdited: 'Corregidas',
  filterFindings: 'Con hallazgo',
  shownLines: (shown: number, total: number) =>
    shown === total
      ? `${total.toLocaleString('es-MX')} ${total === 1 ? 'renglón' : 'renglones'}`
      : `${shown.toLocaleString('es-MX')} de ${total.toLocaleString('es-MX')} renglones`,
  noMatches: 'Ningún renglón coincide. Prueba con otra palabra o quita el filtro.',
  /** F8: retoma el seguimiento de la lectura tras mover la lista a mano. */
  followAgain: 'Volver a seguir',
  skipBack: (seconds: number) => `Regresar ${String(seconds)} segundos`,
  skipForward: (seconds: number) => `Adelantar ${String(seconds)} segundos`,
  speed: (rate: string) => `Velocidad ${rate}`,
} as const;

/**
 * La corrección a mano de un renglón de la transcripción (F7, parte 2): el
 * lápiz, el modo edición, la etiqueta «Corregido a mano», ver y restaurar
 * el original, y el aviso si alguien más lo cambió a la vez.
 */
export const CORRECTION_TEXTS = {
  edit: (time: string) => `Corregir el renglón del minuto ${time}`,
  editHint: 'Corregir este renglón',
  // Por qué el lápiz está apagado.
  lockedBusy: 'Se corrige cuando el audio esté listo.',
  lockedRedo: 'Se está volviendo a transcribir: se corrige cuando termine.',
  lockedOther: 'Termina o cancela la corrección que tienes abierta.',
  editorLabel: (time: string) => `Corrección del renglón del minuto ${time}`,
  textLabel: 'Texto del renglón',
  speakerLabel: 'Quién habla',
  newSpeaker: (letter: string) => `Otra persona (${letter})`,
  save: 'Guardar',
  saving: 'Guardando…',
  cancel: 'Cancelar',
  keysHint: 'Ctrl+Enter (⌘+Enter en Mac) guarda · Esc cancela',
  // Lo mismo que revisa el servidor (domain/corrections.py).
  empty: 'El renglón no puede quedar vacío.',
  tooLong: (max: number) => `El renglón puede tener hasta ${max.toLocaleString('es-MX')} letras.`,
  badChars: 'El renglón trae caracteres que no se pueden guardar; vuelve a escribirlo.',
  editedTag: 'Corregido a mano',
  editedBy: (name: string, date: string) => (date ? `Por ${name} el ${date}` : `Por ${name}`),
  // Si el servidor no dice quién (la persona ya no existe).
  someone: 'alguien del equipo',
  showOriginal: 'Ver original',
  hideOriginal: 'Ocultar original',
  originalKicker: 'Texto original',
  restore: 'Restaurar original',
  restoreVerb: 'restaurar',
  // Para el lector de pantalla: «Restaurar original del renglón del minuto 0:21».
  restoreWhat: (time: string) => `del renglón del minuto ${time}`,
  conflict: 'Alguien más cambió este renglón mientras lo editabas. Esto es lo que dice ahora:',
  // Si la otra persona también cambió quién habla: «Quién habla ahora: Hablante A.»
  conflictSpeaker: (who: string) => `Quién habla ahora: ${who}.`,
  useMine: 'Usar el mío de todos modos',
  discardMine: 'Descartar el mío',
} as const;

/**
 * «Unir letras» (F7, parte 2; ADR-0008): cuando una misma voz quedó en dos
 * letras, todos sus renglones pasan a la otra de un jalón. Las letras no se
 * vuelven a nombrar. Ni aquí ni en la nota se dice cómo se separaron.
 */
/**
 * Unir un renglón con el siguiente y separarlo (F8; ADR-0009). No se dice
 * cómo se partieron los renglones: solo lo que hace cada botón.
 */
export const JOIN_TEXTS = {
  join: 'Unir con el siguiente',
  // El nombre empieza con lo que se lee en el botón (WCAG 2.5.3).
  joinLabel: (time: string) => `Unir con el siguiente: renglón del minuto ${time}`,
  joinHint: 'Junta este renglón con el de abajo; queda con este hablante y se puede separar.',
  joinedTag: 'Unido a mano',
  joinedHint: (count: number) =>
    count === 1
      ? 'Este renglón se unió con el que le seguía.'
      : `Este renglón lleva ${count.toLocaleString('es-MX')} uniones.`,
  unjoin: 'Separar',
  unjoinVerb: 'separar',
  // Para el lector de pantalla: «Separar el renglón del minuto 0:21».
  unjoinWhat: (time: string) => `el renglón del minuto ${time}`,
  unjoinNote: 'Separar deshace la última unión; lo corregido después de unir se pierde.',
} as const;

/** El nombre de un participante (16/12/2026): el lápiz de «Participantes». */
export const NAME_TEXTS = {
  // El nombre del botón empieza con lo que dice su `title` (WCAG 2.5.3).
  edit: (letter: string) => `Editar el nombre de ${letter}`,
  hint: 'Ponle el nombre de la persona; la letra se queda.',
  field: (letter: string) => `Nombre de ${letter}`,
  placeholder: 'Nombre de la persona',
  help: 'Enter guarda, Esc cancela. Vacío quita el nombre.',
  save: 'Guardar',
  cancel: 'Cancelar',
  saving: 'Guardando…',
  // Para el lector de pantalla, al guardar.
  saved: (letter: string, name: string) =>
    name ? `${letter} ahora se llama ${name}.` : `${letter} ya no tiene nombre.`,
} as const;

export const MERGE_TEXTS = {
  // El botón directo, cuando el análisis cree que es la misma voz que otra letra.
  mergeWith: (into: string) => `Unir con ${into}`,
  // El nombre empieza con lo que se lee en el botón (WCAG 2.5.3, quien lo
  // dice por voz) y después dice de qué letra es.
  mergeWithLabel: (from: string, into: string) => `Unir con ${into}: letra ${from}`,
  choose: 'Unir con…',
  chooseLabel: (from: string) => `Unir con…: letra ${from}`,
  hint: 'Pasa todos sus renglones a otra letra; se puede deshacer.',
  // Una letra que agregó el lápiz («Otra persona»): no hay qué separar al deshacer.
  addedByHand: 'Esta letra se agregó a mano: pasa sus renglones con el lápiz.',
  // Mientras se une o se separa otra letra.
  busy: 'Espera a que termine el cambio de hablantes.',
  title: 'Unir letras',
  question: (from: string) => `¿Con qué letra se une ${from}?`,
  body: (count: number, from: string, into: string) =>
    count === 1
      ? `El renglón de ${from} pasará a ${into}. Conserva su original y se puede restaurar.`
      : `Los ${count.toLocaleString('es-MX')} renglones de ${from} pasarán a ${into}. Cada renglón conserva su original y se puede restaurar.`,
  confirm: 'Unir',
  merging: 'Uniendo…',
  cancel: 'Cancelar',
  // El aviso de abajo, con «Deshacer».
  merged: (from: string, into: string) => `${from} se unió con ${into}.`,
  // La nota de la leyenda (y del reporte): «Letras unidas a mano: C → A».
  mergedNote: (items: string) => `Letras unidas a mano: ${items}`,
  mergedItem: (letter: string, into: readonly string[]) => `${letter} → ${joinNames(into)}`,
  split: (letter: string) => `Separar ${letter}`,
  splitLabel: (letter: string) => `Separar ${letter}: sus renglones regresan a ${letter}`,
  splitHint: 'Regresa sus renglones a esta letra; las correcciones del texto se quedan.',
  splitting: 'Separando…',
  splitDone: (letter: string, count: number) =>
    count === 1
      ? `${letter} se separó otra vez: 1 renglón regresó.`
      : `${letter} se separó otra vez: ${count.toLocaleString('es-MX')} renglones regresaron.`,
} as const;

/** «Audios»: el historial con sus filtros. */
export const AUDIOS_PAGE_TEXTS = {
  description: (days: number) =>
    `Lo que has subido y los audios de las carpetas que te comparten, del más nuevo al más viejo. El archivo se borra a los ${days.toLocaleString('es-MX')} días; el texto se queda.`,
  statusLabel: 'Estado',
  statusAll: 'Todos',
  statusActive: 'En proceso',
  statusDone: 'Listos',
  statusFailed: 'Fallidos',
  search: 'Buscar por nombre',
  searchLabel: 'Buscar audios por nombre',
  folderLabel: 'Carpeta',
  allFolders: 'Todas las carpetas',
  mineOnly: 'Solo míos',
  // La lista (rediseño del 16/12/2026): renglones en vez de columnas.
  listLabel: 'Audios',
  dictionaryLevel: 'Nivel del diccionario',
  interestLabel: 'Nivel de interés',
  interestAll: 'Todos',
  interestHigh: 'Interés alto',
  interestNone: 'Sin hallazgos',
  noTopics: 'Sin temas',
  topicsOf: (names: readonly string[]) => `Temas: ${joinNames(names)}`,
  empty: 'No hay audios con estos filtros.',
  // F7 (3.9): cuando los filtros no dejan nada.
  clearFilters: 'Quitar filtros',
  none: 'Todavía no hay audios. Súbelos en «Transcribir».',
  // F8 (rediseño): los estados dicen qué pasa y qué hacer.
  noneHint: 'Sube una llamada o nota de voz y aquí aparece con su texto y su nivel de interés.',
  goTranscribe: 'Transcribir un audio',
  emptyHint: 'Prueba con menos palabras o quita un filtro.',
  loadFailed: 'No se pudieron cargar los audios',
  loadFailedHint: 'Lo que ya subiste no se pierde.',
  retryLoad: 'Reintentar',
} as const;

/** «Casos»: las carpetas de audios, compartidas con quien elija su dueña. */
export const CASE_TEXTS = {
  create: 'Nueva carpeta',
  filterLabel: 'Qué carpetas',
  filterAll: 'Todas',
  filterMine: 'Mías',
  empty: 'Todavía no hay carpetas. Crea una para juntar los audios de un caso.',
  emptyMine: 'No tienes carpetas propias todavía.',
  status: { open: 'Abierta', closed: 'Cerrada' },
  audios,
  ownerOf: (name: string) => `De ${name}`,
  sharedWith: (names: readonly string[]) => `Compartida con ${joinNames(names)}`,
  notShared: 'No se comparte con nadie.',
  updated: (date: string) => `Actualizada ${date}`,
  created: (date: string) => `Creada ${date}`,
  back: 'Carpetas',
  /** Rótulo sobre el nombre de una carpeta abierta (como «Audio» en un audio). */
  kicker: 'Carpeta',
  breadcrumb: 'Ruta',
  edit: 'Editar',
  share: 'Compartir',
  deleteLabel: 'Borrar',
  deleteVerb: 'borrar',
  deleteWhat: (name: string) => `la carpeta «${name}»`,
  deleteHint: 'Al borrar la carpeta, sus audios no se borran: quedan sueltos.',
  readOnly: (owner: string) => `Solo lectura: la carpeta es de ${owner}.`,
  uploadHere: 'Subir audios aquí',
  audiosTitle: 'Audios de la carpeta',
  noAudios: 'Esta carpeta todavía no tiene audios.',
  notFound: 'Esa carpeta ya no existe o no tienes acceso.',
  notesLabel: 'Notas de la carpeta',
  createTitle: 'Nueva carpeta',
  editTitle: 'Editar carpeta',
  name: 'Nombre',
  namePlaceholder: 'Ej. Secuestro colonia Centro',
  nameRequired: 'Escribe un nombre.',
  notes: 'Notas (opcional)',
  notesPlaceholder: 'De qué trata, número de la carpeta de investigación…',
  statusLabel: 'Estado',
  createButton: 'Crear carpeta',
  chars: (count: number, max: number) =>
    `${count.toLocaleString('es-MX')} / ${max.toLocaleString('es-MX')}`,
  shareTitle: (name: string) => `Compartir «${name}»`,
  shareHint:
    'Quien esté encendido ve la carpeta y sus audios, para leerlos y escucharlos. Los demás dejan de verla.',
  shareLabel: (name: string) => `Compartir con ${name}`,
  noPeople: 'No hay más personas en el transcriptor.',
  tooMany: (max: number) => `Se comparte con hasta ${max.toLocaleString('es-MX')} personas.`,
  // F9: la carpeta como ficha y su tablero.
  /** Las valoraciones como se nombran en la lista de audios, más «sin valorar». */
  levels: { high: 'Alta', medium: 'Media', low: 'Baja', none: 'Ninguna', pending: 'Sin valorar' },
  onlyYou: 'Solo tú la ves',
  seenWith: (count: number) => (count === 1 ? 'la ve contigo' : 'la ven contigo'),
  statAudios: 'Audios',
  statTime: 'Tiempo de escucha',
  statValuation: 'Valoración de los audios',
  statValuationHint: 'Toca una franja para ver solo esos audios.',
  statTopic: 'Tema que más sale',
  noTopic: 'Ninguno todavía',
  noTime: 'Sin audios',
  filterBy: (level: string, count: number) => `${level}: ${count.toLocaleString('es-MX')}`,
  filtered: (level: string) => `Solo valoración ${level.toLowerCase()}`,
  showAll: 'Ver todos',
  noneWithLevel: 'Ningún audio de esta carpeta tiene esa valoración.',
  hours: (h: number, min: number) =>
    min > 0 ? `${String(h)} h ${String(min)} min` : `${String(h)} h`,
  minutes: (min: number) => `${String(min)} min`,
  seconds: (s: number) => `${String(s)} s`,
} as const;

/** «1 palabra» o «N palabras». */
function words(count: number): string {
  return count === 1 ? '1 palabra' : `${count.toLocaleString('es-MX')} palabras`;
}

/** «1 hallazgo» o «N hallazgos». */
function findings(count: number): string {
  return count === 1 ? '1 hallazgo' : `${count.toLocaleString('es-MX')} hallazgos`;
}

/** «1 tema» o «N temas». */
function topics(count: number): string {
  return count === 1 ? '1 tema' : `${count.toLocaleString('es-MX')} temas`;
}

/** El nivel de interés en palabras (cortes: alto ≥ 70, medio ≥ 40, bajo ≥ 1). */
const INTEREST_WORDS = {
  high: 'Alto',
  medium: 'Medio',
  low: 'Bajo',
  none: 'Sin hallazgos',
} as const;

/**
 * El análisis de un audio (F4; maqueta aprobada el 09/12/2026): el medidor
 * del nivel de interés, los temas con su barra, los hallazgos, el resumen y
 * «Volver a analizar».
 */
export const ANALYSIS_TEXTS = {
  title: 'Análisis',
  levelLabel: 'Nivel de interés',
  levels: INTEREST_WORDS,
  // En la lista: «Alto · 82» (la maqueta), o «Sin hallazgos».
  chip: (label: keyof typeof INTEREST_WORDS, level: number) =>
    label === 'none' ? INTEREST_WORDS.none : `${INTEREST_WORDS[label]} · ${String(level)}`,
  // En el encabezado del audio: «Interés alto» (la maqueta).
  headChip: (label: keyof typeof INTEREST_WORDS) =>
    label === 'none' ? INTEREST_WORDS.none : `Interés ${INTEREST_WORDS[label].toLowerCase()}`,
  gaugeLabel: (level: number, word: string) =>
    `Nivel de interés: ${String(level)} de 100 (${word})`,
  counts: (topicCount: number, findingCount: number) =>
    findingCount === 0
      ? 'Ninguna palabra del diccionario'
      : `${topics(topicCount)} · ${findings(findingCount)}`,
  topicsTitle: 'Temas',
  topicCount: (hits: number, score: number) => `${String(hits)} · ${String(score)} %`,
  topicDetail: (name: string, hits: number, distinct: number, score: number) =>
    `${name}: ${findings(hits)} (${distinct === 1 ? '1 palabra distinta' : `${String(distinct)} palabras distintas`}), nivel ${String(score)} de 100`,
  findingsTitle: 'Hallazgos',
  findingsLabel: 'Hallazgos (toca uno para ir a ese momento)',
  findingGo: (term: string, time: string) => `Ir a «${term}» en ${time}`,
  markTitle: (term: string, meaning: string, topic: string) =>
    meaning ? `${term} = ${meaning} · ${topic}` : `${term} · ${topic}`,
  summaryTitle: 'Resumen',
  // La nota del resumen no dice cómo se hizo (regla de Benji, 11-12/12/2026);
  // el breve (las frases con más hallazgos) sí dice qué trae.
  summaryReview: 'Revísalo contra el audio.',
  summaryShort: 'Resumen breve: las frases con más hallazgos.',
  summaryEmpty: 'Sin resumen.',
  reanalyze: 'Volver a analizar',
  reanalyzeLabel: (name: string) => `Volver a analizar «${name}»`,
  reanalyzeHint: 'Con el diccionario de hoy. No se vuelve a transcribir ni cobra créditos.',
  analyzing: 'Analizando…',
  analyzingNote: 'Se está analizando con el diccionario de hoy. No hace falta recargar.',
  // F7, parte 2: después de corregir a mano un renglón.
  updatingNote: 'Actualizando el análisis…',
  // Lo mismo que dice el reporte (`stale_note` de reports/labels.py).
  staleNote: (count: number) =>
    `${count === 1 ? '1 renglón cambió' : `${count.toLocaleString('es-MX')} renglones cambiaron`} después del último análisis; sus hallazgos y sus citas no se marcan hasta que el análisis se rehaga.`,
  notAnalyzed: 'Este audio todavía no se analiza.',
  waiting: 'El análisis aparece aquí cuando termine de transcribirse.',
  failed: 'No hay análisis: la transcripción falló.',
  analyzedAt: (date: string) => `Analizado el ${date}`,
  // F7: la etiqueta del nivel, que sale del diccionario (la valoración va aparte).
  dictionaryTag: 'Diccionario',
} as const;

/**
 * El análisis de la conversación (F7): el tema, la categoría, la valoración
 * (aparte del nivel del diccionario), los hablantes con su papel, los temas
 * para la fiscalía, las posibles claves y las palabras dudosas. Se pide
 * revisarlo contra el audio, sin decir cómo se hizo ni con qué (regla de
 * Benji, 11-12/12/2026).
 */
export const INSIGHT_TEXTS = {
  subjectKicker: 'Tema de la conversación',
  subjectMissing: 'No se pudo decir de qué trata esta conversación.',
  subjectFoot: 'Revísalo contra el audio.',
  categories: {
    drug_trafficking: 'Narcotráfico',
    extortion_kidnapping: 'Extorsión y secuestro',
    homicide_weapons: 'Homicidio y armas',
    laundering_fraud: 'Lavado y fraude',
    fuel_theft: 'Robo de combustible',
    // El valor guardado sigue siendo `human_trafficking`; cubre también el
    // tráfico de migrantes (revisión de 17 llamadas reales, 14/12/2026).
    human_trafficking: 'Trata o tráfico de personas',
    corruption: 'Corrupción',
    other_crime: 'Otro posible delito',
    none: 'Sin relación con delitos',
  },
  // «Valoración» es femenino: «Valoración: Alta», no «Alto» (el nivel del
  // diccionario sí es masculino: «Interés alto»).
  aiLevels: { high: 'Alta', medium: 'Media', low: 'Baja', none: 'Ninguna' },
  aiLevelChip: (word: string) => `Valoración: ${word}`,
  // En la tabla de «Audios» y de una carpeta: la categoría junto a la
  // valoración, para el `title` (el lector de pantalla la oye aparte).
  listValuation: (category: string, valuation: string) => `${category} · ${valuation}`,
  aiLevelHint: 'Es aparte del nivel del diccionario.',
  // Rediseño (16/12/2026): la tarjeta de la valoración en «Resumen».
  verdictKicker: 'Valoración',
  verdictHint: 'Qué tan grave es lo que se habla en la llamada.',
  placesLabel: 'Lugares',
  timesLabel: 'Fechas y horas',
  mentionGo: (text: string, time: string) => `Ir a «${text}» en ${time}`,
  roles: { caller: 'Quien llama', callee: 'Quien contesta', participant: 'Participa', unknown: '' },
  speakerTitle: (letter: string, role: string) =>
    role ? `${letter} · ${role}` : `Hablante ${letter}`,
  alias: (alias: string) => `«${alias}»`,
  aliasDoubt: 'Apodo dudoso: puede ser un error de la transcripción.',
  // Lo mismo para el lector de pantalla (el `title` no se lee ni sale al tocar).
  aliasDoubtSr: ' (apodo dudoso)',
  // Esta letra y otra posiblemente son la misma persona (su voz salió partida).
  sameAs: (letter: string) => `posiblemente la misma voz que ${letter}`,
  voicesLabel: 'Hablantes',
  // Quien habla muy poco no habla «0 %»: menos del 1 % se dice así.
  sharePercent: (percent: number, spoke: boolean) =>
    spoke && percent < 1 ? '<1 %' : `${String(percent)} %`,
  shareTitle: (who: string, percent: number, spoke: boolean) =>
    spoke && percent < 1
      ? `${who} habla menos del 1 % del tiempo`
      : `${who} habla el ${String(percent)} % del tiempo`,
  topicsTitle: 'Temas de interés',
  topicsLabel: 'Temas de interés (toca uno para ir a ese momento)',
  topicsEmpty: 'No se encontró nada de interés para la fiscalía.',
  confidence: { high: 'Confianza alta', medium: 'Confianza media', low: 'Confianza baja' },
  quote: (text: string) => `«${text}»`,
  topicGo: (term: string, time: string) => `Ir a «${term}» en ${time}`,
  suggestionsTitle: 'Posibles claves',
  suggestionsHint: 'Posibles claves que no están en tu diccionario. No se agregan solas.',
  addToDictionary: 'Agregar al diccionario',
  addLabel: (term: string) => `Agregar «${term}» al diccionario`,
  added: (topic: string) => `Agregada a «${topic}». Vuelve a analizar para marcarla en este audio.`,
  addTitle: 'Agregar clave al diccionario',
  addTopic: 'Tema',
  addTerm: 'Palabra o frase',
  addMeaning: 'Qué significa',
  addShared: 'Para todo el equipo',
  addSubmit: 'Agregar',
  cancel: 'Cancelar',
  doubt: (percent: number) => `Palabra dudosa (${String(percent)} %): revísala en el audio`,
  // Lo mismo para el lector de pantalla, justo después de la palabra.
  doubtSr: (percent: number) => ` (palabra dudosa, ${String(percent)} %)`,
  doubtsLegend: 'Subrayado punteado: palabra dudosa',
} as const;

/**
 * «Diccionario» (F4; maqueta aprobada el 09/12/2026): los temas a la
 * izquierda y, del elegido, sus palabras con el formulario para agregar.
 */
export const DICTIONARY_TEXTS = {
  newTopic: 'Nuevo tema',
  topicsTitle: 'Temas',
  groups: {
    shared: 'Del equipo',
    mine: 'Mis temas',
    others: 'De otras personas',
  },
  topicWords: words,
  empty: 'Todavía no hay temas. Crea uno con «Nuevo tema».',
  topicShared: 'Tema del equipo',
  topicMine: 'Tema personal',
  topicOf: (owner: string) => `Tema personal de ${owner}`,
  sharedReadOnly:
    'Las palabras del equipo solo las cambia un superusuario. Las que agregues aquí son tuyas.',
  othersReadOnly: (owner: string) =>
    `Es un tema personal de ${owner}: solo esa persona le agrega palabras.`,
  filterLabel: 'Qué palabras',
  filterAll: 'Todas',
  filterShared: 'Del equipo',
  filterMine: 'Mis claves',
  filterPersonal: 'Personales',
  noKeywords: 'Este tema todavía no tiene palabras.',
  noKeywordsFiltered: 'No hay palabras con este filtro.',
  addTitle: 'Agregar una palabra',
  termLabel: 'Palabra, frase o clave',
  termPlaceholder: 'Ej. «la blanca»',
  meaningLabel: 'Qué significa',
  meaningPlaceholder: 'Ej. cocaína',
  kindLabel: 'Tipo',
  kinds: { code: 'Clave', word: 'Palabra', phrase: 'Frase' },
  add: 'Agregar',
  adding: 'Agregando…',
  forTeam: 'Para todo el equipo',
  personalHint: 'Lo que agregas solo lo ves tú y solo se busca en tus audios.',
  teamHint: 'Encendido, la ven todos y se busca en los audios de todos.',
  termRequired: 'Escribe la palabra, frase o clave.',
  chars: (count: number, max: number) =>
    `${count.toLocaleString('es-MX')} / ${max.toLocaleString('es-MX')}`,
  columns: {
    term: 'Palabra o clave',
    meaning: 'Significa',
    kind: 'Tipo',
    addedBy: 'Agregó',
    actions: 'Acciones',
  },
  addedBy: (name: string, date: string) => `${name} · ${date}`,
  system: 'Sistema',
  personal: 'Personal',
  edit: 'Editar',
  editLabel: (term: string) => `Editar «${term}»`,
  share: 'Pasar al equipo',
  shareLabel: (term: string) => `Pasar «${term}» al equipo`,
  deleteLabel: 'Borrar',
  deleteVerb: 'borrar',
  deleteWhat: (term: string) => `la palabra «${term}»`,
  editKeywordTitle: 'Editar palabra',
  createTopicTitle: 'Nuevo tema',
  editTopicTitle: 'Editar tema',
  topicName: 'Nombre del tema',
  topicNamePlaceholder: 'Ej. Robo de vehículos',
  nameRequired: 'Escribe el nombre del tema.',
  colorLabel: 'Color',
  colors: {
    violet: 'Azul acero',
    amber: 'Ámbar',
    red: 'Rojo',
    green: 'Verde',
    cyan: 'Cian',
    slate: 'Gris',
  } as Readonly<Record<string, string>>,
  topicForTeam: 'Tema del equipo',
  topicForTeamHint: 'Encendido, lo ven y lo usan todos. Apagado, es solo tuyo.',
  createTopic: 'Crear tema',
  editTopic: 'Editar tema',
  deleteTopicLabel: 'Borrar tema',
  deleteTopicWhat: (name: string, count: number) => `el tema «${name}» y sus ${words(count)}`,
  deleteTopicHint:
    'Los audios ya analizados conservan lo que se encontró hasta que se vuelvan a analizar.',
  added: (term: string, topic: string) =>
    `Listo: «${term}» se agregó a «${topic}». Se marca en los audios nuevos.`,
  updated: (term: string) => `Listo: se guardó «${term}».`,
  deleted: (term: string) => `Listo: «${term}» se borró del diccionario.`,
  sharedDone: (term: string) => `Listo: «${term}» ya es del equipo.`,
  topicSaved: (name: string) => `Listo: se guardó el tema «${name}».`,
  topicDeleted: (name: string) => `Listo: se borró el tema «${name}».`,
  reanalyzeOffer: 'Para que el cambio también se vea en los audios de antes:',
  reanalyzeMine: 'Volver a analizar mis audios',
  reanalyzeAll: 'Volver a analizar todos los audios',
  reanalyzing: 'Pidiendo…',
  reanalyzeDone: (count: number) =>
    count === 0
      ? 'No hay audios listos para volver a analizar.'
      : `Se pidió volver a analizar ${audios(count)}. Las marcas nuevas aparecen en unos minutos; no hace falta recargar.`,
  dismiss: 'Cerrar el aviso',
  // F9: uso, búsqueda, lista pegada y claves sugeridas.
  usage: (count: number) =>
    count === 0
      ? 'Sin salir todavía'
      : count === 1
        ? 'Salió en 1 audio'
        : `Salió en ${count.toLocaleString('es-MX')} audios`,
  searchLabel: 'Buscar en este tema',
  searchPlaceholder: 'Buscar palabra o significado',
  noKeywordsFound: 'Ninguna palabra de este tema trae eso.',
  pasteOpen: 'Pegar una lista',
  pasteTitle: 'Pegar varias de golpe',
  pasteHint:
    'Una por renglón. Si quieres, pon qué significa después de un signo de igual: «el pollo = cocaína».',
  pasteLabel: 'Lista de palabras y claves',
  pastePlaceholder: 'el pollo = cocaína\nla blanca = cocaína\nderecho de piso',
  pasteReady: (count: number) =>
    count === 0
      ? 'Nada nuevo que agregar todavía.'
      : count === 1
        ? 'Se agregará 1.'
        : `Se agregarán ${count.toLocaleString('es-MX')}.`,
  pasteRepeated: (count: number) =>
    count === 1
      ? '1 ya estaba y se salta.'
      : `${count.toLocaleString('es-MX')} ya estaban y se saltan.`,
  pasteTooLong: (count: number) =>
    count === 1
      ? '1 es demasiado larga y se salta.'
      : `${count.toLocaleString('es-MX')} son demasiado largas y se saltan.`,
  pasteExtra: (max: number) =>
    `Solo se leen los primeros ${max.toLocaleString('es-MX')} renglones.`,
  pasteAdd: (count: number) =>
    count === 1 ? 'Agregar 1' : `Agregar ${count.toLocaleString('es-MX')}`,
  pasteCancel: 'Cancelar',
  pasteDone: (count: number, topic: string) =>
    count === 1
      ? `Listo: se agregó 1 a «${topic}». Se marca en los audios nuevos.`
      : `Listo: se agregaron ${count.toLocaleString('es-MX')} a «${topic}». Se marcan en los audios nuevos.`,
  pasteNone: 'No se agregó ninguna: ya estaban todas.',
  pasteStopped: (term: string, reason: string) => `Se detuvo en «${term}»: ${reason}`,
  suggestedTitle: 'Claves sugeridas',
  suggestedHint:
    'Salieron en tus audios y no están en el diccionario. Agrégalas con un clic o descártalas.',
  suggestedCount: (count: number) =>
    count === 1 ? '1 por revisar' : `${count.toLocaleString('es-MX')} por revisar`,
  suggestedEmpty: 'Por ahora no hay claves nuevas que revisar.',
  suggestedSeen: (count: number) =>
    count === 1 ? 'Salió en 1 audio' : `Salió en ${count.toLocaleString('es-MX')} audios`,
  suggestedListen: 'Ir al audio',
  suggestedTopic: (term: string) => `Tema para «${term}»`,
  suggestedAdd: 'Agregar',
  suggestedAddLabel: (term: string) => `Agregar «${term}» al diccionario`,
  suggestedDismiss: 'Descartar',
  suggestedDismissLabel: (term: string) => `Descartar «${term}»`,
  suggestedTooLong: 'Es muy larga para una clave: agrégala a mano más corta o descártala.',
  suggestedNoTopic: 'Crea un tema para poder agregarla.',
  suggestedDismissed: (term: string) => `«${term}» ya no se te va a sugerir.`,
  topicsNoun: (count: number) => (count === 1 ? 'tema' : 'temas'),
  wordsNoun: (count: number) => (count === 1 ? 'palabra o clave' : 'palabras y claves'),
} as const;

/**
 * «Generar reporte» (F5, ADR-0006): el botón de un audio y de una carpeta, y
 * la ventana con los dos formatos. Con la forma de las del localizador.
 */
export const REPORT_TEXTS = {
  generate: 'Generar reporte',
  generateHint: 'El reporte en PDF o en HTML; se descarga a tu computadora.',
  audioTitle: 'Reporte del audio',
  caseTitle: 'Reporte de la carpeta',
  audioIntro: (name: string) =>
    `Trae «${name}» con su nivel de interés, sus temas, el resumen, los hallazgos y la transcripción por hablante con las palabras del diccionario resaltadas.`,
  caseIntro: (name: string) =>
    `Trae «${name}» con sus cifras, sus temas y la tabla de sus audios, y el texto de los que ya están transcritos.`,
  pdf: 'PDF',
  pdfHint: 'Para imprimir o anexar.',
  html: 'HTML',
  htmlHint: 'Un solo archivo que se abre sin internet, con búsqueda y temas.',
  generating: 'Generando…',
  done: 'Listo: revisa tus descargas.',
  notReady: 'El audio todavía no tiene texto.',
  notFound: 'Ya no existe o no lo puedes ver.',
  // Por qué está apagado el botón de un audio.
  waitingAudio: 'El reporte se puede generar cuando el audio termine de transcribirse.',
  failedAudio: 'La transcripción falló: no hay texto para el reporte.',
  audit: 'Cada reporte queda en la bitácora: quién, de qué y en qué formato.',
  confidential: 'Es confidencial: no lo reenvíes fuera del área.',
} as const;
