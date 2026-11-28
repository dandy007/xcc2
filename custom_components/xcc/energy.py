"""Estimated electrical power and derived energy sensors."""

from __future__ import annotations

import math
import time
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfEnergy, UnitOfPower
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import (
    CONF_LINE_VOLTAGE,
    CONF_POWER_FACTOR,
    DEFAULT_LINE_VOLTAGE,
    DEFAULT_POWER_FACTOR,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .coordinator import XCCCoordinator

_CYCLES = {
    "daily": "Spotřeba dnes",
    "weekly": "Spotřeba tento týden",
    "monthly": "Spotřeba tento měsíc",
    "yearly": "Spotřeba tento rok",
}


def _is_valid_current(value: Any) -> bool:
    """Return whether a current reading can be used in the power estimate."""
    if isinstance(value, bool) or value is None:
        return False
    try:
        current = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(current) and current >= 0


def _current_total_a(coordinator: XCCCoordinator) -> float | None:
    """Sum available per-unit current measurements."""
    currents: list[float] = []
    for unit in coordinator.data.units:
        value = unit.get("curr")
        if _is_valid_current(value):
            currents.append(float(value))
    return sum(currents) if currents else None


def _estimated_power_kw(
    coordinator: XCCCoordinator, line_voltage: float, power_factor: float
) -> float | None:
    """Estimate active power for balanced three-phase loads."""
    current = _current_total_a(coordinator)
    if current is None:
        return None
    return math.sqrt(3) * line_voltage * current * power_factor / 1000


class XCCCalculatedEntity(CoordinatorEntity[XCCCoordinator]):
    """Base class for derived sensors attached to the XCC system device."""

    _attr_has_entity_name = False

    def __init__(
        self,
        coordinator: XCCCoordinator,
        entry_id: str,
        unique_suffix: str,
        name: str,
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id}_{unique_suffix}"
        self._attr_name = name
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_global")},
            name="Systém",
            manufacturer="XCC",
            model="Globální regulátor",
        )


class XCCEstimatedPowerSensor(XCCCalculatedEntity, SensorEntity):
    """Estimated total electrical power from per-unit three-phase current."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.KILO_WATT

    def __init__(self, coordinator: XCCCoordinator, entry: Any) -> None:
        super().__init__(
            coordinator,
            entry.entry_id,
            "estimated_power_kw",
            "Odhadovaný elektrický příkon",
        )
        self._line_voltage = float(
            entry.options.get(CONF_LINE_VOLTAGE, DEFAULT_LINE_VOLTAGE)
        )
        self._power_factor = float(
            entry.options.get(CONF_POWER_FACTOR, DEFAULT_POWER_FACTOR)
        )

    @property
    def native_value(self) -> float | None:
        """Return the estimated three-phase active power in kW."""
        value = _estimated_power_kw(
            self.coordinator, self._line_voltage, self._power_factor
        )
        return round(value, 3) if value is not None else None

    @property
    def available(self) -> bool:
        """Require at least one current value from XCC."""
        return super().available and _current_total_a(self.coordinator) is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Explain the assumptions used for the estimate."""
        return {
            "total_current_a": _current_total_a(self.coordinator),
            "units_with_current": sum(
                1
                for unit in self.coordinator.data.units
                if _is_valid_current(unit.get("curr"))
            ),
            "units_total": len(self.coordinator.data.units),
            "line_voltage_v": self._line_voltage,
            "power_factor": self._power_factor,
            "formula": "sqrt(3) × line voltage × current × power factor / 1000",
            "estimate": True,
        }


class XCCEnergySensor(XCCCalculatedEntity, RestoreSensor):
    """Integrate estimated power into total or calendar-cycle energy."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _MAX_SAMPLE_GAP = max(DEFAULT_SCAN_INTERVAL.total_seconds() * 3, 30)

    def __init__(
        self, coordinator: XCCCoordinator, entry: Any, cycle: str | None
    ) -> None:
        if cycle is None:
            suffix = "estimated_energy_total"
            name = "Odhadovaná spotřeba celkem"
            state_class = SensorStateClass.TOTAL_INCREASING
        else:
            suffix = f"estimated_energy_{cycle}"
            name = _CYCLES[cycle]
            state_class = SensorStateClass.TOTAL

        super().__init__(coordinator, entry.entry_id, suffix, name)
        self._attr_state_class = state_class
        self._cycle = cycle
        self._line_voltage = float(
            entry.options.get(CONF_LINE_VOLTAGE, DEFAULT_LINE_VOLTAGE)
        )
        self._power_factor = float(
            entry.options.get(CONF_POWER_FACTOR, DEFAULT_POWER_FACTOR)
        )
        self._energy_kwh = 0.0
        self._period_start = _period_start(dt_util.now(), cycle) if cycle else None
        self._attr_last_reset = self._period_start
        self._last_power_kw: float | None = None
        self._last_monotonic: float | None = None
        self._last_sample_time: datetime | None = None

    @property
    def native_value(self) -> float:
        """Return integrated energy in kWh."""
        return round(self._energy_kwh, 6)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose estimate assumptions and cycle metadata."""
        attributes: dict[str, Any] = {
            "line_voltage_v": self._line_voltage,
            "power_factor": self._power_factor,
            "estimate": True,
            "source": "Integrated from estimated three-phase power",
        }
        if self._period_start is not None:
            attributes["period_start"] = self._period_start.isoformat()
        return attributes

    async def async_added_to_hass(self) -> None:
        """Restore the previous counter and start from a fresh power sample."""
        await super().async_added_to_hass()
        now = dt_util.now()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            try:
                restored_value = float(last_state.state)
            except (TypeError, ValueError):
                restored_value = 0.0
            if self._cycle is None:
                self._energy_kwh = restored_value
            else:
                restored_reset = dt_util.parse_datetime(
                    last_state.attributes.get("last_reset")
                    or last_state.attributes.get("period_start")
                )
                if (
                    restored_reset is not None
                    and _period_key(restored_reset, self._cycle)
                    == _period_key(now, self._cycle)
                ):
                    self._energy_kwh = restored_value

        if self._cycle is not None:
            self._period_start = _period_start(now, self._cycle)
            self._attr_last_reset = self._period_start
        self._last_power_kw = _estimated_power_kw(
            self.coordinator, self._line_voltage, self._power_factor
        )
        self._last_monotonic = time.monotonic()
        self._last_sample_time = now

    def _handle_coordinator_update(self) -> None:
        """Integrate power between successful coordinator samples."""
        now = dt_util.now()
        now_monotonic = time.monotonic()
        power_kw = _estimated_power_kw(
            self.coordinator, self._line_voltage, self._power_factor
        )

        elapsed = (
            now_monotonic - self._last_monotonic
            if self._last_monotonic is not None
            else None
        )
        if (
            power_kw is not None
            and self._last_power_kw is not None
            and elapsed is not None
            and 0 < elapsed <= self._MAX_SAMPLE_GAP
        ):
            delta_kwh = (self._last_power_kw + power_kw) * 0.5 * elapsed / 3600
            if self._cycle is None:
                self._energy_kwh += delta_kwh
            elif self._last_sample_time is not None:
                self._add_period_delta(delta_kwh, self._last_sample_time, now)
        elif (
            self._cycle is not None
            and _period_key(self._period_start, self._cycle)
            != _period_key(now, self._cycle)
        ):
            self._reset_period(now)

        self._last_power_kw = power_kw
        self._last_monotonic = now_monotonic
        self._last_sample_time = now
        super()._handle_coordinator_update()

    def _add_period_delta(
        self, delta_kwh: float, start: datetime, end: datetime
    ) -> None:
        """Split a short integration interval if it crosses a calendar boundary."""
        start_utc = dt_util.as_utc(start)
        end_utc = dt_util.as_utc(end)
        total_seconds = (end_utc - start_utc).total_seconds()
        if total_seconds <= 0:
            return

        cursor = start_utc
        while cursor < end_utc:
            local_cursor = dt_util.as_local(cursor)
            period_start = _period_start(local_cursor, self._cycle)
            next_start = _next_period_start(period_start, self._cycle)
            segment_end = min(end_utc, dt_util.as_utc(next_start))
            if _period_key(self._period_start, self._cycle) != _period_key(
                period_start, self._cycle
            ):
                self._reset_period(period_start)
            segment_seconds = (segment_end - cursor).total_seconds()
            self._energy_kwh += delta_kwh * segment_seconds / total_seconds
            cursor = segment_end

    def _reset_period(self, value: datetime) -> None:
        """Start a new calendar cycle."""
        self._energy_kwh = 0.0
        self._period_start = _period_start(value, self._cycle)
        self._attr_last_reset = self._period_start


def _period_key(value: datetime | None, cycle: str) -> tuple[int, ...] | None:
    """Return a local calendar key for a cycle sensor."""
    if value is None:
        return None
    local = dt_util.as_local(value)
    if cycle == "daily":
        return (local.year, local.month, local.day)
    if cycle == "weekly":
        iso = local.isocalendar()
        return (iso.year, iso.week)
    if cycle == "monthly":
        return (local.year, local.month)
    return (local.year,)


def _period_start(value: datetime, cycle: str | None) -> datetime:
    """Get the local start of a cycle."""
    local = dt_util.as_local(value)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    if cycle == "daily":
        return midnight
    if cycle == "weekly":
        return midnight - timedelta(days=midnight.weekday())
    if cycle == "monthly":
        return midnight.replace(day=1)
    if cycle == "yearly":
        return midnight.replace(month=1, day=1)
    return midnight


def _next_period_start(value: datetime, cycle: str) -> datetime:
    """Get the next local calendar boundary."""
    if cycle == "daily":
        return value + timedelta(days=1)
    if cycle == "weekly":
        return value + timedelta(weeks=1)
    if cycle == "monthly":
        if value.month == 12:
            return value.replace(year=value.year + 1, month=1)
        return value.replace(month=value.month + 1)
    return value.replace(year=value.year + 1)
