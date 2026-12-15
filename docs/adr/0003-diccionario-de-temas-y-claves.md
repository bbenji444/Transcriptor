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
- **Artículo de entrada flexible** (regla corregida el 14/12/2026, abajo): si después del artículo quedan dos palabras o más, el artículo es opcional («el cuerno de chivo» marca «cuerno de chivo»); si queda una sola, el artículo puede cambiar por otro determinante pero no desaparecer («el pollo» marca «del pollo», «al pollo» o «ese pollo»).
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
- **Medido** con las 17 llamadas reales (solo en la máquina, sin salir a ningún servicio): los dos hallazgos falsos de «los verdes» desaparecen (llamadas con hallazgos: 2 → 0; ninguna tenía otro). Las pruebas con guiones sintéticos siguen marcando lo mismo.
- **Consecuencia:** «pollo» a secas, sin nada antes, ya no marca «el pollo». Si un equipo quiere la palabra suelta, la agrega como clave propia («pollo»). Los audios ya analizados cambian al «Volver a analizar».
