"""Test services/notification_service.py (interface Notifier + ConsoleNotifier). Không cần database."""
import inspect
import logging

import pytest

from app.models.alert import Alert
from app.models.enums import RiskLevel
from app.models.farm import Farm
from app.services.notification_service import ConsoleNotifier, Notifier


@pytest.fixture
def alert() -> Alert:
    return Alert(risk_level=RiskLevel.CRITICAL, message="Ổ dịch H5N1 cách trại 0.50 km")


@pytest.fixture
def farm() -> Farm:
    return Farm(name="Trại A", owner_name="Anh B")


class TestNotifierInterface:
    def test_notifier_is_abstract(self):
        with pytest.raises(TypeError):
            Notifier()  # type: ignore[abstract]

    def test_subclass_without_send_cannot_be_instantiated(self):
        class Incomplete(Notifier):
            pass

        with pytest.raises(TypeError):
            Incomplete()  # type: ignore[abstract]

    def test_send_is_a_coroutine_function(self):
        assert inspect.iscoroutinefunction(Notifier.send)
        assert inspect.iscoroutinefunction(ConsoleNotifier.send)

    def test_console_notifier_implements_interface(self):
        assert issubclass(ConsoleNotifier, Notifier)
        assert isinstance(ConsoleNotifier(), Notifier)

    async def test_custom_notifier_can_be_plugged_in(self, alert, farm):
        class Recorder(Notifier):
            def __init__(self):
                self.sent = []

            async def send(self, alert, farm):
                self.sent.append((alert, farm))

        recorder = Recorder()
        await recorder.send(alert, farm)
        assert recorder.sent == [(alert, farm)]


class TestConsoleNotifier:
    async def test_prints_risk_farm_and_message(self, alert, farm, capsys):
        await ConsoleNotifier().send(alert, farm)
        out = capsys.readouterr().out
        assert "[ConsoleNotifier] CRITICAL -> Trại A: Ổ dịch H5N1 cách trại 0.50 km" in out

    async def test_logs_at_info_level(self, alert, farm, caplog):
        caplog.set_level(logging.INFO, logger="app.services.notification_service")
        await ConsoleNotifier().send(alert, farm)
        messages = [r.getMessage() for r in caplog.records]
        assert any("Trại A" in m and "critical" in m and "Anh B" in m for m in messages)

    async def test_returns_none(self, alert, farm):
        assert await ConsoleNotifier().send(alert, farm) is None

    @pytest.mark.parametrize("risk", list(RiskLevel), ids=[r.value for r in RiskLevel])
    async def test_every_risk_level_is_printed_upper_case(self, risk, farm, capsys):
        await ConsoleNotifier().send(Alert(risk_level=risk, message="m"), farm)
        assert f"[ConsoleNotifier] {risk.value.upper()} ->" in capsys.readouterr().out
