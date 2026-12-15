# ADR-0008: Corrección manual de la transcripción

- **Estado:** aceptado por Benji en el chat (14/12/2026, «sí, hazlo así»).
- **Fase:** F7, parte 2.

## Contexto

Benji pidió que, ya con el texto, el equipo pueda corregir ahí mismo lo que no cuadre: una palabra mal oída o un renglón atribuido a quien no lo dijo. La transcripción es **evidencia** de una investigación: lo que escribió la máquina no se puede perder, tiene que quedar claro qué cambió una persona, quién y cuándo, y dos analistas que corrigen el mismo audio no se deben pisar sin enterarse.

Los hallazgos del análisis (F4) y las citas de la IA (F7, parte 1) se calculan sobre el texto: guardan la letra donde empieza y termina cada palabra. Si el texto cambia, esas posiciones dejan de cuadrar.

## Decisión

1. **Se corrige el renglón en su lugar.** `transcript_segments.text` y `speaker` guardan siempre lo vigente; el análisis, la búsqueda, la alineación y los reportes no cambian su forma de leer. La migración 0005 agrega:
   - `original_text` y `original_speaker`: lo de la máquina, copiado en la **primera** corrección y nunca tocado después; vacíos si el renglón no se ha corregido;
   - `edited_by` y `edited_at`: quién hizo la última corrección y cuándo;
   - `changed_at`: la última vez que cambió el texto o el hablante (por corregir o por restaurar); no se borra al restaurar.
2. **Quién y cuándo.** Corrige la dueña del audio o un superusuario, igual que «Volver a transcribir»; quien lo ve por una carpeta compartida solo lo lee (403). Solo con el audio listo y sin «Volver a transcribir» pendiente (409 `audio_busy`); un «Volver a analizar» pendiente no bloquea, para corregir varios renglones seguidos.
3. **La base cuida la evidencia**, no solo la API:
   - la política `transcript_segments_edit` (FOR UPDATE) deja cambiar renglones solo a la dueña, al superusuario y al sistema;
   - el CHECK `transcript_segments_edited` amarra quién, cuándo y el original;
   - el disparador `transcript_segments_evidence` (BEFORE UPDATE) rechaza, fuera del modo sistema, cambiar el audio, la posición o los tiempos; cambiar el texto o el hablante sin dejar quién y cuándo; guardar como original algo que no era lo que había; tocar el original en correcciones posteriores; y restaurar a algo que no sea exactamente el original. También pone `changed_at`.
4. **Choque optimista.** La pantalla manda el texto y el hablante que tenía al empezar (`baseText`, `baseSpeaker`). Si alguno ya no es el de la base, 409 `segment_changed` con lo que dice ahora; la pantalla lo muestra (con el hablante, si también cambió) y ofrece «Usar el mío de todos modos» o «Descartar el mío». «El mío» son solo los campos que la persona cambió: los demás se quedan como los dejó la otra persona.
5. **El texto corregido** se limpia igual en el servidor y en la pantalla: sin espacios en los extremos, saltos de línea y tabuladores vueltos espacio, sin caracteres invisibles (categoría Unicode «Otro»: control, formato como U+202E o U+200B, surrogados, uso privado y sin asignar), de 1 a 2,000 letras; un renglón de la máquina más largo que eso puede crecer hasta su largo más 500.
6. **El análisis se rehace** con el texto vigente al guardar o restaurar (el mecanismo de la F4, sin cobrar créditos). Mientras tanto, y si el rehecho falla, los hallazgos y las citas de la IA de los renglones que cambiaron después del último análisis (`changed_at` posterior) no se resaltan ni en la pantalla ni en los reportes; el reporte lo dice en una nota. La «misma voz» de un hablante (`same_as`, ADR-0007) no es una cita y se queda, salvo que señale a una letra que ya no es la voz que describió la IA: la que una corrección dejó sin renglones (lo mismo hace el aterrizaje del análisis rehecho, que cuenta las voces dudosas con las letras corregidas) o la que quedó libre y se volvió a usar para otra persona («Otra persona» ofrece la primera letra libre), es decir, una letra cuyos renglones de hoy cambiaron todos después del análisis y la máquina les había puesto otra letra. Entonces se quitan esa «misma voz» y el papel y el apodo de esa letra. Corregir solo el texto no cambia la voz.
7. **Restaurar** regresa el texto y el hablante al original y vacía `original_*`, `edited_by` y `edited_at`.
8. **Bitácora** `audio.segment_edited` (`name`, `position`, `fields`) y `audio.segment_restored` (`name`, `position`). **Nunca** el texto, ni en la bitácora ni en los logs; los errores de la base tampoco llevan los parámetros (`hide_parameters`).
9. **Reportes.** Llevan el texto vigente; cada renglón corregido lleva la marca «corregido a mano» y el encabezado del audio dice cuántos se corrigieron y que el original se conserva en el sistema.

## Alternativas consideradas

- **Una tabla aparte con cada versión del renglón** (historial completo): guarda también las correcciones intermedias, pero el análisis, los reportes y la búsqueda tendrían que unir con ella para saber qué es lo vigente, y Benji solo pidió conservar lo de la máquina. Si un día se pide el historial completo, la bitácora ya dice quién corrigió qué renglón y cuándo.
- **Guardar lo corregido en columnas nuevas y dejar `text` con lo de la máquina:** el original quedaría a salvo sin más reglas, pero cada lector del texto (análisis, reportes, búsqueda, IA) tendría que escoger entre dos columnas; un olvido mostraría lo de la máquina como si fuera lo revisado.
- **Que el último en guardar gane** (sin choque): más simple, pero una corrección se perdería en silencio cuando dos analistas trabajan el mismo audio.
- **Cuidar la evidencia solo en la API:** la política de filas no puede decir qué columnas cambian, así que un error en una consulta futura podría pisar el original. El disparador lo impide en la base.

## Consecuencias

- **«Volver a transcribir» reemplaza los renglones y las correcciones se pierden**, con su original. El detalle del audio trae `editedSegments` y la pantalla lo avisa antes de confirmar.
- Corregir un renglón vuelve a gastar una llamada a la IA en el análisis rehecho (no cobra créditos al usuario).
- El trabajador y las migraciones siguen reemplazando renglones en modo sistema; el disparador solo les pone `changed_at`.
- El cuerpo de la corrección pasa por el `location /api/` de nginx, con su tope de 1 MB de fábrica: basta para cualquier renglón real (uno de 10 minutos de OpenAI ronda las 10,000 letras); uno de cientos de miles de letras no cabría.
