/**
 * El tema elegido del «Diccionario» (maqueta aprobada el 09/12/2026): su
 * nombre con su color, qué es (del equipo, personal o de otra persona),
 * «Editar tema» a quien puede, el formulario para agregar y la tabla de sus
 * palabras (palabra, significado, tipo, quién la agregó y lo que se le puede
 * hacer: editar, pasar al equipo y borrar).
 *
 * En un tema del equipo se filtra «Todas · Del equipo · Mis claves» (al
 * superusuario, «Personales»: ve las de todos). Las personales llevan su
 * marca junto a la palabra.
 *
 * Lo usa `DictionaryPage`. No hace: no vuelve a analizar (avisa con
 * `onNotice` y la página lo ofrece).
 */
import { type CSSProperties, useId, useState } from 'react';

import { useDeleteKeyword, useShareKeyword } from '../../hooks/useDictionary';
import type { Dictionary, Keyword, Topic } from '../../services/dictionary';
import { topicStyle } from '../../ui/analysis';
import {
  addedByText,
  canAddShared,
  canAddTo,
  filterKeywords,
  type KeywordFilter,
  topicKind,
} from '../../ui/dictionary';
import { DICTIONARY_TEXTS } from '../../ui/texts';
import { ConfirmDelete } from '../ConfirmDelete';
import { HudChip } from '../ui/HudChip';
import { HudPanel } from '../ui/HudPanel';
import { HudSegmented } from '../ui/HudSegmented';
import { Icon } from '../ui/Icon';
import { KeywordDialog, RowAction } from './DictionaryDialogs';
import { KeywordForm } from './KeywordForm';

/** Un aviso para la página: qué pasó y si se ofrece volver a analizar. */
export interface DictionaryNotice {
  text: string;
  tone: 'ok' | 'error';
  /** Cambió lo que se busca: se ofrece «Volver a analizar». */
  offer: boolean;
}

interface KeywordRowProps {
  keyword: Keyword;
  /** El tema es del equipo (en uno personal, todas son personales: no se marca). */
  inSharedTopic: boolean;
  onEdit: (keyword: Keyword) => void;
  onNotice: (notice: DictionaryNotice) => void;
}

function KeywordRow({ keyword, inSharedTopic, onEdit, onNotice }: KeywordRowProps) {
  const remove = useDeleteKeyword();
  const share = useShareKeyword();
  const busy = remove.isPending || share.isPending;
  const failed = (error: Error) => {
    onNotice({ text: error.message, tone: 'error', offer: false });
  };
  return (
    <tr>
      <td className="tr-term">
        {keyword.term}
        {inSharedTopic && !keyword.shared && (
          <HudChip tone="slate" className="tr-clave-personal">
            {DICTIONARY_TEXTS.personal}
          </HudChip>
        )}
      </td>
      <td className="tr-clave-significa">{keyword.meaning || '—'}</td>
      <td className="tr-col-opcional tr-kind">{DICTIONARY_TEXTS.kinds[keyword.kind]}</td>
      <td className="tr-col-opcional tr-clave-quien">{addedByText(keyword)}</td>
      <td className="tr-clave-acciones">
        <div className="tr-clave-botones">
          {keyword.canEdit && (
            <RowAction
              icon="edit"
              label={DICTIONARY_TEXTS.editLabel(keyword.term)}
              title={DICTIONARY_TEXTS.edit}
              disabled={busy}
              onClick={() => {
                onEdit(keyword);
              }}
            />
          )}
          {keyword.canShare && (
            <RowAction
              icon="share"
              label={DICTIONARY_TEXTS.shareLabel(keyword.term)}
              title={DICTIONARY_TEXTS.share}
              disabled={busy}
              onClick={() => {
                share.mutate(keyword.id, {
                  onSuccess: () => {
                    onNotice({
                      text: DICTIONARY_TEXTS.sharedDone(keyword.term),
                      tone: 'ok',
                      offer: true,
                    });
                  },
                  onError: failed,
                });
              }}
            />
          )}
          {keyword.canEdit && (
            <ConfirmDelete
              what={DICTIONARY_TEXTS.deleteWhat(keyword.term)}
              label={DICTIONARY_TEXTS.deleteLabel}
              verb={DICTIONARY_TEXTS.deleteVerb}
              icon={<Icon name="delete" />}
              busy={busy}
              onConfirm={() => {
                remove.mutate(keyword.id, {
                  onSuccess: () => {
                    onNotice({
                      text: DICTIONARY_TEXTS.deleted(keyword.term),
                      tone: 'ok',
                      offer: true,
                    });
                  },
                  onError: failed,
                });
              }}
            />
          )}
        </div>
      </td>
    </tr>
  );
}

interface TopicPanelProps {
  topic: Topic;
  dictionary: Dictionary;
  onEditTopic: () => void;
  onNotice: (notice: DictionaryNotice) => void;
}

export function TopicPanel({ topic, dictionary, onEditTopic, onNotice }: TopicPanelProps) {
  const titleId = useId();
  const [filter, setFilter] = useState<KeywordFilter>('all');
  const [editing, setEditing] = useState<Keyword | null>(null);
  const filterOptions: readonly { value: KeywordFilter; label: string }[] = [
    { value: 'all', label: DICTIONARY_TEXTS.filterAll },
    { value: 'shared', label: DICTIONARY_TEXTS.filterShared },
    {
      value: 'personal',
      label: dictionary.canEditShared
        ? DICTIONARY_TEXTS.filterPersonal
        : DICTIONARY_TEXTS.filterMine,
    },
  ];
  // El filtro solo tiene sentido donde hay de los dos: en un tema del equipo.
  const keywords = topic.shared ? filterKeywords(topic.keywords, filter) : topic.keywords;
  let banner: string | null = null;
  if (topic.shared && !dictionary.canEditShared) banner = DICTIONARY_TEXTS.sharedReadOnly;
  if (!topic.shared && !topic.mine) banner = DICTIONARY_TEXTS.othersReadOnly(topic.ownerName);

  return (
    <HudPanel
      className="tr-dict-panel hud-reveal"
      style={{ '--i': 2, ...topicStyle(topic.color) } as CSSProperties}
      scan
    >
      <section aria-labelledby={titleId}>
        <div className="hud-section-head tr-dict-head">
          <div className="tr-dict-titulo">
            <span aria-hidden="true" className="color-3d" />
            <h3 id={titleId} className="hud-section-title">
              {topic.name}
            </h3>
            <HudChip tone="slate">{topicKind(topic)}</HudChip>
            {topic.canEdit && (
              <button
                type="button"
                className="hud-icon-btn"
                aria-label={DICTIONARY_TEXTS.editTopicTitle}
                title={DICTIONARY_TEXTS.editTopic}
                onClick={onEditTopic}
              >
                <Icon name="edit" />
              </button>
            )}
          </div>
          {topic.shared && (
            <HudSegmented
              label={DICTIONARY_TEXTS.filterLabel}
              options={filterOptions}
              value={filter}
              onChange={setFilter}
            />
          )}
        </div>
        {banner && (
          <p className="tr-banner tr-dict-banner">
            <Icon name="visibility" />
            <span>{banner}</span>
          </p>
        )}
        {canAddTo(topic) && (
          <KeywordForm
            topic={topic}
            canShare={canAddShared(dictionary, topic)}
            onAdded={(keyword) => {
              onNotice({
                text: DICTIONARY_TEXTS.added(keyword.term, topic.name),
                tone: 'ok',
                offer: true,
              });
            }}
          />
        )}
        {keywords.length === 0 ? (
          <p className="tr-tabla-nota">
            {topic.keywords.length === 0
              ? DICTIONARY_TEXTS.noKeywords
              : DICTIONARY_TEXTS.noKeywordsFiltered}
          </p>
        ) : (
          <div className="tr-table-wrap">
            <table className="hud-table tr-tabla tr-claves">
              <thead>
                <tr>
                  <th scope="col">{DICTIONARY_TEXTS.columns.term}</th>
                  <th scope="col">{DICTIONARY_TEXTS.columns.meaning}</th>
                  <th scope="col" className="tr-col-opcional">
                    {DICTIONARY_TEXTS.columns.kind}
                  </th>
                  <th scope="col" className="tr-col-opcional">
                    {DICTIONARY_TEXTS.columns.addedBy}
                  </th>
                  <th scope="col">
                    <span className="sr-only">{DICTIONARY_TEXTS.columns.actions}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {keywords.map((keyword) => (
                  <KeywordRow
                    key={keyword.id}
                    keyword={keyword}
                    inSharedTopic={topic.shared}
                    onEdit={setEditing}
                    onNotice={onNotice}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {editing && (
        <KeywordDialog
          keyword={editing}
          onClose={() => {
            setEditing(null);
          }}
          onSaved={(saved) => {
            onNotice({ text: DICTIONARY_TEXTS.updated(saved.term), tone: 'ok', offer: true });
          }}
        />
      )}
    </HudPanel>
  );
}
