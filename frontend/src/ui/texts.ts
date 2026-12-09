/**
 * Frases nuevas de «Localizar», juntas para revisarlas de una vez
 * (CLAUDE.md §6.2). Las que ya existen en el monitor para la misma situación
 * («Buscando…», «Buscar») se reutilizan tal cual en cada componente.
 */

/** Para decir el intervalo máximo en horas («12 horas», no «720 minutos»). */
const MINUTES_PER_HOUR = 60;

export const TEXTS = {
  queryLabel: 'Números',
  sourceLabel: 'Compañía',
  queryPlaceholder: 'Introduce el número',
  invalidPhone: 'Escribe los 10 dígitos del número (sin lada de país o con +52).',
  submit: 'Buscar',
  help: 'También puedes pegar varios, uno por renglón. Cada consulta queda en la bitácora.',
  alreadyRunning: 'Ese número ya se está consultando.',
  validCount: 'válidos',
  invalidCount: 'no son números a 10 dígitos',
  runningCount: 'ya en curso',
  cancel: 'Cancelar',
  cancelAll: 'Cancelar todas',
  dismissAll: 'Quitar avisos',
  runningTitle: 'Consultas en curso',
  runningOne: 'consulta en curso',
  runningMany: 'consultas en curso',
  running: 'Consultando…',
  outOfRange: 'Fuera de alcance',
  outOfRangeDetail:
    'La compañía no proporcionó la ubicación de este número. El equipo puede estar apagado, sin señal o fuera del área de cobertura.',
  lookupError: 'Error en la consulta',
  lookupFailed: 'No fue posible completar la consulta. Intenta de nuevo más tarde.',
  // Los tres avisos que separan lo que se cobra de lo que no (Benji,
  // 07/12/2026: «si la petición sí llega a nuestro servidor y sí se procesa,
  // pero no da un resultado exitoso, se le cobra; si es por algún fallo
  // adicional, ahí no»).
  noResult: 'Sin resultado',
  companyFailed: 'Falló la compañía',
  charged: (cost: number) =>
    cost === 0
      ? 'No se descontó crédito: esa compañía no cobra.'
      : `Se descontó ${cost === 1 ? '1 crédito' : `${cost.toLocaleString('es-MX')} créditos`}: la compañía sí procesó la consulta.`,
  chooseCompany: 'Elige la compañía y vuelve a buscar ese número.',
  chargedUnlimited: 'Cuenta como consulta procesada (a ti no se te descuenta).',
  notCharged: 'No se descontó crédito.',
  offlineTitle: 'Sin conexión',
  offlineDetail:
    'Revisa tu internet. Las consultas siguen en el servidor: al volver la conexión verás aquí cómo terminaron.',
  offlineStart: 'Sin conexión: revisa tu internet. No se consultó y no se descontó crédito.',
  historyNoResult: 'Sin resultado',
  historyCharged: 'se cobra',
  historyNotCharged: 'no se cobra',
  outOfRangeAuto:
    'Ni Telcel ni Altán proporcionaron la ubicación de este número. Puede ser de otra compañía (AT&T, Movistar…), o el equipo puede estar apagado o sin señal.',
  lookupLost:
    'Se perdió el seguimiento de esta consulta (el servidor se reinició). Quedó en la bitácora; vuelve a lanzarla.',
  elapsed: 'Tiempo',
  answeredIn: 'Respondió en',
  dismiss: 'Quitar aviso',
  noCoordinates: 'Sin coordenadas',
  noCoordinatesDetail: 'La compañía respondió, pero sin ubicación: el globo no se mueve.',
  openExternal: 'Abrir en Google Maps',
  selectAll: 'Seleccionar todos',
  deselectAll: 'Deseleccionar todos',
  historyActions: 'Acciones del historial',
  colWhen: 'Fecha y hora',
  colPhone: 'Número',
  colSource: 'Compañía',
  colPoint: 'Ubicación',
  colElapsed: 'Tiempo',
  // El historial dice solo cómo salió (Benji, 29/11/2026: «solamente pon
  // exitoso y error»); el porqué de un error queda al pasar el ratón.
  historySuccess: 'Exitoso',
  historyError: 'Error',
  groupLocation: 'Ubicación de la antena',
  groupNetwork: 'Red',
  groupDevice: 'Dispositivo',
  areaHint: 'El dispositivo está dentro del círculo, no en el punto exacto.',
  referenceRadius: 'referencia',
  chosenRadius: 'ajustado',
  radiusSlider: 'Radio de búsqueda',
  radiusSliderHint: 'Ajusta el área donde puede estar el teléfono.',
  radiusReset: 'Restablecer',
  copySummary: 'Copiar ficha',
  copied: 'Copiada.',
  copyFailed: 'No se pudo copiar: selecciona el texto y usa Ctrl+C.',
  // Celular y ayudas al buscar (Benji, 27/11/2026).
  sheetLabel: 'Consulta',
  paste: 'Pegar',
  pasteFailed: 'No se pudo leer lo copiado: mantén el dedo en el campo y elige «Pegar».',
  retry: 'Reintentar',
  share: 'Compartir',
  queriedAt: 'Consultado',
  // El aviso del monitor (GlobeUnavailable), con lo que sigue funcionando aquí.
  globeLostTitle: 'No se pudo dibujar el globo',
  globeLostDetail:
    'El navegador apagó los gráficos 3D de la página. Suele pasar cuando la tarjeta de video se queda sin memoria, por ejemplo con muchas pestañas abiertas. La búsqueda y el historial siguen funcionando.',
  reload: 'Recargar',
  // Confirmar antes de cada búsqueda, nueva o repetida (Benji, 29/11/2026).
  confirmTitle: 'Confirmar búsqueda',
  confirmOne: '¿Estás seguro de que el número es',
  confirmMany: (count: number) => `¿Estás seguro de buscar estos ${String(count)} números?`,
  confirmMore: (count: number) => `y ${String(count)} más`,
  confirmHint: 'Cada consulta queda en la bitácora.',
  confirm: 'Confirmar',
  // Botón para girar ya, sin esperar los 30 s (Benji, 29/11/2026).
  spinGlobe: 'Girar el globo',
  spinGlobeShort: 'Girar',
  // Historial en el panel izquierdo y ayudas de la ficha (Benji, 27/11/2026).
  historyNav: 'Historial',
  historyNavLabel: 'Historial de consultas',
  // El globito del botón «Historial» (Benji, 03/12/2026: «no veo algo nuevo»).
  historyUnseen: (count: number) =>
    count === 1 ? '1 resultado nuevo sin ver' : `${String(count)} resultados nuevos sin ver`,
  historyClose: 'Cerrar el historial',
  historyFilter: 'Filtrar por número',
  historyNoMatch: 'Ningún número coincide.',
  historySearchPlaceholder: 'Buscar por número…',
  historyOpen: 'Historial',
  rerun: 'Consultar de nuevo',
  copyCoordinates: 'Copiar coordenadas',
  coordinatesCopied: 'Coordenadas copiadas.',
  moreDetails: 'Más datos',
  shortcutHint: 'para escribir un número',
  // El historial: todas las consultas guardadas en el servidor, en una sola
  // lista (Benji, 29/11/2026).
  historyAllEmpty: 'Aún no hay consultas. Cada número que consultes queda aquí.',
  // El menú «Filtrar» del historial, en lugar de «Copiar resultados» (Benji,
  // 04/12/2026: «poder definir si queremos ver solamente los Altán o los
  // Telcel, o los exitosos, no exitosos»). «Exitosos» son los del número en
  // verde: los que trajeron ubicación (antes, «Solo con ubicación»).
  historyFilters: 'Filtrar',
  historyFiltersLabel: 'Filtros del historial',
  historyFiltersActive: (count: number) =>
    count === 1 ? '1 filtro activo' : `${String(count)} filtros activos`,
  historyFilterCompany: 'Compañía',
  historyFilterAllCompanies: 'Todas',
  historyFilterOutcome: 'Resultado',
  historyFilterAllOutcomes: 'Todos',
  historyFilterSuccess: 'Exitosos',
  historyFilterFailure: 'Sin éxito',
  historyFilterSuccessHint: 'Exitosos: los que trajeron ubicación (número en verde).',
  historyFiltersClear: 'Quitar filtros',
  historyAllEmptyFiltered: 'Ninguna consulta coincide con los filtros.',
  historyAllLoading: 'Cargando tus consultas…',
  historyAllFailed: 'No se pudieron cargar tus consultas.',
  historyAllStale: 'No se pudo actualizar el historial.',
  historyAllMore: 'Cargar más',
  historyAllLoadingMore: 'Cargando…',
  historyAllOpen: 'Ver en la ficha y en el globo',
  // Lo que se ve: fichas y zonas de los elegidos (Benji, 29/11/2026).
  hideCard: 'Quitar de la vista',
  shownCount: 'a la vista en el globo',
  hideAllCards: 'Quitar todas',
  compare: 'Ver también en el globo',
  today: 'Hoy',
  yesterday: 'Ayer',
  cancelled: 'Cancelada',
  // Búsquedas automáticas (F6, ADR-0002; Benji, 30/11/2026 y 01/12/2026).
  automaticSection: 'Automáticas',
  automaticTitle: 'Búsquedas automáticas',
  automaticDescription:
    'Consulta un número a una compañía desde una fecha y hora hasta otra, cada cuánto tú quieras. Cada corrida es una consulta real: queda en la bitácora, en el historial y en el globo.',
  automaticNew: '+ Nueva búsqueda',
  automaticNewTitle: 'Nueva búsqueda automática',
  automaticEditTitle: 'Editar búsqueda automática',
  // Cuántas lleva programadas, sin decir el tope (Benji, 04/12/2026: el tope
  // lo sigue revisando el servidor y, si se pasa, sale su mensaje).
  automaticUsage: (runs: number) =>
    runs === 1
      ? 'Llevas 1 consulta al día programada.'
      : `Llevas ${String(runs)} consultas al día programadas.`,
  automaticLoading: 'Cargando tus búsquedas automáticas…',
  automaticEmpty:
    'Todavía no tienes búsquedas automáticas. Crea la primera con «+ Nueva búsqueda» o con «Automatizar» en la ficha de un resultado.',
  automaticPhone: 'Número',
  automaticNote: 'Nota (opcional)',
  automaticNotePlaceholder: 'Por ejemplo: Caso 123',
  // El formulario en tres pasos numerados y en palabras (Benji, 04/12/2026:
  // «mucho más pro, más entendible, algo que hasta un anciano podría
  // entender»). Cada renglón de «¿Cuándo?» empieza con la palabra que lo une
  // a la frase («a las», «cada», «del», «al»).
  automaticStep: (step: number) => `Paso ${String(step)}:`,
  automaticStepWho: '¿A quién?',
  automaticStepWhen: '¿Cuándo?',
  automaticStepWhenHint: 'Horas de la Ciudad de México.',
  automaticStepNotices: 'Avisos',
  automaticWordDays: 'Días',
  automaticDaysAll: 'Todos los días',
  automaticDaysSome: 'Algunos días',
  automaticDaysPick: 'Qué días de la semana',
  automaticWordSchedule: 'Horario',
  automaticWordAt: 'a las',
  automaticWordEvery: 'cada',
  automaticWordFrom: 'desde las',
  automaticWordEnds: 'y termina',
  automaticWordDates: 'Fechas',
  automaticWordRangeFrom: 'del',
  automaticWordRangeTo: 'al',
  automaticFirstDay: 'Primer día',
  automaticLastDay: 'Último día',
  // El selector ya agrega la hora al elegirla (Benji, 04/12/2026).
  automaticAddTime: 'Agregar hora',
  automaticAddTimeShort: '+ Elegir hora',
  automaticAddAnotherTime: '+ Otra hora',
  automaticAddTimeDone: 'Agregar',
  // El selector de hora de la consola (`HudTimePicker`, F7).
  timePickerDialog: (label: string) => `Elegir hora: ${label}`,
  timePickerHours: 'Horas',
  timePickerMinutes: 'Minutos',
  timePickerDone: 'Listo',
  timePickerEmpty: '--:--',
  automaticRemoveTime: (time: string) => `Quitar las ${time}`,
  // El número fijo al seguir un número de una carpeta (Cases/FollowModal).
  automaticPhoneLocked: 'Es el número de la carpeta: no se cambia aquí.',
  automaticMaxTimes: (max: number) => `Máximo ${String(max)} horas al día.`,
  // «Cada X minutos» y el rango de fechas (ADR-0006; Benji, 02/12/2026: «quiero
  // también opciones como intervalo de cada 20 minutos, cada 30, etcétera, y
  // que pongamos un intervalo de fechas»).
  automaticModeLabel: 'Cómo elegir las horas',
  automaticModeTimes: 'A horas fijas',
  automaticModeInterval: 'Cada X minutos',
  automaticIntervalStart: 'Desde las',
  automaticIntervalEvery: 'Cada cuánto',
  // Las opciones de «Cada cuánto»: «20 min», «1 h», «1 h 30».
  automaticEveryMinutes: (minutes: number) => `${String(minutes)} min`,
  automaticEveryHours: (hours: number, minutes: number) =>
    minutes === 0 ? `${String(hours)} h` : `${String(hours)} h ${String(minutes)}`,
  automaticEveryAria: (minutes: number) => `Cada ${String(minutes)} minutos`,
  automaticIntervalOther: 'Otro',
  automaticIntervalCustom: 'Minutos entre consultas',
  automaticIntervalEnd: 'Cómo termina',
  automaticIntervalByCount: 'Tras N consultas',
  automaticIntervalByUntil: 'Hora de fin',
  automaticIntervalCount: 'Número de consultas',
  automaticIntervalCountPlaceholder: 'Por ejemplo, 6',
  automaticIntervalUntil: 'Hasta las',
  // Sin el «hasta 48 consultas al día» (Benji, 04/12/2026: nada de topes a
  // la vista); si se pasa, lo dice el aviso del horario.
  automaticIntervalHint: (min: number, max: number) =>
    `Mínimo ${String(min)} ${min === 1 ? 'minuto' : 'minutos'}, máximo ${String(max / MINUTES_PER_HOUR)} horas. Si la hora de fin es antes que la de inicio, termina al día siguiente.`,
  automaticRangeHint: (maxDays: number) =>
    `Fuera de esas fechas no corre. Máximo ${String(maxDays)} días desde hoy; después se apaga sola.`,
  // La tarjeta de resumen, arriba de «Programar búsqueda»: dos frases que se
  // leen en voz alta tal cual (Benji, 04/12/2026).
  automaticSummary: 'Resumen',
  automaticSummaryWho: (phone: string | null, company: string) =>
    phone === null ? `el número que escribas (${company})` : `el ${phone} (${company})`,
  // Primero cuándo (las fechas), luego qué días si son varios, al final la
  // hora (Benji, 04/12/2026: decía «todos los días… solo hoy»).
  automaticSummaryPlan: (who: string, dates: string, days: string | null, hours: string) =>
    `Se consultará ${who} ${dates}${days === null ? '' : `, ${days}`}, ${hours}.`,
  automaticSummaryAt: (list: string) => `a las ${list}`,
  automaticSummaryEvery: (every: number, from: string, to: string, nextDay: boolean) =>
    `cada ${String(every)} ${every === 1 ? 'minuto' : 'minutos'}, de ${from} a ${to}${nextDay ? ' del día siguiente' : ''}`,
  automaticSummaryFromToday: (end: string) => `desde hoy hasta el ${end}`,
  automaticSummaryOnlyToday: 'hoy',
  automaticSummaryOnlyDay: (day: string) => `el ${day}`,
  automaticSummaryRange: (from: string, to: string) => `del ${from} al ${to}`,
  automaticSummaryToday: 'hoy',
  automaticSummaryOn: (date: string) => `el ${date}`,
  automaticSummaryWhen: (day: string, time: string) => `${day} a las ${time}`,
  // La segunda línea, corta: «8 consultas en total · primera: hoy 13:00 ·
  // última: vie 11 dic 13:00» (Benji, 04/12/2026).
  automaticSummaryCount: (total: number, first: string, last: string) =>
    total === 1
      ? `1 consulta en total · ${first}`
      : `${String(total)} consultas en total · primera: ${first} · última: ${last}`,
  automaticSummarySlot: (day: string, time: string) => `${day} ${time}`,
  automaticSummaryEmpty: 'Aquí verás en palabras qué se va a consultar y cuándo.',
  automaticDailyHint:
    'El día con más consultas, sumando todas tus búsquedas automáticas prendidas.',
  // Qué falta para guardar: la frase de la tarjeta y lo que dice el botón
  // apagado («Escribe el número para programar»), en el orden del formulario.
  automaticMissing: {
    phone: 'Falta el número: escribe sus 10 dígitos.',
    days: 'Faltan los días: marca al menos uno.',
    times: 'Falta la hora: elige al menos una.',
    interval:
      'Falta completar el horario: la hora de inicio y cuántas consultas (o la hora de fin).',
    rules: 'Hay que corregir el horario.',
    startsOn: 'Falta el primer día.',
    endsOn: 'Falta el último día.',
    dates: 'Hay que corregir las fechas.',
    allPassed: 'Todas las horas de hoy ya pasaron: elige una más tarde o alarga la fecha de fin.',
    noneLeft:
      'Con esta regla ya no queda ninguna consulta por hacer (la última ya pasó): cambia las horas o la fecha de fin.',
    reportEmail: 'Hay un correo del reporte mal escrito: corrígelo o bórralo.',
  },
  automaticMissingAction: {
    phone: 'Escribe el número',
    days: 'Marca los días',
    times: 'Elige una hora',
    interval: 'Completa el horario',
    rules: 'Corrige el horario',
    startsOn: 'Elige el primer día',
    endsOn: 'Elige el último día',
    dates: 'Corrige las fechas',
    allPassed: 'Elige una hora más tarde',
    noneLeft: 'Cambia las horas o las fechas',
    reportEmail: 'Corrige el correo del reporte',
  },
  automaticSubmitBlocked: (action: string, verb: string) => `${action} para ${verb}`,
  automaticVerbNew: 'programar',
  automaticVerbEdit: 'guardar',
  automaticStarts: (date: string) => `Empieza el ${date}`,
  // «Desde, hasta y cada cuánto» (ADR-0009; Benji, 06/12/2026: «nada más va
  // a haber una fecha inicial, una fecha final y cada cuánto tiempo […] no
  // hay un mínimo, ni un máximo, ni nada»).
  automaticWordStart: 'Inicio',
  automaticWordEnd: 'Fin',
  automaticWordEach: 'Cada',
  automaticStartDate: 'Fecha de inicio',
  automaticStartTime: 'Hora de inicio',
  automaticEndDate: 'Fecha de fin',
  automaticEndTime: 'Hora de fin',
  automaticEachAmount: 'Cada cuánto (número)',
  automaticEachUnit: 'Unidad',
  automaticEachPlaceholder: 'Ej. 30',
  automaticUnitMinutes: 'minutos',
  automaticUnitHours: 'horas',
  automaticUnitDays: 'días',
  automaticEveryHint:
    'La primera es al inicio y luego una cada vez que pase ese tiempo, hasta el fin. Sin mínimo ni máximo.',
  automaticEveryMinutesWords: (minutes: number) =>
    minutes === 1 ? 'cada minuto' : `cada ${String(minutes)} minutos`,
  automaticEveryHoursWords: (hours: number) =>
    hours === 1 ? 'cada hora' : `cada ${String(hours)} horas`,
  automaticEveryDays: (days: number) => (days === 1 ? 'cada día' : `cada ${String(days)} días`),
  // «Se consultará el 55 5000 6666 (Telcel) cada 4 minutos, del hoy 23:19 al hoy 23:23.»
  automaticEveryPlan: (who: string, every: string, from: string, to: string) =>
    from === to
      ? `Se consultará ${who} una vez: ${from}.`
      : `Se consultará ${who} ${every}, desde ${from} hasta ${to}.`,
  automaticEveryCard: (every: string, from: string, to: string) =>
    from === to
      ? `Una vez: ${from}`
      : `${every.charAt(0).toUpperCase()}${every.slice(1)} · de ${from} a ${to}`,
  // Los mismos mensajes que el servidor (domain/automatic_plan.py, EveryRule).
  automaticEveryAtLeast: 'Escribe cada cuánto: al menos cada minuto.',
  automaticEveryBackwards: (end: string, start: string) =>
    `El fin (${end}) es antes del inicio (${start}): elige las fechas en orden.`,
  automaticEveryStartPassed: (first: string) => `El inicio ya pasó; la primera será ${first}.`,
  automaticEveryMissing: {
    start: 'Falta el inicio: elige la fecha y la hora.',
    end: 'Falta el fin: elige la fecha y la hora.',
    every: 'Falta cada cuánto: escribe un número.',
    ended: 'El fin ya pasó: ya no queda ninguna consulta. Elige un fin más tarde.',
  },
  automaticEveryMissingAction: {
    start: 'Elige el inicio',
    end: 'Elige el fin',
    every: 'Escribe cada cuánto',
    ended: 'Elige un fin más tarde',
  },
  // Los mismos mensajes que el servidor (domain/automatic_plan.py).
  automaticIntervalStartMissing: 'Elige la hora de inicio.',
  automaticIntervalEveryRange: (min: number, max: number) =>
    `Elige entre ${String(min)} ${min === 1 ? 'minuto' : 'minutos'} y ${String(max / MINUTES_PER_HOUR)} horas.`,
  automaticIntervalBoth: 'Elige cuántas consultas hacer o a qué hora terminar, no las dos.',
  automaticIntervalEndMissing: 'Elige cuántas consultas hacer o a qué hora terminar.',
  automaticIntervalUntilMissing: 'Elige la hora de fin.',
  automaticIntervalUntilSame: 'La hora de fin debe ser distinta de la de inicio.',
  automaticIntervalAtLeastOne: 'Haz al menos una consulta.',
  automaticIntervalTooMany: (max: number, runs: number) =>
    `Una búsqueda hace hasta ${String(max)} consultas al día (con esta regla serían ${String(runs)}).`,
  automaticIntervalTooLong: (every: number, fit: number, runs: number) =>
    `Cada ${String(every)} minutos caben hasta ${String(fit)} consultas en un día (con esta regla serían ${String(runs)}): más se encimarían con las del día siguiente.`,
  automaticRangeOrder: (from: string, to: string) =>
    `La fecha de inicio (${from}) es después de la de fin (${to}): elige el rango en orden.`,
  // Avisos del formulario junto a su campo y en el resumen (Benji,
  // 04/12/2026: «claros, lógicos, cortos»).
  automaticRangeNoDays: 'Ningún día marcado cae entre esas fechas.',
  automaticDaysOutside: (outside: string, kept: string) =>
    `${outside.charAt(0).toUpperCase()}${outside.slice(1)} no caen entre esas fechas; solo corre ${kept}.`,
  automaticEndsTooFar: (maxDays: number) =>
    `El último día puede ser a lo más ${String(maxDays)} días desde hoy.`,
  automaticPassedToday: (times: string, count: number, first: string) =>
    count > 3
      ? `${String(count)} horas de hoy ya pasaron; la primera será ${first}.`
      : `Las ${times} de hoy ya pasaron; la primera será ${first}.`,
  automaticAllPassed: 'Todas las horas de hoy ya pasaron.',
  automaticIntervalTally: (
    every: number,
    from: string,
    to: string,
    perDay: number,
    total: number,
  ) =>
    `Cada ${String(every)} min de ${from} a ${to} → ${String(perDay)} al día · ${String(total)} en total`,
  automaticManyPerDay: (perDay: number) =>
    `Son muchas: ${String(perDay)} consultas reales al día. Revisa que de verdad las necesites.`,
  automaticManyTotal: (total: number) =>
    `Son muchas: ${String(total)} consultas reales en total. Revisa que de verdad las necesites.`,
  automaticOverDailyLimit:
    'Pasas de las consultas al día que permite tu cuenta: baja la frecuencia o quita horas.',
  // La regla en palabras: «Los jueves, cada 30 minutos de 14:00 a 16:30 (6
  // consultas), hasta el 31/12/2026.»
  automaticRuleEveryDay: 'todos los días',
  automaticRuleWorkdays: 'de lunes a viernes',
  automaticRuleOnDays: (names: string) => `los ${names}`,
  automaticRuleTimes: (list: string) => `a las ${list}`,
  automaticRuleOnce: (time: string) => `a las ${time} (1 consulta)`,
  automaticRuleInterval: (
    every: number,
    from: string,
    to: string,
    runs: number,
    nextDay: boolean,
  ) =>
    `cada ${String(every)} ${every === 1 ? 'minuto' : 'minutos'} de ${from} a ${to}${nextDay ? ' del día siguiente' : ''} (${String(runs)} ${runs === 1 ? 'consulta' : 'consultas'})`,
  automaticRuleRange: (from: string, to: string) => `del ${from} al ${to}`,
  automaticEmail: 'Avisarme por correo',
  // Cómo van los avisos, en el renglón plegado del paso «3 · Avisos».
  automaticMailSummary: (notify: boolean, reports: number) => {
    let report = `reporte a ${String(reports)} correos`;
    if (reports === 0) report = 'sin reporte';
    else if (reports === 1) report = 'reporte a 1 correo';
    return `${notify ? 'con aviso' : 'sin aviso'} · ${report}`;
  },
  automaticEmailHint:
    'Llega al correo de tu cuenta en «Accesos», sin la ubicación: el número tapado, si salió bien y la hora. Si tu cuenta no tiene correo, no llega.',
  // «Enviar reporte a» (Benji, 02/12/2026): el reporte PDF de cada corrida.
  automaticReportTo: 'Enviar reporte a',
  automaticReportPlaceholder: 'correo@ejemplo.com',
  automaticReportAdd: '+ Agregar',
  automaticReportRemove: (email: string) => `Quitar ${email}`,
  automaticReportHint: (max: number) =>
    `Tras cada corrida, a cada correo le llega el reporte en PDF (con la ubicación). Escribe uno y pulsa Enter; hasta ${String(max)}.`,
  automaticReportInvalid: (value: string) => `«${value}» no parece un correo válido.`,
  automaticReportFull: (max: number) => `Máximo ${String(max)} correos.`,
  automaticReportChip: (count: number) =>
    count === 1 ? 'Reporte a 1 correo' : `Reporte a ${String(count)} correos`,
  automaticSave: 'Programar búsqueda',
  automaticSaveChanges: 'Guardar cambios',
  automaticSaving: 'Guardando…',
  automaticConfirmTitle: 'Confirmar búsqueda automática',
  // `dates`: «hasta el 07/12/2026» o «del 04/12/2026 al 08/12/2026».
  automaticSpend: (phone: string, company: string, perDay: number, dates: string, total: number) =>
    `Se consultará ${phone} a ${company} ${String(perDay)} ${perDay === 1 ? 'vez' : 'veces'} al día ${dates}: ${String(total)} ${total === 1 ? 'consulta' : 'consultas'} en total.`,
  automaticConfirmHint: 'Cada corrida es una consulta real y queda en la bitácora.',
  automaticNext: 'Próxima',
  // Antes de «Próxima: mañana 07:00» si hoy ya corrió todo lo que le tocaba.
  automaticDoneToday: 'Hoy ya no hay más',
  automaticLast: 'Última',
  automaticNoRuns: 'Todavía no ha corrido.',
  automaticUntil: (date: string) => `hasta el ${date}`,
  automaticLeft: (count: number) =>
    count === 1 ? 'falta 1 consulta' : `faltan ${String(count)} consultas`,
  automaticPaused: 'Pausada',
  automaticEnded: 'Terminó',
  automaticWithEmail: 'Con correo',
  automaticPause: 'Pausar',
  automaticResume: 'Reanudar',
  automaticEdit: 'Editar',
  automaticDelete: 'Borrar',
  automaticDeleteWhat: (masked: string) => `la búsqueda automática de ${masked}`,
  automaticRuns: 'Ver corridas',
  automaticRunsHide: 'Ocultar corridas',
  automaticRunsLoading: 'Cargando corridas…',
  automaticRunsEmpty: 'Todavía no hay corridas.',
  automaticRunning: 'En curso',
  automaticMissed: 'Omitida',
  automaticTomorrow: 'mañana',
  // Las fichas en ventana y la lista de lo que se ve (F7; Benji, 01/12/2026:
  // «que no se vea todo amontonado, necesito mucho orden»).
  shownList: 'A la vista en el globo',
  openCard: 'Abrir la ficha de',
  cardWindow: (seq: string) => `Ficha del N.º ${seq}`,
  closeCard: 'Cerrar la ficha',
  previousCard: 'Anterior',
  nextCard: 'Siguiente',
  cardPosition: (index: number, total: number) => `${String(index)} de ${String(total)}`,
  samePoint: 'Mismo punto',
  samePointAs: 'Mismo punto que',
  samePointHint: 'Dieron la misma antena: en el globo van juntos.',
  dragCard: 'Arrastra la ficha para moverla',
  imeiOpen: 'Ver el equipo de este IMEI',
  // En la ficha de un resultado y en el historial.
  automate: 'Automatizar',
  automateHint: 'Consultar este número solo, a horas fijas',
  automaticChip: 'Automática',
  automaticChipHint: 'La hizo una búsqueda automática',
  // «Accesos» → «Búsquedas»: las de todas las personas (solo superusuarios;
  // Benji, 01/12/2026: «saber qué está buscando cada uno»).
  teamTab: 'Búsquedas',
  teamViewLabel: 'Qué ver del equipo',
  teamViewLookups: 'Consultas',
  teamViewCases: 'Carpetas',
  teamCasesTitle: 'Carpetas de las demás personas',
  teamCasesIntro: 'Agrupadas por persona. Se abren solo para leer; al volver regresas aquí.',
  teamCasesEmpty: 'Nadie más tiene carpetas todavía.',
  teamCasesEmptyFilter: 'Nadie más tiene carpetas con ese estado.',
  teamCasesUnknown: 'Sin nombre',
  teamCasesCount: (count: number) =>
    count === 1 ? '1 carpeta' : `${count.toLocaleString('es-MX')} carpetas`,
  teamTitle: 'Búsquedas de todas las personas',
  teamIntro:
    'Qué número consultó cada persona, a qué compañía, cuándo y cómo salió. Revisarlas también queda en la bitácora.',
  teamPerson: 'Persona',
  teamEveryone: 'Todas las personas',
  teamStatus: 'Resultado',
  teamAnyStatus: 'Todos',
  teamSucceeded: 'Exitosas (con ubicación)',
  teamFailed: 'Fallidas (todas)',
  teamOutOfRange: 'Fuera de alcance',
  teamSourceError: 'Error de la compañía',
  teamSource: 'Compañía',
  teamAnySource: 'Las dos',
  teamOrigin: 'Cómo se lanzó',
  teamAnyOrigin: 'A mano y automáticas',
  teamManual: 'A mano',
  teamAutomatic: 'Automáticas',
  teamFrom: 'Desde',
  teamTo: 'Hasta',
  teamNumber: 'Número',
  teamNumberPlaceholder: 'Dígitos del número',
  teamClear: 'Quitar filtros',
  teamSummary: 'Por persona',
  teamSummaryEmpty: 'Nadie ha buscado con estos filtros.',
  teamLookups: (count: number) => (count === 1 ? '1 búsqueda' : `${String(count)} búsquedas`),
  teamSuccessRate: (percent: string) => `${percent} exitosas`,
  teamLast: 'Última',
  teamFailedCount: (count: number) => (count === 1 ? '1 fallida' : `${String(count)} fallidas`),
  teamAutomaticCount: (count: number) =>
    count === 1 ? '1 automática' : `${String(count)} automáticas`,
  teamPickPerson: 'Ver solo las de esta persona',
  // Avisos en vivo (ADR-0007): la lista del equipo no se vuelve a pedir sola
  // (cada vez queda una revisión en la bitácora); se avisa y la persona decide.
  teamNews: (count: number) =>
    count === 1
      ? 'Hay 1 búsqueda nueva del equipo.'
      : `Hay ${String(count)} búsquedas nuevas del equipo.`,
  teamShowNews: 'Mostrar',
  teamLoading: 'Cargando búsquedas…',
  teamEmpty: 'No hay búsquedas con estos filtros.',
  teamMore: 'Ver más',
  teamShowOnGlobe: 'Ver en el globo',
  teamShowOnGlobeOf: (phone: string, person: string) => `Ver en el globo ${phone}, de ${person}`,
  teamViaOraculo: 'Por Oráculo',
  teamDirect: 'Directo',
  teamExport: 'Exportar CSV',
  teamExporting: 'Exportando…',
  teamExported: (count: number) =>
    count === 1 ? 'Se descargó 1 búsqueda.' : `Se descargaron ${String(count)} búsquedas.`,
  teamExportTruncated: (count: number) =>
    `Se descargaron las ${String(count)} más recientes; acota las fechas para bajar el resto.`,
  teamExportEmpty: 'No hay nada que exportar con estos filtros.',
  colPerson: 'Persona',
  colUser: 'Usuario',
  colStatus: 'Resultado',
  colDetail: 'Detalle',
  colOrigin: 'Origen',
  colVia: 'Entrada',
  colLat: 'Latitud',
  colLng: 'Longitud',
  colRadius: 'Radio (m)',
  colElapsedSeconds: 'Duración (s)',
  // Ficha del equipo al tocar el IMEI (F7, ADR-0004; Benji, 01/12/2026).
  deviceTitle: 'Ficha del equipo',
  deviceClose: 'Cerrar la ficha del equipo',
  // El botón de abajo en el celular (la «×» de arriba lleva deviceClose).
  deviceCloseShort: 'Cerrar',
  deviceLoading: 'Identificando el equipo…',
  deviceLoadingSteps: ['Leyendo el TAC', 'Buscando el modelo', 'Trayendo la foto'],
  deviceNotFound: 'Modelo no encontrado',
  deviceNotFoundDetail:
    'Los primeros 8 dígitos de este IMEI no están en la lista pública de modelos.',
  deviceNoSpecs: 'No hay características públicas de este modelo.',
  devicePartial:
    'No se pudo consultar internet: solo se muestran la marca y el modelo. Intenta más tarde.',
  deviceNoImage: 'Sin foto',
  deviceRetry: 'Reintentar',
  deviceBrand: 'Marca',
  deviceModelCode: 'Clave',
  deviceYear: 'Año',
  deviceVariant: 'Variante',
  deviceTac: 'TAC',
  devicePhotoCredit: 'Foto',
  deviceSources: 'Fuentes',
  deviceValuesNote: 'Los valores vienen como los publica la fuente (en inglés).',
} as const;

/** Nombre de cada campo de la tarjeta (y de la ficha que se copia). */
export const FIELD_LABELS = {
  query: 'Número',
  source: 'Compañía',
  coordinates: 'Coordenadas',
  radius: 'Radio',
  network: 'MCC-MNC',
  lac: 'LAC',
  cellId: 'Cell ID',
  cellSite: 'Sitio · sector',
  deviceModel: 'Modelo',
  imei: 'IMEI',
} as const;

/** El texto del botón: «Buscar», o «Buscar 3 números» con una lista. */
export function submitLabel(count: number): string {
  return count > 1 ? `${TEXTS.submit} ${String(count)} números` : TEXTS.submit;
}

/**
 * Frases de «Casos» (F7, ADR-0003): carpetas, números, seguimiento y la
 * reproducción del trayecto. Aparte de `TEXTS` para revisarlas juntas.
 */
export const CASE_TEXTS = {
  section: 'Casos',
  title: 'Carpetas de casos',
  description:
    'Junta los números de un caso y mira su trayecto en el globo: de antena en antena, con la hora, la distancia y la velocidad estimada.',
  othersInTeam: 'Las carpetas de las demás personas están en «Accesos → Búsquedas → Carpetas».',
  newCase: '+ Nueva carpeta',
  newTitle: 'Nueva carpeta',
  editTitle: 'Editar carpeta',
  name: 'Nombre del caso',
  namePlaceholder: 'Ej. Robo en el Centro, CI-123/2026',
  notes: 'Notas',
  notesPlaceholder: 'Lo que ayude a quien abra la carpeta: hechos, fechas, a quién avisar…',
  create: 'Crear carpeta',
  save: 'Guardar cambios',
  saving: 'Guardando…',
  loading: 'Cargando carpetas…',
  empty: 'Todavía no hay carpetas. Crea una y agrega los números del caso.',
  emptyFilter: 'No hay carpetas con este filtro.',
  filterLabel: 'Mostrar',
  filterOpen: 'Abiertas',
  filterClosed: 'Cerradas',
  filterAll: 'Todas',
  open: 'Abierta',
  closed: 'Cerrada',
  close: 'Cerrar caso',
  reopen: 'Reabrir',
  edit: 'Editar carpeta',
  editNameHint: 'Editar nombre y notas',
  // Las notas van en un renglón para que el reproductor se vea entero al
  // abrir la carpeta (Benji, 04/12/2026); tocarlas las abre completas.
  notesExpand: 'Ver las notas completas',
  notesCollapse: 'Volver las notas a un renglón',
  delete: 'Borrar',
  deleteWhat: (name: string) => `la carpeta «${name}»`,
  // Benji, 03/12/2026: «necesito que la gente encuentre cómo volver».
  back: 'Volver a carpetas',
  backToTeam: 'Volver a Búsquedas',
  breadcrumbs: 'Ubicación en Casos',
  caseNumber: (id: number) => `Carpeta ${String(id)}`,
  numbersCount: (count: number) => (count === 1 ? '1 número' : `${String(count)} números`),
  updated: (when: string) => `Actualizada ${when}`,
  createdBy: (name: string) => `De ${name}`,
  readOnly: 'Solo lectura',
  readOnlyHint: (name: string) =>
    `Esta carpeta es de ${name}: la puedes ver, pero solo quien la creó la cambia.`,
  someoneElse: 'otra persona',
  closedHint: 'Carpeta cerrada: reábrela para agregar números o seguirlos.',
  numbersTitle: 'Números del caso',
  noNumbers: 'Esta carpeta todavía no tiene números.',
  addNumber: 'Agregar número',
  label: 'Etiqueta (opcional)',
  labelPlaceholder: 'Ej. Sospechoso 1, víctima…',
  add: 'Agregar',
  adding: 'Agregando…',
  // Las geolocalizaciones de cada número (consultas con coordenadas), en el
  // periodo de arriba del mapa (Benji, 04/12/2026); con «+», el periodo trae
  // más de las que se cargaron.
  geos: (count: number, inPeriod: boolean, more = false) =>
    `${String(count)}${more ? '+' : ''} ${count === 1 && !more ? 'geo' : 'geos'}${inPeriod ? ' en el periodo' : ''}`,
  geosHint: 'Geolocalizaciones: consultas con coordenadas',
  lastAt: (when: string) => `última ${when}`,
  watchTrack: 'Ver trayecto',
  watching: 'En pantalla',
  follow: 'Seguir',
  followHint: 'Consultarlo solo cada cierto tiempo (búsqueda automática)',
  // El estado del seguimiento junto a sus datos, con pausar y eliminar ahí
  // mismo (Benji, 04/12/2026: «si lo eliminas ya no tiene que pasar nada; si
  // lo pausas, ok… tienes que poner la opción de pausar y la de eliminar»).
  following: (every: string) => `Seguimiento activo · ${every}`,
  followPaused: 'Seguimiento en pausa',
  followPause: 'Pausar seguimiento',
  followResume: 'Reanudar seguimiento',
  followDelete: 'Eliminar seguimiento',
  followDeleteWhat: (number: string) => `de ${number} (su búsqueda automática)`,
  // «Editar» un número de la carpeta (Benji, 04/12/2026: «debe de haber una
  // opción para editar el nombre de cada número»).
  editNumber: 'Editar',
  editNumberHint: 'Cambiar su etiqueta',
  editNumberTitle: 'Editar número',
  editNumberSave: 'Guardar',
  editNumberSaving: 'Guardando…',
  editNumberEmptyHint: 'Déjala vacía para quitarla.',
  remove: 'Quitar',
  removeWhat: (number: string) => `${number} de la carpeta`,
  removeHint: 'Su búsqueda automática, si tiene, sigue en «Automáticas».',
  everyMinutes: (minutes: number) =>
    minutes % 60 === 0
      ? `cada ${String(minutes / 60)} ${minutes === 60 ? 'hora' : 'horas'}`
      : `cada ${String(minutes)} min`,
  // El reproductor del trayecto.
  trackTitle: 'Trayecto',
  trackPick: 'Elige un número para ver su trayecto.',
  trackLoading: 'Trazando el trayecto…',
  trackEmpty: 'Este número todavía no tiene consultas.',
  // El periodo de arriba del mapa (Benji, 04/12/2026).
  trackEmptyPeriod: 'No hay consultas en este periodo.',
  trackEmptyPeriodHint: 'Elige otras fechas o «Todo».',
  trackTruncated: (limit: number) => `Se muestran las ${String(limit)} más recientes`,
  // El mismo aviso donde no cabe el largo (la tableta).
  trackTruncatedShort: (limit: number) => `Últimas ${String(limit)}`,
  trackTruncatedHint: (limit: number, names: string) =>
    `En este periodo hay más de ${String(limit)} consultas de ${names}: se muestran las ${String(limit)} más recientes. Elige menos días para ver las de antes.`,
  periodLabel: 'Periodo',
  periodPresetsLabel: 'Atajos del periodo',
  periodHint:
    'De qué días se ven las consultas en el mapa, en la lista de números y en el reporte (días de la Ciudad de México)',
  periodToday: 'Hoy',
  periodWeek: '7 días',
  periodMonth: '30 días',
  periodAll: 'Todo',
  periodCustom: 'Fechas',
  periodFrom: 'Del',
  periodTo: 'al',
  periodFromLabel: 'Desde el día',
  periodToLabel: 'Hasta el día',
  trackNoCoordinates:
    'Ninguna de estas consultas trae coordenadas: la línea de tiempo sigue, pero no hay recorrido que dibujar.',
  play: 'Reproducir',
  pause: 'Pausar',
  replay: 'Repetir',
  previous: 'Parada anterior',
  next: 'Parada siguiente',
  // Benji, 05/12/2026: un paso (una parada) y hasta el extremo, cada uno con
  // su botón; el globo de ayuda dice su tecla.
  toStart: 'Ir al inicio',
  toEnd: 'Ir al final',
  previousHint: 'Parada anterior (←)',
  nextHint: 'Parada siguiente (→)',
  toStartHint: 'Ir al inicio (Inicio)',
  toEndHint: 'Ir al final (Fin)',
  playHint: (label: string) => `${label} (Espacio)`,
  speed: 'Velocidad',
  timeline: 'Línea de tiempo del trayecto',
  // El modo de la cámara lo elige la persona (Benji, 04/12/2026): «Vista
  // general» o «Seguir»; nada más lo cambia.
  cameraModeLabel: 'Cámara',
  followCamera: 'Cámara: seguir',
  overview: 'Vista general',
  // El botón de abajo a la derecha del mapa (Benji, 05/12/2026: «un tipo
  // zoom inverso… todos los puntos en el mapa de una manera céntrica»):
  // hace lo mismo que «Vista general».
  fitAll: 'Centrar todos los puntos',
  // Benji, 02/12/2026: «que ese mismo seguimiento también se pueda ver en el globo».
  globeView: 'Vista en globo',
  globeViewExit: 'Salir del globo',
  // Lo que se lee en los botones (el nombre completo va en el `title`).
  followCameraShort: 'Seguir',
  overviewShort: 'Vista general',
  globeViewShort: 'Globo',
  // Modo del trayecto: el recorrido animado o el mapa de calor (02/12/2026).
  viewModeLabel: 'Cómo se ve el trayecto',
  controlsBigger: 'Mandos con etiquetas',
  controlsSmaller: 'Mandos compactos (solo íconos)',
  // Benji, 04/12/2026: apagado, la ruta y las paradas salen conforme avanza.
  fullRoute: 'Todo el trazado',
  fullRouteHint:
    'Encendido, la ruta y todas las paradas desde el inicio; apagado, salen conforme avanza la reproducción',
  viewModeRoute: 'Recorrido',
  viewModeHeat: 'Mapa de calor',
  // El calor cuenta geos, no tiempo (Benji, 04/12/2026: «tiene que decir no
  // tiempo, sino cuántas geos… de menos geos a más geos»).
  heatLegendTitle: 'Geos por zona',
  heatLegendFrom: 'Menos geos',
  heatLegendTo: 'Más geos',
  heatGeos: (geos: number) => (geos === 1 ? '1 geo' : `${String(geos)} geos`),
  heatLegendTap: 'Toca una zona para acercarte y ver su detalle',
  // El detalle de una zona de calor (Benji, 02/12/2026: «si les hago clic a
  // las zonas de calor, me tiene que dar datos»).
  heatSiteLabel: 'Detalle de la zona',
  heatSiteClose: 'Cerrar el detalle',
  heatSiteGeos: (geos: number) =>
    geos === 1 ? '1 geo registrada aquí' : `${String(geos)} geos registradas aquí`,
  heatSiteFirst: 'Primera',
  heatSiteLast: 'Última',
  heatSiteAntenna: (ids: string) => `Antena ${ids}`,
  heatSiteSpan: (first: string, last: string) => (first === last ? first : `${first} – ${last}`),
  heatSiteNote: 'Cada geo es una consulta con ubicación registrada en esta zona.',
  // El abanico de una zona (Benji, 07/12/2026: «las geos desglosadas»).
  heatFanLabel: (geos: number) =>
    geos === 1 ? '1 geo en esta zona' : `${geos.toLocaleString('es-MX')} geos en esta zona`,
  heatFanGeo: (order: number, label: string) => `Geo ${String(order)}: ${label}`,
  heatLegendHint:
    'Cada zona calienta según cuántas geos (consultas con ubicación) se registraron ahí: la más cálida es la que tiene más. Con varios números se suman.',
  hudTime: 'Hora',
  hudPlace: 'Lugar',
  hudDistance: 'Recorrido',
  // Lo recorrido «2.3 km / 14.1 km»: el total, en chico.
  hudOfTotal: (total: string) => `/ ${total}`,
  hudStop: (index: number, total: number) => `Parada ${String(index)} de ${String(total)}`,
  hudNoCoordinates: 'Sin coordenadas',
  hudNoCoordinatesHint: 'Esta consulta no trajo ubicación: el marcador sigue de largo.',
  hudSearching: 'Ubicando…',
  hudSpeedHint:
    'Distancia en línea recta entre antenas entre el tiempo que pasó: una estimación, no la velocidad real.',
  radius: (meters: string) => `Radio ${meters}`,
  stopTick: (index: number, when: string, located: boolean) =>
    `Parada ${String(index)}, ${when}${located ? '' : ', sin coordenadas'}`,
  // «Agregar a caso» (historial y ficha).
  addToCase: 'Agregar a caso',
  addToCaseHint: 'Guardar este número en una carpeta de caso',
  addToCaseTitle: 'Agregar a una carpeta',
  addToCaseIntro: (masked: string) =>
    `Elige la carpeta para ${masked}. La carpeta muestra todas sus geolocalizaciones.`,
  addToCaseNone: 'No tienes carpetas abiertas. Crea una aquí mismo:',
  addToCaseQuick: 'Nombre de la carpeta nueva',
  addToCaseCreate: 'Crear y agregar',
  alreadyIn: 'Ya está',
  addedTo: (name: string) => `Agregado a «${name}».`,
  openCase: 'Abrir carpeta',
  // «Agregar número» con el historial propio (Benji, 02/12/2026: «que
  // conforme yo voy escribiendo el número, me vaya saliendo el dropdown con
  // las opciones disponibles, con su respectiva fecha y hora»).
  historyListLabel: 'Números de tu historial',
  historySearching: 'Buscando en tu historial…',
  historyNoMatches: 'Ningún número de tu historial con ubicación empieza así.',
  historyNumberDetail: (lookups: number, located: number, when: string) =>
    `${lookups === 1 ? '1 consulta' : `${String(lookups)} consultas`} · ${String(located)} con ubicación · última ${when}`,
  historyInCase: 'Ya en la carpeta',
  // Las tres acciones de cada número, siempre las tres (Benji, 03/12/2026:
  // no entendía por qué un número tenía «Seguir» y otro no).
  followAction: 'Seguir cada cierto tiempo',
  followActive: (every: string) => `Seguimiento activo ${every}`,
  followActiveHint: 'Ya se consulta solo; se pausa o se elimina aquí abajo o en «Automáticas».',
  carriersLabel: (names: string) => `Compañía: ${names}`,
  // Varios números en el trayecto (Benji, 02/12/2026: «que tú puedas ver un
  // número, otro o ambos al mismo tiempo»).
  lanesLabel: 'Números en el trayecto',
  lanesHint:
    'Toca un número para que la cámara lo siga. El ojo lo muestra u oculta en el mapa y el cuadrito cambia su color.',
  lanePrimary: 'Principal',
  // Benji, 02/12/2026: «el usuario tiene que poder elegir de qué número o
  // persona; o sea, alternar entre uno y otro».
  laneFollowHint: 'Seguir a este número: la cámara y el panel de datos serán los suyos.',
  // El del chip principal en la «Vista en globo» (ahí ya no dice «Principal»).
  lanePrimaryHint: 'Principal: la cámara y el panel de datos son los suyos.',
  laneShow: (name: string) => `Ver en el mapa: ${name}`,
  watchCardHint: 'Seguir este número en el trayecto',
  cameraTarget: 'Cámara:',
  cameraTargetLabel: 'A quién sigue la cámara',
  laneMarkerHint: 'Toca el marcador o una antena de un número para seguirlo.',
  // «Que el usuario pueda personalizar los colores… según el número».
  laneColorButton: (name: string) => `Color de ${name}`,
  laneColorOption: (color: string) => `Color ${color}`,
  laneColorGrid: 'Paleta',
  laneColorFree: 'A tu gusto',
  laneColorHue: 'Tono',
  laneColorLight: 'Luz',
  laneColorPreview: 'Color elegido',
  laneColorUse: 'Usar este color',
  // El panel de datos, a la izquierda del mapa (Benji, 05/12/2026), y
  // plegarlo a su cabeza (04/12/2026).
  hudLabel: 'Panel de datos',
  hudCollapse: 'Plegar el panel de datos',
  hudExpand: 'Desplegar el panel de datos',
  // La ficha técnica de una parada o de un tramo (Benji, 04/12/2026: al
  // tocar un punto o la línea, acercarse y ver sus datos).
  pointCardLabel: 'Ficha técnica de la parada',
  legCardLabel: 'Ficha técnica del tramo',
  pointCardClose: 'Cerrar la ficha',
  pointCardStop: (index: number, total: number) => `Parada ${String(index)} de ${String(total)}`,
  pointCardLeg: (from: number, to: number) => `Tramo ${String(from)} → ${String(to)}`,
  pointCardWhen: 'Fecha y hora',
  pointCardAntenna: 'Antena',
  pointCardImei: 'IMEI',
  pointCardModel: 'Equipo',
  pointCardFromPrevious: (index: number) => `Desde la ${String(index)}`,
  pointCardFirst: 'Primera parada',
  pointCardSpeed: 'Velocidad est.',
  pointCardDwell: 'Tiempo ahí',
  pointCardDwellHint: 'Hasta la siguiente consulta del número.',
  pointCardLast: 'Última consulta',
  pointCardDepart: 'Salida',
  pointCardArrive: 'Llegada',
  pointCardDistance: 'Distancia',
  pointCardDuration: 'Tiempo',
  // El número seguido aún no tiene consulta a esta hora: su marcador espera
  // en su primera antena (Benji, 03/12/2026).
  hudStartsAt: (when: string) => `Empieza el ${when}`,
  hudStartsAtHint:
    'Este número todavía no tiene consultas a esta hora: su marcador espera en su primera ubicación y arranca al llegar su primera consulta.',
  coincidence: (a: string, b: string, meters: string, minutes: number) =>
    `Coincidencia: ${a} y ${b} a ${meters} (${String(minutes)} min)`,
  // El mismo aviso en el mapa angosto: «Coincidencia» y, con las cuentas de
  // color de los dos números, la distancia y los minutos (05/12/2026).
  coincidenceShortTitle: 'Coincidencia',
  coincidenceShort: (meters: string, minutes: number) => `${meters} · ${String(minutes)} min`,
  coincidencePair: (a: string, b: string) => `${a} y ${b}`,
  coincidenceHint: (distance: string, minutes: number) =>
    `Los dos marcadores están a menos de ${distance} y sus consultas se hicieron con menos de ${String(minutes)} minutos de diferencia.`,
  // El registro de «Coincidencias» junto a la línea de tiempo (03/12/2026).
  coincidenceLogTitle: 'Coincidencias',
  coincidenceLogLabel: 'Registro de coincidencias del trayecto',
  coincidenceLogCount: (reached: number, total: number) => `${String(reached)} de ${String(total)}`,
  coincidenceLogHint: (distance: string, minutes: number) =>
    `Dos números a menos de ${distance} entre sus antenas y con menos de ${String(minutes)} min entre sus consultas. Tocar una lleva la reproducción a ese momento y el mapa a ese lugar, con su ficha; las que aún no ocurren se ven tenues.`,
  // La regla, a la vista en la cabeza del registro (Benji, 04/12/2026).
  coincidenceRule: (distance: string, minutes: number) =>
    `a menos de ${distance} y ${String(minutes)} min`,
  // El radio se elige por carpeta (Benji, 04/12/2026: «debemos de poder
  // definir el radio… por defecto a 0,5 kilómetro… editable»).
  coincidenceRadius: 'Radio',
  coincidenceRadiusUnit: 'km',
  coincidenceRadiusLabel: 'Radio de coincidencia, en kilómetros',
  coincidenceRadiusLess: 'Reducir el radio de coincidencia',
  coincidenceRadiusMore: 'Ampliar el radio de coincidencia',
  coincidenceRadiusHint: (min: string, max: string) =>
    `De ${min} a ${max}. Escribe el radio y presiona Enter; Esc regresa al de antes.`,
  coincidenceLogEmptyRadius: (distance: string) =>
    `Sin coincidencias a menos de ${distance}: prueba con un radio mayor.`,
  // La coincidencia elegida, en el mapa (Benji, 04/12/2026: «información
  // clara, como qué hora, dónde…»).
  coincidenceCardLabel: (n: number) => `Detalle de la coincidencia ${String(n)}`,
  coincidenceCardClose: 'Cerrar la coincidencia',
  coincidenceCardPlace: 'Lugar',
  coincidenceCardDistance: 'Distancia',
  coincidenceCardGap: 'Diferencia',
  coincidenceCardRadius: 'Radio',
  coincidenceCardMinutes: (minutes: number) => `${String(minutes)} min`,
  coincidenceCardNoAntenna: 'Antena sin dato',
  coincidenceLogJump: (a: string, b: string, when: string) =>
    `Ir a la coincidencia de ${a} y ${b} (${when})`,
  // Cada coincidencia es una tarjeta (04/12/2026): «Coincidencia N», sus
  // fichas y los dos números a cada lado de la flecha doble.
  coincidenceLogItem: (n: number) => `Coincidencia ${String(n)}`,
  coincidenceLogGap: (minutes: number) => `${String(minutes)} min de diferencia`,
  coincidenceLogLink: '↔',
  coincidenceLogCell: (cellId: string) => `Antena ${cellId}`,
  // El registro se pliega a su cabeza para darle más alto al mapa.
  coincidenceLogShow: 'Mostrar la lista de coincidencias',
  coincidenceLogHide: 'Ocultar la lista de coincidencias',
} as const;

/**
 * «Generar reporte» de una carpeta o de una consulta (F7, ADR-0005). «Generando…»
 * es la frase del monitor para el mismo momento.
 */
export const REPORT_TEXTS = {
  generate: 'Generar reporte',
  generateHint:
    'El reporte en PDF (se descarga) o en HTML interactivo con mapa (se abre en otra pestaña)',
  caseTitle: 'Reporte de la carpeta',
  lookupTitle: 'Reporte de la consulta',
  caseIntro: (name: string, period: string | null) =>
    `Trae los números de «${name}» con sus consultas ${period ?? 'de todo su historial'}, cada una con su hora, compañía, coordenadas, antena e IMEI, la ficha del equipo, el trayecto con distancia y velocidad estimada, y las búsquedas automáticas.`,
  lookupIntro:
    'Trae la consulta con su hora, compañía, coordenadas, antena e IMEI, y la ficha del equipo.',
  pdf: 'PDF',
  pdfHint: 'Para imprimir o mandar: portada, resumen, tabla de consultas y mapa del trayecto.',
  html: 'HTML interactivo',
  htmlHint:
    'Un solo archivo que se abre en el navegador: mapa con calles, reproducción del trayecto, filtros y fichas.',
  generating: 'Generando…',
  done: 'Listo: revisa tus descargas.',
  audit: 'Cada reporte queda en la bitácora: quién, de qué y en qué formato.',
  confidential: 'Es confidencial: no lo reenvíes fuera del área.',
} as const;

/** «1 crédito» o «N créditos». */
function credits(count: number): string {
  return count === 1 ? '1 crédito' : `${count.toLocaleString('es-MX')} créditos`;
}

/** «Telcel: 2 créditos por consulta» o «3 consultas × 2 créditos, Telcel». */
function costDetail(count: number, price: number, company: string): string {
  return count === 1
    ? `${company}: ${credits(price)} por consulta`
    : `${count.toLocaleString('es-MX')} consultas × ${credits(price)}, ${company}`;
}

/**
 * Créditos de consulta (Benji, 07/12/2026: «cada consulta se va a hacer que
 * se gaste un crédito»): el saldo en la cápsula de la sesión, «Mis créditos»,
 * el aviso de Localizar y «Accesos → Créditos».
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
    'Cada consulta que responde la compañía gasta lo que cuesta esa compañía, también las de tus búsquedas automáticas. Si la compañía falla, no se cobra.',
  pricesLine: (prices: readonly { name: string; cost: number }[]) =>
    `Precio por consulta: ${prices.map((price) => `${price.name} ${price.cost.toLocaleString('es-MX')}`).join(' · ')}.`,
  myPricesTitle: 'Precio por consulta:',
  priceEach: (cost: number) => credits(cost),
  unlimitedHint: 'Eres superusuario: tus consultas no gastan créditos.',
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
  // Localizar sin créditos (Benji: bloquear y avisar).
  empty: 'Te quedaste sin créditos: no puedes buscar.',
  notEnough: (balance: number, count: number, total: number) =>
    `Solo te ${balance === 1 ? 'queda 1 crédito' : `quedan ${balance.toLocaleString('es-MX')} créditos`} y buscar ${count === 1 ? 'este número' : `${count.toLocaleString('es-MX')} números`} cuesta ${credits(total)}.`,
  low: (balance: number) =>
    balance === 1
      ? 'Te queda 1 crédito.'
      : `Te quedan ${balance.toLocaleString('es-MX')} créditos.`,
  askMore: 'Pedir más créditos',
  // Antes de confirmar una consulta o una automática: consultas × el precio
  // de la compañía (Benji: «cuántos créditos se les van a descontar»).
  cost: (total: number, count: number, price: number, company: string) =>
    `Esto descontará ${credits(total)} de tu saldo (${costDetail(count, price, company)}).`,
  costFree: (company: string) => `${company} no cobra: esto no descontará créditos.`,
  costLeft: (balance: number, left: number) =>
    `Tienes ${balance.toLocaleString('es-MX')}; te quedarán ${left.toLocaleString('es-MX')}.`,
  costShort: (balance: number) => `Solo tienes ${balance.toLocaleString('es-MX')}: no te alcanzan.`,
  costShortAuto: (balance: number) =>
    `Solo tienes ${balance.toLocaleString('es-MX')}: las corridas sin crédito se saltarán.`,
  costUnlimited: (total: number, count: number, price: number, company: string) =>
    `Son ${credits(total)} (${costDetail(count, price, company)}), pero eres superusuario: no se te descuentan.`,
  // «Accesos → Créditos» (solo superusuarios; Benji: «todo un panel bien
  // estructurado»): resumen, precios, solicitudes, saldos e historial.
  tab: 'Créditos',
  summaryPending: 'Solicitudes pendientes',
  summaryGiven: 'Créditos en saldos',
  summaryEmpty: 'Personas sin créditos',
  pricesTitle: 'Precio por consulta',
  pricesHint:
    'Lo que se descuenta por cada consulta que responde la compañía. El cambio vale desde la siguiente consulta.',
  connected: 'Conectada',
  notConnected: 'Sin conectar',
  notConnectedHint:
    'Una compañía nueva queda «Sin conectar» hasta que el servicio interno la consulte; su precio ya queda listo.',
  priceLabel: (company: string) => `Créditos por consulta en ${company}`,
  perLookup: 'por consulta',
  remove: 'Quitar',
  removeLabel: (company: string) => `Quitar ${company}`,
  addTitle: 'Agregar compañía',
  addName: 'Nombre',
  addNamePlaceholder: 'Ej. AT&T',
  addCost: 'Créditos por consulta',
  add: 'Agregar',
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
