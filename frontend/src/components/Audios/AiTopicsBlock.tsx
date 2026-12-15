/**
 * «Temas para la fiscalía» (F7): lo que la IA encontró de interés, aparte de
 * lo que salió del diccionario. Cada tema lleva el color de su categoría, lo
 * que se dijo, qué significa, de qué categoría es, quién lo dijo, la cita
 * (está tal cual en el texto: el servidor descarta las que no), qué tan
 * segura está la IA (tres rayitas) y su tiempo. Tocar uno lleva el audio y
 * el texto a ese momento (`onJump`).
 *
 * Lo usa `AnalysisPanel`. No hace: no decide qué es de interés ni mueve el
 * reproductor.
 */
import { type CSSProperties, useId } from 'react';

import type { AiTopic, Confidence as ConfidenceLevel } from '../../services/audios';
import { formatSeconds } from '../../ui/audios';
import { categoryStyle } from '../../ui/insight';
import { INSIGHT_TEXTS } from '../../ui/texts';
import { AiBadge } from './AiBadge';

/**
 * Qué tan segura está la IA: tres rayitas (una, dos o tres encendidas), con
 * su texto para lectores de pantalla.
 */
export function Confidence({ level, id }: { level: ConfidenceLevel; id?: string }) {
  return (
    <span className="tr-conf" data-level={level} title={INSIGHT_TEXTS.confidence[level]}>
      <i />
      <i />
      <i />
      <span id={id} className="sr-only">
        {INSIGHT_TEXTS.confidence[level]}
      </span>
    </span>
  );
}

/**
 * Un tema: su botón entero lleva al momento de la cita. Su nombre accesible es
 * corto («Ir a «el pollo» en 1:15»); el significado, la categoría, quién lo
 * dijo, la cita y la confianza van en su descripción (`aria-describedby`),
 * porque `aria-label` tapa todo lo que el botón lleva adentro.
 */
function TopicRow({
  topic,
  index,
  speaker,
  onJump,
}: {
  topic: AiTopic;
  index: number;
  speaker: string;
  onJump: (segment: number, seconds: number) => void;
}) {
  const confidenceId = useId();
  const detailId = useId();
  const quoteId = useId();
  const time = formatSeconds(topic.evidence.seconds);
  const detail = [topic.meaning, INSIGHT_TEXTS.categories[topic.category], speaker]
    .filter((part) => part !== '')
    .join(' · ');
  return (
    <li>
      <button
        type="button"
        className="hud-row tr-find tr-ai-tema"
        style={{ ...categoryStyle(topic.category), '--i': index } as CSSProperties}
        aria-label={INSIGHT_TEXTS.topicGo(topic.term, time)}
        aria-describedby={[
          detail ? detailId : '',
          topic.evidence.quote ? quoteId : '',
          confidenceId,
        ]
          .filter((id) => id !== '')
          .join(' ')}
        onClick={() => {
          onJump(topic.evidence.segment, topic.evidence.seconds);
        }}
      >
        <span aria-hidden="true" className="color-3d" />
        <span className="tr-find-text">
          <b>{topic.term}</b>
          {detail && <small id={detailId}>{detail}</small>}
          {topic.evidence.quote && (
            <q id={quoteId} className="tr-cita">
              {topic.evidence.quote}
            </q>
          )}
        </span>
        <Confidence level={topic.confidence} id={confidenceId} />
        <span className="tr-find-time">{time}</span>
      </button>
    </li>
  );
}

interface AiTopicsBlockProps {
  topics: readonly AiTopic[];
  /** Quién dijo el renglón: «A · Quien llama» (`speakerTitle`). */
  speakersBySegment: (segment: number) => string;
  onJump: (segment: number, seconds: number) => void;
}

export function AiTopicsBlock({ topics, speakersBySegment, onJump }: AiTopicsBlockProps) {
  return (
    <div className="tr-side-block tr-side-block--lista">
      <p className="hud-kicker tr-side-kicker">
        {INSIGHT_TEXTS.topicsTitle} <AiBadge />
      </p>
      {topics.length === 0 ? (
        <p className="tr-summary-note">{INSIGHT_TEXTS.topicsEmpty}</p>
      ) : (
        <ul className="tr-finds tr-ai-temas" aria-label={INSIGHT_TEXTS.topicsLabel}>
          {topics.map((topic, index) => (
            <TopicRow
              // Los temas no cambian de orden: su posición es su llave.
              key={index}
              topic={topic}
              index={index}
              speaker={speakersBySegment(topic.evidence.segment)}
              onJump={onJump}
            />
          ))}
        </ul>
      )}
    </div>
  );
}
