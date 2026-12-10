"""Tests for the options flow that sets the water rate."""

import math
from unittest.mock import MagicMock

import pytest
import voluptuous as vol

from custom_components.acwd.config_flow import ConfigFlow
from tests.helpers import make_mock_entry


def _make_flow(mock_hass, options=None):
    """Return an options flow bound to a config entry with the given options."""
    entry = make_mock_entry()
    entry.options = options or {}
    mock_hass.config_entries.async_get_known_entry = MagicMock(return_value=entry)
    flow = ConfigFlow.async_get_options_flow(entry)
    flow.hass = mock_hass
    flow.handler = entry.entry_id
    return flow


@pytest.mark.unit
@pytest.mark.asyncio
class TestOptionsFlow:
    """Rate option behavior."""

    async def test_form_defaults_to_current_rate(self, mock_hass):
        """The form offers $5.38 when unset, otherwise the stored rate."""
        fresh = await _make_flow(mock_hass).async_step_init()
        stored = await _make_flow(mock_hass, {"rate_per_unit": 7.25}).async_step_init()

        assert fresh["data_schema"]({}) == {"rate_per_unit": 5.38}
        assert stored["data_schema"]({}) == {"rate_per_unit": 7.25}

    async def test_valid_rate_is_saved(self, mock_hass):
        """A positive rate entered in the form is stored as a float."""
        flow = _make_flow(mock_hass)
        form = await flow.async_step_init()

        result = await flow.async_step_init(form["data_schema"]({"rate_per_unit": "6.10"}))

        assert result["type"] == "create_entry"
        assert result["data"] == {"rate_per_unit": 6.10}

    @pytest.mark.parametrize("rate", [0, -1.5, math.inf, math.nan])
    async def test_invalid_rate_is_rejected(self, mock_hass, rate):
        """Zero, negative, and non-finite rates re-show the form with an error."""
        result = await _make_flow(mock_hass).async_step_init({"rate_per_unit": rate})

        assert result["type"] == "form"
        assert result["errors"] == {"rate_per_unit": "invalid_rate"}

    @pytest.mark.parametrize("rate", ["abc", None])
    async def test_non_numeric_rate_is_rejected_by_form(self, mock_hass, rate):
        """The form refuses a non-numeric rate before it reaches the save step."""
        form = await _make_flow(mock_hass).async_step_init()

        with pytest.raises(vol.Invalid):
            form["data_schema"]({"rate_per_unit": rate})


@pytest.mark.unit
@pytest.mark.asyncio
class TestChannelOption:
    """Verification code channel option."""

    async def test_unset_channel_stays_unset(self, mock_hass):
        """With no channel chosen yet the form leaves it out of the saved options."""
        flow = _make_flow(mock_hass)
        form = await flow.async_step_init()

        result = await flow.async_step_init(form["data_schema"]({"rate_per_unit": 5.0}))

        assert result["data"] == {"rate_per_unit": 5.0}

    async def test_stored_channel_is_default_and_can_change(self, mock_hass):
        """The stored channel is preselected and a new choice is saved."""
        flow = _make_flow(mock_hass, {"rate_per_unit": 5.0, "channel": "sms"})
        form = await flow.async_step_init()

        assert form["data_schema"]({})["channel"] == "sms"
        result = await flow.async_step_init(form["data_schema"]({"channel": "email"}))

        assert result["data"] == {"rate_per_unit": 5.0, "channel": "email"}

    async def test_save_keeps_other_options(self, mock_hass):
        """Saving merges into the stored options instead of replacing them."""
        flow = _make_flow(mock_hass, {"rate_per_unit": 5.0, "channel": "sms", "other": 1})

        result = await flow.async_step_init({"rate_per_unit": 6.0, "channel": "email"})

        assert result["data"] == {"rate_per_unit": 6.0, "channel": "email", "other": 1}

    async def test_invalid_rate_keeps_entered_channel(self, mock_hass):
        """After a rate error the form suggests the channel the user just picked."""
        flow = _make_flow(mock_hass, {"rate_per_unit": 5.0, "channel": "sms"})

        result = await flow.async_step_init({"rate_per_unit": 0, "channel": "email"})

        key = next(k for k in result["data_schema"].schema if k == "channel")
        assert key.description["suggested_value"] == "email"
