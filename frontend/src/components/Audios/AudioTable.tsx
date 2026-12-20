/**
 * La lista de audios (rediseño del 16/12/2026, «como Fireflies»; antes, la
 * tabla de la maqueta del 09/12/2026): un renglón por audio, del más nuevo
 * al más viejo, con «Cargar más» al final.
 *
 * Cada renglón dice primero de qué trata: el tema de la conversación en
 * grande (o el nombre del archivo si no lo hay) y, debajo, en una línea
 * gris, el archivo, la carpeta y quién lo subió, con
 * las cuentas de color de los temas del diccionario. A la derecha, la
 * valoración del análisis con tres barras y su palabra («Alta»), la cuenta
 * de color de su categoría (en palabras al pasar el ratón y para el lector
 * de pantalla) y, solo si encontró algo, el nivel del diccionario
 * («Medio · 45»). El estado solo aparece si no está listo (en la cola, en
 * proceso o fallido, con el motivo). La orilla izquierda lleva el color de
 * la valoración.
 *
 * Tocar el renglón abre el audio (`#/audios/<id>`): el título es el enlace
 * y su área cubre el renglón, para llegar con el teclado. La etapa de los
 * que siguen en la cola se adelanta con los avisos en vivo (`shownStatus`);
 * uno que se está volviendo a analizar dice «Analizando…». Mientras carga,
 * la silueta de la lista; si los filtros no dejan nada, se dice y se ofrece
 * «Quitar filtros» (`onClearFilters`).
 *
 * F8, rediseño «Mesa de escucha» (ADR-0011): sin el mosaico del ícono (la
 * orilla de color ya dice el interés), los datos de la línea gris van sin
 * íconos, separados por un punto, y la duración y la fecha pasan a dos
 * columnas parejas a la derecha (debajo del título si no caben).
 *
 * Los estados dicen qué pasa y qué hacer (`StateNotice`): sin audios (con
 * lo que le pase quien la usa: en «Audios», ir a «Transcribir»), sin
 * resultados («Quitar filtros») y error al cargar («Reintentar»).
 *
 * La usan «Audios» (con filtros) y una carpeta de «Casos» (sus audios).
 *
 * No hace: no decide los filtros (los recibe).
 */
import type { CSSProperties, ReactNode } from 'react';

import { useAudioList } from '../../hooks/useAudios';
import { useCases } from '../../hooks/useCases';
import type { Audio, AudioFilters, InterestLabel } from '../../services/audios';
import type { AudioStage } from '../../services/events';
import { useLiveStore } from '../../store/live';
import {
  beadStyle,
  INTEREST_TONE,
  interestChipText,
  interestLabelFor,
  isReanalyzing,
} from '../../ui/analysis';
import {
  formatSeconds,
  isActive,
  miniWave,
  shownStatus,
  STATUS_TONE,
  statusLabel,
} from '../../ui/audios';
import { formatMexicoCity } from '../../ui/dates';
import { CATEGORY_COLOR } from '../../ui/insight';
import { audioHref } from '../../ui/route';
import {
  ANALYSIS_TEXTS,
  AUDIO_TEXTS,
  AUDIOS_PAGE_TEXTS,
  COMMON_TEXTS,
  INSIGHT_TEXTS,
} from '../../ui/texts';
import { StateNotice } from '../StateNotice';
import { HudButton } from '../ui/HudButton';
import { HudChip } from '../ui/HudChip';
import { Icon } from '../ui/Icon';
import { AudioSkeleton } from './AudioSkeleton';

/** Cuántas barras se encienden en cada valoración (de tres, como en `VerdictCard`). */
const LIT_BARS: Readonly<Record<InterestLabel, number>> = { none: 0, low: 1, medium: 2, high: 3 };
const BARS = [0, 1, 2] as const;
/** Los renglones entran uno tras otro solo en la primera página (luego sería esperar de más). */
const STAGGERED_ROWS = 12;
/** Rayitas de la mini onda de cada renglón (las de la maqueta). */
const MINI_WAVE_BARS = 26;
const PERCENT = 100;

/** Los temas del audio: una cuenta de color por tema, con sus nombres para el lector de pantalla. */
function TopicBeads({ audio }: { audio: Audio }) {
  if (audio.topics.length === 0) return null;
  const names = audio.topics.map((topic) => topic.name);
  const label = AUDIOS_PAGE_TEXTS.topicsOf(names);
  return (
    <span className="tr-cuentas tr-fila-temas" title={label}>
      {audio.topics.map((topic) => (
        <span
          key={`${String(topic.topicId)}-${topic.name}`}
          aria-hidden="true"
          className="color-3d"
          style={beadStyle(topic.color)}
        />
      ))}
      <span className="sr-only">{label}</span>
    </span>
  );
}

/**
 * La valoración del análisis: tres barras, la palabra («Alta») y la cuenta
 * de color de su categoría (la categoría en palabras, en el `title` y para
 * el lector de pantalla). Nada si no hay análisis.
 */
function Valuation({ audio }: { audio: Audio }) {
  if (audio.aiLevel === null) return null;
  const word = INSIGHT_TEXTS.aiLevels[audio.aiLevel];
  const valuation = INSIGHT_TEXTS.aiLevelChip(word);
  const category = audio.category === null ? '' : INSIGHT_TEXTS.categories[audio.category];
  const lit = LIT_BARS[audio.aiLevel];
  return (
    <span
      className="tr-fila-valor"
      title={category ? INSIGHT_TEXTS.listValuation(category, valuation) : valuation}
    >
      <span aria-hidden="true" className="tr-fila-barras">
        {BARS.map((bar) => (
          <i
            key={bar}
            className={bar < lit ? 'on' : undefined}
            style={{ '--i': bar } as CSSProperties}
          />
        ))}
      </span>
      <span aria-hidden="true" className="tr-fila-palabra">
        {word}
      </span>
      {audio.category !== null && (
        <span
          aria-hidden="true"
          className="color-3d"
          style={beadStyle(CATEGORY_COLOR[audio.category])}
        />
      )}
      <span className="sr-only">{category ? `${valuation} · ${category}` : valuation}</span>
    </span>
  );
}

/**
 * Lo de la derecha: la valoración y, si encontró algo, el nivel del
 * diccionario; «Analizando…» mientras se vuelve a analizar.
 */
function Verdict({ audio, live }: { audio: Audio; live: AudioStage | undefined }) {
  if (isReanalyzing(audio, live)) {
    return (
      <HudChip tone="cyan" live>
        {ANALYSIS_TEXTS.analyzing}
      </HudChip>
    );
  }
  const label =
    audio.interestLevel === null
      ? null
      : (audio.interestLabel ?? interestLabelFor(audio.interestLevel));
  return (
    <>
      <Valuation audio={audio} />
      {label !== null && label !== 'none' && audio.interestLevel !== null && (
        <span className="tr-fila-diccionario" title={AUDIOS_PAGE_TEXTS.dictionaryLevel}>
          <HudChip tone={INTEREST_TONE[label]}>
            {interestChipText(label, audio.interestLevel)}
          </HudChip>
        </span>
      )}
    </>
  );
}

interface AudioTableProps {
  filters: AudioFilters;
  /** Con la carpeta de cada audio (en una carpeta sobra). */
  showFolder?: boolean;
  /** Qué decir si no hay ninguno. */
  emptyText: string;
  /** Si hay filtros puestos: quitarlos (sin filtros que quitar, no se ofrece). */
  onClearFilters?: () => void;
  /** Sin audios y sin filtros: qué hacer (F8) y con qué (un botón o enlace). */
  emptyHint?: string;
  emptyAction?: ReactNode;
}

export function AudioTable({
  filters,
  showFolder = true,
  emptyText,
  onClearFilters,
  emptyHint,
  emptyAction,
}: AudioTableProps) {
  const list = useAudioList(filters);
  const folders = useCases();
  const stages = useLiveStore((state) => state.stages);
  const audios = list.data?.pages.flatMap((page) => page.items) ?? [];
  const folderName = (caseId: number | null) =>
    caseId === null
      ? AUDIO_TEXTS.noFolder
      : (folders.data?.find((folder) => folder.id === caseId)?.name ?? '—');
  // Quién lo subió sobra si solo se ven los propios.
  const showOwner = !filters.mine;

  if (list.isPending) return <AudioSkeleton kind="table" />;
  if (list.error) {
    return (
      <StateNotice
        icon="warning"
        tone="error"
        title={AUDIOS_PAGE_TEXTS.loadFailed}
        body={`${list.error.message} ${AUDIOS_PAGE_TEXTS.loadFailedHint}`}
        action={
          <HudButton
            size="sm"
            variant="ghost"
            className="tr-btn"
            onClick={() => {
              void list.refetch();
            }}
          >
            <Icon name="refresh" />
            {AUDIOS_PAGE_TEXTS.retryLoad}
          </HudButton>
        }
      />
    );
  }
  if (audios.length === 0 && onClearFilters) {
    return (
      <StateNotice
        icon="search_off"
        title={emptyText}
        body={AUDIOS_PAGE_TEXTS.emptyHint}
        action={
          <HudButton size="sm" variant="ghost" className="tr-btn" onClick={onClearFilters}>
            {AUDIOS_PAGE_TEXTS.clearFilters}
          </HudButton>
        }
      />
    );
  }
  if (audios.length === 0) {
    return (
      <StateNotice icon="library_music" title={emptyText} body={emptyHint} action={emptyAction} />
    );
  }

  return (
    <>
      <ul className="tr-filas" aria-label={AUDIOS_PAGE_TEXTS.listLabel}>
        {audios.map((audio, index) => {
          const status = shownStatus(audio.status, stages[audio.id]);
          const title = audio.subject || audio.name;
          return (
            <li
              key={audio.id}
              className="tr-fila"
              data-nivel={audio.aiLevel ?? 'sin'}
              data-estado={status}
              style={{ '--n': Math.min(index, STAGGERED_ROWS) } as CSSProperties}
            >
              <div className="tr-fila-cuerpo">
                <a className="tr-fila-titulo" href={audioHref(audio.id)} title={title}>
                  {title}
                </a>
                <p className="tr-fila-meta">
                  {audio.subject && (
                    <span className="tr-fila-archivo" title={audio.name}>
                      {audio.name}
                    </span>
                  )}
                  {showFolder && (
                    <span className="tr-fila-dato tr-fila-carpeta">{folderName(audio.caseId)}</span>
                  )}
                  {showOwner && <span className="tr-fila-dato">{audio.ownerName}</span>}
                  <TopicBeads audio={audio} />
                </p>
                {status === 'failed' && audio.error && (
                  <small className="tr-tabla-motivo">{audio.error}</small>
                )}
              </div>
              <span aria-hidden="true" className="tr-fila-onda">
                {miniWave(audio.id, MINI_WAVE_BARS).map((height, bar) => (
                  <i
                    // Las rayitas no cambian de lugar: su posición es su llave.
                    key={bar}
                    style={{ '--h': Math.round(height * PERCENT), '--k': bar } as CSSProperties}
                  />
                ))}
              </span>
              <div className="tr-fila-lado">
                {status !== 'done' && (
                  <HudChip tone={STATUS_TONE[status]} live={isActive(status)}>
                    {statusLabel(status)}
                  </HudChip>
                )}
                <Verdict audio={audio} live={stages[audio.id]} />
              </div>
              {/* La duración y la fecha, en columnas parejas a la derecha (F8). */}
              <p className="tr-fila-cuando">
                <span className="tr-fila-num">{formatSeconds(audio.durationSeconds)}</span>
                <span className="tr-fila-fecha">{formatMexicoCity(audio.createdAt)}</span>
              </p>
              <Icon name="chevron_right" className="tr-fila-flecha" />
            </li>
          );
        })}
      </ul>
      {list.hasNextPage && (
        <div className="tr-mas">
          <HudButton
            size="sm"
            disabled={list.isFetchingNextPage}
            onClick={() => {
              void list.fetchNextPage();
            }}
          >
            {list.isFetchingNextPage ? COMMON_TEXTS.loading : COMMON_TEXTS.loadMore}
          </HudButton>
        </div>
      )}
    </>
  );
}
