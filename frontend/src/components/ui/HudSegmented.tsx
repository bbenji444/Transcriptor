/**
 * Control segmentado («Hoy · 7 días · 30 días»), 27/10/2026.
 *
 * Una pastilla de luz se desliza a la opción elegida (styles/hud.css, la mueve
 * CSS con --seg-i). Cada opción es un botón con `aria-pressed`.
 *
 * Con `renderOption` cada botón dibuja otra cosa en lugar del texto (en el
 * localizador, el logo de la compañía: CarrierPicker); el nombre accesible
 * lo pone quien dibuja.
 *
 * No hace: no guarda la opción (la recibe y avisa con `onChange`).
 */
import type { CSSProperties, ReactNode } from 'react';

interface Option<T extends string> {
  value: T;
  label: string;
}

interface HudSegmentedProps<T extends string> {
  options: readonly Option<T>[];
  value: T;
  onChange: (value: T) => void;
  /** Qué se elige, para el lector de pantalla. */
  label: string;
  /** Lo que va dentro de cada botón; sin él, el texto de la opción. */
  renderOption?: (option: Option<T>) => ReactNode;
}

export function HudSegmented<T extends string>({
  options,
  value,
  onChange,
  label,
  renderOption,
}: HudSegmentedProps<T>) {
  const index = Math.max(
    0,
    options.findIndex((option) => option.value === value),
  );
  const style = { '--seg-i': index, '--seg-n': options.length } as CSSProperties;
  return (
    <div role="group" aria-label={label} className="hud-seg" style={style}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          onClick={() => {
            onChange(option.value);
          }}
        >
          {renderOption ? renderOption(option) : option.label}
        </button>
      ))}
    </div>
  );
}
