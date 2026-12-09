"""Carpetas de casos en memoria (para pruebas): las de quien pide y, si se siembran, ajenas.

Como la base desde el 04/12/2026 (Benji): el trayecto de un número son
**todas** las consultas sembradas en ``points`` (las de la dueña con ese
número), dentro del periodo y con el tope de ``MAX_TRACK_POINTS`` (las más
recientes); sus geos son las que traen coordenadas. Ya no se ligan consultas.
"""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

from app.application.audit import AuditEntry
from app.application.ports.cases import (
    CaseDetail,
    CaseFollow,
    CaseNumber,
    CaseSummary,
    HistoryNumber,
    TrackPoints,
    Window,
)
from app.domain.cases import MAX_TRACK_POINTS, CaseDraft, CaseView, TrackPoint

NOW = datetime(2026, 12, 1, 16, 0, tzinfo=UTC)


@dataclass
class _Stored:
    summary: CaseSummary
    numbers: dict[str, CaseNumber] = field(default_factory=dict)


class FakeCaseStore:
    """Como la base con la seguridad por filas: solo se cambian las propias."""

    def __init__(self) -> None:
        self.items: dict[int, _Stored] = {}
        self.audits: list[AuditEntry] = []
        # Las consultas de la dueña con cada número: su trayecto y sus geos.
        self.points: dict[str, list[TrackPoint]] = {}
        self.deleted: set[int] = set()
        # El historial propio, para el desplegable de «Agregar número».
        self.history: dict[str, list[TrackPoint]] = {}
        # El último periodo (en UTC) que pidió ``track``.
        self.last_window: Window | None = None
        # La vista de quien pide en cada carpeta (los números prendidos).
        self.views: dict[int, CaseView] = {}

    def seed_foreign(self, name: str = "Ajena") -> int:
        """Una carpeta de otra persona que quien pide puede ver (superusuario)."""
        case_id = len(self.items) + 1
        self.items[case_id] = _Stored(
            CaseSummary(case_id, False, "pepe", "Pepe", CaseDraft(name, ""), NOW, NOW, None, ())
        )
        return case_id

    def _visible(self, case_id: int) -> _Stored | None:
        if case_id in self.deleted:
            return None
        return self.items.get(case_id)

    def _own(self, case_id: int) -> _Stored | None:
        stored = self._visible(case_id)
        return stored if stored and stored.summary.own else None

    def _counted(self, number: CaseNumber) -> CaseNumber:
        """El número con sus geos (consultas con coordenadas), la primera y la última."""
        located = sorted(point.at for point in self.points.get(number.query, []) if point.located)
        return replace(
            number,
            geos=len(located),
            first_at=located[0] if located else None,
            last_at=located[-1] if located else None,
        )

    async def list_cases(self) -> list[CaseSummary]:
        return [
            stored.summary
            for case_id, stored in sorted(self.items.items(), reverse=True)
            if case_id not in self.deleted
        ]

    async def get_case(self, case_id: int) -> CaseDetail | None:
        stored = self._visible(case_id)
        if stored is None:
            return None
        return CaseDetail(
            stored.summary, tuple(self._counted(number) for number in stored.numbers.values())
        )

    async def create_case(self, draft: CaseDraft, audit: AuditEntry) -> int:
        case_id = len(self.items) + 1
        self.items[case_id] = _Stored(
            CaseSummary(case_id, True, None, None, draft, NOW, NOW, None, ())
        )
        self.audits.append(audit)
        return case_id

    async def update_case(self, case_id: int, draft: CaseDraft, audit: AuditEntry) -> bool:
        stored = self._own(case_id)
        if stored is None:
            return False
        stored.summary = replace(stored.summary, draft=draft)
        self.audits.append(audit)
        return True

    async def delete_case(self, case_id: int, audit: AuditEntry) -> bool:
        if self._own(case_id) is None:
            return False
        self.deleted.add(case_id)
        self.audits.append(audit)
        return True

    async def add_number(self, case_id: int, query: str, label: str, audit: AuditEntry) -> bool:
        stored = self._own(case_id)
        if stored is None:
            return False
        current = stored.numbers.get(query)
        if current is None:
            stored.numbers[query] = CaseNumber(query, label, NOW, 0, None, None, None)
        elif label:
            stored.numbers[query] = replace(current, label=label)
        stored.summary = replace(stored.summary, numbers=tuple(stored.numbers))
        self.audits.append(audit)
        return True

    async def remove_number(self, case_id: int, query: str, audit: AuditEntry) -> bool:
        stored = self._own(case_id)
        if stored is None or stored.numbers.pop(query, None) is None:
            return False
        stored.summary = replace(stored.summary, numbers=tuple(stored.numbers))
        self.audits.append(audit)
        return True

    async def set_label(self, case_id: int, query: str, label: str, audit: AuditEntry) -> bool:
        stored = self._own(case_id)
        if stored is None or query not in stored.numbers:
            return False
        stored.numbers[query] = replace(stored.numbers[query], label=label)
        self.audits.append(audit)
        return True

    async def set_follow(
        self, case_id: int, query: str, automatic_lookup_id: int, audit: AuditEntry
    ) -> bool:
        stored = self._own(case_id)
        if stored is None or query not in stored.numbers:
            return False
        stored.numbers[query] = replace(
            stored.numbers[query],
            follow=CaseFollow(automatic_lookup_id, (540, 600), "2026-12-07", True),
        )
        self.audits.append(audit)
        return True

    async def track(self, case_id: int, query: str, window: Window) -> TrackPoints | None:
        stored = self._visible(case_id)
        if stored is None or query not in stored.numbers:
            return None
        self.last_window = window
        since, until = window
        found = [
            point
            for point in sorted(self.points.get(query, []), key=lambda p: (p.at, p.lookup_id))
            if (since is None or point.at >= since) and (until is None or point.at < until)
        ]
        return TrackPoints(tuple(found[-MAX_TRACK_POINTS:]), len(found) > MAX_TRACK_POINTS)

    async def history_numbers(
        self, case_id: int, prefix: str, limit: int, *, located: bool | None = None
    ) -> list[HistoryNumber]:
        stored = self._visible(case_id)
        found = [
            HistoryNumber(
                query=query,
                lookups=len(points),
                located=sum(1 for point in points if point.located),
                last_at=max(point.at for point in points),
                in_case=stored is not None and query in stored.numbers,
            )
            for query, points in self.history.items()
            if query.startswith(prefix)
            and points
            and any(_passes(point, located) for point in points)
        ]
        return sorted(found, key=lambda item: item.last_at, reverse=True)[:limit]

    async def get_view(self, case_id: int) -> CaseView | None:
        stored = self._visible(case_id)
        if stored is None:
            return None
        saved = self.views.get(case_id, CaseView())
        # Como la base: solo los que siguen en la carpeta, del más reciente al más viejo.
        order = list(reversed(stored.numbers))
        shown = tuple(query for query in order if query in saved.shown)
        watching = saved.watching if saved.watching in shown else None
        return CaseView(shown, watching)

    async def save_view(self, case_id: int, view: CaseView) -> CaseView | None:
        if self._visible(case_id) is None:
            return None
        self.views[case_id] = view
        return await self.get_view(case_id)


def _passes(point: TrackPoint, located: bool | None) -> bool:
    """Si la consulta pasa el filtro «con ubicación / sin ubicación / todas»."""
    return located is None or point.located is located
