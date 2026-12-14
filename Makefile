# Comandos del módulo transcriptor (CLAUDE.md §9).
#
# Se ejecutan en Ubuntu (WSL). Desde PowerShell, en la carpeta del proyecto:
#   wsl make <comando>
# Sin argumentos muestra la ayuda. Viene del Makefile del localizador
# (docs/piezas-del-localizador.md), sin geodatos, demos ni presentaciones.
#
# Las tareas del frontend usan el npm de Windows (cmd.exe /c npm ...) en WSL,
# porque sus dependencias están instaladas para Windows. En un Linux sin
# Windows (la futura VM de Proxmox) usan el npm de Linux.

SHELL := /bin/bash
.SHELLFLAGS := -euo pipefail -c
.DEFAULT_GOAL := help

ROOT_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
BACKEND_DIR := $(ROOT_DIR)/backend
FRONTEND_DIR := $(ROOT_DIR)/frontend

UV := $(HOME)/.local/bin/uv
# Entorno virtual en el disco de Linux, no en /mnt/d (más rápido), y distinto
# del del monitor para no mezclar dependencias.
export UV_PROJECT_ENVIRONMENT := $(HOME)/.venvs/transcriptor
UV_RUN := cd $(BACKEND_DIR) && $(UV) run --frozen
NPM_BIN := $(if $(shell command -v cmd.exe 2>/dev/null),cmd.exe /c npm,npm)
NPM := cd $(FRONTEND_DIR) && $(NPM_BIN)

# Cobertura mínima de domain/ y application/ (CLAUDE.md §7).
COVERAGE_MIN := 85

.PHONY: help bootstrap up down status logs migrate \
        test test-backend test-frontend lint lint-backend lint-frontend \
        format frontend-build audios-sinteticos comparar-motores evaluar-ia verificar-copia \
        db-shell db-dump instalar-servicio actualizar

help: ## Muestra esta ayuda
	@echo "Uso (desde PowerShell, en la carpeta del proyecto): wsl make <comando>"
	@echo
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

bootstrap: ## Instala todo: programas en Ubuntu, base propia y dependencias de backend y frontend
	bash scripts/dev/instalar_wsl.sh
	@echo
	@echo "==> Instalando dependencias del frontend ($(NPM_BIN))"
	$(NPM) ci --no-fund --no-audit

up: ## Levanta PostgreSQL (5434), Redis (6381), la API (8002) y nginx (http://localhost:8082)
	bash scripts/dev/servicios.sh up

down: ## Detiene los procesos del módulo (no toca los del monitor ni los del localizador)
	bash scripts/dev/servicios.sh down

status: ## Muestra qué procesos corren y el resultado de /health
	bash scripts/dev/servicios.sh status

logs: ## Sigue los logs de la API, nginx, PostgreSQL y Redis (Ctrl+C para salir)
	bash scripts/dev/servicios.sh logs

migrate: ## Aplica las migraciones de Alembic a la base de desarrollo
	$(UV_RUN) alembic upgrade head

test: test-backend test-frontend ## Pruebas de backend y frontend

test-backend: ## Pruebas del backend (unitarias + integración) con cobertura; antes migra la base de pruebas
	$(UV_RUN) env ALEMBIC_TARGET=test alembic upgrade head
	$(UV_RUN) pytest --cov=app.domain --cov=app.application --cov-fail-under=$(COVERAGE_MIN)

test-frontend: ## Pruebas del frontend (Vitest)
	$(NPM) run test

lint: lint-backend lint-frontend ## ruff + mypy + eslint + prettier + tipos de TypeScript

lint-backend: ## ruff (lint y formato) y mypy (estricto en domain/ y application/)
	$(UV_RUN) ruff check .
	$(UV_RUN) ruff format --check .
	$(UV_RUN) mypy
	$(UV_RUN) mypy --strict app/domain app/application

lint-frontend: ## ESLint, Prettier y verificación de tipos de TypeScript
	$(NPM) run lint
	$(NPM) run typecheck

format: ## Aplica el formato de ruff y Prettier
	$(UV_RUN) ruff format .
	$(UV_RUN) ruff check --fix .
	$(NPM) run format

frontend-build: ## Compila el frontend en frontend/dist (lo sirve nginx)
	$(NPM) run build

audios-sinteticos: ## Genera los audios de prueba con voces de Windows y su transcripción (backend/tests/fixtures/audios/)
	powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w $(BACKEND_DIR)/scripts/sintetizar_guiones.ps1)"
	$(UV_RUN) python -m scripts.armar_audios

# Motores que se comparan (OpenAI: openai, openai_diarize y openai_texto),
# hilos de CPU para Whisper (0 = todos), pistas al motor (guiones, ninguna o
# «guiones,ninguna»), otra carpeta de audios (AUDIOS=...; en un worktree no
# hay WAV) y NUBE=si para permitir los de la nube (salen de la máquina y
# cuestan: CLAUDE.md §2.6).
MOTORES ?= fixture,whisper_local,assemblyai,elevenlabs
HILOS ?= 4,0
PISTAS ?= guiones
comparar-motores: ## Compara los motores de transcripción con los audios sintéticos (docs/comparacion-motores.md)
	$(UV_RUN) --extra whisper python -m scripts.comparar_motores --motores $(MOTORES) --hilos $(HILOS) --pistas $(PISTAS) $(if $(AUDIOS),--audios $(AUDIOS)) $(if $(filter si,$(NUBE)),--nube)

# TRANSCRIPCIONES=... analiza otras (las que guarda comparar_motores
# --transcripciones); NUBE=si permite llamar a OpenAI.
evaluar-ia: ## Mide el análisis con IA con los guiones sintéticos (docs/evaluacion-ia.md)
	$(UV_RUN) python -m scripts.evaluar_ia $(if $(TRANSCRIPCIONES),--transcripciones $(TRANSCRIPCIONES)) $(if $(filter si,$(NUBE)),--nube)

verificar-copia: ## Compara cada pieza copiada contra su huella del inventario (docs/piezas-del-localizador.md)
	bash scripts/dev/verificar_copia.sh

db-shell: ## Abre una consola SQL (psql) en la base de desarrollo
	bash scripts/dev/base_datos.sh shell

db-dump: ## Respalda la base de desarrollo en backups/
	bash scripts/dev/base_datos.sh dump

instalar-servicio: ## Solo en la VM: arranca el transcriptor solo al encender (systemd; docs/despliegue-vm.md)
	bash scripts/servidor/instalar_servicio.sh

actualizar: ## Solo en la VM y con el OK de Benji: respalda, baja main, migra y reinicia (regresa si /health falla)
	bash scripts/servidor/actualizar.sh
