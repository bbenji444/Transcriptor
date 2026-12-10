"""El diccionario de temas y claves, y el análisis de cada audio (F4, ADR-0003).

Revisión: 0003
Anterior: 0002
Fecha: 2026-12-09

- ``topics``: los temas. ``owner_id`` vacío es del equipo; con valor, de
  esa persona. No se repite un nombre en el mismo nivel.
- ``keywords``: las palabras, frases y claves de cada tema, con su
  significado y su forma normalizada (la que se busca). ``created_by``
  vacío es «Sistema» (las de inicio).
- ``analyses``: el análisis guardado de un audio (nivel, etiqueta, resumen,
  quién lo hizo y los temas con nombre y color copiados).
- ``findings``: cada palabra encontrada, con su segmento, sus letras y su
  segundo, para resaltarla y saltar ahí.
- ``audios.analysis_requested_at``: alguien pidió «Volver a analizar»; el
  trabajador lo hace cuando no hay audios por transcribir.

Siembra los cuatro temas de inicio que eligió Benji (09/12/2026) con claves
comunes. Son un punto de partida: el equipo las cambia en «Diccionario».

Seguridad por filas:

- **leer** temas y palabras: los del equipo, los propios y, al
  superusuario o al sistema, todos;
- **escribir** lo del equipo: solo superusuario o sistema; lo personal,
  solo su dueño. Un tema personal solo lleva palabras de su dueño;
- **el análisis y los hallazgos** se leen si se lee su audio y solo el
  sistema (el trabajador) los escribe.

No hace: no analiza los audios que ya estaban; se analizan con «Volver a
analizar».
"""

import unicodedata
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Los de app/domain/dictionary.py y app/domain/analysis.py: la base los
# vuelve a revisar por si alguien escribe sin pasar por la API.
TOPIC_COLORS = ("violet", "amber", "red", "green", "cyan", "slate")
KEYWORD_KINDS = ("word", "phrase", "code")
INTEREST_LABELS = ("none", "low", "medium", "high")
MAX_TOPIC_NAME_CHARS = 60
MAX_TERM_CHARS = 80
MAX_MEANING_CHARS = 200
MAX_LEVEL = 100

_PRIVILEGED = "app_privileged()"
_ME = "app_user_id()"
# Lo del equipo lo escribe el superusuario o el sistema; lo personal, su dueño.
_CAN_WRITE_ROW = f"((owner_id IS NULL AND {_PRIVILEGED}) OR owner_id = {_ME})"
# Una palabra va en un tema del equipo o en un tema personal de su mismo dueño.
_FITS_TOPIC = (
    "EXISTS (SELECT 1 FROM topics t WHERE t.id = keywords.topic_id "
    "AND (t.owner_id IS NULL OR t.owner_id = keywords.owner_id))"
)
_AUDIO_VISIBLE = "EXISTS (SELECT 1 FROM audios a WHERE a.id = audio_id)"

# Los temas de inicio (Benji, 09/12/2026) y sus claves. Cada clave es
# (palabra, significado, tipo). Las de tipo «code» son jerga: lo que dicen
# no es lo que significan.
_SEED: tuple[tuple[str, str, tuple[tuple[str, str, str], ...]], ...] = (
    (
        "Narcotráfico",
        "violet",
        (
            ("el pollo", "Cocaína", "code"),
            ("la blanca", "Cocaína", "code"),
            ("el perico", "Cocaína", "code"),
            ("cristal", "Metanfetamina", "code"),
            ("la merca", "Droga para vender", "code"),
            ("mota", "Mariguana", "code"),
            ("kilos", "Cantidad de droga", "word"),
            ("la plaza", "Territorio de venta", "code"),
            ("tienditas", "Puntos de venta de droga", "code"),
            ("el patrón", "Jefe del grupo", "code"),
            ("halcones", "Vigilantes que avisan", "code"),
            ("los verdes", "Militares", "code"),
        ),
    ),
    (
        "Extorsión y secuestro",
        "amber",
        (
            ("la cuota", "Pago de la extorsión", "code"),
            ("derecho de piso", "Cobro por dejar trabajar", "phrase"),
            ("cobro de piso", "Cobro por dejar trabajar", "phrase"),
            ("el paquete", "Persona secuestrada", "code"),
            ("lo levantamos", "Lo secuestramos", "code"),
            ("levantón", "Secuestro", "code"),
            ("casa de seguridad", "Donde tienen a la víctima", "phrase"),
            ("el rescate", "Pago por soltar a la víctima", "word"),
            ("sabemos dónde vive", "Amenaza", "phrase"),
            ("nada de policías", "Amenaza para que no denuncie", "phrase"),
            ("quemamos el local", "Amenaza", "phrase"),
            ("no lo vuelven a ver", "Amenaza de muerte", "phrase"),
        ),
    ),
    (
        "Homicidio y armas",
        "red",
        (
            ("fierro", "Arma de fuego", "code"),
            ("cuerno de chivo", "Fusil AK-47", "code"),
            ("nueve milímetros", "Pistola calibre 9 mm", "phrase"),
            ("cargadores", "De arma de fuego", "word"),
            ("el parque", "Munición", "code"),
            ("darle piso", "Matar a alguien", "code"),
            ("se lo echan", "Lo matan", "code"),
            ("sicario", "Asesino a sueldo", "word"),
        ),
    ),
    (
        "Lavado y fraude",
        "green",
        (
            ("prestanombres", "Persona que presta su nombre", "word"),
            ("empresa fantasma", "Empresa que solo existe en papel", "phrase"),
            ("facturas falsas", "Facturas de operaciones que no existieron", "phrase"),
            ("depósitos chicos", "Para no llamar la atención del banco", "phrase"),
            ("pitufeo", "Partir el dinero en depósitos chicos", "code"),
            ("regresa limpio", "Dinero ya lavado", "phrase"),
            ("lavar dinero", "Esconder de dónde viene", "phrase"),
            ("huachicol", "Combustible robado", "code"),
            ("toma clandestina", "Perforación ilegal de un ducto", "phrase"),
            ("como si fueran ventas", "Mezclar el dinero con el de un negocio", "phrase"),
        ),
    ),
)


def _normalized(term: str) -> str:
    """La misma forma que ``normalized_term`` de app/domain/dictionary.py.

    Se copia aquí porque una migración no debe cambiar si cambia el código
    de la aplicación.
    """
    words: list[str] = []
    current: list[str] = []
    for char in term.casefold():
        base = char if char == "ñ" else unicodedata.normalize("NFD", char)[0]
        if base.isalnum():
            current.append(base)
        elif current:
            words.append("".join(current))
            current = []
    if current:
        words.append("".join(current))
    return " ".join(words)


def _now() -> sa.TextClause:
    return sa.text("now()")


def _in_list(column: str, values: Sequence[str]) -> str:
    # Valores fijos de esta migración, no datos de nadie.
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


def _enable_rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    # FORCE: también aplica al dueño de la tabla, que es el usuario de la API.
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")


def _create_dictionary() -> None:
    op.create_table(
        "topics",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("owner_id", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("color", sa.Text(), nullable=False),
        sa.Column("created_by", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=_now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=_now()),
        sa.CheckConstraint(_in_list("color", TOPIC_COLORS), name="topics_color"),
        sa.CheckConstraint(
            f"char_length(btrim(name)) BETWEEN 1 AND {MAX_TOPIC_NAME_CHARS}",
            name="topics_name_length",
        ),
    )
    # Un nombre por nivel (el equipo es el 0), sin contar mayúsculas.
    op.execute("CREATE UNIQUE INDEX topics_name ON topics (coalesce(owner_id, 0), lower(name))")
    # Los temas de una persona.
    op.create_index("topics_owner_id", "topics", ["owner_id"])

    op.create_table(
        "keywords",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "topic_id",
            sa.BigInteger(),
            sa.ForeignKey("topics.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("owner_id", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("term", sa.Text(), nullable=False),
        sa.Column("normalized", sa.Text(), nullable=False),
        sa.Column("meaning", sa.Text(), nullable=False, server_default=""),
        sa.Column("kind", sa.Text(), nullable=False, server_default="word"),
        sa.Column("created_by", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=_now()),
        sa.CheckConstraint(_in_list("kind", KEYWORD_KINDS), name="keywords_kind"),
        sa.CheckConstraint(
            f"char_length(btrim(term)) BETWEEN 1 AND {MAX_TERM_CHARS}",
            name="keywords_term_length",
        ),
        sa.CheckConstraint("char_length(normalized) >= 1", name="keywords_normalized"),
        sa.CheckConstraint(
            f"char_length(meaning) <= {MAX_MEANING_CHARS}", name="keywords_meaning_length"
        ),
    )
    # Una palabra por tema y nivel, en su forma normalizada.
    op.execute(
        "CREATE UNIQUE INDEX keywords_term ON keywords "
        "(topic_id, coalesce(owner_id, 0), normalized)"
    )
    # Las palabras de una persona (el análisis de sus audios).
    op.create_index("keywords_owner_id", "keywords", ["owner_id"])


def _create_analysis() -> None:
    op.create_table(
        "analyses",
        sa.Column(
            "audio_id",
            sa.BigInteger(),
            sa.ForeignKey("audios.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("summary_engine", sa.Text(), nullable=False, server_default=""),
        sa.Column("topics", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("finding_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("analyzed_at", sa.DateTime(timezone=True), nullable=False, server_default=_now()),
        sa.CheckConstraint(f"level BETWEEN 0 AND {MAX_LEVEL}", name="analyses_level"),
        sa.CheckConstraint(_in_list("label", INTEREST_LABELS), name="analyses_label"),
        sa.CheckConstraint("finding_count >= 0", name="analyses_finding_count"),
    )
    # La lista de audios ordena y filtra por nivel.
    op.create_index("analyses_level", "analyses", ["level"])

    op.create_table(
        "findings",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "audio_id",
            sa.BigInteger(),
            sa.ForeignKey("audios.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("segment", sa.Integer(), nullable=False),
        sa.Column("start_char", sa.Integer(), nullable=False),
        sa.Column("end_char", sa.Integer(), nullable=False),
        sa.Column("seconds", sa.Double(), nullable=False),
        # Si se borra el tema, el hallazgo se queda con su nombre y color copiados.
        sa.Column(
            "topic_id",
            sa.BigInteger(),
            sa.ForeignKey("topics.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("topic_name", sa.Text(), nullable=False),
        sa.Column("topic_color", sa.Text(), nullable=False),
        sa.Column("term", sa.Text(), nullable=False),
        sa.Column("meaning", sa.Text(), nullable=False, server_default=""),
        sa.CheckConstraint(
            "segment >= 0 AND start_char >= 0 AND end_char > start_char",
            name="findings_place",
        ),
        sa.CheckConstraint(_in_list("topic_color", TOPIC_COLORS), name="findings_color"),
    )
    # Los hallazgos de un audio, en orden; también impide repetir posición.
    op.create_index("findings_audio", "findings", ["audio_id", "position"], unique=True)
    # Al borrar un tema, PostgreSQL busca sus hallazgos para dejarlos sin tema.
    op.create_index("findings_topic_id", "findings", ["topic_id"])

    op.add_column(
        "audios", sa.Column("analysis_requested_at", sa.DateTime(timezone=True), nullable=True)
    )
    # La cola de «Volver a analizar», en orden de petición.
    op.create_index(
        "audios_analysis_queue",
        "audios",
        ["analysis_requested_at"],
        postgresql_where=sa.text("analysis_requested_at IS NOT NULL"),
    )


def _create_policies() -> None:
    _enable_rls("topics")
    can_read = f"({_PRIVILEGED} OR owner_id IS NULL OR owner_id = {_ME})"
    op.execute(f"CREATE POLICY topics_read ON topics FOR SELECT USING {can_read}")
    op.execute(f"CREATE POLICY topics_insert ON topics FOR INSERT WITH CHECK {_CAN_WRITE_ROW}")
    op.execute(
        f"CREATE POLICY topics_update ON topics FOR UPDATE "
        f"USING {_CAN_WRITE_ROW} WITH CHECK {_CAN_WRITE_ROW}"
    )
    # Borrar: el dueño y, para limpiezas y bajas, el sistema o el superusuario
    # (el caso de uso no deja al superusuario borrar lo personal de otro).
    op.execute(
        f"CREATE POLICY topics_delete ON topics FOR DELETE "
        f"USING ({_PRIVILEGED} OR owner_id = {_ME})"
    )

    _enable_rls("keywords")
    op.execute(f"CREATE POLICY keywords_read ON keywords FOR SELECT USING {can_read}")
    op.execute(
        f"CREATE POLICY keywords_insert ON keywords FOR INSERT "
        f"WITH CHECK ({_CAN_WRITE_ROW} AND {_FITS_TOPIC})"
    )
    # El superusuario toma una palabra personal para pasarla al equipo
    # (USING la deja tomar; WITH CHECK exige que quede del equipo).
    op.execute(
        f"CREATE POLICY keywords_update ON keywords FOR UPDATE "
        f"USING ({_PRIVILEGED} OR owner_id = {_ME}) "
        f"WITH CHECK ({_CAN_WRITE_ROW} AND {_FITS_TOPIC})"
    )
    op.execute(
        f"CREATE POLICY keywords_delete ON keywords FOR DELETE "
        f"USING ({_PRIVILEGED} OR owner_id = {_ME})"
    )

    for table in ("analyses", "findings"):
        _enable_rls(table)
        # Se ve si se ve su audio (la política de audios se aplica en la subconsulta).
        op.execute(f"CREATE POLICY {table}_read ON {table} FOR SELECT USING ({_AUDIO_VISIBLE})")
        op.execute(
            f"CREATE POLICY {table}_write ON {table} "
            f"USING ({_PRIVILEGED}) WITH CHECK ({_PRIVILEGED})"
        )


def _seed() -> None:
    topics = sa.table(
        "topics", sa.column("id", sa.BigInteger()), sa.column("name"), sa.column("color")
    )
    keywords = sa.table(
        "keywords",
        sa.column("topic_id", sa.BigInteger()),
        sa.column("term"),
        sa.column("normalized"),
        sa.column("meaning"),
        sa.column("kind"),
    )
    conn = op.get_bind()
    for name, color, entries in _SEED:
        topic_id = conn.execute(
            sa.insert(topics).values(name=name, color=color).returning(topics.c.id)
        ).scalar_one()
        conn.execute(
            sa.insert(keywords),
            [
                {
                    "topic_id": topic_id,
                    "term": term,
                    "normalized": _normalized(term),
                    "meaning": meaning,
                    "kind": kind,
                }
                for term, meaning, kind in entries
            ],
        )


def upgrade() -> None:
    """Crea el diccionario, el análisis, sus políticas y los temas de inicio."""
    _create_dictionary()
    _create_analysis()
    _create_policies()
    _seed()


def downgrade() -> None:
    """Quita todo lo de esta migración (se pierden el diccionario y los análisis)."""
    op.drop_index("audios_analysis_queue", table_name="audios")
    op.drop_column("audios", "analysis_requested_at")
    op.drop_table("findings")
    op.drop_table("analyses")
    # keywords primero: sus políticas consultan topics.
    op.drop_table("keywords")
    op.drop_table("topics")
