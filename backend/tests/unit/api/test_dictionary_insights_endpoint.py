"""``/api/v1/dictionary/insights`` y descartar sugerencias, en memoria (F9).

Sin PostgreSQL: lo leído de los audios es una lista fija. Que cada quien
solo vea lo de sus audios y lo que descartó lo revisa
``tests/integration/test_analysis_repository.py``.
"""

from collections.abc import AsyncIterator

import httpx2
import pytest

from app.api.auth import get_current_user
from app.api.v1.dictionary import MAX_SUGGESTION_CHARS, get_dictionary_insights
from app.application.audit import AuditEntry
from app.application.use_cases.dictionary_insights import (
    ACTION_SUGGESTION_DISMISSED,
    DictionaryInsightsView,
)
from app.core.config import Settings
from app.domain.access import AuthUser, Role
from app.domain.dictionary_insights import KeywordUsage, RawSuggestion
from app.main import create_app
from tests.unit.fake_dictionary import FakeDictionary

pytestmark = pytest.mark.anyio

BASE = "/api/v1/dictionary"
ANA = AuthUser(2, "ana", "Ana", Role.USER)


class FakeInsights:
    """``DictionaryInsightsStore`` en memoria."""

    def __init__(self) -> None:
        self.raw = [
            RawSuggestion(5, "la tía", "Podría ser un alias."),
            RawSuggestion(4, "La Tia", ""),
            RawSuggestion(4, "el pollo", "Ya está en el diccionario."),
            RawSuggestion(3, "agarrar aire", ""),
        ]
        self.gone: dict[int, set[str]] = {}
        self.audits: list[AuditEntry] = []

    async def usage(self) -> list[KeywordUsage]:
        return [KeywordUsage(1, "el pollo", 3)]

    async def raw_suggestions(self) -> list[RawSuggestion]:
        return self.raw

    async def dismissed(self, user_id: int) -> frozenset[str]:
        return frozenset(self.gone.get(user_id, set()))

    async def dismiss(self, user_id: int, normalized: str, term: str, audit: AuditEntry) -> None:
        del term
        self.gone.setdefault(user_id, set()).add(normalized)
        self.audits.append(audit)


@pytest.fixture
def insights() -> FakeInsights:
    return FakeInsights()


@pytest.fixture
async def as_ana(insights: FakeInsights) -> AsyncIterator[httpx2.AsyncClient]:
    store = FakeDictionary({1: "Jefa", 2: "Ana"}, superusers=[1])
    store.seed_keyword(store.seed_topic("Narcotráfico", "violet"), "el pollo", "Cocaína")
    store.viewer = ANA.user_id
    application = create_app(Settings(auth_mode="dev"))
    application.dependency_overrides[get_dictionary_insights] = lambda: DictionaryInsightsView(
        store, insights
    )
    application.dependency_overrides[get_current_user] = lambda: ANA
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=application), base_url="http://localhost"
    ) as http:
        yield http


async def test_uso_y_sugerencias(as_ana: httpx2.AsyncClient) -> None:
    response = await as_ana.get(f"{BASE}/insights")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "usage": [{"topicId": 1, "term": "el pollo", "audios": 3}],
        "suggestions": [
            {"term": "la tía", "meaning": "Podría ser un alias.", "audios": 2, "audioId": 5},
            {"term": "agarrar aire", "meaning": "", "audios": 1, "audioId": 3},
        ],
    }


async def test_descartar_una_sugerencia(as_ana: httpx2.AsyncClient, insights: FakeInsights) -> None:
    url = f"{BASE}/suggestions/dismiss"

    done = await as_ana.post(url, json={"term": " La TÍA "})
    empty = await as_ana.post(url, json={"term": "¿?"})
    long = await as_ana.post(url, json={"term": "a" * (MAX_SUGGESTION_CHARS + 1)})
    after = await as_ana.get(f"{BASE}/insights")

    assert (done.status_code, empty.status_code, long.status_code) == (204, 422, 422)
    assert [s["term"] for s in after.json()["suggestions"]] == ["agarrar aire"]
    assert [(a.action, a.payload) for a in insights.audits] == [
        (ACTION_SUGGESTION_DISMISSED, {"term": "La TÍA"})
    ]
