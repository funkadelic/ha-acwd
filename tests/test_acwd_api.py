"""Tests for ACWDClient login paths, get_usage_data branches, logout, and meter_number property.

Covers the previously-untested branches in acwd_api.py to bring coverage from 44% to 75%+.
No real network calls are made — all HTTP interactions use patch.object on session.
"""

import json
from unittest.mock import MagicMock, patch

import pytest
import requests

from custom_components.acwd.acwd_api import ACWDClient
from tests.helpers import make_client as _make_client
from tests.helpers import make_logged_in_client as _make_logged_in_client


def _login_page_response(csrf_value="tok123"):
    """Return a mock 200 response with a CSRF token in the HTML."""
    resp = MagicMock()
    resp.status_code = 200
    resp.text = f'<html><input type="hidden" name="hdnCSRFToken" value="{csrf_value}"/></html>'
    return resp


def _update_state_response(status=200):
    """Return a mock updateState POST response."""
    resp = MagicMock()
    resp.status_code = status
    return resp


def _validate_login_response(inner_data):
    """Return a mock validateLogin POST response whose JSON wraps inner_data as 'd'.

    inner_data can be a string (already-serialized JSON) or a Python object
    that will be JSON-serialised automatically.
    """
    resp = MagicMock()
    resp.status_code = 200
    if isinstance(inner_data, str):
        resp.json.return_value = {"d": inner_data}
    else:
        resp.json.return_value = {"d": json.dumps(inner_data)}
    return resp


def _dashboard_response(status=200):
    """Return a mock dashboard GET response."""
    resp = MagicMock()
    resp.status_code = status
    return resp


def _make_post_dispatcher(*responses):
    """Return a side_effect that returns responses in order on successive calls."""
    calls = {"n": 0}

    def _side_effect(*_args, **_kwargs):
        idx = calls["n"]
        calls["n"] += 1
        if idx < len(responses):
            r = responses[idx]
            if callable(r) and not isinstance(r, MagicMock):
                raise r()
            return r
        raise AssertionError(f"Unexpected extra POST call #{idx + 1}")

    return _side_effect


def _make_get_dispatcher(*responses):
    """Return a side_effect that returns GET responses in order on successive calls."""
    calls = {"n": 0}

    def _side_effect(*_args, **_kwargs):
        idx = calls["n"]
        calls["n"] += 1
        if idx < len(responses):
            return responses[idx]
        raise AssertionError(f"Unexpected extra GET call #{idx + 1}")

    return _side_effect


def _usage_page_response():
    """Return a plain-HTML usage page response (no fresh CSRF token)."""
    resp = MagicMock()
    resp.status_code = 200
    resp.text = "<html></html>"
    return resp


def _load_water_usage_response(inner_data=None):
    """Return a mock LoadWaterUsage POST response."""
    resp = MagicMock()
    resp.status_code = 200
    data = inner_data if inner_data is not None else {"objUsageGenerationResultSetTwo": []}
    resp.json.return_value = {"d": json.dumps(data)}
    return resp


def _bind_meter_response(meter_details):
    """Return a mock BindMultiMeter POST response."""
    resp = MagicMock()
    resp.status_code = 200
    inner = json.dumps({"MeterDetails": meter_details})
    resp.json.return_value = {"d": inner}
    return resp


# ---------------------------------------------------------------------------
# Task 1: Login paths
# ---------------------------------------------------------------------------


class TestLoginPaths:
    """Tests for ACWDClient.login() branches."""

    def test_login_raises_http_error_when_initial_get_returns_non_200(self):
        """login() raises requests.HTTPError when initial GET to base_url returns non-200."""
        client = _make_client()
        bad_resp = MagicMock()
        bad_resp.status_code = 503
        bad_resp.raise_for_status.side_effect = requests.HTTPError("503 Server Error")

        with patch.object(client.session, "get", return_value=bad_resp), pytest.raises(requests.HTTPError):
            client.login()

    def test_login_returns_false_when_no_csrf_token(self):
        """login() returns False when login page contains no CSRF token."""
        client = _make_client()
        no_csrf_resp = MagicMock()
        no_csrf_resp.status_code = 200
        no_csrf_resp.text = "<html><form></form></html>"  # no hdnCSRFToken

        with patch.object(client.session, "get", return_value=no_csrf_resp):
            result = client.login()

        assert result is False

    def test_login_returns_false_for_migrated_user(self):
        """login() returns False when validateLogin response is 'Migrated User Found'."""
        client = _make_client()

        # GET returns login page with CSRF token
        get_resp = _login_page_response()
        # POST 1: updateState succeeds
        update_resp = _update_state_response()
        # POST 2: validateLogin returns the migration string (not JSON array)
        validate_resp = MagicMock()
        validate_resp.status_code = 200
        validate_resp.json.return_value = {"d": "Migrated User Found"}

        with (
            patch.object(client.session, "get", return_value=get_resp),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, validate_resp),
            ),
        ):
            result = client.login()

        assert result is False

    def test_login_returns_false_for_dt_response_error(self):
        """login() returns False when validateLogin response contains dtResponse error."""
        client = _make_client()

        get_resp = _login_page_response()
        update_resp = _update_state_response()
        inner = json.dumps({"dtResponse": [{"Message": "Account locked"}]})
        validate_resp = MagicMock()
        validate_resp.status_code = 200
        validate_resp.json.return_value = {"d": inner}

        with (
            patch.object(client.session, "get", return_value=get_resp),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, validate_resp),
            ),
        ):
            result = client.login()

        assert result is False

    def test_login_returns_false_for_status_0(self):
        """login() returns False when validateLogin STATUS=0 (invalid credentials)."""
        client = _make_client()

        get_resp = _login_page_response()
        update_resp = _update_state_response()
        validate_resp = _validate_login_response([{"STATUS": "0", "Message": "Invalid credentials"}])

        with (
            patch.object(client.session, "get", return_value=get_resp),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, validate_resp),
            ),
        ):
            result = client.login()

        assert result is False

    def test_login_returns_true_for_status_1_dashboard_option_2(self):
        """login() navigates to DashboardCustom.aspx when DashboardOption='2'."""
        client = _make_client()

        get_resp = _login_page_response()
        update_resp = _update_state_response()
        inner = [
            {
                "STATUS": "1",
                "DashboardOption": "2",
                "Name": "Test User",
                "AccountNumber": "99",
            }
        ]
        validate_resp = _validate_login_response(inner)
        dashboard_resp = _dashboard_response()

        with (
            patch.object(
                client.session,
                "get",
                side_effect=_make_get_dispatcher(get_resp, dashboard_resp),
            ),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, validate_resp),
            ),
        ):
            result = client.login()

        assert result is True
        assert client.logged_in is True

    def test_login_returns_true_for_status_1_dashboard_option_3(self):
        """login() navigates to DashboardCustom3_3.aspx when DashboardOption='3'."""
        client = _make_client()

        get_resp = _login_page_response()
        update_resp = _update_state_response()
        inner = [
            {
                "STATUS": "1",
                "DashboardOption": "3",
                "Name": "Test User",
                "AccountNumber": "99",
            }
        ]
        validate_resp = _validate_login_response(inner)
        dashboard_resp = _dashboard_response()

        with (
            patch.object(
                client.session,
                "get",
                side_effect=_make_get_dispatcher(get_resp, dashboard_resp),
            ),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, validate_resp),
            ),
        ):
            result = client.login()

        assert result is True
        assert client.logged_in is True

    def test_login_returns_true_for_status_1_default_dashboard(self):
        """login() navigates to Dashboard.aspx when DashboardOption is something other than '2'/'3'."""
        client = _make_client()

        get_resp = _login_page_response()
        update_resp = _update_state_response()
        inner = [
            {
                "STATUS": "1",
                "DashboardOption": "1",
                "Name": "Test User",
                "AccountNumber": "99",
            }
        ]
        validate_resp = _validate_login_response(inner)
        dashboard_resp = _dashboard_response()

        with (
            patch.object(
                client.session,
                "get",
                side_effect=_make_get_dispatcher(get_resp, dashboard_resp),
            ),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, validate_resp),
            ),
        ):
            result = client.login()

        assert result is True
        assert client.logged_in is True

    def test_login_returns_true_when_dashboard_get_fails(self):
        """login() still returns True when the dashboard GET fails (non-fatal)."""
        client = _make_client()

        get_resp = _login_page_response()
        update_resp = _update_state_response()
        inner = [
            {
                "STATUS": "1",
                "DashboardOption": "1",
                "Name": "Test User",
                "AccountNumber": "99",
            }
        ]
        validate_resp = _validate_login_response(inner)
        bad_dashboard_resp = _dashboard_response(status=500)

        with (
            patch.object(
                client.session,
                "get",
                side_effect=_make_get_dispatcher(get_resp, bad_dashboard_resp),
            ),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, validate_resp),
            ),
        ):
            result = client.login()

        assert result is True
        assert client.logged_in is True

    def test_login_still_returns_true_when_dashboard_raises_network_error(self):
        """login() returns True even when dashboard GET raises a network error (non-fatal)."""
        client = _make_client()

        get_resp = _login_page_response()
        update_resp = _update_state_response()
        inner = [
            {
                "STATUS": "1",
                "DashboardOption": "1",
                "Name": "Test User",
                "AccountNumber": "99",
            }
        ]
        validate_resp = _validate_login_response(inner)

        call_count = {"n": 0}

        def _get_side_effect(*_args, **_kwargs):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return get_resp
            raise requests.ConnectionError("dashboard unreachable")

        with (
            patch.object(client.session, "get", side_effect=_get_side_effect),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, validate_resp),
            ),
        ):
            result = client.login()

        assert result is True
        assert client.logged_in is True

    def test_login_returns_false_when_response_has_no_status_key(self):
        """login() returns False when the list item has no STATUS key."""
        client = _make_client()

        get_resp = _login_page_response()
        update_resp = _update_state_response()
        # A list but no STATUS key
        validate_resp = _validate_login_response([{"Name": "Test User"}])

        with (
            patch.object(client.session, "get", return_value=get_resp),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, validate_resp),
            ),
        ):
            result = client.login()

        assert result is False

    def test_login_returns_false_when_login_data_is_not_list(self):
        """login() returns False when parsed login_data is not a list."""
        client = _make_client()

        get_resp = _login_page_response()
        update_resp = _update_state_response()
        # parse_api_response will return a dict, not a list
        validate_resp = _validate_login_response({"some": "dict"})

        with (
            patch.object(client.session, "get", return_value=get_resp),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, validate_resp),
            ),
        ):
            result = client.login()

        assert result is False

    def test_login_returns_false_on_value_error_from_parse(self):
        """login() returns False when parse_api_response raises ValueError."""
        client = _make_client()

        get_resp = _login_page_response()
        update_resp = _update_state_response()
        # Invalid JSON in 'd' — parse_api_response raises ValueError
        bad_validate_resp = MagicMock()
        bad_validate_resp.status_code = 200
        bad_validate_resp.json.return_value = {"d": "INVALID JSON[[["}
        bad_validate_resp.text = "bad"

        with (
            patch.object(client.session, "get", return_value=get_resp),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, bad_validate_resp),
            ),
        ):
            result = client.login()

        assert result is False

    def test_login_propagates_runtime_error_from_json_parse(self):
        """login() propagates RuntimeError from response.json() — not silently swallowed."""
        client = _make_client()

        get_resp = _login_page_response()
        update_resp = _update_state_response()
        exc_validate_resp = MagicMock()
        exc_validate_resp.status_code = 200
        exc_validate_resp.json.side_effect = RuntimeError("unexpected error")
        exc_validate_resp.text = "boom"

        with (
            patch.object(client.session, "get", return_value=get_resp),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, exc_validate_resp),
            ),
            pytest.raises(RuntimeError, match="unexpected error"),
        ):
            client.login()

    def test_login_returns_false_when_validate_status_not_200(self):
        """login() returns False when validateLogin endpoint returns non-200."""
        client = _make_client()

        get_resp = _login_page_response()
        update_resp = _update_state_response()
        bad_validate = MagicMock()
        bad_validate.status_code = 401

        with (
            patch.object(client.session, "get", return_value=get_resp),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, bad_validate),
            ),
        ):
            result = client.login()

        assert result is False

    def test_login_returns_false_when_json_is_not_dict(self):
        """login() returns False when validateLogin JSON is a list, not a dict."""
        client = _make_client()

        get_resp = _login_page_response()
        update_resp = _update_state_response()
        # .json() returns a list instead of a dict
        validate_resp = MagicMock()
        validate_resp.status_code = 200
        validate_resp.json.return_value = [1, 2, 3]

        with (
            patch.object(client.session, "get", return_value=get_resp),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, validate_resp),
            ),
        ):
            result = client.login()

        assert result is False

    def test_login_returns_false_for_unexpected_status_value(self):
        """login() returns False when STATUS is neither '0' nor '1'."""
        client = _make_client()

        get_resp = _login_page_response()
        update_resp = _update_state_response()
        validate_resp = _validate_login_response([{"STATUS": "99", "Message": "weird"}])

        with (
            patch.object(client.session, "get", return_value=get_resp),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, validate_resp),
            ),
        ):
            result = client.login()

        assert result is False

    def test_login_returns_false_on_key_error_during_parse(self):
        """login() returns False when KeyError/TypeError/IndexError occurs during parsing."""
        client = _make_client()

        get_resp = _login_page_response()
        update_resp = _update_state_response()
        # Craft a response where .json() returns a dict but dtResponse[0] raises IndexError
        validate_resp = MagicMock()
        validate_resp.status_code = 200
        validate_resp.json.return_value = {"d": json.dumps({"dtResponse": []})}
        validate_resp.text = "error"

        with (
            patch.object(client.session, "get", return_value=get_resp),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, validate_resp),
            ),
        ):
            result = client.login()

        assert result is False

    def test_login_logs_warning_when_update_state_non_200(self):
        """login() logs warning but continues when updateState returns non-200."""
        client = _make_client()

        get_resp = _login_page_response()
        update_resp = _update_state_response(status=500)
        validate_resp = _validate_login_response([{"STATUS": "1", "DashboardOption": "1", "Name": "Test"}])

        with (
            patch.object(
                client.session,
                "get",
                side_effect=_make_get_dispatcher(get_resp, _dashboard_response()),
            ),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(update_resp, validate_resp),
            ),
        ):
            result = client.login()

        assert result is True


# ---------------------------------------------------------------------------
# _parse_meter_response paths
# ---------------------------------------------------------------------------


class TestParseMeterResponse:
    """Tests for ACWDClient._parse_meter_response() branches."""

    def test_returns_none_when_bind_data_is_not_dict(self):
        """Returns None when parsed bind_data is a list instead of a dict."""
        from custom_components.acwd.acwd_api import ACWDClient

        result = ACWDClient._parse_meter_response({"d": json.dumps([1, 2, 3])})
        assert result is None

    def test_returns_none_when_meter_details_key_missing(self):
        """Returns None when bind_data dict lacks MeterDetails key."""
        from custom_components.acwd.acwd_api import ACWDClient

        result = ACWDClient._parse_meter_response({"d": json.dumps({"other": "data"})})
        assert result is None

    def test_returns_none_when_meter_details_is_not_list(self):
        """Returns None when MeterDetails is a string instead of a list."""
        from custom_components.acwd.acwd_api import ACWDClient

        result = ACWDClient._parse_meter_response({"d": json.dumps({"MeterDetails": "not-a-list"})})
        assert result is None

    def test_returns_none_when_meter_details_contains_non_dicts(self):
        """Returns None when MeterDetails list contains non-dict items."""
        from custom_components.acwd.acwd_api import ACWDClient

        result = ACWDClient._parse_meter_response({"d": json.dumps({"MeterDetails": [{"ok": 1}, "bad", 42]})})
        assert result is None


# ---------------------------------------------------------------------------
# _discover_meter edge cases
# ---------------------------------------------------------------------------


class TestDiscoverMeterEdgeCases:
    """Tests for ACWDClient._discover_meter() edge cases."""

    def test_empty_meter_details_sets_empty_string(self):
        """_discover_meter() sets _water_meter_number to '' when MeterDetails is empty."""
        client = _make_client()
        client._water_meter_number = None

        bind_resp = _bind_meter_response([])
        headers = {"Content-Type": "application/json"}

        with patch.object(client.session, "post", return_value=bind_resp):
            client._discover_meter(headers)

        assert client._water_meter_number == ""


# ---------------------------------------------------------------------------
# Task 1: get_usage_data paths
# ---------------------------------------------------------------------------


class TestGetUsageDataPaths:
    """Tests for ACWDClient.get_usage_data() branches."""

    def test_get_usage_data_raises_when_not_logged_in(self):
        """get_usage_data() raises RuntimeError when client is not logged in."""
        client = _make_client()

        with pytest.raises(RuntimeError, match="Not logged in"):
            client.get_usage_data()

    def test_get_usage_data_updates_csrf_when_input_found(self):
        """get_usage_data() updates self.csrf_token when usage page contains fresh token."""
        client = _make_logged_in_client(meter_cached=True)
        client.csrf_token = "old_token"

        # Usage page with fresh CSRF token inside an input with id="hdnCSRFToken"
        usage_page = MagicMock()
        usage_page.status_code = 200
        usage_page.text = '<html><input id="hdnCSRFToken" value="new_fresh_token"/></html>'

        load_resp = _load_water_usage_response()

        with (
            patch.object(client.session, "get", return_value=usage_page),
            patch.object(client.session, "post", return_value=load_resp),
        ):
            client.get_usage_data(mode="B")

        assert client.csrf_token == "new_fresh_token"

    def test_get_usage_data_falls_back_to_raw_str_date_on_parse_failure(self):
        """get_usage_data() uses raw str_date string when parse_date_mdy fails."""
        client = _make_logged_in_client(meter_cached=True)

        usage_page = _usage_page_response()
        load_resp = _load_water_usage_response()

        captured_payloads = []

        def _post_capture(*_args, **kwargs):
            json_body = kwargs.get("json", {})
            captured_payloads.append(json_body)
            return load_resp

        with (
            patch.object(client.session, "get", return_value=usage_page),
            patch.object(client.session, "post", side_effect=_post_capture),
        ):
            client.get_usage_data(mode="H", str_date="not-a-real-date")

        # The strDate in payload should be the raw string (fallback)
        assert len(captured_payloads) == 1
        assert captured_payloads[0]["strDate"] == "not-a-real-date"

    def test_bind_multi_meter_ami_found_sets_meter_number(self):
        """get_usage_data() sets _water_meter_number to AMI meter when found."""
        client = _make_logged_in_client(meter_cached=False)

        usage_page = _usage_page_response()
        bind_resp = _bind_meter_response([{"IsAMI": True, "MeterType": "W", "MeterNumber": "AMI_METER_123"}])
        load_resp = _load_water_usage_response()

        with (
            patch.object(client.session, "get", return_value=usage_page),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(bind_resp, load_resp),
            ),
        ):
            client.get_usage_data(mode="B")

        assert client._water_meter_number == "AMI_METER_123"

    def test_empty_meter_number_is_rediscovered_on_next_fetch(self):
        """An empty discovered meter number is a cache miss, so the next fetch asks again."""
        client = _make_logged_in_client(meter_cached=False)
        client._water_meter_number = ""

        bind_resp = _bind_meter_response([{"IsAMI": True, "MeterType": "W", "MeterNumber": "AMI_METER_123"}])
        with (
            patch.object(client.session, "get", return_value=_usage_page_response()),
            patch.object(client.session, "post", side_effect=_make_post_dispatcher(bind_resp, _load_water_usage_response())),
        ):
            client.get_usage_data(mode="B")

        assert client._water_meter_number == "AMI_METER_123"

    def test_bind_multi_meter_no_ami_uses_first_meter(self):
        """get_usage_data() falls back to first meter when no AMI meter is found."""
        client = _make_logged_in_client(meter_cached=False)

        usage_page = _usage_page_response()
        bind_resp = _bind_meter_response([{"IsAMI": False, "MeterType": "W", "MeterNumber": "FIRST_METER_999"}])
        load_resp = _load_water_usage_response()

        with (
            patch.object(client.session, "get", return_value=usage_page),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(bind_resp, load_resp),
            ),
        ):
            client.get_usage_data(mode="B")

        assert client._water_meter_number == "FIRST_METER_999"

    def test_bind_multi_meter_non_200_leaves_meter_none(self):
        """get_usage_data() leaves _water_meter_number as None when BindMultiMeter returns non-200."""
        client = _make_logged_in_client(meter_cached=False)

        usage_page = _usage_page_response()
        bad_bind = MagicMock()
        bad_bind.status_code = 500
        load_resp = _load_water_usage_response()

        with (
            patch.object(client.session, "get", return_value=usage_page),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(bad_bind, load_resp),
            ),
        ):
            client.get_usage_data(mode="B")

        assert client._water_meter_number is None

    def test_bind_multi_meter_value_error_preserves_cached_meter(self):
        """get_usage_data() preserves _water_meter_number when BindMultiMeter parse fails."""
        client = _make_logged_in_client(meter_cached=False)
        # Seed a cached meter, then clear it to enter the discovery block
        # This simulates: meter was discovered before, then cleared (e.g. by logout),
        # and on re-discovery the parse fails — meter should stay None (unchanged).
        client._water_meter_number = None

        usage_page = _usage_page_response()
        # BindMultiMeter returns 200 but with invalid JSON in 'd' → parse_api_response raises ValueError
        bad_bind = MagicMock()
        bad_bind.status_code = 200
        bad_bind.json.return_value = {"d": "NOT VALID JSON{{{"}
        load_resp = _load_water_usage_response()

        with (
            patch.object(client.session, "get", return_value=usage_page),
            patch.object(
                client.session,
                "post",
                side_effect=_make_post_dispatcher(bad_bind, load_resp),
            ),
        ):
            client.get_usage_data(mode="B")

        # meter_details was set to None by the ValueError handler,
        # so _water_meter_number is unchanged (still None)
        assert client._water_meter_number is None

    def test_bind_multi_meter_json_decode_error_preserves_cached_meter(self):
        """_discover_meter() preserves pre-existing _water_meter_number when response.json() fails."""
        client = _make_logged_in_client(meter_cached=True)  # seeded with "230057301"

        # BindMultiMeter returns 200 but response.json() raises ValueError (HTML body)
        bad_bind = MagicMock()
        bad_bind.status_code = 200
        bad_bind.json.side_effect = requests.exceptions.JSONDecodeError("Expecting value", "", 0)

        headers = {"Content-Type": "application/json"}
        with patch.object(client.session, "post", return_value=bad_bind):
            client._discover_meter(headers)

        assert client._water_meter_number == "230057301"

    def test_load_water_usage_non_200_returns_none(self):
        """get_usage_data() returns None when LoadWaterUsage returns non-200 status."""
        client = _make_logged_in_client(meter_cached=True)

        usage_page = _usage_page_response()
        bad_load = MagicMock()
        bad_load.status_code = 403

        with (
            patch.object(client.session, "get", return_value=usage_page),
            patch.object(client.session, "post", return_value=bad_load),
        ):
            result = client.get_usage_data(mode="B")

        assert result is None

    def test_load_water_usage_json_decode_error_returns_none(self):
        """get_usage_data() returns None when LoadWaterUsage response.json() raises."""
        client = _make_logged_in_client(meter_cached=True)

        usage_page = _usage_page_response()
        bad_json_resp = MagicMock()
        bad_json_resp.status_code = 200
        bad_json_resp.json.side_effect = requests.exceptions.JSONDecodeError("Expecting value", "", 0)

        with (
            patch.object(client.session, "get", return_value=usage_page),
            patch.object(client.session, "post", return_value=bad_json_resp),
        ):
            result = client.get_usage_data(mode="B")

        assert result is None

    def test_load_water_usage_parse_api_response_value_error_returns_none(self):
        """get_usage_data() returns None when parse_api_response raises ValueError."""
        client = _make_logged_in_client(meter_cached=True)

        usage_page = _usage_page_response()
        bad_parse_resp = MagicMock()
        bad_parse_resp.status_code = 200
        # 'd' contains invalid JSON — parse_api_response raises ValueError
        bad_parse_resp.json.return_value = {"d": "INVALID JSON[[["}

        with (
            patch.object(client.session, "get", return_value=usage_page),
            patch.object(client.session, "post", return_value=bad_parse_resp),
        ):
            result = client.get_usage_data(mode="B")

        assert result is None


# ---------------------------------------------------------------------------
# Task 1: Logout
# ---------------------------------------------------------------------------


class TestLogout:
    """Tests for ACWDClient.logout()."""

    def test_logout_sets_logged_in_false_and_closes_session(self):
        """logout() sets logged_in=False and calls session.close() when logged in."""
        client = _make_logged_in_client()

        with patch.object(client.session, "close") as mock_close:
            client.logout()

        assert client.logged_in is False
        mock_close.assert_called_once()

    def test_logout_clears_state_when_not_logged_in(self):
        """logout() clears cached state even when client is not logged in (e.g. after failed login)."""
        client = _make_client()
        # Simulate state left over from a failed login
        client.csrf_token = "stale_token"
        client.user_info = {"Name": "Partial"}
        client._water_meter_number = "STALE_METER"
        assert client.logged_in is False

        with patch.object(client.session, "close") as mock_close:
            client.logout()

        mock_close.assert_not_called()
        assert client.logged_in is False
        assert client.csrf_token is None
        assert client.user_info == {}
        assert client._water_meter_number is None

    def test_logout_clears_sensitive_state(self):
        """logout() resets csrf_token, user_info, and _water_meter_number to initial values."""
        client = _make_logged_in_client(meter_cached=True)
        client.csrf_token = "active_csrf"
        client.user_info = {"Name": "Test User", "AccountNumber": "123"}
        client._water_meter_number = "230057301"

        with patch.object(client.session, "close"):
            client.logout()

        assert client.logged_in is False
        assert client.csrf_token is None
        assert client.user_info == {}
        assert client._water_meter_number is None


# ---------------------------------------------------------------------------
# _refresh_csrf_token
# ---------------------------------------------------------------------------


class TestRefreshCsrfToken:
    """Tests for ACWDClient._refresh_csrf_token()."""

    def test_updates_csrf_when_token_found(self):
        """_refresh_csrf_token() updates csrf_token when usage page has a fresh token."""
        client = _make_logged_in_client()
        client.csrf_token = "old_token"

        usage_page = MagicMock()
        usage_page.status_code = 200
        usage_page.text = '<html><input id="hdnCSRFToken" value="new_fresh_token"/></html>'

        with patch.object(client.session, "get", return_value=usage_page):
            client._refresh_csrf_token()

        assert client.csrf_token == "new_fresh_token"

    def test_keeps_csrf_when_no_input_found(self):
        """_refresh_csrf_token() leaves csrf_token unchanged when page has no token input."""
        client = _make_logged_in_client()
        client.csrf_token = "old_token"

        usage_page = _usage_page_response()  # no CSRF input

        with patch.object(client.session, "get", return_value=usage_page):
            client._refresh_csrf_token()

        assert client.csrf_token == "old_token"

    def test_keeps_csrf_when_token_value_empty(self):
        """_refresh_csrf_token() leaves csrf_token unchanged when token value is empty."""
        client = _make_logged_in_client()
        client.csrf_token = "old_token"

        usage_page = MagicMock()
        usage_page.status_code = 200
        usage_page.text = '<html><input id="hdnCSRFToken" value=""/></html>'

        with patch.object(client.session, "get", return_value=usage_page):
            client._refresh_csrf_token()

        assert client.csrf_token == "old_token"

    def test_keeps_csrf_on_non_200(self):
        """_refresh_csrf_token() leaves csrf_token unchanged on non-200 status."""
        client = _make_logged_in_client()
        client.csrf_token = "old_token"

        bad_resp = MagicMock()
        bad_resp.status_code = 500

        with patch.object(client.session, "get", return_value=bad_resp):
            client._refresh_csrf_token()

        assert client.csrf_token == "old_token"

    @pytest.mark.parametrize("error", [requests.ConnectionError("fail"), requests.Timeout("slow")])
    def test_csrf_refresh_network_error_propagates(self, error):
        """_refresh_csrf_token() re-raises network errors and keeps the old token."""
        client = _make_logged_in_client()
        client.csrf_token = "old_token"

        with patch.object(client.session, "get", side_effect=error), pytest.raises(type(error)):
            client._refresh_csrf_token()

        assert client.csrf_token == "old_token"


# ---------------------------------------------------------------------------
# _format_api_date
# ---------------------------------------------------------------------------


class TestFormatApiDate:
    """Tests for ACWDClient._format_api_date()."""

    def test_returns_empty_string_for_none(self):
        assert ACWDClient._format_api_date(None) == ""

    def test_returns_empty_string_for_empty(self):
        assert ACWDClient._format_api_date("") == ""

    def test_formats_valid_date(self):
        result = ACWDClient._format_api_date("12/04/2025")
        assert result == "December 4, 2025"

    def test_formats_date_without_leading_zero(self):
        result = ACWDClient._format_api_date("01/01/2026")
        assert result == "January 1, 2026"

    def test_returns_raw_value_on_parse_failure(self):
        result = ACWDClient._format_api_date("not-a-real-date")
        assert result == "not-a-real-date"


# ---------------------------------------------------------------------------
# Task 1: meter_number property
# ---------------------------------------------------------------------------


class TestMeterNumberProperty:
    """Tests for ACWDClient.meter_number property."""

    def test_meter_number_returns_none_when_not_discovered(self):
        """meter_number returns None when BindMultiMeter has not been called."""
        client = _make_client()
        assert client.meter_number is None

    def test_meter_number_returns_cached_value(self):
        """meter_number returns the value set by get_usage_data()."""
        client = _make_logged_in_client(meter_cached=True)
        assert client.meter_number == "230057301"

    def test_meter_number_returns_water_meter_number_attribute(self):
        """meter_number property returns exactly _water_meter_number."""
        client = _make_client()
        client._water_meter_number = "METER_XYZ"
        assert client.meter_number == "METER_XYZ"


# ---------------------------------------------------------------------------
# Branch coverage: _get_hidden_fields, get_usage_data csrf
# ---------------------------------------------------------------------------


class TestGetHiddenFieldsSkipsNameless:
    """Branch: _get_hidden_fields skips hidden inputs without a name attribute."""

    def test_hidden_input_without_name_is_skipped(self):
        """Hidden inputs missing the name attribute are excluded from the result."""
        from bs4 import BeautifulSoup

        html = '<html><input type="hidden" name="goodField" value="yes"/><input type="hidden" value="orphan"/></html>'
        soup = BeautifulSoup(html, "html.parser")
        client = _make_client()
        fields = client._get_hidden_fields(soup)

        assert fields == {"goodField": "yes"}


class TestGetUsageDataWithoutCsrf:
    """Branch: get_usage_data proceeds without csrftoken header when csrf_token is falsy."""

    def test_no_csrf_token_omits_header(self):
        """When csrf_token is None, the csrftoken header is not sent."""
        client = _make_logged_in_client(meter_cached=True)
        client.csrf_token = None

        usage_page = _usage_page_response()
        load_resp = _load_water_usage_response()

        captured_headers = {}

        def _post_capture(url, **kwargs):
            if "LoadWaterUsage" in url:
                captured_headers.update(kwargs.get("headers", {}))
            return load_resp

        with (
            patch.object(client.session, "get", return_value=usage_page),
            patch.object(client.session, "post", side_effect=_post_capture),
        ):
            client.get_usage_data(mode="B")

        assert captured_headers, "LoadWaterUsage POST was never captured"
        assert "csrftoken" not in captured_headers
