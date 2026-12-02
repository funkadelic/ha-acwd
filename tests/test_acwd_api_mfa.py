"""Tests for recognising the one-time-code challenge in validateLogin responses."""

import json
from unittest.mock import MagicMock, patch

import pytest

from custom_components.acwd.acwd_api import MfaRequired
from tests.helpers import make_client as _make_client
from tests.test_acwd_api import _login_page_response, _update_state_response, _validate_login_response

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
