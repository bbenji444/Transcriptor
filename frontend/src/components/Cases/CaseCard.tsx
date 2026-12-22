/**
 * La ficha de una carpeta en la lista de «Casos» (F9, maqueta
 * `docs/maqueta/rediseno-f9.html`): su nombre, si está abierta, su
 * «espectro» (una barra por audio, del color de su valoración), cuántos
 * audios hay de cada valoración, con quién se comparte y cuándo cambió.
 * Toda la ficha es el enlace que la abre.
 *
 * La usa `CasesPage`. Las cuentas vienen del servidor (`Case.valuation`).
 *
 * No hace: no pide nada ni abre la carpeta por su cuenta (es un enlace).
 */
import type { CSSProperties } from 'react';

import type { Case } from '../../services/cases';
import { formatDate } from '../../ui/audios';
import { CASE_LEVELS, initials, spectrum } from '../../ui/cases';
import { caseHref } from '../../ui/route';
import { CASE_TEXTS } from '../../ui/texts';
import { Icon } from '../ui/Icon';

/** Cuántas personas se dibujan con sus iniciales; el resto va en un «+N». */
const MAX_INITIALS = 4;
const PERCENT = 100;

interface CaseCardProps {
  folder: Case;
  /** Su lugar en la lista, para que las fichas entren una tras otra. */
  index: number;
}

export function CaseCard({ folder, index }: CaseCardProps) {
  const bars = spectrum(folder);
  const shown = folder.sharedWith.slice(0, MAX_INITIALS);
  const extra = folder.sharedWith.length - shown.length;
  return (
    <a
      className="f9-ficha f9-carpeta"
      href={caseHref(folder.id)}
      data-status={folder.status}
      style={{ '--i': index } as CSSProperties}
    >
      <span className="f9-carpeta-lomo">
        <Icon name={folder.mine ? 'folder' : 'folder_shared'} />
        <span className="f9-carpeta-nombre">{folder.name}</span>
      </span>
      <span className="f9-carpeta-meta">
        <span className="caso-estado" data-status={folder.status}>
          {CASE_TEXTS.status[folder.status]}
        </span>
        <span>{CASE_TEXTS.audios(folder.audioCount)}</span>
      </span>
      <span className="f9-espectro" aria-hidden="true">
        {bars.map((bar, position) => (
          <i
            key={position}
            data-nivel={bar.level}
            style={{ '--h': Math.round(bar.height * PERCENT), '--k': position } as CSSProperties}
          />
        ))}
      </span>
      <span className="f9-cuenta">
        {CASE_LEVELS.filter((level) => level !== 'pending' || folder.valuation.pending > 0).map(
          (level) => (
            <span key={level} data-nivel={level}>
              <b>{folder.valuation[level].toLocaleString('es-MX')}</b>
              <span className="f9-etq">{CASE_TEXTS.levels[level]}</span>
            </span>
          ),
        )}
      </span>
      <span className="f9-carpeta-pie">
        {!folder.mine ? (
          <span>{CASE_TEXTS.ownerOf(folder.ownerName)}</span>
        ) : shown.length === 0 ? (
          <span>{CASE_TEXTS.onlyYou}</span>
        ) : (
          <span
            className="f9-iniciales"
            title={CASE_TEXTS.sharedWith(folder.sharedWith.map((person) => person.displayName))}
          >
            {shown.map((person) => (
              <i key={person.id} aria-hidden="true">
                {initials(person.displayName)}
              </i>
            ))}
            {extra > 0 && <i aria-hidden="true">+{extra}</i>}
            <span>{CASE_TEXTS.seenWith(folder.sharedWith.length)}</span>
          </span>
        )}
        <span>{CASE_TEXTS.updated(formatDate(folder.updatedAt))}</span>
      </span>
    </a>
  );
}
