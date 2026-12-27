"""Tests for recognising the one-time-code challenge in validateLogin responses."""

import json
import logging
from http.client import HTTPMessage
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests
from requests.cookies import extract_cookies_to_jar

from custom_components.acwd.acwd_api import PROBE_RETRY_DELAY, InvalidCredentials, MfaRequired, SessionExpired
from custom_components.acwd.const import MFA_CHANNEL_EMAIL, MFA_CHANNEL_SMS
from tests.helpers import make_client as _make_client
from tests.helpers import make_logged_in_client as _make_logged_in_client
from tests.test_acwd_api import (
    _bind_meter_response,
    _load_water_usage_response,
    _login_page_response,
    _update_state_response,
    _usage_page_response,
    _validate_login_response,
)

PHONE = "XXXXXX9876"
EMAIL = "t*****9@example.com"


@pytest.fixture(autouse=True)
def probe_sleep():
    """Skip the wait between session probes."""
    with patch("custom_components.acwd.acwd_api.time") as mock_time:
        yield mock_time.sleep


def _resp(inner):
    resp = MagicMock()
    resp.json.return_value = {"d": json.dumps(inner)}
    return resp


class TestChallengeDetection:
    def test_challenge_with_both_masked_values_raises(self):
        client = _make_client()
        resp = _resp({"Table": [{"MaskedPhone": PHONE, "MaskedEmail": EMAIL}]})
        with pytest.raises(MfaRequired) as exc:
            client._parse_validate_response(resp)
        assert exc.value.masked_phone == PHONE
        assert exc.value.masked_email == EMAIL

    def test_challenge_phone_only(self):
        client = _make_client()
        resp = _resp({"Table": [{"MaskedPhone": PHONE}]})
        with pytest.raises(MfaRequired) as exc:
            client._parse_validate_response(resp)
        assert exc.value.masked_phone == PHONE
        assert exc.value.masked_email is None

    def test_challenge_email_only(self):
        client = _make_client()
        resp = _resp({"Table": [{"MaskedEmail": EMAIL}]})
        with pytest.raises(MfaRequired) as exc:
            client._parse_validate_response(resp)
        assert exc.value.masked_phone is None
        assert exc.value.masked_email == EMAIL

    @pytest.mark.parametrize(
        "inner",
        [
            {"Table": "nope"},
            {"Table": []},
            {"Table": ["row"]},
            {"Table": [{"Other": "x"}]},
        ],
        ids=["not_list", "empty", "row_not_dict", "no_masked_keys"],
    )
    def test_non_challenge_table_is_not_mfa(self, inner):
        assert _make_client()._parse_validate_response(_resp(inner)) is False

    def test_login_raises_mfa_required_and_stays_logged_out(self):
        client = _make_client()
        challenge = {"Table": [{"MaskedPhone": PHONE, "MaskedEmail": EMAIL}]}
        with (
            patch.object(client.session, "get", return_value=_login_page_response()),
            patch.object(
                client.session,
                "post",
                side_effect=[_update_state_response(), _validate_login_response(challenge)],
            ),
            pytest.raises(MfaRequired),
        ):
            client.login()
        assert client.logged_in is False
        assert client.user_info == {}

    @pytest.mark.parametrize(
        ("validate", "raises"),
        [({"Table": [{"MaskedPhone": PHONE}]}, MfaRequired), ([{"STATUS": "0", "Message": "bad"}], InvalidCredentials)],
        ids=["challenged", "rejected"],
    )
    def test_relogin_resets_stale_state(self, validate, raises):
        client = _make_logged_in_client()
        client.user_info = {"AccountNumber": "12345"}
        client._mfa_channel = MFA_CHANNEL_SMS
        with (
            patch.object(client.session, "get", return_value=_login_page_response()),
            patch.object(client.session, "post", side_effect=[_update_state_response(), _validate_login_response(validate)]),
            pytest.raises(raises),
        ):
            client.login()
        assert client.logged_in is False
        assert client.user_info == {}
        assert client._mfa_channel is None

    def test_mfa_required_message_carries_no_contact_data(self):
        err = MfaRequired(PHONE, EMAIL)
        assert str(err) == "verification code required"
        assert PHONE not in repr(err)
        assert EMAIL not in repr(err)


BILLING = {"objUsageGenerationResultSetTwo": [{"UsageValue": "1"}]}


def _answer_by_url(sent):
    """Return a session.send stand-in that records requests and answers by URL."""

    def _send(prepared, **kwargs):
        sent.append((prepared, kwargs))
        if "BindMultiMeter" in prepared.url:
            return _bind_meter_response([{"MeterNumber": "230057301", "IsAMI": True, "MeterType": "W"}])
        if "LoadWaterUsage" in prepared.url:
            return _load_water_usage_response(BILLING)
        return _usage_page_response()

    return _send


class TestSessionResume:
    def test_session_resume_end_to_end(self):
        a = _make_logged_in_client()
        a.session.cookies.set("ASP.NET_SessionId", "abc", domain="portal.acwd.org", path="/")
        a.session.cookies.set("Tracking", "zzz", domain="portal.acwd.org", path="/")
        assert a.session_cookies == {"ASP.NET_SessionId": "abc"}

        b = _make_client()
        b.restore_session(a.session_cookies)
        assert b.logged_in is True

        sent = []
        with (
            patch.object(b.session, "send", side_effect=_answer_by_url(sent)),
            patch.object(b, "login") as login,
        ):
            assert b.session_valid() is True
            probe, probe_kwargs = sent[0]
            assert probe.headers["Cookie"] == "ASP.NET_SessionId=abc"
            assert probe_kwargs["allow_redirects"] is False
            assert b.get_usage_data("B") == BILLING

        login.assert_not_called()


def _status_response(status, raise_error=None, location=None):
    resp = MagicMock()
    resp.status_code = status
    resp.headers = {"Location": location} if location else {}
    if raise_error:
        resp.raise_for_status.side_effect = raise_error
    return resp


class TestSessionProbeAndCookies:
    def test_session_valid_redirect_is_expired(self):
        client = _make_client()
        client.restore_session({"ASP.NET_SessionId": "abc"})
        with patch.object(client.session, "send", return_value=_status_response(302)) as send:
            assert client.session_valid() is False
        assert send.call_args.kwargs["allow_redirects"] is False
        assert send.call_count == 2

    def test_session_valid_retries_a_refusal_with_the_original_cookies(self, caplog, probe_sleep):
        client = _make_client()
        client.restore_session({"ASP.NET_SessionId": "abc", "ApplicationGatewayAffinity": "gw1"})
        sent = []

        def _send(prepared, **_kwargs):
            sent.append(prepared.headers["Cookie"])
            if len(sent) == 1:
                probe_sleep.assert_not_called()
                client.session.cookies.set("ApplicationGatewayAffinity", "gw2", domain="portal.acwd.org", path="/")
                return _status_response(302, location="/portal/default.aspx?token=sekrit")
            probe_sleep.assert_called_once_with(PROBE_RETRY_DELAY)
            return _usage_page_response()

        with caplog.at_level(logging.INFO), patch.object(client.session, "send", side_effect=_send):
            assert client.session_valid() is True
        assert sent[0] == sent[1]
        assert client.session_cookies == {"ASP.NET_SessionId": "abc", "ApplicationGatewayAffinity": "gw1"}
        assert "redirected to /portal/default.aspx (status 302)" in caplog.text
        assert "cookies changed: ApplicationGatewayAffinity)" in caplog.text
        assert not any(secret in caplog.text for secret in ("sekrit", "gw1", "gw2", "abc"))

    def test_session_valid_login_page_at_200_is_expired(self):
        client = _make_client()
        resp = _status_response(200)
        resp.text = '<html><form id="form2"><input name="txtpwd" type="password" id="txtpwd"/></form></html>'
        with patch.object(client.session, "send", return_value=resp):
            assert client.session_valid() is False

    def test_session_valid_server_error_raises(self):
        client = _make_client()
        resp = _status_response(500, requests.HTTPError("boom"))
        with patch.object(client.session, "send", return_value=resp), pytest.raises(requests.HTTPError):
            client.session_valid()

    def test_session_valid_other_status_is_false(self):
        client = _make_client()
        with patch.object(client.session, "send", return_value=_status_response(204)):
            assert client.session_valid() is False

    @pytest.mark.parametrize("error", [requests.Timeout("t"), requests.ConnectionError("c")], ids=["timeout", "connection"])
    def test_session_valid_network_errors_propagate(self, error, caplog):
        client = _make_client()
        with (
            caplog.at_level(logging.WARNING),
            patch.object(client.session, "send", side_effect=error),
            pytest.raises(type(error)),
        ):
            client.session_valid()
        assert any(r.levelname == "WARNING" and "usages.aspx" in r.getMessage() for r in caplog.records)

    def test_restore_session_drops_cookies_outside_the_whitelist(self):
        client = _make_client()
        client.restore_session({"ASP.NET_SessionId": "abc", "Other": "x"})
        assert client.session.cookies.get_dict() == {"ASP.NET_SessionId": "abc"}
        assert client.logged_in is True

    @pytest.mark.parametrize("cookies", [None, {}, {"Other": "x"}], ids=["none", "empty", "only_unknown"])
    def test_restore_session_none_and_empty_stay_logged_out(self, cookies):
        client = _make_client()
        client.restore_session(cookies)
        assert client.logged_in is False
        assert len(client.session.cookies) == 0

    @pytest.mark.parametrize("url", ["http://portal.acwd.org/portal/usages.aspx", "https://example.com/"])
    def test_restore_session_cookie_only_sent_over_https(self, url):
        client = _make_client()
        client.restore_session({"ASP.NET_SessionId": "abc"})
        prepared = client.session.prepare_request(requests.Request("GET", url))
        assert "Cookie" not in prepared.headers

    def test_session_cookies_from_server_set_cookie(self):
        client = _make_client()
        msg = HTTPMessage()
        msg.add_header("Set-Cookie", "ASP.NET_SessionId=abc; path=/; secure; HttpOnly; SameSite=Lax")
        msg.add_header("Set-Cookie", "Other=zzz; path=/")
        request = requests.Request("GET", "https://portal.acwd.org/portal/usages.aspx").prepare()
        response = SimpleNamespace(_original_response=SimpleNamespace(msg=msg))
        extract_cookies_to_jar(client.session.cookies, request, response)
        assert client.session_cookies == {"ASP.NET_SessionId": "abc"}

    def test_restore_session_cookie_values_not_logged(self, caplog):
        client = _make_client()
        with caplog.at_level(logging.DEBUG), patch.object(client.session, "send", return_value=_status_response(302)):
            client.restore_session({"ASP.NET_SessionId": "sekrit-value"})
            assert client.session_cookies
            assert client.session_valid() is False
        assert "sekrit-value" not in caplog.text


CHALLENGE = {"Table": [{"MaskedPhone": PHONE, "MaskedEmail": EMAIL}]}
SEND_OK = {"dtResponse": [{"Status": "1", "Message": "Authentication code has been sent."}]}
VERIFY_OK = [{"STATUS": "1", "AccountNumber": "12345", "DashboardOption": "1"}, {"CoulmnCount": "1"}]


def _json_resp(inner, status=200):
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = {"d": json.dumps(inner)}
    return resp


def _auth_page(token):
    resp = MagicMock()
    resp.status_code = 200
    resp.text = f'<html><input type="hidden" id="hdnCSRFToken" name="hdnCSRFToken" value="{token}"/></html>'
    return resp


def _code_login_get(url, events=None, **_kwargs):
    if events is not None:
        events.append(("GET", url.rsplit("/", 1)[-1]))
    if url.endswith("Authentication.aspx"):
        return _auth_page("csrf_auth")
    if url.endswith("portal/"):
        return _login_page_response("csrf_login")
    return _usage_page_response()


def _code_login_post(url, events=None, **_kwargs):
    if events is not None:
        events.append(("POST", url.rsplit("/", 1)[-1]))
    if url.endswith("updateState"):
        return _update_state_response()
    if url.endswith("validateLogin"):
        return _validate_login_response(CHALLENGE)
    if url.endswith("CreateTwoFactorAuthenticationToken"):
        return _json_resp(SEND_OK)
    if url.endswith("VerifyTwoFactorAuthenticationTokenAsync"):
        return _json_resp(VERIFY_OK)
    if "BindMultiMeter" in url:
        return _bind_meter_response([{"MeterNumber": "230057301", "IsAMI": True, "MeterType": "W"}])
    return _load_water_usage_response(BILLING)


class TestCodeLogin:
    def test_code_login_end_to_end(self):
        client = _make_client()
        events = []
        with (
            patch.object(client.session, "get", side_effect=lambda url, **kw: _code_login_get(url, events, **kw)),
            patch.object(client.session, "post", side_effect=lambda url, **kw: _code_login_post(url, events, **kw)) as post,
        ):
            with pytest.raises(MfaRequired):
                client.login()
            assert client.send_code(MFA_CHANNEL_EMAIL) is True
            assert client.verify_code(" 123456 ") is True
            assert client.logged_in is True
            assert client.user_info["AccountNumber"] == "12345"
            assert client.get_usage_data("B") == BILLING

        sent = {c.args[0].rsplit("/", 1)[-1]: c.kwargs for c in post.call_args_list}
        send = sent["CreateTwoFactorAuthenticationToken"]
        verify = sent["VerifyTwoFactorAuthenticationTokenAsync"]
        assert send["json"] == {"authenticationType": 2, "isEdgeBrowser": False}
        assert verify["json"] == {"token": "123456", "authenticationType": 2, "isEdgeBrowser": False}
        for kwargs in (send, verify):
            assert kwargs["headers"]["CSRFToken"] == "csrf_auth"
            assert kwargs["headers"]["Referer"].endswith("Authentication.aspx")
        for method in ("CreateTwoFactorAuthenticationToken", "VerifyTwoFactorAuthenticationTokenAsync"):
            at = events.index(("POST", method))
            assert events[at - 1] == ("GET", "Authentication.aspx")


def _raw_resp(body=None, status=200, json_error=False):
    resp = MagicMock()
    resp.status_code = status
    if json_error:
        resp.json.side_effect = ValueError("not json")
    else:
        resp.json.return_value = body
    return resp


def _sent_client(post_response, channel=MFA_CHANNEL_EMAIL):
    """Client that has already sent a code; the next POST returns post_response."""
    client = _make_client()
    client._mfa_channel = channel
    return (
        client,
        patch.object(client.session, "post", return_value=post_response),
        patch.object(client.session, "get", return_value=_auth_page("csrf_auth")),
    )


class TestSendCode:
    @pytest.mark.parametrize("channel", [0, 3, "1"])
    def test_send_code_rejects_unknown_channel(self, channel):
        client = _make_client()
        with (
            patch.object(client.session, "get") as get,
            patch.object(client.session, "post") as post,
            pytest.raises(ValueError),
        ):
            client.send_code(channel)
        get.assert_not_called()
        post.assert_not_called()

    def test_send_code_sms_body(self):
        client = _make_client()
        with (
            patch.object(client.session, "get", return_value=_auth_page("t")),
            patch.object(client.session, "post", return_value=_json_resp(SEND_OK)) as post,
        ):
            assert client.send_code(MFA_CHANNEL_SMS) is True
        assert post.call_args.kwargs["json"] == {"authenticationType": 1, "isEdgeBrowser": False}

    def test_send_code_status_not_one_is_false(self):
        client, post, get = _sent_client(_json_resp({"dtResponse": [{"Status": "0", "Message": "no"}]}))
        with post, get:
            assert client.send_code(MFA_CHANNEL_SMS) is False

    def test_send_code_non_200_is_false(self):
        client, post, get = _sent_client(_raw_resp(status=500))
        with post, get:
            assert client.send_code(MFA_CHANNEL_SMS) is False

    def test_send_code_session_expired_raises(self):
        client, post, get = _sent_client(_raw_resp({"d": "SessionExpired"}))
        with post, get, pytest.raises(SessionExpired):
            client.send_code(MFA_CHANNEL_SMS)

    @pytest.mark.parametrize(
        "resp",
        [
            _raw_resp({"d": "not json"}),
            _raw_resp({"d": json.dumps({"other": 1})}),
            _raw_resp({"d": json.dumps({"dtResponse": []})}),
            _raw_resp(json_error=True),
        ],
        ids=["non_json_d", "no_dtresponse", "empty_dtresponse", "json_raises"],
    )
    def test_send_code_malformed_response_is_false(self, resp):
        client, post, get = _sent_client(resp)
        with post, get:
            assert client.send_code(MFA_CHANNEL_SMS) is False

    @pytest.mark.parametrize("error", [requests.Timeout("t"), requests.ConnectionError("c")], ids=["timeout", "connection"])
    def test_send_code_network_errors_propagate(self, error):
        client = _make_client()
        with (
            patch.object(client.session, "get", return_value=_auth_page("t")),
            patch.object(client.session, "post", side_effect=error),
            pytest.raises(type(error)),
        ):
            client.send_code(MFA_CHANNEL_SMS)

    def test_send_code_without_a_fresh_token_is_false(self):
        """No token on the code page means no send request with a stale token."""
        client = _make_client()
        with (
            patch.object(client.session, "get", return_value=_auth_page("")),
            patch.object(client.session, "post") as post,
        ):
            assert client.send_code(MFA_CHANNEL_SMS) is False
        post.assert_not_called()


class TestVerifyCode:
    def test_verify_code_without_a_fresh_token_ends_the_step(self):
        """No token on the code page means the step restarts instead of posting a stale token."""
        client = _make_client()
        client._mfa_channel = MFA_CHANNEL_EMAIL
        with (
            patch.object(client.session, "get", return_value=_auth_page("")),
            patch.object(client.session, "post") as post,
            pytest.raises(SessionExpired),
        ):
            client.verify_code("123456")
        post.assert_not_called()

    def test_verify_code_before_send_code_raises(self):
        client = _make_client()
        with (
            patch.object(client.session, "get") as get,
            patch.object(client.session, "post") as post,
            pytest.raises(RuntimeError),
        ):
            client.verify_code("123456")
        get.assert_not_called()
        post.assert_not_called()

    @pytest.mark.parametrize("code", ["", "   "])
    def test_verify_code_empty_code_raises(self, code):
        client = _make_client()
        client._mfa_channel = MFA_CHANNEL_EMAIL
        with (
            patch.object(client.session, "get") as get,
            patch.object(client.session, "post") as post,
            pytest.raises(ValueError),
        ):
            client.verify_code(code)
        get.assert_not_called()
        post.assert_not_called()

    def test_verify_code_wrong_code_is_false_and_retryable(self):
        client = _make_client()
        client._mfa_channel = MFA_CHANNEL_EMAIL
        rejected = _json_resp({"dtResponse": [{"Message": "Invalid code"}]})
        with (
            patch.object(client.session, "get", side_effect=_code_login_get),
            patch.object(client.session, "post", side_effect=[rejected, _json_resp(VERIFY_OK)]),
        ):
            assert client.verify_code("000000") is False
            assert client.logged_in is False
            assert client.user_info == {}
            assert client.verify_code("123456") is True
        assert client.logged_in is True
        with pytest.raises(RuntimeError):
            client.verify_code("123456")

    @pytest.mark.parametrize(
        "rows",
        [[], ["row"], {"Message": "x"}, [{}]],
        ids=["empty", "row_not_dict", "not_list", "no_message"],
    )
    def test_verify_code_malformed_rejection_raises_session_expired(self, rows):
        client, post, get = _sent_client(_json_resp({"dtResponse": rows}))
        with post, get, pytest.raises(SessionExpired):
            client.verify_code("123456")
        assert client.logged_in is False

    def test_verify_code_lockout_raises_session_expired(self):
        lockout = _json_resp({"dtResponse": [{"Message": "You exceeded the number of verification attempts."}]})
        client, post, get = _sent_client(lockout)
        with post, get, pytest.raises(SessionExpired):
            client.verify_code("123456")
        assert client.logged_in is False

    def test_verify_code_session_expired_raises(self):
        client, post, get = _sent_client(_raw_resp({"d": "SessionExpired"}))
        with post, get, pytest.raises(SessionExpired):
            client.verify_code("123456")

    @pytest.mark.parametrize(
        "resp",
        [
            _raw_resp(status=500),
            _raw_resp(json_error=True),
            _raw_resp({"d": "not json"}),
            _json_resp([{"Other": "x"}]),
            _json_resp([{"STATUS": "0", "Message": "x"}]),
        ],
        ids=["non_200", "login_page_html", "non_json_d", "unparseable_success", "rejected_row"],
    )
    def test_verify_code_terminal_response_raises_session_expired(self, resp):
        client, post, get = _sent_client(resp)
        with post, get, pytest.raises(SessionExpired):
            client.verify_code("123456")
        assert client.logged_in is False

    @pytest.mark.parametrize("channel", [MFA_CHANNEL_SMS, MFA_CHANNEL_EMAIL])
    def test_verify_code_uses_channel_chosen_at_send_code(self, channel):
        client = _make_client()
        events = []
        with (
            patch.object(client.session, "get", side_effect=lambda url, **kw: _code_login_get(url, events, **kw)),
            patch.object(client.session, "post", side_effect=lambda url, **kw: _code_login_post(url, events, **kw)) as post,
        ):
            assert client.send_code(channel) is True
            assert client.verify_code("123456") is True
        bodies = [c.kwargs["json"] for c in post.call_args_list]
        assert [b["authenticationType"] for b in bodies] == [channel, channel]

    def test_verify_code_posts_once_per_call(self):
        client, post, get = _sent_client(_json_resp({"dtResponse": [{"Message": "Invalid code"}]}))
        with post as mock_post, get:
            assert client.verify_code("000000") is False
        assert mock_post.call_count == 1

    @pytest.mark.parametrize("error", [requests.Timeout("t"), requests.ConnectionError("c")], ids=["timeout", "connection"])
    def test_verify_code_network_errors_propagate(self, error):
        client = _make_client()
        client._mfa_channel = MFA_CHANNEL_EMAIL
        with (
            patch.object(client.session, "get", return_value=_auth_page("t")),
            patch.object(client.session, "post", side_effect=error),
            pytest.raises(type(error)),
        ):
            client.verify_code("123456")


class TestLoginNeverSendsCode:
    def test_login_alone_never_triggers_send_code(self):
        client = _make_client()
        events = []
        with (
            patch.object(client.session, "get", side_effect=lambda url, **kw: _code_login_get(url, events, **kw)),
            patch.object(client.session, "post", side_effect=lambda url, **kw: _code_login_post(url, events, **kw)) as post,
            pytest.raises(MfaRequired),
        ):
            client.login()
        assert not any("Authentication.aspx" in c.args[0] for c in post.call_args_list)
        assert not any(name == "Authentication.aspx" for _, name in events)
