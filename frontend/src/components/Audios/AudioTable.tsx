/**
 * La tabla de audios (maqueta aprobada el 09/12/2026, «Audios»): nombre,
 * fecha, duración, carpeta, quién lo subió, los temas que tocó (una cuenta
 * de color por tema), su nivel de interés («Alto · 82») y su estado (con el
 * motivo si falló), del más nuevo al más viejo, con «Cargar más» al final.
 *
 * En pantallas medianas (tableta) se esconden «Carpeta» y «Subió» (quedan
 * las columnas de la maqueta); en el celular quedan el nombre, el interés y
 * el estado (la fecha y lo demás se ven al abrir el audio).
 *
 * Tocar un renglón abre el audio (`#/audios/<id>`); el nombre es el enlace,
 * para llegar con el teclado. La etapa de los que siguen en la cola se
 * adelanta con los avisos en vivo (`shownStatus`); uno que se está volviendo
 * a analizar dice «Analizando…» en su interés.
 *
 * F7: bajo el nombre, el tema de la conversación que dio la IA (cortado a
 * un renglón; completo al pasar el ratón), y bajo el nivel, la valoración
 * del análisis («Valoración: Alta») con la cuenta de color de su categoría
 * (la categoría en palabras, al pasar el ratón y para el lector de
 * pantalla). Mientras carga, la silueta de la lista; si los filtros no
 * dejan nada, se dice y se ofrece «Quitar filtros» (`onClearFilters`).
 *
 * La usan «Audios» (con filtros) y una carpeta de «Casos» (sus audios).
 *
 * No hace: no decide los filtros (los recibe).
 */
import { useAudioList } from '../../hooks/useAudios';
import { useCases } from '../../hooks/useCases';
import type { Audio, AudioFilters } from '../../services/audios';
import type { AudioStage } from '../../services/events';
import { useLiveStore } from '../../store/live';
import {
  beadStyle,
  INTEREST_TONE,
  interestChipText,
  interestLabelFor,
  isReanalyzing,
} from '../../ui/analysis';
import { formatSeconds, isActive, shownStatus, STATUS_TONE, statusLabel } from '../../ui/audios';
import { formatMexicoCity } from '../../ui/dates';
import { CATEGORY_COLOR } from '../../ui/insight';
import { audioHref, goTo } from '../../ui/route';
import {
  ANALYSIS_TEXTS,
  AUDIO_TEXTS,
  AUDIOS_PAGE_TEXTS,
  COMMON_TEXTS,
  INSIGHT_TEXTS,
} from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { HudChip } from '../ui/HudChip';
import { Icon } from '../ui/Icon';
import { AudioSkeleton } from './AudioSkeleton';

/** Los temas del audio: una cuenta de color por tema, con sus nombres para el lector de pantalla. */
function TopicBeads({ audio }: { audio: Audio }) {
  if (audio.topics.length === 0) return <span className="tr-tabla-vacio">—</span>;
  const names = audio.topics.map((topic) => topic.name);
  const label = AUDIOS_PAGE_TEXTS.topicsOf(names);
  return (
    <span className="tr-cuentas" title={label}>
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
 * La valoración del análisis bajo el nivel: la cuenta de color de su
 * categoría y «Valoración: Alta» (la categoría en palabras, en el `title` y
 * para el lector de pantalla). Nada si no hay análisis de la IA.
 */
function ValuationLine({ audio }: { audio: Audio }) {
  if (audio.aiLevel === null) return null;
  const valuation = INSIGHT_TEXTS.aiLevelChip(INSIGHT_TEXTS.aiLevels[audio.aiLevel]);
  const category = audio.category === null ? '' : INSIGHT_TEXTS.categories[audio.category];
  return (
    <small
      className="tr-tabla-valoracion"
      title={category ? INSIGHT_TEXTS.listValuation(category, valuation) : valuation}
    >
      {audio.category !== null && (
        <span
          aria-hidden="true"
          className="color-3d"
          style={beadStyle(CATEGORY_COLOR[audio.category])}
        />
      )}
      {valuation}
      {category && <span className="sr-only">{` · ${category}`}</span>}
    </small>
  );
}

/**
 * El nivel de interés: «Alto · 82», «Sin hallazgos», «Analizando…» o una
 * raya; debajo, la valoración del análisis (`ValuationLine`).
 */
function InterestCell({ audio, live }: { audio: Audio; live: AudioStage | undefined }) {
  if (isReanalyzing(audio, live)) {
    return (
      <HudChip tone="cyan" live>
        {ANALYSIS_TEXTS.analyzing}
      </HudChip>
    );
  }
  if (audio.interestLevel === null) return <span className="tr-tabla-vacio">—</span>;
  const label = audio.interestLabel ?? interestLabelFor(audio.interestLevel);
  return (
    <>
      <HudChip tone={INTEREST_TONE[label]}>{interestChipText(label, audio.interestLevel)}</HudChip>
      <ValuationLine audio={audio} />
    </>
  );
}

interface AudioTableProps {
  filters: AudioFilters;
  /** Con la columna «Carpeta» (en una carpeta sobra). */
  showFolder?: boolean;
  /** Qué decir si no hay ninguno. */
  emptyText: string;
  /** Si hay filtros puestos: quitarlos (sin filtros que quitar, no se ofrece). */
  onClearFilters?: () => void;
}

export function AudioTable({
  filters,
  showFolder = true,
  emptyText,
  onClearFilters,
}: AudioTableProps) {
  const list = useAudioList(filters);
  const folders = useCases();
  const stages = useLiveStore((state) => state.stages);
  const audios = list.data?.pages.flatMap((page) => page.items) ?? [];
  const folderName = (caseId: number | null) =>
    caseId === null
      ? AUDIO_TEXTS.noFolder
      : (folders.data?.find((folder) => folder.id === caseId)?.name ?? '—');
  // «Subió» sobra si solo se ven los propios.
  const showOwner = !filters.mine;

  if (list.isPending) return <AudioSkeleton kind="table" />;
  if (list.error) {
    return (
      <p role="alert" className="tr-tabla-nota tr-error">
        {list.error.message}
      </p>
    );
  }
  if (audios.length === 0 && onClearFilters) {
    return (
      <div className="tr-tabla-nota tr-sin-resultados">
        <Icon name="search_off" />
        <p>{emptyText}</p>
        <HudButton size="sm" variant="ghost" className="tr-btn" onClick={onClearFilters}>
          {AUDIOS_PAGE_TEXTS.clearFilters}
        </HudButton>
      </div>
    );
  }
  if (audios.length === 0) return <p className="tr-tabla-nota">{emptyText}</p>;

  return (
    <>
      <div className="tr-table-wrap">
        <table className="hud-table tr-tabla">
          <thead>
            <tr>
              <th scope="col">{AUDIOS_PAGE_TEXTS.columns.name}</th>
              <th scope="col" className="tr-col-opcional">
                {AUDIOS_PAGE_TEXTS.columns.date}
              </th>
              <th scope="col" className="tr-col-opcional">
                {AUDIOS_PAGE_TEXTS.columns.duration}
              </th>
              {showFolder && (
                <th scope="col" className="tr-col-opcional tr-col-amplia">
                  {AUDIOS_PAGE_TEXTS.columns.folder}
                </th>
              )}
              {showOwner && (
                <th scope="col" className="tr-col-opcional tr-col-amplia">
                  {AUDIOS_PAGE_TEXTS.columns.owner}
                </th>
              )}
              <th scope="col" className="tr-col-opcional">
                {AUDIOS_PAGE_TEXTS.columns.topics}
              </th>
              <th scope="col">{AUDIOS_PAGE_TEXTS.columns.interest}</th>
              <th scope="col">{AUDIOS_PAGE_TEXTS.columns.status}</th>
            </tr>
          </thead>
          <tbody>
            {audios.map((audio) => {
              const status = shownStatus(audio.status, stages[audio.id]);
              return (
                <tr
                  key={audio.id}
                  className="hud-trow"
                  onClick={(event) => {
                    // El enlace ya lleva al audio; el resto del renglón también.
                    if (!(event.target instanceof HTMLAnchorElement)) goTo(audioHref(audio.id));
                  }}
                >
                  <td className="tr-tabla-nombre">
                    <a href={audioHref(audio.id)} title={audio.name}>
                      {audio.name}
                    </a>
                    {audio.subject && (
                      <small className="tr-tabla-tema" title={audio.subject}>
                        {audio.subject}
                      </small>
                    )}
                  </td>
                  <td className="tr-col-opcional tr-tabla-fecha">
                    {formatMexicoCity(audio.createdAt)}
                  </td>
                  <td className="tr-col-opcional tr-tabla-num">
                    {formatSeconds(audio.durationSeconds)}
                  </td>
                  {showFolder && (
                    <td className="tr-col-opcional tr-col-amplia tr-tabla-carpeta">
                      {folderName(audio.caseId)}
                    </td>
                  )}
                  {showOwner && (
                    <td className="tr-col-opcional tr-col-amplia">{audio.ownerName}</td>
                  )}
                  <td className="tr-col-opcional">
                    <TopicBeads audio={audio} />
                  </td>
                  <td>
                    <InterestCell audio={audio} live={stages[audio.id]} />
                  </td>
                  <td>
                    <HudChip tone={STATUS_TONE[status]} live={isActive(status)}>
                      {statusLabel(status)}
                    </HudChip>
                    {status === 'failed' && audio.error && (
                      <small className="tr-tabla-motivo">{audio.error}</small>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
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
