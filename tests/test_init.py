"""Tests for ACWD __init__.py service lifecycle.

Validates the domain-level service registration contract (SRVC-01, SRVC-02, QUAL-03)
implemented in Phase 2 Plan 02.
"""

import asyncio
import datetime
import logging
import threading
from unittest.mock import AsyncMock, MagicMock, Mock, call, patch

import pytest
import requests
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState, current_entry
from homeassistant.core import CoreState
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady, HomeAssistantError, ServiceValidationError
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.acwd import (
    DOMAIN,
    PLATFORMS,
    SERVICE_IMPORT_DAILY,
    SERVICE_IMPORT_HOURLY,
    _async_wait_for_saved_statistics,
    _get_coordinator,
    _loaded_coordinators,
    async_setup,
    async_setup_entry,
    async_unload_entry,
    handle_import_daily,
    handle_import_hourly,
)
from custom_components.acwd.const import DATE_FORMAT_SLASH_MDY, DEFAULT_RATE_PER_UNIT
from tests.helpers import load_coordinators as _load_coordinators
from tests.helpers import make_mock_coordinator as _make_mock_coordinator
from tests.helpers import make_mock_entry as _make_mock_entry
from tests.helpers import make_mock_hass as _make_mock_hass
from tests.test_acwd_api import _bind_meter_response, _load_water_usage_response, _usage_page_response
from tests.test_acwd_api_mfa import BILLING, _code_login_get, _code_login_post

# ---------------------------------------------------------------------------
# SRVC-01: Domain-level service registration
# ---------------------------------------------------------------------------


class TestServiceRegistration:
    """Tests for SRVC-01: services registered in async_setup at domain level."""

    async def test_async_setup_registers_services(self):
        """async_setup registers both services, with their handler and schema, exactly once each."""
        from custom_components.acwd import (
            SERVICE_IMPORT_DAILY_SCHEMA,
            SERVICE_IMPORT_HOURLY_SCHEMA,
            handle_import_daily,
            handle_import_hourly,
        )

        hass = _make_mock_hass()
        await async_setup(hass, {})

        assert hass.services.has_service.call_args_list == [
            call(DOMAIN, SERVICE_IMPORT_HOURLY),
            call(DOMAIN, SERVICE_IMPORT_DAILY),
        ]
        assert hass.services.async_register.call_args_list == [
            call(DOMAIN, SERVICE_IMPORT_HOURLY, handle_import_hourly, schema=SERVICE_IMPORT_HOURLY_SCHEMA),
            call(DOMAIN, SERVICE_IMPORT_DAILY, handle_import_daily, schema=SERVICE_IMPORT_DAILY_SCHEMA),
        ]

    async def test_async_setup_idempotent(self):
        """async_setup skips registration if services already exist."""
        hass = _make_mock_hass()
        hass.services.has_service = Mock(return_value=True)

        await async_setup(hass, {})

        hass.services.async_register.assert_not_called()

    async def test_async_setup_returns_true(self):
        """async_setup returns True on success."""
        hass = _make_mock_hass()
        result = await async_setup(hass, {})
        assert result is True

    async def test_async_setup_entry_does_not_register_services(self):
        """async_setup_entry must NOT register services (registration moved to async_setup)."""
        hass = _make_mock_hass()
        entry = _make_mock_entry()

        with patch("custom_components.acwd.ACWDDataUpdateCoordinator") as mock_coord_cls:
            mock_coord = MagicMock()
            mock_coord.async_config_entry_first_refresh = AsyncMock()
            mock_coord_cls.return_value = mock_coord

            await async_setup_entry(hass, entry)

        hass.services.async_register.assert_not_called()

    async def test_async_setup_entry_wires_client_coordinator_and_platforms(self):
        """async_setup_entry builds the client and coordinator with the right args and wires everything up."""
        hass = _make_mock_hass()
        entry = _make_mock_entry()

        with (
            patch("custom_components.acwd.ACWDClient") as mock_client_cls,
            patch("custom_components.acwd.ACWDDataUpdateCoordinator") as mock_coord_cls,
        ):
            mock_client = MagicMock()
            mock_client_cls.return_value = mock_client
            mock_coord = MagicMock()
            mock_coord.async_config_entry_first_refresh = AsyncMock()
            mock_coord_cls.return_value = mock_coord

            result = await async_setup_entry(hass, entry)

        assert result is True
        mock_client_cls.assert_called_once_with("test_user", "test_pass")
        mock_client.restore_session.assert_called_once_with(None)
        mock_coord_cls.assert_called_once_with(hass, mock_client, entry)
        assert entry.runtime_data is mock_coord
        hass.config_entries.async_forward_entry_setups.assert_called_once_with(entry, PLATFORMS)

    async def test_async_setup_entry_restores_session_cookies(self):
        """Saved session cookies in the entry are handed to the client."""
        hass = _make_mock_hass()
        entry = _make_mock_entry()
        entry.data = {**entry.data, "session_cookies": {"ASP.NET_SessionId": "abc"}}

        with (
            patch("custom_components.acwd.ACWDClient") as mock_client_cls,
            patch("custom_components.acwd.ACWDDataUpdateCoordinator") as mock_coord_cls,
        ):
            mock_coord_cls.return_value.async_config_entry_first_refresh = AsyncMock()
            await async_setup_entry(hass, entry)

        mock_client_cls.return_value.restore_session.assert_called_once_with({"ASP.NET_SessionId": "abc"})


# ---------------------------------------------------------------------------
# Unload keeps services registered
# ---------------------------------------------------------------------------


class TestServiceUnregistration:
    """Unloading never removes services, so they survive an integration reload."""

    async def test_last_entry_keeps_services(self):
        """Unloading the last entry logs out but leaves both services registered."""
        hass = _make_mock_hass()
        entry = _make_mock_entry("entry_a")
        coordinator = _make_mock_coordinator(entry)

        entry.runtime_data = coordinator

        await async_unload_entry(hass, entry)

        hass.config_entries.async_unload_platforms.assert_called_once_with(entry, PLATFORMS)
        hass.services.async_remove.assert_not_called()
        coordinator.client.logout.assert_called_once()

    async def test_unload_logout_waits_for_in_flight_session(self):
        """Unload logs out only after an in-flight poll or service call releases the client lock."""
        hass = _make_mock_hass()
        entry = _make_mock_entry("entry_a")
        coordinator = _make_mock_coordinator(entry)
        entry.runtime_data = coordinator

        async with coordinator.async_session():
            unload = asyncio.create_task(async_unload_entry(hass, entry))
            for _ in range(5):
                await asyncio.sleep(0)
            coordinator.client.logout.assert_not_called()
        assert await unload is True
        coordinator.client.logout.assert_called_once()

    async def test_unload_logout_failure_is_silenced(self):
        """A failing logout on unload is swallowed and the unload still succeeds."""
        hass = _make_mock_hass()
        entry = _make_mock_entry("entry_a")
        coordinator = _make_mock_coordinator(entry)
        coordinator.client.logout.side_effect = RuntimeError("logout failed")
        entry.runtime_data = coordinator

        assert await async_unload_entry(hass, entry) is True

    async def test_unload_failure_skips_cleanup(self):
        """When platform unload fails, the session stays open and services stay registered."""
        hass = _make_mock_hass()
        entry = _make_mock_entry("entry_a")
        coordinator = _make_mock_coordinator(entry)

        entry.runtime_data = coordinator
        hass.config_entries.async_unload_platforms = AsyncMock(return_value=False)

        result = await async_unload_entry(hass, entry)

        assert result is False
        hass.services.async_remove.assert_not_called()
        coordinator.client.logout.assert_not_called()


# ---------------------------------------------------------------------------
# QUAL-03: ServiceValidationError on invalid inputs
# ---------------------------------------------------------------------------


class TestServiceValidation:
    """Tests for QUAL-03: ServiceValidationError raised for invalid service call inputs."""

    async def test_future_date_raises_validation_error(self):
        """A future date (today or later) raises ServiceValidationError."""

        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        future_date = datetime.date(2099, 1, 1)
        call = MagicMock()
        call.hass = hass
        call.data = {"date": future_date, "granularity": "hourly"}

        with pytest.raises(ServiceValidationError):
            await handle_import_hourly(call)

    async def test_today_date_raises_validation_error(self):
        """A date exactly equal to today raises ServiceValidationError (boundary of >=)."""

        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        today = dt_util.now().date()  # HA clock, as the handler uses; the local date differs near midnight UTC
        call = MagicMock()
        call.hass = hass
        call.data = {"date": today, "granularity": "hourly"}

        with pytest.raises(ServiceValidationError):
            await handle_import_hourly(call)

    async def test_valid_past_date_no_validation_error(self):
        """A past date does not raise ServiceValidationError and calls downstream APIs with correct args."""

        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        past_date = datetime.date.today() - datetime.timedelta(days=2)
        hourly_records = [{"Hourly": "12:00 AM", "UsageValue": 1.0}]
        call_obj = MagicMock()
        call_obj.hass = hass
        call_obj.data = {"date": past_date, "granularity": "hourly"}

        with (
            patch(
                "custom_components.acwd.async_import_hourly_statistics",
                new_callable=AsyncMock,
            ) as mock_import,
            patch("custom_components.acwd.local_midnight") as mock_midnight,
        ):
            mock_client = coordinator.client
            mock_client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": hourly_records}
            mock_client.meter_number = "230057301"

            await handle_import_hourly(call_obj)

            mock_client.get_usage_data.assert_called_once_with("H", None, None, past_date.strftime(DATE_FORMAT_SLASH_MDY), "H")
            mock_midnight.assert_called_once_with(past_date)
            mock_import.assert_called_once_with(
                hass, "230057301", hourly_records, mock_midnight.return_value, DEFAULT_RATE_PER_UNIT
            )
            mock_client.logout.assert_not_called()

    async def test_entry_id_selects_matching_coordinator_credentials(self):
        """entry_id in call.data picks the matching coordinator, whose client serves the call."""

        hass = _make_mock_hass()
        entry_a = _make_mock_entry("entry_a")
        entry_a.data = {"username": "user_a", "password": "pass_a"}
        entry_b = _make_mock_entry("entry_b")
        entry_b.data = {"username": "user_b", "password": "pass_b"}
        coordinator_a = _make_mock_coordinator(entry_a)
        coordinator_b = _make_mock_coordinator(entry_b)
        _load_coordinators(hass, {"entry_a": coordinator_a, "entry_b": coordinator_b})

        past_date = datetime.date.today() - datetime.timedelta(days=2)
        call_obj = MagicMock()
        call_obj.hass = hass
        call_obj.data = {"date": past_date, "granularity": "hourly", "entry_id": "entry_b"}

        with (
            patch(
                "custom_components.acwd.async_import_hourly_statistics",
                new_callable=AsyncMock,
            ),
        ):
            mock_client = coordinator_b.client
            mock_client.get_usage_data.return_value = {
                "objUsageGenerationResultSetTwo": [{"Hourly": "12:00 AM", "UsageValue": 1.0}]
            }
            mock_client.meter_number = "230057301"

            await handle_import_hourly(call_obj)

            coordinator_b.client.get_usage_data.assert_called_once()
            coordinator_a.client.get_usage_data.assert_not_called()

    async def test_no_config_raises_error(self):
        """With no loaded ACWD entry, the handler raises HomeAssistantError."""

        hass = _make_mock_hass()
        hass.config_entries.async_loaded_entries.return_value = []

        past_date = datetime.date.today() - datetime.timedelta(days=2)
        call = MagicMock()
        call.hass = hass
        call.data = {"date": past_date, "granularity": "hourly"}

        with pytest.raises(HomeAssistantError):
            await handle_import_hourly(call)

    async def test_daily_invalid_range_raises_validation_error(self):
        """start_date > end_date raises ServiceValidationError."""

        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        call = MagicMock()
        call.hass = hass
        call.data = {
            "start_date": datetime.date(2025, 12, 10),
            "end_date": datetime.date(2025, 12, 5),
        }

        with pytest.raises(ServiceValidationError):
            await handle_import_daily(call)

    async def test_daily_equal_dates_no_validation_error(self):
        """start_date == end_date does not raise (boundary of the > comparison)."""

        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        same_date = datetime.date(2025, 12, 5)
        call_obj = MagicMock()
        call_obj.hass = hass
        call_obj.data = {"start_date": same_date, "end_date": same_date}

        with (
            patch(
                "custom_components.acwd.async_import_daily_statistics",
                new_callable=AsyncMock,
            ),
        ):
            mock_client = coordinator.client
            mock_client.meter_number = "230057301"
            mock_client.get_usage_data.return_value = {
                "objUsageGenerationResultSetTwo": [{"Date": "12/05/2025", "UsageValue": 50.0}]
            }

            await handle_import_daily(call_obj)

    async def test_daily_valid_range_no_validation_error(self):
        """A valid past date range does not raise ServiceValidationError and calls downstream APIs with correct args."""

        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        start_date = datetime.date(2025, 12, 1)
        end_date = datetime.date(2025, 12, 5)
        daily_records = [{"Date": "12/01/2025", "UsageValue": 50.0}]
        call_obj = MagicMock()
        call_obj.hass = hass
        call_obj.data = {"start_date": start_date, "end_date": end_date}

        with (
            patch(
                "custom_components.acwd.async_import_daily_statistics",
                new_callable=AsyncMock,
            ) as mock_import_daily,
        ):
            mock_client = coordinator.client
            mock_client.meter_number = "230057301"
            mock_client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": daily_records}

            await handle_import_daily(call_obj)

            mock_client.get_usage_data.assert_called_once_with(
                "D", start_date.strftime(DATE_FORMAT_SLASH_MDY), end_date.strftime(DATE_FORMAT_SLASH_MDY)
            )
            mock_import_daily.assert_called_once_with(hass, "230057301", daily_records)
            mock_client.logout.assert_not_called()

    async def test_daily_entry_id_selects_matching_coordinator_credentials(self):
        """entry_id in call.data picks the matching coordinator, whose client serves the call."""

        hass = _make_mock_hass()
        entry_a = _make_mock_entry("entry_a")
        entry_a.data = {"username": "user_a", "password": "pass_a"}
        entry_b = _make_mock_entry("entry_b")
        entry_b.data = {"username": "user_b", "password": "pass_b"}
        coordinator_a = _make_mock_coordinator(entry_a)
        coordinator_b = _make_mock_coordinator(entry_b)
        _load_coordinators(hass, {"entry_a": coordinator_a, "entry_b": coordinator_b})

        call_obj = MagicMock()
        call_obj.hass = hass
        call_obj.data = {
            "start_date": datetime.date(2025, 12, 1),
            "end_date": datetime.date(2025, 12, 5),
            "entry_id": "entry_b",
        }

        with (
            patch(
                "custom_components.acwd.async_import_daily_statistics",
                new_callable=AsyncMock,
            ),
        ):
            mock_client = coordinator_b.client
            mock_client.meter_number = "230057301"
            mock_client.get_usage_data.return_value = {
                "objUsageGenerationResultSetTwo": [{"Date": "12/01/2025", "UsageValue": 50.0}]
            }

            await handle_import_daily(call_obj)

            coordinator_b.client.get_usage_data.assert_called_once()
            coordinator_a.client.get_usage_data.assert_not_called()


# ---------------------------------------------------------------------------
# _get_coordinator: entry_id disambiguation logic
# ---------------------------------------------------------------------------


def _add_entry(hass, entry_id, state=ConfigEntryState.LOADED, disabled_by=None):
    """Add an ACWD entry; a loaded one gets a coordinator as its runtime data."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id=entry_id, state=state, disabled_by=disabled_by)
    if state is ConfigEntryState.LOADED:
        entry.runtime_data = MagicMock()
    entry.add_to_hass(hass)
    return entry


class TestGetCoordinator:
    """Tests for _get_coordinator entry_id lookup and multi-entry disambiguation."""

    async def test_entry_id_found(self, hass):
        """Returns coordinator when entry_id matches a loaded entry, even with others set up."""
        entry = _add_entry(hass, "entry_a")
        _add_entry(hass, "entry_b", state=ConfigEntryState.SETUP_RETRY)
        assert _get_coordinator(hass, "entry_a") is entry.runtime_data

    async def test_entry_id_not_found(self, hass):
        """Raises ServiceValidationError when entry_id doesn't match a loaded entry."""
        _add_entry(hass, "entry_a")
        with pytest.raises(ServiceValidationError, match="Unknown entry_id"):
            _get_coordinator(hass, "nonexistent")

    async def test_single_entry_no_entry_id(self, hass):
        """Returns the only coordinator when no entry_id is given; a disabled entry does not count."""
        entry = _add_entry(hass, "entry_a")
        _add_entry(hass, "entry_off", state=ConfigEntryState.NOT_LOADED, disabled_by=ConfigEntryDisabler.USER)
        assert _get_coordinator(hass, None) is entry.runtime_data

    async def test_no_loaded_entries(self, hass):
        """Raises HomeAssistantError when no entry is loaded."""
        _add_entry(hass, "entry_a", state=ConfigEntryState.SETUP_ERROR)
        with pytest.raises(HomeAssistantError, match="no active configuration entries"):
            _get_coordinator(hass, None)

    @pytest.mark.parametrize("other_state", [ConfigEntryState.LOADED, ConfigEntryState.NOT_LOADED, ConfigEntryState.SETUP_ERROR])
    async def test_multiple_entries_no_entry_id(self, hass, other_state):
        """An account that is loaded, reloading or awaiting reauth makes an implicit call ambiguous."""
        _add_entry(hass, "entry_a")
        _add_entry(hass, "entry_b", state=other_state)
        with pytest.raises(ServiceValidationError, match=r"Multiple ACWD entries.*entry_a, entry_b"):
            _get_coordinator(hass, None)


# ---------------------------------------------------------------------------
# handle_import_hourly: error paths
# ---------------------------------------------------------------------------


class TestHandleImportHourlyErrors:
    """Tests for handle_import_hourly error paths beyond validation."""

    async def test_login_failure_raises_error(self):
        """A rejected login in the shared session raises HomeAssistantError before any portal fetch."""

        coordinator = _make_stub_coordinator()
        coordinator.client.login.return_value = False
        hass = coordinator.hass
        _load_coordinators(hass, {coordinator.entry.entry_id: coordinator})

        past_date = datetime.date.today() - datetime.timedelta(days=2)
        call = MagicMock()
        call.hass = hass
        call.data = {"date": past_date, "granularity": "hourly"}

        with (
            patch("custom_components.acwd.async_import_hourly_statistics", new_callable=AsyncMock) as mock_import,
            pytest.raises(HomeAssistantError, match="Failed to login"),
        ):
            await handle_import_hourly(call)

        coordinator.client.get_usage_data.assert_not_called()
        mock_import.assert_not_called()

    async def test_no_data_returned_raises_error(self):
        """API returning None raises HomeAssistantError."""

        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        past_date = datetime.date.today() - datetime.timedelta(days=2)
        call = MagicMock()
        call.hass = hass
        call.data = {"date": past_date, "granularity": "hourly"}

        mock_client = coordinator.client
        mock_client.get_usage_data.return_value = None

        with pytest.raises(HomeAssistantError, match="No data returned"):
            await handle_import_hourly(call)

    async def test_no_meter_number_raises_error(self):
        """Missing meter number raises HomeAssistantError."""

        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        past_date = datetime.date.today() - datetime.timedelta(days=2)
        call = MagicMock()
        call.hass = hass
        call.data = {"date": past_date, "granularity": "hourly"}

        mock_client = coordinator.client
        mock_client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": [{"Hourly": "12:00 AM", "UsageValue": 1.0}]}
        mock_client.meter_number = None

        with pytest.raises(HomeAssistantError, match="Meter number not available"):
            await handle_import_hourly(call)

    async def test_no_hourly_records_raises_error(self):
        """Empty hourly records list raises HomeAssistantError."""

        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        past_date = datetime.date.today() - datetime.timedelta(days=2)
        call = MagicMock()
        call.hass = hass
        call.data = {"date": past_date, "granularity": "hourly"}

        mock_client = coordinator.client
        mock_client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": []}
        mock_client.meter_number = "230057301"

        with pytest.raises(HomeAssistantError, match="No usage records available"):
            await handle_import_hourly(call)


# ---------------------------------------------------------------------------
# handle_import_daily: error paths
# ---------------------------------------------------------------------------


class TestHandleImportDailyErrors:
    """Tests for handle_import_daily error paths beyond validation."""

    async def test_login_failure_raises_error(self):
        """A rejected login in the shared session raises HomeAssistantError before any portal fetch."""

        coordinator = _make_stub_coordinator()
        coordinator.client.login.return_value = False
        hass = coordinator.hass
        _load_coordinators(hass, {coordinator.entry.entry_id: coordinator})

        call = MagicMock()
        call.hass = hass
        call.data = {
            "start_date": datetime.date(2025, 12, 1),
            "end_date": datetime.date(2025, 12, 5),
        }

        with (
            patch("custom_components.acwd.async_import_daily_statistics", new_callable=AsyncMock) as mock_import,
            pytest.raises(HomeAssistantError, match="Failed to login"),
        ):
            await handle_import_daily(call)

        coordinator.client.get_usage_data.assert_not_called()
        mock_import.assert_not_called()

    async def test_no_data_returned_raises_error(self):
        """API returning None raises HomeAssistantError."""

        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        call = MagicMock()
        call.hass = hass
        call.data = {
            "start_date": datetime.date(2025, 12, 1),
            "end_date": datetime.date(2025, 12, 5),
        }

        mock_client = coordinator.client
        mock_client.get_usage_data.return_value = None

        with pytest.raises(HomeAssistantError, match="No data returned"):
            await handle_import_daily(call)

    @pytest.mark.parametrize("meter_value", [None, ""])
    async def test_no_meter_number_raises_error(self, meter_value):
        """Missing meter number raises HomeAssistantError."""

        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        call = MagicMock()
        call.hass = hass
        call.data = {
            "start_date": datetime.date(2025, 12, 1),
            "end_date": datetime.date(2025, 12, 5),
        }

        mock_client = coordinator.client
        mock_client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": [{"Date": "12/01/2025"}]}
        mock_client.meter_number = meter_value

        with pytest.raises(HomeAssistantError, match="Meter number not available"):
            await handle_import_daily(call)

    async def test_no_daily_records_raises_error(self):
        """Empty daily records list raises HomeAssistantError."""

        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        call = MagicMock()
        call.hass = hass
        call.data = {
            "start_date": datetime.date(2025, 12, 1),
            "end_date": datetime.date(2025, 12, 5),
        }

        mock_client = coordinator.client
        mock_client.meter_number = "12345"
        mock_client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": []}

        with pytest.raises(HomeAssistantError, match="No usage records available"):
            await handle_import_daily(call)


# ---------------------------------------------------------------------------
# handle_import_hourly: additional edge cases (quarter_hourly, network, session)
# ---------------------------------------------------------------------------


class TestHandleImportHourlyEdgeCases:
    """Tests for handle_import_hourly edge cases not covered above."""

    async def test_quarter_hourly_granularity_calls_quarter_hourly_import(self):
        """Quarter-hourly granularity fetches with hourly_type='Q' and calls the quarter-hourly importer."""
        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        past_date = datetime.date.today() - datetime.timedelta(days=2)
        hourly_records = [{"Hourly": "12:00 AM", "UsageValue": 1.0}]
        call_obj = MagicMock()
        call_obj.hass = hass
        call_obj.data = {"date": past_date, "granularity": "quarter_hourly"}

        with (
            patch(
                "custom_components.acwd.async_import_quarter_hourly_statistics",
                new_callable=AsyncMock,
            ) as mock_qh_import,
            patch(
                "custom_components.acwd.async_import_hourly_statistics",
                new_callable=AsyncMock,
            ) as mock_h_import,
            patch("custom_components.acwd.local_midnight") as mock_midnight,
        ):
            mock_client = coordinator.client
            mock_client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": hourly_records}
            mock_client.meter_number = "230057301"

            await handle_import_hourly(call_obj)

            mock_client.get_usage_data.assert_called_once_with("H", None, None, past_date.strftime(DATE_FORMAT_SLASH_MDY), "Q")
            mock_qh_import.assert_called_once_with(hass, "230057301", hourly_records, mock_midnight.return_value)
            mock_h_import.assert_not_called()

    async def test_requests_timeout_raises_home_assistant_error(self):
        """requests.Timeout during import raises HomeAssistantError with network message."""
        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        past_date = datetime.date.today() - datetime.timedelta(days=2)
        call = MagicMock()
        call.hass = hass
        call.data = {"date": past_date, "granularity": "hourly"}

        mock_client = coordinator.client
        mock_client.get_usage_data.side_effect = requests.Timeout("timed out")

        with pytest.raises(HomeAssistantError, match="Network error"):
            await handle_import_hourly(call)

    async def test_requests_connection_error_raises_home_assistant_error(self):
        """requests.ConnectionError during import raises HomeAssistantError."""
        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        past_date = datetime.date.today() - datetime.timedelta(days=2)
        call = MagicMock()
        call.hass = hass
        call.data = {"date": past_date, "granularity": "hourly"}

        mock_client = coordinator.client
        mock_client.get_usage_data.side_effect = requests.ConnectionError("refused")

        with pytest.raises(HomeAssistantError, match="Network error"):
            await handle_import_hourly(call)

    async def test_generic_exception_wraps_in_home_assistant_error(self):
        """A generic exception during import wraps in HomeAssistantError."""
        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        past_date = datetime.date.today() - datetime.timedelta(days=2)
        call = MagicMock()
        call.hass = hass
        call.data = {"date": past_date, "granularity": "hourly"}

        mock_client = coordinator.client
        mock_client.get_usage_data.side_effect = RuntimeError("unexpected")

        with pytest.raises(HomeAssistantError, match="Error importing hourly data"):
            await handle_import_hourly(call)

    async def test_hourly_service_does_not_log_out(self):
        """The shared session stays logged in after a hourly import."""
        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        past_date = datetime.date.today() - datetime.timedelta(days=2)
        call = MagicMock()
        call.hass = hass
        call.data = {"date": past_date, "granularity": "hourly"}

        mock_client = coordinator.client
        mock_client.meter_number = "230057301"
        mock_client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": [{"Hourly": "12:00 AM", "UsageValue": 1.0}]}

        with patch("custom_components.acwd.async_import_hourly_statistics", new_callable=AsyncMock):
            await handle_import_hourly(call)

        mock_client.logout.assert_not_called()
        mock_client.send_code.assert_not_called()
        mock_client.verify_code.assert_not_called()


# ---------------------------------------------------------------------------
# handle_import_daily: additional edge cases (network, session)
# ---------------------------------------------------------------------------


class TestHandleImportDailyEdgeCases:
    """Tests for handle_import_daily edge cases not covered above."""

    async def test_requests_timeout_raises_home_assistant_error(self):
        """requests.Timeout during daily import raises HomeAssistantError."""
        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        call = MagicMock()
        call.hass = hass
        call.data = {
            "start_date": datetime.date(2025, 12, 1),
            "end_date": datetime.date(2025, 12, 5),
        }

        mock_client = coordinator.client
        mock_client.get_usage_data.side_effect = requests.Timeout("timed out")

        with pytest.raises(HomeAssistantError, match="Network error"):
            await handle_import_daily(call)

    async def test_requests_connection_error_raises_home_assistant_error(self):
        """requests.ConnectionError during daily import raises HomeAssistantError."""
        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        call = MagicMock()
        call.hass = hass
        call.data = {
            "start_date": datetime.date(2025, 12, 1),
            "end_date": datetime.date(2025, 12, 5),
        }

        mock_client = coordinator.client
        mock_client.get_usage_data.side_effect = requests.ConnectionError("refused")

        with pytest.raises(HomeAssistantError, match="Network error"):
            await handle_import_daily(call)

    async def test_generic_exception_wraps_in_home_assistant_error(self):
        """A generic exception during daily import wraps in HomeAssistantError."""
        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        call = MagicMock()
        call.hass = hass
        call.data = {
            "start_date": datetime.date(2025, 12, 1),
            "end_date": datetime.date(2025, 12, 5),
        }

        mock_client = coordinator.client
        mock_client.get_usage_data.side_effect = RuntimeError("unexpected")

        with pytest.raises(HomeAssistantError, match="Error importing daily data"):
            await handle_import_daily(call)

    async def test_daily_service_does_not_log_out(self):
        """The shared session stays logged in after a daily import."""
        hass = _make_mock_hass()
        entry = _make_mock_entry()
        coordinator = _make_mock_coordinator(entry)
        _load_coordinators(hass, {entry.entry_id: coordinator})

        call = MagicMock()
        call.hass = hass
        call.data = {"start_date": datetime.date(2025, 12, 1), "end_date": datetime.date(2025, 12, 5)}

        mock_client = coordinator.client
        mock_client.meter_number = "230057301"
        mock_client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": [{"Date": "12/01/2025", "UsageValue": 50.0}]}

        with patch("custom_components.acwd.async_import_daily_statistics", new_callable=AsyncMock):
            await handle_import_daily(call)

        mock_client.logout.assert_not_called()
        mock_client.send_code.assert_not_called()
        mock_client.verify_code.assert_not_called()


# ---------------------------------------------------------------------------
# ACWDDataUpdateCoordinator._async_update_data
# ---------------------------------------------------------------------------


def _make_stub_coordinator(client=None):
    """Return a SimpleNamespace stub with the real coordinator session and poll methods bound."""
    import types

    from custom_components.acwd.coordinator import ACWDDataUpdateCoordinator

    if client is None:
        client = MagicMock()
        client.logged_in = False
        client.session_cookies = {}
    coord = types.SimpleNamespace(
        hass=_make_mock_hass(),
        client=client,
        entry=_make_mock_entry(),
        _last_hourly_import_date=None,
        _yesterday_done=None,
        client_lock=asyncio.Lock(),
        _session_started=None,
        _session_confirmed=None,
    )
    for name in (
        "_async_update_data",
        "async_session",
        "_async_probe",
        "_async_persist_session",
        "_import_today_hourly_data",
        "_import_yesterday_complete_data",
    ):
        setattr(coord, name, getattr(ACWDDataUpdateCoordinator, name).__get__(coord))
    return coord


class TestCoordinatorAsyncUpdateData:
    """Tests for ACWDDataUpdateCoordinator._async_update_data."""

    def _make_coordinator(self):
        return _make_stub_coordinator()

    async def test_happy_path_returns_data(self):
        """Happy path: login succeeds, billing data returned, sub-imports called."""
        coord = self._make_coordinator()
        coord.client.login.return_value = True
        coord.client.get_usage_data.return_value = {"summary": "data"}
        coord.client.logout.return_value = None

        # Replace bound methods with AsyncMock on SimpleNamespace
        mock_today = AsyncMock()
        mock_yesterday = AsyncMock()
        coord._import_today_hourly_data = mock_today
        coord._import_yesterday_complete_data = mock_yesterday

        result = await coord._async_update_data()

        assert result == {"summary": "data"}
        coord.client.get_usage_data.assert_called_once_with("B")
        mock_today.assert_called_once()
        mock_yesterday.assert_called_once()

    async def test_login_failure_raises_update_failed(self):
        """Login returning False raises UpdateFailed."""

        coord = self._make_coordinator()
        coord.client.login.return_value = False

        with pytest.raises(UpdateFailed, match="Failed to login"):
            await coord._async_update_data()

    async def test_no_data_raises_update_failed(self):
        """No data returned raises UpdateFailed."""

        coord = self._make_coordinator()
        coord.client.login.return_value = True
        coord.client.get_usage_data.return_value = None

        with pytest.raises(UpdateFailed, match="No data returned"):
            await coord._async_update_data()

    async def test_requests_timeout_raises_update_failed(self):
        """requests.Timeout raises UpdateFailed with network error message and retry_after=300."""

        coord = self._make_coordinator()
        coord.client.login.side_effect = requests.Timeout("timed out")

        with pytest.raises(UpdateFailed, match="Network error") as exc_info:
            await coord._async_update_data()

        assert exc_info.value.retry_after == 300

    async def test_requests_connection_error_raises_update_failed(self):
        """requests.ConnectionError raises UpdateFailed with network error message and retry_after=300."""

        coord = self._make_coordinator()
        coord.client.login.side_effect = requests.ConnectionError("refused")

        with pytest.raises(UpdateFailed, match="Network error") as exc_info:
            await coord._async_update_data()

        assert exc_info.value.retry_after == 300

    async def test_generic_exception_raises_update_failed(self):
        """A generic exception raises UpdateFailed."""

        coord = self._make_coordinator()
        coord.client.login.side_effect = RuntimeError("unexpected")

        with pytest.raises(UpdateFailed, match="Error communicating with ACWD"):
            await coord._async_update_data()

    async def test_generic_exception_has_no_retry_after(self):
        """A generic exception raises UpdateFailed without retry_after."""

        coord = self._make_coordinator()
        coord.client.login.side_effect = RuntimeError("unexpected")

        with pytest.raises(UpdateFailed) as exc_info:
            await coord._async_update_data()

        assert exc_info.value.retry_after is None

    async def test_login_failure_update_failed_has_no_retry_after(self):
        """Login returning False raises UpdateFailed without retry_after."""

        coord = self._make_coordinator()
        coord.client.login.return_value = False

        with pytest.raises(UpdateFailed) as exc_info:
            await coord._async_update_data()

        assert exc_info.value.retry_after is None

    def _ready(self, coord, **client_attrs):
        """Make the stub's billing fetch succeed and stub out the sub-imports."""
        coord.client.get_usage_data.return_value = {"summary": "data"}
        for name, value in client_attrs.items():
            setattr(coord.client, name, value)
        coord._import_today_hourly_data = AsyncMock()
        coord._import_yesterday_complete_data = AsyncMock()
        return coord

    async def test_no_logout_after_successful_poll(self):
        """A poll never logs the shared session out."""
        coord = self._ready(self._make_coordinator())
        coord.client.login.return_value = True

        await coord._async_update_data()

        coord.client.logout.assert_not_called()

    async def test_no_logout_when_login_raises(self):
        """A failing login does not trigger a logout."""

        coord = self._make_coordinator()
        coord.client.login.side_effect = RuntimeError("boom")

        with pytest.raises(UpdateFailed):
            await coord._async_update_data()

        coord.client.logout.assert_not_called()

    async def test_no_logout_when_sub_import_raises(self):
        """A failing sub-import does not trigger a logout."""

        coord = self._ready(self._make_coordinator())
        coord.client.login.return_value = True
        coord._import_today_hourly_data = AsyncMock(side_effect=RuntimeError("sub error"))

        with pytest.raises(UpdateFailed):
            await coord._async_update_data()

        coord.client.logout.assert_not_called()

    async def test_session_valid_skips_login(self):
        """A restored session that the probe accepts is used without logging in."""
        coord = self._ready(self._make_coordinator(), logged_in=True, session_valid=Mock(return_value=True))

        assert await coord._async_update_data() == {"summary": "data"}

        coord.client.login.assert_not_called()

    async def test_session_expired_logs_in_again(self):
        """A session the probe rejects triggers exactly one login."""
        coord = self._ready(self._make_coordinator(), logged_in=True, session_valid=Mock(return_value=False))
        coord.client.login.return_value = True

        await coord._async_update_data()

        coord.client.login.assert_called_once()

    async def test_session_without_cookies_skips_probe(self):
        """With no session at all the probe is skipped and login runs."""
        coord = self._ready(self._make_coordinator())
        coord.client.login.return_value = True

        await coord._async_update_data()

        coord.client.session_valid.assert_not_called()
        coord.client.login.assert_called_once()

    async def test_session_probe_network_error_retries_without_login(self):
        """A probe network error is transient: retry later and never log in."""

        coord = self._make_coordinator()
        coord.client.logged_in = True
        coord.client.session_valid.side_effect = requests.Timeout("timed out")

        with pytest.raises(UpdateFailed, match="Network error") as exc_info:
            await coord._async_update_data()

        assert exc_info.value.retry_after == 300
        coord.client.login.assert_not_called()
        coord.client.get_usage_data.assert_not_called()

    async def test_session_is_ready_before_the_first_usage_request(self):
        """The probe and any renewal finish before the first usage request."""
        calls = []
        coord = self._ready(self._make_coordinator(), logged_in=True)
        coord.client.session_valid = Mock(side_effect=lambda: calls.append("probe") or False)
        coord.client.login = Mock(side_effect=lambda: calls.append("login") or True)
        coord.client.get_usage_data = Mock(side_effect=lambda *_: calls.append("usage") or {"summary": "data"})

        await coord._async_update_data()

        assert calls == ["probe", "login", "usage"]

    async def test_challenged_login_does_not_persist_cookies(self):
        """Cookies from a challenged login are never saved to the entry."""
        from custom_components.acwd.acwd_api import MfaRequired

        coord = self._make_coordinator()
        coord.client.session_cookies = {"ASP.NET_SessionId": "challenged"}
        coord.client.login.side_effect = MfaRequired("XXXXXX9876", None)

        with pytest.raises(ConfigEntryAuthFailed):
            await coord._async_update_data()

        coord.hass.config_entries.async_update_entry.assert_not_called()

    async def test_cancelled_client_job_holds_the_lock_until_it_finishes(self):
        """A cancelled poll keeps the session lock until its running portal call returns."""
        started, release = threading.Event(), threading.Event()
        loop = asyncio.get_running_loop()
        coord = self._ready(self._make_coordinator(), logged_in=True, session_valid=Mock(return_value=True))
        coord.hass.async_add_executor_job = lambda func, *args: loop.run_in_executor(None, func, *args)
        coord.client.get_usage_data = Mock(side_effect=lambda *_: (started.set(), release.wait(5)))

        task = asyncio.create_task(coord._async_update_data())
        await loop.run_in_executor(None, started.wait, 5)
        task.cancel()
        await asyncio.sleep(0.05)
        assert coord.client_lock.locked()

        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not coord.client_lock.locked()

    async def test_mfa_challenge_raises_config_entry_auth_failed(self):
        """A challenged login becomes an auth failure, not a transient UpdateFailed."""

        from custom_components.acwd.acwd_api import MfaRequired

        coord = self._make_coordinator()
        coord.client.login.side_effect = MfaRequired("XXXXXX9876", None)

        with pytest.raises(ConfigEntryAuthFailed, match="Verification code required") as exc_info:
            await coord._async_update_data()

        assert not isinstance(exc_info.value, UpdateFailed)
        coord.client.send_code.assert_not_called()
        coord.client.verify_code.assert_not_called()

    async def test_rejected_password_raises_config_entry_auth_failed(self):
        """A rejected stored password starts reauth instead of retrying every hour."""
        from custom_components.acwd.acwd_api import InvalidCredentials

        coord = self._make_coordinator()
        coord.client.login.side_effect = InvalidCredentials()

        with pytest.raises(ConfigEntryAuthFailed, match="rejected the saved username or password"):
            await coord._async_update_data()

    async def test_migration_required_is_a_failed_update(self):
        """An account awaiting migration logs a failed update instead of starting reauth."""
        from custom_components.acwd.acwd_api import AccountMigrationRequired

        coord = self._make_coordinator()
        coord.client.login.side_effect = AccountMigrationRequired()

        with pytest.raises(UpdateFailed, match=r"needs to be migrated on portal\.acwd\.org"):
            await coord._async_update_data()

    async def test_persist_writes_changed_cookies(self, freezer):
        """A login writes its cookies and start time to the entry alongside the existing data."""
        coord = self._ready(self._make_coordinator())
        coord.client.login.return_value = True
        coord.client.session_cookies = {"ASP.NET_SessionId": "new"}

        await coord._async_update_data()

        coord.hass.config_entries.async_update_entry.assert_called_once_with(
            coord.entry,
            data={
                "username": "test_user",
                "password": "test_pass",
                "session_cookies": {"ASP.NET_SessionId": "new"},
                "session_started": dt_util.utcnow().timestamp(),
            },
        )

    async def test_persist_skips_unchanged_cookies(self):
        """A still-valid session with unchanged cookies causes no write."""
        coord = self._ready(self._make_coordinator(), logged_in=True, session_valid=Mock(return_value=True))
        coord.client.session_cookies = {"ASP.NET_SessionId": "same"}
        coord._session_started = 1000.0
        coord.entry.data = {**coord.entry.data, "session_cookies": {"ASP.NET_SessionId": "same"}, "session_started": 1000.0}

        await coord._async_update_data()

        coord.hass.config_entries.async_update_entry.assert_not_called()

    async def test_expired_session_logs_age_and_restarts_the_clock(self, freezer, caplog):
        """A poll that finds the session dead logs its age, and the new login resets both times."""
        coord = self._ready(self._make_coordinator(), logged_in=True, session_valid=Mock(return_value=False))
        coord.client.login.return_value = True
        coord._session_started = dt_util.utcnow().timestamp() - 7200
        coord._session_confirmed = dt_util.utcnow().timestamp() - 600

        with caplog.at_level(logging.INFO, logger="custom_components.acwd"):
            await coord._async_update_data()

        assert "Portal session expired; started 2:00:00 ago, last confirmed alive 0:10:00 ago" in caplog.text
        assert coord._session_started == coord._session_confirmed == dt_util.utcnow().timestamp()

    async def test_persist_writes_new_login_time_with_same_cookies(self, freezer):
        """A fresh login that gets the stored cookies back still saves its start time."""
        coord = self._ready(self._make_coordinator())
        coord.client.login.return_value = True
        coord.client.session_cookies = {"ASP.NET_SessionId": "same"}
        coord._session_started = 1000.0
        coord.entry.data = {**coord.entry.data, "session_cookies": {"ASP.NET_SessionId": "same"}, "session_started": 1000.0}

        await coord._async_update_data()

        coord.hass.config_entries.async_update_entry.assert_called_once()
        assert coord.hass.config_entries.async_update_entry.call_args.kwargs["data"]["session_started"] == (
            dt_util.utcnow().timestamp()
        )

    async def test_persist_runs_when_poll_body_raises(self):
        """Cookies refreshed by a login are still saved when the poll body fails."""

        coord = self._ready(self._make_coordinator())
        coord.client.login.return_value = True
        coord.client.session_cookies = {"ASP.NET_SessionId": "new"}
        coord._import_today_hourly_data = AsyncMock(side_effect=RuntimeError("sub error"))

        with pytest.raises(UpdateFailed):
            await coord._async_update_data()

        coord.hass.config_entries.async_update_entry.assert_called_once()

    async def test_yesterday_import_runs_before_today_import(self):
        """Yesterday's import runs first and today's import continues from the sums it returned."""
        coord = self._make_coordinator()
        coord.client.login.return_value = True
        coord.client.get_usage_data.return_value = {"summary": "data"}
        coord.client.logout.return_value = None

        call_order = []

        async def mock_yesterday():
            call_order.append("yesterday")
            return (931.18, 6.70)

        async def mock_today(yesterday_sums):
            call_order.append(("today", yesterday_sums))

        coord._import_yesterday_complete_data = mock_yesterday
        coord._import_today_hourly_data = mock_today

        await coord._async_update_data()

        assert call_order == ["yesterday", ("today", (931.18, 6.70))], (
            "yesterday catch-up must run before today's partial import to ensure "
            "today's baseline is anchored against the fully-updated yesterday final sum. "
            f"Actual order: {call_order}"
        )


# ---------------------------------------------------------------------------
# ACWDDataUpdateCoordinator._import_today_hourly_data
# ---------------------------------------------------------------------------


class TestCoordinatorImportTodayHourlyData:
    """Tests for ACWDDataUpdateCoordinator._import_today_hourly_data."""

    def _make_coordinator(self):
        """Create a coordinator stub using SimpleNamespace pattern (decision [03-01])."""
        import types

        from custom_components.acwd.coordinator import ACWDDataUpdateCoordinator

        hass = _make_mock_hass()
        entry = _make_mock_entry()
        client = MagicMock()
        coord = types.SimpleNamespace(
            hass=hass,
            client=client,
            entry=entry,
            _last_hourly_import_date=None,
        )
        coord._import_today_hourly_data = ACWDDataUpdateCoordinator._import_today_hourly_data.__get__(coord)
        return coord

    async def test_happy_path_imports_data(self):
        """Happy path: data with non-zero usage records triggers import."""
        coord = self._make_coordinator()
        coord.client.get_usage_data.return_value = {
            "objUsageGenerationResultSetTwo": [
                {"Hourly": "12:00 AM", "UsageValue": 2.0},
                {"Hourly": "1:00 AM", "UsageValue": 3.5},
            ]
        }
        coord.client.meter_number = "230057301"

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch("custom_components.acwd.coordinator.local_midnight") as mock_midnight,
            patch(
                "custom_components.acwd.coordinator.async_import_hourly_statistics",
                new_callable=AsyncMock,
            ) as mock_import,
        ):
            mock_dt_util.now.return_value = datetime.datetime(2025, 12, 10, 14, 0, 0)
            mock_midnight.return_value = datetime.datetime(2025, 12, 10, 0, 0, 0)

            await coord._import_today_hourly_data()

            mock_import.assert_called_once()

    async def test_no_data_returns_gracefully(self):
        """No data returned from API returns without importing."""
        coord = self._make_coordinator()
        coord.client.get_usage_data.return_value = None

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch(
                "custom_components.acwd.coordinator.async_import_hourly_statistics",
                new_callable=AsyncMock,
            ) as mock_import,
        ):
            mock_dt_util.now.return_value = datetime.datetime(2025, 12, 10, 14, 0, 0)

            await coord._import_today_hourly_data()

            mock_import.assert_not_called()

    async def test_no_meter_number_returns_gracefully(self):
        """No meter number returns without importing."""
        coord = self._make_coordinator()
        coord.client.get_usage_data.return_value = {
            "objUsageGenerationResultSetTwo": [
                {"Hourly": "12:00 AM", "UsageValue": 2.0},
            ]
        }
        coord.client.meter_number = None

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch(
                "custom_components.acwd.coordinator.async_import_hourly_statistics",
                new_callable=AsyncMock,
            ) as mock_import,
        ):
            mock_dt_util.now.return_value = datetime.datetime(2025, 12, 10, 14, 0, 0)

            await coord._import_today_hourly_data()

            mock_import.assert_not_called()

    async def test_no_hourly_records_returns_gracefully(self):
        """Empty hourly records returns without importing."""
        coord = self._make_coordinator()
        coord.client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": []}
        coord.client.meter_number = "230057301"

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch(
                "custom_components.acwd.coordinator.async_import_hourly_statistics",
                new_callable=AsyncMock,
            ) as mock_import,
        ):
            mock_dt_util.now.return_value = datetime.datetime(2025, 12, 10, 14, 0, 0)

            await coord._import_today_hourly_data()

            mock_import.assert_not_called()

    async def test_all_zero_usage_still_imports(self):
        """All-zero usage records still imports (logs 'No non-zero usage found')."""
        coord = self._make_coordinator()
        coord.client.get_usage_data.return_value = {
            "objUsageGenerationResultSetTwo": [
                {"Hourly": "12:00 AM", "UsageValue": 0},
                {"Hourly": "1:00 AM", "UsageValue": 0},
            ]
        }
        coord.client.meter_number = "230057301"

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch("custom_components.acwd.coordinator.local_midnight") as mock_midnight,
            patch(
                "custom_components.acwd.coordinator.async_import_hourly_statistics",
                new_callable=AsyncMock,
            ) as mock_import,
        ):
            mock_dt_util.now.return_value = datetime.datetime(2025, 12, 10, 14, 0, 0)
            mock_midnight.return_value = datetime.datetime(2025, 12, 10, 0, 0, 0)

            await coord._import_today_hourly_data()

            mock_import.assert_called_once()

    async def test_get_usage_data_called_with_correct_args(self):
        """get_usage_data is fetched for today with mode='H' and hourly_type='H'."""
        coord = self._make_coordinator()
        hourly_records = [{"Hourly": "12:00 AM", "UsageValue": 2.0}]
        coord.client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": hourly_records}
        coord.client.meter_number = "230057301"

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch("custom_components.acwd.coordinator.local_midnight") as mock_midnight,
            patch(
                "custom_components.acwd.coordinator.async_import_hourly_statistics",
                new_callable=AsyncMock,
            ) as mock_import,
        ):
            today = datetime.datetime(2025, 12, 10, 14, 0, 0)
            mock_dt_util.now.return_value = today

            await coord._import_today_hourly_data()

            coord.client.get_usage_data.assert_called_once_with(
                "H", None, None, today.date().strftime(DATE_FORMAT_SLASH_MDY), "H"
            )
            mock_midnight.assert_called_once_with(today.date())
            mock_import.assert_called_once_with(
                coord.hass, "230057301", hourly_records, mock_midnight.return_value, DEFAULT_RATE_PER_UNIT, None
            )

    async def test_last_nonzero_hour_logged_correctly(self):
        """The latest non-zero-usage hour and count are found via reverse scan, not the first or last record."""
        coord = self._make_coordinator()
        coord.client.get_usage_data.return_value = {
            "objUsageGenerationResultSetTwo": [
                {"Hourly": "12:00 AM", "UsageValue": 2.0},
                {"Hourly": "1:00 AM", "UsageValue": 0.5},
                {"Hourly": "2:00 AM", "UsageValue": 0},
            ]
        }
        coord.client.meter_number = "230057301"

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch("custom_components.acwd.coordinator.local_midnight"),
            patch("custom_components.acwd.coordinator.async_import_hourly_statistics", new_callable=AsyncMock),
            patch("custom_components.acwd.coordinator._LOGGER") as mock_logger,
        ):
            mock_dt_util.now.return_value = datetime.datetime(2025, 12, 10, 14, 0, 0)

            await coord._import_today_hourly_data()

            info_calls = mock_logger.info.call_args_list
            assert any(c.args[2:] == ("1:00 AM", 2) for c in info_calls), (
                f"Expected latest-hour log with '1:00 AM' and count 2. Calls: {info_calls}"
            )

    async def test_null_usage_value_still_imports(self):
        """A record whose UsageValue is JSON null counts as zero usage and the import still runs."""
        coord = self._make_coordinator()
        coord.client.get_usage_data.return_value = {
            "objUsageGenerationResultSetTwo": [
                {"Hourly": "12:00 AM", "UsageValue": 1.5},
                {"Hourly": "1:00 AM", "UsageValue": None},
            ]
        }
        coord.client.meter_number = "230057301"

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch("custom_components.acwd.coordinator.local_midnight"),
            patch("custom_components.acwd.coordinator.async_import_hourly_statistics", new_callable=AsyncMock) as mock_import,
            patch("custom_components.acwd.coordinator._LOGGER") as mock_logger,
        ):
            mock_dt_util.now.return_value = datetime.datetime(2025, 12, 10, 14, 0, 0)

            await coord._import_today_hourly_data()

        mock_import.assert_awaited_once()
        mock_logger.warning.assert_not_called()

    async def test_record_missing_usage_value_key_still_imports(self):
        """A record without a 'UsageValue' key defaults to zero usage and import still proceeds."""
        coord = self._make_coordinator()
        coord.client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": [{"Hourly": "12:00 AM"}]}
        coord.client.meter_number = "230057301"

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch("custom_components.acwd.coordinator.local_midnight"),
            patch(
                "custom_components.acwd.coordinator.async_import_hourly_statistics",
                new_callable=AsyncMock,
            ) as mock_import,
        ):
            mock_dt_util.now.return_value = datetime.datetime(2025, 12, 10, 14, 0, 0)

            await coord._import_today_hourly_data()

            mock_import.assert_called_once()

    async def test_exception_caught_as_warning(self):
        """Exception during import is caught and logged as warning."""
        coord = self._make_coordinator()
        coord.client.get_usage_data.side_effect = RuntimeError("boom")

        with patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util:
            mock_dt_util.now.return_value = datetime.datetime(2025, 12, 10, 14, 0, 0)

            # Should not raise
            await coord._import_today_hourly_data()


# ---------------------------------------------------------------------------
# ACWDDataUpdateCoordinator._import_yesterday_complete_data
# ---------------------------------------------------------------------------


class TestCoordinatorImportYesterdayCompleteData:
    """Tests for ACWDDataUpdateCoordinator._import_yesterday_complete_data."""

    def _make_coordinator(self):
        """Create a coordinator stub using SimpleNamespace pattern (decision [03-01])."""
        import types

        from custom_components.acwd.coordinator import ACWDDataUpdateCoordinator

        hass = _make_mock_hass()
        entry = _make_mock_entry()
        client = MagicMock()
        coord = types.SimpleNamespace(
            hass=hass,
            client=client,
            entry=entry,
            _last_hourly_import_date=None,
            _yesterday_done=None,
        )
        coord._import_yesterday_complete_data = ACWDDataUpdateCoordinator._import_yesterday_complete_data.__get__(coord)
        return coord

    async def test_pending_yesterday_is_imported_after_noon(self):
        """The first update after setup imports yesterday even after noon; later afternoon updates skip it."""
        coord = self._make_coordinator()
        coord._yesterday_done = None  # pending
        coord.client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": [{"Hourly": "12:00 AM", "UsageValue": 2.0}]}
        coord.client.meter_number = "230057301"

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch("custom_components.acwd.coordinator.async_import_hourly_statistics", new_callable=AsyncMock) as mock_import,
        ):
            mock_dt_util.now.return_value = datetime.datetime(2025, 12, 10, 14, 0, 0)

            await coord._import_yesterday_complete_data()
            await coord._import_yesterday_complete_data()

        mock_import.assert_called_once()

    async def test_failed_first_import_is_retried_after_noon(self):
        """A failed first attempt after noon leaves yesterday pending, so the next update imports it."""
        coord = self._make_coordinator()
        coord._yesterday_done = None  # pending
        data = {"objUsageGenerationResultSetTwo": [{"Hourly": "12:00 AM", "UsageValue": 2.0}]}
        coord.client.get_usage_data.side_effect = [requests.Timeout("portal slow"), data]
        coord.client.meter_number = "230057301"

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch("custom_components.acwd.coordinator.async_import_hourly_statistics", new_callable=AsyncMock) as mock_import,
        ):
            mock_dt_util.now.return_value = datetime.datetime(2025, 12, 10, 14, 0, 0)

            assert await coord._import_yesterday_complete_data() is None
            mock_import.assert_not_called()
            await coord._import_yesterday_complete_data()
            await coord._import_yesterday_complete_data()  # imported once, so later afternoon updates skip it

        mock_import.assert_called_once()
        assert coord.client.get_usage_data.call_count == 2

    async def test_first_import_is_retried_after_noon_when_the_portal_returns_nothing(self):
        """An error page or bad response (no data at all) is a failed fetch, so the next update tries again."""
        coord = self._make_coordinator()
        coord._yesterday_done = None  # pending
        data = {"objUsageGenerationResultSetTwo": [{"Hourly": "12:00 AM", "UsageValue": 2.0}]}
        coord.client.get_usage_data.side_effect = [None, data]
        coord.client.meter_number = "230057301"

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch("custom_components.acwd.coordinator.async_import_hourly_statistics", new_callable=AsyncMock) as mock_import,
        ):
            mock_dt_util.now.return_value = datetime.datetime(2025, 12, 10, 14, 0, 0)

            await coord._import_yesterday_complete_data()
            await coord._import_yesterday_complete_data()

        mock_import.assert_called_once()

    async def test_first_import_with_no_data_is_not_retried_after_noon(self):
        """A definite no-data answer for yesterday ends the after-noon attempts."""
        coord = self._make_coordinator()
        coord._yesterday_done = None  # pending
        coord.client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": []}
        coord.client.meter_number = "230057301"

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch("custom_components.acwd.coordinator.async_import_hourly_statistics", new_callable=AsyncMock) as mock_import,
        ):
            mock_dt_util.now.return_value = datetime.datetime(2025, 12, 10, 14, 0, 0)

            await coord._import_yesterday_complete_data()
            await coord._import_yesterday_complete_data()

        mock_import.assert_not_called()
        coord.client.get_usage_data.assert_called_once()

    async def test_runs_during_morning_hours(self):
        """Runs import when current hour < MORNING_IMPORT_END_HOUR, using yesterday's date throughout."""
        coord = self._make_coordinator()
        hourly_records = [{"Hourly": "12:00 AM", "UsageValue": 2.0}]
        coord.client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": hourly_records}
        coord.client.meter_number = "230057301"

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch("custom_components.acwd.coordinator.local_midnight") as mock_midnight,
            patch(
                "custom_components.acwd.coordinator.async_import_hourly_statistics",
                new_callable=AsyncMock,
            ) as mock_import,
        ):
            # hour=6, before noon cutoff
            mock_now = datetime.datetime(2025, 12, 10, 6, 0, 0)
            mock_dt_util.now.return_value = mock_now
            mock_midnight.return_value = datetime.datetime(2025, 12, 9, 0, 0, 0)

            await coord._import_yesterday_complete_data()

            expected_yesterday = datetime.date(2025, 12, 9)
            coord.client.get_usage_data.assert_called_once_with(
                "H", None, None, expected_yesterday.strftime(DATE_FORMAT_SLASH_MDY), "H"
            )
            mock_midnight.assert_called_once_with(expected_yesterday)
            mock_import.assert_called_once_with(
                coord.hass, "230057301", hourly_records, mock_midnight.return_value, DEFAULT_RATE_PER_UNIT
            )

    async def test_a_new_yesterday_is_pending_after_a_failed_morning(self):
        """A day imported earlier does not count for a new yesterday, so a morning of failures is retried after noon."""
        coord = self._make_coordinator()
        coord._yesterday_done = datetime.date(2025, 12, 8)
        coord.client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": [{"Hourly": "12:00 AM", "UsageValue": 2.0}]}
        coord.client.meter_number = "230057301"

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch("custom_components.acwd.coordinator.async_import_hourly_statistics", new_callable=AsyncMock) as mock_import,
        ):
            mock_dt_util.now.return_value = datetime.datetime(2025, 12, 10, 14, 0, 0)
            await coord._import_yesterday_complete_data()

        mock_import.assert_called_once()
        assert coord._yesterday_done == datetime.date(2025, 12, 9)

    async def test_skips_after_morning_hours(self):
        """Skips import when current hour >= MORNING_IMPORT_END_HOUR and yesterday is already imported."""
        coord = self._make_coordinator()
        coord._yesterday_done = datetime.date(2025, 12, 9)

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch(
                "custom_components.acwd.coordinator.async_import_hourly_statistics",
                new_callable=AsyncMock,
            ) as mock_import,
        ):
            # hour=14, after noon cutoff
            mock_now = datetime.datetime(2025, 12, 10, 14, 0, 0)
            mock_dt_util.now.return_value = mock_now

            await coord._import_yesterday_complete_data()

            mock_import.assert_not_called()

    async def test_skips_exactly_at_noon_boundary(self):
        """Skips import when current hour == MORNING_IMPORT_END_HOUR exactly (boundary of >=)."""
        coord = self._make_coordinator()
        coord._yesterday_done = datetime.date(2025, 12, 9)

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch(
                "custom_components.acwd.coordinator.async_import_hourly_statistics",
                new_callable=AsyncMock,
            ) as mock_import,
        ):
            mock_now = datetime.datetime(2025, 12, 10, 12, 0, 0)
            mock_dt_util.now.return_value = mock_now

            await coord._import_yesterday_complete_data()

            coord.client.get_usage_data.assert_not_called()
            mock_import.assert_not_called()

    async def test_no_data_returns_gracefully(self):
        """No data returned from API returns gracefully."""
        coord = self._make_coordinator()
        coord.client.get_usage_data.return_value = None

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch(
                "custom_components.acwd.coordinator.async_import_hourly_statistics",
                new_callable=AsyncMock,
            ) as mock_import,
        ):
            mock_now = datetime.datetime(2025, 12, 10, 6, 0, 0)
            mock_dt_util.now.return_value = mock_now

            await coord._import_yesterday_complete_data()

            mock_import.assert_not_called()

    async def test_no_meter_number_returns_gracefully(self):
        """No meter number returns gracefully."""
        coord = self._make_coordinator()
        coord.client.get_usage_data.return_value = {
            "objUsageGenerationResultSetTwo": [
                {"Hourly": "12:00 AM", "UsageValue": 2.0},
            ]
        }
        coord.client.meter_number = None

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch(
                "custom_components.acwd.coordinator.async_import_hourly_statistics",
                new_callable=AsyncMock,
            ) as mock_import,
        ):
            mock_now = datetime.datetime(2025, 12, 10, 6, 0, 0)
            mock_dt_util.now.return_value = mock_now

            await coord._import_yesterday_complete_data()

            mock_import.assert_not_called()

    async def test_no_hourly_records_returns_gracefully(self):
        """Empty hourly records returns gracefully."""
        coord = self._make_coordinator()
        coord.client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": []}
        coord.client.meter_number = "230057301"

        with (
            patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util,
            patch(
                "custom_components.acwd.coordinator.async_import_hourly_statistics",
                new_callable=AsyncMock,
            ) as mock_import,
        ):
            mock_now = datetime.datetime(2025, 12, 10, 6, 0, 0)
            mock_dt_util.now.return_value = mock_now

            await coord._import_yesterday_complete_data()

            mock_import.assert_not_called()

    async def test_exception_caught_as_warning(self):
        """Exception during yesterday import is caught and logged as warning."""
        coord = self._make_coordinator()
        coord.client.get_usage_data.side_effect = RuntimeError("boom")

        with patch("custom_components.acwd.coordinator.dt_util") as mock_dt_util:
            mock_now = datetime.datetime(2025, 12, 10, 6, 0, 0)
            mock_dt_util.now.return_value = mock_now

            # Should not raise
            await coord._import_yesterday_complete_data()


# ---------------------------------------------------------------------------
# ACWDDataUpdateCoordinator.__init__
# ---------------------------------------------------------------------------


class TestACWDDataUpdateCoordinatorInit:
    """Tests for ACWDDataUpdateCoordinator constructor attribute assignments."""

    def test_constructor_sets_attributes(self):
        """Instantiating ACWDDataUpdateCoordinator sets client, entry, and _last_hourly_import_date."""
        from custom_components.acwd.const import DOMAIN
        from custom_components.acwd.coordinator import _LOGGER, UPDATE_INTERVAL, ACWDDataUpdateCoordinator

        hass = _make_mock_hass()
        client = MagicMock()
        entry = MagicMock(data={})

        with patch(
            "homeassistant.helpers.update_coordinator.DataUpdateCoordinator.__init__", return_value=None
        ) as mock_super_init:
            coordinator = ACWDDataUpdateCoordinator(hass, client, entry)

        assert coordinator.client is client
        assert coordinator.entry is entry
        assert coordinator._last_hourly_import_date is None
        assert isinstance(coordinator.client_lock, asyncio.Lock)
        mock_super_init.assert_called_once_with(hass, _LOGGER, name=DOMAIN, update_interval=UPDATE_INTERVAL)


# ---------------------------------------------------------------------------
# Setup and first refresh against a real hass
# ---------------------------------------------------------------------------


def _session_get(url, **_kwargs):
    return _usage_page_response()


def _session_post(url, **_kwargs):
    if "BindMultiMeter" in url:
        return _bind_meter_response([{"MeterNumber": "230057301", "IsAMI": True, "MeterType": "W"}])
    return _load_water_usage_response(BILLING)


@pytest.mark.integration
class TestCoordinatorSessionEndToEnd:
    """async_setup_entry drives a real coordinator over a patched portal."""

    @staticmethod
    def _entry(hass, **extra):
        entry = MockConfigEntry(
            domain=DOMAIN,
            unique_id="12345",
            state=ConfigEntryState.SETUP_IN_PROGRESS,
            data={"username": "test_user", "password": "test_pass", **extra},  # NOSONAR
        )
        entry.add_to_hass(hass)
        current_entry.set(entry)
        return entry

    async def test_first_refresh_reuses_restored_session_without_login(self, hass):
        """Restored cookies set the entry up and poll without any login."""
        entry = self._entry(hass, session_cookies={"ASP.NET_SessionId": "abc"})

        with (
            patch.object(hass.config_entries, "async_forward_entry_setups", AsyncMock()),
            patch("custom_components.acwd.coordinator.async_import_hourly_statistics", AsyncMock()),
            patch("custom_components.acwd.ACWDClient.login") as login,
            patch("requests.Session.get", side_effect=_session_get) as get,
            patch("requests.Session.post", side_effect=_session_post),
        ):
            assert await async_setup_entry(hass, entry) is True

        coordinator = entry.runtime_data
        assert coordinator.data == BILLING
        login.assert_not_called()
        assert get.call_args_list[0].kwargs["allow_redirects"] is False
        assert entry.data["session_cookies"] == {"ASP.NET_SessionId": "abc"}
        coordinator.async_cancel_keepalive()

    async def test_first_refresh_challenged_raises_auth_failed(self, hass):
        """A challenged login fails setup as an auth error, not a retry."""
        entry = self._entry(hass)

        with (
            patch("requests.Session.get", side_effect=_code_login_get),
            patch("requests.Session.post", side_effect=_code_login_post),
            patch.object(entry, "async_start_reauth"),
            pytest.raises(ConfigEntryAuthFailed, match="Verification code required") as exc_info,
        ):
            await async_setup_entry(hass, entry)

        assert not isinstance(exc_info.value, ConfigEntryNotReady)


# ---------------------------------------------------------------------------
# Services run on the coordinator's shared portal session
# ---------------------------------------------------------------------------

HOURLY_RECORDS = [{"Hourly": "12:00 AM", "UsageValue": 1.0}]


def _service_get(url, **_kwargs):
    return _code_login_get(url)


def _service_post(url, **_kwargs):
    if "BindMultiMeter" in url:
        return _bind_meter_response([{"MeterNumber": "230057301", "IsAMI": True, "MeterType": "W"}])
    if "LoadWaterUsage" in url:
        return _load_water_usage_response({"objUsageGenerationResultSetTwo": HOURLY_RECORDS})
    return _code_login_post(url)


def _stub_with_real_client(cookies=None):
    """Return a stub coordinator wrapping a real client, reported as a loaded entry."""
    from tests.helpers import make_client

    client = make_client()
    client.restore_session(cookies)
    stub = _make_stub_coordinator(client)
    stub.entry.data = {**stub.entry.data, "session_cookies": cookies}
    _load_coordinators(stub.hass, {stub.entry.entry_id: stub})
    return stub


def _hourly_call(stub):
    call_obj = MagicMock()
    call_obj.hass = stub.hass
    call_obj.data = {"date": datetime.date.today() - datetime.timedelta(days=2), "granularity": "hourly"}
    return call_obj


class TestServiceSharedSession:
    """The import services use the coordinator's session and never log out or request a code."""

    async def test_hourly_service_uses_shared_session_end_to_end(self):
        """A restored session serves the import with no login, no logout and no cookie rewrite."""
        stub = _stub_with_real_client({"ASP.NET_SessionId": "abc"})

        with (
            patch("custom_components.acwd.ACWDClient") as client_cls,
            patch("custom_components.acwd.async_import_hourly_statistics", new_callable=AsyncMock) as mock_import,
            patch("requests.Session.get", side_effect=_service_get),
            patch("requests.Session.post", side_effect=_service_post),
        ):
            await handle_import_hourly(_hourly_call(stub))

        client_cls.assert_not_called()
        assert mock_import.await_args.args[1:3] == ("230057301", HOURLY_RECORDS)
        assert stub.client.logged_in is True
        stub.hass.config_entries.async_update_entry.assert_not_called()

    async def test_hourly_service_challenge_shared_session_raises_verification_code_required(self):
        """A challenged login in a service is a plain service error, not an auth failure."""
        stub = _stub_with_real_client()
        call_obj = _hourly_call(stub)

        with (
            patch("requests.Session.get", side_effect=_code_login_get),
            patch("requests.Session.post", side_effect=_code_login_post),
            pytest.raises(HomeAssistantError, match="Verification code required") as exc_info,
        ):
            await handle_import_hourly(call_obj)

        assert not isinstance(exc_info.value, ConfigEntryAuthFailed)

    async def test_daily_service_challenge_shared_session_raises_verification_code_required(self):
        """A challenged login in the daily service raises the same verification-code error."""
        stub = _stub_with_real_client()
        call_obj = MagicMock()
        call_obj.hass = stub.hass
        call_obj.data = {"start_date": datetime.date(2025, 12, 1), "end_date": datetime.date(2025, 12, 5)}

        with (
            patch("requests.Session.get", side_effect=_code_login_get),
            patch("requests.Session.post", side_effect=_code_login_post),
            pytest.raises(HomeAssistantError, match="Verification code required"),
        ):
            await handle_import_daily(call_obj)

    @pytest.mark.parametrize("daily", [False, True])
    @pytest.mark.parametrize(
        ("exc_name", "message"),
        [
            ("InvalidCredentials", r"^ACWD rejected the saved username or password$"),
            ("AccountMigrationRequired", r"^ACWD says this account needs to be migrated"),
        ],
    )
    async def test_service_login_refusal_names_the_cause(self, daily, exc_name, message):
        """A rejected password or pending migration in either service names the cause, not a generic import error."""
        from custom_components.acwd import acwd_api

        stub = _stub_with_real_client()
        call_obj = _hourly_call(stub)
        handler = handle_import_hourly
        if daily:
            call_obj.data = {"start_date": datetime.date(2025, 12, 1), "end_date": datetime.date(2025, 12, 5)}
            handler = handle_import_daily

        with (
            patch.object(stub.client, "login", side_effect=getattr(acwd_api, exc_name)()),
            pytest.raises(HomeAssistantError, match=message),
        ):
            await handler(call_obj)

    async def test_service_calls_serialize_on_shared_session_lock(self):
        """Two concurrent service calls never overlap their portal work."""
        client = MagicMock()
        client.logged_in = True
        client.session_valid.return_value = True
        client.session_cookies = {}
        client.meter_number = "230057301"
        client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": HOURLY_RECORDS}
        stub = _make_stub_coordinator(client)
        _load_coordinators(stub.hass, {stub.entry.entry_id: stub})
        first_in, release = asyncio.Event(), asyncio.Event()
        fetches = []

        async def gated_job(func, *args):
            fetches.append(func)
            if len(fetches) == 2:  # the first call's usage fetch, after its probe
                first_in.set()
                await release.wait()
            return func(*args)

        stub.hass.async_add_executor_job = gated_job

        with patch("custom_components.acwd.async_import_hourly_statistics", new_callable=AsyncMock):
            first = asyncio.create_task(handle_import_hourly(_hourly_call(stub)))
            await first_in.wait()
            second = asyncio.create_task(handle_import_hourly(_hourly_call(stub)))
            for _ in range(5):
                await asyncio.sleep(0)
            assert len(fetches) == 2  # the second call is still waiting for the lock

            release.set()
            await asyncio.gather(first, second)

        assert len(fetches) == 4


@pytest.mark.parametrize(("state", "waits"), [(CoreState.running, True), (CoreState.starting, False)])
async def test_wait_for_saved_statistics_only_once_running(state, waits):
    """Services wait for queued imports to save, except before startup, when the recorder saves nothing yet."""
    hass = MagicMock(state=state)
    recorder = MagicMock(async_block_till_done=AsyncMock())
    with patch("custom_components.acwd.get_instance", return_value=recorder):
        await _async_wait_for_saved_statistics(hass)
    assert recorder.async_block_till_done.await_count == int(waits)


def _service_call(hass, **data):
    entry = _make_mock_entry()
    coordinator = _make_mock_coordinator(entry)
    _load_coordinators(hass, {entry.entry_id: coordinator})
    coordinator.client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": [{"Hourly": "12:00 AM"}]}
    coordinator.client.meter_number = "230057301"
    return MagicMock(hass=hass, data=data)


_PAST = datetime.date.today() - datetime.timedelta(days=2)


_IMPORT_SERVICES = [
    (handle_import_hourly, "async_import_hourly_statistics", {"date": _PAST, "granularity": "hourly"}),
    (handle_import_hourly, "async_import_quarter_hourly_statistics", {"date": _PAST, "granularity": "quarter_hourly"}),
    (handle_import_daily, "async_import_daily_statistics", {"start_date": _PAST, "end_date": _PAST}),
]


@pytest.mark.parametrize(("handler", "importer", "data"), _IMPORT_SERVICES)
async def test_import_services_wait_for_saved_statistics_first(handler, importer, data):
    """Each import service waits for earlier imports to save before it reads and writes totals."""
    order = MagicMock()
    call = _service_call(_make_mock_hass(), **data)
    with (
        patch("custom_components.acwd._async_wait_for_saved_statistics", order.wait),
        patch(f"custom_components.acwd.{importer}", order.importer),
    ):
        order.wait.side_effect = AsyncMock()
        order.importer.side_effect = AsyncMock()
        await handler(call)
    assert [c[0] for c in order.mock_calls] == ["wait", "importer"]


@pytest.mark.parametrize(("handler", "importer", "data"), _IMPORT_SERVICES)
async def test_import_service_does_not_import_when_the_wait_fails(handler, importer, data):
    """If waiting for the recorder fails, nothing is imported and the service reports the error."""
    call = _service_call(_make_mock_hass(), **data)
    with (
        patch("custom_components.acwd._async_wait_for_saved_statistics", AsyncMock(side_effect=RuntimeError("recorder gone"))),
        patch(f"custom_components.acwd.{importer}", new_callable=AsyncMock) as mock_importer,
        pytest.raises(HomeAssistantError, match="recorder gone"),
    ):
        await handler(call)
    mock_importer.assert_not_called()


async def test_loaded_coordinators_skips_entries_not_loaded(hass):
    """Services see only this domain's loaded entries; one still retrying setup has no coordinator yet."""
    loaded = MockConfigEntry(domain=DOMAIN, entry_id="loaded", state=ConfigEntryState.LOADED)
    loaded.runtime_data = coordinator = MagicMock()
    retrying = MockConfigEntry(domain=DOMAIN, entry_id="retrying", state=ConfigEntryState.SETUP_RETRY)
    other = MockConfigEntry(domain="other", entry_id="other", state=ConfigEntryState.LOADED)
    other.runtime_data = MagicMock()
    for entry in (loaded, retrying, other):
        entry.add_to_hass(hass)

    assert _loaded_coordinators(hass) == {"loaded": coordinator}


async def test_service_waits_for_entry_id_while_another_account_reloads(hass):
    """With one account reloading, an import without entry_id fetches nothing; naming the loaded one works."""
    _add_entry(hass, "entry_a", state=ConfigEntryState.NOT_LOADED)
    entry_b = _add_entry(hass, "entry_b")
    entry_b.runtime_data = coordinator = _make_mock_coordinator(entry_b)
    coordinator.client.get_usage_data.return_value = {"objUsageGenerationResultSetTwo": [{"Hourly": "12:00 AM"}]}
    coordinator.client.meter_number = "230057301"
    data = {"date": _PAST, "granularity": "hourly"}

    with (
        patch("custom_components.acwd._async_wait_for_saved_statistics", new_callable=AsyncMock),
        patch("custom_components.acwd.async_import_hourly_statistics", new_callable=AsyncMock) as mock_import,
    ):
        with pytest.raises(ServiceValidationError, match="Specify entry_id"):
            await handle_import_hourly(MagicMock(hass=hass, data=data))
        coordinator.client.get_usage_data.assert_not_called()

        await handle_import_hourly(MagicMock(hass=hass, data={**data, "entry_id": "entry_b"}))

    mock_import.assert_awaited_once()
