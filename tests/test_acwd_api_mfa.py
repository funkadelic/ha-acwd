"""Tests for recognising the one-time-code challenge in validateLogin responses."""

import json
import logging
from http.client import HTTPMessage
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests
from requests.cookies import extract_cookies_to_jar

from custom_components.acwd.acwd_api import MfaRequired
from custom_components.acwd.const import MFA_CHANNEL_EMAIL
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


def _resp(inner):
    resp = MagicMock()
    resp.json.return_value = {"d": json.dumps(inner)}
    return resp


class TestChallengeDetection:
    def test_challenge_with_both_masked_values_raises(self):
        client = _make_client()
        with pytest.raises(MfaRequired) as exc:
            client._parse_validate_response(_resp({"Table": [{"MaskedPhone": PHONE, "MaskedEmail": EMAIL}]}))
        assert exc.value.masked_phone == PHONE
        assert exc.value.masked_email == EMAIL

    def test_challenge_phone_only(self):
        client = _make_client()
        with pytest.raises(MfaRequired) as exc:
            client._parse_validate_response(_resp({"Table": [{"MaskedPhone": PHONE}]}))
        assert exc.value.masked_phone == PHONE
        assert exc.value.masked_email is None

    def test_challenge_email_only(self):
        client = _make_client()
        with pytest.raises(MfaRequired) as exc:
            client._parse_validate_response(_resp({"Table": [{"MaskedEmail": EMAIL}]}))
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


def _status_response(status, raise_error=None):
    resp = MagicMock()
    resp.status_code = status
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

    @pytest.mark.parametrize("cookies", [None, {}], ids=["none", "empty"])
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
