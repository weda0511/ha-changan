"""空调：开关 / 18–32℃ / 1–5 档风量（OpenAir/CloseAir）。"""
from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.const import UnitOfTemperature
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    AC_TEMP_MAX,
    AC_TEMP_MIN,
    AC_WIND_MAX,
    AC_WIND_MIN,
    CMD_AC_CLOSE,
    CMD_AC_OPEN,
    DOMAIN,
)


async def async_setup_entry(hass, entry, async_add_entities):
    data = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [ChanganClimate(data["coordinator"], entry, data["api"], data["pin"])]
    )


class ChanganClimate(CoordinatorEntity, ClimateEntity):
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.COOL, HVACMode.HEAT]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.FAN_MODE
    )
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_min_temp = AC_TEMP_MIN
    _attr_max_temp = AC_TEMP_MAX
    _attr_fan_modes = [str(i) for i in range(AC_WIND_MIN, AC_WIND_MAX + 1)]

    def __init__(self, coord, entry, api, pin):
        super().__init__(coord)
        self._api = api
        self._pin = pin
        self._attr_name = f"{entry.data['phone']} 空调"
        self._attr_unique_id = f"{entry.entry_id}_climate"
        # CS75 车机不上报空调设定温度，用本地默认值兜底
        self._target_temp = 24

    @property
    def current_temperature(self):
        # 用车内温度传感器实测值（老车机无 airConditioningSetTemperature）
        return self.coordinator.car_data.get("vehicleTemperature")

    @property
    def target_temperature(self):
        return self.coordinator.car_data.get("airConditioningSetTemperature") or self._target_temp

    @property
    def hvac_mode(self):
        # airStatus 恒为 1，判断开关要看 frontReqWindLevel（0=关）
        if (self.coordinator.car_data.get("frontReqWindLevel") or 0) == 0:
            return HVACMode.OFF
        return HVACMode.COOL

    @property
    def fan_mode(self):
        return str(self.coordinator.car_data.get("air.wind") or AC_WIND_MIN)

    async def async_set_temperature(self, **kwargs):
        t = int(kwargs.get("temperature", self.target_temperature or 24))
        self._target_temp = t
        await self._ac(open=True, temp=t)

    async def async_set_hvac_mode(self, hvac_mode):
        if hvac_mode == HVACMode.OFF:
            await self._ac(open=False)
        else:
            await self._ac(open=True, temp=self.target_temperature or 24)

    async def async_set_fan_mode(self, fan_mode):
        await self._ac(open=True, wind=int(fan_mode))

    async def _ac(self, open, temp=None, wind=None):
        if open:
            t = int(temp if temp is not None else (self.target_temperature or 24))
            w = int(wind if wind is not None else (self.fan_mode or AC_WIND_MIN))
            extra = {"airStatus": "1", "temperature": str(t), "windLevel": str(w)}
            label = f"开启空调 {t}℃"
        else:
            extra = {"airStatus": "0"}
            label = "关闭空调"
        await self.coordinator.async_control(
            CMD_AC_OPEN if open else CMD_AC_CLOSE, self._pin, label, extra
        )
