# ADR-0001: Copiar las piezas del localizador en lugar de un paquete compartido

- **Estado:** aceptado (09/12/2026). Benji: «copia el diseño del localizador… todos los módulos tienen que estar en sintonía».
- **Fase:** F0.

## Contexto

El transcriptor tiene que verse y comportarse como los demás módulos de Oráculo: el mismo encabezado, los mismos botones, el mismo acceso por llave detrás del gateway, los mismos créditos y carpetas. Todo eso ya existe en `../localizador`, que a su vez lo copió del monitor de noticias con el mismo criterio (su ADR-0001).

El localizador **está en producción** (VM 111) y sus piezas viven dentro de su aplicación; varias conocen el globo y las consultas a las compañías.

## Decisión

**Copiar** las piezas al repositorio nuevo, con las tres condiciones del localizador:

1. **Copia sin cambios, en su propio commit**, con la línea `Origen: localizador@1da3622 <ruta>`. Las adaptaciones van en commits aparte. Ese primer commit no compila solo: es la única excepción a la regla de `CLAUDE.md` 4.2.
2. **Inventario vivo** en `docs/piezas-del-localizador.md`: archivo, huella de origen, huella local, estado («idéntico», «adaptado» o «quitado») y qué se adaptó o por qué se quitó. `make verificar-copia` lo comprueba contra los archivos y contra el commit de origen.
3. **Se copia con `git archive` del commit `1da3622`** (rama `main` del localizador, la que corre en la VM 111). Así no se cambia la rama ni los archivos de trabajo del localizador.

**No se modifica nada del localizador ni del monitor** (`CLAUDE.md`, sección 3).

**Qué no se copia:** el globo, el mapa y las estrellas (Benji, 09/12/2026: «la parte del globo y las estrellas no se van a ocupar»), las consultas a las compañías, las búsquedas automáticas, la ficha por IMEI y los mapas de los reportes. La lista con su porqué está en el inventario.

## Alternativas consideradas

- **Paquete compartido** (`@oraculo/hud`): una sola fuente de verdad, pero obliga a tocar el localizador y el monitor en producción, a separar sus piezas de lo que conocen del globo y a montar dónde publicar y versionar el paquete. Se descarta por ahora, como en el localizador.
- **Importar directo desde la carpeta del localizador:** cualquier cambio allá rompería el transcriptor sin aviso, y la VM nueva no tendría esa carpeta. Se descarta.

## Consecuencias

- Un arreglo en el localizador no llega solo: al cerrar cada fase se comparan las piezas del inventario contra su origen y se decide si se traen los cambios, cada uno con su commit.
- El inventario dice en todo momento qué es del localizador y qué es nuestro.
