"""Test cảnh báo (SPEC mục 3, 6, 7): model/DB, compute_risk_level, alert_service, API /alerts."""
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.config import settings
from app.models.alert import Alert
from app.models.enums import AlertStatus, OutbreakStatus, RiskLevel
from app.services.alert_service import compute_risk_level, generate_alerts_for_outbreak
from app.services.notification_service import Notifier
from tests.helpers import point_at

ALERTS = "/api/v1/alerts"
OUTBREAKS = "/api/v1/outbreaks"


def generate_url(outbreak) -> str:
    return f"{ALERTS}/outbreaks/{outbreak.id}/generate"


class RecordingNotifier(Notifier):
    def __init__(self):
        self.calls = []

    async def send(self, alert, farm):
        self.calls.append({"farm_id": farm.id, "alert_farm_id": alert.farm_id, "status": alert.status})


class FailingNotifier(Notifier):
    async def send(self, alert, farm):
        raise RuntimeError("SMTP down")


class FailForNamedFarm(Notifier):
    def __init__(self, bad_name):
        self.bad_name = bad_name

    async def send(self, alert, farm):
        if farm.name == self.bad_name:
            raise RuntimeError("gửi thất bại")


# --------------------------------------------------------------------------- #
# compute_risk_level (thuần Python)
# --------------------------------------------------------------------------- #
class TestComputeRiskLevel:
    @pytest.mark.parametrize(
        ("distance", "expected"),
        [
            (0.0, RiskLevel.CRITICAL),
            (0.5, RiskLevel.CRITICAL),
            (1.0, RiskLevel.CRITICAL),
            (1.0001, RiskLevel.HIGH),
            (2.0, RiskLevel.HIGH),
            (3.0, RiskLevel.HIGH),
            (3.0001, RiskLevel.MEDIUM),
            (4.0, RiskLevel.MEDIUM),
            (5.0, RiskLevel.MEDIUM),
            (5.0001, RiskLevel.LOW),
            (50.0, RiskLevel.LOW),
        ],
    )
    def test_thresholds_are_inclusive_upper_bounds(self, distance, expected):
        assert compute_risk_level(distance) == expected

    def test_risk_never_decreases_as_distance_grows(self):
        order = [RiskLevel.CRITICAL, RiskLevel.HIGH, RiskLevel.MEDIUM, RiskLevel.LOW]
        ranks = [order.index(compute_risk_level(d / 10)) for d in range(0, 80)]
        assert ranks == sorted(ranks)

    def test_thresholds_come_from_settings(self, monkeypatch):
        monkeypatch.setattr(settings, "RISK_CRITICAL_KM", 2.0)
        monkeypatch.setattr(settings, "RISK_HIGH_KM", 4.0)
        monkeypatch.setattr(settings, "RISK_MEDIUM_KM", 8.0)
        assert compute_risk_level(1.5) == RiskLevel.CRITICAL
        assert compute_risk_level(3.5) == RiskLevel.HIGH
        assert compute_risk_level(7.0) == RiskLevel.MEDIUM
        assert compute_risk_level(8.5) == RiskLevel.LOW


# --------------------------------------------------------------------------- #
# Model / ràng buộc ở mức database
# --------------------------------------------------------------------------- #
class TestAlertModelConstraints:
    async def test_defaults_are_applied(self, session_factory, make_farm, make_outbreak):
        farm, outbreak = await make_farm(), await make_outbreak()
        async with session_factory() as s:
            alert = Alert(outbreak_id=outbreak.id, farm_id=farm.id, risk_level=RiskLevel.LOW, message="m")
            s.add(alert)
            await s.commit()
            await s.refresh(alert)
        assert alert.status == AlertStatus.PENDING
        assert alert.sent_at is None
        assert alert.distance_km == 0.0
        assert isinstance(alert.id, uuid.UUID)
        assert alert.created_at is not None and alert.updated_at is not None

    async def test_unique_outbreak_farm_pair(self, session_factory, make_farm, make_outbreak, make_alert):
        farm, outbreak = await make_farm(), await make_outbreak()
        await make_alert(outbreak, farm)
        async with session_factory() as s:
            s.add(Alert(outbreak_id=outbreak.id, farm_id=farm.id, risk_level=RiskLevel.LOW, message="trùng"))
            with pytest.raises(IntegrityError):
                await s.commit()

    async def test_same_farm_can_be_alerted_by_different_outbreaks(
        self, db_session, make_farm, make_outbreak, make_alert
    ):
        farm = await make_farm()
        await make_alert(await make_outbreak(), farm)
        await make_alert(await make_outbreak(virus_type="H5N6"), farm)
        assert (await db_session.execute(select(func.count()).select_from(Alert))).scalar_one() == 2

    async def test_foreign_keys_are_enforced(self, session_factory, make_farm):
        farm = await make_farm()
        async with session_factory() as s:
            s.add(Alert(outbreak_id=uuid.uuid4(), farm_id=farm.id, risk_level=RiskLevel.LOW, message="m"))
            with pytest.raises(IntegrityError):
                await s.commit()

    async def test_deleting_farm_cascades(self, session_factory, make_farm, make_outbreak, make_alert):
        farm, outbreak = await make_farm(), await make_outbreak()
        await make_alert(outbreak, farm)
        async with session_factory() as s:
            await s.delete(await s.get(type(farm), farm.id))
            await s.commit()
            assert (await s.execute(select(func.count()).select_from(Alert))).scalar_one() == 0

    async def test_deleting_outbreak_cascades(self, session_factory, make_farm, make_outbreak, make_alert):
        farm, outbreak = await make_farm(), await make_outbreak()
        await make_alert(outbreak, farm)
        async with session_factory() as s:
            await s.delete(await s.get(type(outbreak), outbreak.id))
            await s.commit()
            assert (await s.execute(select(func.count()).select_from(Alert))).scalar_one() == 0

    async def test_database_rejects_unknown_enum_label(self, db_session):
        with pytest.raises(DBAPIError):
            await db_session.execute(text("SELECT 'extreme'::risk_level"))


# --------------------------------------------------------------------------- #
# alert_service.generate_alerts_for_outbreak
# --------------------------------------------------------------------------- #
class TestGenerateAlertsService:
    async def test_creates_one_alert_per_farm_in_radius(self, db_session, make_farm, make_outbreak):
        outbreak = await make_outbreak(radius_km=5.0)
        near, mid = await make_farm("gần", **point_at(north_km=0.5)), await make_farm("giữa", **point_at(north_km=4.0))
        await make_farm("xa", **point_at(north_km=6.0))
        alerts = await generate_alerts_for_outbreak(db_session, outbreak, notifier=RecordingNotifier())
        assert [a.farm_id for a in alerts] == [near.id, mid.id]
        assert all(a.outbreak_id == outbreak.id for a in alerts)

    async def test_distance_and_risk_are_computed(self, db_session, make_farm, make_outbreak):
        outbreak = await make_outbreak(radius_km=10.0)
        await make_farm("A", **point_at(north_km=0.5))
        await make_farm("B", **point_at(north_km=2.0))
        await make_farm("C", **point_at(north_km=4.0))
        await make_farm("D", **point_at(north_km=7.0))
        alerts = await generate_alerts_for_outbreak(db_session, outbreak, notifier=RecordingNotifier())
        assert [a.risk_level for a in alerts] == [RiskLevel.CRITICAL, RiskLevel.HIGH, RiskLevel.MEDIUM, RiskLevel.LOW]
        assert [a.distance_km for a in alerts] == pytest.approx([0.5, 2.0, 4.0, 7.0], rel=0.01)

    async def test_risk_boundaries_around_thresholds(self, db_session, make_farm, make_outbreak):
        outbreak = await make_outbreak(radius_km=10.0)
        expected = {}
        for km, risk in [(0.97, RiskLevel.CRITICAL), (1.03, RiskLevel.HIGH), (2.97, RiskLevel.HIGH),
                         (3.03, RiskLevel.MEDIUM), (4.97, RiskLevel.MEDIUM), (5.03, RiskLevel.LOW)]:
            farm = await make_farm(f"{km}", **point_at(north_km=km))
            expected[farm.id] = risk
        alerts = await generate_alerts_for_outbreak(db_session, outbreak, notifier=RecordingNotifier())
        assert {a.farm_id: a.risk_level for a in alerts} == expected

    async def test_message_mentions_virus_province_farm_and_distance(self, db_session, make_farm, make_outbreak):
        outbreak = await make_outbreak(virus_type="H5N6", province="Bắc Ninh")
        await make_farm("Trại Yên Phong", **point_at(north_km=2.0))
        [alert] = await generate_alerts_for_outbreak(db_session, outbreak, notifier=RecordingNotifier())
        for part in ("H5N6", "Bắc Ninh", "Trại Yên Phong", "km"):
            assert part in alert.message

    async def test_successful_send_marks_alert_sent(self, db_session, session_factory, make_farm, make_outbreak):
        outbreak = await make_outbreak()
        await make_farm("A", **point_at(north_km=1.0))
        before = datetime.now(timezone.utc)
        [alert] = await generate_alerts_for_outbreak(db_session, outbreak, notifier=RecordingNotifier())
        assert alert.status == AlertStatus.SENT
        assert alert.sent_at is not None and alert.sent_at >= before
        async with session_factory() as s:  # đã được commit
            stored = (await s.execute(select(Alert))).scalar_one()
        assert stored.status == AlertStatus.SENT and stored.sent_at is not None

    async def test_failed_send_marks_alert_failed_but_keeps_it(self, db_session, session_factory, make_farm, make_outbreak):
        outbreak = await make_outbreak()
        await make_farm("A", **point_at(north_km=1.0))
        [alert] = await generate_alerts_for_outbreak(db_session, outbreak, notifier=FailingNotifier())
        assert alert.status == AlertStatus.FAILED and alert.sent_at is None
        async with session_factory() as s:
            stored = (await s.execute(select(Alert))).scalar_one()
        assert stored.status == AlertStatus.FAILED

    async def test_one_failure_does_not_stop_other_notifications(self, db_session, make_farm, make_outbreak):
        outbreak = await make_outbreak()
        await make_farm("tốt 1", **point_at(north_km=1.0))
        bad = await make_farm("hỏng", **point_at(north_km=2.0))
        await make_farm("tốt 2", **point_at(north_km=3.0))
        alerts = await generate_alerts_for_outbreak(db_session, outbreak, notifier=FailForNamedFarm("hỏng"))
        by_farm = {a.farm_id: a.status for a in alerts}
        assert by_farm[bad.id] == AlertStatus.FAILED
        assert sorted(s.value for s in by_farm.values()) == ["failed", "sent", "sent"]

    async def test_notifier_called_once_per_new_alert_with_pending_alert(self, db_session, make_farm, make_outbreak):
        outbreak = await make_outbreak()
        farms = [await make_farm(f"F{i}", **point_at(north_km=i + 1)) for i in range(3)]
        notifier = RecordingNotifier()
        await generate_alerts_for_outbreak(db_session, outbreak, notifier=notifier)
        assert [c["farm_id"] for c in notifier.calls] == [f.id for f in farms]
        assert all(c["farm_id"] == c["alert_farm_id"] for c in notifier.calls)
        assert all(c["status"] == AlertStatus.PENDING for c in notifier.calls)

    async def test_default_notifier_is_console(self, db_session, make_farm, make_outbreak, capsys):
        outbreak = await make_outbreak()
        await make_farm("A", **point_at(north_km=1.0))
        await generate_alerts_for_outbreak(db_session, outbreak)
        assert "[ConsoleNotifier]" in capsys.readouterr().out

    async def test_farms_that_already_have_alert_are_skipped(self, db_session, make_farm, make_outbreak, make_alert):
        outbreak = await make_outbreak()
        old, new = await make_farm("cũ", **point_at(north_km=1.0)), await make_farm("mới", **point_at(north_km=2.0))
        await make_alert(outbreak, old, message="Nội dung cũ", status=AlertStatus.ACKNOWLEDGED)
        notifier = RecordingNotifier()
        alerts = await generate_alerts_for_outbreak(db_session, outbreak, notifier=notifier)
        assert [a.farm_id for a in alerts] == [new.id]
        assert [c["farm_id"] for c in notifier.calls] == [new.id]
        stored_old = (await db_session.execute(select(Alert).where(Alert.farm_id == old.id))).scalar_one()
        assert stored_old.message == "Nội dung cũ" and stored_old.status == AlertStatus.ACKNOWLEDGED

    async def test_second_run_is_idempotent(self, db_session, make_farm, make_outbreak):
        outbreak = await make_outbreak()
        await make_farm("A", **point_at(north_km=1.0))
        assert len(await generate_alerts_for_outbreak(db_session, outbreak, notifier=RecordingNotifier())) == 1
        assert await generate_alerts_for_outbreak(db_session, outbreak, notifier=RecordingNotifier()) == []
        assert (await db_session.execute(select(func.count()).select_from(Alert))).scalar_one() == 1

    @pytest.mark.parametrize("status", [OutbreakStatus.CONTAINED, OutbreakStatus.CLOSED])
    async def test_only_active_outbreaks_generate_alerts(self, db_session, make_farm, make_outbreak, status):
        outbreak = await make_outbreak(status=status)
        await make_farm("A", **point_at(north_km=1.0))
        notifier = RecordingNotifier()
        assert await generate_alerts_for_outbreak(db_session, outbreak, notifier=notifier) == []
        assert notifier.calls == []
        assert (await db_session.execute(select(func.count()).select_from(Alert))).scalar_one() == 0

    async def test_outbreak_without_location_generates_nothing(self, db_session, make_farm, make_outbreak):
        outbreak = await make_outbreak(with_location=False)
        await make_farm("A")
        assert await generate_alerts_for_outbreak(db_session, outbreak, notifier=RecordingNotifier()) == []

    async def test_uses_the_outbreak_own_radius(self, db_session, make_farm, make_outbreak):
        outbreak = await make_outbreak(radius_km=1.0)
        near = await make_farm("gần", **point_at(north_km=0.5))
        await make_farm("xa", **point_at(north_km=2.0))
        alerts = await generate_alerts_for_outbreak(db_session, outbreak, notifier=RecordingNotifier())
        assert [a.farm_id for a in alerts] == [near.id]

    async def test_inactive_and_locationless_farms_are_skipped(self, db_session, make_farm, make_outbreak):
        outbreak = await make_outbreak()
        await make_farm("tắt", is_active=False, **point_at(north_km=1.0))
        await make_farm("không toạ độ", with_location=False)
        assert await generate_alerts_for_outbreak(db_session, outbreak, notifier=RecordingNotifier()) == []

    async def test_no_farms_returns_empty_list(self, db_session, make_outbreak):
        outbreak = await make_outbreak()
        assert await generate_alerts_for_outbreak(db_session, outbreak, notifier=RecordingNotifier()) == []


# --------------------------------------------------------------------------- #
# POST /alerts/outbreaks/{id}/generate
# --------------------------------------------------------------------------- #
class TestGenerateEndpoint:
    async def test_creates_alerts_for_farms_in_radius_only(self, client, make_farm, make_outbreak):
        outbreak = await make_outbreak()
        near, mid = await make_farm("gần", **point_at(north_km=0.5)), await make_farm("giữa", **point_at(north_km=4.0))
        await make_farm("xa", **point_at(north_km=6.0))
        r = await client.post(generate_url(outbreak))
        assert r.status_code == 201
        body = r.json()
        assert [a["farm_id"] for a in body] == [str(near.id), str(mid.id)]
        assert all(a["outbreak_id"] == str(outbreak.id) for a in body)

    async def test_alert_fields(self, client, make_farm, make_outbreak):
        outbreak = await make_outbreak(virus_type="H5N1", province="Hà Nội")
        await make_farm("Trại X", **point_at(north_km=2.0))
        [alert] = (await client.post(generate_url(outbreak))).json()
        uuid.UUID(alert["id"])
        assert alert["risk_level"] == "high"
        assert alert["distance_km"] == pytest.approx(2.0, rel=0.01)
        assert alert["status"] == "sent"
        assert datetime.fromisoformat(alert["sent_at"]).tzinfo is not None
        assert "H5N1" in alert["message"] and "Trại X" in alert["message"]
        assert alert["created_at"] and alert["updated_at"]

    async def test_risk_level_per_distance(self, client, make_farm, make_outbreak):
        outbreak = await make_outbreak(radius_km=8.0)
        for km in (0.5, 2.0, 4.0, 6.0):
            await make_farm(f"{km}", **point_at(north_km=km))
        body = (await client.post(generate_url(outbreak))).json()
        assert [a["risk_level"] for a in body] == ["critical", "high", "medium", "low"]

    async def test_alerts_are_persisted_and_listable(self, client, make_farm, make_outbreak):
        outbreak = await make_outbreak()
        for km in (1, 2):
            await make_farm(f"F{km}", **point_at(north_km=km))
        created = (await client.post(generate_url(outbreak))).json()
        listed = (await client.get(ALERTS, params={"outbreak_id": str(outbreak.id)})).json()
        assert sorted(a["id"] for a in listed) == sorted(a["id"] for a in created)

    async def test_second_call_returns_empty_list_and_creates_nothing(self, client, make_farm, make_outbreak):
        outbreak = await make_outbreak()
        await make_farm("A", **point_at(north_km=1.0))
        assert len((await client.post(generate_url(outbreak))).json()) == 1
        r = await client.post(generate_url(outbreak))
        assert r.status_code == 201 and r.json() == []
        assert len((await client.get(ALERTS)).json()) == 1

    async def test_new_farm_gets_alert_on_next_call_only(self, client, make_farm, make_outbreak):
        outbreak = await make_outbreak()
        first = await make_farm("A", **point_at(north_km=1.0))
        await client.post(generate_url(outbreak))
        second = await make_farm("B", **point_at(north_km=2.0))
        body = (await client.post(generate_url(outbreak))).json()
        assert [a["farm_id"] for a in body] == [str(second.id)]
        assert len((await client.get(ALERTS, params={"farm_id": str(first.id)})).json()) == 1

    async def test_regenerate_keeps_acknowledged_status(self, client, make_farm, make_outbreak):
        outbreak = await make_outbreak()
        await make_farm("A", **point_at(north_km=1.0))
        [alert] = (await client.post(generate_url(outbreak))).json()
        await client.patch(f"{ALERTS}/{alert['id']}/acknowledge")
        await client.post(generate_url(outbreak))
        assert (await client.get(f"{ALERTS}/{alert['id']}")).json()["status"] == "acknowledged"

    @pytest.mark.parametrize("status", ["contained", "closed"])
    async def test_non_active_outbreak_returns_empty_list(self, client, make_farm, make_outbreak, status):
        outbreak = await make_outbreak(status=OutbreakStatus(status))
        await make_farm("A", **point_at(north_km=1.0))
        r = await client.post(generate_url(outbreak))
        assert r.status_code == 201 and r.json() == []
        assert (await client.get(ALERTS)).json() == []

    async def test_outbreak_closed_after_creation_stops_generating(self, client, make_farm, make_outbreak):
        outbreak = await make_outbreak()
        await make_farm("A", **point_at(north_km=1.0))
        await client.put(f"{OUTBREAKS}/{outbreak.id}", json={"status": "closed"})
        assert (await client.post(generate_url(outbreak))).json() == []

    async def test_uses_outbreak_radius_km(self, client, make_farm, make_outbreak):
        outbreak = await make_outbreak(radius_km=1.0)
        near = await make_farm("gần", **point_at(north_km=0.5))
        await make_farm("xa", **point_at(north_km=2.0))
        body = (await client.post(generate_url(outbreak))).json()
        assert [a["farm_id"] for a in body] == [str(near.id)]

    async def test_inactive_farms_get_no_alert(self, client, make_farm, make_outbreak):
        outbreak = await make_outbreak()
        await make_farm("tắt", is_active=False, **point_at(north_km=1.0))
        assert (await client.post(generate_url(outbreak))).json() == []

    async def test_no_farms_in_radius_returns_empty_list(self, client, make_outbreak):
        outbreak = await make_outbreak()
        r = await client.post(generate_url(outbreak))
        assert r.status_code == 201 and r.json() == []

    async def test_failed_notification_is_reported_as_failed(self, client, make_farm, make_outbreak, monkeypatch):
        monkeypatch.setattr("app.services.alert_service.ConsoleNotifier", FailingNotifier)
        outbreak = await make_outbreak()
        await make_farm("A", **point_at(north_km=1.0))
        [alert] = (await client.post(generate_url(outbreak))).json()
        assert alert["status"] == "failed" and alert["sent_at"] is None
        assert (await client.get(f"{ALERTS}/{alert['id']}")).json()["status"] == "failed"

    async def test_unknown_outbreak_returns_404(self, client):
        assert (await client.post(f"{ALERTS}/outbreaks/{uuid.uuid4()}/generate")).status_code == 404

    async def test_malformed_outbreak_id_returns_422(self, client):
        assert (await client.post(f"{ALERTS}/outbreaks/abc/generate")).status_code == 422


# --------------------------------------------------------------------------- #
# GET /alerts
# --------------------------------------------------------------------------- #
class TestListAlerts:
    async def test_empty(self, client):
        r = await client.get(ALERTS)
        assert r.status_code == 200 and r.json() == []

    async def test_newest_first(self, client, make_farm, make_outbreak, make_alert):
        outbreak = await make_outbreak()
        alerts = [await make_alert(outbreak, await make_farm(f"F{i}")) for i in range(3)]
        ids = [a["id"] for a in (await client.get(ALERTS)).json()]
        assert ids == [str(a.id) for a in reversed(alerts)]

    async def test_response_shape(self, client, make_farm, make_outbreak, make_alert):
        await make_alert(await make_outbreak(), await make_farm())
        item = (await client.get(ALERTS)).json()[0]
        assert set(item) == {"id", "outbreak_id", "farm_id", "distance_km", "risk_level",
                             "message", "status", "sent_at", "created_at", "updated_at"}

    async def test_pagination(self, client, make_farm, make_outbreak, make_alert):
        outbreak = await make_outbreak()
        for i in range(5):
            await make_alert(outbreak, await make_farm(f"F{i}"))
        sizes = [len((await client.get(ALERTS, params={"page": p, "page_size": 2})).json()) for p in (1, 2, 3, 4)]
        assert sizes == [2, 2, 1, 0]

    @pytest.mark.parametrize("params", [{"page": 0}, {"page_size": 0}, {"page_size": 101}])
    async def test_invalid_pagination_returns_422(self, client, params):
        assert (await client.get(ALERTS, params=params)).status_code == 422

    @pytest.fixture
    async def world(self, make_farm, make_outbreak, make_alert):
        o1, o2 = await make_outbreak(virus_type="H5N1"), await make_outbreak(virus_type="H5N6")
        f1, f2, f3 = await make_farm("F1"), await make_farm("F2"), await make_farm("F3")
        a1 = await make_alert(o1, f1, risk_level=RiskLevel.CRITICAL, status=AlertStatus.SENT)
        a2 = await make_alert(o1, f2, risk_level=RiskLevel.LOW, status=AlertStatus.PENDING)
        a3 = await make_alert(o2, f1, risk_level=RiskLevel.HIGH, status=AlertStatus.ACKNOWLEDGED)
        a4 = await make_alert(o2, f3, risk_level=RiskLevel.HIGH, status=AlertStatus.FAILED)
        return {"o1": o1, "o2": o2, "f1": f1, "f2": f2, "f3": f3, "a1": a1, "a2": a2, "a3": a3, "a4": a4}

    async def _ids(self, client, **params):
        r = await client.get(ALERTS, params=params)
        assert r.status_code == 200, r.text
        return {a["id"] for a in r.json()}

    async def test_filter_by_farm(self, client, world):
        assert await self._ids(client, farm_id=str(world["f1"].id)) == {str(world["a1"].id), str(world["a3"].id)}

    async def test_filter_by_outbreak(self, client, world):
        assert await self._ids(client, outbreak_id=str(world["o2"].id)) == {str(world["a3"].id), str(world["a4"].id)}

    async def test_filter_by_status(self, client, world):
        assert await self._ids(client, status="failed") == {str(world["a4"].id)}
        assert await self._ids(client, status="sent") == {str(world["a1"].id)}

    async def test_filter_by_risk_level(self, client, world):
        assert await self._ids(client, risk_level="high") == {str(world["a3"].id), str(world["a4"].id)}

    async def test_combined_filters(self, client, world):
        got = await self._ids(client, outbreak_id=str(world["o2"].id), risk_level="high", status="failed")
        assert got == {str(world["a4"].id)}
        assert await self._ids(client, outbreak_id=str(world["o1"].id), risk_level="high") == set()

    async def test_filter_with_unknown_ids_returns_empty(self, client, world):
        assert await self._ids(client, farm_id=str(uuid.uuid4())) == set()

    @pytest.mark.parametrize("params", [{"status": "done"}, {"risk_level": "extreme"},
                                        {"farm_id": "abc"}, {"outbreak_id": "abc"}])
    async def test_invalid_filter_values_return_422(self, client, params):
        assert (await client.get(ALERTS, params=params)).status_code == 422


# --------------------------------------------------------------------------- #
# GET / POST / PUT / PATCH / DELETE /alerts/{id}
# --------------------------------------------------------------------------- #
class TestAlertCrud:
    async def test_get_alert(self, client, make_farm, make_outbreak, make_alert):
        alert = await make_alert(await make_outbreak(), await make_farm(), message="Nội dung")
        r = await client.get(f"{ALERTS}/{alert.id}")
        assert r.status_code == 200
        assert r.json()["id"] == str(alert.id) and r.json()["message"] == "Nội dung"

    async def test_get_unknown_and_malformed(self, client):
        assert (await client.get(f"{ALERTS}/{uuid.uuid4()}")).status_code == 404
        assert (await client.get(f"{ALERTS}/abc")).status_code == 422

    # ---- tạo thủ công ----
    async def _payload(self, outbreak, farm, **kw):
        data = {"outbreak_id": str(outbreak.id), "farm_id": str(farm.id),
                "risk_level": "high", "message": "Cảnh báo thủ công"}
        data.update(kw)
        return data

    async def test_create_manual_alert_computes_distance(self, client, make_farm, make_outbreak):
        outbreak, farm = await make_outbreak(), await make_farm("A", **point_at(north_km=2.5))
        r = await client.post(ALERTS, json=await self._payload(outbreak, farm))
        assert r.status_code == 201
        body = r.json()
        assert body["distance_km"] == pytest.approx(2.5, rel=0.01)
        assert body["risk_level"] == "high" and body["message"] == "Cảnh báo thủ công"
        assert body["status"] == "pending" and body["sent_at"] is None

    async def test_create_default_risk_level_is_medium(self, client, make_farm, make_outbreak):
        outbreak, farm = await make_outbreak(), await make_farm()
        payload = await self._payload(outbreak, farm)
        payload.pop("risk_level")
        assert (await client.post(ALERTS, json=payload)).json()["risk_level"] == "medium"

    async def test_create_for_inactive_farm_still_computes_distance(self, client, make_farm, make_outbreak):
        outbreak = await make_outbreak()
        farm = await make_farm(is_active=False, **point_at(north_km=3.0))
        body = (await client.post(ALERTS, json=await self._payload(outbreak, farm))).json()
        assert body["distance_km"] == pytest.approx(3.0, rel=0.01)

    async def test_create_for_farm_without_location_has_zero_distance(self, client, make_farm, make_outbreak):
        outbreak, farm = await make_outbreak(), await make_farm(with_location=False)
        assert (await client.post(ALERTS, json=await self._payload(outbreak, farm))).json()["distance_km"] == 0.0

    async def test_create_duplicate_returns_409(self, client, make_farm, make_outbreak):
        outbreak, farm = await make_outbreak(), await make_farm()
        assert (await client.post(ALERTS, json=await self._payload(outbreak, farm))).status_code == 201
        assert (await client.post(ALERTS, json=await self._payload(outbreak, farm))).status_code == 409
        assert len((await client.get(ALERTS)).json()) == 1

    async def test_create_after_generate_returns_409(self, client, make_farm, make_outbreak):
        outbreak, farm = await make_outbreak(), await make_farm("A", **point_at(north_km=1.0))
        await client.post(generate_url(outbreak))
        assert (await client.post(ALERTS, json=await self._payload(outbreak, farm))).status_code == 409

    async def test_create_with_unknown_outbreak_or_farm_returns_404(self, client, make_farm, make_outbreak):
        outbreak, farm = await make_outbreak(), await make_farm()
        bad_outbreak = await self._payload(outbreak, farm, outbreak_id=str(uuid.uuid4()))
        bad_farm = await self._payload(outbreak, farm, farm_id=str(uuid.uuid4()))
        assert (await client.post(ALERTS, json=bad_outbreak)).status_code == 404
        assert (await client.post(ALERTS, json=bad_farm)).status_code == 404

    @pytest.mark.parametrize("override", [
        {"message": "x"}, {"risk_level": "extreme"}, {"farm_id": "abc"}, {"outbreak_id": "abc"},
        {"status": "sent"}, {"distance_km": 1.0},
    ], ids=["message ngắn", "risk sai", "farm_id sai", "outbreak_id sai", "status lạ", "distance lạ"])
    async def test_create_invalid_payload_returns_422(self, client, make_farm, make_outbreak, override):
        outbreak, farm = await make_outbreak(), await make_farm()
        r = await client.post(ALERTS, json=await self._payload(outbreak, farm, **override))
        assert r.status_code == 422

    @pytest.mark.parametrize("missing", ["outbreak_id", "farm_id", "message"])
    async def test_create_missing_required_field_returns_422(self, client, make_farm, make_outbreak, missing):
        outbreak, farm = await make_outbreak(), await make_farm()
        payload = await self._payload(outbreak, farm)
        payload.pop(missing)
        assert (await client.post(ALERTS, json=payload)).status_code == 422

    # ---- acknowledge ----
    @pytest.mark.parametrize("initial", list(AlertStatus), ids=[s.value for s in AlertStatus])
    async def test_acknowledge_from_any_status(self, client, make_farm, make_outbreak, make_alert, initial):
        alert = await make_alert(await make_outbreak(), await make_farm(), status=initial)
        r = await client.patch(f"{ALERTS}/{alert.id}/acknowledge")
        assert r.status_code == 200 and r.json()["status"] == "acknowledged"

    async def test_acknowledge_is_persisted_and_idempotent(self, client, make_farm, make_outbreak, make_alert):
        alert = await make_alert(await make_outbreak(), await make_farm())
        assert (await client.patch(f"{ALERTS}/{alert.id}/acknowledge")).status_code == 200
        assert (await client.patch(f"{ALERTS}/{alert.id}/acknowledge")).status_code == 200
        assert (await client.get(f"{ALERTS}/{alert.id}")).json()["status"] == "acknowledged"

    async def test_acknowledge_keeps_sent_at_and_other_fields(self, client, make_farm, make_outbreak, make_alert):
        sent = datetime(2026, 5, 1, 3, 0, tzinfo=timezone.utc)
        alert = await make_alert(await make_outbreak(), await make_farm(), status=AlertStatus.SENT,
                                 sent_at=sent, message="Giữ nguyên", risk_level=RiskLevel.CRITICAL)
        body = (await client.patch(f"{ALERTS}/{alert.id}/acknowledge")).json()
        assert datetime.fromisoformat(body["sent_at"]) == sent
        assert body["message"] == "Giữ nguyên" and body["risk_level"] == "critical"

    async def test_acknowledge_unknown_and_malformed(self, client):
        assert (await client.patch(f"{ALERTS}/{uuid.uuid4()}/acknowledge")).status_code == 404
        assert (await client.patch(f"{ALERTS}/abc/acknowledge")).status_code == 422

    # ---- update ----
    async def test_update_alert(self, client, make_farm, make_outbreak, make_alert):
        alert = await make_alert(await make_outbreak(), await make_farm())
        r = await client.put(f"{ALERTS}/{alert.id}", json={
            "message": "Nội dung mới", "risk_level": "critical", "status": "sent"})
        body = r.json()
        assert r.status_code == 200
        assert (body["message"], body["risk_level"], body["status"]) == ("Nội dung mới", "critical", "sent")

    async def test_update_partial_keeps_other_fields(self, client, make_farm, make_outbreak, make_alert):
        alert = await make_alert(await make_outbreak(), await make_farm(), message="Cũ", risk_level=RiskLevel.LOW)
        body = (await client.put(f"{ALERTS}/{alert.id}", json={"message": "Mới"})).json()
        assert body["message"] == "Mới" and body["risk_level"] == "low"

    async def test_update_empty_body_changes_nothing(self, client, make_farm, make_outbreak, make_alert):
        alert = await make_alert(await make_outbreak(), await make_farm(), message="Cũ")
        r = await client.put(f"{ALERTS}/{alert.id}", json={})
        assert r.status_code == 200 and r.json()["message"] == "Cũ"

    @pytest.mark.parametrize("body", [{"message": "x"}, {"risk_level": "extreme"}, {"status": "done"},
                                      {"distance_km": 3}, {"farm_id": str(uuid.uuid4())}],
                             ids=["message ngắn", "risk sai", "status sai", "distance lạ", "farm_id lạ"])
    async def test_update_invalid_returns_422(self, client, make_farm, make_outbreak, make_alert, body):
        alert = await make_alert(await make_outbreak(), await make_farm())
        assert (await client.put(f"{ALERTS}/{alert.id}", json=body)).status_code == 422

    async def test_update_unknown_and_malformed(self, client):
        assert (await client.put(f"{ALERTS}/{uuid.uuid4()}", json={"message": "abc"})).status_code == 404
        assert (await client.put(f"{ALERTS}/abc", json={"message": "abc"})).status_code == 422

    # ---- delete ----
    async def test_delete_alert(self, client, make_farm, make_outbreak, make_alert):
        outbreak, farm = await make_outbreak(), await make_farm()
        alert = await make_alert(outbreak, farm)
        r = await client.delete(f"{ALERTS}/{alert.id}")
        assert r.status_code == 204 and r.content == b""
        assert (await client.get(f"{ALERTS}/{alert.id}")).status_code == 404
        assert (await client.delete(f"{ALERTS}/{alert.id}")).status_code == 404
        # farm và ổ dịch vẫn còn
        assert (await client.get(f"/api/v1/farms/{farm.id}")).status_code == 200
        assert (await client.get(f"{OUTBREAKS}/{outbreak.id}")).status_code == 200

    async def test_delete_malformed_id(self, client):
        assert (await client.delete(f"{ALERTS}/abc")).status_code == 422

    async def test_alert_can_be_regenerated_after_delete(self, client, make_farm, make_outbreak):
        outbreak = await make_outbreak()
        await make_farm("A", **point_at(north_km=1.0))
        [alert] = (await client.post(generate_url(outbreak))).json()
        await client.delete(f"{ALERTS}/{alert['id']}")
        assert len((await client.post(generate_url(outbreak))).json()) == 1


# --------------------------------------------------------------------------- #
# Luồng đầu-cuối: tạo ổ dịch mới -> cảnh báo trang trại gần
# --------------------------------------------------------------------------- #
class TestEndToEndFlow:
    async def test_new_outbreak_alerts_nearby_farms(self, client):
        from tests.helpers import farm_payload, outbreak_payload

        near_loc, far_loc = point_at(north_km=2.0), point_at(north_km=20.0)
        for name, loc in (("Trại gần", near_loc), ("Trại xa", far_loc)):
            r = await client.post("/api/v1/farms", json=farm_payload(
                name=name, location={"latitude": loc["lat"], "longitude": loc["lon"]}))
            assert r.status_code == 201

        outbreak = (await client.post(OUTBREAKS, json=outbreak_payload())).json()
        nearby = (await client.get(f"{OUTBREAKS}/{outbreak['id']}/nearby-farms")).json()
        assert [i["farm"]["name"] for i in nearby] == ["Trại gần"]

        alerts = (await client.post(f"{ALERTS}/outbreaks/{outbreak['id']}/generate")).json()
        assert len(alerts) == 1 and alerts[0]["risk_level"] == "high"
        assert alerts[0]["farm_id"] == nearby[0]["farm"]["id"]

        ack = await client.patch(f"{ALERTS}/{alerts[0]['id']}/acknowledge")
        assert ack.json()["status"] == "acknowledged"
        assert (await client.post(f"{ALERTS}/outbreaks/{outbreak['id']}/generate")).json() == []
