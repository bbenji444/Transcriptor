/**
 * Los filtros de «Accesos» → «Búsquedas» (solo superusuarios): persona,
 * resultado, compañía, cómo se lanzó, días y número.
 *
 * Cada cambio se avisa al momento con `onChange`; el número lo escribe la
 * persona y quien lo usa espera a que deje de teclear antes de pedirlo.
 *
 * No hace: no pide nada al servidor ni guarda los filtros (viven en
 * `TeamLookups`, en memoria).
 */
import { useId } from 'react';

import type { LookupSource } from '../../services/lookups';
import { LOOKUP_SOURCES } from '../../services/lookups';
import type { LookupOrigin } from '../../services/teamLookups';
import { todayInMexico } from '../../ui/calendar';
import { typedDigits } from '../../ui/history';
import { EMPTY_FILTERS, STATUS_CHOICES, type TeamFilterValues } from '../../ui/teamLookups';
import { TEXTS } from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { HudDatePicker } from '../ui/HudDatePicker';
import { HudSelect } from '../ui/HudSelect';

interface TeamFiltersProps {
  values: TeamFilterValues;
  people: readonly { id: number; display_name: string }[];
  onChange: (values: TeamFilterValues) => void;
}

export function TeamFilters({ values, people, onChange }: TeamFiltersProps) {
  const id = useId();
  const today = todayInMexico();
  const set = <K extends keyof TeamFilterValues>(key: K, value: TeamFilterValues[K]) => {
    onChange({ ...values, [key]: value });
  };
  const changed = JSON.stringify(values) !== JSON.stringify(EMPTY_FILTERS);

  return (
    <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <div>
        <label htmlFor={`${id}-persona`} className="hud-label">
          {TEXTS.teamPerson}
        </label>
        <HudSelect
          id={`${id}-persona`}
          size="sm"
          value={values.person}
          options={[
            { value: '', label: TEXTS.teamEveryone },
            ...people.map((p) => ({ value: String(p.id), label: p.display_name })),
          ]}
          onChange={(value) => {
            set('person', value);
          }}
        />
      </div>
      <div>
        <label htmlFor={`${id}-resultado`} className="hud-label">
          {TEXTS.teamStatus}
        </label>
        <HudSelect
          id={`${id}-resultado`}
          size="sm"
          value={values.status}
          options={STATUS_CHOICES}
          onChange={(value) => {
            set('status', value);
          }}
        />
      </div>
      <div>
        <label htmlFor={`${id}-compania`} className="hud-label">
          {TEXTS.teamSource}
        </label>
        <HudSelect<LookupSource | ''>
          id={`${id}-compania`}
          size="sm"
          value={values.source}
          options={[{ value: '', label: TEXTS.teamAnySource }, ...LOOKUP_SOURCES]}
          onChange={(value) => {
            set('source', value);
          }}
        />
      </div>
      <div>
        <label htmlFor={`${id}-origen`} className="hud-label">
          {TEXTS.teamOrigin}
        </label>
        <HudSelect<LookupOrigin | ''>
          id={`${id}-origen`}
          size="sm"
          value={values.origin}
          options={[
            { value: '', label: TEXTS.teamAnyOrigin },
            { value: 'manual', label: TEXTS.teamManual },
            { value: 'automatic', label: TEXTS.teamAutomatic },
          ]}
          onChange={(value) => {
            set('origin', value);
          }}
        />
      </div>
      <div>
        <label htmlFor={`${id}-desde`} className="hud-label">
          {TEXTS.teamFrom}
        </label>
        <HudDatePicker
          id={`${id}-desde`}
          label={TEXTS.teamFrom}
          value={values.dateFrom}
          max={values.dateTo ?? today}
          rangeFrom={values.dateFrom}
          rangeTo={values.dateTo}
          onChange={(value) => {
            set('dateFrom', value);
          }}
        />
      </div>
      <div>
        <label htmlFor={`${id}-hasta`} className="hud-label">
          {TEXTS.teamTo}
        </label>
        <HudDatePicker
          id={`${id}-hasta`}
          label={TEXTS.teamTo}
          value={values.dateTo}
          min={values.dateFrom}
          max={today}
          rangeFrom={values.dateFrom}
          rangeTo={values.dateTo}
          onChange={(value) => {
            set('dateTo', value);
          }}
        />
      </div>
      <div>
        <label htmlFor={`${id}-numero`} className="hud-label">
          {TEXTS.teamNumber}
        </label>
        <input
          id={`${id}-numero`}
          type="search"
          inputMode="numeric"
          autoComplete="off"
          value={values.number}
          placeholder={TEXTS.teamNumberPlaceholder}
          onChange={(event) => {
            set('number', typedDigits(event.target.value));
          }}
          className="hud-input"
        />
      </div>
      <div className="flex items-end">
        <HudButton
          size="sm"
          variant="ghost"
          disabled={!changed}
          onClick={() => {
            onChange(EMPTY_FILTERS);
          }}
        >
          {TEXTS.teamClear}
        </HudButton>
      </div>
    </div>
  );
}
