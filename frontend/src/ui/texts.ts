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
 * `SectionPlaceholder` mientras la fase de esa pantalla no llega (desde la
 * F3, solo «Diccionario»).
 */
export const SECTION_TEXTS: Readonly<
  Record<'transcribir' | 'audios' | 'casos' | 'diccionario', SectionText>
> = {
  transcribir: {
    title: 'Transcribir',
    description:
      'Sube una llamada o nota de voz: se transcribe y ves el texto con su tiempo, junto al audio.',
    pending: 'La carga y transcripción de audios llega en la fase 3.',
  },
  audios: {
    title: 'Audios',
    description: 'Los audios que se han transcrito, con su estado, su carpeta y su texto.',
    pending: 'El historial de audios llega en la fase 3.',
  },
  casos: {
    title: 'Casos',
    description: 'Carpetas de audios de una misma investigación, compartidas con quien elijas.',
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
  formatsLabel: 'Formatos que se aceptan',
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
  queueEmpty: 'Aquí aparecen tus audios mientras se suben y se transcriben.',
  queueHint: 'La transcripción tarda casi lo mismo que dura el audio. No hace falta recargar.',
  steps: 'Subir · Transcribir',
  waiting: 'Esperando turno para subir',
  uploading: (percent: number) => `Subiendo · ${String(percent)} %`,
  uploadFailed: (reason: string) => `No se subió · ${reason}`,
  cancelUpload: (name: string) => `Cancelar la subida de «${name}»`,
  dismissUpload: (name: string) => `Quitar «${name}» de la lista`,
  queued: (elapsed: string) => `En cola · ${elapsed}`,
  transcribing: (elapsed: string, duration: string) =>
    `Transcribiendo · ${elapsed} · audio de ${duration}`,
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
  noSpeech: 'El motor no encontró habla en este audio.',
  queuedNote:
    'Está en la cola. El texto aparece aquí en cuanto se transcriba; no hace falta recargar.',
  transcribingNote: 'Se está transcribiendo. El texto aparece aquí en cuanto termine.',
  failedTitle: 'La transcripción falló',
  failedNoCharge: 'No se cobró nada por este intento.',
  copy: 'Copiar texto',
  copied: 'Copiado',
  copyFailed: 'No se pudo copiar',
  transcriptLabel: 'Transcripción por hablante',
  dataTitle: 'Datos',
  duration: 'Duración',
  engine: 'Motor',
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
  analysisTitle: 'Análisis',
  analysisLater: 'El análisis por temas, el nivel de interés y el resumen llegan en la F4.',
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
  readOnly: (owner: string) => `Lo subió ${owner}: solo esa persona lo cambia o lo borra.`,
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
  columns: {
    name: 'Audio',
    date: 'Fecha',
    duration: 'Duración',
    folder: 'Carpeta',
    owner: 'Subió',
    status: 'Estado',
  },
  empty: 'No hay audios con estos filtros.',
  none: 'Todavía no hay audios. Súbelos en «Transcribir».',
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
} as const;
