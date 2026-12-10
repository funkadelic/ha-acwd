"""The ACWD Water Usage integration."""

from __future__ import annotations

import logging

import requests
import voluptuous as vol
from homeassistant.components.recorder import get_instance
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import CoreState, HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .acwd_api import AccountMigrationRequired, ACWDClient, InvalidCredentials, MfaRequired
from .const import CONF_SESSION_COOKIES, DATE_FORMAT_SLASH_MDY, DOMAIN
from .coordinator import (
    ERROR_INVALID_AUTH,
    ERROR_MFA_REQUIRED,
    ACWDConfigEntry,
    ACWDDataUpdateCoordinator,
    _async_fetch_records,
    _rate_per_unit,
)
from .helpers import local_midnight
from .statistics import (
    async_import_daily_statistics,
    async_import_hourly_statistics,
    async_import_quarter_hourly_statistics,
)

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS: list[Platform] = [Platform.SENSOR]

# Service names
SERVICE_IMPORT_HOURLY = "import_hourly_data"
SERVICE_IMPORT_DAILY = "import_daily_data"

# Service schemas
SERVICE_IMPORT_HOURLY_SCHEMA = vol.Schema(
    {
        vol.Required("date"): cv.date,
        vol.Optional("granularity", default="hourly"): vol.In(["hourly", "quarter_hourly"]),
        vol.Optional("entry_id"): str,
    }
)

SERVICE_IMPORT_DAILY_SCHEMA = vol.Schema(
    {
        vol.Required("start_date"): cv.date,
        vol.Required("end_date"): cv.date,
        vol.Optional("entry_id"): str,
    }
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the ACWD integration at domain level."""
    if not hass.services.has_service(DOMAIN, SERVICE_IMPORT_HOURLY):
        hass.services.async_register(
            DOMAIN,
            SERVICE_IMPORT_HOURLY,
            handle_import_hourly,
            schema=SERVICE_IMPORT_HOURLY_SCHEMA,
        )
    if not hass.services.has_service(DOMAIN, SERVICE_IMPORT_DAILY):
        hass.services.async_register(
            DOMAIN,
            SERVICE_IMPORT_DAILY,
            handle_import_daily,
            schema=SERVICE_IMPORT_DAILY_SCHEMA,
        )
    return True


def _loaded_coordinators(hass: HomeAssistant) -> dict[str, ACWDDataUpdateCoordinator]:
    """Map each loaded entry's id to its coordinator."""
    return {entry.entry_id: entry.runtime_data for entry in hass.config_entries.async_loaded_entries(DOMAIN)}


def _get_coordinator(hass: HomeAssistant, entry_id: str | None):
    """Pick the coordinator for entry_id, or the only one when entry_id is omitted and one account is set up."""
    coordinators = _loaded_coordinators(hass)
    if not coordinators:
        raise HomeAssistantError("ACWD integration has no active configuration entries")

    if entry_id is not None:
        if entry_id not in coordinators:
            available = ", ".join(coordinators.keys())
            raise ServiceValidationError(f"Unknown entry_id '{entry_id}'. Available entries: {available}")
        return coordinators[entry_id]

    # Count every enabled entry, so one that is reloading or awaiting reauth never lets the call pick another account.
    configured = [entry.entry_id for entry in hass.config_entries.async_entries(DOMAIN) if not entry.disabled_by]
    if len(configured) == 1 and configured[0] in coordinators:
        return coordinators[configured[0]]

    available = ", ".join(configured)
    raise ServiceValidationError(f"Multiple ACWD entries configured. Specify entry_id. Available: {available}")


async def _async_wait_for_saved_statistics(hass: HomeAssistant) -> None:
    """Let imports already queued finish saving, so this import reads the rows they wrote.

    Before Home Assistant has started the recorder does not save anything yet, so waiting then would hang.
    """
    if hass.state is CoreState.running:
        await get_instance(hass).async_block_till_done()


async def handle_import_hourly(call: ServiceCall) -> None:
    """Handle the import_hourly_data service call."""
    hass = call.hass
    date = call.data["date"]
    granularity = call.data["granularity"]

    # Validate: reject today and future dates (ACWD data has a reporting delay)
    today = dt_util.now().date()
    if date >= today:
        _LOGGER.debug("Service call rejected: date %s is today or future", date)
        raise ServiceValidationError(
            "Date cannot be in the future. ACWD data has a reporting delay. Use a date at least 1 day in the past."
        )

    coordinator = _get_coordinator(hass, call.data.get("entry_id"))

    try:
        async with coordinator.async_session() as client:
            # Format date for API
            date_str = date.strftime(DATE_FORMAT_SLASH_MDY)

            hourly_type = "Q" if granularity == "quarter_hourly" else "H"
            meter_number, hourly_records = await _async_fetch_records(hass, client, date, "H", None, None, date_str, hourly_type)

            # Import into statistics
            date_dt = local_midnight(date)  # timezone-aware to prevent UTC baseline bugs
            await _async_wait_for_saved_statistics(hass)
            if granularity == "quarter_hourly":
                await async_import_quarter_hourly_statistics(hass, meter_number, hourly_records, date_dt)
            else:
                await async_import_hourly_statistics(
                    hass, meter_number, hourly_records, date_dt, _rate_per_unit(coordinator.entry)
                )

            _LOGGER.info("Successfully imported %s data for %s", granularity, date)

    except MfaRequired as err:
        raise HomeAssistantError(ERROR_MFA_REQUIRED) from err
    except InvalidCredentials as err:
        raise HomeAssistantError(ERROR_INVALID_AUTH) from err
    except AccountMigrationRequired as err:
        raise HomeAssistantError(str(err)) from err
    except (requests.Timeout, requests.ConnectionError) as err:
        raise HomeAssistantError(f"Network error communicating with ACWD portal: {err}") from err
    except ServiceValidationError, HomeAssistantError:
        raise
    except Exception as err:
        raise HomeAssistantError(f"Error importing hourly data: {err}") from err


async def handle_import_daily(call: ServiceCall) -> None:
    """Handle the import_daily_data service call."""
    hass = call.hass
    start_date = call.data["start_date"]
    end_date = call.data["end_date"]

    # Validate date range
    if start_date > end_date:
        raise ServiceValidationError(
            f"Invalid date range: start date ({start_date}) must be before or equal to end date ({end_date})"
        )

    coordinator = _get_coordinator(hass, call.data.get("entry_id"))

    try:
        async with coordinator.async_session() as client:
            # Format dates for API
            start_str = start_date.strftime(DATE_FORMAT_SLASH_MDY)
            end_str = end_date.strftime(DATE_FORMAT_SLASH_MDY)

            meter_number, daily_records = await _async_fetch_records(
                hass, client, f"{start_date} to {end_date}", "D", start_str, end_str
            )

            # Import into statistics
            await _async_wait_for_saved_statistics(hass)
            await async_import_daily_statistics(hass, meter_number, daily_records)

            _LOGGER.info("Successfully imported daily data from %s to %s", start_date, end_date)

    except MfaRequired as err:
        raise HomeAssistantError(ERROR_MFA_REQUIRED) from err
    except InvalidCredentials as err:
        raise HomeAssistantError(ERROR_INVALID_AUTH) from err
    except AccountMigrationRequired as err:
        raise HomeAssistantError(str(err)) from err
    except (requests.Timeout, requests.ConnectionError) as err:
        raise HomeAssistantError(f"Network error communicating with ACWD portal: {err}") from err
    except ServiceValidationError, HomeAssistantError:
        raise
    except Exception as err:
        raise HomeAssistantError(f"Error importing daily data: {err}") from err


async def async_setup_entry(hass: HomeAssistant, entry: ACWDConfigEntry) -> bool:
    """Set up ACWD Water Usage from a config entry."""

    # Create ACWD client
    client = ACWDClient(entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD])
    client.restore_session(entry.data.get(CONF_SESSION_COOKIES))

    # Create update coordinator
    coordinator = ACWDDataUpdateCoordinator(hass, client, entry)

    # Fetch initial data (the first refresh also imports yesterday, then today)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    coordinator.async_schedule_keepalive()
    entry.async_on_unload(coordinator.async_cancel_keepalive)
    entry.async_on_unload(hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, coordinator.async_save_confirmed))

    # Set up platforms
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ACWDConfigEntry) -> bool:
    """Unload a config entry; services stay registered because a reload does not re-run async_setup."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    coordinator = entry.runtime_data if unload_ok else None
    if coordinator:
        async with coordinator.client_lock:
            try:
                await hass.async_add_executor_job(coordinator.client.logout)
            except Exception as err:
                _LOGGER.debug("Logout failed on unload: %s", err)

    return unload_ok
