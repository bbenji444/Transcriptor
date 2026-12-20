# ADR-0011: Rediseño «Mesa de escucha»

- **Estado:** aceptado por Benji en el chat (20/12/2026: «Sí, apruebo» a la maqueta `docs/maqueta/rediseno-f8.html` y «Sí, apruebo» al plan por pantallas).
- **Fase:** F8.

## Contexto

Benji pidió un rediseño total de las pantallas, conservando la paleta y las piezas de hoy, cuidando la letra, la jerarquía, los estados de vacío, carga y error, y con animaciones discretas. Pidió ver antes cómo lo resuelven otros programas y una maqueta.

Lo que se encontró en las pantallas de antes:

- Casi todo iba en Orbitron y en mayúsculas (nombres de hablante, filtros, etiquetas), así que todo pesaba igual y cansaba al leer.
- En el audio abierto, el título era el nombre del archivo, no de qué trata; la ficha estaba repartida en tres pestañas y había que saber en cuál buscar; el texto, que es lo que más se lee, iba en letra de 15 px con el hablante en una columna aparte.
- Vacío, sin resultados y error eran una frase suelta.

De los programas revisados (Fireflies, Otter, Descript, Trint y Phonexia, este último forense) se tomó: el texto a la derecha y las notas a la izquierda, el nombre de quien habla sobre lo que dice, corregir como una acción sobre el texto y el reporte como salida principal. No se tomaron fondos blancos, chats con asistente, tarjetas redondeadas ni colores fuera de la paleta.

## Decisión

1. **Orbitron queda para títulos, números y rótulos chicos.** Las etiquetas de estado (`.hud-chip`) y los filtros (`.hud-seg`) pasan a Roboto, sin mayúsculas forzadas, en todas las pantallas. Los botones y las pestañas siguen en Orbitron porque son las piezas del localizador.
2. **Una escala de letra y tres superficies**, como variables de la hoja: rótulo 11 px, dato 13 px, texto 15 px, lo dicho 17 px y título 22 px; fondo, panel y dock.
3. **Audio abierto.** El título es el asunto de la conversación (sin él, el nombre del archivo) y debajo van sus datos en una línea. A la vista queda una sola acción, «Generar reporte»; «Volver a analizar» pasa a «Más acciones». La ficha deja las pestañas y va de corrido, un panel por pregunta: si importa (la valoración y el nivel), de qué trata, quién habla y dónde está lo importante (temas, hallazgos, posibles claves, lugares y fechas); el resumen largo y los datos del archivo van al final, estos últimos plegados. En el texto, quién habla va arriba de lo que dice, en su color y sin mayúsculas, con sus etiquetas («Corregido a mano», «Unido a mano») al lado.
4. **Lista de audios.** Sin el mosaico del ícono (la orilla de color ya dice el interés); la línea gris va sin íconos y la duración y la fecha pasan a dos columnas parejas a la derecha.
5. **Transcribir.** La zona para soltar va a todo lo ancho, con los formatos en una línea («MP3, WAV, OPUS, M4A, AMR y otros 6 formatos»), y la cola «En proceso» debajo.
6. **Estados con una pieza propia** (`components/StateNotice.tsx`): un ícono, qué pasa, qué hacer y la acción si la hay. El rojo queda solo para lo que falló.
7. **Las reglas nuevas van al final de `styles/transcriptor.css`**, sin tocar las hojas copiadas del localizador (`hud.css`, `mando.css`), para que `make verificar-copia` siga pasando.

## Alternativas consideradas

- **Conservar las pestañas de la ficha.** Menos altura, pero obliga a saber en cuál está cada cosa y esconde los hallazgos, que son lo que más se busca. Descartada: la ficha se desplaza entera.
- **Dejar «Volver a analizar» a la vista.** Es una acción de vez en cuando; a la vista competía con «Generar reporte». Si resulta que se usa mucho, regresa con un cambio de una línea.
- **Bajar también los botones a Roboto.** Sería cambiar la pieza copiada del localizador y separarse de él. Descartada.
- **Cambiar `hud.css` directamente.** Rompería la copia idéntica (ADR-0001). Descartada.
- **Una hoja de estilos nueva desde cero.** `transcriptor.css` tiene pruebas que revisan reglas suyas (`styles/*.test.ts`) y muchos ajustes para el celular; rehacerla era riesgo sin ganancia para quien usa el módulo. Se quitaron solo las reglas que quedaron sin uso.

## Consecuencias

- Solo cambia la pantalla: sin migración, sin cambios en la API ni en los reportes PDF y HTML.
- El asunto ya no se repite en la ficha: es el título. Mientras un audio no tiene análisis (o si el análisis no dio asunto), el título es el nombre del archivo.
- Los datos del archivo quedan a un clic (plegados). Quien los consultaba seguido tiene que abrirlos.
- Las etiquetas y los filtros cambian de letra también en Casos, Diccionario y Accesos; su armado no cambia.
- Se borran `NotesTabs.tsx` y `ui/notesTabs.ts`, ya sin uso.
- La hoja sigue creciendo por capas (lo nuevo le gana a lo de antes por ir al final). Una limpieza a fondo queda pendiente.
