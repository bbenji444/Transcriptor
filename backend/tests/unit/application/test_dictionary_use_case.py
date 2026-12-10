"""Caso de uso del diccionario (F4, ADR-0003): quién cambia qué y sin repetir.

- lo del equipo: solo el superusuario; lo personal: solo su dueño;
- cualquiera agrega claves personales a un tema del equipo; un tema
  personal solo lleva claves de su dueño;
- no se repite un nombre de tema ni una palabra que ya se ve en el tema;
- cada cambio queda en la bitácora y se avisa (lo del equipo, a todos).
"""

import pytest

from app.application.use_cases.dictionary import (
    ACTION_KEYWORD_ADDED,
    ACTION_KEYWORD_DELETED,
    ACTION_KEYWORD_SHARED,
    ACTION_KEYWORD_UPDATED,
    ACTION_TOPIC_CREATED,
    ACTION_TOPIC_DELETED,
    ACTION_TOPIC_UPDATED,
    ManageDictionary,
)
from app.domain.access import AuthUser, Role
from app.domain.audit_trail import GROUP_PREFIXES, AuditGroup
from app.domain.changes import ChangeKind
from app.domain.dictionary import (
    DictionaryForbiddenError,
    DictionaryNotFoundError,
    DictionaryValidationError,
    KeywordKind,
    KeywordTakenError,
    TopicNameTakenError,
)
from tests.unit.fake_changes import FakeChanges
from tests.unit.fake_dictionary import FakeDictionary

pytestmark = pytest.mark.anyio

JEFA = AuthUser(1, "jefa", "Jefa", Role.SUPERUSER)
ANA = AuthUser(2, "ana", "Ana", Role.USER)
PEPE = AuthUser(3, "pepe", "Pepe", Role.USER)
IP = "198.51.100.7"


class World:
    def __init__(self) -> None:
        self.store = FakeDictionary({1: "Jefa", 2: "Ana", 3: "Pepe"}, superusers=[JEFA.user_id])
        self.changes = FakeChanges()
        self.manage = ManageDictionary(self.store, self.changes)
        self.narco = self.store.seed_topic("Narcotráfico", "violet")
        self.pollo = self.store.seed_keyword(self.narco, "el pollo", "Cocaína")

    def as_(self, user: AuthUser) -> ManageDictionary:
        self.store.viewer = user.user_id
        return self.manage

    def actions(self) -> list[str]:
        return [entry.action for _, entry in self.store.audits]


async def test_cada_quien_ve_lo_del_equipo_y_lo_suyo() -> None:
    world = World()
    await world.as_(ANA).add_keyword(ANA, world.narco, "la blanca", "", "code", shared=False, ip=IP)
    await world.as_(PEPE).create_topic(PEPE, "Mis claves", "cyan", shared=False, ip=IP)

    seen_by_ana = await world.as_(ANA).view(ANA)
    seen_by_jefa = await world.as_(JEFA).view(JEFA)

    assert [(t.name, [k.term for k in t.keywords]) for t in seen_by_ana] == [
        ("Narcotráfico", ["el pollo", "la blanca"])
    ]
    assert [t.name for t in seen_by_jefa] == ["Narcotráfico", "Mis claves"]
    assert seen_by_jefa[1].owner_name == "Pepe"


async def test_el_superusuario_crea_y_cambia_temas_del_equipo() -> None:
    world = World()
    topic = await world.as_(JEFA).create_topic(JEFA, " Trata ", "red", shared=True, ip=IP)

    changed = await world.manage.update_topic(JEFA, topic.id, "Trata de personas", "amber", IP)
    await world.manage.delete_topic(JEFA, topic.id, IP)

    assert (topic.name, topic.shared) == ("Trata", True)
    assert (changed.name, changed.color) == ("Trata de personas", "amber")
    assert world.actions() == [ACTION_TOPIC_CREATED, ACTION_TOPIC_UPDATED, ACTION_TOPIC_DELETED]
    assert world.store.audits[1][1].payload == {
        "before": {"name": "Trata", "color": "red"},
        "after": {"name": "Trata de personas", "color": "amber"},
    }
    assert all(c.kind is ChangeKind.DICTIONARY and c.shared for c in world.changes.published)


async def test_una_persona_normal_no_toca_lo_del_equipo() -> None:
    world = World()
    manage = world.as_(ANA)

    with pytest.raises(DictionaryForbiddenError):
        await manage.create_topic(ANA, "Trata", "red", shared=True, ip=IP)
    with pytest.raises(DictionaryForbiddenError):
        await manage.update_topic(ANA, world.narco, "Otro", "red", IP)
    with pytest.raises(DictionaryForbiddenError):
        await manage.delete_topic(ANA, world.narco, IP)
    with pytest.raises(DictionaryForbiddenError):
        await manage.add_keyword(ANA, world.narco, "perico", "", "code", shared=True, ip=IP)
    with pytest.raises(DictionaryForbiddenError):
        await manage.update_keyword(ANA, world.pollo, "pollo", "", "code", ip=IP)
    with pytest.raises(DictionaryForbiddenError):
        await manage.delete_keyword(ANA, world.pollo, IP)
    with pytest.raises(DictionaryForbiddenError):
        await manage.share_keyword(ANA, world.pollo, IP)
    assert world.store.audits == []
    assert world.changes.published == []


async def test_claves_personales_en_un_tema_del_equipo() -> None:
    world = World()
    keyword = await world.as_(ANA).add_keyword(
        ANA, world.narco, " La  Blanca ", " Cocaína ", "code", shared=False, ip=IP
    )

    changed = await world.manage.update_keyword(ANA, keyword.id, "la blanca", "Coca", "word", ip=IP)
    await world.manage.delete_keyword(ANA, keyword.id, IP)

    assert (keyword.term, keyword.meaning, keyword.owner_id) == (
        "La Blanca",
        "Cocaína",
        ANA.user_id,
    )
    assert (changed.meaning, changed.kind) == ("Coca", KeywordKind.WORD)
    assert world.actions() == [ACTION_KEYWORD_ADDED, ACTION_KEYWORD_UPDATED, ACTION_KEYWORD_DELETED]
    assert world.store.audits[0][1].payload == {
        "topic": "Narcotráfico",
        "term": "La Blanca",
        "meaning": "Cocaína",
        "shared": False,
    }
    # Lo personal solo se le avisa a su dueño (y al superusuario).
    assert not any(c.shared for c in world.changes.published)
    assert {c.owner_id for c in world.changes.published} == {ANA.user_id}


async def test_nadie_toca_lo_personal_de_otro_ni_el_superusuario() -> None:
    world = World()
    keyword = await world.as_(ANA).add_keyword(
        ANA, world.narco, "la blanca", "", "code", shared=False, ip=IP
    )
    topic = await world.manage.create_topic(ANA, "Mis claves", "cyan", shared=False, ip=IP)

    with pytest.raises(DictionaryNotFoundError):
        await world.as_(PEPE).update_keyword(PEPE, keyword.id, "x", "", "code", ip=IP)
    with pytest.raises(DictionaryNotFoundError):
        await world.as_(PEPE).add_keyword(PEPE, topic.id, "x", "", "code", shared=False, ip=IP)
    with pytest.raises(DictionaryForbiddenError):
        await world.as_(JEFA).update_keyword(JEFA, keyword.id, "x", "", "code", ip=IP)
    with pytest.raises(DictionaryForbiddenError):
        await world.as_(JEFA).update_topic(JEFA, topic.id, "x", "cyan", IP)
    with pytest.raises(DictionaryForbiddenError):
        await world.as_(JEFA).add_keyword(JEFA, topic.id, "x", "", "code", shared=False, ip=IP)


async def test_un_tema_personal_solo_lleva_claves_personales() -> None:
    world = World()
    topic = await world.as_(JEFA).create_topic(JEFA, "Mío", "cyan", shared=False, ip=IP)

    with pytest.raises(DictionaryValidationError) as caught:
        await world.manage.add_keyword(JEFA, topic.id, "x", "", "code", shared=True, ip=IP)

    assert caught.value.details == {"field": "shared"}


async def test_no_se_repiten_nombres_ni_palabras() -> None:
    world = World()
    manage = world.as_(ANA)
    other = await manage.create_topic(ANA, "Otro", "cyan", shared=False, ip=IP)

    with pytest.raises(TopicNameTakenError):
        await manage.create_topic(ANA, "NARCOTRÁFICO", "cyan", shared=False, ip=IP)
    with pytest.raises(TopicNameTakenError):
        await manage.update_topic(ANA, other.id, "narcotráfico", "cyan", IP)
    # «El Pollo» ya lo tiene el equipo en ese tema (sin contar mayúsculas ni acentos).
    with pytest.raises(KeywordTakenError):
        await manage.add_keyword(ANA, world.narco, "El Pollo", "", "code", shared=False, ip=IP)
    mine = await manage.add_keyword(ANA, world.narco, "perico", "", "code", shared=False, ip=IP)
    with pytest.raises(KeywordTakenError):
        await manage.update_keyword(ANA, mine.id, "el póllo", "", "code", ip=IP)
    # El mismo nombre de tema se puede repetir cambiando solo el color.
    assert (await manage.update_topic(ANA, other.id, "Otro", "red", IP)).color == "red"


async def test_el_superusuario_pasa_una_clave_al_equipo() -> None:
    world = World()
    keyword = await world.as_(ANA).add_keyword(
        ANA, world.narco, "la blanca", "", "code", shared=False, ip=IP
    )

    shared = await world.as_(JEFA).share_keyword(JEFA, keyword.id, IP)

    assert shared.shared
    assert world.actions()[-1] == ACTION_KEYWORD_SHARED
    assert world.store.audits[-1][1].payload == {
        "topic": "Narcotráfico",
        "term": "la blanca",
        "owner_id": ANA.user_id,
    }
    assert world.changes.published[-1].shared
    with pytest.raises(DictionaryValidationError):
        await world.manage.share_keyword(JEFA, keyword.id, IP)


async def test_no_se_pasa_al_equipo_lo_de_un_tema_personal() -> None:
    world = World()
    topic = await world.as_(ANA).create_topic(ANA, "Mío", "cyan", shared=False, ip=IP)
    keyword = await world.manage.add_keyword(ANA, topic.id, "x", "", "code", shared=False, ip=IP)

    with pytest.raises(DictionaryValidationError):
        await world.as_(JEFA).share_keyword(JEFA, keyword.id, IP)


async def test_lo_que_no_existe() -> None:
    world = World()
    manage = world.as_(JEFA)

    with pytest.raises(DictionaryNotFoundError):
        await manage.topic(JEFA, 999)
    with pytest.raises(DictionaryNotFoundError):
        await manage.update_topic(JEFA, 999, "x", "cyan", IP)
    with pytest.raises(DictionaryNotFoundError):
        await manage.add_keyword(JEFA, 999, "x", "", "code", shared=True, ip=IP)
    with pytest.raises(DictionaryNotFoundError):
        await manage.delete_keyword(JEFA, 999, IP)
    with pytest.raises(DictionaryNotFoundError):
        await manage.share_keyword(JEFA, 999, IP)
    assert (await manage.topic(JEFA, world.narco)).name == "Narcotráfico"


def test_las_acciones_del_diccionario_caen_en_su_grupo_de_la_bitacora() -> None:
    # El filtro «Diccionario» de la bitácora buscaba «topic» y «keyword»; las
    # acciones son «dictionary.…» y solo salían en «Todo».
    actions = (
        ACTION_TOPIC_CREATED,
        ACTION_TOPIC_UPDATED,
        ACTION_TOPIC_DELETED,
        ACTION_KEYWORD_ADDED,
        ACTION_KEYWORD_UPDATED,
        ACTION_KEYWORD_DELETED,
        ACTION_KEYWORD_SHARED,
    )

    assert {action.split(".")[0] for action in actions} <= set(
        GROUP_PREFIXES[AuditGroup.DICTIONARY]
    )
