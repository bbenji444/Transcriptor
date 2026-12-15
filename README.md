# Transcriptor — módulo de Oráculo

Sube un audio (una llamada corta o una nota de voz), lo pasa a texto separando a quién habla, marca los temas de interés para la fiscalía y las claves que usan los criminales, y hace un resumen con su reporte PDF o HTML.

Es gemelo del localizador de Oráculo: mismo stack, mismo acceso con llave detrás del gateway y la misma estética, sin globo ni mapa.

- **Qué hace y cómo está armado:** [`docs/ESPECIFICACION.md`](docs/ESPECIFICACION.md).
- **Cómo se trabaja:** [`CLAUDE.md`](CLAUDE.md).
- **Decisiones:** [`docs/adr/`](docs/adr/).
- **Qué viene del localizador:** [`docs/piezas-del-localizador.md`](docs/piezas-del-localizador.md).
- **Cambios:** [`CHANGELOG.md`](CHANGELOG.md).

## Arrancar en la computadora (WSL)

Desde PowerShell, en la carpeta del proyecto:

```
wsl make bootstrap   # la primera vez: programas, base propia y dependencias; crea .env
wsl make up          # PostgreSQL 5434, Redis 6381, API 8002, el trabajador de la cola y nginx
```

Luego se abre <http://localhost:8082>. `wsl make status` dice qué corre; `wsl make down` lo apaga sin tocar el monitor ni el localizador.

## Pruebas

```
wsl make test        # backend (con integración y cobertura) y frontend
wsl make lint        # ruff, mypy, ESLint, Prettier y tipos de TypeScript
```

Los audios de prueba son sintéticos. Nunca se suben audios reales al repositorio.

## Subir y transcribir (F3)

En «Transcribir» se suelta el audio; el trabajador de la cola lo pasa al motor de `TRANSCRIBER` (Whisper local de fábrica) y la pantalla avisa en vivo hasta «Listo». Los archivos se guardan cifrados en `AUDIO_DIR` con la llave `AUDIO_KEY` (las dos las arma `make bootstrap`) y se borran a los 90 días; el texto se queda. Si el trabajador se cae, `make up` lo vuelve a levantar y lo que quedó a medias regresa a la cola.

## Análisis (F4)

Al terminar de transcribir, el trabajador busca en el texto las claves del diccionario («Diccionario» en la pantalla; lo del equipo lo cambian los superusuarios, cada quien agrega claves propias), calcula el nivel de interés y arma el resumen con el motor de `SUMMARIZER` (`extractive`, sin IA, de fábrica; ver `.env.example`). «Volver a analizar» repasa los audios ya transcritos con el diccionario de hoy, sin transcribir ni cobrar otra vez. Las reglas de la búsqueda y del nivel están en ADR-0003.

## Reportes (F5)

En un audio ya transcrito o en una carpeta, «Generar reporte» baja el PDF o el HTML (ADR-0006). Se arman al pedirlos (WeasyPrint para el PDF) y no se guardan; las plantillas están en `backend/app/adapters/reports/`.

## Corregir a mano (F7)

En un audio listo, la dueña o un superusuario corrige ahí mismo el texto o el hablante de un renglón con el lápiz (Ctrl+Enter guarda, Esc cancela). Lo que escribió la máquina se conserva: el renglón lleva «Corregido a mano» con quién y cuándo, «Ver original» lo muestra y «Restaurar original» lo regresa. Al guardar se rehace el análisis sin cobrar créditos, y cada corrección queda en la bitácora sin el texto. Si alguien más cambió el renglón mientras tanto, la pantalla lo avisa en vez de pisarlo. «Volver a transcribir» borra las correcciones y lo avisa antes. Las reglas están en el [ADR-0008](docs/adr/0008-correccion-manual-de-la-transcripcion.md).

## Prueba de motores (F2)

```
wsl make audios-sinteticos   # 7 llamadas inventadas con voces de Windows, limpias y con calidad de teléfono
wsl make comparar-motores    # las pasa por cada motor y deja la tabla en docs/comparacion-motores.md
```

Los guiones están en `backend/tests/fixtures/guiones/`; los audios quedan en `backend/tests/fixtures/audios/` y no van a git. Whisper local se instala solo la primera vez (`--extra whisper`) y baja su modelo (unos 1.6 GB) a `WHISPER_DOWNLOAD_DIR`. Los motores en la nube solo se llaman con `NUBE=si` y su llave en `.env`: el resultado y la decisión van en el [ADR-0002](docs/adr/0002-motor-de-transcripcion-y-resumen.md).

## Instalar en la VM (F6)

El transcriptor corre en su propia VM de Proxmox, detrás del gateway de Oráculo, con sus procesos propios y un servicio de systemd que los levanta al encender. La guía paso a paso está en [docs/despliegue-vm.md](docs/despliegue-vm.md) y lo que configura el programador del core, en [docs/gateway-oraculo.md](docs/gateway-oraculo.md). **Todavía no se despliega: espera la aprobación de Benji.**
