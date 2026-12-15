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

## Motores

| `TRANSCRIBER` | Qué hace | Hablantes |
|---|---|---|
| `fixture` | Textos guardados; no escucha el audio (pruebas y desarrollo) | Sí (los guardados) |
| `whisper_local` | Whisper en esta máquina, sin nube (ADR-0002) | No |
| `assemblyai`, `elevenlabs` | En la nube; sin medir todavía (no hay llaves) | Sí |
| `openai` (F7, ADR-0007) | `OPENAI_TRANSCRIBE_MODE=hybrid` (de fábrica: texto de gpt-transcribe con los hablantes del diarize), `diarize` (solo el diarize, más barato) o `text` (solo texto) | Sí, salvo en `text` |

## IA de OpenAI (F7)

Con `TRANSCRIBER=openai` el texto sale separado por hablante y con `SUMMARIZER=openai` la IA analiza la llamada: el tema de la conversación, la categoría, el papel y el apodo de cada hablante, los temas para la fiscalía con su cita (que salta al minuto) y las posibles claves nuevas con «Agregar al diccionario». La IA solo lee la transcripción, nunca la reescribe; lo que dice y no está en el texto se descarta; si cree que una letra que habla muy poco es la misma voz que otra, lo dice («posiblemente la misma voz que A»), y todo lo suyo lleva la marca «IA» y «revísalo contra el audio». Las palabras de las que el motor duda salen subrayadas con puntos, y «Volver a transcribir» pasa por OpenAI un audio que ya hizo otro motor. Por qué así, lo medido y las alternativas: [ADR-0007](docs/adr/0007-motor-openai-y-analisis-con-ia.md).

### Usar OpenAI

1. Poner `OPENAI_API_KEY=` en `.env` (nunca en git ni en la línea de comandos).
2. En el mismo `.env`, `TRANSCRIBER=openai` y `SUMMARIZER=openai` (el análisis con IA). Las demás variables `OPENAI_*` están explicadas en `.env.example`.
3. Reiniciar: `wsl make down` y `wsl make up`.
4. Probar con un audio sintético (`backend/tests/fixtures/audios/`). **Antes del primer audio real, Benji aprueba qué se manda y a dónde** (CLAUDE.md §2.6).

### Qué sale, cuánto cuesta y hasta cuándo

- **Qué sale a OpenAI (EE. UU.):** el audio con un nombre neutro, las claves del diccionario como pistas (pueden llevar apodos de las claves personales) y el texto para el análisis, con `store: false`. La llave, el texto, las citas y los apodos nunca van a los logs.
- **Costo medido:** ~1.62 USD por hora de audio en modo híbrido (~1.35 con `OPENAI_TRANSCRIBE_MODE=diarize`); con 60 h al mes, unos 97 USD más ~1 USD de análisis (VERIFICAR contra la factura).
- **Audios largos:** el diarize acepta hasta 1400 s por petición; un audio de más de 1380 s se le manda en pedazos de hasta 20 min que se enciman 30 s, y las letras de los hablantes se unen por la parte común (ADR-0007, «Cambios del 14/12/2026»). Con OpenAI el audio llega hasta 60 min.
- **Fecha límite:** OpenAI apaga gpt-4o-transcribe-diarize el 26/02/2027. Desde ese día `OPENAI_DIARIZE_FALLBACK=text` sigue transcribiendo sin hablantes; antes del 15/01/2027 se miden AssemblyAI y ElevenLabs (plan B del ADR-0007).
- **Medir:** los tres modos con `make comparar-motores` y el análisis con `make evaluar-ia` (ver «Prueba de motores» abajo).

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

Con OpenAI (F7) se comparan sus tres modos y, con `PISTAS=guiones,ninguna`, con y sin las claves de los guiones como pistas; `AUDIOS=` apunta a otra carpeta de audios. `make evaluar-ia NUBE=si` mide el análisis con IA (las transcripciones de los audios sintéticos y, tal cual, los guiones que todavía no tienen audio) y deja la tabla en `docs/evaluacion-ia.md`:

```
wsl make comparar-motores MOTORES=openai,openai_diarize,openai_texto PISTAS=guiones,ninguna NUBE=si AUDIOS=…
wsl make evaluar-ia NUBE=si
```

## Instalar en la VM (F6)

El transcriptor corre en su propia VM de Proxmox, detrás del gateway de Oráculo, con sus procesos propios y un servicio de systemd que los levanta al encender. La guía paso a paso está en [docs/despliegue-vm.md](docs/despliegue-vm.md) y lo que configura el programador del core, en [docs/gateway-oraculo.md](docs/gateway-oraculo.md). **Todavía no se despliega: espera la aprobación de Benji.**
