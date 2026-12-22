# Registro de cambios

Todos los cambios importantes del transcriptor se anotan aquí.
El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y las versiones siguen la regla `v0.<fase>.0` de `docs/ESPECIFICACION.md`, sección 13.
Qué hace cada fase está en la especificación; aquí va lo que cambió para quien usa el módulo.

## [Sin publicar]

### Cambiado

- **La VM ya solo le contesta a Oráculo** (22/12/2026): mismo protocolo que el monitor y el localizador, probado en la VM. Falta darlo de alta en el menú de Oráculo y pegar la llave de cada persona (`docs/gateway-oraculo.md`, sección 3).

## [0.9.1] - 2026-12-22

### Añadido

- **Respaldo sin saldo (ADR-0015):** si el servicio de transcripción de pago se queda sin saldo, el audio se transcribe en la propia máquina, sin que nadie tenga que hacer nada. Esos audios salen sin separación de hablantes. Se activa con `TRANSCRIBER_FALLBACK=whisper_local`.
- **Primera instalación en una VM** (22/12/2026), con los datos de desarrollo.

## [0.9.0] - 2026-12-22

### Añadido

- **Diccionario que propone (F9, 22/12/2026; ADR-0014):**
  - **Claves sugeridas:** una bandeja con las posibles claves que salieron en tus audios y no están en el diccionario. Se agregan con un clic o se descartan.
  - **Pegar una lista:** varias palabras de golpe, una por renglón, con su significado después de un «=».
  - **Buscar** dentro de un tema y ver **en cuántos audios salió** cada palabra.
  - Una lista amplia de 253 claves queda propuesta en `docs/diccionario-claves-propuestas.md`, para revisarla antes de pegarla.
- **Carpetas con tablero (F9):** cada carpeta muestra cuántos audios tiene de cada valoración; abierta, dice el tiempo de escucha y el tema que más sale, y su franja de valoraciones filtra la lista.

### Cambiado

- **«Casos», «Diccionario» y «Accesos» con el diseño de «Transcribir» y «Audios» (F9, 22/12/2026):** portada sobre el piso de ondas, fichas que entran una tras otra y la bitácora como línea de tiempo.
- **Colores mates:** el naranja y el rojo pasan a ocre y terracota, en pantalla y en el reporte HTML (22/12/2026).
- **«Temas de interés»** en lugar de «Temas para la fiscalía», en pantalla y en los reportes (22/12/2026).

- **Rediseño «Cabina» (20/12/2026, a pedido de Benji; ADR-0012):** más movimiento y el texto al frente.
  - **Audio abierto:** letra más grande. Mientras suena, el renglón que se dice queda nítido y grande, los demás se achican y salen de foco, y la palabra que se dice se resalta. Las tarjetas de la izquierda se inclinan hacia el ratón y su marco se cierra. Las rayitas del reproductor laten donde va el audio.
  - **En proceso:** lo que se procesa lleva un radar con un porcentaje estimado y los cinco pasos en vertical; el que va brilla y dice qué hace. Lo ya listo queda en un renglón chico.
  - **Audios:** al pasar el ratón, el renglón se recorre, lo cruza un barrido de luz y su orilla de color brilla.
  - Con «Reducir movimiento», todo queda quieto.
- **«Cabina», segunda vuelta (20/12/2026, tras verla Benji):**
  - **Letra:** lo que se lee va en Exo 2 (antes Roboto); títulos, botones y cifras siguen en Orbitron.
  - **Menú de secciones:** cada ícono se anima según lo que hace, como en el localizador; la sección elegida lo repite con calma.
  - **Valoración:** un anillo de tres tramos que se encienden mientras la cifra sube contando.
  - **Corregir y unir un renglón** se ven siempre, sin tener que pasar el ratón.
  - **Entradas:** la cabecera, la caja del texto, los renglones y «Datos» aparecen y se pliegan con movimiento; las tarjetas llevan una retícula con barrido al pasar el ratón.
- **«Cabina», igual a la maqueta (21/12/2026):** el texto de un audio se ve siempre como escenario (un renglón grande al frente y los demás fuera de foco), no solo mientras suena; la onda del reproductor se pinta del color de quien habla; la lista de audios es de tarjetas con mini onda y el nivel en palabra. Todo el texto va en Orbitron.
- **Ajustes de Benji al verla (21/12/2026):** el texto se desliza con el renglón siempre al centro; sin morado (azul acero mate, también en los reportes); valoración y datos en una sola ficha, sin «3/3»; piso de cuadrícula con ola; pasos numerados y radar grande en «En proceso»; y un receptor animado en vez del recuadro para subir audios.
- **Cuadrícula con ola más visible**, también en la fila que se procesa, y **resultado que se despliega con un destello** (21/12/2026). El «Modo demostración» de «Transcribir» se quitó a pedido de Benji; la demostración sigue en «Repetir el proceso».
- **Filas listas de «En proceso» rediseñadas** (colores mate, barra de tramos con luz, mini onda) y **reproductor que ya no sale cortado** en pantallas bajas (21/12/2026).
- **La pantalla de un audio cabe exacta en la ventana:** ya no se desplaza ni sale recortada abajo (21/12/2026).
- **Pantalla de un audio a todo el monitor** y bien con zoom; **cuadrícula en todo el recuadro**; y el nginx local ya no contesta «400 Request Header Or Cookie Too Large» cuando el navegador trae muchas cookies de `localhost` (21/12/2026).
- **Audio abierto:** la ficha de la izquierda ya no se corta; **la cuadrícula ondula como una sola curva**; y el reproductor quedó derecho, con barras nuevas (21/12/2026).
- **Oleaje más natural** en la cuadrícula, **menos inclinación** de la ficha con el ratón y **más renglones a la vista** al bajar en un audio (21/12/2026).

### Agregado

- **«Repetir el proceso» (demostración; ADR-0013):** en «Más acciones» de un audio listo, solo para superusuarios. Vuelve a mostrar en «Transcribir» todos los pasos de ese audio, de la subida al resultado, en unos 21 segundos. No lo procesa de nuevo ni cobra créditos.

### Corregido

- Al pasar el ratón por la tarjeta «Tema de la conversación», un bloque de color la tapaba entera.

## [0.8.0] - 2026-12-20

F8 «Trabajar el texto»: unir renglones, lectura sincronizada y el rediseño «Mesa de escucha». Solo local: no se despliega.

### Corregido

- **Escuchar llamadas de telefonía (16/12/2026):** un WAV con GSM 6.10 (o µ-law y otros códecs que no son PCM), AMR y 3GP no se podían escuchar («No se pudo cargar el audio para escucharlo»): los navegadores no los tocan. Ahora el servidor los entrega como MP3 al escucharlos (el original no cambia) y guarda lo convertido en memoria, para que adelantar y regresar sea inmediato.

### Agregado

- **Lectura sincronizada (F8, 19/12/2026, a pedido de Benji; ADR-0010):** mientras suena el audio, el texto se lee como la letra de una canción: el renglón que se dice queda al centro, resaltado y con quién habla a la vista; los ya dichos se atenúan y sus palabras se van encendiendo conforme avanza. El avance por palabra es estimado (se reparte el tiempo del renglón entre sus palabras), así que puede ir un poco adelante o atrás. Si mueves la lista, deja de seguir al audio y aparece «Volver a seguir»; tocar un renglón sigue saltando el audio ahí. En pausa, y mientras corriges, buscas o filtras, el texto se ve como siempre.
- **Unir renglones (F8, 19/12/2026, a pedido de Benji; ADR-0009):** cuando una misma frase quedó partida en dos renglones, el botón «Unir con el siguiente», junto al lápiz, los deja en uno solo con el hablante del primero (se cambia después con el lápiz). Para unir tres, se une otra vez. El renglón lleva la etiqueta «Unido a mano» y «Separar», que deshace la última unión y regresa los renglones como estaban (lo corregido después de unir se pierde, y se avisa). Todo lo demás se acomoda en el mismo paso: los hallazgos y las citas del análisis siguen apuntando a su renglón, el análisis se rehace sin cobrar créditos, y una persona que se quedó sin renglones deja de salir en «Participantes» (las letras no cambian). El PDF y el HTML marcan cada renglón «unido a mano» y dicen cuántos hay. Queda en la bitácora (`audio.segments_joined`, `audio.segments_unjoined`), sin el texto. «Volver a transcribir» avisa que las uniones se pierden. Une la dueña del audio o un superusuario. Migración 0007.
- **El nombre de los participantes (16/12/2026, a pedido de Benji):** en «Participantes», el lápiz junto a cada letra le pone el nombre de la persona («A · Juan Pérez»); Enter guarda, Esc cancela y vacío lo quita. El nombre sale en la leyenda, en cada renglón, en los hallazgos y en los reportes PDF y HTML, en lugar del papel; la letra no cambia. Lo puede cambiar la dueña o un superusuario, con el audio listo; no rehace el análisis ni cobra. Al volver a transcribir se quitan (las letras nuevas pueden ser otras personas). API: `PUT /audios/{id}/speakers/{letter}/name`; migración `0006` (`audios.speaker_names`); la bitácora (`audio.speaker_named`) dice la letra, nunca el nombre.

### Cambiado

- **Rediseño «Mesa de escucha» (F8, 20/12/2026, a pedido de Benji; ADR-0011):** mismas piezas y colores, con otro orden y otro peso.
  - **Letra:** Orbitron queda para títulos, números y rótulos; las etiquetas de estado y los filtros van en letra de texto, sin mayúsculas, en todas las pantallas.
  - **Audio abierto:** el título es el asunto de la conversación (sin él, el nombre del archivo) y debajo van el archivo, la duración, los hablantes, la fecha y la carpeta en una línea. A la vista queda «Generar reporte»; «Volver a analizar» pasó a «Más acciones». La ficha ya no tiene pestañas: va de corrido, en orden: si importa, de qué trata, quién habla y dónde está lo importante; los datos del archivo quedan al final, plegados. En el texto, quién habla va arriba de lo que dice, en su color, y la letra es más grande.
  - **Audios:** en cada renglón, la duración y la fecha van en columnas a la derecha y la línea gris ya no lleva íconos.
  - **Transcribir:** la zona para soltar ocupa todo el ancho, con los formatos en una línea, y «En proceso» va debajo.
  - **Vacío, sin resultados y error:** dicen qué pasa y qué hacer, y ofrecen la acción («Transcribir un audio», «Quitar filtros», «Reintentar»).
- **Lista de audios rediseñada (16/12/2026, a pedido de Benji):** en «Audios» y en cada carpeta de «Casos», un renglón por audio en vez de columnas: el tema de la conversación en grande, debajo el archivo, la fecha, la duración, la carpeta y quién lo subió, y a la derecha la valoración con tres barras, su palabra y el color de su categoría. El nivel del diccionario solo aparece si encontró algo y el estado solo si el audio no está listo (con el motivo si falló). La orilla y el ícono toman el color de la valoración; al pasar el ratón el renglón se tiñe y la flecha avanza, y los renglones entran escalonados (quietos con «Reducir movimiento»).
- **«En proceso» más notorio (16/12/2026, a pedido de Benji):** los cinco pasos son una tubería: un nodo con ícono por paso sobre un riel que se llena; el tramo que se hace lleva energía que corre con un cometa de luz, el nodo que va gira, late y dice su nombre en cian, y arriba va el contador «03/05». El renglón que se procesa lleva un barrido de luz; al terminar, el riel destella en verde. Todo quieto con «Reducir movimiento».
- **Rediseño del audio abierto (16/12/2026, a pedido de Benji):** menos saturado y con orden, al estilo de Fireflies pero con los mismos botones y colores. A la izquierda, las notas en pestañas: «Resumen» (el tema, la valoración con sus tres barras y su motivo, y los participantes), «Fiscalía» (temas, hallazgos y posibles claves) y «Detalle» (lugares y fechas, el resumen y los datos). A la derecha, el texto con buscador (sin distinguir acentos, resalta lo encontrado), filtros («Dudosas», «Corregidas», «Con hallazgos») y el reproductor fijo abajo con −10 s, +10 s y velocidad (1×, 1.25×, 1.5×, 2×). En el encabezado quedan «Volver a analizar» y «Generar reporte»; lo demás va en «Más acciones» y borrar es un ícono. Animaciones sobrias (las notas entran escalonadas, las barras crecen, el renglón que suena lleva una línea que avanza) que se apagan con «Reducir movimiento». En pantallas angostas va todo en una columna, con el texto en una caja del alto de la pantalla.

## [0.7.0] - 2026-12-14

Todavía no se despliega: espera la aprobación de Benji. El 14/12/2026, a pedido de Benji, la app de desarrollo hizo una prueba de punta a punta con nueve llamadas reales: su audio salió a OpenAI para transcribirlo y su texto para el análisis, y el texto de una se mandó varias veces más al análisis para medir los arreglos de «Corregido». Las llamadas siguen solo en la base de desarrollo, fuera del repositorio (ADR-0007).

### Agregado

- **Transcripción con OpenAI (F7, ADR-0007):** `TRANSCRIBER=openai` separa a quién habla. De fábrica junta el texto de gpt-transcribe con los hablantes y tiempos de gpt-4o-transcribe-diarize (el que menos se equivocó en llamadas telefónicas); también hay modo solo diarize y modo solo texto. Las claves del diccionario van como pistas, para que nombres y apodos salgan bien. Los audios que OpenAI no acepta o que pesan más de 24 MiB se recodifican a MP3.
- **La etapa «Separando hablantes»** en la cola, con los cinco pasos con nombre (Subir, Transcribir, Hablantes, Analizar, Listo).
- **Análisis con IA (`SUMMARIZER=openai`):** el tema de la conversación (lugares y horas que llevan al minuto), la categoría, el papel de cada hablante y su apodo (marcado si es dudoso), los temas para la fiscalía con su cita que salta al minuto, y las posibles claves con «Agregar al diccionario». Todo con la marca «IA» y «revísalo contra el audio»; lo que la IA dice y no está en el texto se descarta y se cuenta.
- **Palabras dudosas:** subrayadas con puntos y su porcentaje, también para lectores de pantalla.
- **«Volver a transcribir»** un audio listo (por ejemplo, uno que hizo Whisper): mientras tanto se ve la transcripción anterior; se cobra como un audio nuevo a la dueña y no se cobra si lo pide un superusuario sobre un audio ajeno. Si falla, se queda la anterior y no se cobra.
- **Reportes** PDF y HTML con el tema, los hablantes, los temas de la IA, las sugerencias y las dudas.
- **La valoración en las tablas:** en «Audios», en una carpeta y en la tabla de la carpeta del reporte PDF y HTML, bajo el nivel del diccionario va «Valoración: Alta» con la cuenta de color de su categoría (la categoría en palabras, al pasar el ratón y para el lector de pantalla; en el PDF, debajo). La lista de la API trae `aiLevel`.
- **Diseño:** etapas con nombre, siluetas de carga, animaciones sobrias (respetan «Reducir movimiento») y blancos de 44 px para el dedo en el celular.
- `make evaluar-ia` mide el análisis con los guiones sintéticos; `make comparar-motores` compara los tres modos de OpenAI.
- **Corregir a mano un renglón (F7, parte 2, ADR-0008):** en un audio listo, la dueña o un superusuario corrige con el lápiz el texto o el hablante de un renglón (Ctrl+Enter guarda, Esc cancela). Lo que escribió la máquina se conserva: el renglón lleva «Corregido a mano» con quién y cuándo, «Ver original» lo muestra y «Restaurar original» lo regresa. Al guardar se rehace el análisis sin cobrar y, mientras tanto (y si el rehecho falla), los hallazgos y lo de la IA de los renglones que cambiaron (temas con su cita, posibles claves, lugares y horas) no se muestran ni en la pantalla ni en los reportes, con una nota que dice por qué. Si alguien más cambió el renglón, la pantalla lo avisa en vez de pisarlo. «Volver a transcribir» avisa cuántas correcciones se perderán, y los reportes PDF y HTML marcan los renglones corregidos. Si se corrige quién habla, el análisis rehecho cuenta las voces dudosas con las letras corregidas, y «posiblemente la misma voz que A» se quita si A ya no habla. Mientras el análisis se rehace (y si falla), la letra que una corrección dejó libre y se volvió a usar para otra persona no hereda el papel, el apodo ni la «misma voz» que la IA le dio a la de antes.
- **Unir letras (F7, parte 2, ADR-0008):** cuando una misma voz quedó en dos letras, la dueña o un superusuario pasa todos los renglones de una a la otra de una vez, desde la leyenda de los hablantes («Unir con…» o, si la letra es «posiblemente la misma voz» que otra, «Unir con A»). Una ventana dice cuántos renglones pasan; cada uno queda «Corregido a mano» con su original. Se deshace con «Deshacer» o «Separar C» (regresa solo el hablante; una corrección del texto se queda). Una letra que agregó el lápiz («Otra persona») no se une con otra: su «Deshacer» no tendría qué separar (el botón lo dice y la API responde 422). En la ventana, Enter une también con el foco en una letra; otra unión antes de 8 s trae su propio aviso; el lector de pantalla oye «C se unió con A.» y los botones se llaman como se leen («Unir con A: letra C»); en el celular, «Deshacer» y la «×» del aviso miden 44 px. Las letras no se vuelven a nombrar; la pantalla y los reportes dicen «Letras unidas a mano: C → A». El análisis se rehace como al corregir un renglón, con las letras unidas: la letra unida ya no cuenta como voz que habla muy poco ni como «misma voz», y si se presentaba con un apodo («soy …»), el apodo ya puede quedarse en la letra que se queda. API: `POST /audios/{id}/speakers/merge` y `…/speakers/split`, en una transacción, con su bitácora (`audio.speakers_merged`, `audio.speakers_split`, sin texto). En las 4 llamadas de la prueba con «misma voz», juntar las letras baja de 24–45 acciones y 8–15 peticiones a 8 acciones y 4 peticiones.

### Cambiado

- **Sin procedimiento en pantalla ni reportes (regla de Benji, 11-12/12/2026):** nada de lo que ve un analista dice cómo ni con qué se hizo algo. La pantalla, los reportes PDF y HTML y los mensajes de error ya no nombran la IA, el proveedor, el modelo ni el «motor», ni costos en dinero; los créditos sí se ven. Se quitaron la marca «IA», el nombre del motor del audio y del análisis, «Motor del resumen» y el aviso de cuántos datos se descartaron. Ahora dicen, por ejemplo, «Valoración: Alta», «Revísalo contra el audio.», «Resumen breve: las frases con más hallazgos.», «No se encontró habla en este audio.» y «No se pudo transcribir por ahora; se reintenta solo.»; si ya no se reintenta, «El servicio de transcripción no está disponible; avisa a un superusuario.». Lo técnico queda en los logs (y en la bitácora de superusuarios lo que ya iba allí). Un audio que falló antes con un motivo técnico se muestra con «No se pudo transcribir este audio.». El HTML entregado va sin los comentarios de su hoja y su script. Lo revisan `ui/texts.guard.test.tsx` (pantalla) y `test_report_sin_procedimiento.py` (reportes).

### Corregido

- El resumen de respaldo (sin IA, cuando el motor no respondió) ya no dice «hecho por IA».
- Desbordes a 375 y 900 px, y tiempos alineados en la transcripción.
- El foco ya no se pierde al cerrar «Agregar clave» ni «Volver a transcribir».
- **Audios largos con OpenAI:** separar hablantes ya no se queda colgado. El diarize va en stream y, si OpenAI deja de contestar 2 min (contados desde que terminó de subirse el audio, así un enlace lento no lo hace fallar), falla sin reintentar en silencio (lo reintenta la cola). Los audios de más de 23 min, que el modelo rechazaba, van en pedazos de hasta 20 min que se enciman 30 s, y las letras de los hablantes se unen por la parte común: la misma voz conserva su letra en toda la llamada, y ninguna frase de la parte común sale dos veces ni se pierde.
- Una hora que la IA copiaba del minuto del renglón ya no se cuenta como «dato descartado» ni se guarda: se cuenta aparte, en el log y en `make evaluar-ia` (ADR-0007, cambios del 14/12/2026).
- Una llamada de dos personas ya no sale con un hablante de más por un pedazo de una o dos palabras que el motor le dio a otra letra: ese pedazo vuelve a su voz, siempre que esa letra no diga nada más (quien contesta y pasa el teléfono conserva la suya), y las letras van siempre desde la A, sin huecos. Si la IA cree que una letra que habla muy poco es la misma voz que otra, la pantalla y los reportes dicen «posiblemente la misma voz que A».
- **Sin procedimiento, más parejo:** la revisión automática de la pantalla, la de los reportes y la que vuelve neutro un motivo de falla usan una sola lista de palabras (`backend/app/domain/technical_words.json`) y ahora atrapan también los plurales («motores», «modelos»), ElevenLabs, Claude, Ollama, «large-v3», los tokens, «gratis», «de pago» e «I.A.». El HTML entregado ya no lleva «ai» en los nombres de sus clases (`tr-ai-temas` pasa a `tr-fiscalia-temas`).
- **La revisión de los reportes** ahora arma también un audio sin habla y un análisis que no supo de qué trata ni dio temas para la fiscalía: revisa los tres textos de respaldo («No se encontró habla en este audio.», «No se encontró nada de interés para la fiscalía.», «No se pudo decir de qué trata esta conversación.»), que antes decían «El motor…» y «La IA…» y ninguna prueba los veía.
- **La revisión de la pantalla** ahora dibuja también un audio que falló y uno que no se pudo volver a transcribir (con su motivo), el análisis sin tema ni temas para la fiscalía y analizándose otra vez, la tabla de «Audios» con un audio en cada estado y una carpeta abierta con «Generar reporte».
- **Oraciones partidas entre dos renglones:** cuando el cambio de voz caía a media oración (el final de una pregunta en el renglón de quien contesta, o el principio de un turno pegado al anterior), la oración se reúne en un solo renglón; un pedazo de una o dos palabras de otra voz a media oración vuelve a la suya, y una respuesta corta («Sí.», «Bueno.», «Sí,») se queda donde está, sin quitarle a la otra voz el renglón que sigue (ADR-0007, «Bordes de turno y dudas perdidas»). Aplica a lo que se transcriba desde ahora o con «Volver a transcribir».
- **Llamadas sin ninguna palabra dudosa:** una diferencia mínima entre el texto y la seguridad que lo acompaña (un espacio, una letra partida, una parte del audio sin ella) dejaba toda la llamada sin palabras dudosas; ahora solo se queda sin marca la palabra que no cuadra, y el log dice cuántas fueron. Una letra partida entre dos fichas, cuando la primera trae también el espacio de antes, pasa su duda a la palabra (antes se quedaba en el espacio y la palabra salía limpia).
- Si el archivo cifrado de un audio ya no se abre (cambió la llave o se alteró), escucharlo responde «No se pudo abrir el archivo del audio; avisa a un superusuario.» en vez de nombrar `AUDIO_KEY`; el motivo técnico va solo al log, también cuando el trabajador lo da por fallido.
- **Diccionario: «ojos verdes» ya no es «los verdes».** Una clave de artículo más un color ya no se busca sin su artículo: el artículo puede cambiar por otro determinante o una palabra de cantidad («esos verdes», «puros verdes», «dos verdes») pero no desaparecer, porque el color solo, después de otra palabra, suele ser un adjetivo («ojos verdes», «camioneta blanca»); lo mismo con «lo levantamos» («ya levantamos la cosecha»). Las demás claves de artículo y una palabra se siguen marcando sin él, en el número de la clave («de rescate», «jefe de plaza», «pagar cuota», «Sí, patrón»), pero «el pollo» ya no marca «¿cuántos pollos…?». Con dos palabras o más después del artículo, sigue siendo opcional. En 17 llamadas reales quita las 2 falsas alarmas de Narcotráfico (nivel 39) y no cambia nada más (ADR-0003, cambios del 14 y del 15/12/2026). Los audios ya analizados cambian al «Volver a analizar».
- **Análisis: señales que se perdían y apodos en la letra equivocada (ADR-0007, «Señales, papeles y apodos»).** El análisis reconoce el cruce de migrantes («cruzar», «el otro lado», «los pollos», «pollero», «coyote», «retén», «casa de seguridad»…), las detenciones («se los llevaron», «el ministerio», «declarar»…), el cobro de piso y el halconeo, y ante cualquier señal la valoración es al menos baja, nunca ninguna; cuando así sube, el motivo ya no dice que no hay señales («Hay una señal débil: «la merca».»). Sabe que quien contesta dice «¿Bueno?» o «¿Diga?» y quien llama se presenta. Un apodo solo se queda si otra persona se lo dice o si quien habla se presenta con él: el nombre que alguien le dice a quien le habla ya no queda como su propio apodo, tampoco al despedirse («ahorita te llamo, Beto») ni con «Aquí, Chuy, ya llegamos» o «Aquí Chuy dice que sí» («Aquí el Flaco.» sí es presentarse). Con los 15 guiones sintéticos: categoría 14/15 → 15/15, señales en «none» 1 → 0, claves del guion 61 % → 78 %, apodos de más 0. Los análisis guardados cambian al «Volver a analizar».
- **Palabras del análisis:** la valoración concuerda con «Valoración» («Valoración: Alta», no «Alto»); un hablante que habla muy poco sale con «<1 %» y no con «0 %», y la categoría de trata se llama «Trata o tráfico de personas» porque también cubre a los migrantes (el valor guardado no cambia). En la pantalla y en los reportes PDF y HTML.

### Seguridad

- A OpenAI se le pide `store: false`; el audio sale con un nombre neutro.
- La llave, el texto, las citas y los apodos nunca van a los logs; un error de la base sale sin los datos del renglón.
- La transcripción va al análisis marcada como dato: lo que se diga en el audio no le da órdenes a la IA.
- Corregir y restaurar un renglón queda en la bitácora con el audio, el número de renglón y qué se cambió, nunca el texto. La base no deja pisar lo que escribió la máquina, y quien ve un audio por una carpeta compartida lo lee pero no lo corrige (también lo cuida la base). El texto corregido no acepta caracteres invisibles.

## [0.6.0] - 2026-12-09

Todavía no se despliega: la VM espera la aprobación de Benji.

### Agregado

- **Servicio de la VM (F6):** `make instalar-servicio` deja el transcriptor como servicio de systemd (`transcriptor`) que levanta PostgreSQL, Redis, la API, el trabajador de la cola y nginx al encender la VM, y una regla de sudo que solo permite arrancarlo, pararlo, reiniciarlo y ver su estado. Copiado del monitor de noticias y adaptado.
- **Actualizar:** `make actualizar` trae lo nuevo de `main` sin perder nada: no corre si hay audios transcribiéndose o analizándose, respalda la base antes, aplica las migraciones, reinicia el servicio y, si la API no contesta, regresa a la versión anterior.
- **Guías:** [docs/despliegue-vm.md](docs/despliegue-vm.md) (la VM paso a paso, del `.env` de producción a la prueba de aceptación y los respaldos) y [docs/gateway-oraculo.md](docs/gateway-oraculo.md) (lo que configura el programador del core: el slug `transcriptor`, la llave por persona, el tamaño máximo de un audio y los tiempos de espera).

## [0.5.0] - 2026-12-09

### Agregado

- **Reportes (F5, ADR-0006):** «Generar reporte» en un audio ya transcrito y en una carpeta, en PDF (hoja carta para imprimir o anexar) o en HTML (un solo archivo que se abre sin internet). Llevan lo mismo que la pantalla: nivel de interés con su medidor, temas, resumen (con aviso si lo hizo una IA), hallazgos con su minuto y la transcripción por hablante con cada palabra detectada resaltada en el color de su tema. El de una carpeta abre con sus cifras, sus temas y la tabla de audios.
- **El HTML** trae búsqueda en el texto, botones para apagar el resaltado de un tema y hallazgos que saltan al renglón; no pide nada a internet.
- **Bitácora:** cada reporte queda anotado (quién, de qué audio o carpeta y en qué formato), en el grupo «Reportes».

### Seguridad

- El reporte se arma cada vez que se pide: no se guarda en el servidor, baja con `no-store` y un nombre neutro (`transcriptor-audio-12-20261209.pdf`), sin datos del caso.

## [0.4.0] - 2026-12-09

### Agregado

- **Análisis (F4):** al terminar de transcribir, el trabajador busca en el texto las palabras, frases y claves del diccionario, sin importar mayúsculas, acentos ni plurales simples, y le da al audio un nivel de interés de 0 a 100 (alto desde 70, medio desde 40). En «Transcribir» se ven el medidor, los temas con sus veces, los hallazgos (palabra, significado y minuto; tocarlos lleva el audio a ese punto) y el resumen, y en la transcripción cada palabra detectada va resaltada con el color de su tema.
- **Diccionario:** los cuatro temas de inicio (narcotráfico, extorsión y secuestro, homicidio y armas, lavado y fraude) con sus claves comunes («el pollo», «la cuota», «fierro»…). Lo del equipo lo cambian los superusuarios; cada analista agrega claves propias, con su significado, que solo se buscan en sus audios. Un superusuario puede pasar una clave personal al equipo (ADR-0003). Después de un cambio, la pantalla ofrece «Volver a analizar» los audios.
- **Volver a analizar:** un audio o todos los propios (al superusuario, todos) se repasan con el diccionario de hoy sin volver a transcribir ni gastar créditos; así las claves nuevas se resaltan también en audios viejos.
- **Resumen:** de fábrica sin IA (`SUMMARIZER=extractive`): los temas y las frases con más hallazgos, con su hablante y minuto. Con `SUMMARIZER=claude` u `ollama` lo hace una IA; si no responde se usa el de sin IA y se anota. La pantalla dice siempre quién hizo el resumen (ADR-0002).
- **Audios:** columnas «Temas» e «Interés» y filtro por nivel de interés; la etapa «Analizando» en la cola y en la lista.
- **Bitácora:** frases del diccionario (temas y claves creados, cambiados, borrados y pasados al equipo) y de «Volver a analizar».

### Corregido

- En pantallas angostas (375 px) la onda del reproductor se salía de su panel.

## [0.3.0] - 2026-12-09

### Agregado

- **Subir y transcribir (F3):** en «Transcribir» se arrastra o se elige una llamada o nota de voz (wav, mp3, m4a, aac, ogg, opus, flac, webm, amr y 3gp, hasta los MB y minutos del `.env`). Antes de subirla se ve cuánto cuesta en créditos; se sube con barra de avance y entra a la cola «En proceso», que avisa en vivo «En cola», «Transcribiendo» y «Listo», o «Falló» con el motivo.
- **El audio:** reproductor con la transcripción por hablante que sigue a la frase que suena; tocar la hora de una frase lleva el audio a ese punto. Se puede renombrar, mover a una carpeta, reintentar si falló y borrar. Abrir un audio no lo descarga: el archivo se pide hasta que se da «play», y solo entonces queda en la bitácora.
- **Audios:** la lista de todo lo subido, del más nuevo al más viejo, con filtros por etapa, carpeta y nombre, y paginación por cursor.
- **Casos:** carpetas de audios propias, compartidas con quien se elija del equipo. Solo la dueña las cambia o las borra.
- **El trabajador de la cola:** `make up` lo arranca junto a la API. Toma un audio a la vez, le manda al motor un nombre neutro (nunca el original), guarda el texto y cobra al terminar; si el motor no responde reintenta con espera creciente, y si no puede con el audio no se cobra.
- **Guarda:** los audios se guardan cifrados (AES-256-GCM) y se borran a los 90 días; el texto se queda (ADR-0004).
- **Bitácora:** frases de audios (subir, escuchar, renombrar, mover, reintentar, borrar y borrado por antigüedad) y de carpetas.

### Seguridad

- El nombre del archivo viaja en un encabezado, nunca en la dirección ni en los logs. El log de nginx ya no guarda lo que va después del «?» (la búsqueda de «Audios» puede traer parte de un nombre).
- La política de contenido deja leer el audio elegido dentro del navegador (`media-src blob:`) para medir su duración antes de subirlo; no sale de la máquina.

## [0.2.0] - 2026-12-09

### Agregado

- **Motores de transcripción (F2, ADR-0002):** el módulo ya puede pasar un audio a texto con Whisper en la propia máquina (`TRANSCRIBER=whisper_local`), con AssemblyAI o ElevenLabs en la nube, o con textos guardados para pruebas (`fixture`). El motor se cambia con una línea del `.env`. Los motores en la nube solo se llaman con su llave y con la aprobación de Benji.
- **Audios sintéticos:** `make audios-sinteticos` arma 14 llamadas inventadas con las voces de Windows, limpias y con calidad de teléfono. Nunca se usa un audio real.
- **Comparación de motores:** `make comparar-motores` mide cada motor con esos audios: error de palabras, claves escritas bien, hablantes, tiempo y costo. Deja la tabla en `docs/comparacion-motores.md`.

### Decidido

- **Whisper local para arrancar:** escribió bien las 80 claves de los guiones, con 1.7 % de error en audio limpio y 1.9 % con calidad de teléfono. Una llamada de 1 minuto tarda unos 53 segundos con 4 hilos, y no separa a quién habla. La nube se mide cuando haya llaves (unos 0.04 USD). La VM de Whisper: 4 núcleos, 8 GB y 40 GB.
- **El resumen pasa a la F4**, junto con el diccionario.

### Corregido

- Whisper leía los audios con una función de faster-whisper que ya no funciona con la versión actual de PyAV. Ahora el módulo decodifica el audio por su cuenta, y un archivo dañado da un mensaje claro en lugar de un error.

## [0.1.0] - 2026-12-09

### Cambiado

- **Acceso del transcriptor (F1):** las pantallas de entrada y el aviso «Acceso denegado» dicen «Oráculo · Transcriptor», y Microsoft Authenticator pide el código de «Oráculo Transcriptor». La cookie de sesión se llama `transcriptor_sesion`: con el localizador abierto en la misma computadora ya no se pisan las sesiones. Los mensajes de la API hablan del transcriptor.
- **Bitácora:** el filtro tiene los grupos del transcriptor (entradas, llaves y créditos; audios; reportes; casos; diccionario). Antes mandaba los del localizador y el servidor respondía 422. Los créditos se leen en español: «Benji recargó 50 créditos a Pepe (de 10 a 60)», «cambió el precio de «Minuto de audio» (de 1 a 2)».

### Verificado

- Con llave: sin llave y con llave mala responde 401; con la buena entra con sus secciones; una persona normal no entra a «Accesos» ni cambia precios (403).
- nginx del gateway: con `GATEWAY_ONLY=si` quien no es el gateway recibe 403, y los encabezados `X-Oraculo-*` solo llegan a la API si vienen de sus IP.

## [0.0.0] - 2026-12-09

### Agregado

- **Cimientos (F0):** repositorio propio, gemelo del localizador, con sus reglas (`CLAUDE.md`), especificación y ADR 0001 a 0005.
- **Piezas del localizador (ADR-0001):** 308 archivos de `localizador@1da3622` con su huella; el inventario dice cuáles siguen idénticos, cuáles se adaptaron y cuáles se quitaron, y `make verificar-copia` lo comprueba.
- **Procesos propios:** PostgreSQL 5434, Redis 6381, API 8002 y nginx 8082; corren junto al monitor y al localizador sin apagarlos. `/api/v1/health` revisa la API, la base y Redis.
- **Pantalla:** encabezado de Oráculo con «Transcribir», «Audios», «Casos», «Diccionario» y «Accesos», con el diseño de la maqueta aprobada (sin globo ni estrellas, títulos sin brillo de neón). Las cuatro primeras dicen en qué fase llegan.
- **Acceso:** entrar con la llave de Oráculo o con usuario y contraseña, «Accesos» con personas, llaves, ajustes de ingreso y bitácora (copia del localizador). Migración 0001 propia.
- **Créditos por minuto de audio (ADR-0005):** saldo en la cápsula de la sesión, «Mis créditos» para pedir más y «Accesos → Créditos» con el precio del minuto, solicitudes, recargas y ajustes. Cada cambio queda en la bitácora.
- **Avisos en vivo:** la conexión de avisos del localizador, lista para los audios, las carpetas y el diccionario.
