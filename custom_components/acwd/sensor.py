"""Sensor platform for ACWD Water Usage integration."""

from __future__ import annotations

import logging

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, HCF_TO_GALLONS

_LOGGER = logging.getLogger(__name__)

# Fallbacks when the config entry has no unique_id; older versions also used them when user_info was empty.
UNKNOWN_ACCOUNT_ID = "unknown"
UNKNOWN_DEVICE_ID = "Unknown"


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ACWD sensors based on a config entry."""
    coordinator = hass.data[DOMAIN][config_entry.entry_id]

    if config_entry.unique_id:
        _migrate_unknown_account_ids(hass, config_entry, config_entry.unique_id)

    # Create sensors
    entities = [
        ACWDCurrentUsageSensor(coordinator, config_entry),
        ACWDCurrentCycleSensor(coordinator, config_entry),
        ACWDLastBillingCycleSensor(coordinator, config_entry),
        ACWDAverageSensor(coordinator, config_entry),
        ACWDHighestSensor(coordinator, config_entry),
    ]

    async_add_entities(entities)


def _migrate_unknown_account_ids(hass: HomeAssistant, config_entry: ConfigEntry, account_number: str) -> None:
    """Move sensors and their device off the fallback IDs that older versions created.

    Entities from before that bug may still hold the real IDs; the current entities win and the stale ones are removed,
    handing their entity_id to the survivor so templates and automations that reference it keep working.
    """
    ent_reg = er.async_get(hass)
    prefix = f"{UNKNOWN_ACCOUNT_ID}_"
    for entity in er.async_entries_for_config_entry(ent_reg, config_entry.entry_id):
        if not entity.unique_id.startswith(prefix):
            continue
        new_unique_id = f"{account_number}_{entity.unique_id.removeprefix(prefix)}"
        new_entity_id = entity.entity_id
        if stale_entity_id := ent_reg.async_get_entity_id(entity.domain, DOMAIN, new_unique_id):
            ent_reg.async_remove(stale_entity_id)
            new_entity_id = stale_entity_id
        ent_reg.async_update_entity(entity.entity_id, new_unique_id=new_unique_id, new_entity_id=new_entity_id)

    # Scan this entry's devices: async_get_device is deprecated, and its replacement is missing from older HA.
    dev_reg = dr.async_get(hass)
    devices = {
        identifier: device
        for device in dr.async_entries_for_config_entry(dev_reg, config_entry.entry_id)
        for identifier in device.identifiers
    }
    unknown_device = devices.get((DOMAIN, UNKNOWN_DEVICE_ID))
    if unknown_device is None:
        return
    if stale_device := devices.get((DOMAIN, account_number)):
        dev_reg.async_remove_device(stale_device.id)
    dev_reg.async_update_device(unknown_device.id, new_identifiers={(DOMAIN, account_number)})


def _rounded(value, divisor=None):
    """Round a portal value to 2 places; a JSON null stays None (unknown) instead of raising."""
    if value is None:
        return None
    return round(value / divisor if divisor else value, 2)


class ACWDSensorBase(CoordinatorEntity, SensorEntity):
    """Base class for ACWD sensors."""

    def __init__(self, coordinator, config_entry):
        """Initialize the sensor."""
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


class ACWDCurrentUsageSensor(ACWDSensorBase):
    """Sensor for current billing cycle usage total.

    Note: This shows the total water used in the current billing cycle (typically 2 months).
    For daily/hourly consumption in the Energy Dashboard, use the imported statistics instead.
    """

    _attr_device_class = SensorDeviceClass.WATER
    # No state_class - this is a snapshot of billing cycle total, not for Energy Dashboard
    _attr_native_unit_of_measurement = UnitOfVolume.GALLONS
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator, config_entry):
        """Initialize the sensor."""
        super().__init__(coordinator, config_entry)
        self._attr_unique_id = f"{self._account_id}_current_usage"
        self._attr_name = "Current Billing Cycle Usage"
        self._attr_translation_key = "current_usage"

    @property
    def native_value(self) -> float | None:
        """Return the current cycle usage in gallons."""
        if not self.coordinator.data:
            return None

        tentative_data = self.coordinator.data.get("getTentativeData", [])
        if not tentative_data:
            return None

        # Get current usage (already in gallons from API)
        current_gallons = tentative_data[0].get("SoFar", 0)

        return _rounded(current_gallons)

    @property
    def extra_state_attributes(self) -> dict:
        """Return additional attributes."""
        if not self.coordinator.data:
            return {}

        tentative_data = self.coordinator.data.get("getTentativeData", [])
        if not tentative_data:
            return {}

        data = tentative_data[0]

        # API returns values already in gallons
        current_gallons = data.get("SoFar", 0)
        expected_gallons = data.get("ExpectedUsage", 0)

        return {
            "usage_hcf": _rounded(current_gallons, HCF_TO_GALLONS),
            "usage_gallons": _rounded(current_gallons),
            "expected_total_hcf": _rounded(expected_gallons, HCF_TO_GALLONS),
            "expected_total_gallons": _rounded(expected_gallons),
            "cycle_date": data.get("UsageDate"),
        }


class ACWDCurrentCycleSensor(ACWDSensorBase):
    """Sensor for current cycle projected total."""

    _attr_native_unit_of_measurement = UnitOfVolume.GALLONS
    _attr_suggested_display_precision = 0
    _attr_icon = "mdi:water"

    def __init__(self, coordinator, config_entry):
        """Initialize the sensor."""
        super().__init__(coordinator, config_entry)
        self._attr_unique_id = f"{self._account_id}_current_cycle_projected"
        self._attr_name = "Current Billing Cycle Projected"

    @property
    def native_value(self) -> float | None:
        """Return the projected total for current cycle in gallons."""
        if not self.coordinator.data:
            return None

        tentative_data = self.coordinator.data.get("getTentativeData", [])
        if not tentative_data:
            return None

        # API returns gallons already
        expected_gallons = tentative_data[0].get("ExpectedUsage", 0)
        return _rounded(expected_gallons)


class ACWDLastBillingCycleSensor(ACWDSensorBase):
    """Sensor for last completed billing cycle."""

    _attr_native_unit_of_measurement = UnitOfVolume.GALLONS
    _attr_suggested_display_precision = 0
    _attr_icon = "mdi:water-check"

    def __init__(self, coordinator, config_entry):
        """Initialize the sensor."""
        super().__init__(coordinator, config_entry)
        self._attr_unique_id = f"{self._account_id}_last_billing_cycle"
        self._attr_name = "Last Billing Cycle Usage"

    @property
    def native_value(self) -> float | None:
        """Return the last billing cycle usage in gallons."""
        if not self.coordinator.data:
            return None

        usage_records = self.coordinator.data.get("objUsageGenerationResultSetTwo", [])
        if not usage_records:
            return None

        # Get the most recent completed billing cycle
        last_cycle = usage_records[-1]
        # API returns gallons already
        usage_gallons = last_cycle.get("UsageValue", 0)

        return _rounded(usage_gallons)

    @property
    def extra_state_attributes(self) -> dict:
        """Return additional attributes."""
        if not self.coordinator.data:
            return {}

        usage_records = self.coordinator.data.get("objUsageGenerationResultSetTwo", [])
        if not usage_records:
            return {}

        last_cycle = usage_records[-1]
        # API returns gallons already
        usage_gallons = last_cycle.get("UsageValue", 0)

        return {
            "from_date": last_cycle.get("FromDate"),
            "to_date": last_cycle.get("ToDate"),
            "usage_date": last_cycle.get("UsageDate"),
            "service_charge": last_cycle.get("ServiceCharge"),
            "usage_hcf": _rounded(usage_gallons, HCF_TO_GALLONS),
            "high_usage_level": last_cycle.get("HighUsage"),
        }


class ACWDAverageSensor(ACWDSensorBase):
    """Sensor for historical average usage."""

    _attr_native_unit_of_measurement = UnitOfVolume.GALLONS
    _attr_suggested_display_precision = 0
    _attr_icon = "mdi:chart-line"

    def __init__(self, coordinator, config_entry):
        """Initialize the sensor."""
        super().__init__(coordinator, config_entry)
        self._attr_unique_id = f"{self._account_id}_average_usage"
        self._attr_name = "Average Usage"

    @property
    def native_value(self) -> float | None:
        """Return the historical average usage in gallons."""
        if not self.coordinator.data:
            return None

        tentative_data = self.coordinator.data.get("getTentativeData", [])
        if not tentative_data:
            return None

        # API returns gallons already
        average_gallons = tentative_data[0].get("Average", 0)
        return _rounded(average_gallons)


class ACWDHighestSensor(ACWDSensorBase):
    """Sensor for highest usage ever recorded."""

    _attr_native_unit_of_measurement = UnitOfVolume.GALLONS
    _attr_suggested_display_precision = 0
    _attr_icon = "mdi:arrow-up-bold"

    def __init__(self, coordinator, config_entry):
        """Initialize the sensor."""
        super().__init__(coordinator, config_entry)
        self._attr_unique_id = f"{self._account_id}_highest_usage"
        self._attr_name = "Highest Usage Ever"

    @property
    def native_value(self) -> float | None:
        """Return the highest usage ever in gallons."""
        if not self.coordinator.data:
            return None

        tentative_data = self.coordinator.data.get("getTentativeData", [])
        if not tentative_data:
            return None

        # API returns gallons already
        highest_gallons = tentative_data[0].get("Highest", 0)
        return _rounded(highest_gallons)
