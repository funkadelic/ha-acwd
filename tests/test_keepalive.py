"""Tests for the randomized session keepalive between polls."""

import logging
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.acwd import async_setup_entry
from custom_components.acwd.const import DOMAIN
from custom_components.acwd.coordinator import KEEPALIVE_MINUTES, KEEPALIVE_RETRY_MINUTES, ACWDDataUpdateCoordinator, _ago


def _coordinator(hass, logged_in=True, **data):
    client = MagicMock()
    client.logged_in = logged_in
    entry = MockConfigEntry(domain=DOMAIN, data={"username": "u", "password": "p", **data})  # NOSONAR
    return ACWDDataUpdateCoordinator(hass, client, entry)


async def _fire_after(hass, minutes):
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=minutes))
    await hass.async_block_till_done()


@pytest.mark.asyncio
class TestKeepalive:
    """The keepalive touches the session at random 12 to 20 minute gaps and never logs in."""

    async def test_delay_is_random_within_range(self, hass):
        """Each keepalive is scheduled a random 12 to 20 minutes out."""
        coordinator = _coordinator(hass)
        with (
            patch("custom_components.acwd.coordinator.async_call_later") as call_later,
            patch("custom_components.acwd.coordinator._RANDOM.uniform", side_effect=[12.0, 19.5]) as uniform,
        ):
            coordinator.async_schedule_keepalive()
            coordinator.async_schedule_keepalive()

        assert KEEPALIVE_MINUTES == (12, 20)
        uniform.assert_called_with(12, 20)
        assert [c.args[1] for c in call_later.call_args_list] == [12 * 60, 19.5 * 60]

    async def test_probes_session_and_reschedules(self, hass):
        """When due, the session is probed once, nothing logs in, and the next keepalive is scheduled."""
        coordinator = _coordinator(hass)
        coordinator.async_schedule_keepalive()

        await _fire_after(hass, 21)
        coordinator.client.session_valid.assert_called_once()
        coordinator.client.login.assert_not_called()

        await _fire_after(hass, 42)
        assert coordinator.client.session_valid.call_count == 2
        coordinator.client.login.assert_not_called()
        coordinator.async_cancel_keepalive()

    async def test_skips_when_not_logged_in(self, hass):
        """With no session there is nothing to keep alive."""
        coordinator = _coordinator(hass, logged_in=False)
        coordinator.async_schedule_keepalive()

        await _fire_after(hass, 21)
        coordinator.client.session_valid.assert_not_called()

        coordinator.client.logged_in = True  # the skip re-armed the timer
        await _fire_after(hass, 42)
        coordinator.client.session_valid.assert_called_once()
        coordinator.client.login.assert_not_called()
        coordinator.async_cancel_keepalive()

    async def test_skips_while_session_in_use(self, hass):
        """A poll or service holding the lock is already using the session."""
        coordinator = _coordinator(hass)
        coordinator.async_schedule_keepalive()

        async with coordinator.client_lock:
            await _fire_after(hass, 21)
            await _fire_after(hass, 42)
        coordinator.client.session_valid.assert_not_called()

        await _fire_after(hass, 63)  # still re-armed after two skips
        coordinator.client.session_valid.assert_called_once()
        coordinator.client.login.assert_not_called()
        coordinator.async_cancel_keepalive()

    async def test_probe_failure_retries_once_soon(self, hass, caplog):
        """A failed probe is logged and retried once a few minutes later, then the normal cadence resumes."""
        coordinator = _coordinator(hass)
        coordinator.client.session_valid.side_effect = OSError("down")

        with (
            caplog.at_level(logging.DEBUG, logger="custom_components.acwd"),
            patch("custom_components.acwd.coordinator._RANDOM.uniform", return_value=15),
        ):
            assert KEEPALIVE_RETRY_MINUTES == 2
            coordinator.async_schedule_keepalive()
            await _fire_after(hass, 16)  # fails, retry due in 2 minutes
            await _fire_after(hass, 3)
            assert coordinator.client.session_valid.call_count == 2
            await _fire_after(hass, 10)  # the failed retry did not retry again
            assert coordinator.client.session_valid.call_count == 2
            await _fire_after(hass, 16)  # the normal cadence resumes, and this failure gets its own retry
            await _fire_after(hass, 3)
            coordinator.async_cancel_keepalive()
        assert coordinator.client.session_valid.call_count == 4
        assert "Session keepalive failed: down" in caplog.text
        coordinator.client.login.assert_not_called()

    async def test_failure_after_unload_does_not_rearm(self, hass):
        """A probe that fails after the keepalive was cancelled schedules nothing."""
        coordinator = _coordinator(hass)

        def fail():
            coordinator.async_cancel_keepalive()
            raise OSError("down")

        coordinator.client.session_valid.side_effect = fail
        coordinator.async_schedule_keepalive()
        await _fire_after(hass, 21)
        await _fire_after(hass, 60)
        coordinator.client.session_valid.assert_called_once()

    async def test_expired_session_stops_probing(self, hass):
        """Once a probe finds the session expired, later keepalives skip until a poll logs in again."""
        coordinator = _coordinator(hass)
        coordinator.client.session_valid.return_value = False
        coordinator.async_schedule_keepalive()

        await _fire_after(hass, 21)
        assert coordinator.client.logged_in is False
        await _fire_after(hass, 42)
        coordinator.client.session_valid.assert_called_once()
        coordinator.client.login.assert_not_called()
        coordinator.async_cancel_keepalive()

    async def test_expiry_logs_session_age(self, hass, freezer, caplog):
        """An expired session logs how long ago it started and was last seen alive."""
        started = dt_util.utcnow() - timedelta(hours=3)
        coordinator = _coordinator(hass, session_started=started.timestamp())
        coordinator.client.session_valid.side_effect = [True, False]

        with (
            caplog.at_level(logging.INFO, logger="custom_components.acwd"),
            patch("custom_components.acwd.coordinator._RANDOM.uniform", return_value=15),
        ):
            coordinator.async_schedule_keepalive()
            for _ in range(2):
                freezer.tick(timedelta(minutes=15))
                async_fire_time_changed(hass)
                await hass.async_block_till_done()
            coordinator.async_cancel_keepalive()

        assert "Portal session expired; started 3:30:00 ago, last confirmed alive 0:15:00 ago" in caplog.text

    async def test_restored_session_counts_alive_from_login(self, hass, caplog):
        """Before any probe, a restored session was last known alive when it logged in."""
        started = dt_util.utcnow() - timedelta(hours=2)
        coordinator = _coordinator(hass, session_started=started.timestamp())
        coordinator.client.session_valid.return_value = False

        with caplog.at_level(logging.INFO, logger="custom_components.acwd"):
            coordinator.async_schedule_keepalive()
            await _fire_after(hass, 21)
            coordinator.async_cancel_keepalive()

        assert "Portal session expired; started 2:00:00 ago, last confirmed alive 2:00:00 ago" in caplog.text

    @pytest.mark.parametrize(("confirmed_hours_ago", "logged"), [(0.25, "0:15:00"), (5, "3:00:00"), (None, "3:00:00")])
    async def test_restored_confirmation_survives_restart(self, hass, caplog, confirmed_hours_ago, logged):
        """A saved last-alive time is used, unless it predates the saved login."""
        now = dt_util.utcnow()
        data = {"session_started": (now - timedelta(hours=3)).timestamp()}
        if confirmed_hours_ago is not None:
            data["session_confirmed"] = (now - timedelta(hours=confirmed_hours_ago)).timestamp()
        coordinator = _coordinator(hass, **data)
        coordinator.client.session_valid.return_value = False

        with caplog.at_level(logging.INFO, logger="custom_components.acwd"):
            coordinator.async_schedule_keepalive()
            await _fire_after(hass, 21)
            coordinator.async_cancel_keepalive()

        assert f"last confirmed alive {logged} ago" in caplog.text

    async def test_save_confirmed_writes_only_changes(self, hass):
        """Stopping saves the last-alive time once; an unchanged time is not rewritten."""
        coordinator = _coordinator(hass, session_started=1000.0)
        coordinator.entry.add_to_hass(hass)
        coordinator._session_confirmed = 2000.0
        with patch.object(hass.config_entries, "async_update_entry", wraps=hass.config_entries.async_update_entry) as update:
            coordinator.async_save_confirmed()
            coordinator.async_save_confirmed()
        update.assert_called_once()
        assert coordinator.entry.data["session_confirmed"] == 2000.0

    async def test_expiry_with_no_recorded_times(self, hass, caplog):
        """A session whose start was never saved logs its age as unknown."""
        coordinator = _coordinator(hass)
        coordinator.client.session_valid.return_value = False

        with caplog.at_level(logging.INFO, logger="custom_components.acwd"):
            coordinator.async_schedule_keepalive()
            await _fire_after(hass, 21)
            coordinator.async_cancel_keepalive()

        assert "Portal session expired; started unknown ago, last confirmed alive unknown ago" in caplog.text

    async def test_cancel_stops_it_and_is_safe_twice(self, hass):
        """Cancelled keepalives never fire; cancelling again does nothing."""
        coordinator = _coordinator(hass)
        coordinator.async_schedule_keepalive()
        coordinator.async_cancel_keepalive()
        coordinator.async_cancel_keepalive()

        await _fire_after(hass, 21)
        coordinator.client.session_valid.assert_not_called()

    async def test_setup_starts_keepalive_and_unload_cancels_it(self, hass):
        """Setup schedules the keepalive and a stop-time save, and unload removes both."""
        entry = MagicMock()
        entry.data = {"username": "u", "password": "p"}  # NOSONAR
        with (
            patch("custom_components.acwd.ACWDClient"),
            patch("custom_components.acwd.ACWDDataUpdateCoordinator") as coord_cls,
            patch.object(hass.config_entries, "async_forward_entry_setups", AsyncMock()),
        ):
            coord = coord_cls.return_value
            coord.async_config_entry_first_refresh = AsyncMock()
            before = hass.bus.async_listeners().get(EVENT_HOMEASSISTANT_STOP, 0)
            await async_setup_entry(hass, entry)

        coord.async_schedule_keepalive.assert_called_once()
        assert hass.bus.async_listeners()[EVENT_HOMEASSISTANT_STOP] == before + 1
        cancel, stop_listener = (c.args[0] for c in entry.async_on_unload.call_args_list)
        assert cancel is coord.async_cancel_keepalive
        hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
        await hass.async_block_till_done()
        coord.async_save_confirmed.assert_called_once()
        remaining = hass.bus.async_listeners()[EVENT_HOMEASSISTANT_STOP]  # firing drops HA's one-shot listeners
        stop_listener()
        assert hass.bus.async_listeners().get(EVENT_HOMEASSISTANT_STOP, 0) == remaining - 1


@pytest.mark.parametrize(("elapsed", "text"), [(-30, "0:00:00"), (90061, "1 day, 1:01:01")])
def test_ago_clamps_and_shows_days(elapsed, text):
    """A start in the future reads as zero; ages past a day include the days."""
    assert _ago(1000.0, 1000.0 + elapsed) == text
