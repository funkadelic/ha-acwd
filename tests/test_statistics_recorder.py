"""Re-imports against a real recorder: the rows after a re-imported day must continue from its new final sum."""

from datetime import date, datetime

import pytest
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from custom_components.acwd.statistics import async_import_daily_statistics, async_import_hourly_statistics

METER = "123456"
USAGE_ID = f"acwd:{METER}_hourly_usage"
COST_ID = f"acwd:{METER}_hourly_cost"
DAILY_ID = f"acwd:{METER}_daily_usage"
RATE = 748.0  # $1 per gallon keeps the cost sums equal to the usage sums


def _hours(gallons):
    hours = ["12:00 AM", *(f"{h}:00 AM" for h in range(1, 12)), "12:00 PM", *(f"{h}:00 PM" for h in range(1, 12))]
    return [{"Hourly": h, "UsageValue": gallons} for h in hours]


def _midnight(day):
    return datetime.combine(day, datetime.min.time(), tzinfo=dt_util.get_default_time_zone())


async def _sums(hass, statistic_id):
    rows = await hass.async_add_executor_job(
        statistics_during_period, hass, dt_util.utc_from_timestamp(0), None, {statistic_id}, "hour", None, {"sum"}
    )
    return [row["sum"] for row in rows.get(statistic_id, [])]


async def _import_hours(hass, day, gallons):
    await async_import_hourly_statistics(hass, METER, _hours(gallons), _midnight(day), RATE)
    await async_wait_recording_done(hass)


@pytest.fixture
async def recorder(recorder_mock, hass):
    """A running recorder in a fixed local time zone."""
    await hass.config.async_set_time_zone("America/Los_Angeles")
    return hass


async def test_reimporting_an_older_day_shifts_the_days_after_it(recorder):
    """Doubling Dec 1 moves every Dec 2 row up by Dec 1's change, for usage and cost alike."""
    hass = recorder
    await _import_hours(hass, date(2025, 12, 1), 1.0)
    await _import_hours(hass, date(2025, 12, 2), 1.0)
    assert (await _sums(hass, USAGE_ID))[-1] == pytest.approx(48)

    await _import_hours(hass, date(2025, 12, 1), 2.0)

    for statistic_id in (USAGE_ID, COST_ID):
        sums = await _sums(hass, statistic_id)
        assert sums[23] == pytest.approx(48)  # Dec 1 now ends at 24 x 2
        assert sums[24] == pytest.approx(49)  # Dec 2 continues from it, with no step at midnight
        assert sums[-1] == pytest.approx(72)


async def test_reimporting_unchanged_data_moves_nothing(recorder):
    """Importing the same older day twice leaves the later rows where they were."""
    hass = recorder
    await _import_hours(hass, date(2025, 12, 1), 1.0)
    await _import_hours(hass, date(2025, 12, 2), 1.0)
    before = await _sums(hass, USAGE_ID)

    await _import_hours(hass, date(2025, 12, 1), 1.0)
    await _import_hours(hass, date(2025, 12, 1), 1.0)

    assert await _sums(hass, USAGE_ID) == pytest.approx(before)


async def test_reimporting_a_daily_range_shifts_the_days_after_it(recorder):
    """A re-imported daily range moves the later days by the range's change."""
    hass = recorder

    async def _import(days, gallons):
        records = [{"UsageDate": d.strftime("%B %-d, %Y"), "UsageValue": gallons} for d in days]
        await async_import_daily_statistics(hass, METER, records)
        await async_wait_recording_done(hass)

    await _import([date(2025, 12, d) for d in (1, 2, 3)], 10.0)
    await _import([date(2025, 12, 1)], 15.0)

    assert await _sums(hass, DAILY_ID) == pytest.approx([15, 25, 35])
