/**
 * La marca «IA» (F7): va junto a todo lo que escribió la IA (el tema de la
 * conversación, los temas para la fiscalía y las posibles claves) y, al
 * pasar el ratón, recuerda que hay que revisarlo contra el audio.
 *
 * La usan `SubjectCard`, `AiTopicsBlock` y `CodeSuggestionsBlock`. No hace:
 * no decide qué es de la IA (la pone quien la usa).
 */
import { INSIGHT_TEXTS } from '../../ui/texts';

export function AiBadge() {
  return (
    <span className="tr-ia" title={INSIGHT_TEXTS.aiBadgeTitle}>
      {INSIGHT_TEXTS.aiBadge}
    </span>
  );
}
