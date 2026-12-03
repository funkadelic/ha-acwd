"""Base entity for the ACWD Water Usage integration."""

from __future__ import annotations

from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import ACWDDataUpdateCoordinator

# Fallbacks when the config entry has no unique_id; older versions also used them when user_info was empty.
UNKNOWN_ACCOUNT_ID = "unknown"
UNKNOWN_DEVICE_ID = "Unknown"


class ACWDEntity(CoordinatorEntity[ACWDDataUpdateCoordinator]):
    """An ACWD entity on the account's device."""

    def __init__(self, coordinator, config_entry):
        """Initialize the entity."""
        super().__init__(coordinator)
        self._config_entry = config_entry
        self._attr_has_entity_name = True

        # The config entry's unique_id is the account number. client.user_info is cleared on logout,
        # which runs before the sensors are created.
        account_number = config_entry.unique_id
        self._account_id = account_number or UNKNOWN_ACCOUNT_ID

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, account_number or UNKNOWN_DEVICE_ID)},
            name=config_entry.title,
            manufacturer="Alameda County Water District",
            model="Water Meter",
            configuration_url="https://portal.acwd.org/portal/",
        )
