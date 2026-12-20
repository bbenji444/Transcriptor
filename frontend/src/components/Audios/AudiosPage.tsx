/**
 * «Audios» (maqueta aprobada el 09/12/2026): el historial con sus filtros
 * (estado, carpeta, «Solo míos», buscar por nombre y, desde la F4, el nivel
 * de interés: «Todos / Interés alto / Sin hallazgos», arriba a la derecha
 * como en la maqueta) y, en `#/audios/<id>`, un audio abierto con las migas
 * para regresar a la lista.
 *
 * Lo buscado espera a que se deje de escribir (`useDebouncedValue`) para no
 * pedir una página con cada tecla.
 *
 * No hace: no sube audios («Transcribir») ni guarda los filtros en la
 * dirección (`store/audios.ts` dice por qué).
 */
import type { CSSProperties } from 'react';

import { useAudioLimits } from '../../hooks/useAudios';
import { useCases } from '../../hooks/useCases';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import type { AudioFilters } from '../../services/audios';
import { type InterestChoice, type StatusChoice, useAudioFiltersStore } from '../../store/audios';
import { goTo, sectionHref } from '../../ui/route';
import {
  AUDIO_TEXTS,
  AUDIOS_PAGE_TEXTS,
  CASE_TEXTS,
  COMMON_TEXTS,
  SECTION_TEXTS,
} from '../../ui/texts';
import { HudPanel } from '../ui/HudPanel';
import { HudSegmented } from '../ui/HudSegmented';
import { HudSelect } from '../ui/HudSelect';
import { HudSwitch } from '../ui/HudSwitch';
import { Icon } from '../ui/Icon';
import { SectionHeading } from '../ui/SectionHeading';
import { AudioTable } from './AudioTable';
import { AudioView } from './AudioView';

/** Cuánto se espera a que se deje de escribir para buscar (lo mismo que las búsquedas del localizador). */
const SEARCH_WAIT_MS = 300;
/** «Todas las carpetas» en el selector (los ids de las carpetas empiezan en 1). */
const ALL_FOLDERS = 0;

const STATUS_OPTIONS: readonly { value: StatusChoice; label: string }[] = [
  { value: 'all', label: AUDIOS_PAGE_TEXTS.statusAll },
  { value: 'active', label: AUDIOS_PAGE_TEXTS.statusActive },
  { value: 'done', label: AUDIOS_PAGE_TEXTS.statusDone },
  { value: 'failed', label: AUDIOS_PAGE_TEXTS.statusFailed },
];

const INTEREST_OPTIONS: readonly { value: InterestChoice; label: string }[] = [
  { value: 'all', label: AUDIOS_PAGE_TEXTS.interestAll },
  { value: 'high', label: AUDIOS_PAGE_TEXTS.interestHigh },
  { value: 'none', label: AUDIOS_PAGE_TEXTS.interestNone },
];

function AudioHistory() {
  const limits = useAudioLimits();
  const folders = useCases();
  const status = useAudioFiltersStore((state) => state.status);
  const caseId = useAudioFiltersStore((state) => state.caseId);
  const mine = useAudioFiltersStore((state) => state.mine);
  const q = useAudioFiltersStore((state) => state.q);
  const interest = useAudioFiltersStore((state) => state.interest);
  const setStatus = useAudioFiltersStore((state) => state.setStatus);
  const setCaseId = useAudioFiltersStore((state) => state.setCaseId);
  const setMine = useAudioFiltersStore((state) => state.setMine);
  const setQ = useAudioFiltersStore((state) => state.setQ);
  const setInterest = useAudioFiltersStore((state) => state.setInterest);
  const clearFilters = useAudioFiltersStore((state) => state.clear);
  const search = useDebouncedValue(q.trim(), SEARCH_WAIT_MS);
  // Una carpeta que ya no está (se borró o dejaron de compartirla) vuelve a «Todas».
  const folderGone =
    caseId !== null && folders.data !== undefined && !folders.data.some((f) => f.id === caseId);
  const filters: AudioFilters = {
    status: status === 'all' ? null : status,
    caseId: folderGone ? null : caseId,
    mine,
    q: search,
    interest: interest === 'all' ? [] : [interest],
  };
  const filtered =
    filters.status !== null ||
    filters.caseId !== null ||
    mine ||
    search !== '' ||
    interest !== 'all';
  const folderOptions = [
    { value: ALL_FOLDERS, label: AUDIOS_PAGE_TEXTS.allFolders },
    ...(folders.data ?? []).map((folder) => ({ value: folder.id, label: folder.name })),
  ];

  return (
    <div className="tr-page seccion-tactil">
      <div className="tr-head hud-reveal">
        <SectionHeading
          kicker={COMMON_TEXTS.kicker}
          title={SECTION_TEXTS.audios.title}
          description={
            limits.data
              ? AUDIOS_PAGE_TEXTS.description(limits.data.retentionDays)
              : SECTION_TEXTS.audios.description
          }
          actions={
            <div className="tr-filtro-interes">
              <HudSegmented
                label={AUDIOS_PAGE_TEXTS.interestLabel}
                options={INTEREST_OPTIONS}
                value={interest}
                onChange={setInterest}
              />
            </div>
          }
        />
      </div>
      <div className="tr-filtros hud-reveal" style={{ '--i': 1 } as CSSProperties}>
        <HudSegmented
          label={AUDIOS_PAGE_TEXTS.statusLabel}
          options={STATUS_OPTIONS}
          value={status}
          onChange={setStatus}
        />
        <div className="hud-field tr-buscar">
          <Icon name="search" />
          <input
            type="search"
            value={q}
            placeholder={AUDIOS_PAGE_TEXTS.search}
            aria-label={AUDIOS_PAGE_TEXTS.searchLabel}
            autoComplete="off"
            onChange={(event) => {
              setQ(event.target.value);
            }}
          />
        </div>
        <HudSelect
          size="sm"
          className="tr-filtro-carpeta"
          label={AUDIOS_PAGE_TEXTS.folderLabel}
          value={filters.caseId ?? ALL_FOLDERS}
          options={folderOptions}
          onChange={(value) => {
            setCaseId(value === ALL_FOLDERS ? null : value);
          }}
        />
        <div className="tr-interruptor">
          <HudSwitch checked={mine} onChange={setMine} label={AUDIOS_PAGE_TEXTS.mineOnly} />
          <span aria-hidden="true">{AUDIOS_PAGE_TEXTS.mineOnly}</span>
        </div>
      </div>
      <HudPanel className="tr-lista hud-reveal" style={{ '--i': 2 } as CSSProperties} scan>
        <AudioTable
          filters={filters}
          emptyText={filtered ? AUDIOS_PAGE_TEXTS.empty : AUDIOS_PAGE_TEXTS.none}
          onClearFilters={filtered ? clearFilters : undefined}
          emptyHint={AUDIOS_PAGE_TEXTS.noneHint}
          emptyAction={
            <a className="hud-btn hud-btn--sm tr-btn" href={sectionHref('transcribir')}>
              <span>
                <Icon name="upload_file" />
                {AUDIOS_PAGE_TEXTS.goTranscribe}
              </span>
            </a>
          }
        />
      </HudPanel>
    </div>
  );
}

/** Un audio abierto como página, con las migas para regresar a la lista. */
function AudioPage({ id }: { id: number }) {
  return (
    <div className="tr-page seccion-tactil">
      <nav className="caso-migas tr-migas" aria-label={CASE_TEXTS.breadcrumb}>
        <a className="hud-btn caso-volver" href={sectionHref('audios')}>
          <span>
            <Icon name="chevron_left" />
            {AUDIO_TEXTS.back}
          </span>
        </a>
      </nav>
      <AudioView
        id={id}
        onDeleted={() => {
          goTo(sectionHref('audios'));
        }}
      />
    </div>
  );
}

/**
 * @param audioId El audio abierto (`#/audios/<id>`), o `null` para la lista.
 */
export function AudiosPage({ audioId }: { audioId: number | null }) {
  return audioId === null ? <AudioHistory /> : <AudioPage key={audioId} id={audioId} />;
}
