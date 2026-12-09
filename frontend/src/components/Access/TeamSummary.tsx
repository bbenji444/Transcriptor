/**
 * El resumen por persona de «Accesos» → «Búsquedas» (solo superusuarios):
 * cuántas buscó cada quien con los filtros puestos, qué parte salió bien,
 * cuántas fallaron o fueron automáticas y cuándo fue la última.
 *
 * La barrita es la proporción de exitosas (verde neón) sobre fallidas (rojo
 * neón), los mismos colores del historial. Tocar una tarjeta deja solo las de
 * esa persona; con ella ya elegida, la vuelve a quitar.
 *
 * No hace: no pide nada al servidor (el resumen llega con la primera página).
 */
import type { CSSProperties } from 'react';

import type { PersonSummary } from '../../services/teamLookups';
import { formatMexicoCity } from '../../ui/dates';
import { formatPercent } from '../../ui/teamLookups';
import { TEXTS } from '../../ui/texts';

// Las entradas escalonadas se cortan aquí: con muchas personas no debe tardar.
const MAX_STAGGER = 12;

interface TeamSummaryProps {
  people: readonly PersonSummary[];
  /** La persona elegida en el filtro, o `null` si son todas. */
  selected: number | null;
  onPick: (userId: number | null) => void;
}

export function TeamSummary({ people, selected, onPick }: TeamSummaryProps) {
  if (people.length === 0) {
    return <p className="py-2 text-sm text-slate-400">{TEXTS.teamSummaryEmpty}</p>;
  }
  return (
    <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
      {people.map((person, index) => {
        const failed = person.total - person.found;
        const active = selected === person.userId;
        return (
          <li
            key={person.userId}
            className="hud-reveal"
            style={{ '--i': Math.min(index, MAX_STAGGER) } as CSSProperties}
          >
            <button
              type="button"
              aria-pressed={active}
              title={TEXTS.teamPickPerson}
              onClick={() => {
                onPick(active ? null : person.userId);
              }}
              className={`resumen-persona w-full rounded-md border px-3 py-2.5 text-left transition-colors ${
                active
                  ? 'border-sky-300/60 bg-sky-400/10'
                  : 'border-sky-400/15 hover:border-sky-300/40'
              }`}
            >
              <span className="flex items-baseline justify-between gap-2">
                <span className="truncate text-sm font-medium text-slate-50">
                  {person.displayName}
                </span>
                <span className="shrink-0 font-mono text-xs text-slate-300">
                  {TEXTS.teamLookups(person.total)}
                </span>
              </span>
              <span
                aria-hidden="true"
                className="mt-2 flex h-1.5 overflow-hidden rounded-full bg-rose-400/70"
              >
                <span
                  className="bg-emerald-400"
                  style={{ width: `${String(person.successRate * 100)}%` }}
                />
              </span>
              <span className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px]">
                <span className="text-emerald-300">
                  {TEXTS.teamSuccessRate(formatPercent(person.successRate))}
                </span>
                {failed > 0 && (
                  <span className="text-rose-300">{TEXTS.teamFailedCount(failed)}</span>
                )}
                {person.automatic > 0 && (
                  <span className="text-cyan-300">
                    {TEXTS.teamAutomaticCount(person.automatic)}
                  </span>
                )}
              </span>
              <span className="mt-0.5 block text-[11px] text-slate-500">
                {TEXTS.teamLast}: {formatMexicoCity(person.lastAt)}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
