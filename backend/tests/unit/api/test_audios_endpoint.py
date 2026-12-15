"""``/api/v1/audios`` con los audios en memoria (F3; el análisis, F4; la IA, F7).

Sin ``lifespan`` (sin PostgreSQL): el caso de uso se arma con ``FakeAudios``,
``FakeVault`` y ``FakeProbe``. Que la base no deje a una persona ver lo de
otra lo revisa la prueba de integración
(``tests/integration/test_audios_repository.py``).
"""

from collections.abc import AsyncIterator
from dataclasses import replace
from urllib.parse import quote

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.api.auth import get_current_user
from app.api.v1.audios import get_audios
from app.application.use_cases.audios import AudioSettings, ManageAudios
from app.application.use_cases.credits import ManageCredits
from app.core.config import Settings
from app.domain.access import AuthUser, Role
from app.domain.analysis import AudioAnalysis, FindingView, InterestLabel, TopicResult
from app.domain.audios import AUDIO_FILE_UNREADABLE, AudioLimits, AudioStatus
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
from app.domain.transcription import Doubt, Segment, Transcript
from app.main import create_app
from tests.unit.fake_audios import WHEN, FakeAudios, FakeProbe, FakeVault
from tests.unit.fake_changes import FakeChanges
from tests.unit.fake_credits import FakeCredits

pytestmark = pytest.mark.anyio

BASE = "/api/v1/audios"
ANA = AuthUser(2, "ana", "Ana", Role.USER)
PEPE = AuthUser(3, "pepe", "Pepe", Role.USER)
SETTINGS = AudioSettings(
    AudioLimits.of(max_mb=1, max_minutes=5), retention_days=90, engine="fixture"
)
CONTENT = bytes(range(256)) * 4
TRANSCRIPT = Transcript(
    segments=(Segment("A", 0, 2, "¿Ya llegó el pollo?"),),
    language="es",
    duration_seconds=2,
    engine="fixture",
)
ANALYSIS = AudioAnalysis(
    level=78,
    label=InterestLabel.HIGH,
    summary="Hablan de una entrega.",
    summary_engine="extractivo",
    topics=(TopicResult(10, "Narcotráfico", "violet", 3, 3, 78),),
    findings=(FindingView(0, 8, 16, 0.0, "el pollo", "Cocaína", 10, "Narcotráfico", "violet"),),
)


class World:
    def __init__(self) -> None:
        self.store = FakeAudios(shared={7: {PEPE.user_id}}, cases={7: ANA.user_id})
        self.vault = FakeVault()
        self.credits = FakeCredits([ANA, PEPE], {ANA.user_id: 10, PEPE.user_id: 0})
        self.manage = ManageAudios(
            store=self.store,
            vault=self.vault,
            probe=FakeProbe(61),
            credit_gate=ManageCredits(self.credits),
            changes=FakeChanges(),
            settings=SETTINGS,
            clock=lambda: WHEN,
        )


@pytest.fixture
def world() -> World:
    return World()


async def _client(world: World, user: AuthUser) -> AsyncIterator[httpx2.AsyncClient]:
    application = create_app(Settings(auth_mode="dev"))
    application.dependency_overrides[get_audios] = lambda: world.manage

    def current() -> AuthUser:
        # La «seguridad por filas» de la base en memoria sigue a quien pide.
        world.store.viewer = user.user_id
        return user

    application.dependency_overrides[get_current_user] = current
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=application), base_url="http://localhost"
    ) as http:
        yield http


@pytest.fixture
async def as_ana(world: World) -> AsyncIterator[httpx2.AsyncClient]:
    async for http in _client(world, ANA):
        yield http


@pytest.fixture
async def as_pepe(world: World) -> AsyncIterator[httpx2.AsyncClient]:
    async for http in _client(world, PEPE):
        yield http


async def _upload(
    http: httpx2.AsyncClient, name: str = "llamada ñ 1.mp3", case_id: int | None = None
) -> httpx2.Response:
    params = {"caseId": case_id} if case_id else {}
    return await http.post(
        BASE,
        content=CONTENT,
        params=params,
        headers={"X-Audio-Name": quote(name), "Content-Type": "audio/mpeg"},
    )


async def test_los_topes(as_ana: httpx2.AsyncClient) -> None:
    response = await as_ana.get(f"{BASE}/limits")

    assert response.status_code == 200
    body = response.json()
    assert (body["maxMb"], body["maxMinutes"], body["retentionDays"]) == (1, 5, 90)
    assert {"mp3", "wav", "ogg", "opus", "m4a"} <= set(body["extensions"])


async def test_subir_en_camel_case(as_ana: httpx2.AsyncClient, world: World) -> None:
    response = await _upload(as_ana, case_id=7)

    assert response.status_code == 201
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["name"] == "llamada ñ 1.mp3"
    assert (body["status"], body["cost"], body["caseId"], body["mine"]) == ("queued", 2, 7, True)
    assert (body["durationSeconds"], body["playable"], body["sizeBytes"]) == (61.0, True, 1024)
    assert list(world.vault.files.values()) == [CONTENT]
    assert world.store.audits[0][1].actor.ip


async def test_subir_sin_nombre_o_de_mas(as_ana: httpx2.AsyncClient) -> None:
    no_name = await as_ana.post(BASE, content=CONTENT, headers={"Content-Type": "audio/mpeg"})
    too_big = await as_ana.post(
        BASE,
        content=b"x" * (1024 * 1024 + 1),
        headers={"X-Audio-Name": "a.wav", "Content-Type": "audio/wav"},
    )
    wrong = await _upload(as_ana, name="nota.pdf")

    assert no_name.status_code == 422
    assert too_big.status_code == 422
    assert too_big.json()["error"]["code"] == "audio_too_large"
    assert too_big.json()["error"]["details"] == {"max_mb": 1}
    assert wrong.json()["error"]["code"] == "unsupported_audio"


async def test_subir_sin_creditos_es_409(as_pepe: httpx2.AsyncClient) -> None:
    response = await _upload(as_pepe)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "insufficient_credits"


async def test_lista_detalle_y_paginas(
    as_ana: httpx2.AsyncClient, as_pepe: httpx2.AsyncClient
) -> None:
    first = (await _upload(as_ana, name="uno.wav", case_id=7)).json()
    await _upload(as_ana, name="dos.wav")

    page = (await as_ana.get(BASE, params={"limit": 1})).json()
    rest = (await as_ana.get(BASE, params={"limit": 1, "before": page["nextBefore"]})).json()
    active = (await as_ana.get(BASE, params={"status": "active", "q": "uno"})).json()
    done = (await as_ana.get(BASE, params={"status": "done"})).json()
    pepe = (await as_pepe.get(BASE)).json()
    detail = await as_pepe.get(f"{BASE}/{first['id']}")

    assert [a["name"] for a in page["items"]] == ["dos.wav"]
    assert [a["name"] for a in rest["items"]] == ["uno.wav"]
    assert [a["name"] for a in active["items"]] == ["uno.wav"]
    assert active["nextBefore"] is None
    assert done["items"] == []
    # Pepe ve el de la carpeta compartida, pero no es suyo.
    assert [(a["name"], a["mine"]) for a in pepe["items"]] == [("uno.wav", False)]
    assert detail.status_code == 200
    assert detail.json()["segments"] == []
    assert (await as_ana.get(BASE, params={"status": "otro"})).status_code == 422
    assert (await as_ana.get(BASE, params={"limit": 101})).status_code == 422


async def test_ver_uno_ajeno_es_404(
    as_ana: httpx2.AsyncClient, as_pepe: httpx2.AsyncClient
) -> None:
    audio = (await _upload(as_ana)).json()

    response = await as_pepe.get(f"{BASE}/{audio['id']}")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "audio_not_found"
    assert (await as_pepe.get(f"{BASE}/0")).status_code == 422


async def test_escuchar_completo_y_por_pedazos(as_ana: httpx2.AsyncClient, world: World) -> None:
    audio = (await _upload(as_ana)).json()
    url = f"{BASE}/{audio['id']}/file"

    full = await as_ana.get(url)
    piece = await as_ana.get(url, headers={"Range": "bytes=0-9"})
    later = await as_ana.get(url, headers={"Range": "bytes=1000-"})
    tail = await as_ana.get(url, headers={"Range": "bytes=-4"})
    outside = await as_ana.get(url, headers={"Range": "bytes=5000-"})

    assert (full.status_code, full.content, full.headers["content-type"]) == (
        200,
        CONTENT,
        "audio/mpeg",
    )
    assert full.headers["accept-ranges"] == "bytes"
    assert (piece.status_code, piece.content) == (206, CONTENT[:10])
    assert piece.headers["content-range"] == "bytes 0-9/1024"
    assert later.content == CONTENT[1000:]
    assert tail.content == CONTENT[-4:]
    assert outside.status_code == 416
    assert outside.headers["content-range"] == "bytes */1024"
    # En la bitácora: la subida, el archivo completo y el primer pedazo; los demás no.
    plays = [e.action for _, e in world.store.audits if e.action == "audio.played"]
    assert len(plays) == 2


async def test_escuchar_uno_borrado_por_antiguedad(
    as_ana: httpx2.AsyncClient, world: World
) -> None:
    audio = (await _upload(as_ana)).json()
    await world.store.mark_purged(audio["id"], world.store.audits[0][1])

    response = await as_ana.get(f"{BASE}/{audio['id']}/file")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "audio_file_gone"


async def test_escuchar_uno_que_no_se_descifra_no_dice_la_llave(
    as_ana: httpx2.AsyncClient, world: World
) -> None:
    audio = (await _upload(as_ana)).json()
    world.vault.unreadable.update(world.vault.files)

    response = await as_ana.get(f"{BASE}/{audio['id']}/file")

    assert response.status_code == 409
    assert response.json()["error"] == {
        "code": "audio_file_gone",
        "message": AUDIO_FILE_UNREADABLE,
        "details": {},
    }
    assert "AUDIO_KEY" not in response.text


async def test_el_motivo_de_la_falla_no_dice_con_que_se_transcribio(
    as_ana: httpx2.AsyncClient, world: World
) -> None:
    # Un audio que falló antes de la regla de Benji (11-12/12/2026) guardó
    # el motivo técnico: la base no se reescribe, pero no se muestra así.
    old = (await _upload(as_ana)).json()
    new = (await _upload(as_ana, "otra.mp3")).json()
    await world.store.fail(old["id"], "OpenAI rechazó la llave (OPENAI_API_KEY).")
    await world.store.fail(new["id"], "No se pudo leer el audio (¿está dañado?).")

    listed = {a["id"]: a["error"] for a in (await as_ana.get(BASE)).json()["items"]}
    one = (await as_ana.get(f"{BASE}/{old['id']}")).json()

    assert listed[old["id"]] == "No se pudo transcribir este audio."
    assert listed[new["id"]] == "No se pudo leer el audio (¿está dañado?)."
    assert one["audio"]["error"] == "No se pudo transcribir este audio."


async def test_mover_renombrar_reintentar_y_borrar(
    as_ana: httpx2.AsyncClient, as_pepe: httpx2.AsyncClient, world: World
) -> None:
    audio = (await _upload(as_ana)).json()
    url = f"{BASE}/{audio['id']}"

    moved = await as_ana.patch(url, json={"caseId": 7})
    renamed = await as_ana.patch(url, json={"name": "otra.mp3"})
    out = await as_ana.patch(url, json={"caseId": None})
    not_failed = await as_ana.post(f"{url}/retry")
    await world.store.fail(audio["id"], "falló")
    retried = await as_ana.post(f"{url}/retry")
    others = await as_pepe.delete(url)
    deleted = await as_ana.delete(url)

    assert (moved.json()["caseId"], moved.json()["name"]) == (7, "llamada ñ 1.mp3")
    assert (renamed.json()["caseId"], renamed.json()["name"]) == (7, "otra.mp3")
    assert out.json()["caseId"] is None
    assert not_failed.status_code == 409
    assert not_failed.json()["error"]["code"] == "audio_not_retryable"
    assert retried.json()["status"] == "queued"
    assert others.status_code == 404
    assert deleted.status_code == 204
    assert (await as_ana.get(url)).status_code == 404


async def _analyzed(world: World, audio_id: int) -> None:
    """Deja el audio transcrito y analizado como lo haría el trabajador."""
    await world.store.finish(audio_id, TRANSCRIPT, AudioStatus.ANALYZING)
    await world.store.save_analysis(audio_id, ANALYSIS)


async def test_lista_y_detalle_con_su_analisis(as_ana: httpx2.AsyncClient, world: World) -> None:
    analyzed = (await _upload(as_ana, name="uno.wav")).json()
    await _upload(as_ana, name="dos.wav")
    await _analyzed(world, analyzed["id"])

    listed = (await as_ana.get(BASE)).json()["items"]
    high = (await as_ana.get(BASE, params={"interest": "high"})).json()["items"]
    none_or_low = await as_ana.get(BASE, params=[("interest", "none"), ("interest", "low")])
    detail = (await as_ana.get(f"{BASE}/{analyzed['id']}")).json()
    pending = (await as_ana.get(f"{BASE}/{analyzed['id'] + 1}")).json()

    assert [(a["name"], a["interestLevel"], a["interestLabel"]) for a in listed] == [
        ("dos.wav", None, None),
        ("uno.wav", 78, "high"),
    ]
    assert listed[1]["topics"] == [
        {
            "topicId": 10,
            "name": "Narcotráfico",
            "color": "violet",
            "hits": 3,
            "distinct": 3,
            "score": 78,
        }
    ]
    assert listed[1]["findingCount"] == 1
    assert [a["name"] for a in high] == ["uno.wav"]
    assert none_or_low.json()["items"] == []
    assert detail["analysis"]["summary"] == "Hablan de una entrega."
    assert detail["analysis"]["findings"] == [
        {
            "segment": 0,
            "start": 8,
            "end": 16,
            "seconds": 0.0,
            "term": "el pollo",
            "meaning": "Cocaína",
            "topicId": 10,
            "topicName": "Narcotráfico",
            "color": "violet",
        }
    ]
    assert pending["analysis"] is None
    assert (await as_ana.get(BASE, params={"interest": "alto"})).status_code == 422


async def test_volver_a_analizar(
    as_ana: httpx2.AsyncClient, as_pepe: httpx2.AsyncClient, world: World
) -> None:
    done = (await _upload(as_ana, name="uno.wav", case_id=7)).json()
    queued = (await _upload(as_ana, name="dos.wav")).json()
    await _analyzed(world, done["id"])

    not_yet = await as_ana.post(f"{BASE}/{queued['id']}/analyze")
    others = await as_pepe.post(f"{BASE}/{done['id']}/analyze")
    asked = await as_ana.post(f"{BASE}/{done['id']}/analyze")
    everything = await as_ana.post(f"{BASE}/analyze")
    pepe_all = await as_pepe.post(f"{BASE}/analyze")

    assert not_yet.status_code == 409
    assert not_yet.json()["error"]["code"] == "audio_not_analyzable"
    # Pepe ve el audio (carpeta compartida), pero no es suyo.
    assert others.status_code == 403
    assert asked.status_code == 202
    assert asked.json()["analysisRequested"] is True
    assert (everything.status_code, everything.json()) == (202, {"count": 1})
    assert pepe_all.json() == {"count": 0}


# --- lo de la IA y volver a transcribir (F7) --------------------------------------

INSIGHT = AiInsight(
    version=1,
    subject=ConversationSubject("Entrega en la bodega", "A pregunta si ya llegó el pollo."),
    category=CrimeCategory.DRUG_TRAFFICKING,
    ai_level=InterestLabel.HIGH,
    ai_level_reason="Hablan de una entrega.",
    speakers=(
        SpeakerProfile(
            "A",
            SpeakerRole.CALLER,
            "Pregunta por la entrega.",
            None,
            Confidence.LOW,
            Evidence(0, 0.0, "¿Ya llegó el pollo?"),
        ),
        SpeakerProfile(
            "B", SpeakerRole.UNKNOWN, "Dice una palabra.", None, Confidence.LOW, None, "A"
        ),
    ),
    topics=(
        AiTopic(
            CrimeCategory.DRUG_TRAFFICKING,
            "el pollo",
            "Probablemente droga.",
            Confidence.HIGH,
            Evidence(0, 0.0, "¿Ya llegó el pollo?"),
        ),
    ),
    code_suggestions=(),
    places=(),
    times=(Mention("ya", 0, 0.0),),
    discarded=1,
)
DOUBTFUL = Transcript(
    segments=(Segment("A", 0, 2, "¿Ya llegó el pollo?", (Doubt(4, 9, 0.42),)),),
    language="es",
    duration_seconds=2,
    engine="openai/gpt-transcribe+gpt-4o-transcribe-diarize",
)


async def test_detalle_trae_insight_doubts_subject_category_redo(
    as_ana: httpx2.AsyncClient, world: World
) -> None:
    audio = (await _upload(as_ana, name="uno.wav")).json()
    await world.store.finish(audio["id"], DOUBTFUL, AudioStatus.ANALYZING)
    await world.store.save_analysis(audio["id"], replace(ANALYSIS, insight=INSIGHT))

    detail = (await as_ana.get(f"{BASE}/{audio['id']}")).json()
    listed = (await as_ana.get(BASE)).json()["items"][0]

    assert (detail["audio"]["subject"], detail["audio"]["category"]) == (
        "Entrega en la bodega",
        "drug_trafficking",
    )
    assert detail["audio"]["redoPending"] is False
    assert (listed["subject"], listed["category"]) == ("Entrega en la bodega", "drug_trafficking")
    assert listed["aiLevel"] == "high"
    assert detail["segments"][0]["doubts"] == [{"start": 4, "end": 9, "probability": 0.42}]
    assert detail["analysis"]["insight"] == {
        "subject": {
            "title": "Entrega en la bodega",
            "description": "A pregunta si ya llegó el pollo.",
        },
        "category": "drug_trafficking",
        "aiLevel": "high",
        "aiLevelReason": "Hablan de una entrega.",
        "speakers": [
            {
                "label": "A",
                "role": "caller",
                "description": "Pregunta por la entrega.",
                "alias": None,
                "aliasConfidence": "low",
                "evidence": {"segment": 0, "seconds": 0.0, "quote": "¿Ya llegó el pollo?"},
                # Un análisis de antes de same_as la trae null.
                "sameAs": None,
            },
            {
                "label": "B",
                "role": "unknown",
                "description": "Dice una palabra.",
                "alias": None,
                "aliasConfidence": "low",
                "evidence": None,
                "sameAs": "A",
            },
        ],
        "topics": [
            {
                "category": "drug_trafficking",
                "term": "el pollo",
                "meaning": "Probablemente droga.",
                "confidence": "high",
                "evidence": {"segment": 0, "seconds": 0.0, "quote": "¿Ya llegó el pollo?"},
            }
        ],
        "codeSuggestions": [],
        "places": [],
        "times": [{"text": "ya", "segment": 0, "seconds": 0.0}],
        "discarded": 1,
    }


async def test_detalle_sin_insight_da_null(as_ana: httpx2.AsyncClient, world: World) -> None:
    audio = (await _upload(as_ana)).json()
    await _analyzed(world, audio["id"])

    detail = (await as_ana.get(f"{BASE}/{audio['id']}")).json()

    assert detail["analysis"]["insight"] is None
    assert detail["segments"][0]["doubts"] == []
    assert (detail["audio"]["subject"], detail["audio"]["category"]) == ("", None)
    assert detail["audio"]["aiLevel"] is None


async def test_categoria_desconocida_se_muestra_como_otro_delito(
    as_ana: httpx2.AsyncClient, world: World
) -> None:
    audio = (await _upload(as_ana)).json()
    world.store.audios[audio["id"]] = replace(
        world.store.audios[audio["id"]],
        category="categoria_de_otra_version",
        ai_level="valoracion_de_otra_version",
    )

    listed = (await as_ana.get(BASE)).json()["items"][0]

    assert listed["category"] == "other_crime"
    # Una valoración que esta versión no conoce no se inventa: no se muestra.
    assert listed["aiLevel"] is None


async def test_retranscribe_202(as_ana: httpx2.AsyncClient, world: World) -> None:
    audio = (await _upload(as_ana)).json()
    await _analyzed(world, audio["id"])

    response = await as_ana.post(f"{BASE}/{audio['id']}/retranscribe")

    assert response.status_code == 202
    body = response.json()
    assert (body["status"], body["redoPending"]) == ("queued", True)
    assert world.store.audits[-1][1].action == "audio.retranscribe_requested"


async def test_retranscribe_403(
    as_ana: httpx2.AsyncClient, as_pepe: httpx2.AsyncClient, world: World
) -> None:
    audio = (await _upload(as_ana, case_id=7)).json()
    await _analyzed(world, audio["id"])

    response = await as_pepe.post(f"{BASE}/{audio['id']}/retranscribe")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "audio_forbidden"


async def test_retranscribe_404(
    as_ana: httpx2.AsyncClient, as_pepe: httpx2.AsyncClient, world: World
) -> None:
    audio = (await _upload(as_ana)).json()
    await _analyzed(world, audio["id"])

    hidden = await as_pepe.post(f"{BASE}/{audio['id']}/retranscribe")
    missing = await as_ana.post(f"{BASE}/999/retranscribe")

    assert (hidden.status_code, missing.status_code) == (404, 404)
    assert hidden.json()["error"]["code"] == "audio_not_found"


async def test_retranscribe_409_no_listo(as_ana: httpx2.AsyncClient, world: World) -> None:
    queued = (await _upload(as_ana)).json()
    gone = (await _upload(as_ana, name="viejo.wav")).json()
    await _analyzed(world, gone["id"])
    await world.store.mark_purged(gone["id"], world.store.audits[0][1])

    not_ready = await as_ana.post(f"{BASE}/{queued['id']}/retranscribe")
    no_file = await as_ana.post(f"{BASE}/{gone['id']}/retranscribe")

    assert not_ready.status_code == 409
    assert not_ready.json()["error"]["code"] == "audio_not_retranscribable"
    assert no_file.status_code == 409
    assert no_file.json()["error"]["code"] == "audio_file_gone"


async def test_retranscribe_409_creditos(as_ana: httpx2.AsyncClient, world: World) -> None:
    audio = (await _upload(as_ana)).json()
    await _analyzed(world, audio["id"])
    world.credits.balances[ANA.user_id] = 1

    response = await as_ana.post(f"{BASE}/{audio['id']}/retranscribe")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "insufficient_credits"


async def test_limits_trae_engine(as_ana: httpx2.AsyncClient) -> None:
    body = (await as_ana.get(f"{BASE}/limits")).json()

    assert body["engine"] == "fixture"
    # El motor de prueba no separa hablantes: la pantalla no lo promete.
    assert body["separatesSpeakers"] is False


def test_openapi_documenta_retranscribe() -> None:
    schema = TestClient(create_app(Settings(auth_mode="dev"))).get("/api/v1/openapi.json").json()

    operation = schema["paths"]["/api/v1/audios/{audio_id}/retranscribe"]["post"]
    assert {"202", "403", "404", "409"} <= set(operation["responses"])
    assert "insight" in schema["components"]["schemas"]["AnalysisOut"]["properties"]
