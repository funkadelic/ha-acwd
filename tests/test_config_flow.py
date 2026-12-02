"""Tests for config_flow.py - ACWD configuration flow."""

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import requests

from custom_components.acwd.config_flow import STEP_USER_DATA_SCHEMA, ConfigFlow
from tests.test_acwd_api import _login_page_response, _update_state_response, _validate_login_response

# -- Fixtures ----------------------------------------------------------------


USER_INPUT = {"username": "testuser", "password": "testpass"}  # NOSONAR
COOKIES = {"ASP.NET_SessionId": "abc"}


def _client(**overrides):
    """A MagicMock client that logs in without a challenge."""
    client = MagicMock()
    client.login.return_value = True
    client.user_info = {"Name": "Test User", "AccountNumber": "12345"}
    client.session_cookies = COOKIES
    for name, value in overrides.items():
        setattr(client, name, value)
    return client


# -- ConfigFlow.async_step_user tests ----------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
class TestConfigFlowAsyncStepUser:
    """Tests for ConfigFlow.async_step_user."""

    @staticmethod
    def _make_flow(mock_hass):
        """Create a ConfigFlow with hass and a mutable context."""
        flow = ConfigFlow()
        flow.hass = mock_hass
        flow.context = {}
        return flow

    async def test_show_form(self, mock_hass):
        """Verify form is shown when no user input."""
        flow = self._make_flow(mock_hass)
        result = await flow.async_step_user(user_input=None)
        assert result["type"] == "form"
        assert result["step_id"] == "user"
        assert result["data_schema"] == STEP_USER_DATA_SCHEMA
        assert result["errors"] == {}
        assert result["description_placeholders"] == {}

    async def test_successful_login(self, mock_hass):
        """An unchallenged login creates the entry from one submit and keeps the session."""
        flow = self._make_flow(mock_hass)
        client = _client()

        with (
            patch("custom_components.acwd.config_flow.ACWDClient", return_value=client) as client_cls,
            patch.object(flow, "async_set_unique_id", new_callable=AsyncMock) as mock_set_unique_id,
            patch.object(flow, "_abort_if_unique_id_configured"),
        ):
            result = await flow.async_step_user(user_input=USER_INPUT)

        client_cls.assert_called_once_with(USER_INPUT["username"], USER_INPUT["password"])
        mock_set_unique_id.assert_called_once_with("12345")
        assert result["type"] == "create_entry"
        assert result["title"] == "ACWD - Test User"
        assert result["data"] == {**USER_INPUT, "session_cookies": COOKIES}
        client.logout.assert_not_called()

    async def test_default_title_when_name_missing(self, mock_hass):
        """The title falls back to 'Water Usage' when Name is absent."""
        flow = self._make_flow(mock_hass)
        client = _client(user_info={"AccountNumber": "12345"})

        with (
            patch("custom_components.acwd.config_flow.ACWDClient", return_value=client),
            patch.object(flow, "async_set_unique_id", new_callable=AsyncMock),
            patch.object(flow, "_abort_if_unique_id_configured"),
        ):
            result = await flow.async_step_user(user_input=USER_INPUT)

        assert result["title"] == "ACWD - Water Usage"

    @pytest.mark.parametrize(
        ("client_kwargs", "error"),
        [
            ({"user_info": {"Name": "Test User"}}, "cannot_connect"),
            ({"login": MagicMock(return_value=False)}, "invalid_auth"),
            ({"login": MagicMock(side_effect=RuntimeError("boom"))}, "unknown"),
            ({"login": MagicMock(side_effect=requests.Timeout("timed out"))}, "cannot_connect"),
            ({"login": MagicMock(side_effect=requests.ConnectionError("refused"))}, "cannot_connect"),
        ],
    )
    async def test_login_failures_show_user_form(self, mock_hass, client_kwargs, error):
        """Each login failure re-shows the user form with its error."""
        flow = self._make_flow(mock_hass)

        with patch("custom_components.acwd.config_flow.ACWDClient", return_value=_client(**client_kwargs)):
            result = await flow.async_step_user(user_input=USER_INPUT)

        assert result["type"] == "form"
        assert result["step_id"] == "user"
        assert result["errors"] == {"base": error}

    async def test_challenged_login_shows_channel_step(self, mock_hass):
        """A challenged validateLogin reaches the channel step via the real client."""
        flow = self._make_flow(mock_hass)
        challenge = {"Table": [{"MaskedPhone": "XXXXXX9876", "MaskedEmail": "t*****9@example.com"}]}
        session = MagicMock()
        session.get.return_value = _login_page_response()
        session.post.side_effect = [_update_state_response(), _validate_login_response(challenge)]

        with patch("custom_components.acwd.acwd_api.requests.Session", return_value=session):
            result = await flow.async_step_user(user_input=USER_INPUT)

        assert result["type"] == "form"
        assert result["step_id"] == "channel"


def test_mfa_required_string_in_both_translation_files():
    """Both translation files carry the same non-empty mfa_required error."""
    base = Path(__file__).parent.parent / "custom_components" / "acwd"
    names = ("strings.json", "translations/en.json")
    texts = [json.loads((base / n).read_text())["config"]["error"]["mfa_required"] for n in names]
    assert isinstance(texts[0], str)
    assert texts[0]
    assert texts[0] == texts[1]
