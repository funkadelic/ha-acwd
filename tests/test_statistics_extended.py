"""Extended statistics tests — quarter-hourly, daily, and hourly edge cases.

Covers previously-untested branches in statistics.py to bring coverage from 46% to 80%+:
- async_import_hourly_statistics: missing/unparseable Hourly field, float timestamp, empty data
- async_import_quarter_hourly_statistics: all branches
- async_import_daily_statistics: all branches
"""

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.components.recorder.statistics import StatisticMeanType
from homeassistant.const import UnitOfVolume
from homeassistant.util import dt as dt_util

from custom_components.acwd.const import DOMAIN
from custom_components.acwd.statistics import (
    async_import_daily_statistics,
    async_import_hourly_statistics,
    async_import_quarter_hourly_statistics,
)
from tests.helpers import (
    make_baseline_mock,
    make_date_dt,
    patch_statistics,
)

# ---------------------------------------------------------------------------
# Hourly edge cases
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
class TestHourlyEdgeCases:
    """Edge cases for async_import_hourly_statistics()."""

    async def test_missing_hourly_field_none_is_skipped(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Records with Hourly=None are skipped; only valid records are imported."""
        mock_get_last_stats = Mock(return_value={})
        date_dt = make_date_dt(date(2025, 12, 9), pst_timezone)

        hourly_records = [
            {"Hourly": None, "UsageValue": 5.0},
            {"Hourly": "", "UsageValue": 5.0},
            {"Hourly": "12:00 AM", "UsageValue": 3.0},
        ]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_hourly_statistics(mock_hass, meter_number, hourly_records, date_dt)

        assert mock_async_add_external_statistics.called
        statistics = mock_async_add_external_statistics.call_args[0][2]
        assert len(statistics) == 1
        assert statistics[0]["sum"] == pytest.approx(3.0, rel=0.01)

    async def test_unparseable_hourly_value_is_skipped(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Records with an unparseable Hourly string are skipped."""
        mock_get_last_stats = Mock(return_value={})
        date_dt = make_date_dt(date(2025, 12, 9), pst_timezone)

        hourly_records = [
            {"Hourly": "bad-time", "UsageValue": 5.0},
            {"Hourly": "1:00 AM", "UsageValue": 2.0},
        ]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_hourly_statistics(mock_hass, meter_number, hourly_records, date_dt)

        statistics = mock_async_add_external_statistics.call_args[0][2]
        assert len(statistics) == 1
        assert statistics[0]["sum"] == pytest.approx(2.0, rel=0.01)

    async def test_float_timestamp_in_extended_search_is_converted_to_datetime(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Float Unix timestamp in the earlier search is converted to datetime."""
        statistic_id = f"acwd:{meter_number}_hourly_usage"
        date_dt = make_date_dt(date(2025, 12, 10), pst_timezone)

        today_8am_utc = datetime(2025, 12, 10, 16, 0, 0, tzinfo=UTC)
        today_float_ts = today_8am_utc.timestamp()

        yesterday_11pm_utc = datetime(2025, 12, 10, 7, 0, 0, tzinfo=UTC)
        yesterday_float_ts = yesterday_11pm_utc.timestamp()
        yesterday_sum = 500.0

        call_count = {"n": 0}

        def _get_last_stats(*_args, **_kwargs):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return {
                    statistic_id: [
                        {"start": today_float_ts, "sum": 800.0},
                    ]
                }
            else:
                return {
                    statistic_id: [
                        {"start": today_float_ts, "sum": 800.0},
                        {"start": yesterday_float_ts, "sum": yesterday_sum},
                    ]
                }

        hourly_records = [{"Hourly": "12:00 AM", "UsageValue": 10.0}]

        with (
            patch_statistics(
                mock_get_instance,
                mock_async_add_external_statistics,
                _get_last_stats,
                pst_timezone,
            ),
            patch("custom_components.acwd.statistics._continued_later_rows", AsyncMock(return_value=[])),
        ):
            await async_import_hourly_statistics(mock_hass, meter_number, hourly_records, date_dt)

        statistics = mock_async_add_external_statistics.call_args[0][2]
        assert statistics[0]["sum"] == pytest.approx(510.0, rel=0.01)
        assert call_count["n"] == 2

    async def test_empty_hourly_data_does_not_call_add_external_statistics(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Empty hourly_data list: async_add_external_statistics is NOT called."""
        mock_get_last_stats = Mock(return_value={})
        date_dt = make_date_dt(date(2025, 12, 9), pst_timezone)

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_hourly_statistics(mock_hass, meter_number, [], date_dt)

        assert not mock_async_add_external_statistics.called

    async def test_full_metadata_and_statistics_list(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Every metadata field and every statistic record (start/sum/state) is exact.

        date_dt carries a nonzero minute/second/microsecond so the per-record
        replace() call is proven to zero them out, not just leave them as-is.
        """
        mock_get_last_stats = Mock(return_value={})
        date_dt = datetime(2025, 12, 9, 0, 30, 15, 500000, tzinfo=pst_timezone)

        hourly_records = [
            {"Hourly": "12:00 AM", "UsageValue": 1.0},
            {"Hourly": "1:00 AM", "UsageValue": 2.0},
            {"Hourly": "11:00 PM", "UsageValue": 3.0},
        ]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_hourly_statistics(mock_hass, meter_number, hourly_records, date_dt)

        statistic_id = f"{DOMAIN}:{meter_number}_hourly_usage"
        expected_metadata = {
            "has_mean": False,
            "has_sum": True,
            "mean_type": StatisticMeanType.NONE,
            "name": f"ACWD Water Hourly Usage - Meter {meter_number}",
            "source": DOMAIN,
            "statistic_id": statistic_id,
            "unit_of_measurement": UnitOfVolume.GALLONS.value,
            "unit_class": "volume",
        }
        expected_statistics = [
            {"start": dt_util.as_utc(date_dt.replace(hour=0, minute=0, second=0, microsecond=0)), "sum": 1.0, "state": 1.0},
            {"start": dt_util.as_utc(date_dt.replace(hour=1, minute=0, second=0, microsecond=0)), "sum": 3.0, "state": 2.0},
            {"start": dt_util.as_utc(date_dt.replace(hour=23, minute=0, second=0, microsecond=0)), "sum": 6.0, "state": 3.0},
        ]
        mock_async_add_external_statistics.assert_called_once_with(mock_hass, expected_metadata, expected_statistics)

    async def test_baseline_sum_called_with_expected_args(
        self,
        mock_hass,
        meter_number,
        pst_timezone,
    ):
        """hass, statistic_id, and the local-midnight target are forwarded to _get_baseline_sum."""
        date_dt = make_date_dt(date(2025, 12, 10), pst_timezone)
        statistic_id = f"{DOMAIN}:{meter_number}_hourly_usage"
        expected_target = dt_util.as_utc(datetime(2025, 12, 10, tzinfo=pst_timezone))

        mock_baseline = AsyncMock(return_value=10.0)
        mock_add_stats = Mock()

        with (
            patch("custom_components.acwd.statistics._get_baseline_sum", mock_baseline),
            patch("custom_components.acwd.statistics._continued_later_rows", AsyncMock(return_value=[])),
            patch("custom_components.acwd.statistics.async_add_external_statistics", mock_add_stats),
            patch("custom_components.acwd.statistics.dt_util.get_default_time_zone", return_value=pst_timezone),
        ):
            await async_import_hourly_statistics(mock_hass, meter_number, [{"Hourly": "12:00 AM", "UsageValue": 1.0}], date_dt)

        mock_baseline.assert_called_once_with(mock_hass, statistic_id, expected_target)


# ---------------------------------------------------------------------------
# Task 2B: Quarter-hourly statistics
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
class TestQuarterHourlyStatistics:
    """Tests for async_import_quarter_hourly_statistics()."""

    async def test_basic_cumulative_sum_four_records(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """4 records across hour 0 (minutes 0/15/30/45) produce correct cumulative sum."""
        mock_get_last_stats = Mock(return_value={})
        date_dt = make_date_dt(date(2025, 12, 9), pst_timezone)

        quarter_records = [
            {"Hour": 0, "Minute": 0, "UsageValue": 5.0},
            {"Hour": 0, "Minute": 15, "UsageValue": 3.0},
            {"Hour": 0, "Minute": 30, "UsageValue": 7.0},
            {"Hour": 0, "Minute": 45, "UsageValue": 2.0},
        ]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_quarter_hourly_statistics(mock_hass, meter_number, quarter_records, date_dt)

        assert mock_async_add_external_statistics.called
        statistics = mock_async_add_external_statistics.call_args[0][2]
        assert len(statistics) == 4
        assert statistics[0]["sum"] == pytest.approx(5.0, rel=0.01)
        assert statistics[1]["sum"] == pytest.approx(8.0, rel=0.01)
        assert statistics[2]["sum"] == pytest.approx(15.0, rel=0.01)
        assert statistics[3]["sum"] == pytest.approx(17.0, rel=0.01)

    async def test_statistic_id_uses_quarter_hourly_suffix(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """statistic_id for quarter-hourly uses the _quarter_hourly_usage suffix."""
        mock_get_last_stats = Mock(return_value={})
        date_dt = make_date_dt(date(2025, 12, 9), pst_timezone)

        quarter_records = [{"Hour": 0, "Minute": 0, "UsageValue": 1.0}]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_quarter_hourly_statistics(mock_hass, meter_number, quarter_records, date_dt)

        metadata = mock_async_add_external_statistics.call_args[0][1]
        assert metadata["statistic_id"] == f"acwd:{meter_number}_quarter_hourly_usage"

    async def test_record_with_none_hour_is_skipped(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Records with Hour=None are skipped."""
        mock_get_last_stats = Mock(return_value={})
        date_dt = make_date_dt(date(2025, 12, 9), pst_timezone)

        quarter_records = [
            {"Hour": None, "Minute": 0, "UsageValue": 1.0},
            {"Hour": 0, "Minute": 15, "UsageValue": 4.0},
        ]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_quarter_hourly_statistics(mock_hass, meter_number, quarter_records, date_dt)

        statistics = mock_async_add_external_statistics.call_args[0][2]
        assert len(statistics) == 1
        assert statistics[0]["sum"] == pytest.approx(4.0, rel=0.01)

    async def test_record_with_none_minute_is_skipped(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Records with Minute=None are skipped."""
        mock_get_last_stats = Mock(return_value={})
        date_dt = make_date_dt(date(2025, 12, 9), pst_timezone)

        quarter_records = [
            {"Hour": 0, "Minute": None, "UsageValue": 1.0},
            {"Hour": 0, "Minute": 30, "UsageValue": 6.0},
        ]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_quarter_hourly_statistics(mock_hass, meter_number, quarter_records, date_dt)

        statistics = mock_async_add_external_statistics.call_args[0][2]
        assert len(statistics) == 1
        assert statistics[0]["sum"] == pytest.approx(6.0, rel=0.01)

    async def test_baseline_is_zero_when_no_prior_stats(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Baseline = 0 when no prior statistics exist."""
        mock_get_last_stats = Mock(return_value={})
        date_dt = make_date_dt(date(2025, 12, 9), pst_timezone)

        quarter_records = [{"Hour": 0, "Minute": 0, "UsageValue": 10.0}]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_quarter_hourly_statistics(mock_hass, meter_number, quarter_records, date_dt)

        statistics = mock_async_add_external_statistics.call_args[0][2]
        assert statistics[0]["sum"] == pytest.approx(10.0, rel=0.01)

    async def test_baseline_from_yesterday_prior_to_target_date(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Baseline uses sum from last stat BEFORE target date midnight."""
        statistic_id = f"acwd:{meter_number}_quarter_hourly_usage"
        date_dt = make_date_dt(date(2025, 12, 10), pst_timezone)

        yesterday_stat_utc = datetime(2025, 12, 10, 7, 0, 0, tzinfo=UTC)
        yesterday_sum = 250.0

        mock_get_last_stats = make_baseline_mock(statistic_id, yesterday_stat_utc, yesterday_sum)

        quarter_records = [{"Hour": 0, "Minute": 0, "UsageValue": 5.0}]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_quarter_hourly_statistics(mock_hass, meter_number, quarter_records, date_dt)

        statistics = mock_async_add_external_statistics.call_args[0][2]
        assert statistics[0]["sum"] == pytest.approx(yesterday_sum + 5.0, rel=0.01)

    async def test_earlier_search_when_last_stat_is_from_today(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """The earlier search runs when the last stat is from the target date."""
        statistic_id = f"acwd:{meter_number}_quarter_hourly_usage"
        date_dt = make_date_dt(date(2025, 12, 10), pst_timezone)

        today_stat_utc = datetime(2025, 12, 10, 12, 0, 0, tzinfo=UTC)
        today_sum = 900.0

        yesterday_stat_utc = datetime(2025, 12, 10, 7, 0, 0, tzinfo=UTC)
        yesterday_sum = 300.0

        call_count = {"n": 0}

        def _get_last_stats(*_args, **_kwargs):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return {statistic_id: [{"start": today_stat_utc, "sum": today_sum}]}
            return {
                statistic_id: [
                    {"start": today_stat_utc, "sum": today_sum},
                    {"start": yesterday_stat_utc, "sum": yesterday_sum},
                ]
            }

        quarter_records = [{"Hour": 0, "Minute": 0, "UsageValue": 8.0}]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            _get_last_stats,
            pst_timezone,
        ):
            await async_import_quarter_hourly_statistics(mock_hass, meter_number, quarter_records, date_dt)

        assert call_count["n"] == 2
        statistics = mock_async_add_external_statistics.call_args[0][2]
        assert statistics[0]["sum"] == pytest.approx(yesterday_sum + 8.0, rel=0.01)

    async def test_float_timestamp_in_quarter_hourly_extended_search_is_converted(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Float Unix timestamps in quarter-hourly extended search are converted to datetime."""
        statistic_id = f"acwd:{meter_number}_quarter_hourly_usage"
        date_dt = make_date_dt(date(2025, 12, 10), pst_timezone)

        today_stat_utc = datetime(2025, 12, 10, 12, 0, 0, tzinfo=UTC)
        today_float_ts = today_stat_utc.timestamp()

        yesterday_stat_utc = datetime(2025, 12, 10, 7, 0, 0, tzinfo=UTC)
        yesterday_float_ts = yesterday_stat_utc.timestamp()
        yesterday_sum = 400.0

        call_count = {"n": 0}

        def _get_last_stats(*_args, **_kwargs):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return {statistic_id: [{"start": today_float_ts, "sum": 700.0}]}
            return {
                statistic_id: [
                    {"start": today_float_ts, "sum": 700.0},
                    {"start": yesterday_float_ts, "sum": yesterday_sum},
                ]
            }

        quarter_records = [{"Hour": 0, "Minute": 0, "UsageValue": 3.0}]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            _get_last_stats,
            pst_timezone,
        ):
            await async_import_quarter_hourly_statistics(mock_hass, meter_number, quarter_records, date_dt)

        statistics = mock_async_add_external_statistics.call_args[0][2]
        assert statistics[0]["sum"] == pytest.approx(yesterday_sum + 3.0, rel=0.01)

    async def test_empty_quarter_hourly_data_does_not_call_add_external_statistics(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Empty quarter_hourly_data list: async_add_external_statistics is NOT called."""
        mock_get_last_stats = Mock(return_value={})
        date_dt = make_date_dt(date(2025, 12, 9), pst_timezone)

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_quarter_hourly_statistics(mock_hass, meter_number, [], date_dt)

        assert not mock_async_add_external_statistics.called

    async def test_full_metadata_and_statistics_list(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Every metadata field and every statistic record (start/sum/state) is exact.

        date_dt carries a nonzero second/microsecond so the per-record replace()
        call is proven to zero them out, not just leave them as-is.
        """
        mock_get_last_stats = Mock(return_value={})
        date_dt = datetime(2025, 12, 9, 0, 0, 15, 500000, tzinfo=pst_timezone)

        quarter_records = [
            {"Hour": 0, "Minute": 0, "UsageValue": 1.0},
            {"Hour": 0, "Minute": 15, "UsageValue": 2.0},
            {"Hour": 23, "Minute": 45, "UsageValue": 3.0},
        ]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_quarter_hourly_statistics(mock_hass, meter_number, quarter_records, date_dt)

        statistic_id = f"{DOMAIN}:{meter_number}_quarter_hourly_usage"
        expected_metadata = {
            "has_mean": False,
            "has_sum": True,
            "mean_type": StatisticMeanType.NONE,
            "name": f"ACWD Water 15-Min Usage - Meter {meter_number}",
            "source": DOMAIN,
            "statistic_id": statistic_id,
            "unit_of_measurement": UnitOfVolume.GALLONS.value,
            "unit_class": "volume",
        }
        expected_statistics = [
            {"start": dt_util.as_utc(date_dt.replace(hour=0, minute=0, second=0, microsecond=0)), "sum": 1.0, "state": 1.0},
            {"start": dt_util.as_utc(date_dt.replace(hour=0, minute=15, second=0, microsecond=0)), "sum": 3.0, "state": 2.0},
            {"start": dt_util.as_utc(date_dt.replace(hour=23, minute=45, second=0, microsecond=0)), "sum": 6.0, "state": 3.0},
        ]
        mock_async_add_external_statistics.assert_called_once_with(mock_hass, expected_metadata, expected_statistics)

    async def test_usage_value_zero_is_not_replaced_by_default(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """A record with UsageValue=0.0 contributes 0, not a truthy default of 1."""
        mock_get_last_stats = Mock(return_value={})
        date_dt = make_date_dt(date(2025, 12, 9), pst_timezone)

        quarter_records = [
            {"Hour": 0, "Minute": 0, "UsageValue": 0.0},
            {"Hour": 0, "Minute": 15, "UsageValue": 5.0},
        ]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_quarter_hourly_statistics(mock_hass, meter_number, quarter_records, date_dt)

        statistics = mock_async_add_external_statistics.call_args[0][2]
        assert statistics[0]["sum"] == pytest.approx(0.0)
        assert statistics[1]["sum"] == pytest.approx(5.0)

    async def test_baseline_sum_called_with_expected_args(
        self,
        mock_hass,
        meter_number,
        pst_timezone,
    ):
        """hass, statistic_id and the local-midnight target are forwarded."""
        date_dt = make_date_dt(date(2025, 12, 10), pst_timezone)
        statistic_id = f"{DOMAIN}:{meter_number}_quarter_hourly_usage"
        expected_target = dt_util.as_utc(datetime(2025, 12, 10, tzinfo=pst_timezone))

        mock_baseline = AsyncMock(return_value=10.0)
        mock_add_stats = Mock()

        with (
            patch("custom_components.acwd.statistics._get_baseline_sum", mock_baseline),
            patch("custom_components.acwd.statistics.async_add_external_statistics", mock_add_stats),
            patch("custom_components.acwd.statistics.dt_util.get_default_time_zone", return_value=pst_timezone),
        ):
            await async_import_quarter_hourly_statistics(
                mock_hass, meter_number, [{"Hour": 0, "Minute": 0, "UsageValue": 1.0}], date_dt
            )

        mock_baseline.assert_called_once_with(mock_hass, statistic_id, expected_target)


# ---------------------------------------------------------------------------
# Task 2C: Daily statistics
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
class TestDailyStatistics:
    """Tests for async_import_daily_statistics()."""

    async def test_basic_three_records_produce_cumulative_sum(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """3 records produce cumulative sums: 100, 300, 350."""
        mock_get_last_stats = Mock(return_value={})

        daily_records = [
            {"UsageDate": "December 1, 2025", "UsageValue": 100.0},
            {"UsageDate": "December 2, 2025", "UsageValue": 200.0},
            {"UsageDate": "December 3, 2025", "UsageValue": 50.0},
        ]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_daily_statistics(mock_hass, meter_number, daily_records)

        assert mock_async_add_external_statistics.called
        statistics = mock_async_add_external_statistics.call_args[0][2]
        assert len(statistics) == 3
        assert statistics[0]["sum"] == pytest.approx(100.0, rel=0.01)
        assert statistics[1]["sum"] == pytest.approx(300.0, rel=0.01)
        assert statistics[2]["sum"] == pytest.approx(350.0, rel=0.01)

    async def test_record_with_missing_usage_date_is_skipped(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Records with UsageDate=None are skipped via 'continue' (not a warning)."""
        mock_get_last_stats = Mock(return_value={})

        daily_records = [
            {"UsageDate": None, "UsageValue": 5.0},
            {"UsageDate": "December 1, 2025", "UsageValue": 100.0},
        ]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_daily_statistics(mock_hass, meter_number, daily_records)

        statistics = mock_async_add_external_statistics.call_args[0][2]
        assert len(statistics) == 1
        assert statistics[0]["sum"] == pytest.approx(100.0, rel=0.01)

    async def test_record_with_unparseable_date_string_is_skipped(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Records with an unparseable date string are skipped (with warning logged)."""
        mock_get_last_stats = Mock(return_value={})

        daily_records = [
            {"UsageDate": "bad date", "UsageValue": 5.0},
            {"UsageDate": "December 2, 2025", "UsageValue": 75.0},
        ]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_daily_statistics(mock_hass, meter_number, daily_records)

        statistics = mock_async_add_external_statistics.call_args[0][2]
        assert len(statistics) == 1
        assert statistics[0]["sum"] == pytest.approx(75.0, rel=0.01)

    async def test_baseline_uses_last_known_sum(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Baseline from prior sum is applied to all cumulative sums."""
        statistic_id = f"acwd:{meter_number}_daily_usage"
        prior_sum = 500.0

        nov30_utc = datetime(2025, 11, 30, 8, 0, tzinfo=UTC)
        mock_get_last_stats = Mock(return_value={statistic_id: [{"sum": prior_sum, "start": nov30_utc}]})

        daily_records = [
            {"UsageDate": "December 1, 2025", "UsageValue": 100.0},
        ]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_daily_statistics(mock_hass, meter_number, daily_records)

        statistics = mock_async_add_external_statistics.call_args[0][2]
        assert statistics[0]["sum"] == pytest.approx(prior_sum + 100.0, rel=0.01)

    async def test_statistic_id_uses_daily_usage_suffix(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """statistic_id for daily statistics uses _daily_usage suffix."""
        mock_get_last_stats = Mock(return_value={})

        daily_records = [{"UsageDate": "December 1, 2025", "UsageValue": 50.0}]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_daily_statistics(mock_hass, meter_number, daily_records)

        metadata = mock_async_add_external_statistics.call_args[0][1]
        assert metadata["statistic_id"].endswith("_daily_usage")

    async def test_empty_daily_data_does_not_call_add_external_statistics(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Empty daily_data list: async_add_external_statistics is NOT called."""
        mock_get_last_stats = Mock(return_value={})

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_daily_statistics(mock_hass, meter_number, [])

        assert not mock_async_add_external_statistics.called

    async def test_full_metadata_and_statistics_list(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """Every metadata field and every statistic record (start/sum/state) is exact."""
        mock_get_last_stats = Mock(return_value={})

        daily_records = [
            {"UsageDate": "December 1, 2025", "UsageValue": 10.0},
            {"UsageDate": "December 2, 2025", "UsageValue": 20.0},
        ]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_daily_statistics(mock_hass, meter_number, daily_records)

        statistic_id = f"{DOMAIN}:{meter_number}_daily_usage"
        expected_metadata = {
            "has_mean": False,
            "has_sum": True,
            "mean_type": StatisticMeanType.NONE,
            "name": f"ACWD Water Daily Usage - Meter {meter_number}",
            "source": DOMAIN,
            "statistic_id": statistic_id,
            "unit_of_measurement": UnitOfVolume.GALLONS.value,
            "unit_class": "volume",
        }
        expected_statistics = [
            {"start": dt_util.as_utc(datetime(2025, 12, 1, tzinfo=pst_timezone)), "sum": 10.0, "state": 10.0},
            {"start": dt_util.as_utc(datetime(2025, 12, 2, tzinfo=pst_timezone)), "sum": 30.0, "state": 20.0},
        ]
        mock_async_add_external_statistics.assert_called_once_with(mock_hass, expected_metadata, expected_statistics)

    async def test_usage_value_zero_is_not_replaced_by_default(
        self,
        mock_hass,
        mock_get_instance,
        mock_async_add_external_statistics,
        meter_number,
        pst_timezone,
    ):
        """A record with UsageValue=0.0 contributes 0, not a truthy default of 1."""
        mock_get_last_stats = Mock(return_value={})

        daily_records = [
            {"UsageDate": "December 1, 2025", "UsageValue": 0.0},
            {"UsageDate": "December 2, 2025", "UsageValue": 5.0},
        ]

        with patch_statistics(
            mock_get_instance,
            mock_async_add_external_statistics,
            mock_get_last_stats,
            pst_timezone,
        ):
            await async_import_daily_statistics(mock_hass, meter_number, daily_records)

        statistics = mock_async_add_external_statistics.call_args[0][2]
        assert statistics[0]["sum"] == pytest.approx(0.0)
        assert statistics[1]["sum"] == pytest.approx(5.0)

    async def test_baseline_sum_called_with_expected_args(
        self,
        mock_hass,
        meter_number,
        pst_timezone,
    ):
        """hass, statistic_id, and local midnight of the earliest parseable date are forwarded."""
        statistic_id = f"{DOMAIN}:{meter_number}_daily_usage"
        expected_target = dt_util.as_utc(datetime(2025, 12, 1, tzinfo=pst_timezone))

        mock_baseline = AsyncMock(return_value=10.0)
        mock_add_stats = Mock()

        daily_records = [
            {"UsageDate": "December 1, 2025", "UsageValue": 1.0},
        ]

        with (
            patch("custom_components.acwd.statistics._get_baseline_sum", mock_baseline),
            patch("custom_components.acwd.statistics._continued_later_rows", AsyncMock(return_value=[])),
            patch("custom_components.acwd.statistics.async_add_external_statistics", mock_add_stats),
            patch("custom_components.acwd.statistics.dt_util.get_default_time_zone", return_value=pst_timezone),
        ):
            await async_import_daily_statistics(mock_hass, meter_number, daily_records)

        mock_baseline.assert_called_once_with(mock_hass, statistic_id, expected_target)

    async def test_earliest_date_skips_leading_unparseable_records(
        self,
        mock_hass,
        meter_number,
        pst_timezone,
    ):
        """The baseline target is taken from the first parseable date, not the first record."""
        statistic_id = f"{DOMAIN}:{meter_number}_daily_usage"
        expected_target = dt_util.as_utc(datetime(2025, 12, 5, tzinfo=pst_timezone))

        mock_baseline = AsyncMock(return_value=0.0)
        mock_add_stats = Mock()

        daily_records = [
            {"UsageDate": None, "UsageValue": 1.0},
            {"UsageDate": "bad date", "UsageValue": 2.0},
            {"UsageDate": "December 5, 2025", "UsageValue": 3.0},
            {"UsageDate": "December 6, 2025", "UsageValue": 4.0},
        ]

        with (
            patch("custom_components.acwd.statistics._get_baseline_sum", mock_baseline),
            patch("custom_components.acwd.statistics._continued_later_rows", AsyncMock(return_value=[])),
            patch("custom_components.acwd.statistics.async_add_external_statistics", mock_add_stats),
            patch("custom_components.acwd.statistics.dt_util.get_default_time_zone", return_value=pst_timezone),
        ):
            await async_import_daily_statistics(mock_hass, meter_number, daily_records)

        mock_baseline.assert_called_once_with(mock_hass, statistic_id, expected_target)
        statistics = mock_add_stats.call_args[0][2]
        assert len(statistics) == 2
