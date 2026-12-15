# ADR-0003: Diccionario de temas y claves

- **Estado:** aceptado en ausencia de Benji (09/12/2026); se puede cambiar cuando lo revise.
- **Fase:** F4.

## Contexto

Benji (09/12/2026) eligió los cuatro temas de inicio (narcotráfico, extorsión y secuestro, homicidio y armas, lavado y fraude) y pidió «una opción para yo poder agregar palabras clave, ya que luego los criminales hablan en clave». Quedó abierta la pregunta 7 del plan: ¿lo editan solo los superusuarios o cada analista puede tener claves propias?

## Decisión

Dos niveles en las mismas tablas (`topics`, `keywords`), con una columna `owner_id`:

1. **Compartido** (`owner_id` vacío): los temas de inicio y lo que agreguen los superusuarios. Lo ven y lo usan todos; solo los superusuarios lo cambian.
2. **Personal** (`owner_id` = la persona): cada analista agrega sus palabras y claves, también dentro de un tema compartido. Solo esa persona las ve y solo se buscan en sus audios. Un superusuario puede pasarlas a compartidas.

Cada entrada es una **palabra o frase** con, opcionalmente, su **significado** («el pollo» = cocaína). La búsqueda no distingue mayúsculas ni acentos y acepta plurales simples. Al cambiar el diccionario, «Volver a analizar» repasa los audios ya transcritos sin volver a transcribirlos (no gasta créditos). Cada cambio queda en la bitácora.

## Alternativas consideradas

- **Solo superusuarios:** más orden, pero el analista que descubre una clave nueva depende de otro para usarla.
- **Todo compartido y editable por todos:** rápido, pero una clave mal puesta ensucia el análisis de todo el equipo.

## Consecuencias

- RLS en `topics` y `keywords`: lo compartido y lo propio.
- El análisis de un audio usa lo compartido más lo del dueño del audio.

## Cómo quedó (F4, 09/12/2026)

### Búsqueda (`app/domain/analysis.py`)

- Cada segmento se parte en palabras sin mayúsculas, acentos ni puntuación (la «ñ» se respeta), recordando en qué letras del texto original cae cada una, para resaltarla.
- **Plurales simples:** «-es» tras consonante («cargadores» → «cargador») y «-s» tras vocal («kilos» → «kilo»), solo en palabras de 5 letras o más, para no confundir «es», «mes» o «tres».
- **Artículo de entrada flexible** (regla corregida el 14/12/2026 y el 15/12/2026, abajo): si después del artículo quedan dos palabras o más, el artículo es opcional («el cuerno de chivo» marca «cuerno de chivo»); si queda una sola, el artículo puede cambiar por otro determinante o una palabra de cantidad («del pollo», «ese pollo», «puros verdes») y, si esa palabra no es un color ni el verbo de «lo …», también puede faltar cuando se dice en el número de la clave («pagar cuota», «Sí, patrón»).
- **Sin encimar:** si dos claves caen en las mismas palabras gana la más larga («diez kilos» antes que «kilos»).
- Una palabra no marca pedazos de otra («pollito» no es «pollo»).

### Nivel de interés

- Por tema: `100 × (1 − e^(−p/2))`, con `p` = claves distintas + 0.5 × repeticiones. Una clave da 39, dos 63, tres 78 y cuatro 86: nunca llega a 100 con una sola.
- Total: el del tema más alto más 5 por cada tema extra, con tope de 100.
- Etiqueta: 0 ninguno, 1 a 39 bajo, 40 a 69 medio, 70 o más alto.
- Son una decisión, no una medición: se ajustan cuando Benji los vea con audios de verdad (constantes al inicio de `analysis.py`).

### Temas y claves de inicio (migración 0003)

Narcotráfico (violeta), Extorsión y secuestro (ámbar), Homicidio y armas (rojo) y Lavado y fraude (verde), con 8 a 12 claves comunes cada uno («el pollo», «la cuota», «fierro», «prestanombres»…). Quien las agregó dice «Sistema». Con ellas, cada guion sintético marca su tema como el más alto y la llamada sin tema no marca nada (`tests/integration/test_dictionary_repository.py`).

### Seguridad por filas

- Leer: lo del equipo, lo propio y, al superusuario o al sistema, todo.
- Escribir lo del equipo: superusuario o sistema; lo personal: su dueño. Un tema personal solo lleva palabras de su dueño (`WITH CHECK`).
- Pasar al equipo: el superusuario toma la fila personal y la deja sin dueño.
- No se repite un nombre de tema ni una palabra en el mismo nivel (índices únicos con `coalesce(owner_id, 0)`).
- El análisis y los hallazgos se leen si se lee su audio y solo el sistema los escribe.

### Volver a analizar

- `POST /audios/{id}/analyze` (su dueña o un superusuario) y `POST /audios/analyze` (los propios; al superusuario, todos) anotan `audios.analysis_requested_at`.
- El trabajador atiende esas peticiones cuando no hay audios por transcribir: repasa el texto guardado, sin transcribir ni cobrar.
- Si el trabajador se cae mientras analiza un audio recién transcrito, al arrancar ese audio queda listo y pedido para analizar (no se transcribe ni se cobra otra vez). Si se cae a medio «Volver a analizar», la petición se pierde y se pide de nuevo.
- Si el análisis falla (la base no respondió), el audio queda listo sin análisis y se puede volver a pedir.
- Un análisis guardado copia el nombre y el color de cada tema: si después se borra o cambia el tema, se sigue leyendo igual hasta que se vuelva a analizar.

### Cambio del 14/12/2026: el artículo ya no desaparece ante una sola palabra

- **Qué pasó:** con 17 llamadas reales de la app de desarrollo, la clave «los verdes» (militares) marcó «ojos verdes» en 2 y les dio Narcotráfico con nivel 39. Quitar el artículo dejaba «verdes» solo, y una palabra suelta después de otra suele ser un adjetivo de lo que va antes («ojos verdes», «camioneta blanca»). Lo mismo pasaba con «la blanca» y con «lo levantamos» («ya levantamos la cosecha»).
- **Decisión (regla general, `_patterns` y `_DETERMINERS` en `app/domain/analysis.py`):** una clave que empieza con artículo («el», «la», «los», «las», «lo», «un», «una», «unos», «unas») se busca tal cual y, además:
  - si después del artículo quedan **dos palabras o más**, también sin él («el cuerno de chivo» → «cuerno de chivo»);
  - si queda **una sola**, esa palabra cuenta solo si va **justo después de un determinante**: el artículo pegado a la preposición («del», «al»), otro artículo («las verdes»), un demostrativo («ese», «esos», «aquel»…), un posesivo («su», «sus», «nuestro»…) u «otro». «El pollo» marca «lo del pollo» y «ese pollo»; «los verdes» marca «esos verdes» pero no «ojos verdes». Al inicio del renglón tampoco cuenta: el motor parte frases entre renglones y lo de antes puede estar en el renglón anterior.
  - Las claves de una sola palabra («fierro», «cristal») y los acentos no cambian: los determinantes se comparan sin acentos, como todo lo demás.
- **Medido** con las 17 llamadas reales (solo en la máquina, sin salir a ningún servicio): los dos hallazgos falsos de «los verdes» desaparecen (llamadas con hallazgos: 2 → 0; ninguna tenía otro). Los guiones sintéticos 01 a 07, los que había entonces, siguen marcando lo mismo.
- **Consecuencia:** la palabra sola ya no marca la clave en ningún otro lugar: ni «pollo» a secas, ni después de un verbo, una preposición, una palabra de cantidad o al llamar a alguien («pagar cuota», «de rescate», «jefe de plaza», «puros verdes», «Sí, patrón»). Si un equipo quiere la palabra suelta, la agrega como clave propia («pollo»), salvo un color: «verdes» como clave propia vuelve a marcar «ojos verdes». Los audios ya analizados cambian al «Volver a analizar». Lo corrige el cambio del 15/12/2026.

### Cambio del 15/12/2026: la palabra sola vuelve a contar, salvo un color

- **Qué pasó:** en la revisión del cambio anterior, pedir determinante a toda clave de artículo y una palabra dejaba de marcar usos comunes de 9 de las 12 claves de inicio con artículo: «Piden dos millones de rescate», «Ya pidieron rescate», «Es el nuevo jefe de plaza», «Hay que pagar cuota», «Traigo pura merca», «Sí, patrón», «Nos quedamos sin parque», «Mándame más perico», y también «Hay puros verdes en la caseta» o «Andan muchos verdes», jerga de halconeo con la clave que se quería arreglar. La razón de la regla (una palabra sola después de otra suele ser un adjetivo) solo vale para los colores; después de un verbo, una preposición, una palabra de cantidad o al llamar a alguien, la palabra es la clave. Y la señal que no se ve es el error más caro (evaluación de las 17 llamadas reales).
- **Decisión (`_patterns`, `_DETERMINERS` y `_ADJECTIVES` en `app/domain/analysis.py`):** si después del artículo queda una sola palabra:
  - cuenta después de un determinante, como antes, y ahora también después de una palabra de cantidad («puro», «mucho», «poco», «varios», «algunos», «tantos», «bastantes», «demasiados» y sus formas) o de un número («dos» a «diez», o en cifra). No cuentan «cuántos», «más» ni «todo», que también van con un color de verdad («más verde», «todo verde»);
  - sin nada de eso antes, en cualquier lugar (también al inicio del renglón), si se dice en el número de la clave y no es un color («verde», «blanco», «negro», «rojo», «azul», «gris», «amarillo», «morado», «güero», «prieto», con su femenino y su plural) ni el verbo de una clave con «lo» («lo levantamos»). «El rescate» marca «de rescate»; «el pollo» no marca «¿cuántos pollos…?» de un cruce, porque el artículo que falta decía el número (en plural, sin artículo, suelen ser otra cosa: migrantes, «parques», «plazas»).
- **Medido** (solo en la máquina): las 19 frases inventadas de las pruebas, que antes no marcaban (salvo «las cuotas»), marcan; las 17 llamadas reales siguen sin los dos hallazgos falsos de «los verdes» y sin ninguno nuevo; los 15 guiones sintéticos marcan lo mismo que con la regla del 14/12/2026 (32 hallazgos; el 08 solo «casa de seguridad»).
- **Alternativas consideradas:** agregar al determinante las preposiciones y los verbos (los verbos no se pueden enumerar, y «vestido de verde» volvería a marcar); una marca «pide determinante» por clave (necesita migración y pantalla para lo que hoy resuelve una lista de colores).
- **Consecuencia:** un color nuevo que no esté en la lista, en una clave de artículo, vuelve a marcar el adjetivo («la morena» marca «una muchacha morena»): se agrega a `_ADJECTIVES`. Un sustantivo solo marca también su uso común («caldo de pollo»), como antes del 14/12/2026; el análisis separa el sentido por el contexto. Los audios ya analizados cambian al «Volver a analizar».
