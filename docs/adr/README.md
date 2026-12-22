# Decisiones de arquitectura (ADR)

Cada decisión que cambia cómo está armado el transcriptor queda aquí, con Contexto, Decisión, Alternativas consideradas y Consecuencias (`CLAUDE.md`, sección 5). Las que vienen de otro módulo se citan con su nombre («ADR-0042 del monitor», «ADR-0010 del localizador»).

| ADR | Título | Estado |
|---|---|---|
| [0001](0001-copiar-piezas-del-localizador.md) | Copiar las piezas del localizador en lugar de un paquete compartido | Aceptado |
| [0002](0002-motor-de-transcripcion-y-resumen.md) | Motor de transcripción y resumen | Propuesto (F2) |
| [0003](0003-diccionario-de-temas-y-claves.md) | Diccionario de temas y claves | Aceptado en ausencia de Benji |
| [0004](0004-audios-cifrados-90-dias.md) | Audios cifrados en disco, borrados a los 90 días | Aceptado |
| [0005](0005-creditos-por-minuto-de-audio.md) | Créditos por minuto de audio | Aceptado |
| [0006](0006-reportes-de-audios-y-carpetas.md) | Reportes de audios y carpetas | Aceptado en ausencia de Benji |
| [0007](0007-motor-openai-y-analisis-con-ia.md) | Motor de OpenAI y análisis con IA | Propuesto (F7) |
| [0008](0008-correccion-manual-de-la-transcripcion.md) | Corrección manual de la transcripción | Aceptado |
| [0009](0009-unir-renglones-de-la-transcripcion.md) | Unir renglones de la transcripción | Aceptado |
| [0010](0010-lectura-sincronizada-con-avance-estimado.md) | Lectura sincronizada con avance estimado por palabra | Aceptado |
| [0011](0011-rediseno-mesa-de-escucha.md) | Rediseño «Mesa de escucha» | Aceptado |
| [0012](0012-rediseno-cabina.md) | Rediseño «Cabina»: el texto como escenario y más movimiento | Aceptado |
| [0013](0013-demostracion-del-proceso.md) | Demostración del proceso sin volver a procesar | Aceptado |
| [0014](0014-secciones-y-diccionario-que-propone.md) | Rediseño de Casos, Diccionario y Accesos, y un diccionario que propone | Aceptado |
| [0015](0015-respaldo-sin-saldo.md) | Si el motor de pago se queda sin saldo, transcribe Whisper | Aceptado |
