/**
 * Configuración de Vite (servidor de desarrollo y build) y de Vitest.
 *
 * Viene del localizador (docs/piezas-del-localizador.md). En desarrollo,
 * las peticiones a /api se reenvían a la API que corre en Ubuntu (WSL);
 * Windows la ve en localhost gracias al reenvío de puertos de WSL2. En
 * producción, nginx hace ese papel (nginx/).
 *
 * Los puertos se leen del mismo .env que usa `make up` (raíz del repositorio),
 * así no quedan escritos dos veces: el monitor usa 8000, 8080 y 5173, y el
 * localizador 8001, 8081 y 5174.
 */
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { loadEnv } from 'vite';
import { defineConfig } from 'vitest/config';

// Puerto del servidor de Vite. 5173 es el del monitor y 5174 el del localizador:
// con strictPort los tres pueden correr a la vez sin que Vite elija otro
// puerto en silencio.
const DEV_SERVER_PORT = 5175;
// Valores de .env.example, por si todavía no existe .env (por ejemplo, en pruebas).
const DEFAULT_API_PORT = '8002';

export default defineConfig(({ mode }) => {
  // '' = todas las variables, no solo las VITE_*: solo se leen aquí, en Node;
  // ninguna llega al código del navegador.
  const env = loadEnv(mode, '..', '');
  const apiPort = env.API_PORT || DEFAULT_API_PORT;
  return {
    // Rutas relativas en el build: la pantalla funciona igual en la raíz
    // (acceso directo) que detrás del gateway de Oráculo, que no reescribe las
    // URLs metidas en el JavaScript (ADR-0119 del monitor).
    base: './',
    plugins: [react(), tailwindcss()],
    server: {
      port: DEV_SERVER_PORT,
      strictPort: true,
      proxy: {
        '/api': { target: `http://localhost:${apiPort}`, changeOrigin: false },
      },
    },
    test: {
      environment: 'node',
      include: ['src/**/*.test.{ts,tsx}'],
      // Vitest no carga el CSS (llega vacío, también con `?raw`); esta hoja
      // sí, para revisar como texto lo que jsdom no puede medir
      // (src/styles/correccion.test.ts). Ninguna pantalla probada la importa.
      css: { include: [/transcriptor\.css/] },
    },
  };
});
