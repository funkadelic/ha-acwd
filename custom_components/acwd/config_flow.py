"""Config flow for ACWD Water Usage integration."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Mapping
from typing import Any

import requests
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_CODE, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig, SelectSelectorMode
from homeassistant.util import dt as dt_util

from .acwd_api import AccountMigrationRequired, ACWDClient, InvalidCredentials, MfaRequired, SessionExpired
from .const import (
    CONF_CHANNEL,
    CONF_RATE_PER_UNIT,
    CONF_SESSION_COOKIES,
    CONF_SESSION_STARTED,
    DEFAULT_RATE_PER_UNIT,
    DOMAIN,
    MFA_CHANNEL_MASKED_ATTR,
    MFA_CHANNEL_OPTIONS,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
    }
)

CHANNEL_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=list(MFA_CHANNEL_OPTIONS),
        translation_key=CONF_CHANNEL,
        mode=SelectSelectorMode.LIST,
    )
)

STEP_CHANNEL_DATA_SCHEMA = vol.Schema({vol.Required(CONF_CHANNEL): CHANNEL_SELECTOR})

STEP_CODE_DATA_SCHEMA = vol.Schema({vol.Required(CONF_CODE): str})

STEP_REAUTH_PASSWORD_DATA_SCHEMA = vol.Schema({vol.Required(CONF_PASSWORD): str})


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for ACWD Water Usage."""

    VERSION = 1

    def __init__(self) -> None:
        """Hold the challenged client and the user's choices across steps."""
        self._client: ACWDClient | None = None
        self._challenge: MfaRequired | None = None
        self._credentials: dict[str, str] = {}
        self._channel: str | None = None
        self._channel_picked = False  # only a channel the user picked is remembered
        self._remembered_tried = False

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return OptionsFlow()

    async def _async_call(self, func: Callable[..., Any], *args: Any) -> tuple[Any, str | None]:
        """Run a blocking client call; return (value, error_key)."""
        try:
            return await self.hass.async_add_executor_job(func, *args), None
        except MfaRequired, SessionExpired, InvalidCredentials:
            raise
        except AccountMigrationRequired:
            return None, "account_migration"
        except requests.RequestException as err:
            _LOGGER.warning("Connection error reaching the ACWD portal: %s", err)
            return None, "cannot_connect"
        except Exception:  # pylint: disable=broad-except
            # HA convention: broad except is the standard safety net for config flows
            _LOGGER.exception("Unexpected exception")
            return None, "unknown"

    def _async_show_start(self, error: str | None = None) -> config_entries.ConfigFlowResult:
        """Drop the challenged client and show the first form of this flow."""
        self._client = None
        self._challenge = None
        self._channel = None
        self._channel_picked = False
        if self.source == config_entries.SOURCE_REAUTH:
            return self.async_show_form(
                step_id="reauth_confirm",
                data_schema=vol.Schema({}),
                errors={"base": error} if error else {},
            )
        # Keep the username on a restart; the password is entered again.
        suggested = {k: v for k, v in self._credentials.items() if k != CONF_PASSWORD}
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(STEP_USER_DATA_SCHEMA, suggested),
            errors={"base": error} if error else {},
            description_placeholders={},
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        """Handle the initial step."""
        if user_input is None:
            _LOGGER.info("ACWD Config Flow: Displaying user setup form")
            return self._async_show_start()
        self._credentials = {
            CONF_USERNAME: user_input[CONF_USERNAME],
            CONF_PASSWORD: user_input[CONF_PASSWORD],
        }
        return await self._async_login()

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> config_entries.ConfigFlowResult:
        """Start reauth with the credentials the entry already holds."""
        self._credentials = {
            CONF_USERNAME: entry_data[CONF_USERNAME],
            CONF_PASSWORD: entry_data[CONF_PASSWORD],
        }
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        """Ask before sending a new verification code."""
        if user_input is None:
            return self._async_show_start()
        return await self._async_login()

    async def async_step_reauth_password(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        """Ask for the current password after the portal rejected the stored one."""
        if user_input is None:
            return self.async_show_form(
                step_id="reauth_password",
                data_schema=STEP_REAUTH_PASSWORD_DATA_SCHEMA,
                errors={"base": "password_rejected"},
            )
        self._credentials[CONF_PASSWORD] = user_input[CONF_PASSWORD]
        return await self._async_login()

    async def _async_login(self) -> config_entries.ConfigFlowResult:
        """Log in on a new client and route to the challenge or the entry."""
        self._client = ACWDClient(self._credentials[CONF_USERNAME], self._credentials[CONF_PASSWORD])
        try:
            logged_in, error = await self._async_call(self._client.login)
        except MfaRequired as challenge:
            self._challenge = challenge
            return await self._async_route_challenge()
        except InvalidCredentials:
            if self.source == config_entries.SOURCE_REAUTH:
                return await self.async_step_reauth_password()
            return self._async_show_start("invalid_auth")
        if error:
            return self._async_show_start(error)
        if not logged_in:
            # A portal fault, not a rejected password.
            return self._async_show_start("cannot_connect")
        return await self._async_finish()

    async def _async_route_challenge(self) -> config_entries.ConfigFlowResult:
        """Ask for a channel, or skip the question when the portal offers one or none."""
        challenge = self._challenge
        offered = [key for key, attr in MFA_CHANNEL_MASKED_ATTR.items() if getattr(challenge, attr)]
        if not offered:
            return self.async_abort(reason="no_code_channel")
        if self.source == config_entries.SOURCE_REAUTH and not self._remembered_tried:
            # Reuse the remembered channel once; a retry asks, in case that channel stopped working.
            remembered = self._get_reauth_entry().options.get(CONF_CHANNEL)
            if remembered in offered:
                self._remembered_tried = True
                offered = [remembered]
        if len(offered) == 1:
            self._channel = offered[0]
            return await self._async_send_code()
        return await self.async_step_channel()

    async def async_step_channel(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        """Choose where the verification code is sent."""
        if user_input is None:
            return self.async_show_form(
                step_id="channel",
                data_schema=STEP_CHANNEL_DATA_SCHEMA,
                description_placeholders={
                    "masked_phone": self._challenge.masked_phone,
                    "masked_email": self._challenge.masked_email,
                },
            )
        self._channel = user_input[CONF_CHANNEL]
        self._channel_picked = True
        return await self._async_send_code()

    async def _async_send_code(self) -> config_entries.ConfigFlowResult:
        """Ask the portal to send the code on the chosen channel."""
        try:
            sent, error = await self._async_call(self._client.send_code, MFA_CHANNEL_OPTIONS[self._channel])
        except SessionExpired:
            return self._async_show_start("code_expired")
        if sent:
            return await self.async_step_code()
        return self._async_show_start(error or "code_not_sent")

    async def _async_verify(self, code: str) -> tuple[bool, str | None]:
        """Check the code on the challenged client; (verified, error_key)."""
        if not code:
            return False, "invalid_code"
        verified, error = await self._async_call(self._client.verify_code, code)
        return bool(verified), None if verified else error or "invalid_code"

    async def async_step_code(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        """Enter the verification code."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                verified, error = await self._async_verify(user_input[CONF_CODE].strip())
            except SessionExpired, MfaRequired:
                # A fresh challenge on verify means this one is spent; start over.
                return self._async_show_start("code_expired")
            if verified:
                return await self._async_finish()
            if error == "account_migration":
                return self._async_show_start(error)
            errors["base"] = error
        masked = getattr(self._challenge, MFA_CHANNEL_MASKED_ATTR[self._channel])
        return self.async_show_form(
            step_id="code",
            data_schema=STEP_CODE_DATA_SCHEMA,
            errors=errors,
            description_placeholders={"destination": masked},
        )

    async def _async_finish(self) -> config_entries.ConfigFlowResult:
        """Create or update the entry from the logged-in client, keeping its session."""
        account = self._client.user_info.get("AccountNumber")
        cookies = self._client.session_cookies
        session = {CONF_SESSION_COOKIES: cookies, CONF_SESSION_STARTED: dt_util.utcnow().timestamp()}
        if not account:
            return self._async_show_start("cannot_connect")
        await self.async_set_unique_id(str(account))
        channel = {CONF_CHANNEL: self._channel} if self._channel_picked else {}
        if self.source == config_entries.SOURCE_REAUTH:
            self._abort_if_unique_id_mismatch()
            entry = self._get_reauth_entry()
            return self.async_update_reload_and_abort(
                entry,
                data_updates={CONF_PASSWORD: self._credentials[CONF_PASSWORD], **session},
                options={**entry.options, **channel},
            )
        self._abort_if_unique_id_configured()
        name = self._client.user_info.get("Name") or "Water Usage"
        return self.async_create_entry(
            title=f"ACWD - {name}",
            data={**self._credentials, **session},
            options=channel,
        )


class OptionsFlow(config_entries.OptionsFlow):
    """Let the user set the water rate and the channel reauth sends codes to."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Show and validate the rate form."""
        errors: dict[str, str] = {}
        if user_input is not None:
            rate = user_input[CONF_RATE_PER_UNIT]
            if rate > 0 and math.isfinite(rate):
                return self.async_create_entry(data={**self.config_entry.options, **user_input})
            errors[CONF_RATE_PER_UNIT] = "invalid_rate"

        options = self.config_entry.options
        current = options.get(CONF_RATE_PER_UNIT, DEFAULT_RATE_PER_UNIT)
        # No default until a channel is chosen, so reauth keeps asking until the user picks one.
        channel = options.get(CONF_CHANNEL)
        channel_key = vol.Optional(CONF_CHANNEL, default=channel) if channel else vol.Optional(CONF_CHANNEL)
        schema = vol.Schema(
            {
                vol.Required(CONF_RATE_PER_UNIT, default=current): vol.Coerce(float),
                channel_key: CHANNEL_SELECTOR,
            }
        )
        # After an error, keep what the user entered rather than the stored values.
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors,
        )
