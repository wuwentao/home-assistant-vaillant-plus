"""Writable weekly central-heating schedule controls."""
from __future__ import annotations

import re
from typing import Any

from homeassistant.components.text import TextEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .client import VaillantClient
from .const import API_CLIENT, CONF_DID, DOMAIN
from .discovery import async_register_discovery
from .entity import VaillantEntity

CH_START_KEYS = tuple(f"Start_Time_CH{day}" for day in range(1, 8))
_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})$")


def parse_display_string_to_slots(value: str | None) -> list[tuple[int, int, int, int]]:
    """Parse ``HH:MM-HH:MM`` entries into protocol slot tuples."""
    if value is None or value.strip().lower() in {"", "0", "none", "null"}:
        return []
    parts = [part.strip() for part in value.split(",")]
    if len(parts) > 3:
        raise ValueError("at most three time slots are supported")
    slots: list[tuple[int, int, int, int]] = []
    for part in parts:
        match = _TIME_RE.fullmatch(part)
        if not match:
            raise ValueError(f"invalid time slot: {part}")
        sh, sm, eh, em = (int(item) for item in match.groups())
        if sh > 23 or eh > 23 or sm > 59 or em > 59:
            raise ValueError(f"time out of range: {part}")
        slots.append((sh, sm, eh, em))
    return slots


def encode_timeslots_from_list(
    slots: list[tuple[int, int, int, int]],
) -> str:
    """Encode up to three slots into the 24-character device format."""
    if len(slots) > 3:
        raise ValueError("at most three time slots are supported")
    encoded = []
    for slot in slots:
        if any(not 0 <= value <= limit for value, limit in zip(slot, (23, 59, 23, 59))):
            raise ValueError("time out of range")
        encoded.append("".join(f"{value:02X}" for value in slot))
    return "".join(encoded + ["00000000"] * (3 - len(encoded)))


def decode_timeslots(value: str) -> str | None:
    """Decode a device value to the text shown in Home Assistant."""
    if not isinstance(value, str) or len(value) != 24:
        return None
    slots: list[str] = []
    for offset in range(0, 24, 8):
        raw = value[offset : offset + 8]
        if raw == "00000000":
            continue
        try:
            values = tuple(int(raw[index : index + 2], 16) for index in range(0, 8, 2))
            slots.append(
                f"{values[0]:02d}:{values[1]:02d}-{values[2]:02d}:{values[3]:02d}"
            )
            parse_display_string_to_slots(slots[-1])
        except (ValueError, TypeError):
            return None
    return ", ".join(slots) if slots else "0"


class VaillantTimeTextEntity(VaillantEntity, TextEntity):
    """A writable text representation of one weekday schedule."""

    _attr_has_entity_name = True
    _attr_native_max = 71

    def __init__(self, client: VaillantClient, key: str) -> None:
        super().__init__(client)
        self._key = key
        self._attr_name = f"CH start time {key.removeprefix('Start_Time_CH')}"

    @property
    def unique_id(self) -> str:
        return f"{self.device.id}_{self._key}"

    @callback
    def update_from_latest_data(self, data: dict[str, Any]) -> None:
        if self._key not in data:
            return
        self._attr_native_value = decode_timeslots(data[self._key])
        self._attr_available = self._attr_native_value is not None

    async def async_set_value(self, value: str) -> None:
        try:
            encoded = encode_timeslots_from_list(parse_display_string_to_slots(value))
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        await self.send_command(self._key, encoded)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> bool:
    """Set up schedule entities when the device reports them."""
    device_id = entry.data[CONF_DID]
    client: VaillantClient = hass.data[DOMAIN][API_CLIENT][entry.entry_id]
    added: set[str] = set()

    @callback
    def discover(attrs: dict[str, Any]) -> None:
        entities = [
            VaillantTimeTextEntity(client, key)
            for key in CH_START_KEYS
            if key in attrs and key not in added
        ]
        added.update(entity._key for entity in entities)
        if entities:
            async_add_entities(entities)

    async_register_discovery(hass, device_id, client, discover)
    return True
