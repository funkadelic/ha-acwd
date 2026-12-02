"""Masked contact values and raw login payloads must never reach a log record."""

import json
import logging
from unittest.mock import MagicMock, patch

import pytest

from custom_components.acwd.acwd_api import MfaRequired
from tests.helpers import make_client as _make_client
from tests.test_acwd_api import _login_page_response, _update_state_response, _validate_login_response

PHONE = "XXXXXX9876"
EMAIL = "t*****9@example.com"
NEEDLES = (PHONE, EMAIL)


def _resp(d, text=""):
    resp = MagicMock()
    resp.json.return_value = {"d": d}
    resp.text = text
    return resp


def _assert_clean(caplog):
    for needle in NEEDLES:
        assert needle not in caplog.text
        assert all(needle not in r.getMessage() for r in caplog.records)


LEAKY = {"Phone": PHONE, "Email": EMAIL}

CASES = {
    "dict_without_table_or_dtresponse": _resp(json.dumps(LEAKY)),
    "list_row_without_status": _resp(json.dumps([LEAKY])),
    "list_row_not_a_dict": _resp(json.dumps([PHONE + EMAIL])),
    "list_row_unknown_status": _resp(json.dumps([{"STATUS": "7", **LEAKY}])),
    "dtresponse_empty_list": _resp(json.dumps({"dtResponse": []}), text=PHONE + EMAIL),
    "d_not_json": _resp(PHONE + EMAIL),
    "d_not_a_string": _resp(LEAKY),
}


@pytest.mark.parametrize("response", CASES.values(), ids=CASES.keys())
def test_parse_validate_response_logs_no_contact_data(response, caplog):
    with caplog.at_level(logging.DEBUG):
        assert _make_client()._parse_validate_response(response) is False
    _assert_clean(caplog)


def test_challenged_login_logs_no_contact_data(caplog):
    client = _make_client()
    challenge = {"Table": [{"MaskedPhone": PHONE, "MaskedEmail": EMAIL}]}
    with (
        caplog.at_level(logging.DEBUG),
        patch.object(client.session, "get", return_value=_login_page_response()),
        patch.object(
            client.session,
            "post",
            side_effect=[_update_state_response(), _validate_login_response(challenge)],
        ),
        pytest.raises(MfaRequired) as exc,
    ):
        client.login()
    _assert_clean(caplog)
    for needle in NEEDLES:
        assert needle not in str(exc.value)
        assert needle not in repr(exc.value)
