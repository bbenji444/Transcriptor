"""Resumen sin IA (``SUMMARIZER=extractive``, F4).

Arma el resumen con lo que ya se sabe: los temas que salieron con sus
palabras y los renglones con más hallazgos, citados con su hablante y su
segundo. No inventa nada ni sale de la máquina; es el respaldo cuando el
motor con IA no responde.

No hace: no busca palabras (llegan ya encontradas).
"""

from collections import Counter

from app.application.ports.summarizer import SummaryInput

# Cuántas palabras por tema y cuántos renglones se citan (decisión de la F4:
# lo que cabe en el panel «Resumen» de la maqueta sin desplazarse).
_TERMS_PER_TOPIC = 4
_QUOTES = 3
_SECONDS_PER_MINUTE = 60


def _clock(seconds: float) -> str:
    whole = int(seconds)
    return f"{whole // _SECONDS_PER_MINUTE:02d}:{whole % _SECONDS_PER_MINUTE:02d}"


class ExtractiveSummarizer:
    """Resumen hecho con los hallazgos, sin IA."""

    @property
    def name(self) -> str:
        """``extractivo``."""
        return "extractivo"

    async def summarize(self, source: SummaryInput) -> str:
        """Temas con sus palabras y los renglones con más hallazgos.

        Args:
            source: La transcripción y sus hallazgos.

        Returns:
            El resumen en texto plano.
        """
        speakers = sorted({s.speaker for s in source.segments})
        seconds = max((s.end for s in source.segments), default=0.0)
        opening = (
            f"Conversación de {len(speakers)} "
            f"{'hablante' if len(speakers) == 1 else 'hablantes'} ({_clock(seconds)})."
        )
        if not source.findings:
            return f"{opening} No se encontraron palabras del diccionario."
        terms: dict[int, list[str]] = {}
        for finding in source.findings:
            listed = terms.setdefault(finding.topic_id, [])
            if finding.term not in listed:
                listed.append(finding.term)
        topics = "; ".join(
            f"{source.topic_names.get(topic_id, 'Tema')} ("
            + ", ".join(f"«{t}»" for t in listed[:_TERMS_PER_TOPIC])
            + ")"
            for topic_id, listed in terms.items()
        )
        per_segment = Counter(f.segment for f in source.findings)
        chosen = sorted(
            (position for position, _ in per_segment.most_common(_QUOTES)),
        )
        quotes = " ".join(
            f"«{source.segments[p].text}» (hablante {source.segments[p].speaker}, "
            f"{_clock(source.segments[p].start)})."
            for p in chosen
            if p < len(source.segments)
        )
        return f"{opening} Toca: {topics}. Lo más relevante: {quotes}"
