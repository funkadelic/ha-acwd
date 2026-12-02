"""Setup flow tests through the real flow manager, covering the verification code steps."""

from unittest.mock import MagicMock, PropertyMock, patch

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType

from custom_components.acwd.acwd_api import ACWDClient, MfaRequired
from custom_components.acwd.const import DOMAIN, MFA_CHANNEL_EMAIL
from tests.test_acwd_api_mfa import EMAIL, PHONE, _code_login_get, _code_login_post

USER_INPUT = {"username": "testuser", "password": "testpass"}  # NOSONAR
COOKIES = {"ASP.NET_SessionId": "abc"}
CLIENT_PATH = "custom_components.acwd.config_flow.ACWDClient"


@pytest.fixture(autouse=True)
def _flow_env(enable_custom_integrations, hass):
    """Make the recorder dependency resolvable so the flow manager can start."""
    hass.config.components.add("recorder")


@pytest.fixture(autouse=True)
def mock_setup_entry():
    """Stop created entries from setting the integration up."""
    with patch("custom_components.acwd.async_setup_entry", return_value=True) as mock:
        yield mock


def _fake_client(**overrides):
    """A MagicMock client that is challenged on both channels and accepts any code."""
    client = MagicMock()
    client.login.side_effect = MfaRequired(PHONE, EMAIL)
    client.send_code.return_value = True
    client.verify_code.return_value = True
    client.user_info = {"AccountNumber": "12345", "Name": "Test User"}
    client.session_cookies = COOKIES
    for name, value in overrides.items():
        setattr(client, name, value)
    return client


async def _start(hass):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})


async def _submit(hass, result, data):
    return await hass.config_entries.flow.async_configure(result["flow_id"], data)


async def _to_code_step(hass, channel="email"):
    result = await _submit(hass, await _start(hass), USER_INPUT)
    result = await _submit(hass, result, {"channel": channel})
    assert result["step_id"] == "code"
    return result


async def test_setup_challenged_end_to_end(hass, mock_setup_entry):
    """The real client goes user, channel, code and ends with an entry holding its cookies."""
    with (
        patch("requests.Session.get", side_effect=_code_login_get),
        patch("requests.Session.post", side_effect=_code_login_post) as post,
        patch.object(ACWDClient, "session_cookies", new_callable=PropertyMock, return_value=COOKIES),
    ):
        result = await _start(hass)
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "user"

        result = await _submit(hass, result, USER_INPUT)
        assert result["step_id"] == "channel"
        assert result["description_placeholders"] == {"masked_phone": PHONE, "masked_email": EMAIL}

        result = await _submit(hass, result, {"channel": "email"})
        assert result["step_id"] == "code"
        assert result["description_placeholders"] == {"destination": EMAIL}

        result = await _submit(hass, result, {"code": "123456"})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "ACWD - Water Usage"
    assert result["result"].unique_id == "12345"
    assert result["data"] == {**USER_INPUT, "session_cookies": COOKIES}
    send = next(c for c in post.call_args_list if c.args[0].endswith("CreateTwoFactorAuthenticationToken"))
    assert send.kwargs["json"]["authenticationType"] == MFA_CHANNEL_EMAIL
    await hass.async_block_till_done()
    mock_setup_entry.assert_called_once()
