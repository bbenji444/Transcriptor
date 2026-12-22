/**
 * El tablero de una carpeta abierta (F9): cuántos audios tiene, cuánto
 * duran juntos, la franja de sus valoraciones y el tema que más sale.
 *
 * La franja es también el filtro: tocar una valoración deja en la tabla
 * solo esos audios; tocarla otra vez los regresa todos. «Sin valorar» se ve
 * en la franja, pero no filtra (son los que siguen en la cola o fallaron).
 *
 * Lo usa `CaseFolder`, que guarda la valoración elegida.
 *
 * No hace: no pide los audios ni los filtra él (eso lo hace la tabla con el
 * filtro que recibe).
 */
import type { CSSProperties } from 'react';

import type { InterestLabel } from '../../services/audios';
import type { Case } from '../../services/cases';
import { topicStyle } from '../../ui/analysis';
import { CASE_LEVELS, listenTime, type CaseLevel } from '../../ui/cases';
import { CASE_TEXTS } from '../../ui/texts';
import { CountUp } from '../ui/CountUp';

interface CaseBoardProps {
  folder: Case;
  /** La valoración que filtra la tabla, o `null` si se ven todos. */
  selected: InterestLabel | null;
  onSelect: (level: InterestLabel | null) => void;
}

function isFilter(level: CaseLevel): level is InterestLabel {
  return level !== 'pending';
}

export function CaseBoard({ folder, selected, onSelect }: CaseBoardProps) {
  const levels = CASE_LEVELS.filter((level) => folder.valuation[level] > 0);
  return (
    <div className="f9-tablero">
      <div className="f9-ficha f9-dato" style={{ '--i': 0 } as CSSProperties}>
        <span className="f9-etq">{CASE_TEXTS.statAudios}</span>
        <CountUp className="f9-dato-cifra" value={folder.audioCount} />
      </div>
      <div className="f9-ficha f9-dato" style={{ '--i': 1 } as CSSProperties}>
        <span className="f9-etq">{CASE_TEXTS.statTime}</span>
        <span className="f9-dato-cifra">{listenTime(folder.durationSeconds)}</span>
      </div>
      <div className="f9-ficha f9-dato f9-dato-ancho" style={{ '--i': 2 } as CSSProperties}>
        <span className="f9-etq">{CASE_TEXTS.statValuation}</span>
        {levels.length === 0 ? (
          <span className="f9-dato-nota">{CASE_TEXTS.noAudios}</span>
        ) : (
          <>
            <div className="f9-reparto" role="group" aria-label={CASE_TEXTS.statValuation}>
              {levels.map((level, position) => {
                const count = folder.valuation[level];
                const style = { '--v': count, '--k': position } as CSSProperties;
                const name = CASE_TEXTS.filterBy(CASE_TEXTS.levels[level], count);
                return isFilter(level) ? (
                  <button
                    key={level}
                    type="button"
                    data-nivel={level}
                    style={style}
                    aria-pressed={selected === level}
                    aria-label={name}
                    title={name}
                    onClick={() => {
                      onSelect(selected === level ? null : level);
                    }}
                  />
                ) : (
                  <span key={level} data-nivel={level} style={style} title={name} />
                );
              })}
            </div>
            <ul className="f9-leyenda">
              {levels.map((level) => (
                <li key={level} data-nivel={level}>
                  {CASE_TEXTS.filterBy(CASE_TEXTS.levels[level], folder.valuation[level])}
                </li>
              ))}
            </ul>
            <span className="f9-dato-nota">{CASE_TEXTS.statValuationHint}</span>
          </>
        )}
      </div>
      <div className="f9-ficha f9-dato" style={{ '--i': 3 } as CSSProperties}>
        <span className="f9-etq">{CASE_TEXTS.statTopic}</span>
        {folder.topTopic ? (
          <span className="f9-dato-tema" style={topicStyle(folder.topTopic.color)}>
            {folder.topTopic.name}
          </span>
        ) : (
          <span className="f9-dato-nota">{CASE_TEXTS.noTopic}</span>
        )}
      </div>
    </div>
  );
}
