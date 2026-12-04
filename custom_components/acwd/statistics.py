"""Statistics import for ACWD Water Usage integration."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
    async_add_external_statistics,
    get_last_statistics,
    statistics_during_period,
)
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .cost import build_cost_statistics, cost_metadata
from .helpers import local_midnight, parse_date_long, parse_time_12hr

_LOGGER = logging.getLogger(__name__)

# Searched first; an empty window falls back to all history, so a long gap keeps its baseline
BASELINE_LOOKBACK = timedelta(days=30)
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
# Long-term statistics rows are hourly; the first row after an imported one starts at least this much later
ROW_PERIOD = timedelta(hours=1)
# Sum changes smaller than this are float noise, not a re-import that changed the day
SUM_TOLERANCE = 1e-6


def _ensure_datetime(value: float | datetime | None) -> datetime | None:
    """Coerce a possible Unix timestamp to a timezone-aware datetime."""
    if value is None:
        return None
    if not isinstance(value, datetime):
        return datetime.fromtimestamp(value, tz=dt_util.UTC)
    return value


def _find_baseline_in_stats(
    stats: list[dict[str, Any]],
    target_date_start: datetime,
) -> float | None:
    """Search a list of statistic records for the latest sum before target_date_start."""
    _LOGGER.debug("Searching %d historical stats for baseline", len(stats))
    for i, stat in enumerate(stats):
        stat_time = _ensure_datetime(stat.get("start"))
        stat_sum = stat.get("sum") or 0

        _LOGGER.debug(
            "  Stat %d: time=%s, sum=%s, before_target=%s",
            i,
            stat_time,
            stat_sum,
            stat_time < target_date_start if stat_time else None,
        )

        if stat_time and stat_time < target_date_start:
            _LOGGER.debug("Found baseline sum %s from %s", stat_sum, stat_time)
            return stat_sum

    return None


async def _get_baseline_sum(
    hass: HomeAssistant,
    statistic_id: str,
    target_date_start: datetime,
) -> float:
    """Return the cumulative sum of the last statistic before target_date_start, or 0.0 if none.

    The newest statistic is tried first; when it is from the target date or later,
    the rows before target_date_start are searched by time, so a backfill of an older
    date still continues from the day before it.
    """
    last_stats = await get_instance(hass).async_add_executor_job(get_last_statistics, hass, 1, statistic_id, True, {"sum"})

    stats_list = last_stats.get(statistic_id, [])
    if not stats_list:
        return 0.0

    last_stat_time = _ensure_datetime(stats_list[0].get("start"))
    last_stat_sum = stats_list[0].get("sum") or 0

    _LOGGER.debug(
        "Last statistic: time=%s, sum=%s, target_date_start=%s",
        last_stat_time,
        last_stat_sum,
        target_date_start,
    )

    if last_stat_time and last_stat_time < target_date_start:
        _LOGGER.debug("Using last sum %s from %s as baseline", last_stat_sum, last_stat_time)
        return last_stat_sum

    _LOGGER.debug("Last statistic is from target date %s or later, searching earlier rows", target_date_start.date())
    for window_start in (target_date_start - BASELINE_LOOKBACK, EPOCH):
        earlier = await get_instance(hass).async_add_executor_job(
            statistics_during_period,
            hass,
            window_start,
            target_date_start,
            {statistic_id},
            "hour",
            None,
            {"sum"},
        )
        result = _find_baseline_in_stats(list(reversed(earlier.get(statistic_id, []))), target_date_start)
        if result is not None:
            return result
    return 0.0


async def _continued_later_rows(
    hass: HomeAssistant, statistic_id: str, last_start: datetime, new_sum: float
) -> list[StatisticData]:
    """Return the stored rows after last_start with their sums moved to continue from new_sum.

    Read before the import is queued, from one snapshot. The sums are absolute, so importing the same day again
    before the recorder commits writes the same values instead of moving the rows twice.
    """
    stored = await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, last_start, None, {statistic_id}, "hour", None, {"sum", "state"}
    )
    rows = stored.get(statistic_id, [])
    if not rows:
        return []
    if _ensure_datetime(rows[0]["start"]) == last_start:
        old_sum, rows = rows[0].get("sum") or 0, rows[1:]
    else:
        old_sum = await _get_baseline_sum(hass, statistic_id, last_start + ROW_PERIOD)
    shift = new_sum - old_sum
    if not rows or abs(shift) < SUM_TOLERANCE:
        return []
    _LOGGER.info("Moving %d later rows of %s by %s to follow the re-imported rows", len(rows), statistic_id, shift)
    return [
        StatisticData(start=_ensure_datetime(row["start"]), sum=(row.get("sum") or 0) + shift, state=row.get("state"))
        for row in rows
    ]


async def async_import_hourly_statistics(
    hass: HomeAssistant,
    meter_number: str,
    hourly_data: list[dict[str, Any]],
    date: datetime,
    rate_per_unit: float | None = None,
    previous_sums: tuple[float, float | None] | None = None,
) -> tuple[float, float | None] | None:
    """Import hourly water usage data as statistics.

    This function imports hourly water usage data into Home Assistant's
    long-term statistics database, making it available in the Energy Dashboard.

    Args:
        hass: Home Assistant instance
        meter_number: Water meter number
        hourly_data: List of hourly usage records from ACWD API
        date: The date for which this hourly data applies
        rate_per_unit: USD per 748 gallons; when set, also imports the hourly cost statistic
        previous_sums: the previous day's final (usage, cost) sums from an import in the same update, used
            instead of reading them back from the recorder, which may not have saved them yet

    Returns:
        This day's final (usage, cost) sums, or None if nothing was imported
    """
    statistic_id = f"{DOMAIN}:{meter_number}_hourly_usage"

    # Create metadata for the statistics
    metadata = StatisticMetaData(
        has_mean=False,
        has_sum=True,
        mean_type=StatisticMeanType.NONE,
        name=f"ACWD Water Hourly Usage - Meter {meter_number}",
        source=DOMAIN,
        statistic_id=statistic_id,
        unit_of_measurement=UnitOfVolume.GALLONS.value,
        unit_class="volume",
    )

    # Get the last statistic from BEFORE the target date to get the correct baseline
    # This ensures we start from yesterday's final sum, not from earlier today
    # .date() since date param is datetime; timezone-aware to prevent UTC baseline bugs
    target_date_midnight_local = local_midnight(date.date())

    # Convert to UTC for comparison
    target_date_start = dt_util.as_utc(target_date_midnight_local)

    # Start cumulative sum from last known value before the target date
    if previous_sums is not None:
        last_sum = previous_sums[0]
    else:
        last_sum = await _get_baseline_sum(hass, statistic_id, target_date_start)

    # Convert hourly data to statistics
    statistics: list[StatisticData] = []
    cumulative_sum = last_sum

    for record in hourly_data:
        # Parse the hour and usage value
        hourly_str = record.get("Hourly")  # Format: "12:00 AM", "1:00 AM", etc.
        usage_gallons = record.get("UsageValue") or 0

        if not hourly_str or not hourly_str.strip():
            _LOGGER.warning("Skipping record with missing Hourly field")
            continue

        # Parse hour from "HH:MM AM/PM" format
        hour = parse_time_12hr(hourly_str)
        if hour is None:
            _LOGGER.warning("Skipping record with unparseable hour: %r", hourly_str)
            continue

        # Add to cumulative sum
        cumulative_sum += usage_gallons

        # Create timestamp for this hour
        timestamp = date.replace(hour=hour, minute=0, second=0, microsecond=0)
        timestamp_utc = dt_util.as_utc(timestamp)

        statistics.append(
            StatisticData(
                start=timestamp_utc,
                sum=cumulative_sum,
                state=usage_gallons,  # Individual hour usage
            )
        )

    # Import the statistics
    if not statistics:
        return None

    last_start = statistics[-1]["start"]
    later = await _continued_later_rows(hass, statistic_id, last_start, cumulative_sum)
    async_add_external_statistics(hass, metadata, statistics + later)
    _LOGGER.info("Imported %d hourly statistics for %s", len(statistics), date.date())

    cost_sum = None
    if rate_per_unit is not None:
        cost_meta = cost_metadata(meter_number)
        if previous_sums is not None and previous_sums[1] is not None:
            cost_baseline = previous_sums[1]
        else:
            cost_baseline = await _get_baseline_sum(hass, cost_meta["statistic_id"], target_date_start)
        costs = build_cost_statistics(statistics, cost_baseline, rate_per_unit)
        cost_sum = costs[-1]["sum"]
        later_costs = await _continued_later_rows(hass, cost_meta["statistic_id"], last_start, cost_sum)
        async_add_external_statistics(hass, cost_meta, costs + later_costs)

    return cumulative_sum, cost_sum


async def async_import_quarter_hourly_statistics(
    hass: HomeAssistant,
    meter_number: str,
    quarter_hourly_data: list[dict[str, Any]],
    date: datetime,
) -> None:
    """Import 15-minute water usage data as statistics.

    This function imports 15-minute interval water usage data into Home Assistant's
    long-term statistics database for highly granular tracking.

    Args:
        hass: Home Assistant instance
        meter_number: Water meter number
        quarter_hourly_data: List of 15-minute usage records from ACWD API
        date: The date for which this data applies
    """
    statistic_id = f"{DOMAIN}:{meter_number}_quarter_hourly_usage"

    # Create metadata for the statistics
    metadata = StatisticMetaData(
        has_mean=False,
        has_sum=True,
        mean_type=StatisticMeanType.NONE,
        name=f"ACWD Water 15-Min Usage - Meter {meter_number}",
        source=DOMAIN,
        statistic_id=statistic_id,
        unit_of_measurement=UnitOfVolume.GALLONS.value,
        unit_class="volume",
    )

    # Get the last statistic from BEFORE the target date to get the correct baseline
    # This ensures re-imports of the same date don't inflate cumulative sums
    target_date_midnight_local = local_midnight(date.date())
    target_date_start = dt_util.as_utc(target_date_midnight_local)

    # Start cumulative sum from last known value before the target date
    last_sum = await _get_baseline_sum(hass, statistic_id, target_date_start)

    # Convert 15-minute data to statistics
    statistics: list[StatisticData] = []
    cumulative_sum = last_sum

    for record in quarter_hourly_data:
        # Parse the timestamp and usage
        # Assuming API returns Hour and Quarter (0, 15, 30, 45)
        hour = record.get("Hour")
        minute = record.get("Minute")  # Should be 0, 15, 30, or 45
        usage_gallons = record.get("UsageValue") or 0

        if hour is None or minute is None:
            _LOGGER.warning("Skipping record with missing Hour or Minute field")
            continue

        # Add to cumulative sum
        cumulative_sum += usage_gallons

        # Create timestamp
        timestamp = date.replace(hour=hour, minute=minute, second=0, microsecond=0)
        timestamp_utc = dt_util.as_utc(timestamp)

        statistics.append(
            StatisticData(
                start=timestamp_utc,
                sum=cumulative_sum,
                state=usage_gallons,
            )
        )

    # Import the statistics
    if statistics:
        async_add_external_statistics(hass, metadata, statistics)
        _LOGGER.info("Imported %d 15-minute statistics for %s", len(statistics), date.date())


async def async_import_daily_statistics(
    hass: HomeAssistant,
    meter_number: str,
    daily_data: list[dict[str, Any]],
) -> None:
    """Import daily water usage data as statistics.

    This function imports daily water usage summaries, useful for filling in
    historical data or when hourly data is not available.

    Args:
        hass: Home Assistant instance
        meter_number: Water meter number
        daily_data: List of daily usage records from ACWD API
    """
    statistic_id = f"{DOMAIN}:{meter_number}_daily_usage"

    # Create metadata
    metadata = StatisticMetaData(
        has_mean=False,
        has_sum=True,
        mean_type=StatisticMeanType.NONE,
        name=f"ACWD Water Daily Usage - Meter {meter_number}",
        source=DOMAIN,
        statistic_id=statistic_id,
        unit_of_measurement=UnitOfVolume.GALLONS.value,
        unit_class="volume",
    )

    # Determine the earliest date in the import range so re-imports of the
    # same range don't inflate cumulative sums (same protection as hourly).
    earliest_date: datetime | None = None
    for record in daily_data:
        date_str = record.get("UsageDate")
        if not date_str:
            continue
        date_obj = parse_date_long(date_str)
        if date_obj is not None:
            earliest_date = date_obj
            break

    if earliest_date is not None:
        target_date_start = dt_util.as_utc(local_midnight(earliest_date.date()))
        last_sum = await _get_baseline_sum(hass, statistic_id, target_date_start)
    else:
        last_sum = 0.0

    # Convert daily data to statistics
    statistics: list[StatisticData] = []
    cumulative_sum = last_sum

    for record in daily_data:
        # Parse date and usage
        date_str = record.get("UsageDate")  # Format: "December 3, 2025"
        usage_gallons = record.get("UsageValue") or 0

        if not date_str:
            continue

        # Parse the date string
        date_obj = parse_date_long(date_str)
        if date_obj is None:
            _LOGGER.warning("Skipping record with unparseable date: %r", date_str)
            continue
        # Add to cumulative sum
        cumulative_sum += usage_gallons

        # Create timestamp (start of day in local timezone, converted to UTC)
        timestamp_utc = dt_util.as_utc(local_midnight(date_obj.date()))

        statistics.append(
            StatisticData(
                start=timestamp_utc,
                sum=cumulative_sum,
                state=usage_gallons,
            )
        )

    # Import the statistics
    if statistics:
        later = await _continued_later_rows(hass, statistic_id, statistics[-1]["start"], cumulative_sum)
        async_add_external_statistics(hass, metadata, statistics + later)
        _LOGGER.info("Imported %d daily statistics", len(statistics))
