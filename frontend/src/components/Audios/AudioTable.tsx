/**
 * La tabla de audios (maqueta aprobada el 09/12/2026, «Audios»): nombre,
 * fecha, duración, carpeta, quién lo subió y estado (con el motivo si
 * falló), del más nuevo al más viejo, con «Cargar más» al final.
 *
 * Tocar un renglón abre el audio (`#/audios/<id>`); el nombre es el enlace,
 * para llegar con el teclado. La etapa de los que siguen en la cola se
 * adelanta con los avisos en vivo (`shownStatus`).
 *
 * La usan «Audios» (con filtros) y una carpeta de «Casos» (sus audios).
 *
 * No hace: no decide los filtros (los recibe).
 */
import { useAudioList } from '../../hooks/useAudios';
import { useCases } from '../../hooks/useCases';
import type { AudioFilters } from '../../services/audios';
import { useLiveStore } from '../../store/live';
import { formatSeconds, isActive, shownStatus, STATUS_TONE, statusLabel } from '../../ui/audios';
import { formatMexicoCity } from '../../ui/dates';
import { audioHref, goTo } from '../../ui/route';
import { AUDIO_TEXTS, AUDIOS_PAGE_TEXTS, COMMON_TEXTS } from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { HudChip } from '../ui/HudChip';

interface AudioTableProps {
  filters: AudioFilters;
  /** Con la columna «Carpeta» (en una carpeta sobra). */
  showFolder?: boolean;
  /** Qué decir si no hay ninguno. */
  emptyText: string;
}

export function AudioTable({ filters, showFolder = true, emptyText }: AudioTableProps) {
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

  if (list.isPending) return <p className="tr-tabla-nota">{COMMON_TEXTS.loading}</p>;
  if (list.error) {
    return (
      <p role="alert" className="tr-tabla-nota tr-error">
        {list.error.message}
      </p>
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
              <th scope="col">{AUDIOS_PAGE_TEXTS.columns.date}</th>
              <th scope="col" className="tr-col-opcional">
                {AUDIOS_PAGE_TEXTS.columns.duration}
              </th>
              {showFolder && (
                <th scope="col" className="tr-col-opcional">
                  {AUDIOS_PAGE_TEXTS.columns.folder}
                </th>
              )}
              {showOwner && (
                <th scope="col" className="tr-col-opcional">
                  {AUDIOS_PAGE_TEXTS.columns.owner}
                </th>
              )}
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
                  </td>
                  <td className="tr-tabla-fecha">{formatMexicoCity(audio.createdAt)}</td>
                  <td className="tr-col-opcional tr-tabla-num">
                    {formatSeconds(audio.durationSeconds)}
                  </td>
                  {showFolder && (
                    <td className="tr-col-opcional tr-tabla-carpeta">{folderName(audio.caseId)}</td>
                  )}
                  {showOwner && <td className="tr-col-opcional">{audio.ownerName}</td>}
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
