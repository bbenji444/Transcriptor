"""Unir dos renglones seguidos y separarlos (F8; ADR-0009): las reglas.

Datos sintéticos: una llamada donde la máquina partió una oración en dos.
"""

from datetime import UTC, datetime

import pytest

from app.domain.analysis import FindingView, InterestLabel
from app.domain.insight import (
    AiInsight,
    AiTopic,
    Confidence,
    ConversationSubject,
    CrimeCategory,
    Evidence,
    Mention,
    SpeakerProfile,
    SpeakerRole,
)
from app.domain.joining import (
    NotJoinedError,
    findings_after_join,
    findings_after_unjoin,
    insight_after_join,
    insight_after_unjoin,
    join_segments,
    joined_segments,
    unjoin_segment,
)
from app.domain.transcription import Doubt, ManualEdit, Segment

BEFORE = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
WHEN = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
HEAD = Segment("A", 0.0, 2.0, "Te veo en", (Doubt(3, 6, 0.4),))
NEXT = Segment("B", 2.0, 4.5, "la bodega.", (Doubt(3, 9, 0.3),))
THIRD = Segment("B", 4.5, 6.0, "¿A las cinco?")


def test_unir_junta_el_texto_los_tiempos_y_las_dudas() -> None:
    joined = join_segments(HEAD, NEXT, WHEN)

    assert joined.text == "Te veo en la bodega."
    # El hablante del primero; del inicio del primero al fin del segundo.
    assert (joined.speaker, joined.start, joined.end) == ("A", 0.0, 4.5)
    # Las dudas del segundo se recorren el largo del primero más el espacio.
    assert joined.doubts == (Doubt(3, 6, 0.4), Doubt(13, 19, 0.3))
    assert joined.text[13:19] == "bodega"
    assert joined.changed_at == WHEN
    # Sin corregir ninguno de los dos, el unido no cuenta como corregido.
    assert joined.edit is None
    assert len(joined.joins) == 1
    assert (joined.joins[0].head, joined.joins[0].absorbed) == (HEAD, NEXT)


def test_separar_regresa_los_dos_como_estaban() -> None:
    joined = join_segments(HEAD, NEXT, WHEN)

    head, absorbed = unjoin_segment(joined, WHEN)

    assert (head.speaker, head.start, head.end, head.text, head.doubts) == (
        "A",
        0.0,
        2.0,
        "Te veo en",
        HEAD.doubts,
    )
    assert (absorbed.speaker, absorbed.start, absorbed.end, absorbed.text, absorbed.doubts) == (
        "B",
        2.0,
        4.5,
        "la bodega.",
        NEXT.doubts,
    )
    assert head.joins == ()
    # Los dos cambiaron ahora: sus hallazgos no se marcan hasta rehacer el análisis.
    assert (head.changed_at, absorbed.changed_at) == (WHEN, WHEN)


def test_unir_tres_y_separar_de_uno_en_uno() -> None:
    two = join_segments(HEAD, NEXT, WHEN)
    three = join_segments(two, THIRD, WHEN)

    assert three.text == "Te veo en la bodega. ¿A las cinco?"
    assert (three.end, len(three.joins)) == (6.0, 2)

    back_two, third = unjoin_segment(three, WHEN)
    assert (back_two.text, third.text, len(back_two.joins)) == (two.text, THIRD.text, 1)
    head, absorbed = unjoin_segment(back_two, WHEN)
    assert (head.text, absorbed.text, head.joins) == (HEAD.text, NEXT.text, ())


def test_un_renglon_ya_unido_que_se_absorbe_conserva_sus_uniones() -> None:
    tail = join_segments(NEXT, THIRD, WHEN)

    whole = join_segments(HEAD, tail, WHEN)
    head, absorbed = unjoin_segment(whole, WHEN)

    assert (head.text, absorbed.text) == (HEAD.text, "la bodega. ¿A las cinco?")
    assert len(absorbed.joins) == 1
    assert [s.text for s in unjoin_segment(absorbed, WHEN)] == [NEXT.text, THIRD.text]


def test_separar_un_renglon_que_no_esta_unido_no_se_puede() -> None:
    with pytest.raises(NotJoinedError):
        unjoin_segment(HEAD, WHEN)


def test_el_unido_conserva_el_original_de_una_parte_corregida() -> None:
    edit = ManualEdit(2, "Ana", BEFORE, "la vodega.", "B")
    corrected = Segment("B", 2.0, 4.5, "la bodega.", (), edit, BEFORE)

    joined = join_segments(HEAD, corrected, WHEN)

    assert joined.edit is not None
    # El original del unido es el de la máquina en los dos, con la letra del primero.
    assert (joined.edit.original_text, joined.edit.original_speaker) == (
        "Te veo en la vodega.",
        "A",
    )
    assert (joined.edit.editor_id, joined.edit.edited_at) == (2, BEFORE)


def test_el_unido_no_cuenta_como_corregido_si_solo_cambio_la_letra_del_segundo() -> None:
    # Al segundo le habían pasado la letra «A» con el lápiz: el texto no cambió.
    moved = Segment(
        "A", 2.0, 4.5, "la bodega.", (), ManualEdit(2, "Ana", BEFORE, "la bodega.", "B")
    )

    joined = join_segments(HEAD, moved, WHEN)

    assert joined.edit is None
    # Pero separar lo regresa como estaba, con su corrección.
    assert unjoin_segment(joined, WHEN)[1].edit == moved.edit


def test_el_unido_guarda_la_letra_de_la_maquina_del_primero() -> None:
    moved = Segment("C", 0.0, 2.0, "Te veo en", (), ManualEdit(2, "Ana", BEFORE, "Te veo en", "A"))

    joined = join_segments(moved, NEXT, WHEN)

    assert joined.speaker == "C"
    assert joined.edit is not None
    assert (joined.edit.original_text, joined.edit.original_speaker) == (
        "Te veo en la bodega.",
        "A",
    )


def test_cuantos_renglones_estan_unidos() -> None:
    joined = join_segments(HEAD, NEXT, WHEN)

    assert joined_segments((joined, THIRD)) == 1
    assert joined_segments((HEAD, NEXT, THIRD)) == 0


def _finding(segment: int, start: int, end: int) -> FindingView:
    return FindingView(segment, start, end, 0.0, "la bodega", "Lugar", None, "Tema", "violet")


def test_los_hallazgos_se_reacomodan_al_unir_y_al_separar() -> None:
    findings = (_finding(0, 0, 2), _finding(1, 0, 9), _finding(2, 2, 5), _finding(3, 0, 4))
    offset = len(HEAD.text) + 1

    joined = findings_after_join(findings, 0, offset)

    # El del absorbido pasa al unido con sus letras recorridas; los de abajo suben.
    assert [(f.segment, f.start, f.end) for f in joined] == [
        (0, 0, 2),
        (0, 10, 19),
        (1, 2, 5),
        (2, 0, 4),
    ]
    assert ("Te veo en la bodega."[10:19]) == "la bodega"

    back = findings_after_unjoin(joined, 0)
    # Los de abajo regresan a su renglón; los del unido se quedan en el primero.
    assert [f.segment for f in back] == [0, 0, 2, 3]


INSIGHT = AiInsight(
    version=1,
    subject=ConversationSubject("Cita en la bodega", "Quedan de verse."),
    category=CrimeCategory.OTHER_CRIME,
    ai_level=InterestLabel.LOW,
    ai_level_reason="Sin señales claras.",
    speakers=(
        SpeakerProfile(
            "A", SpeakerRole.CALLER, "Cita.", None, Confidence.LOW, Evidence(0, 0.0, "Te")
        ),
        SpeakerProfile("B", SpeakerRole.UNKNOWN, "Contesta.", None, Confidence.LOW, None),
    ),
    topics=(
        AiTopic(
            CrimeCategory.OTHER_CRIME, "bodega", "Lugar", Confidence.LOW, Evidence(1, 2.0, "la")
        ),
    ),
    code_suggestions=(
        AiTopic(CrimeCategory.OTHER_CRIME, "cinco", "Hora", Confidence.LOW, Evidence(2, 4.5, "A")),
    ),
    places=(Mention("la bodega", 1, 2.0),),
    times=(Mention("las cinco", 2, 4.5), Mention("mañana", 3, 6.0)),
    discarded=0,
)


def _segments_of(insight: AiInsight) -> list[int]:
    return [
        *(s.evidence.segment for s in insight.speakers if s.evidence),
        *(t.evidence.segment for t in insight.topics),
        *(t.evidence.segment for t in insight.code_suggestions),
        *(m.segment for m in insight.places),
        *(m.segment for m in insight.times),
    ]


def test_las_citas_del_analisis_se_reacomodan_al_unir_y_al_separar() -> None:
    assert _segments_of(INSIGHT) == [0, 1, 2, 1, 2, 3]

    joined = insight_after_join(INSIGHT, 0)

    # Las del absorbido (1) quedan en el unido (0); las de abajo suben.
    assert _segments_of(joined) == [0, 0, 1, 0, 1, 2]
    # Los segundos no cambian: siguen llevando al mismo momento del audio.
    assert joined.topics[0].evidence.seconds == 2.0
    assert joined.subject == INSIGHT.subject

    assert _segments_of(insight_after_unjoin(joined, 0)) == [0, 0, 2, 0, 2, 3]
