"""Regression tests for fork-era compatibility features."""
from unittest.mock import patch

import pytest

from homeassistant.components.climate.const import HVACMode

from custom_components.vaillant_plus.climate import VaillantVSmartClimate
from custom_components.vaillant_plus.sensor import SENSOR_DESCRIPTIONS, VaillantSensorEntity
from custom_components.vaillant_plus.text import (
    decode_timeslots,
    encode_timeslots_from_list,
    parse_display_string_to_slots,
)


def test_schedule_codec_round_trip():
    slots = [(7, 0, 9, 0), (18, 30, 22, 15)]
    encoded = encode_timeslots_from_list(slots)
    assert encoded == "07000900121E160F00000000"
    assert decode_timeslots(encoded) == "07:00-09:00, 18:30-22:15"
    assert parse_display_string_to_slots(decode_timeslots(encoded)) == slots


@pytest.mark.parametrize("value", ["24:00-09:00", "07:60-09:00", "07:00/09:00"])
def test_schedule_codec_rejects_invalid_input(value):
    with pytest.raises(ValueError):
        parse_display_string_to_slots(value)


async def test_auto_mode_sends_and_reads_auto(device_api_client):
    device_api_client._device_attrs = {
        "Enabled_Heating": 1,
        "Mode_Setting_CH": "Cruising",
    }
    climate = VaillantVSmartClimate(device_api_client)
    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await climate.async_set_hvac_mode(HVACMode.AUTO)
    control.assert_awaited_once_with(
        {"Heating_Enable": True, "Mode_Setting_CH": "Auto"}
    )
    assert climate.hvac_mode == HVACMode.AUTO


def test_reserved_pressure_is_converted(device_api_client):
    description = next(
        item for item in SENSOR_DESCRIPTIONS if item.key == "reserved_data1"
    )
    entity = VaillantSensorEntity(device_api_client, description)
    entity.update_from_latest_data({"reserved_data1": "2D"})
    assert entity.native_value == 4.5


def test_legacy_tank_temperature_is_converted_from_fahrenheit(device_api_client):
    description = next(
        item for item in SENSOR_DESCRIPTIONS if item.key == "Tank_temperature"
    )
    entity = VaillantSensorEntity(device_api_client, description)
    entity.update_from_latest_data({"Tank_temperature": 127.5})
    assert entity.native_value == pytest.approx(53.0556)
