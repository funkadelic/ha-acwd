"""Re-imports against a real recorder: the rows after a re-imported day must continue from its new final sum."""

import threading
from dataclasses import dataclass
from datetime import date, datetime

import pytest
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.components.recorder.tasks import RecorderTask
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from custom_components.acwd import _async_wait_for_saved_statistics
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


async def _import_hours(hass, day, gallons, previous_sums=None, *, wait=True):
    sums = await async_import_hourly_statistics(hass, METER, _hours(gallons), _midnight(day), RATE, previous_sums)
    if wait:
        await async_wait_recording_done(hass)
    return sums


@dataclass(slots=True)
class _HoldRecorder(RecorderTask):
    """Keep the recorder busy until released, so imports queued meanwhile read stale data."""

    release: threading.Event

    def run(self, instance):
        self.release.wait(10)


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
        records = [{"UsageDate": f"{d:%B} {d.day}, {d.year}", "UsageValue": gallons} for d in days]
        await async_import_daily_statistics(hass, METER, records)
        await async_wait_recording_done(hass)

    await _import([date(2025, 12, d) for d in (1, 2, 3)], 10.0)
    await _import([date(2025, 12, 1)], 15.0)

    assert await _sums(hass, DAILY_ID) == pytest.approx([15, 25, 35])


async def test_same_day_twice_while_the_recorder_lags(recorder):
    """Two imports of one day that both read before either is saved move the later rows once, not twice."""
    hass = recorder
    await _import_hours(hass, date(2025, 12, 1), 1.0)
    await _import_hours(hass, date(2025, 12, 2), 1.0)

    release = threading.Event()
    get_instance(hass).queue_task(_HoldRecorder(release))
    await _import_hours(hass, date(2025, 12, 1), 2.0, wait=False)
    await _import_hours(hass, date(2025, 12, 1), 2.0, wait=False)
    release.set()
    await async_wait_recording_done(hass)

    sums = await _sums(hass, USAGE_ID)
    assert sums[24] == pytest.approx(49)
    assert sums[-1] == pytest.approx(72)


async def test_backfilling_a_missing_day_moves_the_days_after_it(recorder):
    """A day imported into a gap continues from the day before, and the days after it follow."""
    hass = recorder
    await _import_hours(hass, date(2025, 12, 1), 1.0)
    await _import_hours(hass, date(2025, 12, 3), 1.0)  # built on Dec 1, since Dec 2 is missing

    await _import_hours(hass, date(2025, 12, 2), 1.0)

    sums = await _sums(hass, USAGE_ID)
    assert sums[47] == pytest.approx(48)
    assert sums[48] == pytest.approx(49)
    assert sums[-1] == pytest.approx(72)


async def test_update_imports_yesterday_then_today_in_one_go(recorder):
    """The coordinator re-imports yesterday and imports today in one update, before the recorder saves either."""
    hass = recorder
    await _import_hours(hass, date(2025, 12, 1), 1.0)
    await _import_hours(hass, date(2025, 12, 2), 1.0)

    yesterday = await _import_hours(hass, date(2025, 12, 1), 2.0, wait=False)
    await _import_hours(hass, date(2025, 12, 2), 1.0, yesterday)

    sums = await _sums(hass, USAGE_ID)
    assert sums[23] == pytest.approx(48)
    assert sums[24] == pytest.approx(49)
    assert sums[-1] == pytest.approx(72)


async def test_services_wait_so_a_later_correction_is_not_overwritten(recorder):
    """Correcting Dec 2, then Dec 1, while the recorder lags keeps Dec 2's new usage, as the services wait in between."""
    hass = recorder
    await _import_hours(hass, date(2025, 12, 1), 1.0)
    await _import_hours(hass, date(2025, 12, 2), 1.0)

    release = threading.Event()
    get_instance(hass).queue_task(_HoldRecorder(release))
    await _import_hours(hass, date(2025, 12, 2), 3.0, wait=False)
    waiting = hass.async_create_task(_async_wait_for_saved_statistics(hass))
    release.set()
    await waiting
    await _import_hours(hass, date(2025, 12, 1), 2.0)

    sums = await _sums(hass, USAGE_ID)
    assert sums[24] == pytest.approx(51)
    assert sums[-1] == pytest.approx(120)
