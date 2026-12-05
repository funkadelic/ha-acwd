"""Shared mock factories for ACWD tests."""

import asyncio
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, Mock, patch

from custom_components.acwd.acwd_api import ACWDClient
from custom_components.acwd.statistics import _ensure_datetime


def make_mock_hass():
    """Return a MagicMock hass suitable for service and coordinator tests."""
    hass = MagicMock()
    hass.services.has_service = Mock(return_value=False)
    hass.services.async_register = Mock()
    hass.services.async_remove = Mock()
    hass.data = {}
    hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)
    hass.config_entries.async_forward_entry_setups = AsyncMock()
    hass.config_entries.async_loaded_entries = Mock(return_value=[])
    hass.config_entries.async_entries = Mock(return_value=[])
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    return hass


def load_coordinators(hass, coordinators):
    """Make hass report these {entry_id: coordinator} pairs as loaded entries, as services look them up."""
    entries = [
        MagicMock(entry_id=entry_id, runtime_data=coordinator, disabled_by=None) for entry_id, coordinator in coordinators.items()
    ]
    hass.config_entries.async_loaded_entries = Mock(return_value=entries)
    hass.config_entries.async_entries = Mock(return_value=entries)


def make_mock_entry(entry_id="test_entry_id"):
    """Return a MagicMock config entry."""
    entry = MagicMock()
    entry.entry_id = entry_id
    entry.data = {"username": "test_user", "password": "test_pass"}  # NOSONAR
    entry.options = {}
    return entry


def make_mock_coordinator(entry):
    """Return a MagicMock coordinator."""
    coordinator = MagicMock()
    coordinator.entry = entry
    coordinator.client.user_info = {"AccountNumber": "12345"}
    coordinator.client.meter_number = "230057301"
    coordinator.client_lock = asyncio.Lock()

    @asynccontextmanager
    async def async_session():
        async with coordinator.client_lock:
            yield coordinator.client

    coordinator.async_session = async_session
    return coordinator


def make_date_dt(date, tz):
    """Return a timezone-aware datetime at midnight for the given date."""
    return datetime.combine(date, datetime.min.time()).replace(tzinfo=tz)


def make_client():
    """Return a fresh ACWDClient instance."""
    return ACWDClient("user@example.com", "secret")


def make_logged_in_client(meter_cached=True):
    """Return a logged-in ACWDClient with optional pre-cached meter."""
    client = make_client()
    client.logged_in = True
    client.csrf_token = "tok123"
    client._water_meter_number = "230057301" if meter_cached else None
    return client


def make_baseline_mock(statistic_id, start, sum_value):
    """Return a Mock for get_last_statistics with a single baseline entry."""
    return Mock(return_value={statistic_id: [{"start": start, "sum": sum_value}]})


def during_period_from(get_last_stats):
    """Return a statistics_during_period stand-in serving get_last_stats rows in [start, end), oldest first.

    An end of None means no upper bound, as in the recorder.
    """

    def _during(hass, start, end, statistic_ids, *_args):
        (statistic_id,) = statistic_ids
        rows = get_last_stats(hass, 10_000, statistic_id, True, {"sum"}).get(statistic_id, [])
        rows = [r for r in rows if start <= _ensure_datetime(r["start"]) and (end is None or _ensure_datetime(r["start"]) < end)]
        return {statistic_id: list(reversed(rows))} if rows else {}

    return _during


@contextmanager
def patch_statistics(mock_get_instance, mock_async_add_external_statistics, mock_get_last_stats, tz):
    """Common patches for statistics module tests."""
    last_stats_kwargs = (
        {"side_effect": mock_get_last_stats}
        if callable(mock_get_last_stats) and not isinstance(mock_get_last_stats, Mock)
        else {"new": mock_get_last_stats}
    )
    with (
        patch("custom_components.acwd.statistics.get_instance", mock_get_instance),
        patch("custom_components.acwd.statistics.get_last_statistics", **last_stats_kwargs),
        patch(
            "custom_components.acwd.statistics.statistics_during_period",
            side_effect=during_period_from(mock_get_last_stats),
        ),
        patch(
            "custom_components.acwd.statistics.async_add_external_statistics",
            mock_async_add_external_statistics,
        ),
        patch(
            "custom_components.acwd.statistics.dt_util.get_default_time_zone",
            return_value=tz,
        ),
    ):
        yield
