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
wsl make up          # PostgreSQL 5434, Redis 6381, API 8002 y nginx
```

Luego se abre <http://localhost:8082>. `wsl make status` dice qué corre; `wsl make down` lo apaga sin tocar el monitor ni el localizador.

## Pruebas

```
wsl make test        # backend (con integración y cobertura) y frontend
wsl make lint        # ruff, mypy, ESLint, Prettier y tipos de TypeScript
```

Los audios de prueba son sintéticos. Nunca se suben audios reales al repositorio.

## Prueba de motores (F2)

```
wsl make audios-sinteticos   # 7 llamadas inventadas con voces de Windows, limpias y con calidad de teléfono
wsl make comparar-motores    # las pasa por cada motor y deja la tabla en docs/comparacion-motores.md
```

Los guiones están en `backend/tests/fixtures/guiones/`; los audios quedan en `backend/tests/fixtures/audios/` y no van a git. Whisper local se instala solo la primera vez (`--extra whisper`) y baja su modelo (unos 1.6 GB) a `WHISPER_DOWNLOAD_DIR`. Los motores en la nube solo se llaman con `NUBE=si` y su llave en `.env`: el resultado y la decisión van en el [ADR-0002](docs/adr/0002-motor-de-transcripcion-y-resumen.md).
