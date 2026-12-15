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

## Unir letras (14/12/2026)

- **Estado:** propuesto; espera el visto bueno de Benji.

### Contexto

La máquina a veces parte una misma voz en dos letras. En la prueba con llamadas reales del 14/12/2026, 4 de las 17 tienen una letra que el análisis cree que es «posiblemente la misma voz» que otra (ADR-0007). Juntarlas con el lápiz es un renglón a la vez: 3 acciones por renglón (lápiz, letra, «Guardar») y una petición `PATCH` cada una. En esas 4 llamadas son de 8 renglones (moviendo siempre la letra con menos) a 15 (siguiendo la «misma voz» que dio el análisis): de 24 a 45 acciones y de 8 a 15 peticiones.

### Decisión

1. **`POST audios/{id}/speakers/merge` `{from, into}`** pasa todos los renglones de `from` a `into` en **una transacción**, como correcciones a mano: cada renglón guarda su original la primera vez (si ya estaba corregido, no se toca), lleva quién y cuándo, y el texto y las palabras dudosas se quedan. Mismos permisos y estados que corregir un renglón (dueña o superusuario; 403, 404, 409 `audio_busy`); 422 `invalid_speaker` si alguna letra no tiene renglones hoy o si `from` la agregó el lápiz y no la máquina (15/12/2026: su «Deshacer» sería «Separar» esa letra, que no tiene renglones de la máquina que regresar, y fallaba con 422), y `same_speaker` si son la misma. Pide rehacer el análisis igual que una corrección. Responde `{lines, positions, detail}`, con el audio como lo da `GET`: la pantalla lo pone tal cual.
2. **Todo o nada, con choque optimista.** El caso de uso lee qué renglones tiene `from`; la escritura bloquea el audio (como el `PATCH`) y cambia exactamente esos. Si otro movió un renglón de esa letra a la vez, o le queda alguno, nada cambia y responde 409 `speakers_changed`; la pantalla vuelve a pedir el audio.
3. **Deshacer es por letra: `POST audios/{id}/speakers/split` `{letter}`.** Regresa a esa letra de la máquina todos los renglones que la máquina le dio y hoy hablan con otra, también los que alguien movió uno a uno con el lápiz. **Solo el hablante**: una corrección del texto se queda. Un renglón que así vuelve a quedar exactamente como lo dejó la máquina (texto y hablante) pierde su marca de corrección, igual que al restaurarlo; por eso unir y separar regresa el audio a como estaba. Si no hay nada que regresar responde `lines: 0` y no escribe nada (ni bitácora). Es lo más simple que sirve: no hay que guardar qué movió cada unión, porque la letra de la máquina ya está en `original_speaker`.
4. **Sin migración.** Qué letra quedó unida se deduce de los renglones: una letra de la máquina sin renglones hoy, con las letras a las que pasaron los suyos. Con un renglón que todavía le quede, no se dice unida (ese cambio se ve renglón por renglón).
5. **Las letras no se vuelven a nombrar.** «Hablantes: A, B, D» está bien: renombrar movería letras que la persona no tocó y las citas del análisis. «Otra persona» sigue ofreciendo la primera letra libre, así que una letra unida puede regresar con el lápiz.
6. **Bitácora** `audio.speakers_merged` (`name`, `from`, `into`, `lines`) y `audio.speakers_split` (`name`, `letter`, `lines`), sin texto.
7. **Pantalla.** En la leyenda de los hablantes, para quien puede corregir: «Unir con…» en cada letra (una ventana pregunta con cuál, con la «misma voz» ya elegida) y, si la «misma voz» todavía habla, el directo «Unir con A». En una letra que agregó el lápiz («Otra persona»), esos botones van apagados con «Esta letra se agregó a mano: pasa sus renglones con el lápiz.»; otra letra sí se puede unir con ella. La ventana dice «Los N renglones de C pasarán a A. Cada renglón conserva su original y se puede restaurar.». Al unir, un aviso con «Deshacer»; después, la nota «Letras unidas a mano: C → A» con «Separar C». El análisis dice «Actualizando el análisis…» como al corregir un renglón.
8. **Reportes.** Los renglones unidos ya salen como «corregido a mano»; el encabezado del audio suma «Letras unidas a mano: C → A.», sin decir cómo se separaron las voces.

Con «Unir letras», cada unión son 2 acciones (el botón y «Unir»; 3 si hay que elegir la letra) y **una** petición, sin importar cuántos renglones mueva: en esas 4 llamadas, 8 acciones y 4 peticiones en lugar de 24 a 45 acciones y 8 a 15 peticiones.

### Alternativas consideradas

- **Volver a nombrar las letras** («A, B, C» en lugar de «A, B, D»): se ve más ordenado, pero cambia la letra de renglones que nadie tocó, desacomoda las citas del análisis y lo que ya se anotó en otro lado («lo dijo D»).
- **Guardar cada unión** (una tabla con qué renglones movió) para deshacerla exacta: más estado y más reglas en la base para lo mismo que ya dice `original_speaker`. Con «separar por letra», si después se movió un renglón con el lápiz, también regresa; es lo que se espera de «Separar C».
- **Unir y deshacer desde la pantalla con un `PATCH` por renglón:** las mismas reglas en la base, pero sin transacción: una unión podía quedar a medias si algo fallaba, y la bitácora diría N correcciones sueltas en lugar de una unión.

### Consecuencias

- Unir no cuesta créditos; rehacer el análisis vuelve a gastar una llamada a la IA, como al corregir un renglón.
- «Volver a transcribir» también se lleva las uniones (son correcciones).
- Una letra a la que todavía le queda un renglón no sale en la nota «Letras unidas a mano»: sus renglones movidos se ven como corregidos uno por uno.
- **Con la calidad del texto y del análisis (ADR-0007, unidas el 15/12/2026):** los bordes de turno se arreglan al transcribir, antes de guardar; «Unir letras» trabaja después sobre esos renglones, y «Separar» los regresa a la letra que la máquina les dio ya con los bordes arreglados. El análisis rehecho tras unir ve las letras unidas: la letra unida deja de ser «voz dudosa», el `same_as` que la señala se quita y, para el apodo con evidencia directa, la presentación de la letra unida («soy …») cuenta como de la letra que se queda; antes de unir no cuenta, porque «posiblemente la misma voz» todavía no lo confirma una persona. En los 17 análisis de llamadas reales guardados (medido en local el 15/12/2026, solo `GET`), en las 4 llamadas con `same_as` la letra dudosa desaparece al unir y los apodos que se quedan son los mismos, 7 de 10, antes y después de unir. Lo fija `test_unir_letras_y_volver_a_analizar_usa_las_letras_unidas`.
