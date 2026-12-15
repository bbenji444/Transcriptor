/**
 * Lo único de Node que usan las pruebas de las hojas de estilo
 * (`transcriptor.test.ts` y `correccion.test.ts`) y la del script del
 * reporte HTML (`components/Reports/webReportScript.test.ts`): leer un
 * archivo de texto.
 * El código de la pantalla no tiene los tipos de Node (`types:
 * ["vite/client"]` en tsconfig.app.json) y no debe tenerlos: aquí se
 * declara solo esto, sin agregar dependencias. No lo usa el código que
 * llega al navegador.
 */
declare module 'node:fs' {
  export function readFileSync(path: string, encoding: 'utf8'): string;
}
