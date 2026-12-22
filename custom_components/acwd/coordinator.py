"""Data update coordinator for the ACWD Water Usage integration."""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

import requests
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .acwd_api import ACWDClient, InvalidCredentials, MfaRequired
from .const import (
    CONF_RATE_PER_UNIT,
    CONF_SESSION_CONFIRMED,
    CONF_SESSION_COOKIES,
    CONF_SESSION_STARTED,
    DATE_FORMAT_SLASH_MDY,
    DEFAULT_RATE_PER_UNIT,
    DOMAIN,
)
from .helpers import local_midnight
from .statistics import async_import_hourly_statistics

_LOGGER = logging.getLogger(__name__)

type ACWDConfigEntry = ConfigEntry[ACWDDataUpdateCoordinator]

# Update interval - check for new data every hour
UPDATE_INTERVAL = timedelta(hours=1)

# The portal drops a session after about 20 idle minutes; 15 leaves room for a failed probe and its retry
KEEPALIVE_MINUTES = (10, 15)
KEEPALIVE_RETRY_MINUTES = 2
_RANDOM = random.SystemRandom()

# Error messages
ERROR_LOGIN_FAILED = "Failed to login to ACWD portal"
ERROR_MFA_REQUIRED = "Verification code required to log in to the ACWD portal"
ERROR_INVALID_AUTH = "ACWD rejected the saved username or password"

# Time constants for morning import window
MORNING_IMPORT_END_HOUR = 12  # Only import yesterday's data before noon


def _rate_per_unit(entry: ConfigEntry) -> float:
    """Return the configured water rate (USD per 748 gallons)."""
    return entry.options.get(CONF_RATE_PER_UNIT, DEFAULT_RATE_PER_UNIT)


async def _async_client_job(hass: HomeAssistant, func, *args):
    """Run a shared-client call in the executor; if cancelled, let it finish so the session lock still covers it."""
    job = asyncio.ensure_future(hass.async_add_executor_job(func, *args))
    try:
        return await asyncio.shield(job)
    except asyncio.CancelledError:
        await asyncio.wait([job])
        raise


class _NoUsageData(HomeAssistantError):
    """A usage fetch came back with nothing to import; the message says what was missing."""


class _NoPortalAnswer(_NoUsageData):
    """The portal returned no usable response (an error page, bad JSON, no meter), so the fetch is worth retrying."""


async def _async_fetch_records(hass: HomeAssistant, client: ACWDClient, what, *args) -> tuple[str, list]:
    """Fetch client.get_usage_data(*args) and return (meter_number, records), or raise _NoUsageData."""
    data = await _async_client_job(hass, client.get_usage_data, *args)
    if not data:
        raise _NoPortalAnswer(f"No data returned for {what}")
    if not client.meter_number:
        raise _NoPortalAnswer("Meter number not available")
    records = data.get("objUsageGenerationResultSetTwo", [])
    if not records:
        raise _NoUsageData(f"No usage records available for {what}")
    return client.meter_number, records


def _ago(then: float | None, now: float) -> str:
    """Elapsed time as [D day(s), ]H:MM:SS, never negative, or "unknown" when the start was never recorded."""
    return "unknown" if then is None else str(timedelta(seconds=max(0, round(now - then))))


class ACWDDataUpdateCoordinator(DataUpdateCoordinator):
    """Class to manage fetching ACWD data."""

    def __init__(self, hass: HomeAssistant, client: ACWDClient, entry: ConfigEntry) -> None:
        """Initialize."""
        self.client = client
        self.entry = entry
        self._last_hourly_import_date = None
        self._yesterday_done = None  # the last date whose import got an answer
        self.client_lock = asyncio.Lock()
        self._cancel_keepalive = None
        self._keepalive_retrying = False
        self._session_started = entry.data.get(CONF_SESSION_STARTED)
        # Last time the session was known alive: a later login supersedes a confirmation saved for an older session.
        known = [t for t in (self._session_started, entry.data.get(CONF_SESSION_CONFIRMED)) if t is not None]
        self._session_confirmed = max(known, default=None)

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )

    @asynccontextmanager
    async def async_session(self) -> AsyncIterator[ACWDClient]:
        """Yield the shared client under the lock, logging in only when the session is missing or expired."""
        async with self.client_lock:
            alive = self.client.logged_in and await self._async_probe()
            if not alive:
                if not await _async_client_job(self.hass, self.client.login):
                    raise UpdateFailed(ERROR_LOGIN_FAILED)
                self._session_started = self._session_confirmed = dt_util.utcnow().timestamp()
            # Persist only a confirmed session, and keep it even if the work below fails.
            try:
                yield self.client
            finally:
                self._async_persist_session()

    @callback
    def async_schedule_keepalive(self, minutes: float | None = None) -> None:
        """Probe the session again after a random 10 to 15 minutes, so the portal does not drop it between polls."""
        delay = (_RANDOM.uniform(*KEEPALIVE_MINUTES) if minutes is None else minutes) * 60
        self._cancel_keepalive = async_call_later(self.hass, delay, self._async_keepalive)

    @callback
    def async_cancel_keepalive(self) -> None:
        """Stop the keepalive."""
        if self._cancel_keepalive:
            self._cancel_keepalive()
            self._cancel_keepalive = None

    async def _async_keepalive(self, _now) -> None:
        """Touch the session without logging in; a busy lock means a poll or service is already using it."""
        self.async_schedule_keepalive()
        retried, self._keepalive_retrying = self._keepalive_retrying, False
        if self.client_lock.locked() or not self.client.logged_in:
            return
        async with self.client_lock:
            try:
                alive = await self._async_probe()
            except Exception as err:  # the next poll reports real failures
                _LOGGER.debug("Session keepalive failed: %s", err)
                # Retry once soon, so one failed probe does not leave the session idle past the portal's cutoff.
                if not retried and self._cancel_keepalive:
                    self._keepalive_retrying = True
                    self._cancel_keepalive()
                    self.async_schedule_keepalive(KEEPALIVE_RETRY_MINUTES)
                return
            if not alive:
                # Stop probing a dead session; the next poll logs in without probing it again.
                self.client.logged_in = False

    async def _async_probe(self) -> bool:
        """Probe the session; on expiry, log its age and when it was last seen alive."""
        alive = await _async_client_job(self.hass, self.client.session_valid)
        now = dt_util.utcnow().timestamp()
        if alive:
            self._session_confirmed = now
        else:
            _LOGGER.info(
                "Portal session expired; started %s ago, last confirmed alive %s ago",
                _ago(self._session_started, now),
                _ago(self._session_confirmed, now),
            )
        return alive

    @callback
    def _async_persist_session(self) -> None:
        """Save the session cookies and login time to the config entry when they changed."""
        session = {CONF_SESSION_COOKIES: self.client.session_cookies, CONF_SESSION_STARTED: self._session_started}
        if any(self.entry.data.get(key) != value for key, value in session.items()):
            self.hass.config_entries.async_update_entry(self.entry, data={**self.entry.data, **session})

    @callback
    def async_save_confirmed(self, _event=None) -> None:
        """Save when the session was last seen alive, so a restart does not lose it."""
        if self.entry.data.get(CONF_SESSION_CONFIRMED) != self._session_confirmed:
            data = {**self.entry.data, CONF_SESSION_CONFIRMED: self._session_confirmed}
            self.hass.config_entries.async_update_entry(self.entry, data=data)

    async def _async_update_data(self) -> dict:
        """Fetch data from ACWD, reusing the shared portal session.

        Returns:
            dict: Usage data from ACWD portal
        """
        try:
            async with self.async_session():
                # Get billing cycle data (mode='B' for complete summary data)
                data = await _async_client_job(self.hass, self.client.get_usage_data, "B")

                if not data:
                    raise UpdateFailed("No data returned from ACWD portal")

                # Yesterday catch-up MUST run before today's import, otherwise today's baseline
                # anchors against an incomplete yesterday, producing negative midnight buckets.
                yesterday_sums = await self._import_yesterday_complete_data()
                await self._import_today_hourly_data(yesterday_sums)

                return data

        except MfaRequired as err:
            raise ConfigEntryAuthFailed(ERROR_MFA_REQUIRED) from err
        except InvalidCredentials as err:
            raise ConfigEntryAuthFailed(ERROR_INVALID_AUTH) from err
        except (requests.Timeout, requests.ConnectionError) as err:
            raise UpdateFailed(
                f"Network error communicating with ACWD portal: {err}",
                retry_after=300,
            ) from err
        except UpdateFailed:
            raise
        except Exception as err:
            raise UpdateFailed(f"Error communicating with ACWD: {err}") from err

    async def _import_today_hourly_data(self, yesterday_sums: tuple[float, float | None] | None = None) -> None:
        """Automatically import today's hourly data into statistics.

        yesterday_sums, when this update just imported yesterday, are its final sums. Today continues
        from them because the recorder may not have saved yesterday's rows yet.

        Imports today's partial data every hour (accounting for variable ACWD delay).
        The statistics system automatically handles duplicates by replacing data
        with the same timestamp, so importing multiple times is safe.
        """
        # Import today's data (partial, accounting for variable delay)
        today = dt_util.now().date()

        try:
            _LOGGER.debug("Checking for hourly data for %s", today)

            # Format date for API
            date_str = today.strftime(DATE_FORMAT_SLASH_MDY)

            try:
                meter_number, hourly_records = await _async_fetch_records(
                    self.hass, self.client, today, "H", None, None, date_str, "H"
                )
            except _NoUsageData as err:
                _LOGGER.debug("Skipping hourly import: %s", err)
                return

            # Find last hour with usage > 0 to determine actual data availability
            last_nonzero_hour = None
            last_nonzero_index = -1
            for i, record in enumerate(reversed(hourly_records)):
                usage = record.get("UsageValue") or 0
                if usage > 0:
                    last_nonzero_hour = record.get("Hourly", "unknown")
                    last_nonzero_index = len(hourly_records) - 1 - i
                    break

            if last_nonzero_hour:
                _LOGGER.info(
                    "Latest available data for %s: %s (%s hours)",
                    today,
                    last_nonzero_hour,
                    last_nonzero_index + 1,
                )
            else:
                _LOGGER.debug("No non-zero usage found for %s", today)

            # Import into statistics (duplicates are automatically handled)
            date_dt = local_midnight(today)  # timezone-aware to prevent UTC baseline bugs
            await async_import_hourly_statistics(
                self.hass, meter_number, hourly_records, date_dt, _rate_per_unit(self.entry), yesterday_sums
            )

            _LOGGER.info("Imported %s hourly records for %s", len(hourly_records), today)

        except Exception as err:
            _LOGGER.warning("Failed to auto-import hourly data for %s: %s", today, err)

    async def _import_yesterday_complete_data(self) -> tuple[float, float | None] | None:
        """Import yesterday's complete data during morning hours (0-12 PM).

        This catches yesterday's final hours (typically 9 PM - 11 PM) that only
        become available after midnight due to ACWD's 3-4 hour reporting delay.

        Runs every update between midnight and noon. After noon it runs only until yesterday's import gets an
        answer, so a new install, a restart or a morning of portal failures still gets yesterday's data.

        Returns yesterday's final (usage, cost) sums, or None if nothing was imported.
        """
        current_hour = dt_util.now().hour
        yesterday = (dt_util.now() - timedelta(days=1)).date()

        # A failed attempt leaves yesterday pending, so the next update tries again even after noon
        if current_hour >= MORNING_IMPORT_END_HOUR and self._yesterday_done == yesterday:
            return

        try:
            _LOGGER.debug("Early morning check: Importing complete data for %s", yesterday)

            # Format date for API
            date_str = yesterday.strftime(DATE_FORMAT_SLASH_MDY)

            try:
                meter_number, hourly_records = await _async_fetch_records(
                    self.hass, self.client, yesterday, "H", None, None, date_str, "H"
                )
            except _NoUsageData as err:
                _LOGGER.debug("Skipping hourly import: %s", err)
                # Only an answer with no records ends the retries; a failed fetch is tried again next update
                if not isinstance(err, _NoPortalAnswer):
                    self._yesterday_done = yesterday
                return

            # Import into statistics (duplicates are automatically handled)
            date_dt = local_midnight(yesterday)  # timezone-aware to prevent UTC baseline bugs
            sums = await async_import_hourly_statistics(
                self.hass, meter_number, hourly_records, date_dt, _rate_per_unit(self.entry)
            )
            self._yesterday_done = yesterday

            _LOGGER.info(
                "Early morning import: Updated %s hourly records for %s",
                len(hourly_records),
                yesterday,
            )
            return sums

        except Exception as err:
            _LOGGER.warning("Failed to import complete yesterday data for %s: %s", yesterday, err)
