/**
 * «Diccionario» (F4; maqueta aprobada el 09/12/2026): los temas a la
 * izquierda, cada uno con su color y cuántas palabras tiene, en grupos («Del
 * equipo», «Mis temas» y, al superusuario, «De otras personas»); a la
 * derecha, el tema elegido con sus palabras (`TopicPanel`). Arriba, «Nuevo
 * tema».
 *
 * Después de cambiar lo que se busca (agregar, editar, borrar o pasar al
 * equipo una palabra; editar o borrar un tema) se avisa y se ofrece «Volver
 * a analizar mis audios» (al superusuario, «todos los audios»): los audios
 * de antes no cambian solos.
 *
 * En una columna (celular, tableta) los temas van arriba: al elegir uno, la
 * página baja a sus palabras.
 *
 * Desde la F9 (ADR-0014; maqueta `docs/maqueta/rediseno-f9.html`): la
 * portada sobre el piso de ondas con cuántos temas y palabras hay, la
 * bandeja «Claves sugeridas» (`SuggestionsTray`) y, por cada palabra, en
 * cuántos audios salió.
 *
 * No hace: no busca las palabras en los audios (el servidor, al analizar).
 */
import { type CSSProperties, useMemo, useRef, useState } from 'react';

import { useAnalyzeAll } from '../../hooks/useAudios';
import { useDictionary, useDictionaryInsights } from '../../hooks/useDictionary';
import type { Keyword, Topic } from '../../services/dictionary';
import { topicStyle } from '../../ui/analysis';
import { pickTopic, topicGroups, usageIndex, usageOf } from '../../ui/dictionary';
import { COMMON_TEXTS, DICTIONARY_TEXTS, SECTION_TEXTS } from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { HudChip } from '../ui/HudChip';
import { HudPanel } from '../ui/HudPanel';
import { Icon } from '../ui/Icon';
import { CountUp } from '../ui/CountUp';
import { SectionCover } from '../ui/SectionCover';
import { SectionHeading } from '../ui/SectionHeading';
import { TopicDialog } from './DictionaryDialogs';
import { SuggestionsTray } from './SuggestionsTray';
import { type DictionaryNotice, TopicPanel } from './TopicPanel';

/** Hasta este ancho los temas y sus palabras van en una columna (`.tr-dict` en transcriptor.css). */
const ONE_COLUMN_QUERY = '(max-width: 999px)';

/** Un grupo de temas con su rótulo. */
function TopicGroup({
  title,
  topics,
  selectedId,
  onSelect,
}: {
  title: string;
  topics: readonly Topic[];
  selectedId: number | undefined;
  onSelect: (id: number) => void;
}) {
  if (topics.length === 0) return null;
  return (
    <div className="tr-dict-grupo">
      <p className="hud-kicker tr-dict-grupo-titulo">{title}</p>
      <ul>
        {topics.map((topic) => (
          <li key={topic.id}>
            <button
              type="button"
              className="hud-row tr-dict-topic"
              style={topicStyle(topic.color)}
              aria-current={topic.id === selectedId ? 'true' : undefined}
              onClick={() => {
                onSelect(topic.id);
              }}
            >
              <span aria-hidden="true" className="color-3d" />
              <b>{topic.name}</b>
              <HudChip tone="slate">{DICTIONARY_TEXTS.topicWords(topic.keywords.length)}</HudChip>
              <Icon name="chevron_right" className="hud-row-arrow" />
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function DictionaryPage() {
  const dictionary = useDictionary();
  const insights = useDictionaryInsights();
  const analyzeAll = useAnalyzeAll();
  const detailRef = useRef<HTMLDivElement>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [dialog, setDialog] = useState<'create' | 'edit' | null>(null);
  const [notice, setNotice] = useState<DictionaryNotice | null>(null);

  const data = dictionary.data;
  const topic = data ? pickTopic(data.topics, selectedId) : null;
  const groups = topicGroups(data?.topics ?? []);
  const everyone = data?.canEditShared === true;
  const wordCount = (data?.topics ?? []).reduce((sum, item) => sum + item.keywords.length, 0);
  // Mientras llega (o si falla) no se dice «sin salir»: no se sabe.
  const usage = insights.data?.usage;
  const countUsage = useMemo(() => {
    if (!usage) return null;
    const index = usageIndex(usage);
    return (keyword: Keyword) => usageOf(index, keyword);
  }, [usage]);

  const select = (id: number) => {
    setSelectedId(id);
    // En una columna, las palabras quedan debajo de la lista: se baja a ellas.
    const detail = detailRef.current;
    if (detail && typeof detail.scrollIntoView === 'function') {
      if (window.matchMedia(ONE_COLUMN_QUERY).matches) {
        const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        detail.scrollIntoView({ block: 'start', behavior: reduce ? 'auto' : 'smooth' });
      }
    }
  };
  const showNotice = (next: DictionaryNotice) => {
    analyzeAll.reset();
    setNotice(next);
  };
  const reanalyzeAll = () => {
    analyzeAll.mutate(undefined, {
      onSuccess: (result) => {
        setNotice({ text: DICTIONARY_TEXTS.reanalyzeDone(result.count), tone: 'ok', offer: false });
      },
    });
  };

  return (
    <div className="tr-page seccion-tactil">
      <SectionCover className="tr-head hud-reveal">
        <SectionHeading
          kicker={COMMON_TEXTS.kicker}
          title={SECTION_TEXTS.diccionario.title}
          description={SECTION_TEXTS.diccionario.description}
          actions={
            <HudButton
              variant="solid"
              className="tr-btn"
              disabled={!data}
              onClick={() => {
                setDialog('create');
              }}
            >
              <Icon name="add" />
              {DICTIONARY_TEXTS.newTopic}
            </HudButton>
          }
        />
        {data && (
          <p className="f9-portada-cifras">
            <span>
              <CountUp value={data.topics.length} />
              <span className="f9-etq">{DICTIONARY_TEXTS.topicsNoun(data.topics.length)}</span>
            </span>
            <span>
              <CountUp value={wordCount} />
              <span className="f9-etq">{DICTIONARY_TEXTS.wordsNoun(wordCount)}</span>
            </span>
          </p>
        )}
      </SectionCover>

      {notice && (
        <div
          role="status"
          className={`tr-banner tr-dict-aviso ${notice.tone === 'error' ? 'tr-banner--falla' : ''}`}
        >
          <Icon name={notice.tone === 'error' ? 'warning' : 'check_circle'} />
          <div className="tr-dict-aviso-texto">
            <span>{notice.text}</span>
            {notice.offer && (
              <span className="tr-dict-aviso-oferta">
                <span>{DICTIONARY_TEXTS.reanalyzeOffer}</span>
                <HudButton
                  size="sm"
                  className="tr-btn"
                  disabled={analyzeAll.isPending}
                  onClick={reanalyzeAll}
                >
                  <Icon name="refresh" />
                  {analyzeAll.isPending
                    ? DICTIONARY_TEXTS.reanalyzing
                    : everyone
                      ? DICTIONARY_TEXTS.reanalyzeAll
                      : DICTIONARY_TEXTS.reanalyzeMine}
                </HudButton>
              </span>
            )}
            {analyzeAll.error && <span className="tr-error">{analyzeAll.error.message}</span>}
          </div>
          <button
            type="button"
            className="hud-icon-btn"
            aria-label={DICTIONARY_TEXTS.dismiss}
            title={DICTIONARY_TEXTS.dismiss}
            onClick={() => {
              setNotice(null);
            }}
          >
            <Icon name="close" />
          </button>
        </div>
      )}

      {dictionary.isPending && <p className="hud-empty">{COMMON_TEXTS.loading}</p>}
      {dictionary.error && !data && (
        <p role="alert" className="hud-empty tr-error">
          {dictionary.error.message}
        </p>
      )}
      {data && insights.data && (
        <SuggestionsTray
          suggestions={insights.data.suggestions}
          dictionary={data}
          onNotice={showNotice}
        />
      )}
      {data && (
        <div className="tr-dict">
          <HudPanel className="tr-dict-temas hud-reveal" style={{ '--i': 1 } as CSSProperties}>
            <div className="hud-section-head">
              <span className="hud-section-title">{DICTIONARY_TEXTS.topicsTitle}</span>
            </div>
            {data.topics.length === 0 ? (
              <p className="tr-tabla-nota">{DICTIONARY_TEXTS.empty}</p>
            ) : (
              <nav className="tr-dict-lista" aria-label={DICTIONARY_TEXTS.topicsTitle}>
                <TopicGroup
                  title={DICTIONARY_TEXTS.groups.shared}
                  topics={groups.shared}
                  selectedId={topic?.id}
                  onSelect={select}
                />
                <TopicGroup
                  title={DICTIONARY_TEXTS.groups.mine}
                  topics={groups.mine}
                  selectedId={topic?.id}
                  onSelect={select}
                />
                <TopicGroup
                  title={DICTIONARY_TEXTS.groups.others}
                  topics={groups.others}
                  selectedId={topic?.id}
                  onSelect={select}
                />
              </nav>
            )}
          </HudPanel>
          <div ref={detailRef} className="tr-dict-detalle">
            {topic && (
              <TopicPanel
                key={topic.id}
                topic={topic}
                dictionary={data}
                usageOf={countUsage}
                onEditTopic={() => {
                  setDialog('edit');
                }}
                onNotice={showNotice}
              />
            )}
          </div>
        </div>
      )}

      {data && dialog === 'create' && (
        <TopicDialog
          colors={data.colors}
          canEditShared={data.canEditShared}
          onClose={() => {
            setDialog(null);
          }}
          onSaved={(saved) => {
            setSelectedId(saved.id);
            showNotice({ text: DICTIONARY_TEXTS.topicSaved(saved.name), tone: 'ok', offer: false });
          }}
        />
      )}
      {data && topic && dialog === 'edit' && (
        <TopicDialog
          topic={topic}
          colors={data.colors}
          canEditShared={data.canEditShared}
          onClose={() => {
            setDialog(null);
          }}
          onSaved={(saved) => {
            showNotice({ text: DICTIONARY_TEXTS.topicSaved(saved.name), tone: 'ok', offer: true });
          }}
          onDeleted={(name) => {
            setSelectedId(null);
            showNotice({ text: DICTIONARY_TEXTS.topicDeleted(name), tone: 'ok', offer: true });
          }}
        />
      )}
    </div>
  );
}
