"""Setup flow tests through the real flow manager, covering the verification code steps."""

import json
import logging
import re
from pathlib import Path
from unittest.mock import MagicMock, PropertyMock, patch

import pytest
import requests
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.acwd.acwd_api import AccountMigrationRequired, ACWDClient, InvalidCredentials, MfaRequired, SessionExpired
from custom_components.acwd.const import DOMAIN, MFA_CHANNEL_EMAIL, MFA_CHANNEL_SMS
from tests.test_acwd_api import _validate_login_response
from tests.test_acwd_api_mfa import CHALLENGE, EMAIL, PHONE, _code_login_get, _code_login_post

USER_INPUT = {"username": "testuser", "password": "testpass"}  # NOSONAR
COOKIES = {"ASP.NET_SessionId": "abc"}
CLIENT_PATH = "custom_components.acwd.config_flow.ACWDClient"


@pytest.fixture(autouse=True)
def _flow_env(enable_custom_integrations, hass):
    """Make the recorder dependency resolvable so the flow manager can start."""
    hass.config.components.add("recorder")


@pytest.fixture(autouse=True)
async def mock_setup_entry(hass):
    """Stop created entries from setting the integration up."""
    with patch("custom_components.acwd.async_setup_entry", return_value=True) as mock:
        yield mock
        # Drain reloads a reauth scheduled, so they never run unpatched during hass teardown.
        await hass.async_block_till_done()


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


async def _start_reauth(hass, entry):
    """Start reauth for the entry and return its single pending flow."""
    entry.async_start_reauth(hass)
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress()
    assert len(flows) == 1
    return flows[0]


def _suggested(result, field):
    """The suggested value a form carries for one field."""
    key = next(k for k in result["data_schema"].schema if k == field)
    return (key.description or {}).get("suggested_value")


async def _to_code_step(hass, channel="email"):
    result = await _submit(hass, await _start(hass), USER_INPUT)
    result = await _submit(hass, result, {"channel": channel})
    assert result["step_id"] == "code"
    return result


def _unchallenged_client(**overrides):
    """A MagicMock client that logs in without a challenge."""
    return _fake_client(login=MagicMock(return_value=True), **overrides)


async def test_setup_unchallenged_creates_entry_from_one_submit(hass, mock_setup_entry, freezer):
    """An unchallenged login creates the entry from the user step and keeps the session."""
    client = _unchallenged_client()

    with patch(CLIENT_PATH, return_value=client) as client_cls:
        result = await _submit(hass, await _start(hass), USER_INPUT)
        await hass.async_block_till_done()

    client_cls.assert_called_once_with(USER_INPUT["username"], USER_INPUT["password"])
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "ACWD - Test User"
    assert result["data"] == {**USER_INPUT, "session_cookies": COOKIES, "session_started": dt_util.utcnow().timestamp()}
    assert result["result"].unique_id == "12345"
    client.logout.assert_not_called()
    client.send_code.assert_not_called()


async def test_setup_unchallenged_title_falls_back_when_name_missing(hass):
    """The title falls back to 'Water Usage' when the account has no name."""
    with patch(CLIENT_PATH, return_value=_unchallenged_client(user_info={"AccountNumber": "12345"})):
        result = await _submit(hass, await _start(hass), USER_INPUT)

    assert result["title"] == "ACWD - Water Usage"


async def test_setup_unchallenged_already_configured_aborts(hass):
    """A second unchallenged setup of the same account aborts."""
    MockConfigEntry(domain=DOMAIN, unique_id="12345", data=USER_INPUT).add_to_hass(hass)

    with patch(CLIENT_PATH, return_value=_unchallenged_client()):
        result = await _submit(hass, await _start(hass), USER_INPUT)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_setup_challenged_end_to_end(hass, mock_setup_entry, freezer):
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
    assert result["data"] == {**USER_INPUT, "session_cookies": COOKIES, "session_started": dt_util.utcnow().timestamp()}
    send = next(c for c in post.call_args_list if c.args[0].endswith("CreateTwoFactorAuthenticationToken"))
    assert send.kwargs["json"]["authenticationType"] == MFA_CHANNEL_EMAIL
    await hass.async_block_till_done()
    mock_setup_entry.assert_called_once()


@pytest.mark.parametrize(
    ("option", "channel", "masked"),
    [("sms", MFA_CHANNEL_SMS, PHONE), ("email", MFA_CHANNEL_EMAIL, EMAIL)],
)
async def test_setup_channel_choice_sends_on_that_channel(hass, option, channel, masked):
    """The chosen channel number reaches the portal and its masked value is shown."""
    client = _fake_client()
    with patch(CLIENT_PATH, return_value=client):
        result = await _to_code_step(hass, option)
        assert result["description_placeholders"] == {"destination": masked}
        result = await _submit(hass, result, {"code": "123456"})

    client.send_code.assert_called_once_with(channel)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["session_cookies"] == COOKIES
    client.logout.assert_not_called()


@pytest.mark.parametrize(
    ("phone", "email", "channel", "masked"),
    [(PHONE, None, MFA_CHANNEL_SMS, PHONE), (None, EMAIL, MFA_CHANNEL_EMAIL, EMAIL)],
)
async def test_setup_single_channel_skips_channel_step(hass, phone, email, channel, masked):
    """With one offered channel the code is sent straight away."""
    client = _fake_client(login=MagicMock(side_effect=MfaRequired(phone, email)))
    with patch(CLIENT_PATH, return_value=client):
        result = await _submit(hass, await _start(hass), USER_INPUT)

    assert result["step_id"] == "code"
    assert result["description_placeholders"] == {"destination": masked}
    client.send_code.assert_called_once_with(channel)


async def test_setup_no_channel_aborts(hass):
    """A challenge with no phone and no email aborts."""
    client = _fake_client(login=MagicMock(side_effect=MfaRequired(None, None)))
    with patch(CLIENT_PATH, return_value=client):
        result = await _submit(hass, await _start(hass), USER_INPUT)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_code_channel"
    client.send_code.assert_not_called()


async def test_setup_wrong_code_retries_on_same_client(hass):
    """A wrong code re-shows the code step and the retry reuses the same client."""
    client = _fake_client(verify_code=MagicMock(side_effect=[False, True]))
    with patch(CLIENT_PATH, return_value=client) as client_cls:
        result = await _to_code_step(hass)
        result = await _submit(hass, result, {"code": "654321"})
        assert result["step_id"] == "code"
        assert result["errors"] == {"base": "invalid_code"}
        result = await _submit(hass, result, {"code": "123456"})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    client_cls.assert_called_once()
    client.login.assert_called_once()
    assert client.verify_code.call_count == 2


async def test_setup_empty_code_is_rejected_without_portal_call(hass):
    """A blank code never reaches the portal."""
    client = _fake_client()
    with patch(CLIENT_PATH, return_value=client):
        result = await _to_code_step(hass)
        result = await _submit(hass, result, {"code": "   "})

    assert result["step_id"] == "code"
    assert result["errors"] == {"base": "invalid_code"}
    client.verify_code.assert_not_called()


@pytest.mark.parametrize(
    ("raiser", "exc"),
    [
        ("send_code", SessionExpired()),
        ("verify_code", SessionExpired()),
        ("verify_code", MfaRequired(PHONE, None)),
    ],
)
async def test_setup_expired_restarts_with_new_client(hass, raiser, exc):
    """An expired or re-challenged verification returns to the user step and the next submit uses a new client."""
    first = _fake_client(login=MagicMock(side_effect=MfaRequired(PHONE, None)))
    getattr(first, raiser).side_effect = exc
    second = _fake_client()
    with patch(CLIENT_PATH, side_effect=[first, second]) as client_cls:
        result = await _submit(hass, await _start(hass), USER_INPUT)
        if raiser == "verify_code":
            result = await _submit(hass, result, {"code": "123456"})
        assert result["step_id"] == "user"
        assert result["errors"] == {"base": "code_expired"}
        assert _suggested(result, "username") == "testuser"
        assert _suggested(result, "password") is None
        await _submit(hass, result, USER_INPUT)

    assert client_cls.call_count == 2
    second.login.assert_called_once()


@pytest.mark.parametrize(
    ("send_kwargs", "error"),
    [
        ({"return_value": False}, "code_not_sent"),
        ({"side_effect": requests.ConnectionError("refused")}, "cannot_connect"),
        ({"side_effect": RuntimeError("boom")}, "unknown"),
    ],
)
async def test_setup_send_failure_restarts(hass, send_kwargs, error):
    """A failed send returns to the user step with its error."""
    client = _fake_client(login=MagicMock(side_effect=MfaRequired(PHONE, None)), send_code=MagicMock(**send_kwargs))
    with patch(CLIENT_PATH, return_value=client):
        result = await _submit(hass, await _start(hass), USER_INPUT)

    assert result["step_id"] == "user"
    assert result["errors"] == {"base": error}
    assert _suggested(result, "username") == "testuser"


@pytest.mark.parametrize(
    ("exc", "error"),
    [
        (requests.Timeout("timed out"), "cannot_connect"),
        (requests.exceptions.ChunkedEncodingError("cut off"), "cannot_connect"),
        (RuntimeError("boom"), "unknown"),
    ],
)
async def test_setup_verify_error_stays_on_code_step(hass, exc, error):
    """A transport or unexpected error on verify keeps the code step."""
    client = _fake_client(verify_code=MagicMock(side_effect=exc))
    with patch(CLIENT_PATH, return_value=client):
        result = await _to_code_step(hass)
        result = await _submit(hass, result, {"code": "123456"})

    assert result["step_id"] == "code"
    assert result["errors"] == {"base": error}


async def test_setup_already_configured_aborts_after_verify(hass):
    """A verified account that already has an entry aborts."""
    MockConfigEntry(domain=DOMAIN, unique_id="12345").add_to_hass(hass)
    with patch(CLIENT_PATH, return_value=_fake_client()):
        result = await _to_code_step(hass)
        result = await _submit(hass, result, {"code": "123456"})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_setup_masked_contact_and_code_never_logged(hass, caplog):
    """Neither the masked contacts nor the codes appear in any log record."""
    caplog.set_level(logging.DEBUG)
    client = _fake_client(verify_code=MagicMock(side_effect=[False, True]))
    with patch(CLIENT_PATH, return_value=client):
        result = await _to_code_step(hass)
        result = await _submit(hass, result, {"code": "654321"})
        result = await _submit(hass, result, {"code": "123456"})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    for needle in (PHONE, EMAIL, "654321", "123456"):
        assert needle not in caplog.text
        assert all(needle not in r.getMessage() for r in caplog.records)


async def test_setup_form_placeholders_match_strings(hass):
    """Each form supplies exactly the placeholders its description text uses."""
    steps = json.loads((Path(__file__).parent.parent / "custom_components" / "acwd" / "strings.json").read_text())["config"][
        "step"
    ]
    with patch(CLIENT_PATH, return_value=_fake_client()):
        channel = await _submit(hass, await _start(hass), USER_INPUT)
        code = await _submit(hass, channel, {"channel": "sms"})

    for result in (channel, code):
        used = set(re.findall(r"{(\w+)}", steps[result["step_id"]]["description"]))
        assert set(result["description_placeholders"]) == used


async def test_reauth_challenged_end_to_end(hass, mock_setup_entry, freezer):
    """Reauth walks confirm, channel and code, then saves new cookies on the same entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="12345",
        title="ACWD - Test User",
        data={**USER_INPUT, "session_cookies": {"ASP.NET_SessionId": "old"}},
    )
    entry.add_to_hass(hass)
    new_cookies = {"ASP.NET_SessionId": "new"}
    with (
        patch("requests.Session.get", side_effect=_code_login_get),
        patch("requests.Session.post", side_effect=_code_login_post) as post,
        patch.object(ACWDClient, "session_cookies", new_callable=PropertyMock, return_value=new_cookies),
    ):
        flow = await _start_reauth(hass, entry)
        assert flow["context"]["source"] == "reauth"
        assert flow["step_id"] == "reauth_confirm"

        result = await _submit(hass, flow, {})
        assert result["step_id"] == "channel"

        result = await _submit(hass, result, {"channel": "sms"})
        assert result["step_id"] == "code"
        assert result["description_placeholders"]["destination"] == PHONE

        result = await _submit(hass, result, {"code": "123456"})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data == {**USER_INPUT, "session_cookies": new_cookies, "session_started": dt_util.utcnow().timestamp()}
    assert entry.unique_id == "12345"
    send = next(c for c in post.call_args_list if c.args[0].endswith("CreateTwoFactorAuthenticationToken"))
    assert send.kwargs["json"]["authenticationType"] == MFA_CHANNEL_SMS
    await hass.async_block_till_done()
    mock_setup_entry.assert_called_once()


def _reauth_entry(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="12345",
        title="ACWD - Test User",
        data={**USER_INPUT, "session_cookies": {"ASP.NET_SessionId": "old"}},
    )
    entry.add_to_hass(hass)
    return entry


async def test_reauth_rejected_password_asks_for_new_password(hass, mock_setup_entry):
    """A rejected stored password is replaced on its own step and kept once the code is verified."""
    entry = _reauth_entry(hass)
    clients = [
        _fake_client(login=MagicMock(side_effect=InvalidCredentials())),
        _fake_client(login=MagicMock(side_effect=InvalidCredentials())),
        _fake_client(login=MagicMock(side_effect=MfaRequired(PHONE, None))),
    ]
    with patch(CLIENT_PATH, side_effect=clients) as client_cls:
        result = await _submit(hass, await _start_reauth(hass, entry), {})
        assert result["step_id"] == "reauth_password"
        assert result["errors"] == {"base": "password_rejected"}

        result = await _submit(hass, result, {"password": "wrong"})
        assert result["step_id"] == "reauth_password"
        assert result["errors"] == {"base": "password_rejected"}

        result = await _submit(hass, result, {"password": "newpass"})
        assert result["step_id"] == "code"
        result = await _submit(hass, result, {"code": "123456"})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["password"] == "newpass"  # NOSONAR
    assert entry.data["username"] == "testuser"
    assert client_cls.call_args_list[2].args == ("testuser", "newpass")


@pytest.mark.parametrize("on_password_step", [False, True])
async def test_reauth_portal_fault_is_not_a_rejected_password(hass, mock_setup_entry, on_password_step):
    """A failed login that is not a rejection shows cannot_connect instead of asking for the password."""
    entry = _reauth_entry(hass)
    clients = [_fake_client(login=MagicMock(return_value=False))]
    if on_password_step:
        clients.insert(0, _fake_client(login=MagicMock(side_effect=InvalidCredentials())))
    with patch(CLIENT_PATH, side_effect=clients):
        result = await _submit(hass, await _start_reauth(hass, entry), {})
        if on_password_step:
            result = await _submit(hass, result, {"password": "newpass"})

    assert result["step_id"] == "reauth_confirm"
    assert result["errors"] == {"base": "cannot_connect"}
    assert entry.data["password"] == USER_INPUT["password"]


async def test_reauth_rejected_password_end_to_end(hass, mock_setup_entry):
    """A real STATUS 0 rejection lands on the password step; the new password then reaches the channel step."""
    entry = _reauth_entry(hass)
    rejections = iter([[{"STATUS": "0", "Message": "bad"}]])
    passwords = []

    def post(url, **kwargs):
        if url.endswith("validateLogin"):
            passwords.append(kwargs["json"]["password"])
            return _validate_login_response(next(rejections, CHALLENGE))
        return _code_login_post(url, **kwargs)

    with patch("requests.Session.get", side_effect=_code_login_get), patch("requests.Session.post", side_effect=post):
        result = await _submit(hass, await _start_reauth(hass, entry), {})
        assert result["step_id"] == "reauth_password"

        result = await _submit(hass, result, {"password": "newpass"})
        assert result["step_id"] == "channel"

    assert passwords == [USER_INPUT["password"], "newpass"]


@pytest.mark.parametrize("on_verify", [False, True])
async def test_reauth_migration_restarts_without_saving(hass, mock_setup_entry, on_verify):
    """A migration answer at login or code verification restarts reauth with its own error and keeps the entry."""
    entry = _reauth_entry(hass)
    original = dict(entry.data)
    if on_verify:
        client = _fake_client(
            login=MagicMock(side_effect=MfaRequired(PHONE, None)), verify_code=MagicMock(side_effect=AccountMigrationRequired())
        )
    else:
        client = _fake_client(login=MagicMock(side_effect=AccountMigrationRequired()))
    with patch(CLIENT_PATH, return_value=client):
        result = await _submit(hass, await _start_reauth(hass, entry), {})
        if on_verify:
            result = await _submit(hass, result, {"code": "123456"})

    assert result["step_id"] == "reauth_confirm"
    assert result["errors"] == {"base": "account_migration"}
    assert entry.data == original


async def test_reauth_password_kept_until_verified(hass, mock_setup_entry):
    """A new password is not saved when the code step expires."""
    entry = _reauth_entry(hass)
    original = dict(entry.data)
    clients = [
        _fake_client(login=MagicMock(side_effect=InvalidCredentials())),
        _fake_client(login=MagicMock(side_effect=MfaRequired(PHONE, None)), verify_code=MagicMock(side_effect=SessionExpired())),
    ]
    with patch(CLIENT_PATH, side_effect=clients):
        result = await _submit(hass, await _start_reauth(hass, entry), {})
        result = await _submit(hass, result, {"password": "newpass"})
        result = await _submit(hass, result, {"code": "123456"})

    assert result["step_id"] == "reauth_confirm"
    assert result["errors"] == {"base": "code_expired"}
    assert entry.data == original
    await hass.async_block_till_done()
    mock_setup_entry.assert_not_called()


async def test_reauth_unchallenged_saves_cookies_and_reloads(hass, mock_setup_entry):
    """With no challenge reauth saves the new session straight away."""
    entry = _reauth_entry(hass)
    client = _fake_client(login=MagicMock(return_value=True))
    with patch(CLIENT_PATH, return_value=client):
        result = await _submit(hass, await _start_reauth(hass, entry), {})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["session_cookies"] == COOKIES
    client.send_code.assert_not_called()
    await hass.async_block_till_done()
    mock_setup_entry.assert_called_once()


async def test_reauth_different_account_aborts(hass, mock_setup_entry):
    """A login for another account leaves the entry untouched."""
    entry = _reauth_entry(hass)
    original = dict(entry.data)
    client = _fake_client(user_info={"AccountNumber": "99999", "Name": "Other"})
    with patch(CLIENT_PATH, return_value=client):
        result = await _submit(hass, await _start_reauth(hass, entry), {})
        result = await _submit(hass, result, {"channel": "sms"})
        result = await _submit(hass, result, {"code": "123456"})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unique_id_mismatch"
    assert entry.data == original
    assert entry.unique_id == "12345"
    await hass.async_block_till_done()
    mock_setup_entry.assert_not_called()


async def test_reauth_expired_returns_to_confirm(hass):
    """An expired challenge goes back to the confirm step and the next submit uses a new client."""
    entry = _reauth_entry(hass)
    first = _fake_client(login=MagicMock(side_effect=MfaRequired(PHONE, None)), send_code=MagicMock(side_effect=SessionExpired()))
    second = _fake_client()
    with patch(CLIENT_PATH, side_effect=[first, second]) as client_cls:
        result = await _submit(hass, await _start_reauth(hass, entry), {})
        assert result["step_id"] == "reauth_confirm"
        assert result["errors"] == {"base": "code_expired"}
        await _submit(hass, result, {})

    assert client_cls.call_count == 2
    second.login.assert_called_once()


async def test_reauth_connection_error_stays_on_confirm(hass):
    """A network failure keeps the user on the confirm step."""
    entry = _reauth_entry(hass)
    client = _fake_client(login=MagicMock(side_effect=requests.ConnectionError("refused")))
    with patch(CLIENT_PATH, return_value=client):
        result = await _submit(hass, await _start_reauth(hass, entry), {})

    assert result["step_id"] == "reauth_confirm"
    assert result["errors"] == {"base": "cannot_connect"}


async def test_reauth_form_placeholders_match_strings(hass):
    """Reauth forms supply the placeholders their description text uses."""
    steps = json.loads((Path(__file__).parent.parent / "custom_components" / "acwd" / "strings.json").read_text())["config"][
        "step"
    ]
    entry = _reauth_entry(hass)
    with patch(CLIENT_PATH, return_value=_fake_client(login=MagicMock(side_effect=InvalidCredentials()))):
        flow = await _start_reauth(hass, entry)
        confirm = await hass.config_entries.flow.async_configure(flow["flow_id"])
        password = await _submit(hass, confirm, {})

    for result in (confirm, password):
        used = set(re.findall(r"{(\w+)}", steps[result["step_id"]]["description"]))
        assert set(result["description_placeholders"]) == used


async def test_setup_saves_chosen_channel(hass):
    """The channel picked at setup is stored as the entry's option."""
    with patch(CLIENT_PATH, return_value=_fake_client()):
        result = await _submit(hass, await _to_code_step(hass, "sms"), {"code": "123456"})

    assert result["result"].options == {"channel": "sms"}


async def test_setup_unchallenged_stores_no_channel(hass):
    """No challenge means no channel option."""
    with patch(CLIENT_PATH, return_value=_unchallenged_client()):
        result = await _submit(hass, await _start(hass), USER_INPUT)

    assert result["result"].options == {}


async def test_reauth_reuses_remembered_channel(hass):
    """A remembered channel skips the channel step and keeps other options."""
    entry = _reauth_entry(hass)
    hass.config_entries.async_update_entry(entry, options={"rate_per_unit": 7.0, "channel": "email"})
    client = _fake_client()
    with patch(CLIENT_PATH, return_value=client):
        result = await _submit(hass, await _start_reauth(hass, entry), {})
        assert result["step_id"] == "code"
        assert result["description_placeholders"]["destination"] == EMAIL
        result = await _submit(hass, result, {"code": "123456"})

    client.send_code.assert_called_once_with(MFA_CHANNEL_EMAIL)
    assert result["reason"] == "reauth_successful"
    assert entry.options == {"rate_per_unit": 7.0, "channel": "email"}


async def test_reauth_single_offered_channel_keeps_remembered(hass):
    """A channel sent to because it was the only one offered does not replace the remembered choice."""
    entry = _reauth_entry(hass)
    hass.config_entries.async_update_entry(entry, options={"channel": "email"})
    client = _fake_client(login=MagicMock(side_effect=MfaRequired(PHONE, None)))
    with patch(CLIENT_PATH, return_value=client):
        result = await _submit(hass, await _start_reauth(hass, entry), {})
        result = await _submit(hass, result, {"code": "123456"})

    client.send_code.assert_called_once_with(MFA_CHANNEL_SMS)
    assert entry.options == {"channel": "email"}


async def test_reauth_retry_asks_after_remembered_channel_fails(hass):
    """When sending on the remembered channel fails, the retry offers the channel choice."""
    entry = _reauth_entry(hass)
    hass.config_entries.async_update_entry(entry, options={"channel": "sms"})
    first = _fake_client(send_code=MagicMock(return_value=False))
    with patch(CLIENT_PATH, side_effect=[first, _fake_client()]):
        result = await _submit(hass, await _start_reauth(hass, entry), {})
        assert result["step_id"] == "reauth_confirm"
        assert result["errors"] == {"base": "code_not_sent"}
        result = await _submit(hass, result, {})
        assert result["step_id"] == "channel"
        result = await _submit(hass, result, {"channel": "email"})
        await _submit(hass, result, {"code": "123456"})

    first.send_code.assert_called_once_with(MFA_CHANNEL_SMS)
    assert entry.options == {"channel": "email"}


async def test_reauth_unchallenged_keeps_options(hass):
    """An unchallenged reauth leaves stored options as they were."""
    entry = _reauth_entry(hass)
    hass.config_entries.async_update_entry(entry, options={"rate_per_unit": 7.0, "channel": "email"})
    with patch(CLIENT_PATH, return_value=_unchallenged_client()):
        await _submit(hass, await _start_reauth(hass, entry), {})

    assert entry.options == {"rate_per_unit": 7.0, "channel": "email"}


async def test_setup_single_offered_channel_is_not_stored(hass):
    """A channel nobody picked is not stored as the preference."""
    client = _fake_client(login=MagicMock(side_effect=MfaRequired(PHONE, None)))
    with patch(CLIENT_PATH, return_value=client):
        result = await _submit(hass, await _start(hass), USER_INPUT)
        result = await _submit(hass, result, {"code": "123456"})

    assert result["result"].options == {}


async def test_reauth_remembers_new_choice(hass):
    """Without a remembered channel reauth asks, then stores the answer."""
    entry = _reauth_entry(hass)
    with patch(CLIENT_PATH, return_value=_fake_client()):
        result = await _submit(hass, await _start_reauth(hass, entry), {})
        assert result["step_id"] == "channel"
        result = await _submit(hass, result, {"channel": "sms"})
        await _submit(hass, result, {"code": "123456"})

    assert entry.options == {"channel": "sms"}
