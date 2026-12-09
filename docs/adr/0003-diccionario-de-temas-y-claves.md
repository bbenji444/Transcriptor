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
