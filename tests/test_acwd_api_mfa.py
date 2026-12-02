"""Tests for recognising the one-time-code challenge in validateLogin responses."""

import json
from unittest.mock import MagicMock, patch

import pytest

from custom_components.acwd.acwd_api import MfaRequired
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
