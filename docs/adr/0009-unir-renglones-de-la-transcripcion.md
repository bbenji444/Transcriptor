# ADR-0009: Unir renglones de la transcripción

- **Estado:** aceptado por Benji en el chat (19/12/2026: «Usa tus recomendaciones» y «Sí, apruebo» al plan).
- **Fase:** F8.

## Contexto

La máquina a veces parte una misma frase en dos renglones, y a veces le da cada mitad a una letra distinta («Te veo en» / «la bodega.»). Con la corrección a mano (ADR-0008) se puede cambiar el texto y el hablante de un renglón, pero no juntar dos: el equipo tendría que copiar el texto de uno en el otro y dejar el segundo vacío, que no se permite.

Benji pidió poder **unir dos o más renglones seguidos**, que el cambio llegue a todo lo que se calcula del texto (hablantes y sus conteos, hallazgos, citas del análisis, resumen, reportes PDF y HTML), que no queden personas fantasma, y que se pueda deshacer y quede en la bitácora.

Lo que complica: todo apunta a un renglón por su **posición** (desde 0). Los hallazgos (`findings.segment`) y las citas del análisis (`analyses.insight`) guardan ese número, y dentro del renglón la letra donde empieza y termina cada palabra. La transcripción es evidencia: lo que escribió la máquina no se puede perder.

## Decisión

1. **La unión es física.** `POST audios/{id}/segments/{position}/join` deja **un solo renglón** donde había dos: el primero se queda con el texto de los dos (separados por un espacio), va del inicio del primero al final del segundo, y el segundo se borra. Los de abajo se recorren un lugar. Un renglón unido es un renglón como cualquier otro: el análisis, la búsqueda, el reproductor y los reportes no cambian su forma de leer.
2. **El hablante es el del primero** (decisión de Benji). Si no era ese, se cambia después con el lápiz.
3. **Unir tres o más es unir varias veces**: el renglón unido se une con el que le sigue.
4. **Lo de antes se conserva en el mismo renglón.** La migración 0007 agrega `transcript_segments.joined_parts` (JSONB, una lista; vacía en un renglón sin unir). Cada unión agrega `{head, absorbed}` con el estado **completo** de los dos renglones como estaban: hablante, tiempos, texto, palabras dudosas, su corrección a mano con su original, y las uniones que el absorbido ya traía.
5. **«Separar» deshace la última unión**: `POST …/segments/{position}/unjoin` regresa los dos renglones tal como se guardaron y recorre los de abajo. Es una pila: con tres renglones unidos, separar dos veces los regresa todos. **Lo que se corrigió en el renglón después de unirlo se pierde al separar**; la pantalla lo avisa antes.
6. **La corrección a mano del renglón unido** se arma con las de sus partes: el original es el original de las dos (con la letra de la máquina del primero), y quien corrigió es el de la última corrección. Si el resultado es igual a ese original, el renglón no queda como «corregido a mano»: queda solo como «unido a mano».
7. **Todo en una transacción**, o nada:
   - el renglón unido y el borrado;
   - las posiciones de abajo (en dos pasos, pasando por números negativos, porque la posición es única por audio);
   - los hallazgos: los del absorbido pasan al unido con sus letras recorridas, los de abajo cambian de renglón;
   - las citas del análisis (`insight`): se reacomodan igual;
   - el audio queda pedido para **rehacer el análisis** (el mecanismo de la F4, sin cobrar créditos) y los renglones tocados llevan `changed_at`, así que sus hallazgos viejos no se resaltan mientras tanto (ADR-0008, punto 6);
   - la bitácora.
8. **Quién.** La dueña del audio o un superusuario, con el audio listo y sin «Volver a transcribir» pendiente: lo mismo que corregir. La transacción **empieza como la persona**: el bloqueo del audio pasa por la seguridad de filas, y a quien solo lo ve por una carpeta compartida no le toca ninguna fila. Solo después se eleva al modo sistema (`set_config('app.role', 'system', true)`, que vale para esa transacción) para borrar, insertar y recorrer posiciones, que el disparador de evidencia no le permite a una persona.
9. **La base cuida las uniones.** El disparador `transcript_segments_evidence` rechaza, fuera del modo sistema, cualquier cambio a `joined_parts`; un CHECK exige que sea una lista.
10. **Choque optimista.** La pantalla manda lo que decían los dos renglones (`baseText`, `nextBaseText`; al separar, `baseText`). Si alguno ya dice otra cosa, 409 `segments_changed` y no cambia nada. El último renglón no tiene con cuál unirse (422 `no_next_segment`); un renglón sin unir no se separa (422 `segment_not_joined`).
11. **Sin personas fantasma, sin renumerar.** Los hablantes del audio se cuentan de los renglones que hay: si el absorbido era el único de su letra, esa letra deja de aparecer. Las letras **no se vuelven a nombrar** (igual que en «Unir letras», ADR-0008): «A, B, D» está bien.
12. **Bitácora** `audio.segments_joined` y `audio.segments_unjoined` (`name`, `position`). **Nunca** el texto.
13. **Pantalla.** Para quien puede corregir, cada renglón menos el último lleva «Unir con el siguiente» junto al lápiz. El renglón unido lleva la etiqueta «Unido a mano» (la ve todo el que ve el audio) y «Separar», que pregunta antes. «Volver a transcribir» avisa cuántos renglones unidos se perderán.
14. **Reportes.** El PDF y el HTML llevan el texto vigente; cada renglón unido lleva la marca «unido a mano» y el encabezado dice cuántos hay y que los renglones originales se conservan en el sistema.

## Alternativas consideradas

- **Unión «suave»: dejar los dos renglones y marcar el segundo como continuación del primero.** No mueve posiciones, pero cada lector del texto (análisis, hallazgos, búsqueda, reproductor, reportes, conteo de hablantes) tendría que saber juntar renglones; un olvido en cualquiera mostraría la frase partida o a la persona fantasma. Es justo lo que Benji pidió evitar.
- **Una tabla aparte con lo de antes de unir.** Más ordenada para consultar, pero necesita su propia seguridad de filas y su limpieza al volver a transcribir; en el mismo renglón, lo guardado vive y muere con él.
- **Renumerar las letras al quedar una vacía.** Movería letras que la persona no tocó, sus nombres y las citas del análisis.
- **Separar en cualquier punto del texto** (no solo deshacer): habría que inventar tiempos para cada mitad. Solo se regresa a lo que hubo.

## Consecuencias

- **Separar pierde lo corregido después de unir.** Se avisa en la pantalla; lo corregido antes de unir sí regresa.
- **«Volver a transcribir» reemplaza los renglones y las uniones se pierden**, como las correcciones. El detalle del audio trae `joinedSegments` y la pantalla lo avisa.
- Unir o separar vuelve a pedir el análisis (no cobra créditos al usuario).
- El análisis guardado se reacomoda para que nada apunte a un renglón equivocado, pero su resumen y sus temas son del texto de antes hasta que se rehace.
- Bajar la migración 0007 quita `joined_parts`: los renglones unidos se quedan unidos y ya no se pueden separar.
- El tope de letras de un renglón (ADR-0008) no se aplica al unir: el texto unido es la suma de dos que ya estaban guardados.
